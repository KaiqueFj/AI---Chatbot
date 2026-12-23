from datetime import datetime, timezone
from uuid import uuid4
from unittest.mock import Mock

import pytest


@pytest.fixture
def transfer_schemas(postgres):
    from psycopg import sql

    from app.persistence.postgres_migrations import migrate

    connect, _, _ = postgres
    schemas = ('barber_transfer_' + uuid4().hex, 'barber_transfer_' + uuid4().hex)
    try:
        with connect() as db:
            for schema in schemas:
                migrate(db, schema)
        yield connect, *schemas
    finally:
        with connect() as db, db.transaction():
            for schema in schemas:
                db.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))


def seed_transfer_data(connect, schema):
    from psycopg import sql
    from psycopg.types.json import Jsonb

    with connect() as db:
        db.execute(sql.SQL('''
            INSERT INTO {} (id, customer_id, service, professional, start_at, end_at, price, status)
            VALUES (41, 'synthetic-customer', 'corte e barba', 'Lucas',
                    '2030-06-07 10:00', '2030-06-07 11:00', 70, 'confirmed')
        ''').format(sql.Identifier(schema, 'appointments')))
        db.execute(sql.SQL('INSERT INTO {} (session_id, state) VALUES (%s, %s)').format(
            sql.Identifier(schema, 'chat_drafts'),
        ), ('synthetic-session', Jsonb({'pending_book': True, 'price': 70, 'items': ['corte', 'barba']})))
        db.execute(sql.SQL('''
            INSERT INTO {} (session_id, request_id, message_hash, reply, created_at)
            VALUES (%s, %s, %s, %s, %s)
        ''').format(sql.Identifier(schema, 'chat_receipts')), (
            'synthetic-session', 'synthetic-request', 'a' * 64, 'Agendamento confirmado',
            datetime(2030, 6, 3, 12, 30, tzinfo=timezone.utc),
        ))
        db.execute(sql.SQL('''
            INSERT INTO {} (id, session_id, created_at, resolved_at)
            VALUES (19, 'synthetic-session', %s, %s)
        ''').format(sql.Identifier(schema, 'handoff_requests')), (
            datetime(2030, 6, 3, 12, 30, tzinfo=timezone.utc),
            datetime(2030, 6, 3, 13, 0, tzinfo=timezone.utc),
        ))
        db.execute(sql.SQL('''
            INSERT INTO {} (id, session_id, message, reply, created_at)
            VALUES (29, 'synthetic-session', %s, %s, %s)
        ''').format(sql.Identifier(schema, 'chat_history')), (
            'Quero café e pão de queijo ☕', 'Posso ajudar com os serviços da barbearia.', 1_905_000_000,
        ))

        db.execute(sql.SQL("""
            INSERT INTO {} (id, session_id, request_id, phone_number_id, recipient_kind, recipient,
                            reply, ready_at, claim_token, confirmation_button_id)
            VALUES (49, 'synthetic-session', 'request', 'synthetic-phone', 'phone', 'synthetic-recipient',
                    'Olá', 21, 'claim', %s)
        """).format(sql.Identifier(schema, 'whatsapp_outbox')), ('confirm:' + '2' * 32,))
        db.execute(sql.SQL("""
            INSERT INTO {} (id, outbox_id, phone_number_id, callback_token, meta_message_id,
                            delivery_state, provider_at, updated_at)
            VALUES (51, 49, 'synthetic-phone', 'synthetic-callback-token', 'wamid.synthetic-status',
                    'read', 12345, 12346)
        """).format(sql.Identifier(schema, 'whatsapp_delivery_attempts')))
        db.execute(sql.SQL("""
            INSERT INTO {} (id, phone_number_id, message_id, session_id, request_id,
                message_type, payload, recipient_kind, recipient, attempts, ready_at, created_at, updated_at)
            VALUES (50, '123456', 'wamid.synthetic', 'wa:synthetic', 'inbound-request',
                'text', 'Quanto custa o corte?', 'phone', '5511999999999', 1, 130, 100, 115)
        """).format(sql.Identifier(schema, 'whatsapp_inbox')))


def test_copy_preserves_all_application_rows_types_and_identity_sequences(transfer_schemas):
    from psycopg import sql

    from scripts.database.postgres_transfer import copy_schema_rows

    connect, source_schema, target_schema = transfer_schemas
    seed_transfer_data(connect, source_schema)
    with connect() as db:
        db.execute(sql.SQL("INSERT INTO {} (id, revision, profile) VALUES (1, 3, %s)").format(
            sql.Identifier(source_schema, 'business_profile'),
        ), ('{}',))

    assert copy_schema_rows(
        connect(), connect(), source_schema=source_schema, target_schema=target_schema,
    ) == {
        'appointments': 1, 'chat_drafts': 1, 'chat_receipts': 1,
        'handoff_requests': 1, 'chat_history': 1, 'whatsapp_outbox': 1, 'whatsapp_inbox': 1,
        'whatsapp_delivery_attempts': 1, 'business_profile': 1,
    }

    with connect() as db:
        assert db.execute(sql.SQL('SELECT revision, profile FROM {}').format(
            sql.Identifier(target_schema, 'business_profile'),
        )).fetchone() == (3, '{}')
        assert db.execute(sql.SQL('SELECT confirmation_button_id FROM {}').format(
            sql.Identifier(target_schema, 'whatsapp_outbox'),
        )).fetchone() == ('confirm:' + '2' * 32,)
        assert db.execute(sql.SQL('SELECT id, customer_id, service, professional, start_at, end_at, price, status FROM {}').format(
            sql.Identifier(target_schema, 'appointments'),
        )).fetchall() == [(
            41, 'synthetic-customer', 'corte e barba', 'Lucas',
            datetime(2030, 6, 7, 10), datetime(2030, 6, 7, 11), 70, 'confirmed',
        )]
        assert db.execute(sql.SQL('SELECT session_id, state FROM {}').format(
            sql.Identifier(target_schema, 'chat_drafts'),
        )).fetchone() == (
            'synthetic-session', {'pending_book': True, 'price': 70, 'items': ['corte', 'barba']},
        )
        receipt_at, = db.execute(sql.SQL('SELECT created_at FROM {}').format(
            sql.Identifier(target_schema, 'chat_receipts'),
        )).fetchone()
        assert receipt_at == datetime(2030, 6, 3, 12, 30, tzinfo=timezone.utc)
        assert db.execute(sql.SQL('SELECT id, resolved_at FROM {}').format(
            sql.Identifier(target_schema, 'handoff_requests'),
        )).fetchone() == (19, datetime(2030, 6, 3, 13, 0, tzinfo=timezone.utc))
        assert db.execute(sql.SQL('SELECT id, message, reply, created_at FROM {}').format(
            sql.Identifier(target_schema, 'chat_history'),
        )).fetchone() == (
            29, 'Quero café e pão de queijo ☕',
            'Posso ajudar com os serviços da barbearia.', 1_905_000_000,
        )
        appointment_id, = db.execute(sql.SQL('''
            INSERT INTO {} (customer_id, service, professional, start_at, end_at, price)
            VALUES ('another-synthetic-customer', 'barba', 'Pedro', '2030-06-08 10:00',
                    '2030-06-08 10:30', 35) RETURNING id
        ''').format(sql.Identifier(target_schema, 'appointments'))).fetchone()
        handoff_id, = db.execute(sql.SQL('INSERT INTO {} (session_id) VALUES (%s) RETURNING id').format(
            sql.Identifier(target_schema, 'handoff_requests'),
        ), ('another-synthetic-session',)).fetchone()
        history_id, = db.execute(sql.SQL('''
            INSERT INTO {} (session_id, message, reply, created_at)
            VALUES (%s, %s, %s, %s) RETURNING id
        ''').format(sql.Identifier(target_schema, 'chat_history')), (
            'synthetic-session-2', 'Oi', 'Olá', 1_905_000_001,
        )).fetchone()
        outbox = sql.Identifier(target_schema, 'whatsapp_outbox')
        assert db.execute(sql.SQL('SELECT id, reply, ready_at, claim_token FROM {}').format(outbox)).fetchone() == (
            49, 'Olá', 21, 'claim',
        )
        outbox_id, = db.execute(sql.SQL("""
            INSERT INTO {} (session_id, request_id, phone_number_id, recipient_kind, recipient, reply)
            VALUES ('next', 'request', 'synthetic-phone', 'phone', 'synthetic-recipient', 'Olá') RETURNING id
        """).format(outbox)).fetchone()
        assert outbox_id > 49
        assert appointment_id > 41 and handoff_id > 19 and history_id > 29
        assert db.execute(sql.SQL('SELECT count(*) FROM {}').format(
            sql.Identifier(source_schema, 'appointments'),
        )).fetchone() == (1,)


def test_transfer_refuses_nonempty_target_without_changing_it(transfer_schemas):
    from psycopg import sql

    from scripts.database.postgres_transfer import TransferRejected, copy_schema_rows

    connect, source_schema, target_schema = transfer_schemas
    seed_transfer_data(connect, source_schema)
    with connect() as db:
        db.execute(sql.SQL('INSERT INTO {} (session_id, state) VALUES (%s, %s)').format(
            sql.Identifier(target_schema, 'chat_drafts'),
        ), ('preexisting-synthetic-session', '{}'))

    with pytest.raises(TransferRejected):
        copy_schema_rows(connect(), connect(), source_schema=source_schema, target_schema=target_schema)

    with connect() as db:
        assert db.execute(sql.SQL('SELECT session_id FROM {}').format(
            sql.Identifier(target_schema, 'chat_drafts'),
        )).fetchall() == [('preexisting-synthetic-session',)]
        assert db.execute(sql.SQL('SELECT count(*) FROM {}').format(
            sql.Identifier(target_schema, 'appointments'),
        )).fetchone() == (0,)


def test_transfer_failure_rolls_back_rows_already_copied(transfer_schemas):
    from psycopg import sql
    from psycopg.errors import CheckViolation

    from scripts.database.postgres_transfer import copy_schema_rows

    connect, source_schema, target_schema = transfer_schemas
    seed_transfer_data(connect, source_schema)
    with connect() as db:
        db.execute(sql.SQL('ALTER TABLE {} ADD CONSTRAINT synthetic_transfer_failure CHECK (false)').format(
            sql.Identifier(target_schema, 'whatsapp_outbox'),
        ))

    with pytest.raises(CheckViolation):
        copy_schema_rows(connect(), connect(), source_schema=source_schema, target_schema=target_schema)

    with connect() as db:
        for table in ('appointments', 'chat_drafts', 'chat_receipts', 'handoff_requests', 'chat_history',
                      'whatsapp_outbox', 'whatsapp_inbox', 'whatsapp_delivery_attempts'):
            assert db.execute(sql.SQL('SELECT count(*) FROM {}').format(
                sql.Identifier(target_schema, table),
            )).fetchone() == (0,)


def test_invalid_schema_names_and_same_connection_are_rejected_before_queries():
    from psycopg.pq import TransactionStatus

    from scripts.database.postgres_transfer import TransferRejected, copy_schema_rows

    source, target = Mock(), Mock()
    source.info.transaction_status = TransactionStatus.IDLE
    target.info.transaction_status = TransactionStatus.IDLE
    valid = 'barber_transfer_' + 'a' * 32

    for bad in ('public', 'barber_test_' + 'a' * 32, valid.upper(), valid + '; DROP SCHEMA public'):
        with pytest.raises(TransferRejected):
            copy_schema_rows(source, target, source_schema=bad, target_schema=valid)
    with pytest.raises(TransferRejected):
        copy_schema_rows(source, target, source_schema=valid, target_schema=valid)
    with pytest.raises(TransferRejected):
        copy_schema_rows(source, source, source_schema=valid, target_schema='barber_transfer_' + 'b' * 32)

    source.execute.assert_not_called()
    target.execute.assert_not_called()


def test_copy_accepts_v1_source_with_empty_outbox(transfer_schemas, monkeypatch):
    from psycopg import sql

    from app.persistence import postgres_migrations
    from scripts.database.postgres_transfer import copy_schema_rows

    connect, _, target_schema = transfer_schemas
    source_schema = 'barber_transfer_' + uuid4().hex
    try:
        with connect() as db, monkeypatch.context() as patch:
            patch.setattr(postgres_migrations, 'MIGRATIONS', postgres_migrations.MIGRATIONS[:1])
            postgres_migrations.migrate(db, source_schema)
        counts = copy_schema_rows(connect(), connect(), source_schema=source_schema, target_schema=target_schema)
        assert counts['whatsapp_outbox'] == 0
    finally:
        with connect() as db:
            db.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(source_schema)))
