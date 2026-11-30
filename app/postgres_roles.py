import getpass
import os

import psycopg
from psycopg import Connection, sql

from .database import POSTGRES_SCHEMA
from .postgres_migrations import check_schema


RUNTIME_ROLE = 'barber_app'
TABLE_PRIVILEGES = {
    'schema_migrations': 'SELECT',
    'appointments': 'SELECT, INSERT, UPDATE',
    'chat_drafts': 'SELECT, INSERT, UPDATE, DELETE',
    'chat_receipts': 'SELECT, INSERT',
    'handoff_requests': 'SELECT, INSERT, UPDATE',
    'chat_history': 'SELECT, INSERT, DELETE',
}
IDENTITY_TABLES = ('appointments', 'handoff_requests', 'chat_history')


def provision_runtime_role(
    db: Connection, password: str, *, role: str = RUNTIME_ROLE, schema: str = POSTGRES_SCHEMA,
) -> None:
    if len(password) < 16:
        raise ValueError('Use at least 16 characters for the runtime password.')

    role_name = sql.Identifier(role)
    with db.transaction():
        check_schema(db, schema)
        if db.execute('SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = %s', (role,)).fetchone():
            raise ValueError('The runtime role already exists. Use a new dedicated role.')

        encoding = db.info.encoding
        verifier = db.pgconn.encrypt_password(password.encode(encoding), role.encode(encoding), b'scram-sha-256')
        db.execute(sql.SQL(
            'CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}',
        ).format(role_name, sql.Literal(verifier.decode('ascii'))))
        db.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(sql.Identifier(schema), role_name))
        for table, privileges in TABLE_PRIVILEGES.items():
            db.execute(sql.SQL('GRANT {} ON TABLE {} TO {}').format(
                sql.SQL(privileges), sql.Identifier(schema, table), role_name,
            ))
        for table in IDENTITY_TABLES:
            db.execute(sql.SQL('GRANT USAGE ON SEQUENCE {} TO {}').format(
                sql.Identifier(schema, f'{table}_id_seq'), role_name,
            ))


def main() -> None:
    dsn = os.getenv('BARBER_POSTGRES_MIGRATION_DSN')
    if not dsn:
        raise SystemExit('Set BARBER_POSTGRES_MIGRATION_DSN to the migration administrator connection.')
    password = getpass.getpass('New barber_app password: ')
    try:
        with psycopg.connect(dsn, connect_timeout=5) as db:
            provision_runtime_role(db, password)
    except (psycopg.Error, ValueError, RuntimeError) as error:
        raise SystemExit(f'PostgreSQL role setup failed ({type(error).__name__}).') from None
    print(f'PostgreSQL runtime role {RUNTIME_ROLE} is ready.')


if __name__ == '__main__':
    main()
