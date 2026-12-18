import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def local_client():
    def create_client(app, *, raise_server_exceptions=True):
        return TestClient(
            app,
            base_url='http://127.0.0.1',
            client=('127.0.0.1', 50000),
            raise_server_exceptions=raise_server_exceptions,
        )

    return create_client


def pytest_addoption(parser):
    parser.addoption('--live-ollama', action='store_true', help='Run the local Ollama conversation test')
    parser.addoption('--postgres', action='store_true', help='Run tests against local PostgreSQL')
    group = parser.getgroup('whatsapp evaluation')
    group.addoption('--evaluation-mode', choices=('controlled', 'ollama', 'hosted'), default='controlled')
    group.addoption('--evaluation-model', default='qwen2.5:3b')
    group.addoption('--evaluation-case', default=None)
    group.addoption('--evaluation-suite', choices=('original', 'development', 'holdout', 'comprehensive'),
                    default='original')
    group.addoption('--evaluation-report', default=None, help='Write JSON to a new file under data/evaluation')
    group.addoption('--evaluation-hosted-usd', default=None, help='Explicit authorized hosted spend ceiling')
    group.addoption('--evaluation-hosted-requests', type=int, default=None)


def pytest_configure(config):
    # app.main constructs its default SQLite store at import time.
    database = TemporaryDirectory(prefix='barber-tests-')
    config.add_cleanup(database.cleanup)
    env = pytest.MonkeyPatch()
    env.setenv('DB_PATH', str(Path(database.name) / 'bootstrap.db'))
    env.setenv('BARBER_POSTGRES_DSN', '')
    env.setenv('BARBER_POSTGRES_DEV_DSN', '')
    env.setenv('BARBER_ADMIN_TOKEN', '')
    env.setenv('BARBER_ADMIN_AUTH_MODE', '')
    env.setenv('BARBER_CUSTOMER_AUTH_MODE', '')
    env.setenv('BARBER_TENANTS_PATH', '')
    env.setenv('BUSINESS_SCHEDULE_PATH', '')
    env.setenv('BUSINESS_CATALOG_PATH', '')
    env.setenv('CONVERSATION_HISTORY_ENABLED', '0')
    config.add_cleanup(env.undo)


@pytest.fixture
def postgres(pytestconfig):
    if not pytestconfig.getoption('--postgres'):
        pytest.skip('Pass --postgres to exercise the local PostgreSQL database')

    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    dsn = os.getenv('BARBER_TEST_POSTGRES_DSN')
    if not dsn:
        pytest.fail('BARBER_TEST_POSTGRES_DSN is required with --postgres')
    connection_args = conninfo_to_dict(dsn)
    if (connection_args.get('host') != '127.0.0.1'
            or connection_args.get('hostaddr', '127.0.0.1') != '127.0.0.1'
            or connection_args.get('service')):
        pytest.fail('PostgreSQL tests require a disposable database on 127.0.0.1')

    dsn = make_conninfo(dsn, hostaddr='127.0.0.1')
    schema = 'barber_test_' + uuid4().hex

    def connect():
        return psycopg.connect(dsn, hostaddr='127.0.0.1', connect_timeout=5, autocommit=True)

    try:
        yield connect, schema, dsn
    finally:
        with connect() as db:
            db.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))


@pytest.fixture
def postgres_runtime(postgres):
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    from app.postgres_migrations import migrate
    from app.postgres_roles import provision_runtime_role

    connect, schema, dsn = postgres
    role = 'barber_test_app_' + uuid4().hex
    password = uuid4().hex
    with connect() as db:
        migrate(db, schema)
        provision_runtime_role(db, password, role=role, schema=schema)
    try:
        yield connect, schema, make_conninfo(dsn, user=role, password=password)
    finally:
        with connect() as db, db.transaction():
            db.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
            db.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))
