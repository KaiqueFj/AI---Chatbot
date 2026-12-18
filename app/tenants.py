import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints, ValidationError

from .database import POSTGRES_SCHEMA


SLUG_PATTERN = r'[a-z][a-z0-9-]{0,30}'
Slug = Annotated[str, StringConstraints(pattern=f'^{SLUG_PATTERN}$')]
DatabaseSetting = Annotated[str, StringConstraints(pattern=r'^BARBER_TENANT_[A-Z0-9_]+_DSN$')]
BusinessName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class TenantEntry(BaseModel):
    model_config = ConfigDict(extra='forbid')

    name: BusinessName
    database_env: DatabaseSetting
    admin_user_ids: frozenset[UUID] = Field(min_length=1)
    customer_user_ids: frozenset[UUID] = Field(default_factory=frozenset)
    schedule_path: str | None = None
    catalog_path: str | None = None


class TenantManifest(RootModel[dict[Slug, TenantEntry]]):
    pass


@dataclass(frozen=True)
class Tenant:
    slug: str
    name: str
    schema: str
    dsn: str = field(repr=False)
    admin_user_ids: frozenset[UUID]
    schedule_path: str | None = None
    catalog_path: str | None = None
    customer_user_ids: frozenset[UUID] | None = field(default=None, repr=False)


def tenant_schema(slug: str) -> str:
    if not re.fullmatch(SLUG_PATTERN, slug):
        raise ValueError('Use a lowercase tenant slug of up to 31 letters, digits, or hyphens.')
    return 'barber_tenant_' + slug.replace('-', '_')


def _configuration_path(manifest: Path, path: str | None) -> str | None:
    return str(manifest.parent / path) if path else None


def load_tenants(path: Path) -> list[Tenant]:
    try:
        settings = TenantManifest.model_validate_json(path.read_text(encoding='utf-8-sig')).root
    except (OSError, UnicodeError, ValidationError):
        raise ValueError('BARBER_TENANTS_PATH must point to a valid tenant JSON manifest.') from None

    if not settings:
        raise ValueError('The tenant manifest must configure at least one business.')
    database_keys = {entry.database_env for entry in settings.values()}
    if len(database_keys) != len(settings):
        raise ValueError('Each tenant needs its own PostgreSQL runtime credential.')

    tenants = []
    for slug, entry in settings.items():
        dsn = os.getenv(entry.database_env)
        if not dsn:
            raise ValueError(f'Configure {entry.database_env} for tenant {slug}.')
        tenants.append(Tenant(
            slug, entry.name, tenant_schema(slug), dsn, entry.admin_user_ids,
            _configuration_path(path, entry.schedule_path), _configuration_path(path, entry.catalog_path),
            customer_user_ids=entry.customer_user_ids if 'customer_user_ids' in entry.model_fields_set else None,
        ))
    return tenants


def check_tenant_roles(tenants: list[Tenant], *, required_role: str | None = None) -> None:
    try:
        import psycopg
    except ImportError:
        raise RuntimeError('Install requirements-postgres.txt to use tenant mode.') from None

    from .postgres_migrations import check_schema

    schemas = [POSTGRES_SCHEMA, *(tenant.schema for tenant in tenants)]
    roles = set()
    for tenant in tenants:
        try:
            with psycopg.connect(tenant.dsn, connect_timeout=5) as db:
                db.execute('SET TRANSACTION READ ONLY')
                check_schema(db, tenant.schema)
                role, elevated = db.execute("""
                    SELECT rolname,
                           rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                           OR EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member = pg_roles.oid)
                    FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER
                """).fetchone()
                privileges = {
                    schema: (usage, create, owner)
                    for schema, usage, create, owner in db.execute("""
                        SELECT nspname, has_schema_privilege(oid, 'USAGE'),
                               has_schema_privilege(oid, 'CREATE'), pg_has_role(nspowner, 'MEMBER')
                        FROM pg_catalog.pg_namespace
                        WHERE nspname::text = ANY(%s) OR (%s AND starts_with(nspname::text, 'barber_tenant_'))
                    """, (schemas, required_role is not None))
                }
        except psycopg.Error as exc:
            raise RuntimeError(f'Could not verify the database role for tenant {tenant.slug} ({type(exc).__name__}).') from None

        if (elevated or role in roles or (required_role is not None and role != required_role)
                or privileges.get(tenant.schema) != (True, False, False)
                or any(any(access) for schema, access in privileges.items() if schema != tenant.schema)):
            raise ValueError(f'Tenant {tenant.slug} requires a dedicated restricted role with access to its schema only.')
        roles.add(role)
