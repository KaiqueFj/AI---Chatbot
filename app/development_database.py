"""Database scope for the isolated Studio John Moraes development rehearsal."""

import os

from .tenants import Tenant, check_tenant_roles, tenant_schema


DEV_DSN_SETTING = 'BARBER_POSTGRES_DEV_DSN'
DEV_SLUG = 'studio-john-moraes-dev'
DEV_SCHEMA = tenant_schema(DEV_SLUG)


def development_database() -> Tenant | None:
    dsn = os.getenv(DEV_DSN_SETTING)
    if not dsn:
        return None
    if os.getenv('DB_PATH') or os.getenv('BARBER_TENANTS_PATH'):
        raise ValueError(f'{DEV_DSN_SETTING} requires single-shop PostgreSQL mode without DB_PATH.')
    target = Tenant(DEV_SLUG, 'Studio John Moraes', DEV_SCHEMA, dsn, frozenset())
    check_tenant_roles([target], required_role=f'{DEV_SCHEMA}_app')
    return target
