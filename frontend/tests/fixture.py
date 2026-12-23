"""Run the actual dashboard API in offline mode with fictional, disposable data."""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
PHONE_ID = '123456789'
DEMO_SESSION = '6dcaf51a-dc06-409e-b515-b087d3292df7'
TOKEN = 'dashboard_acceptance_fictional_token_2026'


def seed(path: str) -> None:
    from app.booking.store import BookingStore, now
    from app.dialogue.handoff import HandoffStore
    from app.whatsapp.outbox import HELD_READY_AT

    today = now().date()
    monday = today - timedelta(days=today.weekday())
    timestamp = int(time())
    store = BookingStore(path)

    def appointment(day, hour, minutes, service, professional, price, status):
        start = datetime.combine(day, datetime.min.time()).replace(hour=hour)
        end = start + timedelta(minutes=minutes)
        return (DEMO_SESSION, service, professional, start.isoformat(), end.isoformat(), price, status)

    with store.connect(write=True) as db:
        db.executemany(
            '''INSERT INTO appointments(customer_id, service, professional, start_at, end_at, price, status)
               VALUES (?, ?, ?, ?, ?, ?, ?)''',
            [
                appointment(today, 10, 60, 'corte_feminino', 'Camila', 95, 'confirmed'),
                appointment(today, 13, 30, 'franja', 'Bruna', 35, 'cancelled'),
                appointment(monday + timedelta(days=(today.weekday() + 2) % 7), 15, 30, 'franja', 'Bruna', 35, 'confirmed'),
            ],
        )
        for index, (session, state, ready, failure) in enumerate([
            ('wa:fictional-operator', 'delivered', 0, None),
            ('wa:fictional-queue', None, HELD_READY_AT, 'provider_rejected'),
        ]):
            db.execute(
                '''INSERT INTO whatsapp_outbox(session_id, request_id, phone_number_id, recipient_kind, recipient,
                       reply, delivery_state, ready_at, created_at, updated_at, expires_at, failure_reason)
                   VALUES (?, ?, ?, 'wa_id', '5500000000000', 'Fictício', ?, ?, ?, ?, ?, ?)''',
                (session, 'fixture-' + str(index), PHONE_ID, state, ready, timestamp, timestamp, timestamp + 3600, failure),
            )
        HandoffStore(store).request(db, 'wa:fictional-operator')
        db.execute(
            '''INSERT INTO whatsapp_inbox(phone_number_id, message_id, session_id, request_id, message_type,
                   status, attempts, ready_at, created_at, updated_at, payload, failure_reason)
               VALUES (?, 'fictional-inbox', 'wa:fictional-failure', 'fixture-failed', 'text',
                   'failed', 2, ?, ?, ?, '{}', 'processing_error')''',
            (PHONE_ID, timestamp, timestamp, timestamp),
        )


def run() -> None:
    with TemporaryDirectory(prefix='atendeflow-dashboard-') as directory:
        db_path = str(Path(directory) / 'acceptance.sqlite')
        for name in list(os.environ):
            if name.startswith(('BARBER_', 'SUPABASE_', 'OPENAI_', 'DATABASE_', 'DD_')):
                os.environ.pop(name)
        os.environ.update(
            PYTHON_DOTENV_DISABLED='1',
            AI_MODE='demo',
            DB_PATH=db_path,
            BUSINESS_SCHEDULE_PATH=str(ROOT / 'examples' / 'barbershop_profile' / 'schedule.json'),
            BUSINESS_CATALOG_PATH=str(ROOT / 'examples' / 'barbershop_profile' / 'catalog.json'),
            CONVERSATION_HISTORY_ENABLED='1',
            BARBER_ADMIN_TOKEN=TOKEN,
            BARBER_WHATSAPP_PHONE_NUMBER_ID=PHONE_ID,
        )
        seed(db_path)
        import uvicorn

        from fastapi import FastAPI
        from app.main import app, create_app

        # Exercise path routing with independent stores. PostgreSQL tests cover real tenant roles.
        router = FastAPI()
        for slug in ('alpha', 'beta'):
            os.environ['BARBER_ADMIN_TOKEN'] = TOKEN + '_' + slug
            router.mount('/t/' + slug, create_app(str(Path(directory) / (slug + '.sqlite')), mode='demo'))
        os.environ['BARBER_ADMIN_TOKEN'] = TOKEN
        router.mount('/', app)
        uvicorn.run(router, host='127.0.0.1', port=8765, proxy_headers=False)


if __name__ == '__main__':
    run()
