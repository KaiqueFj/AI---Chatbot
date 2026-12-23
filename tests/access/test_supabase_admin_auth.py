import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import admin as admin_auth
from app.main import create_app


ADMIN_USER_ID = '62db9823-64fc-4e18-90d6-298d66d038a1'
OTHER_USER_ID = 'b0b66daf-c06b-401a-a717-08a7279e9a15'
ACCESS_TOKEN = 'header.payload.signature'
PUBLISHABLE_KEY = 'sb_publishable_synthetic_test_key_0123456789'
PASSWORD = 'synthetic-admin-password-not-for-logs'


def configure_supabase(monkeypatch, user_ids=ADMIN_USER_ID):
    monkeypatch.setenv('BARBER_ADMIN_AUTH_MODE', 'supabase')
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_URL', 'https://syntheticref123.supabase.co')
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_KEY', PUBLISHABLE_KEY)
    monkeypatch.setenv('BARBER_ADMIN_USER_IDS', user_ids)
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', '')


def local_client(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def mock_supabase(monkeypatch, *, user_id=ADMIN_USER_ID, signin_status=200,
                  user_status=200, user_payload=None, fail_request=False):
    calls = []

    def handler(request):
        calls.append(request)
        assert request.url.host == 'syntheticref123.supabase.co'
        assert request.headers.get('apikey') == PUBLISHABLE_KEY
        if fail_request:
            raise httpx.ConnectError('synthetic provider failure', request=request)
        if request.url.path.endswith('/token'):
            assert request.method == 'POST'
            assert request.url.params.get('grant_type') == 'password'
            assert request.read()  # Credentials are sent only to the mocked provider.
            if signin_status != 200:
                return httpx.Response(signin_status, json={'message': 'synthetic auth failure'})
            return httpx.Response(200, json={'access_token': ACCESS_TOKEN, 'refresh_token': 'must-not-be-returned'})
        assert request.url.path.endswith('/user')
        assert request.method == 'GET'
        assert request.headers.get('authorization') == f'Bearer {ACCESS_TOKEN}'
        if user_status != 200:
            return httpx.Response(user_status, json={'message': 'synthetic user failure'})
        return httpx.Response(200, json=user_payload or {'id': user_id, 'email': 'synthetic@example.test'})

    def client_factory():
        return httpx.Client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(admin_auth, 'supabase_client', client_factory)
    return calls


def test_business_reports_supabase_auth_mode_without_exposing_configuration(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.get('/api/business')
    assert response.status_code == 200
    assert response.json()['admin_auth_required'] is True
    assert response.json()['admin_auth_mode'] == 'supabase'
    assert PUBLISHABLE_KEY not in response.text
    assert ADMIN_USER_ID not in response.text


def test_sign_in_returns_only_access_token_after_remote_allowlist_check(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    calls = mock_supabase(monkeypatch)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.post('/api/admin/sign-in', json={
            'email': 'admin@example.test', 'password': PASSWORD,
        })
    assert response.status_code == 200
    assert response.json() == {'access_token': ACCESS_TOKEN}
    assert response.headers['cache-control'] == 'no-store'
    assert [call.url.path.rsplit('/', 1)[-1] for call in calls] == ['token', 'user']
    assert PASSWORD not in response.text
    assert 'refresh_token' not in response.text


def test_sign_in_does_not_trust_unallowlisted_user_even_if_login_claims_allowed(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    mock_supabase(monkeypatch, user_id=OTHER_USER_ID)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.post('/api/admin/sign-in', json={
            'email': 'admin@example.test', 'password': PASSWORD,
        })
    assert response.status_code == 403
    assert PASSWORD not in response.text
    assert OTHER_USER_ID not in response.text


@pytest.mark.parametrize('bad_body', [
    {'email': 'admin@example.test'},
    {'email': 'admin@example.test', 'password': ''},
    {'email': 'not-an-email', 'password': PASSWORD},
])
def test_malformed_sign_in_is_redacted_and_never_calls_provider(tmp_path, monkeypatch, bad_body):
    configure_supabase(monkeypatch)
    calls = mock_supabase(monkeypatch)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.post('/api/admin/sign-in', json=bad_body)
    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert not calls


@pytest.mark.parametrize(('signin_status', 'expected_status'), [(400, 401), (401, 401), (429, 429), (500, 503)])
def test_sign_in_maps_provider_errors_safely(tmp_path, monkeypatch, signin_status, expected_status):
    configure_supabase(monkeypatch)
    mock_supabase(monkeypatch, signin_status=signin_status)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.post('/api/admin/sign-in', json={
            'email': 'admin@example.test', 'password': PASSWORD,
        })
    assert response.status_code == expected_status
    assert PASSWORD not in response.text
    assert 'synthetic' not in response.text


def test_provider_connection_failure_is_service_unavailable(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    mock_supabase(monkeypatch, fail_request=True)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.post('/api/admin/sign-in', json={
            'email': 'admin@example.test', 'password': PASSWORD,
        })
    assert response.status_code == 503
    assert PASSWORD not in response.text
    assert 'synthetic' not in response.text


def test_protected_route_revalidates_token_remotely_on_each_request(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    calls = mock_supabase(monkeypatch)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        headers = {'Authorization': f'Bearer {ACCESS_TOKEN}'}
        first = client.get('/api/admin/access', headers=headers)
        second = client.get('/api/appointments', headers=headers)
    assert first.status_code == 204
    assert second.status_code == 200
    assert sum(call.url.path.endswith('/user') for call in calls) == 2


def test_unallowlisted_user_is_denied_on_protected_routes(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    mock_supabase(monkeypatch, user_id=OTHER_USER_ID)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.get('/api/appointments', headers={'Authorization': f'Bearer {ACCESS_TOKEN}'})
    assert response.status_code == 403


def test_legacy_shared_token_does_not_substitute_for_supabase_user_token(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', 'legacy-shared-token-' + 'a' * 32)
    calls = mock_supabase(monkeypatch)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.get('/api/appointments', headers={
            'Authorization': 'Bearer legacy-shared-token-' + 'a' * 32,
        })
    assert response.status_code == 401
    assert not calls


def test_supabase_admin_auth_preserves_local_origin_boundary(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    calls = mock_supabase(monkeypatch)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.get('/api/admin/access', headers={
            'Authorization': f'Bearer {ACCESS_TOKEN}', 'Origin': 'https://untrusted.example',
        })
    assert response.status_code == 403
    assert not calls


def test_chat_remains_available_without_admin_authentication(tmp_path, monkeypatch):
    configure_supabase(monkeypatch)
    mock_supabase(monkeypatch)
    app = create_app(tmp_path / 'supabase.db', 'demo')
    with local_client(app) as client:
        response = client.post('/api/chat', json={
            'session_id': '461932fa-9cbf-4c35-a9d3-a3a570bf1463',
            'message': 'quero falar com um atendente',
        })
    assert response.status_code == 200


@pytest.mark.parametrize(('setting', 'value'), [
    ('BARBER_SUPABASE_AUTH_URL', 'http://syntheticref123.supabase.co'),
    ('BARBER_SUPABASE_AUTH_URL', 'https://syntheticref123.supabase.co.attacker.test'),
    ('BARBER_SUPABASE_AUTH_KEY', 'sb_secret_synthetic_secret_key'),
    ('BARBER_ADMIN_USER_IDS', ''),
    ('BARBER_ADMIN_USER_IDS', 'not-a-uuid'),
])
def test_invalid_supabase_configuration_fails_without_echoing_values(tmp_path, monkeypatch, setting, value):
    configure_supabase(monkeypatch)
    monkeypatch.setenv(setting, value)
    with pytest.raises(ValueError) as error:
        create_app(tmp_path / 'supabase.db', 'demo')
    assert setting in str(error.value)
    if value:
        assert value not in str(error.value)
