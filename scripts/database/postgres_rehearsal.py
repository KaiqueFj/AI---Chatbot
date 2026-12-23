import argparse
import logging
import re
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg import Connection, sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.agent import Agent
from app.booking.store import BookingStore
from app.dialogue.conversation import ConversationStore
from app.persistence.postgres_migrations import migrate
from scripts.database.postgres_transfer import TransferRejected, copy_schema_rows


CLOCK = datetime(2030, 6, 3, 8)


class RehearsalRejected(ValueError):
    pass


@dataclass(frozen=True)
class Sample:
    booked_session: str
    pending_session: str
    confirmation_id: str
    confirmation_reply: str
    appointment_id: int


def _read_dsn(path: Path, key: str) -> str:
    data = path.read_bytes()
    encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    value = dotenv_values(path, encoding=encoding, interpolate=False).get(key)
    if not value:
        raise RehearsalRejected(f'Set {key} in {path.name}.')
    return value


def local_dsn(path: Path) -> str:
    options = conninfo_to_dict(_read_dsn(path, 'BARBER_POSTGRES_DSN'))
    if (options.get('host') != '127.0.0.1'
            or options.get('hostaddr', '127.0.0.1') != '127.0.0.1'
            or options.get('service')
            or not all(options.get(key) for key in ('port', 'dbname', 'user', 'password'))):
        raise RehearsalRejected('The source must be a loopback PostgreSQL connection with explicit credentials.')
    return make_conninfo(
        host='127.0.0.1', hostaddr='127.0.0.1', port=options['port'], dbname=options['dbname'],
        user=options['user'], password=options['password'], connect_timeout=6,
    )


def supabase_dsn(path: Path, ca: Path) -> str:
    value = _read_dsn(path, 'BARBER_SUPABASE_DEV_DSN')
    options = conninfo_to_dict(value)
    if options.get('host', '').startswith('@') and value.count('@') > 1:
        credentials, separator, endpoint = value.rpartition('@')
        options = conninfo_to_dict(credentials.replace('@', '%40') + separator + endpoint)
    host = options.get('host', '')
    user = options.get('user', '')
    if (not re.fullmatch(r'(?:[A-Za-z0-9-]+\.)+pooler\.supabase\.com', host)
            or options.get('port') != '5432' or options.get('dbname') != 'postgres'
            or not re.fullmatch(r'postgres\.[a-z0-9]+', user)
            or not options.get('password') or options.get('hostaddr') or options.get('service')):
        raise RehearsalRejected('Use an administrator connection to the Supabase dev Session pooler on port 5432.')
    return make_conninfo(
        host=host, port=5432, dbname='postgres', user=user, password=options['password'],
        sslmode='verify-full', sslrootcert=str(ca.resolve(strict=True)), connect_timeout=6,
        application_name='barber-ai-transfer-rehearsal',
    )


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RehearsalRejected(message)


def seed_sample(store: BookingStore) -> Sample:
    booked, pending, handoff, key = (str(uuid4()) for _ in range(4))
    chat = ConversationStore(store, Agent(store, 'demo'), history_enabled=True)
    _require('“sim”' in chat.reply(booked, 'Quero corte amanhã às 10h com Lucas', None),
             'Synthetic booking proposal failed.')
    confirmation = chat.reply(booked, 'sim', key)
    _require('Agendamento confirmado' in confirmation, 'Synthetic booking failed.')
    appointments = store.list(booked)
    _require(len(appointments) == 1, 'Expected exactly one synthetic booking.')
    quote = chat.reply(pending, 'Quero barba amanhã às 12h com Pedro', None)
    _require('R$ 35 (30 min)' in quote and '“sim”' in quote, 'Synthetic pending quote failed.')
    _require('fila local' in chat.reply(handoff, 'Quero falar com um atendente', None),
             'Synthetic handoff failed.')
    with store.connect(write=True) as db:
        db.execute("""
            INSERT INTO whatsapp_outbox
                (session_id, request_id, phone_number_id, recipient_kind, recipient, reply)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (booked, key, 'synthetic-phone', 'phone', 'synthetic-recipient', confirmation))
    return Sample(booked, pending, key, confirmation, appointments[0]['id'])


def verify_sample(store: BookingStore, sample: Sample) -> None:
    chat = ConversationStore(store, Agent(store, 'demo'), history_enabled=True)
    reply = chat.reply(sample.booked_session, 'sim', sample.confirmation_id)
    _require(reply == sample.confirmation_reply, 'The copied booking receipt did not replay.')
    booked = store.list(sample.booked_session)
    _require(len(booked) == 1 and booked[0]['id'] == sample.appointment_id,
             'The copied booking was missing or duplicated.')
    turns = chat.history(sample.booked_session)
    _require(len(turns) == 2 and turns[-1]['reply'] == sample.confirmation_reply,
             'The copied conversation history did not match the synthetic booking.')
    _require(len(chat.handoffs.open_requests()) == 1, 'The copied handoff was missing.')

    with store.connect() as db:
        outbox = db.execute("""
            SELECT reply FROM whatsapp_outbox WHERE session_id = ? AND request_id = ?
        """, (sample.booked_session, sample.confirmation_id)).fetchone()
    _require(outbox is not None and outbox['reply'] == sample.confirmation_reply,
             'The copied WhatsApp outbox reply was missing.')

    confirmed = chat.reply(sample.pending_session, 'sim', None)
    _require('Agendamento confirmado' in confirmed, 'The copied pending quote could not be confirmed.')
    pending = store.list(sample.pending_session)
    _require(len(pending) == 1 and pending[0]['id'] > sample.appointment_id
             and pending[0]['price'] == 35 and pending[0]['end_at'] == '2030-06-04T12:30:00',
             'The copied quote or appointment identity counter was incorrect.')


def _drop_schema(db: Connection, schema: str) -> None:
    db.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))


def rehearse(source_dsn: str, target_dsn: str) -> dict[str, int]:
    source_schema, target_schema = ('barber_transfer_' + uuid4().hex for _ in range(2))
    with psycopg.connect(source_dsn, autocommit=True) as source, psycopg.connect(target_dsn, autocommit=True) as target:
        with ExitStack() as cleanup:
            # Check both names before registering cleanup. These are the only schemas this run can remove.
            for db, schema in ((source, source_schema), (target, target_schema)):
                existing, = db.execute('SELECT to_regnamespace(%s)', (schema,)).fetchone()
                _require(existing is None, 'An isolated rehearsal schema already exists.')
                cleanup.callback(_drop_schema, db, schema)
                migrate(db, schema)

            with patch('app.agent.now', return_value=CLOCK), patch('app.booking.store.now', return_value=CLOCK):
                sample = seed_sample(BookingStore(postgres_dsn=source_dsn, postgres_schema=source_schema))
                counts = copy_schema_rows(
                    source, target, source_schema=source_schema, target_schema=target_schema,
                )
                verify_sample(BookingStore(postgres_dsn=target_dsn, postgres_schema=target_schema), sample)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description='Copy fresh synthetic records between temporary PostgreSQL schemas.')
    parser.add_argument('--source-config', type=Path, default=Path('data/postgres-local.env'))
    parser.add_argument('--supabase-config', type=Path, default=Path('data/supabase-dev.env'))
    parser.add_argument('--supabase-ca', type=Path, default=Path('data/supabase-dev-ca.crt'))
    parser.add_argument('--local-only', action='store_true', help='Use a second temporary schema on local PostgreSQL.')
    args = parser.parse_args()

    logging.disable(logging.CRITICAL)
    try:
        source = local_dsn(args.source_config)
        target = source if args.local_only else supabase_dsn(args.supabase_config, args.supabase_ca)
        counts = rehearse(source, target)
    except (RehearsalRejected, TransferRejected) as error:
        raise SystemExit(str(error)) from None
    except (OSError, psycopg.Error, RuntimeError, ValueError) as error:
        raise SystemExit(f'Synthetic rehearsal stopped ({type(error).__name__}).') from None

    for table, count in counts.items():
        print(f'{table}: {count} synthetic rows copied and matched')
    print('Booking receipt replay and pending quote verified. Temporary schemas removed.')


if __name__ == '__main__':
    main()
