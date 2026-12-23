import os
import re
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

from app.auth.admin import load_admin_token, load_supabase_admin_auth, load_supabase_customer_auth
from app.api.routes import register_routes
from app.business.runtime import ROOT, create_conversations, load_business_profile
from app.business.catalog import load_catalog
from app.persistence.database import POSTGRES_SCHEMA
from app.business.schedule import load_schedule
from app.observability.logging import configure_logging
from app.observability.metrics import Telemetry
from app.observability.middleware import RequestTelemetryMiddleware
from app.auth.tenants import Tenant, check_tenant_roles, load_tenants
from app.whatsapp.operations import WhatsAppOperations
from app.whatsapp.webhook import PHONE_NUMBER_ID_PATTERN

load_dotenv(ROOT / '.env')


def create_app(
    db_path=None, mode=None, *, postgres_dsn: str | None = None, postgres_schema: str = POSTGRES_SCHEMA,
    tenant: Tenant | None = None,
):
    if tenant is None:
        supabase_auth = load_supabase_admin_auth()
        schedule, catalog = load_business_profile()
        name = None
    else:
        supabase_auth = load_supabase_admin_auth(user_ids=tenant.admin_user_ids)
        if supabase_auth is None:
            raise ValueError('Tenant mode requires Supabase admin authentication.')
        name = tenant.name
        schedule = load_schedule(tenant.schedule_path)
        catalog = load_catalog(tenant.catalog_path)
        postgres_dsn, postgres_schema = tenant.dsn, tenant.schema

    customer_auth = load_supabase_customer_auth(user_ids=tenant.customer_user_ids if tenant else None)
    admin_token = load_admin_token() if supabase_auth is None else None
    admin_mode = 'token' if admin_token is not None else 'none'
    if supabase_auth is not None:
        admin_mode = 'supabase'
    if customer_auth is not None and admin_mode == 'none':
        raise ValueError('BARBER_CUSTOMER_AUTH_MODE requires configured admin authentication.')
    conversations = create_conversations(db_path, mode, schedule=schedule, catalog=catalog, business_name=name,
                                         postgres_dsn=postgres_dsn, postgres_schema=postgres_schema,
                                         use_saved_profile=tenant is None)
    store = conversations.store
    whatsapp_phone = os.getenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', '')
    whatsapp_operations = None
    if tenant is None and admin_mode != 'none' and re.fullmatch(PHONE_NUMBER_ID_PATTERN, whatsapp_phone):
        whatsapp_operations = WhatsAppOperations(store, whatsapp_phone)
    app=FastAPI(title='Barber AI MVP',version='0.1.0')
    metrics = Telemetry()
    configure_logging()
    app.add_middleware(RequestTelemetryMiddleware, telemetry=metrics)

    register_routes(
        app, conversations, metrics,
        admin_mode=admin_mode, admin_token=admin_token,
        supabase_auth=supabase_auth, customer_auth=customer_auth,
        whatsapp_phone=whatsapp_phone, whatsapp_operations=whatsapp_operations,
    )
    return app


def create_application() -> FastAPI:
    manifest = os.getenv('BARBER_TENANTS_PATH')
    if not manifest:
        return create_app()
    tenants = load_tenants(Path(manifest))
    if load_supabase_admin_auth(user_ids=tenants[0].admin_user_ids) is None:
        raise ValueError('Tenant mode requires Supabase admin authentication.')
    check_tenant_roles(tenants)
    router = FastAPI(title='Barber AI tenants', docs_url=None, redoc_url=None, openapi_url=None)
    for tenant in tenants:
        router.mount(f'/t/{tenant.slug}', create_app(tenant=tenant))
    return router


app=create_application()
