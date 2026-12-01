import argparse
import getpass
import os
import sys

import psycopg
from psycopg import Connection, sql

from .database import POSTGRES_SCHEMA
from .postgres_migrations import SchemaNotReady, check_schema
from .tenants import tenant_schema


RUNTIME_ROLE = 'barber_app'
MIN_PASSWORD_LENGTH = 12
TABLE_PRIVILEGES = {
    'schema_migrations': 'SELECT',
    'appointments': 'SELECT, INSERT, UPDATE',
    'chat_drafts': 'SELECT, INSERT, UPDATE, DELETE',
    'chat_receipts': 'SELECT, INSERT',
    'handoff_requests': 'SELECT, INSERT, UPDATE',
    'chat_history': 'SELECT, INSERT, DELETE',
}
IDENTITY_TABLES = ('appointments', 'handoff_requests', 'chat_history')


class RoleSetupRejected(ValueError):
    pass


def provision_runtime_role(
    db: Connection, password: str, *, role: str = RUNTIME_ROLE, schema: str = POSTGRES_SCHEMA,
) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise RoleSetupRejected(f'The new runtime password must contain at least {MIN_PASSWORD_LENGTH} characters.')

    role_name = sql.Identifier(role)
    with db.transaction():
        check_schema(db, schema)
        if db.execute('SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = %s', (role,)).fetchone():
            raise RoleSetupRejected('The runtime role already exists. Use the password originally set for that login.')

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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description='Provision a restricted Barber AI PostgreSQL role.')
    parser.add_argument('--tenant', help='Create a runtime role scoped to the tenant schema.')
    args = parser.parse_args(argv or [])
    try:
        schema = tenant_schema(args.tenant) if args.tenant is not None else POSTGRES_SCHEMA
    except ValueError as exc:
        parser.error(str(exc))
    role = f'{schema}_app' if args.tenant is not None else RUNTIME_ROLE
    dsn = os.getenv('BARBER_POSTGRES_MIGRATION_DSN')
    if not dsn:
        raise SystemExit('Set BARBER_POSTGRES_MIGRATION_DSN to the migration administrator connection.')
    password = getpass.getpass(f'New {role} password (at least {MIN_PASSWORD_LENGTH} characters): ')
    try:
        with psycopg.connect(dsn, connect_timeout=5) as db:
            provision_runtime_role(db, password, role=role, schema=schema)
    except (RoleSetupRejected, SchemaNotReady) as error:
        raise SystemExit(f'PostgreSQL role setup refused. {error}') from None
    except (psycopg.Error, ValueError, RuntimeError) as error:
        raise SystemExit(f'PostgreSQL role setup failed ({type(error).__name__}).') from None
    print(f'PostgreSQL runtime role {role} is ready.')


if __name__ == '__main__':
    main(sys.argv[1:])
