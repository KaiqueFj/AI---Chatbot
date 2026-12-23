import argparse
import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import zip_longest
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from app.persistence.database import POSTGRES_SCHEMA, POSTGRES_WRITE_LOCK
from app.persistence.migrations import MIGRATIONS as SQLITE_MIGRATIONS
from app.persistence.postgres_migrations import migrate


TABLES = {
    'business_profile': ('id', 'revision', 'profile'),
    'appointments': ('id', 'customer_id', 'service', 'professional', 'start_at', 'end_at', 'price', 'status'),
    'chat_drafts': ('session_id', 'state'),
    'chat_receipts': ('session_id', 'request_id', 'message_hash', 'reply', 'created_at'),
    'handoff_requests': ('id', 'session_id', 'created_at', 'resolved_at', 'taken_over_at'),
    'chat_history': ('id', 'session_id', 'message', 'reply', 'created_at'),
    'whatsapp_outbox': ('id', 'session_id', 'request_id', 'phone_number_id', 'recipient_kind', 'recipient', 'reply',
                        'ready_at', 'claim_token', 'created_at', 'expires_at', 'updated_at', 'attempts',
                        'recovery_version', 'delivery_state', 'failure_reason', 'confirmation_button_id'),
    'whatsapp_inbox': ('id', 'phone_number_id', 'message_id', 'session_id', 'request_id', 'message_type', 'payload',
                       'recipient_kind', 'recipient', 'status', 'attempts', 'ready_at', 'created_at', 'updated_at',
                       'worker_slot', 'claim_token', 'failure_reason', 'provider_sent_at', 'recovery_version'),
    'whatsapp_delivery_attempts': ('id', 'outbox_id', 'phone_number_id', 'callback_token', 'meta_message_id',
                                  'delivery_state', 'provider_at', 'updated_at'),
}


TEXT_KEYS = {'chat_drafts': ('session_id',), 'chat_receipts': ('session_id', 'request_id')}
TABLE_VERSIONS = {'whatsapp_outbox': 2, 'whatsapp_inbox': 3, 'whatsapp_delivery_attempts': 4, 'business_profile': 7}
FIRST_V4_COLUMN = {'whatsapp_outbox': 'created_at', 'whatsapp_inbox': 'provider_sent_at'}


def source_columns(table: str, version: int) -> tuple[str, ...]:
    columns = TABLES[table]
    if version < 4 and table in FIRST_V4_COLUMN:
        return columns[:columns.index(FIRST_V4_COLUMN[table])]
    if version < 5 and table == 'whatsapp_outbox':
        return columns[:columns.index('confirmation_button_id')]
    if version < 6 and table == 'handoff_requests':
        return columns[:columns.index('taken_over_at')]
    return columns


@dataclass(frozen=True)
class TableComparison:
    sqlite_rows: int
    postgres_rows: int
    identical: bool


class ImportRejected(ValueError):
    pass


def _converted_row(table: str, row: tuple) -> tuple:
    if table == 'appointments':
        start, end = (datetime.fromisoformat(value) for value in row[4:6])
        if start.tzinfo is not None or end.tzinfo is not None:
            raise ImportRejected('Appointment times must be local wall-clock values.')
        return (*row[:4], start, end, *row[6:])
    if table == 'chat_drafts':
        state = json.loads(row[1])
        if not isinstance(state, dict):
            raise ImportRejected('A conversation draft must contain a JSON object.')
        return row[0], state
    if table in ('chat_receipts', 'handoff_requests'):
        first_timestamp = 4 if table == 'chat_receipts' else 2
        timestamps = []
        last_timestamp = first_timestamp + (1 if table == 'chat_receipts' else 2)
        for value in row[first_timestamp:last_timestamp]:
            if value is None:
                timestamps.append(None)
            else:
                stamp = datetime.fromisoformat(value)
                timestamps.append(stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp)
        return (*row[:first_timestamp], *timestamps, *row[last_timestamp:])
    return row


@contextmanager
def _sqlite_snapshot(source_path: Path) -> Iterator[tuple[sqlite3.Connection, set[str], int]]:
    uri = source_path.resolve(strict=True).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as source:
        source.execute('BEGIN')
        version, = source.execute('PRAGMA user_version').fetchone()
        if not 0 <= version <= len(SQLITE_MIGRATIONS):
            raise ImportRejected('Unsupported SQLite schema version.')
        present = {name for name, in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        required = {table for table in TABLES if TABLE_VERSIONS.get(table, 1) <= version}
        if 'appointments' not in present or (version != 0 and not required <= present):
            raise ImportRejected('The source does not have the expected Barber AI tables.')

        yield source, present, version


def import_sqlite(source_path: Path, dsn: str, *, schema: str = POSTGRES_SCHEMA) -> dict[str, int]:
    with _sqlite_snapshot(source_path) as (source, present, version), psycopg.connect(dsn, connect_timeout=5) as target:
        migrate(target, schema)
        tables = {name: sql.Identifier(schema, name) for name in TABLES}
        counts: dict[str, int] = {}
        with target.transaction():
            target.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            target.execute(POSTGRES_WRITE_LOCK)
            target.execute(sql.SQL('LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE').format(
                sql.SQL(', ').join(tables.values()),
            ))
            for table, name in tables.items():
                if target.execute(sql.SQL('SELECT 1 FROM {} LIMIT 1').format(name)).fetchone() is not None:
                    raise ImportRejected('The destination contains application data. Use an empty schema.')

            with target.cursor() as cursor:
                for table in TABLES:
                    columns = source_columns(table, version)
                    count = 0
                    if table in present:
                        # SQLite identifiers come from the fixed TABLES mapping.
                        source_rows = source.execute(f"SELECT {', '.join(columns)} FROM {table}")
                        statement = sql.SQL('COPY {} ({}) FROM STDIN').format(
                            tables[table], sql.SQL(', ').join(map(sql.Identifier, columns)),
                        )
                        with cursor.copy(statement) as copy:
                            for row in source_rows:
                                values = _converted_row(table, row)
                                if table == 'chat_drafts':
                                    values = (values[0], Jsonb(values[1]))
                                copy.write_row(values)
                                count += 1

                    imported, = target.execute(sql.SQL('SELECT count(*) FROM {}').format(tables[table])).fetchone()
                    if imported != count:
                        raise ImportRejected('A destination row count did not match the SQLite snapshot.')
                    counts[table] = count

                    if columns[0] == 'id' and table != 'business_profile' and count:
                        latest, = target.execute(sql.SQL('SELECT max(id) FROM {}').format(tables[table])).fetchone()
                        target.execute(sql.SQL('ALTER TABLE {} ALTER COLUMN id RESTART WITH {}').format(
                            tables[table], sql.Literal(max(1, latest + 1)),
                        ))
    return counts


def _same_row(table: str, left: tuple, right: tuple) -> bool:
    if table == 'chat_drafts':
        # JSON's booleans and numbers are distinct, even when Python compares them equal.
        return left[0] == right[0] and json.dumps(left[1], sort_keys=True) == json.dumps(right[1], sort_keys=True)
    return left == right


def verify_sqlite(source_path: Path, dsn: str, *, schema: str = POSTGRES_SCHEMA) -> dict[str, TableComparison]:
    comparisons: dict[str, TableComparison] = {}
    with _sqlite_snapshot(source_path) as (source, present, version), psycopg.connect(dsn, connect_timeout=5) as target:
        target.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        for table in TABLES:
            columns = source_columns(table, version)
            keys = TEXT_KEYS.get(table, ('id',))
            sqlite_order = ', '.join(f'{key} COLLATE BINARY' for key in keys) if table in TEXT_KEYS else 'id'
            # Columns and order keys come from the fixed schema mappings.
            query = f"SELECT {', '.join(columns)} FROM {table} ORDER BY {sqlite_order}"
            sqlite_rows = source.execute(query) if table in present else ()
            postgres_order = sql.SQL(', ').join(
                sql.SQL('{} COLLATE "C"').format(sql.Identifier(key)) if table in TEXT_KEYS else sql.Identifier(key)
                for key in keys
            )
            with target.cursor(name=f'verify_{table}') as cursor:
                cursor.execute(sql.SQL('SELECT {} FROM {} ORDER BY {}').format(
                    sql.SQL(', ').join(map(sql.Identifier, columns)), sql.Identifier(schema, table), postgres_order,
                ))
                sqlite_count = postgres_count = 0
                identical = True
                for left, right in zip_longest(sqlite_rows, cursor):
                    sqlite_count += left is not None
                    postgres_count += right is not None
                    if left is None or right is None or not _same_row(table, _converted_row(table, left), right):
                        identical = False
            comparisons[table] = TableComparison(sqlite_count, postgres_count, identical)
    return comparisons


def main() -> None:
    parser = argparse.ArgumentParser(description='Copy a SQLite snapshot into an empty PostgreSQL schema.')
    parser.add_argument('source', type=Path, help='Path to a SQLite backup')
    parser.add_argument('--verify', action='store_true', help='Compare a backup with an imported PostgreSQL schema')
    args = parser.parse_args()
    setting = 'BARBER_POSTGRES_DSN' if args.verify else 'BARBER_POSTGRES_MIGRATION_DSN'
    dsn = os.getenv(setting)
    if not dsn:
        parser.error(f'Set {setting} to the target PostgreSQL database.')
    action = 'verification' if args.verify else 'import'
    try:
        if args.verify:
            comparisons = verify_sqlite(args.source, dsn)
            for table, result in comparisons.items():
                outcome = 'match' if result.identical else 'mismatch'
                print(f'{table}: SQLite {result.sqlite_rows}, PostgreSQL {result.postgres_rows} ({outcome})')
            if not all(result.identical for result in comparisons.values()):
                raise SystemExit(1)
        else:
            counts = import_sqlite(args.source, dsn)
            for table, count in counts.items():
                print(f'{table}: {count} rows imported and verified')
    except ImportRejected as exc:
        raise SystemExit(f'SQLite {action} refused. {exc}') from None
    except (OSError, sqlite3.Error, psycopg.Error, ValueError, TypeError) as exc:
        raise SystemExit(f'SQLite {action} failed ({type(exc).__name__}).') from None


if __name__ == '__main__':
    main()
