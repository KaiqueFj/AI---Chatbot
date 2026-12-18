from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from sqlite3 import connect
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking import BookingStore, now
from app.main import create_app
from app.turn_plan import TurnPlan


def planned(intent, **fields):
    kind = {'info': 'business_info', 'book': 'availability', 'list': 'appointment_lookup',
            'cancel': 'cancel', 'handoff': 'human_assistance', 'unknown': 'clarify'}[intent]
    action = {'kind': kind, **fields}
    if kind == 'business_info' and 'topic' not in action:
        action['topic'] = 'general'
    return TurnPlan(actions=[action])


@pytest.fixture
def day():
    candidate = now().date() + timedelta(days=1)
    if candidate.weekday() == 6:
        candidate += timedelta(days=1)
    return candidate.isoformat()


def send(client, session_id, message, request_id=None):
    body = {'session_id': str(session_id), 'message': message}
    if request_id is not None:
        body['request_id'] = str(request_id)
    return client.post('/api/chat', json=body)


def reply(response):
    assert response.status_code == 200, response.text
    return response.json()['reply']


def appointments(client):
    return client.get('/api/appointments').json()['appointments']


def test_receipt_replays_across_app_restart_without_inference(tmp_path, monkeypatch):
    path = tmp_path / 'chat.db'
    session, other_session, key = uuid4(), uuid4(), uuid4()
    calls = []

    def classify(message, mode, **context):
        calls.append((message, mode))
        return planned('info', topic='address')

    monkeypatch.setattr('app.agent.parse_turn_plan', classify)

    # Direct address questions bypass inference. Exercise the provider path here.
    message = 'O que eu coloco no GPS pra chegar até aí?'
    with TestClient(create_app(path, 'ollama')) as client:
        original = send(client, session, message, key)
        assert 'Endereço fictício' in reply(original)

    with TestClient(create_app(path, 'ollama')) as client:
        duplicate = send(client, session, f'  {message}  ', key)
        assert duplicate.status_code == 200
        assert duplicate.json() == original.json()
        assert send(client, session, 'Outra mensagem', key).status_code == 409
        assert calls == [(message, 'ollama')]

        same_key_other_session = send(client, other_session, 'Outra mensagem', key)
        assert same_key_other_session.status_code == 200
        assert calls == [(message, 'ollama'), ('Outra mensagem', 'ollama')]


def test_draft_booking_and_cancellation_survive_restart_without_request_id(tmp_path, day, local_client):
    path = tmp_path / 'chat.db'
    session = uuid4()

    with local_client(create_app(path, 'demo')) as client:
        assert 'Para qual dia' in reply(send(client, session, 'cabelo e barba'))

    with local_client(create_app(path, 'demo')) as client:
        proposal = reply(send(client, session, f'{day} 10h com Pedro'))
        assert 'Confirmar Cabelo e barba com Pedro' in proposal
        assert appointments(client) == []

    with local_client(create_app(path, 'demo')) as client:
        assert 'Agendamento confirmado' in reply(send(client, session, 'sim'))
        assert 'Ainda não há' in reply(send(client, session, 'sim'))
        booking, = appointments(client)
        assert booking['service'] == 'combo'
        assert booking['start_at'] == f'{day}T10:00:00'
        assert booking['status'] == 'confirmed'
        cancellation = reply(send(client, session, f"cancelar {booking['id']}"))
        assert 'Cancelar' in cancellation
        assert appointments(client)[0]['status'] == 'confirmed'

    with local_client(create_app(path, 'demo')) as client:
        assert 'Agendamento cancelado' in reply(send(client, session, 'sim'))
        assert 'Ainda não há' in reply(send(client, session, 'sim'))
        assert [booking['status'] for booking in appointments(client)] == ['cancelled']


def test_replayed_confirmation_cannot_confirm_a_new_proposal(tmp_path, day, local_client):
    path = tmp_path / 'chat.db'
    session, first_key, second_key = uuid4(), uuid4(), uuid4()

    with local_client(create_app(path, 'demo')) as client:
        assert 'Confirmar' in reply(send(client, session, f'corte {day} 10h com Pedro'))
        first = send(client, session, 'sim', first_key)
        assert 'Agendamento confirmado' in reply(first)

    with local_client(create_app(path, 'demo')) as client:
        assert 'Confirmar' in reply(send(client, session, f'barba {day} 11h com Pedro'))
        replay = send(client, session, 'sim', first_key)
        assert replay.status_code == 200
        assert replay.json() == first.json()
        assert len(appointments(client)) == 1
        assert 'Agendamento confirmado' in reply(send(client, session, 'sim', second_key))
        assert [row['start_at'] for row in appointments(client)] == [
            f'{day}T10:00:00', f'{day}T11:00:00',
        ]


@pytest.mark.parametrize('pending_action', ['book', 'cancel'])
def test_provider_failure_disarms_pending_proposal_after_restart(
    tmp_path, day, monkeypatch, pending_action, local_client,
):
    path = tmp_path / 'chat.db'
    session = uuid4()
    if pending_action == 'book':
        proposal_message = f'corte {day} 10h com Pedro'
        proposal_fragment = 'Confirmar'
    else:
        existing = BookingStore(path).book(str(session), 'corte', day, 'Pedro', '10:00')
        proposal_message = f"cancelar {existing['id']}"
        proposal_fragment = 'Cancelar'

    def classify(message, mode, **context):
        if message == proposal_message:
            return planned(pending_action, appointment_id=existing['id']) if pending_action == 'cancel' else planned('book')
        raise TimeoutError('synthetic provider failure')

    monkeypatch.setattr('app.agent.parse_turn_plan', classify)
    with local_client(create_app(path, 'ollama')) as client:
        assert proposal_fragment in reply(send(client, session, proposal_message))
        assert send(client, session, 'Estou pensando ainda').status_code == 502

    with local_client(create_app(path, 'ollama')) as client:
        assert 'Ainda não há' in reply(send(client, session, 'sim'))
        expected_statuses = ['confirmed'] if pending_action == 'cancel' else []
        assert [row['status'] for row in appointments(client)] == expected_statuses


def test_receipt_insert_failure_rolls_back_booking_and_allows_retry(tmp_path, day, local_client):
    path = tmp_path / 'chat.db'
    session, key = uuid4(), uuid4()

    with local_client(create_app(path, 'demo')) as client:
        assert 'Confirmar' in reply(send(client, session, f'corte {day} 10h com Pedro'))
        with closing(connect(path)) as db, db:
            db.execute("""
                CREATE TRIGGER fail_receipt BEFORE INSERT ON chat_receipts
                BEGIN
                    SELECT RAISE(ABORT, 'synthetic receipt write failure');
                END
            """)

        failed = send(client, session, 'sim', key)
        assert 500 <= failed.status_code < 600
        assert appointments(client) == []
        with closing(connect(path)) as db, db:
            assert db.execute('SELECT COUNT(*) FROM chat_receipts').fetchone() == (0,)
            db.execute('DROP TRIGGER fail_receipt')

    with local_client(create_app(path, 'demo')) as client:
        retried = send(client, session, 'sim', key)
        assert 'Agendamento confirmado' in reply(retried)
        replay = send(client, session, 'sim', key)
        assert replay.status_code == 200
        assert replay.json() == retried.json()
        assert len(appointments(client)) == 1


def test_slow_inference_does_not_block_an_unrelated_session(tmp_path, monkeypatch):
    entered = Event()
    release = Event()
    slow_session, fast_session = uuid4(), uuid4()

    def classify(message, mode, **context):
        if message == 'O que eu coloco no GPS pra chegar até aí?':
            entered.set()
            assert release.wait(timeout=15)
        return planned('info', topic='address')

    monkeypatch.setattr('app.agent.parse_turn_plan', classify)
    with TestClient(create_app(tmp_path / 'chat.db', 'ollama')) as client:
        with ThreadPoolExecutor(max_workers=2) as worker:
            slow = worker.submit(send, client, slow_session, 'O que eu coloco no GPS pra chegar até aí?')
            try:
                assert entered.wait(timeout=5)
                fast = worker.submit(send, client, fast_session, 'Qual é o preço?')
                assert 'R$ 45' in reply(fast.result(timeout=5))
                assert not slow.done()
            finally:
                release.set()
            assert 'Endereço fictício' in reply(slow.result(timeout=5))



def test_appointments_only_database_upgrades_without_losing_bookings(tmp_path, day, local_client):
    path = tmp_path / 'legacy.db'
    session = uuid4()
    original = {
        'id': 7, 'customer_id': str(session), 'service': 'corte', 'professional': 'Pedro',
        'start_at': f'{day}T10:00:00', 'end_at': f'{day}T10:30:00', 'price': 45,
        'status': 'confirmed',
    }
    with closing(connect(path)) as db, db:
        db.execute("""
            CREATE TABLE appointments (
                id INTEGER PRIMARY KEY, customer_id TEXT NOT NULL, service TEXT NOT NULL,
                professional TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
                price INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'confirmed'
            )
        """)
        db.execute("""
            INSERT INTO appointments
                (id, customer_id, service, professional, start_at, end_at, price, status)
            VALUES (:id, :customer_id, :service, :professional, :start_at, :end_at, :price, :status)
        """, original)

    with local_client(create_app(path, 'demo')) as client:
        assert appointments(client) == [{
            key: value for key, value in original.items() if key != 'customer_id'
        }]
        assert 'Cancelar' in reply(send(client, session, f"cancelar {original['id']}"))
        assert 'Agendamento cancelado' in reply(send(client, session, 'sim', uuid4()))

    assert BookingStore(path).list(str(session)) == [{**original, 'status': 'cancelled'}]


def test_concurrent_requests_with_same_key_classify_once(tmp_path, monkeypatch):
    entered = Event()
    duplicate_started = Event()
    release = Event()
    calls = []
    session, key = uuid4(), uuid4()
    message = 'O que eu coloco no GPS pra chegar até aí?'

    def classify(message, mode, **context):
        calls.append((message, mode))
        entered.set()
        assert release.wait(timeout=15)
        return planned('info', topic='address')

    def send_duplicate(client):
        duplicate_started.set()
        return send(client, session, message, key)

    monkeypatch.setattr('app.agent.parse_turn_plan', classify)
    with TestClient(create_app(tmp_path / 'chat.db', 'ollama')) as client:
        with ThreadPoolExecutor(max_workers=2) as worker:
            first = worker.submit(send, client, session, message, key)
            try:
                assert entered.wait(timeout=5)
                duplicate = worker.submit(send_duplicate, client)
                assert duplicate_started.wait(timeout=5)
            finally:
                release.set()
            original = first.result(timeout=5)
            replay = duplicate.result(timeout=5)
            assert 'Endereço fictício' in reply(original)
            assert replay.status_code == 200
            assert replay.json() == original.json()
    assert calls == [(message, 'ollama')]
