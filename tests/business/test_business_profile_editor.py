from copy import deepcopy
from datetime import datetime

from fastapi.testclient import TestClient
import pytest

from app.booking.store import BookingError, BookingStore
from app.business.runtime import create_conversations, load_business_profile
from app.main import create_app


PATH = '/api/admin/business-profile'
TOKEN = 'synthetic-admin-token-for-profile'
ADMIN = {'Authorization': f'Bearer {TOKEN}'}


@pytest.fixture
def profile_app(tmp_path, monkeypatch):
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', TOKEN)
    monkeypatch.setenv('BUSINESS_CATALOG_PATH', 'examples/barbershop_profile/catalog.json')
    monkeypatch.setenv('BUSINESS_SCHEDULE_PATH', 'examples/barbershop_profile/schedule.json')
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    return tmp_path / 'studio.db'


def test_profile_requires_authentication_and_local_origin(profile_app, local_client):
    app = create_app(profile_app, 'demo')
    with local_client(app) as client:
        for method in ('GET', 'PUT'):
            assert client.request(method, PATH).status_code == 401
            assert client.request(method, PATH, headers={'Authorization': 'Bearer wrong'}).status_code == 401
            assert client.request(method, PATH, headers={**ADMIN, 'Origin': 'https://foreign.invalid'}).status_code == 403
        authenticated = client.get(PATH, headers=ADMIN)
        assert authenticated.status_code == 200
        assert authenticated.headers['Cache-Control'] == 'no-store'
        assert authenticated.json()['profile']['catalog']['business_name'] == 'Studio John Moraes'
        assert authenticated.json()['profile']['schedule']['opens_at'] == '09:00'
        assert 'faqs' not in client.get('/api/business').json()['business']
    with TestClient(app, base_url='http://127.0.0.1', client=('192.0.2.1', 50000)) as remote:
        assert remote.get(PATH, headers=ADMIN).status_code == 403


def test_editor_is_disabled_without_admin_auth(profile_app, monkeypatch, local_client):
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', '')
    with local_client(create_app(profile_app, 'demo')) as client:
        assert client.get('/api/business').json()['business_profile_editor'] is False
        assert client.get(PATH).status_code == 404
        assert client.put(PATH, json={}).status_code in {404, 405}


@pytest.mark.parametrize(('section', 'change'), [
    ('schedule', {'opens_at': '20:00'}),
    ('schedule', {'weekdays': [4, 4]}),
    ('catalog', {'professionals': ['João', 'Joao']}),
    ('catalog', {'services': {'corte': {'name': 'Corte', 'price': -2, 'minutes': 30}}}),
    ('catalog', {'services': {'corte': {'name': 'Corte', 'price': 30, 'minutes': 0}}}),
    ('catalog', {'faqs': [{'questions': ['Qual a duração?'], 'source': 'duration', 'service': 'ausente'}]}),
    ('catalog', {'faqs': [{'questions': ['Aceita Pix?', 'Aceita Pix.'], 'answer': 'Aceitamos Pix.'}]}),
    ('catalog', {'voice': {'greeting': 's' * 241}}),
])
def test_invalid_profile_never_partially_saves(profile_app, local_client, section, change):
    with local_client(create_app(profile_app, 'demo')) as client:
        initial = client.get(PATH, headers=ADMIN).json()
        payload = {**deepcopy(initial['profile']), 'revision': initial['revision']}
        payload[section].update(change)
        result = client.put(PATH, json=payload, headers=ADMIN)
        assert result.status_code == 422
        assert result.headers['Cache-Control'] == 'no-store'
        assert 'input' not in result.json()
        assert client.get(PATH, headers=ADMIN).json() == initial


def test_atomic_save_guards_appointments_and_conflicting_edits(profile_app, local_client):
    app = create_app(profile_app, 'demo')
    schedule, catalog = load_business_profile()
    store = create_conversations(profile_app, 'demo', schedule=schedule, catalog=catalog, use_saved_profile=True).store
    booking = store.book('owner', 'corte_feminino', '2030-06-04', 'John', '10:00')
    with local_client(app) as client:
        state = client.get(PATH, headers=ADMIN).json()
        original = state['profile']
        updated = {**deepcopy(original), 'revision': 0}
        updated['catalog']['professionals'].remove('John')
        assert client.put(PATH, json=updated, headers=ADMIN).status_code == 409
        updated['catalog']['professionals'] = original['catalog']['professionals']
        updated['catalog']['services'].pop('corte_feminino')
        updated['catalog']['faqs'] = [faq for faq in updated['catalog']['faqs']
                                     if faq['service'] != 'corte_feminino']
        assert client.put(PATH, json=updated, headers=ADMIN).status_code == 409
        assert client.get(PATH, headers=ADMIN).json() == state

        updated = {**deepcopy(original), 'revision': 0}
        updated['catalog']['services']['corte_feminino']['price'] = 115
        saved = client.put(PATH, json=updated, headers=ADMIN)
        assert saved.status_code == 200
        assert saved.json() == {'revision': 1, 'active_revision': 0}
        assert client.put(PATH, json=updated, headers=ADMIN).status_code == 409
        updated['revision'] = 1
        assert client.put(PATH, json=updated, headers=ADMIN).json() == saved.json()

    with pytest.raises(BookingError, match='atualizando'):
        store.book('new-owner', 'corte_feminino', '2030-06-04', 'John', '13:00')
    with pytest.raises(BookingError, match='atualizando'):
        store.reschedule('owner', booking['id'], '2030-06-05', 'John', '10:00',
                         original_start=booking['start_at'], original_professional='John')
    persisted = BookingStore(profile_app).list()
    assert persisted == [booking]
    with local_client(create_app(profile_app, 'demo')) as restarted:
        loaded = restarted.get(PATH, headers=ADMIN).json()
        assert loaded == {'profile': {k: updated[k] for k in original}, 'revision': 1, 'active_revision': 1}
