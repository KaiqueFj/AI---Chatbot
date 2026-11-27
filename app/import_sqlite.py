import argparse
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from .database import POSTGRES_SCHEMA, POSTGRES_WRITE_LOCK
from .migrations import MIGRATIONS as SQLITE_MIGRATIONS
from .postgres_migrations import migrate


TABLES = {
    'appointments': ('id', 'customer_id', 'service', 'professional', 'start_at', 'end_at', 'price', 'status'),
    'chat_drafts': ('session_id', 'state'),
    'chat_receipts': ('session_id', 'request_id', 'message_hash', 'reply', 'created_at'),
    'handoff_requests': ('id', 'session_id', 'created_at', 'resolved_at'),
    'chat_history': ('id', 'session_id', 'message', 'reply', 'created_at'),
}


class ImportRejected(ValueError):
    pass


def _destination_row(table: str, row: tuple) -> tuple:
    if table == 'appointments':
        start, end = (datetime.fromisoformat(value) for value in row[4:6])
        if start.tzinfo is not None or end.tzinfo is not None:
            raise ImportRejected('Appointment times must be local wall-clock values.')
        return (*row[:4], start, end, *row[6:])
    if table == 'chat_drafts':
        state = json.loads(row[1])
        if not isinstance(state, dict):
            raise ImportRejected('A conversation draft must contain a JSON object.')
        return row[0], Jsonb(state)
    if table in ('chat_receipts', 'handoff_requests'):
        first_timestamp = 4 if table == 'chat_receipts' else 2
        timestamps = []
        for value in row[first_timestamp:]:
            if value is None:
                timestamps.append(None)
            else:
                stamp = datetime.fromisoformat(value)
                timestamps.append(stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp)
        return (*row[:first_timestamp], *timestamps)
    return row


def import_sqlite(source_path: Path, dsn: str, *, schema: str = POSTGRES_SCHEMA) -> dict[str, int]:
    uri = source_path.resolve(strict=True).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as source, psycopg.connect(dsn, connect_timeout=5) as target:
        source.execute('BEGIN')
        version, = source.execute('PRAGMA user_version').fetchone()
        if not 0 <= version <= len(SQLITE_MIGRATIONS):
            raise ImportRejected('Unsupported SQLite schema version.')
        present = {name for name, in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if 'appointments' not in present or (version != 0 and not TABLES.keys() <= present):
            raise ImportRejected('The source does not have the expected Barber AI tables.')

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
                for table, columns in TABLES.items():
                    count = 0
                    if table in present:
                        # SQLite identifiers come from the fixed TABLES mapping.
                        source_rows = source.execute(f"SELECT {', '.join(columns)} FROM {table}")
                        statement = sql.SQL('COPY {} ({}) FROM STDIN').format(
                            tables[table], sql.SQL(', ').join(map(sql.Identifier, columns)),
                        )
                        with cursor.copy(statement) as copy:
                            for row in source_rows:
                                copy.write_row(_destination_row(table, row))
                                count += 1

                    imported, = target.execute(sql.SQL('SELECT count(*) FROM {}').format(tables[table])).fetchone()
                    if imported != count:
                        raise ImportRejected('A destination row count did not match the SQLite snapshot.')
                    counts[table] = count

                    if columns[0] == 'id' and count:
                        latest, = target.execute(sql.SQL('SELECT max(id) FROM {}').format(tables[table])).fetchone()
                        target.execute(sql.SQL('ALTER TABLE {} ALTER COLUMN id RESTART WITH {}').format(
                            tables[table], sql.Literal(max(1, latest + 1)),
                        ))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description='Copy a SQLite snapshot into an empty PostgreSQL schema.')
    parser.add_argument('source', type=Path, help='Path to a SQLite backup')
    args = parser.parse_args()
    dsn = os.getenv('BARBER_POSTGRES_DSN')
    if not dsn:
        parser.error('Set BARBER_POSTGRES_DSN to the target PostgreSQL database.')
    try:
        counts = import_sqlite(args.source, dsn)
    except ImportRejected as exc:
        raise SystemExit(f'SQLite import refused. {exc}') from None
    except (OSError, sqlite3.Error, psycopg.Error, ValueError, TypeError) as exc:
        raise SystemExit(f'SQLite import failed ({type(exc).__name__}).') from None
    for table, count in counts.items():
        print(f'{table}: {count} rows imported and verified')


if __name__ == '__main__':
    main()
