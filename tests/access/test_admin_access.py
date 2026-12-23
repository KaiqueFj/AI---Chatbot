import logging
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


TOKEN = 'synthetic-admin-token-' + 'a' * 32
ADMIN_ROUTES = [
    ('GET', '/api/admin/access', None),
    ('GET', '/api/appointments', None),
    ('GET', '/api/appointments/summary?week_start=2030-06-03', None),
    ('GET', '/api/handoffs', None),
    ('POST', '/api/handoffs/resolve', {'ticket_id': 999}),
    ('GET', '/metrics', None),
]


def make_app(tmp_path, monkeypatch, token):
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', token)
    return create_app(tmp_path / 'admin.db', 'demo')


def local_client(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def request(client, method, path, body=None, headers=None):
    return client.request(method, path, json=body, headers=headers)


@pytest.mark.parametrize('token', ['', None])
def test_empty_or_unset_admin_token_disables_admin_gate(tmp_path, monkeypatch, token):
    if token is None:
        monkeypatch.delenv('BARBER_ADMIN_TOKEN', raising=False)
    app = make_app(tmp_path, monkeypatch, token) if token is not None else create_app(tmp_path / 'admin.db', 'demo')
    with local_client(app) as client:
        business = client.get('/api/business')
        assert business.status_code == 200
        assert business.json()['admin_auth_required'] is False
        assert TOKEN not in business.text
        assert client.get('/api/appointments').status_code == 200
        assert client.get('/metrics').status_code == 200
        assert client.get('/api/admin/access').status_code == 204


@pytest.mark.parametrize('path', ['/api/appointments', '/metrics'])
@pytest.mark.parametrize(('base_url', 'peer', 'origin'), [
    ('http://127.0.0.1', '192.0.2.1', None),
    ('http://dashboard.example', '127.0.0.1', None),
    ('http://127.0.0.1', '127.0.0.1', 'https://untrusted.example'),
])
def test_demo_admin_reads_require_loopback_and_same_origin(tmp_path, monkeypatch, path, base_url, peer, origin):
    app = make_app(tmp_path, monkeypatch, '')
    headers = {'Origin': origin} if origin is not None else None
    with TestClient(app, base_url=base_url, client=(peer, 50000)) as client:
        response = client.get(path, headers=headers)
    assert response.status_code == 403


@pytest.mark.parametrize('length', [32, 128])
def test_url_safe_token_boundaries_enable_admin_gate(tmp_path, monkeypatch, length):
    token = 'a' * length
    app = make_app(tmp_path, monkeypatch, token)
    with local_client(app) as client:
        assert client.get('/api/business').json()['admin_auth_required'] is True
        assert client.get('/api/appointments').status_code == 401
        assert client.get('/api/appointments', headers={'Authorization': f'Bearer {token}'}).status_code == 200


@pytest.mark.parametrize('token', [
    'a' * 31,
    'a' * 129,
    'a' * 31 + '!',
    'a' * 31 + ' ' + 'a',
    'á' * 32,
])
def test_malformed_configured_token_fails_without_echoing_secret(tmp_path, monkeypatch, token):
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', token)
    with pytest.raises(ValueError) as error:
        create_app(tmp_path / 'admin.db', 'demo')
    assert 'BARBER_ADMIN_TOKEN' in str(error.value)
    assert token not in str(error.value)


@pytest.mark.parametrize(('authorization', 'duplicate'), [
    (None, False),
    ('Basic abc', False),
    ('Bearer wrong', False),
    (f'Bearer {TOKEN}', True),
])
@pytest.mark.parametrize(('method', 'path', 'body'), ADMIN_ROUTES)
def test_admin_routes_reject_missing_invalid_or_duplicate_authorization(
    tmp_path, monkeypatch, authorization, duplicate, method, path, body,
):
    app = make_app(tmp_path, monkeypatch, TOKEN)
    with local_client(app) as client:
        headers = []
        if duplicate:
            headers = [('Authorization', authorization), ('Authorization', authorization)]
        elif authorization is not None:
            headers = {'Authorization': authorization}
        response = request(client, method, path, body, headers)
        assert response.status_code == 401
        assert response.headers['WWW-Authenticate'] == 'Bearer'
        assert response.headers['Cache-Control'] == 'no-store'
        assert TOKEN not in response.text


@pytest.mark.parametrize(('method', 'path', 'body'), ADMIN_ROUTES)
def test_admin_routes_keep_existing_success_or_not_found_status_with_valid_token(
    tmp_path, monkeypatch, method, path, body,
):
    app = make_app(tmp_path, monkeypatch, TOKEN)
    with local_client(app) as client:
        response = request(client, method, path, body, {'Authorization': f'Bearer {TOKEN}'})
        expected = 204 if path == '/api/admin/access' else 404 if path == '/api/handoffs/resolve' else 200
        assert response.status_code == expected
        if expected == 200:
            assert response.headers['Cache-Control'] == 'no-store'


@pytest.mark.parametrize('authorization', [None, f'Bearer {TOKEN}'])
@pytest.mark.parametrize(('method', 'path', 'body'), ADMIN_ROUTES)
def test_wrong_origin_is_forbidden_even_with_valid_token(
    tmp_path, monkeypatch, authorization, method, path, body,
):
    app = make_app(tmp_path, monkeypatch, TOKEN)
    headers = {'Origin': 'https://untrusted.example'}
    if authorization:
        headers['Authorization'] = authorization
    with local_client(app) as client:
        response = request(client, method, path, body, headers)
    assert response.status_code == 403
    assert TOKEN not in response.text


@pytest.mark.parametrize('authorization', [None, f'Bearer {TOKEN}'])
@pytest.mark.parametrize(('method', 'path', 'body'), ADMIN_ROUTES)
def test_non_loopback_client_is_forbidden_even_with_valid_token(
    tmp_path, monkeypatch, authorization, method, path, body,
):
    app = make_app(tmp_path, monkeypatch, TOKEN)
    headers = {'Authorization': authorization} if authorization else None
    with TestClient(app, base_url='http://127.0.0.1', client=('192.0.2.1', 50000)) as client:
        response = request(client, method, path, body, headers)
    assert response.status_code == 403
    assert TOKEN not in response.text


def test_business_advertises_only_auth_requirement_and_never_exposes_token(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, TOKEN)
    with local_client(app) as client:
        response = client.get('/api/business')
    assert response.status_code == 200
    payload = response.json()
    assert payload['admin_auth_required'] is True
    assert 'admin_token' not in payload
    assert TOKEN not in response.text


def test_customer_chat_history_and_health_remain_available_without_admin_token(tmp_path, monkeypatch):
    app = make_app(tmp_path, monkeypatch, TOKEN)
    session_id = str(uuid4())
    with local_client(app) as client:
        chat = client.post('/api/chat', json={
            'session_id': session_id,
            'message': 'quero falar com um atendente',
        })
        assert chat.status_code == 200
        assert 'Pedido #1 registrado' in chat.json()['reply']
        history = client.post('/api/customer/conversation', json={'session_id': session_id})
        assert history.status_code == 200
        assert client.post('/api/customer/appointments', json={'session_id': session_id}).status_code == 200
        assert client.get('/api/health').status_code == 200


def test_invalid_authorization_token_is_not_written_to_logs(tmp_path, monkeypatch, caplog):
    app = make_app(tmp_path, monkeypatch, TOKEN)
    caplog.set_level(logging.INFO)
    with local_client(app) as client:
        response = client.get('/api/appointments', headers={'Authorization': f'Bearer {TOKEN}' + 'secret'})
    assert response.status_code == 401
    assert TOKEN not in '\n'.join(record.getMessage() for record in caplog.records)
