from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingStore
from app.main import create_app


PATH = '/api/customer/appointments'


@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = datetime(2030, 6, 3, 8)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    path = tmp_path / 'history.db'
    return create_app(path, 'demo'), BookingStore(path)


def local_client(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def test_history_is_scoped_to_session_and_preserves_cancelled_appointments(setup):
    app, store = setup
    session, other = str(uuid4()), str(uuid4())
    confirmed = store.book(session, 'corte', '2030-06-04', 'Lucas', '09:00')
    cancelled = store.book(session, 'barba', '2030-06-04', 'Lucas', '10:00')
    store.cancel(session, cancelled['id'])
    private = store.book(other, 'combo', '2030-06-04', 'Pedro', '09:00')
    with local_client(app) as client:
        response = client.post(PATH, json={'session_id': session})
        assert response.status_code == 200
        assert response.headers['Cache-Control'] == 'no-store'
        assert response.json()['next_before_id'] is None
        first, second = response.json()['appointments']
        assert first['id'] == cancelled['id'] and first['status'] == 'cancelled'
        assert second['id'] == confirmed['id'] and second['status'] == 'confirmed'
        assert second['service_name'] == 'Corte de cabelo' and second['price'] == confirmed['price']
        assert 'customer_id' not in response.text and session not in response.text
        own = client.post(PATH, json={'session_id': other}).json()['appointments']
        assert [row['id'] for row in own] == [private['id']]
        metrics = client.get('/metrics').text
        assert f'route="{PATH}"' in metrics
        assert session not in metrics and other not in metrics


def test_history_pagination_has_no_duplicates_after_a_new_booking(setup):
    app, store = setup
    session = str(uuid4())
    start = datetime(2030, 6, 4, 9)
    created = [
        store.book(session, 'corte', slot.date().isoformat(), 'Pedro', slot.strftime('%H:%M'))['id']
        for slot in (start + timedelta(minutes=30 * offset) for offset in range(22))
    ]
    store.book('other-session', 'corte', '2030-06-05', 'Lucas', '09:00')
    created.extend(
        store.book(session, 'corte', '2030-06-05', 'Pedro', f'{hour:02}:00')['id']
        for hour in range(9, 14)
    )
    with local_client(app) as client:
        page = client.post(PATH, json={'session_id': session}).json()
        assert [a['id'] for a in page['appointments']] == created[:1:-1]
        assert page['next_before_id'] == created[2]
        store.book(session, 'corte', '2030-06-05', 'Pedro', '14:00')
        older = client.post(PATH, json={'session_id': session, 'before_id': page['next_before_id']}).json()
        assert [a['id'] for a in older['appointments']] == created[1::-1]
        assert older['next_before_id'] is None


def test_history_requires_loopback_and_same_origin(setup):
    app, _ = setup
    payload = {'session_id': str(uuid4())}
    with local_client(app) as client:
        assert client.post(PATH, json=payload, headers={'origin': 'http://other.test'}).status_code == 403
        assert client.post(PATH, json=payload, headers={'host': 'other.test'}).status_code == 403
        assert client.post(PATH, json=payload, headers={'origin': 'http://127.0.0.1'}).json() == {
            'appointments': [], 'next_before_id': None,
        }
    with TestClient(app, base_url='http://127.0.0.1', client=('192.0.2.1', 50000)) as client:
        assert client.post(PATH, json=payload).status_code == 403


@pytest.mark.parametrize('payload', [
    {'session_id': 'invalid'},
    {'session_id': str(uuid4()), 'before_id': 0},
    {'session_id': str(uuid4()), 'before_id': '7'},
    {'session_id': str(uuid4()), 'before_id': 2**63},
])
def test_history_rejects_invalid_page_requests(setup, payload):
    app, _ = setup
    with local_client(app) as client:
        assert client.post(PATH, json=payload).status_code == 422
