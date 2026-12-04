import json
from datetime import datetime
from time import monotonic, sleep

import httpx
import pytest
from fastapi.testclient import TestClient

from app.booking import BookingStore
from app.main import create_app as create_panel
from app.whatsapp_outbox import WhatsAppOutbox
from app.whatsapp_runtime import WhatsAppSettings, create_app
from app.whatsapp_webhook_rehearsal import signed_message


PHONE_ID = '990000000000001'
VERIFY_TOKEN = 'synthetic-verify-token-for-whatsapp'
APP_SECRET = 'synthetic-app-secret'
ACCESS_TOKEN = 'synthetic-access-token'
ADMIN_TOKEN = 'synthetic-admin-token-for-runtime'
ENDPOINT = '/webhooks/whatsapp'


@pytest.fixture
def runtime_env(tmp_path, monkeypatch):
    db_path = tmp_path / 'shared.db'
    env = {
        'DB_PATH': str(db_path),
        'AI_MODE': 'demo',
        'BUSINESS_CATALOG_PATH': 'examples/barbershop_profile/catalog.json',
        'BUSINESS_SCHEDULE_PATH': 'examples/barbershop_profile/schedule.json',
        'BARBER_ADMIN_TOKEN': ADMIN_TOKEN,
        'BARBER_WHATSAPP_ENABLED': '1',
        'BARBER_WHATSAPP_PHONE_NUMBER_ID': PHONE_ID,
        'BARBER_WHATSAPP_API_VERSION': 'v27.0',
        'BARBER_WHATSAPP_APP_SECRET': APP_SECRET,
        'BARBER_WHATSAPP_ACCESS_TOKEN': ACCESS_TOKEN,
        'BARBER_WHATSAPP_VERIFY_TOKEN': VERIFY_TOKEN,
        'BARBER_WHATSAPP_IDENTITY_KEY': 'ab' * 32,
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    def monday():
        return datetime(2030, 6, 3, 8)

    monkeypatch.setattr('app.agent.now', monday)
    monkeypatch.setattr('app.booking.now', monday)
    return db_path


@pytest.mark.parametrize(('setting', 'value', 'error'), [
    ('BARBER_WHATSAPP_ENABLED', '', 'BARBER_WHATSAPP_ENABLED'),
    ('BARBER_WHATSAPP_ACCESS_TOKEN', '', 'BARBER_WHATSAPP_ACCESS_TOKEN'),
    ('BARBER_WHATSAPP_API_VERSION', 'https://invalid-secret-value', 'BARBER_WHATSAPP_API_VERSION'),
    ('BARBER_WHATSAPP_IDENTITY_KEY', 'abc', 'BARBER_WHATSAPP_IDENTITY_KEY'),
    ('BARBER_TENANTS_PATH', 'tenants.json', 'single-shop'),
    ('DB_PATH', '', 'DB_PATH or BARBER_POSTGRES_DSN'),
    ('BARBER_POSTGRES_DSN', 'ambiguous', 'DB_PATH or BARBER_POSTGRES_DSN'),
])
def test_invalid_runtime_configuration_fails_before_database_creation(runtime_env, monkeypatch, setting, value, error):
    monkeypatch.setenv(setting, value)
    with pytest.raises(ValueError, match=error) as rejected:
        create_app()
    assert not runtime_env.exists()
    assert not value or value not in str(rejected.value)


def local_client(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def post(client, message_id, text, phone_number_id=PHONE_ID):
    body, signature = signed_message(APP_SECRET.encode(), phone_number_id, message_id, text)
    return client.post(ENDPOINT, content=body, headers={'X-Hub-Signature-256': signature})


def wait_until(predicate):
    deadline = monotonic() + 5
    while not predicate():
        if monotonic() >= deadline:
            pytest.fail('The WhatsApp worker did not reach the expected state')
        sleep(0.01)


def test_launcher_and_private_panel_share_booking_and_held_reply_state(runtime_env, caplog):
    sends = []
    panel = create_panel()
    admin = {'Authorization': f'Bearer {ADMIN_TOKEN}'}
    store = BookingStore(runtime_env)
    with store.connect(write=True) as db:
        WhatsAppOutbox.enqueue(
            db, 'Synthetic reply for a different sender', session_id='other-phone', request_id='other-request',
            phone_number_id='990000000000009', recipient_kind='phone', recipient='5511990000000',
        )

    def mock_meta(request):
        assert request.url == f'https://graph.facebook.com/v27.0/{PHONE_ID}/messages'
        assert request.headers['authorization'] == f'Bearer {ACCESS_TOKEN}'
        sends.append(json.loads(request.content)['text']['body'])
        if len(sends) == 2:
            return httpx.Response(400, json={'error': {'code': 131047}})
        return httpx.Response(200, json={'messages': [{'id': 'wamid.synthetic-runtime-accepted'}]})

    secrets = repr(WhatsAppSettings.from_environment())
    assert all(value not in secrets for value in (APP_SECRET, ACCESS_TOKEN, VERIFY_TOKEN))
    with local_client(panel) as dashboard:
        with local_client(create_app(transport=httpx.MockTransport(mock_meta))) as webhook:
            for path in ('/', '/docs', '/openapi.json', '/metrics', '/api/chat', '/api/appointments',
                         '/api/admin/whatsapp-held'):
                assert webhook.get(path).status_code == 404
            assert dashboard.get(ENDPOINT).status_code == 404
            params = {
                'hub.mode': 'subscribe', 'hub.verify_token': VERIFY_TOKEN, 'hub.challenge': '12345',
            }
            challenge = webhook.get(ENDPOINT, params=params)
            assert challenge.status_code == 200 and challenge.text == '12345'
            trailing_slash = webhook.get(ENDPOINT + '/', params=params, follow_redirects=False)
            assert trailing_slash.status_code == 404 and 'location' not in trailing_slash.headers
            assert post(webhook, 'wamid.foreign', 'Qual o preço?', '990000000000009').status_code == 200
            assert post(webhook, 'wamid.request', 'Quero combo premium amanhã às 10h com Pedro').status_code == 200
            wait_until(lambda: len(sends) == 1)
            assert 'R$ 80 (60 min)' in sends[0]
            assert dashboard.get('/api/appointments', headers=admin).json() == {'appointments': []}
            assert post(webhook, 'wamid.confirm', 'sim').status_code == 200
            booking, = dashboard.get('/api/appointments', headers=admin).json()['appointments']
            assert (booking['service'], booking['price'], booking['status']) == ('corte_barba_sobrancelha', 80, 'confirmed')

            def held():
                return dashboard.get('/api/admin/whatsapp-held', headers=admin).json()['total']

            wait_until(lambda: held() == 1)
            assert dashboard.get('/api/admin/whatsapp-held').status_code == 401

        with local_client(create_app(transport=httpx.MockTransport(mock_meta))) as restarted:
            assert post(restarted, 'wamid.confirm', 'sim').status_code == 200
            assert post(restarted, 'wamid.after-restart', 'Quanto custa o combo premium?').status_code == 200
            wait_until(lambda: len(sends) == 3)
            assert sends[-1] == 'Corte, barba e sobrancelha: R$ 80 (60 min).'
            assert dashboard.get('/api/appointments', headers=admin).json() == {'appointments': [booking]}

    assert all(value not in caplog.text for value in (APP_SECRET, ACCESS_TOKEN, VERIFY_TOKEN, 'wamid.confirm'))
    with store.connect() as db:
        untouched = db.execute("SELECT ready_at FROM whatsapp_outbox WHERE session_id = 'other-phone'").fetchone()
    assert untouched is not None and untouched['ready_at'] == 0
