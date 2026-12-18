from datetime import datetime
from uuid import uuid4

import httpx
import pytest

from app import development_database
from app.booking import BookingError, BookingStore
from app.main import create_app
from app.seed_development import seed_development
from app.whatsapp_runtime import create_app as create_webhook
from app.whatsapp_webhook_rehearsal import rehearse_development
from test_supabase_admin_auth import ACCESS_TOKEN, PASSWORD, configure_supabase, mock_supabase
from test_whatsapp_runtime import post, recorded_submission, wait_until


PROFILE = '/api/admin/business-profile'
ADMIN = {'Authorization': f'Bearer {ACCESS_TOKEN}'}


@pytest.fixture
def development(postgres, monkeypatch):
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    from app.postgres_migrations import migrate
    from app.postgres_roles import provision_runtime_role

    connect, schema, owner_dsn = postgres
    role, password = f'{schema}_app', uuid4().hex
    with connect() as db:
        migrate(db, schema)
        provision_runtime_role(db, password, role=role, schema=schema)
    dsn = make_conninfo(owner_dsn, user=role, password=password)
    monkeypatch.setattr(development_database, 'DEV_SCHEMA', schema)
    monkeypatch.setenv('BARBER_POSTGRES_DEV_DSN', dsn)
    monkeypatch.setenv('BARBER_POSTGRES_DSN', 'invalid-if-used')
    monkeypatch.setenv('AI_MODE', 'demo')
    monkeypatch.setenv('DB_PATH', '')
    monkeypatch.setattr('app.seed_development.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.now', lambda: datetime(2030, 6, 3, 8))
    try:
        yield BookingStore(None, postgres_dsn=dsn, postgres_schema=schema), owner_dsn
    finally:
        with connect() as db, db.transaction():
            db.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
            db.execute(sql.SQL('DROP ROLE {}').format(sql.Identifier(role)))


def test_development_rejects_owner_and_existing_data(development, monkeypatch):
    store, owner_dsn = development
    with monkeypatch.context() as patch:
        patch.setenv('BARBER_POSTGRES_DEV_DSN', owner_dsn)
        with pytest.raises(ValueError, match='dedicated restricted role'):
            seed_development()
    with pytest.raises(ValueError, match='Supabase admin authentication'):
        create_app()
    with pytest.raises(ValueError, match='Load the Studio John Moraes development profile'):
        rehearse_development()
    with store.connect(write=True) as db:
        db.execute("INSERT INTO chat_drafts (session_id, state) VALUES ('existing', '{}')")
    with pytest.raises(ValueError, match='already contains data'):
        seed_development()
    assert store.list() == []


def test_development_rejects_login_with_access_to_another_tenant(development):
    import psycopg
    from psycopg import sql

    _, owner_dsn = development
    schema = sql.Identifier(f'barber_tenant_{uuid4().hex}')
    role = sql.Identifier(f'{development_database.DEV_SCHEMA}_app')
    with psycopg.connect(owner_dsn, autocommit=True) as db:
        db.execute(sql.SQL('CREATE SCHEMA {}').format(schema))
        try:
            db.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(schema, role))
            with pytest.raises(ValueError, match='dedicated restricted role'):
                development_database.development_database()
        finally:
            db.execute(sql.SQL('DROP SCHEMA {}').format(schema))


def test_dashboard_restart_and_signed_whatsapp_use_the_seeded_postgres_profile(development, monkeypatch, local_client):
    store, _ = development
    configure_supabase(monkeypatch)
    mock_supabase(monkeypatch)
    assert seed_development() is True
    assert seed_development() is False
    initial_appointments = store.list()
    assert sorted(row['status'] for row in initial_appointments) == ['cancelled', 'confirmed', 'confirmed']
    public_appointments = [{key: value for key, value in row.items() if key != 'customer_id'}
                           for row in initial_appointments]

    with local_client(create_app()) as dashboard:
        assert dashboard.get(PROFILE).status_code == 401
        assert dashboard.get('/api/appointments').status_code == 401
        signed_in = dashboard.post('/api/admin/sign-in', json={'email': 'admin@example.test', 'password': PASSWORD})
        assert signed_in.json() == {'access_token': ACCESS_TOKEN}
        assert dashboard.get('/api/appointments', headers=ADMIN).json()['appointments'] == public_appointments
        original = dashboard.get(PROFILE, headers=ADMIN).json()
        assert original['active_revision'] == 1
        profile = original['profile']
        assert profile['catalog']['business_name'] == 'Studio John Moraes'
        assert profile['catalog']['faqs'] and profile['catalog']['professionals']
        assert profile['schedule']['opens_at'] == '09:00'
        profile['catalog']['services']['corte_feminino']['price'] = 117
        saved = dashboard.put(PROFILE, headers=ADMIN, json={'revision': 1, **profile})
        assert saved.json() == {'revision': 2, 'active_revision': 1}

    with local_client(create_app()) as restarted:
        assert restarted.get(PROFILE, headers=ADMIN).json() == {'revision': 2, 'active_revision': 2, 'profile': profile}
        assert restarted.get('/api/appointments', headers=ADMIN).json()['appointments'] == public_appointments
    assert seed_development() is False

    with pytest.raises(ValueError, match='mocked Meta transport'):
        create_webhook()
    assert rehearse_development() == 2
    with store.connect() as db:
        rows = db.execute('SELECT status FROM whatsapp_inbox').fetchall()
        assert rows == [{'status': 'completed'}]
    assert store.list() == initial_appointments


def test_test_channel_refuses_fallback_and_implicit_live_transport(monkeypatch):
    monkeypatch.setenv('BARBER_POSTGRES_DSN', 'shared')
    with pytest.raises(ValueError, match='BARBER_POSTGRES_DEV_DSN'):
        create_webhook(development_test_channel=True)
    monkeypatch.setenv('BARBER_POSTGRES_DEV_DSN', 'restricted')
    with pytest.raises(ValueError, match='BARBER_POSTGRES_DEV_DSN'):
        create_webhook(development_test_channel=True)
    with pytest.raises(ValueError, match='mocked Meta transport'):
        create_webhook()


def test_signed_booking_visible_in_development_dashboard_after_restart(development, monkeypatch, local_client):
    from test_whatsapp_runtime import APP_SECRET, PHONE_ID, VERIFY_TOKEN

    store, _ = development
    configure_supabase(monkeypatch)
    mock_supabase(monkeypatch)
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.delenv('BARBER_POSTGRES_DSN')
    monkeypatch.setenv('PYTHON_DOTENV_DISABLED', '1')
    for key, value in dict(ENABLED='1', API_VERSION='v27.0', PHONE_NUMBER_ID=PHONE_ID,
                           APP_SECRET=APP_SECRET, ACCESS_TOKEN='fake', VERIFY_TOKEN=VERIFY_TOKEN,
                           IDENTITY_KEY='ab' * 32, WHISPER_MODEL_PATH='').items():
        monkeypatch.setenv('BARBER_WHATSAPP_' + key, value)
    sends = []

    def mock_meta(request):
        sends.append(request)
        return httpx.Response(200, json={'messages': [{'id': f'wamid.response-{len(sends)}'}]})

    def channel():
        return create_webhook(development_test_channel=True, transport=httpx.MockTransport(mock_meta))

    with pytest.raises(ValueError, match='Load the Studio'):
        channel()
    assert seed_development()
    initial = len(store.list())
    with local_client(create_app()) as dashboard, local_client(channel()) as webhook:
        assert dashboard.get('/api/appointments').status_code == 401
        assert post(webhook, 'wamid.ask', 'Quero corte feminino amanhã às 10h com John').status_code == 200
        wait_until(lambda: recorded_submission(store, 'wamid.response-1'), timeout=15)
        assert len(store.list()) == initial
        assert post(webhook, 'wamid.confirm', 'sim', reply_to='wamid.response-1').status_code == 200
        wait_until(lambda: recorded_submission(store, 'wamid.response-2'), timeout=15)
        rows = dashboard.get('/api/appointments', headers=ADMIN).json()['appointments']
        assert len(rows) == initial + 1
        booking, = [row for row in rows if row['start_at'] == '2030-06-04T10:00:00']
        assert (booking['status'], booking['service'], booking['professional']) == ('confirmed', 'corte_feminino', 'John')
    with local_client(channel()) as restarted, local_client(create_app()) as dashboard:
        assert post(restarted, 'wamid.confirm', 'sim', reply_to='wamid.response-1').status_code == 200
        assert dashboard.get('/api/appointments', headers=ADMIN).json()['appointments'] == rows
    with store.connect() as db:
        assert db.execute('SELECT count(*) AS n FROM whatsapp_inbox').fetchone()['n'] == 2
    assert len(sends) == 2


def test_seed_rolls_back_when_a_requested_date_is_outside_the_booking_horizon(development):
    store, _ = development
    with pytest.raises(BookingError):
        seed_development(on_or_after=datetime(2031, 1, 1).date())
    assert store.list() == []
