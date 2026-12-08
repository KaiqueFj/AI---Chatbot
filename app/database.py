import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from psycopg import Connection


POSTGRES_SCHEMA = 'barber'
POSTGRES_WRITE_LOCK = 'SELECT pg_catalog.pg_advisory_xact_lock(73472415, 2)'


class PostgresConnection:
    def __init__(self, db: 'Connection', *, write: bool):
        self._db = db
        # Borrowed write connections must already hold the transaction's write lock.
        self.in_transaction = write

    def execute(self, statement: str, params: Sequence[object] = ()):
        # Only application-owned SQL templates use this adapter.
        return self._db.execute(statement.replace('?', '%s'), params)


DatabaseConnection = sqlite3.Connection | PostgresConnection


class PostgresDatabase:
    def __init__(self, dsn: str, schema: str):
        self._dsn = dsn
        self._schema = schema
        try:
            import psycopg
        except ImportError:
            raise RuntimeError('Install requirements-postgres.txt to use PostgreSQL.') from None
        from .postgres_migrations import check_schema

        try:
            with psycopg.connect(self._dsn, connect_timeout=5) as db:
                db.execute('SET TRANSACTION READ ONLY')
                check_schema(db, self._schema)
        except psycopg.Error as exc:
            raise RuntimeError(f'PostgreSQL initialization failed ({type(exc).__name__}).') from None

    @contextmanager
    def try_inbox_slot(self, slot: int) -> Iterator[bool]:
        import psycopg

        # This session lock survives transaction boundaries and is released when the
        # connection closes, including on process exit. Use a separate key space
        # from the application write lock and scope it to this schema.
        with psycopg.connect(self._dsn, connect_timeout=5, autocommit=True) as db:
            acquired, = db.execute(
                'SELECT pg_catalog.pg_try_advisory_lock(pg_catalog.hashtext(%s), %s)',
                (f'atendeflow:whatsapp-inbox:{self._schema}', slot),
            ).fetchone()
            yield acquired

    @contextmanager
    def connect(self, *, write: bool = False) -> Iterator[PostgresConnection]:
        import psycopg
        from psycopg import sql
        from psycopg.rows import dict_row

        with psycopg.connect(self._dsn, connect_timeout=5, row_factory=dict_row) as db:
            db.execute('SET TRANSACTION ISOLATION LEVEL READ COMMITTED')
            db.execute(sql.SQL('SET LOCAL search_path TO {}').format(sql.Identifier(self._schema)))
            if write:
                # Recheck overlaps and receipts after taking a lock shared by all app processes.
                db.execute(POSTGRES_WRITE_LOCK)
            yield PostgresConnection(db, write=write)
