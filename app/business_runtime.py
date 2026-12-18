"""Build the conversation service used by the dashboard and WhatsApp."""

import os
from pathlib import Path

from .agent import Agent
from .booking import BookingStore
from .business_profile import BusinessProfile, read_profile
from .catalog import Catalog, load_catalog
from .conversation import ConversationStore
from .database import POSTGRES_SCHEMA
from .development_database import development_database
from .schedule import ScheduleSettings, load_schedule


ROOT = Path(__file__).resolve().parent.parent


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
    if postgres_dsn is None and db_path is None:
        development = development_database()
        if development is not None:
            postgres_dsn, postgres_schema = development.dsn, development.schema
        else:
            postgres_dsn = os.getenv('BARBER_POSTGRES_DSN') or None
    if postgres_dsn is None and db_path is None:
        db_path = os.getenv('DB_PATH', str(ROOT / 'data' / 'appointments.db'))
    store = BookingStore(db_path, schedule=schedule, catalog=catalog,
                         postgres_dsn=postgres_dsn, postgres_schema=postgres_schema)
    if use_saved_profile:
        with store.connect() as db:
            revision, profile = read_profile(db, BusinessProfile(catalog=catalog, schedule=schedule))
        store.catalog, store.schedule = profile.catalog, profile.schedule
        store.business_profile_revision = revision
    return ConversationStore(store, Agent(store, mode, business_name=business_name, whatsapp_format=whatsapp_format),
                             history_enabled=history_setting == '1')
