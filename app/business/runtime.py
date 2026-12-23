"""Build the conversation service used by the dashboard and WhatsApp."""

import os
from pathlib import Path

from app.agent import Agent
from app.booking.store import BookingStore
from app.business.profile import BusinessProfile, read_profile
from app.business.catalog import Catalog, load_catalog
from app.dialogue.conversation import ConversationStore
from app.persistence.database import POSTGRES_SCHEMA
from app.business.schedule import ScheduleSettings, load_schedule
from app.auth.tenants import tenant_schema


ROOT = Path(__file__).resolve().parents[2]


def load_business_profile() -> tuple[ScheduleSettings, Catalog]:
    return (
        load_schedule(os.getenv('BUSINESS_SCHEDULE_PATH')),
        load_catalog(os.getenv('BUSINESS_CATALOG_PATH')),
    )


def create_conversations(
    db_path: str | Path | None = None, mode: str | None = None, *,
    schedule: ScheduleSettings, catalog: Catalog, business_name: str | None = None,
    postgres_dsn: str | None = None, postgres_schema: str = POSTGRES_SCHEMA,
    whatsapp_format: bool = False,
    use_saved_profile: bool = False,
) -> ConversationStore:
    mode = mode or os.getenv('AI_MODE', 'demo').lower()
    if mode not in {'demo', 'ollama', 'openai'}:
        raise ValueError('AI_MODE must be demo, ollama or openai')
    history_setting = os.getenv('CONVERSATION_HISTORY_ENABLED', '0')
    if history_setting not in {'0', '1'}:
        raise ValueError('CONVERSATION_HISTORY_ENABLED must be 0 or 1')
    configured_schema = None
    if postgres_dsn is None and db_path is None:
        postgres_dsn = os.getenv('BARBER_POSTGRES_DSN') or None
        configured_schema = os.getenv('BARBER_POSTGRES_SCHEMA')
        if configured_schema:
            if not postgres_dsn or os.getenv('DB_PATH') or not use_saved_profile:
                raise ValueError('BARBER_POSTGRES_SCHEMA requires single-shop PostgreSQL without DB_PATH.')
            slug = configured_schema.removeprefix('barber_tenant_').replace('_', '-')
            if configured_schema != POSTGRES_SCHEMA and (
                not slug or tenant_schema(slug) != configured_schema
            ):
                raise ValueError('Invalid BARBER_POSTGRES_SCHEMA.')
            postgres_schema = configured_schema
    if postgres_dsn is None and db_path is None:
        db_path = os.getenv('DB_PATH', str(ROOT / 'data' / 'appointments.db'))
    store = BookingStore(db_path, schedule=schedule, catalog=catalog,
                         postgres_dsn=postgres_dsn, postgres_schema=postgres_schema)
    if use_saved_profile:
        with store.connect() as db:
            revision, profile = read_profile(db, BusinessProfile(catalog=catalog, schedule=schedule))
        if configured_schema and (not revision or not profile.catalog.business_name):
            raise ValueError('BARBER_POSTGRES_SCHEMA requires a saved profile with a business name.')
        store.catalog, store.schedule = profile.catalog, profile.schedule
        store.business_profile_revision = revision
    return ConversationStore(store, Agent(store, mode, business_name=business_name, whatsapp_format=whatsapp_format),
                             history_enabled=history_setting == '1')
