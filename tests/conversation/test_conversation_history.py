from datetime import datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from app.booking.store import BookingStore
from app.dialogue.history import MAX_TURNS, RETENTION_SECONDS
from app.main import create_app


HISTORY = '/api/customer/conversation'


def local_client(path, mode='demo'):
    return TestClient(create_app(path, mode), base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def send(client, session, message, request_id=None):
    return client.post('/api/chat', json={
        'session_id': session, 'message': message, 'request_id': request_id,
    })


def history(client, session, **kwargs):
    return client.post(HISTORY, json={'session_id': session}, **kwargs)


def test_history_is_off_by_default_and_when_disabled(tmp_path, monkeypatch):
    path = tmp_path / 'disabled.db'
    session = str(uuid4())
    with local_client(path) as client:
        assert client.get('/api/business').json()['conversation_history_enabled'] is False
        assert send(client, session, 'Quais são os preços?').status_code == 200
        assert history(client, session).json() == {'turns': []}

    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    with local_client(path) as client:
        assert history(client, session).json() == {'turns': []}
        assert send(client, session, 'Quero testar um horário').status_code == 200

    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '0')
    with local_client(path) as client:
        assert history(client, session).json() == {'turns': []}


def test_history_survives_restart_and_is_scoped_and_deduplicated(tmp_path, monkeypatch):
    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    path = tmp_path / 'history.db'
    session, other, request_id = (str(uuid4()) for _ in range(3))
    message = 'Quais são os preços?'
    with local_client(path) as client:
        assert client.get('/api/business').json()['conversation_history_enabled'] is True
        original = send(client, session, message, request_id).json()['reply']
        assert send(client, session, message, request_id).json()['reply'] == original
        assert send(client, session, 'Outra mensagem', request_id).status_code == 409
        assert send(client, other, 'meus agendamentos').status_code == 200
    with local_client(path) as client:
        response = history(client, session)
        assert response.headers['Cache-Control'] == 'no-store'
        assert response.json() == {'turns': [{'message': message, 'reply': original}]}
        assert history(client, other).json()['turns'][0]['message'] == 'meus agendamentos'
        assert history(client, session, headers={'origin': 'http://other.test'}).status_code == 403
        assert history(client, session, headers={'host': 'other.test'}).status_code == 403
        metrics = client.get('/metrics').text
        assert f'route="{HISTORY}"' in metrics and session not in metrics and message not in metrics


def test_history_is_trimmed_and_expired_turns_are_hidden_and_purged(tmp_path, monkeypatch):
    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    timestamp = 2_000_000_000
    monkeypatch.setattr('app.dialogue.history.time', lambda: timestamp)
    path = tmp_path / 'retention.db'
    session = str(uuid4())
    messages = [f'Teste sintético {i}' for i in range(MAX_TURNS + 3)]
    with local_client(path) as client:
        for message in messages:
            assert send(client, session, message).status_code == 200
        turns = history(client, session).json()['turns']
        assert [turn['message'] for turn in turns] == messages[-MAX_TURNS:]
        with BookingStore(path).connect() as db:
            assert db.execute('SELECT COUNT(*) FROM chat_history').fetchone()[0] == MAX_TURNS
        timestamp += RETENTION_SECONDS
        assert history(client, session).json() == {'turns': []}

    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '0')
    with local_client(path), BookingStore(path).connect() as db:
        assert db.execute('SELECT COUNT(*) FROM chat_history').fetchone()[0] == 0


def test_booking_and_receipt_roll_back_if_history_cannot_be_saved(tmp_path, monkeypatch):
    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    clock = datetime(2030, 6, 3, 8)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    path = tmp_path / 'atomic.db'
    session, request_id = str(uuid4()), str(uuid4())

    def unavailable(*args):
        raise RuntimeError('synthetic storage failure')

    with local_client(path) as client:
        proposal = send(client, session, 'Quero corte amanhã às 10h com Pedro')
        assert '“sim”' in proposal.json()['reply']
        with monkeypatch.context() as fault:
            fault.setattr('app.dialogue.history.ConversationHistory.record', unavailable)
            assert send(client, session, 'sim', request_id).status_code == 502
        assert BookingStore(path).list() == []
        assert len(history(client, session).json()['turns']) == 1
        assert 'Agendamento confirmado' in send(client, session, 'sim', request_id).json()['reply']
        assert len(BookingStore(path).list(session)) == 1
        assert len(history(client, session).json()['turns']) == 2
