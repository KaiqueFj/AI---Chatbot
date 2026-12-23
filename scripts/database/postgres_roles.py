import argparse
import getpass
import os
import sys

import psycopg
from psycopg import Connection, sql

from app.persistence.database import POSTGRES_SCHEMA
from app.persistence.postgres_migrations import SchemaNotReady, check_schema
from app.auth.tenants import tenant_schema


RUNTIME_ROLE = 'barber_app'
MIN_PASSWORD_LENGTH = 12
TABLE_PRIVILEGES = {
    'schema_migrations': 'SELECT',
    'appointments': 'SELECT, INSERT, UPDATE',
    'business_profile': 'SELECT, INSERT, UPDATE',
    'chat_drafts': 'SELECT, INSERT, UPDATE, DELETE',
    'chat_receipts': 'SELECT, INSERT',
    'handoff_requests': 'SELECT, INSERT, UPDATE',
    'chat_history': 'SELECT, INSERT, DELETE',
    'whatsapp_outbox': 'SELECT, INSERT, UPDATE, DELETE',
    'whatsapp_inbox': 'SELECT, INSERT, UPDATE',
    'whatsapp_delivery_attempts': 'SELECT, INSERT, UPDATE',
}
IDENTITY_TABLES = (
    'appointments', 'handoff_requests', 'chat_history', 'whatsapp_outbox', 'whatsapp_inbox',
    'whatsapp_delivery_attempts',
)


class RoleSetupRejected(ValueError):
    pass


def provision_runtime_role(
    db: Connection, password: str, *, role: str = RUNTIME_ROLE, schema: str = POSTGRES_SCHEMA,
) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise RoleSetupRejected(f'The new runtime password must contain at least {MIN_PASSWORD_LENGTH} characters.')

    with db.transaction():
        check_schema(db, schema)
        if db.execute('SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = %s', (role,)).fetchone():
            raise RoleSetupRejected('The runtime role already exists. Use --refresh-grants to update its database permissions.')

        encoding = db.info.encoding
        verifier = db.pgconn.encrypt_password(password.encode(encoding), role.encode(encoding), b'scram-sha-256')
        db.execute(sql.SQL(
            'CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}',
        ).format(sql.Identifier(role), sql.Literal(verifier.decode('ascii'))))
        _grant_runtime_access(db, role, schema)


def refresh_runtime_grants(db: Connection, *, role: str = RUNTIME_ROLE, schema: str = POSTGRES_SCHEMA) -> None:
    with db.transaction():
        check_schema(db, schema)
        restricted = db.execute("""
            SELECT 1
            FROM pg_catalog.pg_roles
            WHERE rolname = %s AND rolcanlogin AND NOT rolinherit AND NOT rolsuper
              AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls
              AND pg_catalog.has_schema_privilege(oid, %s, 'USAGE')
              AND NOT pg_catalog.has_schema_privilege(oid, %s, 'CREATE')
        """, (role, schema, schema)).fetchone()
        if restricted is None:
            raise RoleSetupRejected('The designated login is missing or does not have restricted runtime access.')
        _grant_runtime_access(db, role, schema)


def _grant_runtime_access(db: Connection, role: str, schema: str) -> None:
    role_name = sql.Identifier(role)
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
    parser.add_argument('--refresh-grants', action='store_true', help='Grant current runtime access without rotating the password.')
    args = parser.parse_args(argv or [])
    try:
        schema = tenant_schema(args.tenant) if args.tenant is not None else POSTGRES_SCHEMA
    except ValueError as exc:
        parser.error(str(exc))
    role = f'{schema}_app' if args.tenant is not None else RUNTIME_ROLE
    dsn = os.getenv('BARBER_POSTGRES_MIGRATION_DSN')
    if not dsn:
        raise SystemExit('Set BARBER_POSTGRES_MIGRATION_DSN to the migration administrator connection.')
    password = None if args.refresh_grants else getpass.getpass(
        f'New {role} password (at least {MIN_PASSWORD_LENGTH} characters): ',
    )
    try:
        with psycopg.connect(dsn, connect_timeout=5) as db:
            if password is None:
                refresh_runtime_grants(db, role=role, schema=schema)
            else:
                provision_runtime_role(db, password, role=role, schema=schema)
    except (RoleSetupRejected, SchemaNotReady) as error:
        raise SystemExit(f'PostgreSQL role setup refused. {error}') from None
    except (psycopg.Error, ValueError, RuntimeError) as error:
        raise SystemExit(f'PostgreSQL role setup failed ({type(error).__name__}).') from None
    print(f'PostgreSQL runtime role {role} is ready.')


if __name__ == '__main__':
    main(sys.argv[1:])
