from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingError, BookingStore
from app.main import create_app


THURSDAY = '2030-06-06'
FRIDAY = '2030-06-07'


@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = datetime(2030, 6, 5, 8)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    path = tmp_path / 'reschedule.db'
    return path, BookingStore(path)


def send(client, customer, message, *, request_id=None):
    payload = {'session_id': customer, 'message': message}
    if request_id is not None:
        payload['request_id'] = request_id
    result = client.post('/api/chat', json=payload)
    assert result.status_code == 200, result.text
    return result.json()['reply']


def test_natural_reschedule_preserves_identity_price_and_receipt_after_restart(setup, local_client):
    path, store = setup
    customer = str(uuid4())
    original = store.book(customer, 'barba', THURSDAY, 'Pedro', '15:00')
    with local_client(create_app(path, 'demo')) as client:
        assert f"#{original['id']}" in send(client, customer, 'preciso mudar meu horário de amanhã')
        choices = send(client, customer, 'pode ser sexta depois das 18h?')
        assert '18:30 com Pedro' in choices and '18:00 com Pedro' not in choices
        proposal = send(client, customer, '19h')
        assert '15:00' in proposal and '19:00' in proposal and '“sim”' in proposal
        assert 'responda “sim”' in send(client, customer, 'ok').lower()
        assert store.list(customer) == [original]

    key = str(uuid4())
    with local_client(create_app(path, 'demo')) as client:
        committed = send(client, customer, 'sim', request_id=key)
        assert 'Agendamento alterado!' in committed
        row, = client.get('/api/appointments').json()['appointments']
        assert row['start_at'] == f'{FRIDAY}T19:00:00'
    with local_client(create_app(path, 'demo')) as client:
        assert send(client, customer, 'sim', request_id=key) == committed
        assert 'Ainda não há' in send(client, customer, 'sim')
    assert store.list(customer) == [
        {**original, 'start_at': f'{FRIDAY}T19:00:00', 'end_at': f'{FRIDAY}T19:30:00'},
    ]


def test_other_customer_cannot_select_or_move_appointment(setup):
    path, store = setup
    owner, other = str(uuid4()), str(uuid4())
    appointment = store.book(owner, 'corte', THURSDAY, 'Lucas', '10:00')
    with TestClient(create_app(path, 'demo')) as client:
        reply = send(client, other, f"reagendar #{appointment['id']}")
        assert 'Não encontrei' in reply
        assert 'Lucas' not in reply and '10:00' not in reply
        assert 'Ainda não há' in send(client, other, 'sim')
    with pytest.raises(BookingError):
        store.reschedule(other, appointment['id'], FRIDAY, 'Lucas', '10:00',
                         original_start=appointment['start_at'], original_professional='Lucas')
    assert store.list() == [appointment]


@pytest.mark.parametrize('conflict', ['professional', 'customer'])
def test_conflict_after_proposal_preserves_original(setup, conflict):
    path, store = setup
    customer = str(uuid4())
    original = store.book(customer, 'combo', THURSDAY, 'Pedro', '15:00')
    with TestClient(create_app(path, 'demo')) as client:
        send(client, customer, f"reagendar #{original['id']}")
        assert '“sim”' in send(client, customer, 'sexta às 18h com Pedro')
        if conflict == 'professional':
            store.book('synthetic-other', 'corte', FRIDAY, 'Pedro', '18:30')
        else:
            store.book(customer, 'corte', FRIDAY, 'Lucas', '18:30')
        before = store.list()
        assert 'indisponível' in send(client, customer, 'sim')
        assert store.list() == before


def test_can_move_to_partially_overlapping_old_slot_and_reject_stale_source(setup):
    _, store = setup
    original = store.book('customer', 'combo', THURSDAY, 'Lucas', '14:00')
    original_ref = {'original_start': original['start_at'], 'original_professional': 'Lucas'}
    moved = store.reschedule('customer', original['id'], THURSDAY, 'Lucas', '14:30', **original_ref)
    assert moved['start_at'] == f'{THURSDAY}T14:30:00'
    assert moved['end_at'] == f'{THURSDAY}T15:30:00'
    with pytest.raises(BookingError):
        store.reschedule('customer', original['id'], FRIDAY, 'Lucas', '10:00', **original_ref)
    assert store.list() == [moved]


def test_multiple_matches_ask_for_id_and_intervening_turn_disarms(setup):
    path, store = setup
    customer = str(uuid4())
    original = store.book(customer, 'corte', THURSDAY, 'Lucas', '10:00')
    store.book(customer, 'barba', THURSDAY, 'Pedro', '11:00')
    before = store.list()
    with TestClient(create_app(path, 'demo')) as client:
        assert 'Qual agendamento' in send(client, customer, 'preciso mudar meu horário de amanhã')
        assert 'Ainda não há' in send(client, customer, 'sim')
        send(client, customer, f"reagendar #{original['id']}")
        assert '“sim”' in send(client, customer, 'sexta às 18h')
        send(client, customer, 'quais são os preços?')
        assert 'Ainda não há' in send(client, customer, 'sim')
    assert store.list() == before


def test_receipt_failure_rolls_back_reschedule(setup):
    path, store = setup
    customer = str(uuid4())
    original = store.book(customer, 'corte', THURSDAY, 'Lucas', '10:00')
    with TestClient(create_app(path, 'demo')) as client:
        send(client, customer, f"reagendar #{original['id']}")
        assert '“sim”' in send(client, customer, 'sexta às 18h')
        with store.connect(write=True) as db:
            db.execute(
                """CREATE TRIGGER stop_receipt BEFORE INSERT ON chat_receipts
                   BEGIN SELECT RAISE(ABORT, 'simulated receipt failure'); END"""
            )
        key = str(uuid4())
        result = client.post('/api/chat', json={'session_id': customer, 'message': 'sim', 'request_id': key})
        assert result.status_code == 502
        assert store.list() == [original]
        with store.connect(write=True) as db:
            db.execute('DROP TRIGGER stop_receipt')
        assert 'Agendamento alterado!' in send(client, customer, 'sim', request_id=key)
    assert len(store.list()) == 1
