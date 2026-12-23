import errno
import os
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING
from zlib import crc32

if TYPE_CHECKING:
    from psycopg import Connection
    from app.booking.store import BookingStore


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


@contextmanager
def try_file_slot(path: Path) -> Iterator[bool]:
    # Keep the file in place so processes always lock the same file.
    with path.open('a+b') as lock:
        try:
            if os.name == 'nt':
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            yield False
        else:
            yield True


def whatsapp_send_slot(store: 'BookingStore', session_id: str) -> AbstractContextManager[bool]:
    """Serialize outbound sends with takeover across processes without a write transaction."""
    # Bounded slot files keep customer identifiers out of filenames.
    key = crc32(session_id.encode())
    if store.path is not None:
        slot = key % 256
        path = Path(store.path).resolve()
        return try_file_slot(path.with_name(f'{path.name}-wa-send-{slot}.lock'))
    assert store.postgres is not None
    return store.postgres.try_whatsapp_slot('send', key - 2**31)


class PostgresDatabase:
    def __init__(self, dsn: str, schema: str):
        self._dsn = dsn
        self._schema = schema
        try:
            import psycopg
        except ImportError:
            raise RuntimeError('Install requirements-postgres.txt to use PostgreSQL.') from None
        from app.persistence.postgres_migrations import check_schema

        try:
            with psycopg.connect(self._dsn, connect_timeout=5) as db:
                db.execute('SET TRANSACTION READ ONLY')
                check_schema(db, self._schema)
        except psycopg.Error as exc:
            raise RuntimeError(f'PostgreSQL initialization failed ({type(exc).__name__}).') from None

    @contextmanager
    def try_whatsapp_slot(self, kind: str, slot: int) -> Iterator[bool]:
        import psycopg

        # This session lock survives transaction boundaries and is released when the
        # connection closes, including on process exit. Use a separate key space
        # from the application write lock and scope it to this schema.
        with psycopg.connect(self._dsn, connect_timeout=5, autocommit=True) as db:
            acquired, = db.execute(
                'SELECT pg_catalog.pg_try_advisory_lock(pg_catalog.hashtext(%s), %s)',
                (f'atendeflow:whatsapp-{kind}:{self._schema}', slot),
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
