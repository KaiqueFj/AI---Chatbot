from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingStore
from app.main import create_app


PATH = '/api/appointments/summary'


@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = datetime(2030, 5, 31, 8)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    path = tmp_path / 'analytics.db'
    app = create_app(path, 'demo')
    with TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000)) as client:
        yield app, client, BookingStore(path)


def test_weekly_summary_includes_monday_and_sunday_and_uses_persisted_prices(setup):
    _, client, store = setup
    cancelled = store.book('synthetic-cancelled', 'barba', '2030-06-04', 'Pedro', '10:00')
    store.cancel('synthetic-cancelled', cancelled['id'])

    edge_slots = [
        ('2030-06-02T23:59:00', 200),
        ('2030-06-03T00:00:00', 65),
        ('2030-06-09T23:59:00', 90),
        ('2030-06-10T00:00:00', 300),
    ]
    with store.connect(write=True) as db:
        db.executemany(
            """
            INSERT INTO appointments(customer_id, service, professional, start_at, end_at, price)
            VALUES ('synthetic-edge', 'corte', 'Lucas', ?, ?, ?)
            """,
            [(start, start, price) for start, price in edge_slots],
        )

    response = client.get(PATH, params={'week_start': '2030-06-03'})
    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'
    assert response.json() == {'confirmed': 2, 'cancelled': 1, 'scheduled_value': 155}
    metrics = client.get('/metrics').text
    assert f'route="{PATH}"' in metrics and 'synthetic-edge' not in metrics


def test_summary_tracks_reschedule_and_cancellation_in_the_correct_weeks(setup):
    _, client, store = setup
    owner = 'synthetic-owner'
    start = '2030-06-03'
    next_week = '2030-06-10'
    appointment = store.book(owner, 'corte', start, 'Lucas', '10:00')

    def summary(week_start):
        return client.get(PATH, params={'week_start': week_start}).json()

    assert summary(start) == {'confirmed': 1, 'cancelled': 0, 'scheduled_value': 45}
    assert summary(next_week) == {'confirmed': 0, 'cancelled': 0, 'scheduled_value': 0}
    store.reschedule(owner, appointment['id'], next_week, 'Lucas', '11:00',
                     original_start=appointment['start_at'], original_professional='Lucas')
    assert summary(start) == {'confirmed': 0, 'cancelled': 0, 'scheduled_value': 0}
    assert summary(next_week) == {'confirmed': 1, 'cancelled': 0, 'scheduled_value': 45}

    store.cancel(owner, appointment['id'])
    assert summary(next_week) == {'confirmed': 0, 'cancelled': 1, 'scheduled_value': 0}


@pytest.mark.parametrize('value', ['', '2030-06-04', '2030-02-30', '9999-12-27'])
def test_summary_rejects_invalid_week_starts(setup, value):
    _, client, _ = setup
    assert client.get(PATH, params={'week_start': value}).status_code == 422


def test_summary_checks_browser_host_and_origin(setup):
    app, client, _ = setup
    params = {'week_start': '2030-06-03'}
    assert client.get(PATH, params=params, headers={'host': 'other.test'}).status_code == 403
    assert client.get(PATH, params=params, headers={'origin': 'http://other.test'}).status_code == 403
    with TestClient(app, base_url='http://127.0.0.1', client=('192.0.2.1', 50000)) as remote:
        assert remote.get(PATH, params=params).status_code == 403
