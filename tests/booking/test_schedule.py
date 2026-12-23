import json
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingError, BookingStore
from app.main import create_app
from app.business.schedule import load_schedule


SUNDAY = '2030-06-09'
MONDAY = '2030-06-10'


@pytest.fixture
def schedule_file(tmp_path, monkeypatch):
    clock = datetime(2030, 6, 8, 8)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    path = tmp_path / 'schedule.json'
    path.write_text(json.dumps({
        'weekdays': [6],
        'opens_at': '10:10',
        'closes_at': '12:00',
        'slot_minutes': 25,
        'booking_horizon_days': 2,
    }), encoding='utf-8-sig')
    return path


def test_availability_matches_write_validation(tmp_path, schedule_file):
    store = BookingStore(tmp_path / 'appointments.db', schedule=load_schedule(str(schedule_file)))

    assert store.available('corte', MONDAY, 'Pedro') == []
    assert store.available('corte', SUNDAY, 'Pedro') == [
        {'time': hour, 'professional': 'Pedro'}
        for hour in ('10:10', '10:35', '11:00', '11:25')
    ]
    assert store.available('corte', SUNDAY, 'Pedro', after='11:10') == [
        {'time': '11:25', 'professional': 'Pedro'}
    ]
    for day, hour in [(MONDAY, '10:10'), (SUNDAY, '10:30'), (SUNDAY, '11:50')]:
        with pytest.raises(BookingError, match='fora do expediente'):
            store.book('synthetic-customer', 'corte', day, 'Pedro', hour)
    with pytest.raises(BookingError, match='próximos 2 dias'):
        store.available('corte', '2030-06-11')
    assert store.list() == []

    appointment = store.book('synthetic-customer', 'corte', SUNDAY, 'Pedro', '11:25')
    assert appointment['end_at'] == f'{SUNDAY}T11:55:00'
    assert store.available('corte', SUNDAY, 'Pedro', after='11:10') == []


def test_chat_and_api_share_configured_hours(tmp_path, schedule_file, monkeypatch, local_client):
    monkeypatch.setenv('BUSINESS_SCHEDULE_PATH', str(schedule_file))
    customer = str(uuid4())
    with local_client(create_app(tmp_path / 'api.db', 'demo')) as client:
        business = client.get('/api/business').json()['business']
        assert business['hours'] == 'Domingo, 10h10 às 12h'

        def send(message: str) -> str:
            response = client.post('/api/chat', json={'session_id': customer, 'message': message})
            assert response.status_code == 200
            return response.json()['reply']

        assert business['hours'] in send('Qual é o horário de funcionamento?')
        assert '10:10 com Pedro' in send('Quero cortar o cabelo amanhã com Pedro')
        assert '“sim”' in send('a primeira opção')
        assert client.get('/api/appointments').json()['appointments'] == []
        assert 'confirmado' in send('sim').lower()
        appointment, = client.get('/api/appointments').json()['appointments']
        assert appointment['start_at'] == f'{SUNDAY}T10:10:00'


def test_reschedule_rechecks_new_hours_after_restart(tmp_path, schedule_file, monkeypatch):
    path = tmp_path / 'restart.db'
    customer = str(uuid4())
    store = BookingStore(path)
    original = store.book(customer, 'barba', MONDAY, 'Pedro', '10:00')

    def send(client: TestClient, message: str) -> str:
        response = client.post('/api/chat', json={'session_id': customer, 'message': message})
        assert response.status_code == 200
        return response.json()['reply']

    with TestClient(create_app(path, 'demo')) as client:
        send(client, f"reagendar #{original['id']}")
        assert '“sim”' in send(client, 'segunda às 11h com Pedro')

    monkeypatch.setenv('BUSINESS_SCHEDULE_PATH', str(schedule_file))
    with TestClient(create_app(path, 'demo')) as client:
        assert 'fora do expediente' in send(client, 'sim')
    assert store.list(customer) == [original]


@pytest.mark.parametrize('invalid', [
    {'weekdays': []},
    {'weekdays': [0, 0]},
    {'weekdays': [7]},
    {'weekdays': [True]},
    {'opens_at': '20:00'},
    {'closes_at': '20:00:00'},
    {'opens_at': '09:00-03:00'},
    {'slot_minutes': 0},
    {'booking_horizon_days': -1},
    {'unknown': 'field'},
])
def test_invalid_settings_prevent_startup(tmp_path, monkeypatch, invalid):
    path = tmp_path / 'invalid.json'
    path.write_text(json.dumps(invalid), encoding='utf-8')
    monkeypatch.setenv('BUSINESS_SCHEDULE_PATH', str(path))
    db = tmp_path / 'not-created.db'
    with pytest.raises(ValueError, match='Invalid BUSINESS_SCHEDULE_PATH'):
        create_app(db, 'demo')
    assert not db.exists()
