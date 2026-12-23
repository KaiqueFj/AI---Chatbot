from datetime import datetime
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from app.booking.store import BookingStore
from app.main import create_app
from app.whatsapp.outbox import HELD_READY_AT, HELD_REVIEW_LIMIT, PermanentDeliveryError, WhatsAppOutbox


ENDPOINT = '/api/admin/whatsapp-held'
TOKEN = 'synthetic-admin-token-for-held-review'
HEADERS = {'Authorization': f'Bearer {TOKEN}'}
PRIVATE_RECIPIENT = 'BR.synthetic-private-recipient'
PRIVATE_REPLY = 'Synthetic reply content that must stay private.'
PHONE = '990000000000001'
OTHER_PHONE = '990000000000002'


def local_client(app, *, host='127.0.0.1'):
    return TestClient(app, base_url='http://127.0.0.1', client=(host, 50000))


def add_reply(store, *, receipt=True, phone=PHONE):
    session_id, request_id = str(uuid4()), str(uuid4())
    with store.connect(write=True) as db:
        if receipt:
            db.execute(
                """INSERT INTO chat_receipts (session_id, request_id, message_hash, reply, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (session_id, request_id, 'a' * 64, PRIVATE_REPLY, '2030-06-03T12:00:00+00:00'),
            )
        WhatsAppOutbox.enqueue(
            db, PRIVATE_REPLY, session_id=session_id, request_id=request_id,
            phone_number_id=phone, recipient_kind='business_scoped_id', recipient=PRIVATE_RECIPIENT,
        )


def hold_next_reply(store):
    def rejected(_delivery):
        raise PermanentDeliveryError('synthetic rejection')

    assert WhatsAppOutbox(store).dispatch_one(rejected) == 'held'


def test_held_api_is_disabled_when_admin_auth_is_unconfigured(tmp_path):
    app = create_app(tmp_path / 'unprotected.db', 'demo')
    with local_client(app) as client:
        assert client.get(ENDPOINT).status_code == 404


def test_token_protected_held_api_shows_metadata_and_only_permanent_failures(tmp_path, monkeypatch):
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', TOKEN)
    monkeypatch.setenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', PHONE)
    path = tmp_path / 'protected.db'
    app = create_app(path, 'demo')
    store = BookingStore(path)
    add_reply(store)
    hold_next_reply(store)
    add_reply(store, phone=OTHER_PHONE)
    hold_next_reply(store)
    add_reply(store)

    with local_client(app) as client:
        assert client.get(ENDPOINT).status_code == 401
        assert client.get(ENDPOINT, headers={**HEADERS, 'Origin': 'http://other.invalid'}).status_code == 403
        response = client.get(ENDPOINT, headers=HEADERS)
        assert response.status_code == 200
        assert response.headers['cache-control'] == 'no-store'
        assert response.json() == {'total': 1, 'replies': [{'id': 1, 'queued_at': '2030-06-03T12:00:00+00:00'}]}
        assert PRIVATE_RECIPIENT not in response.text
        assert PRIVATE_REPLY not in response.text
        assert PHONE not in response.text and OTHER_PHONE not in response.text
        assert client.get('/api/admin/whatsapp', headers=HEADERS).json()['held_outbound'] == 1
    with local_client(app, host='192.0.2.9') as remote:
        assert remote.get(ENDPOINT, headers=HEADERS).status_code == 403

    with store.connect() as db:
        rows = db.execute('SELECT ready_at, reply FROM whatsapp_outbox ORDER BY id').fetchall()
        assert [(row['ready_at'], row['reply']) for row in rows] == [
            (HELD_READY_AT, PRIVATE_REPLY), (HELD_READY_AT, PRIVATE_REPLY), (0, PRIVATE_REPLY),
        ]
    monkeypatch.setenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', '')
    with local_client(create_app(path, 'demo')) as unconfigured:
        response = unconfigured.get(ENDPOINT, headers=HEADERS)
        assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
        assert response.json() == {'total': 0, 'replies': []}


def test_supabase_held_review_requires_an_admin_allowlist_entry(tmp_path, monkeypatch):
    admin_id, customer_id = str(uuid4()), str(uuid4())
    monkeypatch.setenv('BARBER_ADMIN_AUTH_MODE', 'supabase')
    monkeypatch.setenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', PHONE)
    monkeypatch.setenv('BARBER_ADMIN_USER_IDS', admin_id)
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_URL', 'https://syntheticref123.supabase.co')
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_KEY', 'sb_publishable_synthetic_held_test')

    def auth(request):
        token = request.headers['authorization'].removeprefix('Bearer ')
        user_ids = {'synthetic.admin.signature': admin_id, 'synthetic.customer.signature': customer_id}
        return httpx.Response(200, json={'id': user_ids[token], 'email_confirmed_at': '2030-01-01T00:00:00Z'})

    monkeypatch.setattr('app.auth.admin.supabase_client',
                        lambda: httpx.Client(transport=httpx.MockTransport(auth)))
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        assert client.get(ENDPOINT, headers={'Authorization': 'Bearer synthetic.customer.signature'}).status_code == 403
        response = client.get(ENDPOINT, headers={'Authorization': 'Bearer synthetic.admin.signature'})
        assert response.status_code == 200
        assert response.json() == {'total': 0, 'replies': []}


def test_held_review_reports_a_bounded_oldest_first_view_even_when_receipts_are_missing(tmp_path):
    store = BookingStore(tmp_path / 'bounded.db')
    for _ in range(HELD_REVIEW_LIMIT + 2):
        add_reply(store, receipt=False)
    add_reply(store, phone=OTHER_PHONE)
    with store.connect(write=True) as db:
        db.execute('UPDATE whatsapp_outbox SET ready_at = ?', (HELD_READY_AT,))

    total, replies = WhatsAppOutbox(store).held_for_review(phone_number_id=PHONE)
    assert total == HELD_REVIEW_LIMIT + 2
    assert replies == [{'id': item_id, 'queued_at': None} for item_id in range(1, HELD_REVIEW_LIMIT + 1)]
    assert WhatsAppOutbox(store).held_for_review(phone_number_id=OTHER_PHONE)[0] == 1


def test_restricted_postgres_login_can_review_only_held_metadata(postgres_runtime, monkeypatch):
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', TOKEN)
    monkeypatch.setenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', PHONE)
    _, schema, dsn = postgres_runtime
    store = BookingStore(postgres_dsn=dsn, postgres_schema=schema)
    add_reply(store)
    hold_next_reply(store)
    app = create_app(mode='demo', postgres_dsn=dsn, postgres_schema=schema)
    with local_client(app) as client:
        response = client.get(ENDPOINT, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()['total'] == 1
    entry, = response.json()['replies']
    assert entry.keys() == {'id', 'queued_at'}
    assert datetime.fromisoformat(entry['queued_at']).isoformat() == '2030-06-03T12:00:00+00:00'
    assert PRIVATE_REPLY not in response.text
