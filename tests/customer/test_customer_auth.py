from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import admin as admin_auth
from app.booking.store import BookingStore
from app.main import create_app


USER_ONE = '62db9823-64fc-4e18-90d6-298d66d038a1'
USER_TWO = 'b0b66daf-c06b-401a-a717-08a7279e9a15'
TOKEN_ONE = 'customer-one.header.signature'
TOKEN_TWO = 'customer-two.header.signature'
UNCONFIRMED_TOKEN = 'customer-pending.header.signature'
API_KEY = 'sb_publishable_synthetic_customer_test_key_123456'
PASSWORD = 'synthetic-customer-password'
ADMIN_TOKEN = 'synthetic_local_admin_test_token_012345'


def configure_customer_auth(monkeypatch):
    monkeypatch.setenv('BARBER_CUSTOMER_AUTH_MODE', 'supabase')
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_URL', 'https://syntheticref123.supabase.co')
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_KEY', API_KEY)
    monkeypatch.setenv('BARBER_ADMIN_AUTH_MODE', '')
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', ADMIN_TOKEN)


def customer_provider(monkeypatch, *, fail_user=False):
    users = {
        TOKEN_ONE: {'id': USER_ONE, 'email': 'one@example.test', 'email_confirmed_at': '2030-01-01T00:00:00Z'},
        TOKEN_TWO: {'id': USER_TWO, 'email': 'two@example.test', 'email_confirmed_at': '2030-01-01T00:00:00Z'},
        UNCONFIRMED_TOKEN: {'id': USER_ONE, 'email': 'pending@example.test', 'email_confirmed_at': None},
    }
    requests = []

    def handler(request):
        requests.append(request)
        assert request.url.host == 'syntheticref123.supabase.co'
        assert request.headers.get('apikey') == API_KEY
        if request.url.path.endswith('/token'):
            assert request.method == 'POST'
            assert request.url.params.get('grant_type') == 'password'
            credentials = request.read().decode()
            assert PASSWORD in credentials
            if 'one@example.test' in credentials:
                token = TOKEN_ONE
            elif 'two@example.test' in credentials:
                token = TOKEN_TWO
            else:
                token = UNCONFIRMED_TOKEN
            return httpx.Response(200, json={'access_token': token, 'refresh_token': 'must-not-be-returned'})
        assert request.url.path.endswith('/user')
        assert request.method == 'GET'
        token = request.headers.get('authorization', '').removeprefix('Bearer ')
        if fail_user:
            raise httpx.ConnectError('synthetic auth provider unavailable', request=request)
        if token not in users:
            return httpx.Response(401, json={'message': 'invalid synthetic token'})
        return httpx.Response(200, json=users[token])

    monkeypatch.setattr(admin_auth, 'supabase_client', lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return requests


def local_client(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def sign_in(client, email='one@example.test'):
    response = client.post('/api/customer/sign-in', json={'email': email, 'password': PASSWORD})
    return response


def test_customer_auth_requires_admin_protection(tmp_path, monkeypatch):
    configure_customer_auth(monkeypatch)
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', '')
    with pytest.raises(ValueError, match='requires configured admin authentication'):
        create_app(tmp_path / 'unprotected.db', 'demo')


def test_customer_auth_is_advertised_and_sign_in_requires_confirmed_email(tmp_path, monkeypatch):
    configure_customer_auth(monkeypatch)
    requests = customer_provider(monkeypatch)
    app = create_app(tmp_path / 'customer-auth.db', 'demo')
    with local_client(app) as client:
        business = client.get('/api/business')
        assert business.status_code == 200
        assert business.json()['customer_auth_required'] is True

        response = sign_in(client)
        assert response.status_code == 200, response.text
        assert response.json() == {'access_token': TOKEN_ONE}
        assert response.headers['cache-control'] == 'no-store'
        assert PASSWORD not in response.text
        assert 'refresh_token' not in response.text

        unconfirmed = sign_in(client, 'pending@example.test')
        assert unconfirmed.status_code == 403
        assert PASSWORD not in unconfirmed.text
        assert len([request for request in requests if request.url.path.endswith('/token')]) == 2


@pytest.mark.parametrize('path,payload', [
    ('/api/chat', {'session_id': '461932fa-9cbf-4c35-a9d3-a3a570bf1463', 'message': 'Oi'}),
    ('/api/customer/appointments', {'session_id': '461932fa-9cbf-4c35-a9d3-a3a570bf1463'}),
    ('/api/customer/conversation', {'session_id': '461932fa-9cbf-4c35-a9d3-a3a570bf1463'}),
])
def test_customer_routes_require_verified_bearer(tmp_path, monkeypatch, path, payload):
    configure_customer_auth(monkeypatch)
    customer_provider(monkeypatch)
    app = create_app(tmp_path / 'customer-auth.db', 'demo')
    with local_client(app) as client:
        assert client.post(path, json=payload).status_code == 401
        assert client.post(path, json=payload, headers={
            'Authorization': 'Bearer invalid-token',
        }).status_code == 401
        response = client.post(path, json=payload, headers={
            'Authorization': f'Bearer {UNCONFIRMED_TOKEN}',
        })
        assert response.status_code == 403


def test_chat_booking_and_customer_history_use_verified_identity_not_submitted_session(
    tmp_path, monkeypatch,
):
    configure_customer_auth(monkeypatch)
    customer_provider(monkeypatch)
    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    database = tmp_path / 'customer-booking.db'
    app = create_app(database, 'demo')
    submitted_session = str(uuid4())
    headers = {'Authorization': f'Bearer {TOKEN_ONE}'}

    with local_client(app) as client:
        proposal = client.post('/api/chat', headers=headers, json={
            'session_id': submitted_session,
            'message': 'Quero corte amanhã às 10h com Pedro',
        })
        assert proposal.status_code == 200, proposal.text
        assert '“sim”' in proposal.json()['reply']

        confirmed = client.post('/api/chat', headers=headers, json={
            'session_id': submitted_session,
            'message': 'sim',
            'request_id': str(uuid4()),
        })
        assert confirmed.status_code == 200, confirmed.text
        assert 'Agendamento confirmado' in confirmed.json()['reply']

        appointments = client.post('/api/customer/appointments', headers=headers, json={})
        assert appointments.status_code == 200, appointments.text
        own, = appointments.json()['appointments']
        assert own['start_at'] == '2030-06-04T10:00:00'
        assert own['status'] == 'confirmed'

        conversation = client.post('/api/customer/conversation', headers=headers, json={})
        assert conversation.status_code == 200, conversation.text
        assert len(conversation.json()['turns']) == 2
        assert submitted_session not in conversation.text

        assert client.get('/api/appointments').status_code == 401
        assert client.get('/api/appointments', headers=headers).status_code == 401
        admin = client.get('/api/appointments', headers={'Authorization': f'Bearer {ADMIN_TOKEN}'})
        assert admin.status_code == 200
        assert len(admin.json()['appointments']) == 1

        second_user = client.post('/api/customer/appointments', headers={
            'Authorization': f'Bearer {TOKEN_TWO}',
        }, json={})
        assert second_user.status_code == 200
        assert second_user.json()['appointments'] == []
        other_conversation = client.post('/api/customer/conversation', headers={
            'Authorization': f'Bearer {TOKEN_TWO}',
        }, json={})
        assert other_conversation.status_code == 200
        assert other_conversation.json()['turns'] == []

    store = BookingStore(database)
    assert [row['customer_id'] for row in store.list()] == [f'auth:{USER_ONE}']
    assert store.customer_history(submitted_session) == ([], None)


def test_customer_sign_in_and_identity_fail_closed_on_provider_errors(tmp_path, monkeypatch):
    configure_customer_auth(monkeypatch)
    customer_provider(monkeypatch, fail_user=True)
    app = create_app(tmp_path / 'customer-auth.db', 'demo')
    with local_client(app) as client:
        sign_in_response = sign_in(client)
        assert sign_in_response.status_code == 503
        assert PASSWORD not in sign_in_response.text
        protected_response = client.post('/api/customer/appointments', json={}, headers={
            'Authorization': f'Bearer {TOKEN_ONE}',
        })
        assert protected_response.status_code == 503
        assert PASSWORD not in protected_response.text


@pytest.mark.parametrize('payload', [
    {'email': 'one@example.test'},
    {'email': 'one@example.test', 'password': ''},
    {'email': 'bad-email', 'password': PASSWORD},
])
def test_malformed_customer_sign_in_redacts_password_and_never_authenticates(
    tmp_path, monkeypatch, payload,
):
    configure_customer_auth(monkeypatch)
    requests = customer_provider(monkeypatch)
    app = create_app(tmp_path / 'customer-auth.db', 'demo')
    with local_client(app) as client:
        response = client.post('/api/customer/sign-in', json=payload)
    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert not requests


def test_customer_auth_disabled_preserves_legacy_local_chat_and_history(tmp_path, monkeypatch):
    monkeypatch.setenv('BARBER_CUSTOMER_AUTH_MODE', '')
    monkeypatch.setenv('BARBER_ADMIN_AUTH_MODE', '')
    app = create_app(tmp_path / 'legacy-customer.db', 'demo')
    session = str(uuid4())
    with local_client(app) as client:
        chat = client.post('/api/chat', json={'session_id': session, 'message': 'Quero falar com atendente'})
        assert chat.status_code == 200
        history = client.post('/api/customer/conversation', json={'session_id': session})
        assert history.status_code == 200
