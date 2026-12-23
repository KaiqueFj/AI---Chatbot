import pytest

from app.booking.store import BookingStore


def test_startup_requires_explicit_migrations_and_leaves_schema_uncreated(postgres):
    from app.persistence.postgres_migrations import SchemaNotReady, migrate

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

    from app.persistence.postgres_migrations import MIGRATIONS, SchemaNotReady

    connect, schema, runtime = postgres_runtime
    table = sql.Identifier(schema, 'schema_migrations')
    with connect() as db:
        db.execute(sql.SQL('UPDATE {} SET version = 99 WHERE version = %s').format(table), (len(MIGRATIONS),))
    with pytest.raises(SchemaNotReady, match='schema version is incompatible'):
        BookingStore(postgres_dsn=runtime, postgres_schema=schema)
    with connect() as db:
        versions = db.execute(sql.SQL('SELECT version FROM {} ORDER BY version').format(table)).fetchall()
        assert versions == [(version,) for version in range(1, len(MIGRATIONS))] + [(99,)]


@pytest.mark.parametrize(('password', 'message'), [
    ('short-value', 'must contain at least 12 characters'),
    ('twelve-value', 'runtime role already exists'),
])
def test_role_setup_cli_explains_known_rejections(monkeypatch, password, message):
    from unittest.mock import MagicMock

    pytest.importorskip('psycopg')
    from scripts.database import postgres_roles

    db = MagicMock()
    db.__enter__.return_value = db
    db.execute.return_value.fetchone.return_value = (1,)
    monkeypatch.setenv('BARBER_POSTGRES_MIGRATION_DSN', 'synthetic-test-connection')
    monkeypatch.setattr(postgres_roles.getpass, 'getpass', lambda prompt: password)
    monkeypatch.setattr(postgres_roles.psycopg, 'connect', lambda *args, **kwargs: db)
    monkeypatch.setattr(postgres_roles, 'check_schema', lambda *args: None)

    with pytest.raises(SystemExit, match=message) as rejection:
        postgres_roles.main()
    assert password not in str(rejection.value)
    db.pgconn.encrypt_password.assert_not_called()


def test_refresh_grants_selects_tenant_runtime_login_without_password(monkeypatch):
    from unittest.mock import MagicMock

    pytest.importorskip('psycopg')
    from scripts.database import postgres_roles
    from app.auth.tenants import tenant_schema

    db = MagicMock()
    db.__enter__.return_value = db
    refresh = MagicMock()
    monkeypatch.setenv('BARBER_POSTGRES_MIGRATION_DSN', 'synthetic-test-connection')
    monkeypatch.setattr(postgres_roles.getpass, 'getpass', MagicMock(side_effect=AssertionError('password prompt')))
    monkeypatch.setattr(postgres_roles.psycopg, 'connect', lambda *args, **kwargs: db)
    monkeypatch.setattr(postgres_roles, 'refresh_runtime_grants', refresh)

    postgres_roles.main(['--tenant', 'synthetic', '--refresh-grants'])

    schema = tenant_schema('synthetic')
    refresh.assert_called_once_with(db, role=f'{schema}_app', schema=schema)


def test_refresh_grants_restores_outbox_access_for_existing_login(postgres_runtime):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict
    from psycopg.errors import InsufficientPrivilege

    from scripts.database.postgres_roles import refresh_runtime_grants

    connect, schema, runtime = postgres_runtime
    role = conninfo_to_dict(runtime)['user']
    table = sql.Identifier(schema, 'whatsapp_outbox')
    sequence = sql.Identifier(schema, 'whatsapp_outbox_id_seq')
    with connect() as db:
        db.execute(sql.SQL('REVOKE ALL ON TABLE {} FROM {}').format(table, sql.Identifier(role)))
        db.execute(sql.SQL('REVOKE ALL ON SEQUENCE {} FROM {}').format(sequence, sql.Identifier(role)))

    with psycopg.connect(runtime, autocommit=True) as db:
        with pytest.raises(InsufficientPrivilege):
            db.execute(sql.SQL('SELECT * FROM {}').format(table))
    with connect() as db:
        refresh_runtime_grants(db, role=role, schema=schema)
    with psycopg.connect(runtime, autocommit=True) as db:
        row_id, = db.execute(sql.SQL("""
            INSERT INTO {} (session_id, request_id, phone_number_id, recipient_kind, recipient, reply)
            VALUES ('session', 'request', 'sender', 'phone', 'synthetic-recipient', 'Reply') RETURNING id
        """).format(table)).fetchone()
        db.execute(sql.SQL("UPDATE {} SET claim_token = 'claim' WHERE id = %s").format(table), (row_id,))
        assert db.execute(sql.SQL('SELECT claim_token FROM {} WHERE id = %s').format(table), (row_id,)).fetchone() == (
            'claim',
        )
        db.execute(sql.SQL('DELETE FROM {} WHERE id = %s').format(table), (row_id,))
        assert db.execute(sql.SQL('SELECT count(*) FROM {}').format(table)).fetchone() == (0,)
        with pytest.raises(InsufficientPrivilege):
            db.execute(sql.SQL('TRUNCATE {}').format(table))


def test_refresh_grants_adds_inbox_access_without_destructive_privileges(postgres_runtime):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict
    from psycopg.errors import InsufficientPrivilege

    from scripts.database.postgres_roles import refresh_runtime_grants

    connect, schema, runtime = postgres_runtime
    role = conninfo_to_dict(runtime)['user']
    table = sql.Identifier(schema, 'whatsapp_inbox')
    sequence = sql.Identifier(schema, 'whatsapp_inbox_id_seq')
    with connect() as db:
        db.execute(sql.SQL('REVOKE ALL ON TABLE {} FROM {}').format(table, sql.Identifier(role)))
        db.execute(sql.SQL('REVOKE ALL ON SEQUENCE {} FROM {}').format(sequence, sql.Identifier(role)))
    with psycopg.connect(runtime, autocommit=True) as db:
        with pytest.raises(InsufficientPrivilege):
            db.execute(sql.SQL('SELECT id FROM {}').format(table))
    with connect() as db:
        refresh_runtime_grants(db, role=role, schema=schema)
    with psycopg.connect(runtime, autocommit=True) as db:
        row_id, = db.execute(sql.SQL("""
            INSERT INTO {} (phone_number_id, message_id, session_id, request_id, message_type,
                            ready_at, created_at, updated_at)
            VALUES ('123456', 'wamid.test', 'session', 'request', 'text', 0, 0, 0)
            RETURNING id
        """).format(table)).fetchone()
        assert db.execute(sql.SQL('UPDATE {} SET attempts = 1 WHERE id = %s').format(table), (row_id,)).rowcount == 1
        for statement in ('DELETE FROM {}', 'TRUNCATE {}'):
            with pytest.raises(InsufficientPrivilege):
                db.execute(sql.SQL(statement).format(table))
