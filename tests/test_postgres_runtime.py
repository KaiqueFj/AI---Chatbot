import pytest

from app.booking import BookingStore


def test_startup_requires_explicit_migrations_and_leaves_schema_uncreated(postgres):
    from app.postgres_migrations import SchemaNotReady, migrate

    connect, schema, dsn = postgres
    with pytest.raises(SchemaNotReady, match='Run the PostgreSQL migration command'):
        BookingStore(postgres_dsn=dsn, postgres_schema=schema)

    with connect() as db:
        assert db.execute('SELECT to_regnamespace(%s)', (schema,)).fetchone() == (None,)
        migrate(db, schema)
    assert BookingStore(postgres_dsn=dsn, postgres_schema=schema).list() == []


def test_runtime_role_cannot_change_schema_versions_or_delete_receipts(postgres_runtime):
    import psycopg
    from psycopg import sql
    from psycopg.errors import InsufficientPrivilege

    _, schema, runtime = postgres_runtime
    assert BookingStore(postgres_dsn=runtime, postgres_schema=schema).list() == []

    statements = (
        ('CREATE TABLE {} (id integer)', 'unauthorized'),
        ('ALTER TABLE {} ADD COLUMN unauthorized integer', 'appointments'),
        ('DELETE FROM {}', 'appointments'),
        ('INSERT INTO {} (version) VALUES (99)', 'schema_migrations'),
        ('DELETE FROM {}', 'chat_receipts'),
    )
    with psycopg.connect(runtime, autocommit=True) as db:
        for statement, table in statements:
            with pytest.raises(InsufficientPrivilege):
                db.execute(sql.SQL(statement).format(sql.Identifier(schema, table)))


def test_runtime_startup_rejects_incompatible_schema(postgres_runtime):
    from psycopg import sql

    from app.postgres_migrations import SchemaNotReady

    connect, schema, runtime = postgres_runtime
    table = sql.Identifier(schema, 'schema_migrations')
    with connect() as db:
        db.execute(sql.SQL('UPDATE {} SET version = 99').format(table))
    with pytest.raises(SchemaNotReady, match='schema version is incompatible'):
        BookingStore(postgres_dsn=runtime, postgres_schema=schema)
    with connect() as db:
        assert db.execute(sql.SQL('SELECT version FROM {}').format(table)).fetchall() == [(99,)]
