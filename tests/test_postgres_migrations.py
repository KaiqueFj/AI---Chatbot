import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4

import pytest


@pytest.fixture
def postgres(pytestconfig):
    if not pytestconfig.getoption('--postgres'):
        pytest.skip('Pass --postgres to exercise the local PostgreSQL database')

    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    dsn = os.getenv('BARBER_TEST_POSTGRES_DSN')
    if not dsn:
        pytest.fail('BARBER_TEST_POSTGRES_DSN is required with --postgres')
    connection_args = conninfo_to_dict(dsn)
    if (connection_args.get('host') != '127.0.0.1'
            or connection_args.get('hostaddr', '127.0.0.1') != '127.0.0.1'
            or connection_args.get('service')):
        pytest.fail('PostgreSQL tests require a disposable database on 127.0.0.1')

    schema = 'barber_test_' + uuid4().hex

    def connect():
        return psycopg.connect(dsn, hostaddr='127.0.0.1', connect_timeout=5, autocommit=True)

    try:
        yield connect, schema
    finally:
        with connect() as db:
            db.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))


def set_schema(db, schema):
    from psycopg import sql

    db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))


def versions(db):
    return db.execute('SELECT version FROM schema_migrations ORDER BY version').fetchall()


def test_concurrent_migrations_initialize_one_version_and_preserve_records(postgres):
    from app.postgres_migrations import migrate

    connect, schema = postgres

    def initialize():
        with connect() as db:
            return migrate(db, schema)

    with ThreadPoolExecutor(max_workers=2) as workers:
        actions = [workers.submit(initialize) for _ in range(2)]
        assert [action.result() for action in actions] == [1, 1]

    with connect() as db:
        set_schema(db, schema)
        assert versions(db) == [(1,)]
        tables = db.execute('SELECT tablename FROM pg_tables WHERE schemaname = %s', (schema,)).fetchall()
        assert {row[0] for row in tables} == {
            'schema_migrations', 'appointments', 'chat_drafts', 'chat_receipts', 'handoff_requests', 'chat_history',
        }
        appointment_id, = db.execute("""
            INSERT INTO appointments(customer_id, service, professional, start_at, end_at, price)
            VALUES ('synthetic', 'barba', 'Lucas', '2030-06-07 10:00', '2030-06-07 10:30', 75)
            RETURNING id
        """).fetchone()
        receipt_at, = db.execute("""
            INSERT INTO chat_receipts(session_id, request_id, message_hash, reply)
            VALUES ('synthetic', 'request', 'hash', 'confirmed') RETURNING created_at
        """).fetchone()
        assert receipt_at.tzinfo is not None
        assert migrate(db, schema) == 1
        assert db.execute('SELECT id, start_at, price FROM appointments').fetchall() == [
            (appointment_id, datetime(2030, 6, 7, 10), 75),
        ]
        assert db.execute('SELECT reply FROM chat_receipts').fetchall() == [('confirmed',)]


def test_failed_migration_rolls_back_ddl_and_version(postgres, monkeypatch):
    from psycopg.errors import UndefinedColumn

    from app import postgres_migrations

    connect, schema = postgres
    with connect() as db:
        postgres_migrations.migrate(db, schema)
        monkeypatch.setattr(postgres_migrations, 'MIGRATIONS', (*postgres_migrations.MIGRATIONS, (
            'CREATE TABLE synthetic_probe (id bigint PRIMARY KEY)',
            'CREATE INDEX broken_probe ON synthetic_probe(missing_column)',
        )))

        with pytest.raises(UndefinedColumn):
            postgres_migrations.migrate(db, schema)

        set_schema(db, schema)
        assert versions(db) == [(1,)]
        assert db.execute("SELECT to_regclass('synthetic_probe')").fetchone() == (None,)


def test_schema_rejects_duplicate_receipts_and_open_handoffs(postgres):
    from psycopg.errors import UniqueViolation

    from app.postgres_migrations import migrate

    connect, schema = postgres
    with connect() as db:
        migrate(db, schema)
        set_schema(db, schema)
        receipt = """
            INSERT INTO chat_receipts(session_id, request_id, message_hash, reply)
            VALUES ('synthetic', 'request', 'hash', 'reply')
        """
        handoff = "INSERT INTO handoff_requests(session_id) VALUES ('synthetic')"
        db.execute(receipt)
        db.execute(handoff)
        with pytest.raises(UniqueViolation):
            db.execute(receipt)
        with pytest.raises(UniqueViolation):
            db.execute(handoff)
        db.execute('UPDATE handoff_requests SET resolved_at = CURRENT_TIMESTAMP')
        db.execute(handoff)


def test_newer_schema_version_is_rejected(postgres):
    from app.postgres_migrations import migrate

    connect, schema = postgres
    with connect() as db:
        migrate(db, schema)
        set_schema(db, schema)
        db.execute('INSERT INTO schema_migrations (version) VALUES (2)')
        with pytest.raises(ValueError, match='Unsupported PostgreSQL schema migration history'):
            migrate(db, schema)
        assert versions(db) == [(1,), (2,)]
