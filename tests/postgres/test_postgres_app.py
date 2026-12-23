from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingConflict, BookingStore
from app.main import create_app


TUESDAY = '2030-06-04'
WEDNESDAY = '2030-06-05'


@pytest.fixture
def backend(postgres_runtime, monkeypatch):
    _, schema, dsn = postgres_runtime
    clock = datetime(2030, 6, 3, 8)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    monkeypatch.setenv('BARBER_POSTGRES_DSN', dsn)

    def app():
        return create_app(mode='demo', postgres_schema=schema)

    def store():
        return BookingStore(postgres_dsn=dsn, postgres_schema=schema)

    return app, store


def client_for(app):
    return TestClient(app(), base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def post(client, session, message, request_id=None):
    return client.post('/api/chat', json={
        'session_id': session, 'message': message, 'request_id': request_id,
    })


def send(client, session, message, request_id=None):
    response = post(client, session, message, request_id)
    assert response.status_code == 200, response.text
    return response.json()['reply']


def test_postgres_booking_reschedule_cancellation_and_history(backend):
    app, store = backend
    session, other, booking_request = (str(uuid4()) for _ in range(3))
    with client_for(app) as client:
        proposal = send(client, session, 'Quero corte amanhã às 10h com Pedro')
        assert 'R$ 45 (30 min)' in proposal and '“sim”' in proposal

    with client_for(app) as client:
        booked = send(client, session, 'sim', booking_request)
        assert 'Agendamento confirmado' in booked
        assert send(client, session, 'sim', booking_request) == booked
        listing, = client.get('/api/appointments').json()['appointments']
        appointment_id = listing['id']
        assert listing['start_at'] == f'{TUESDAY}T10:00:00'
        assert 'customer_id' not in listing
        assert 'Não encontrei' in send(client, other, f'reagendar #{appointment_id}')
        assert 'Vamos alterar' in send(client, session, f'reagendar #{appointment_id}')
        assert '“sim”' in send(client, session, 'quarta às 11h com Lucas')
        assert 'Agendamento alterado' in send(client, session, 'sim')

        summary = client.get('/api/appointments/summary', params={'week_start': '2030-06-03'}).json()
        assert summary == {'confirmed': 1, 'cancelled': 0, 'scheduled_value': 45}
        assert '“sim”' in send(client, session, f'cancelar #{appointment_id}')
        assert 'Agendamento cancelado' in send(client, session, 'sim')

        page, = client.post('/api/customer/appointments', json={'session_id': session}).json()['appointments']
        assert page['status'] == 'cancelled'
        assert page['start_at'] == f'{WEDNESDAY}T11:00:00'
        assert page['end_at'] == f'{WEDNESDAY}T11:30:00'
        turns = client.post('/api/customer/conversation', json={'session_id': session}).json()['turns']
        assert [turn['reply'] for turn in turns].count(booked) == 1
    assert len(store().list(session)) == 1


def test_postgres_retries_across_app_instances_create_one_appointment(backend):
    app, store = backend
    session, request_id = str(uuid4()), str(uuid4())
    with client_for(app) as first, client_for(app) as second:
        assert '“sim”' in send(first, session, 'Quero corte amanhã às 10h com Pedro')
        barrier = Barrier(2)

        def confirm(client):
            barrier.wait(timeout=5)
            return send(client, session, 'sim', request_id)

        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(confirm, client) for client in (first, second)]
            replies = [future.result(timeout=15) for future in futures]

    assert replies[0] == replies[1] and 'Agendamento confirmado' in replies[0]
    assert len(store().list(session)) == 1


@pytest.mark.parametrize('collision', ['professional', 'customer'])
def test_postgres_serializes_conflicting_writes(backend, collision):
    _, new_store = backend
    first, second = new_store(), new_store()
    barrier = Barrier(2)
    second_customer = 'second' if collision == 'professional' else 'first'
    second_professional = 'Lucas' if collision == 'professional' else 'Pedro'

    def book(store, customer, professional):
        barrier.wait(timeout=5)
        try:
            store.book(customer, 'corte', TUESDAY, professional, '10:00')
            return 'confirmed'
        except BookingConflict:
            return 'conflict'

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(book, first, 'first', 'Lucas'),
                   workers.submit(book, second, second_customer, second_professional)]
        assert sorted(future.result(timeout=15) for future in futures) == ['confirmed', 'conflict']
    assert len(first.list()) == 1


def test_postgres_failed_turn_rolls_back_booking_and_receipt(backend, monkeypatch):
    app, store = backend
    session, request_id = str(uuid4()), str(uuid4())

    def fail(*args):
        raise RuntimeError('synthetic history write failure')

    with client_for(app) as client:
        assert '“sim”' in send(client, session, 'Quero corte amanhã às 10h com Pedro')
        with monkeypatch.context() as fault:
            fault.setattr('app.dialogue.history.ConversationHistory.record', fail)
            assert post(client, session, 'sim', request_id).status_code == 502
        assert store().list() == []
        assert 'Agendamento confirmado' in send(client, session, 'sim', request_id)
        assert len(store().list()) == 1


def test_postgres_failed_reschedule_keeps_original_appointment(backend):
    app, new_store = backend
    customer = str(uuid4())
    store = new_store()
    original = store.book(customer, 'combo', TUESDAY, 'Pedro', '10:00')
    with client_for(app) as client:
        assert 'Vamos alterar' in send(client, customer, f"reagendar #{original['id']}")
        assert '“sim”' in send(client, customer, 'quarta às 11h com Pedro')
        store.book('synthetic-other', 'barba', WEDNESDAY, 'Pedro', '11:30')
        assert 'indisponível' in send(client, customer, 'sim')
    assert store.list(customer) == [original]


def test_postgres_handoff_can_be_closed_and_reopened(backend):
    app, _ = backend
    session = str(uuid4())
    with client_for(app) as client:
        assert 'fila local' in send(client, session, 'Quero falar com um atendente')
        request, = client.get('/api/handoffs').json()['requests']
        assert request['created_at'].endswith('Z')
        response = client.post('/api/handoffs/resolve', json={'ticket_id': request['id']})
        assert response.status_code == 204
        assert client.get('/api/handoffs').json()['requests'] == []
        assert 'fila local' in send(client, session, 'Quero falar com um atendente')
        reopened, = client.get('/api/handoffs').json()['requests']
        assert reopened['id'] != request['id']
