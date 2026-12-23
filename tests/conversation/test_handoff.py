from uuid import uuid4

from fastapi.testclient import TestClient

from app.booking.store import BookingStore
from app.main import create_app


PHRASE = 'quero falar com um atendente'


def local(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def send(client, customer, message, key=None):
    body = {'session_id': customer, 'message': message, 'request_id': key}
    return client.post('/api/chat', json=body)


def test_local_queue_persists_deduplicates_and_closes(tmp_path):
    path = tmp_path / 'handoff.db'
    customer, other, key = (str(uuid4()) for _ in range(3))
    with local(create_app(path, 'demo')) as client:
        initial = send(client, customer, PHRASE, key)
        assert initial.status_code == 200
        assert 'Pedido #1 registrado' in initial.json()['reply']
        assert send(client, customer, 'posso falar com alguém?').json() == initial.json()
        assert 'Pedido #2 registrado' in send(client, other, PHRASE).json()['reply']
        assert [row['id'] for row in client.get('/api/handoffs').json()['requests']] == [1, 2]

    with local(create_app(path, 'demo')) as client:
        queue = client.get('/api/handoffs').json()['requests']
        assert [row['id'] for row in queue] == [1, 2]
        assert set(queue[0]) == {'id', 'created_at'}
        for _ in range(2):
            assert client.post('/api/handoffs/resolve', json={'ticket_id': 1}).status_code == 204
        assert send(client, customer, PHRASE, key).json() == initial.json()
        assert [row['id'] for row in client.get('/api/handoffs').json()['requests']] == [2]
        assert 'Pedido #3 registrado' in send(client, customer, PHRASE).json()['reply']
        assert client.post('/api/handoffs/resolve', json={'ticket_id': 99}).status_code == 404


def test_model_cannot_queue_and_explicit_request_skips_provider(tmp_path, monkeypatch):
    calls = []

    def infer(message, mode):
        calls.append(message)
        return {'intent': 'handoff'}

    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda message, mode, **context: TurnPlan(actions=[{'kind': 'clarify'}]))
    customer = str(uuid4())
    with local(create_app(tmp_path / 'model.db', 'ollama')) as client:
        text = 'não quero falar com um atendente'
        reply = send(client, customer, text).json()['reply']
        assert 'explicar melhor' in reply
        assert calls == []
        assert client.get('/api/handoffs').json()['requests'] == []
        assert 'Pedido #1 registrado' in send(client, customer, PHRASE).json()['reply']
        assert calls == []


def test_handoff_clears_booking_proposal_and_rolls_back_with_receipt(tmp_path, monkeypatch):
    from datetime import datetime

    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 5, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 5, 8))
    path = tmp_path / 'rollback.db'
    store = BookingStore(path)
    customer, key = str(uuid4()), str(uuid4())
    with local(create_app(path, 'demo')) as client:
        assert '“sim”' in send(client, customer, 'corte amanhã às 10h com Pedro').json()['reply']
        with store.connect(write=True) as db:
            db.execute("""CREATE TRIGGER stop_handoff_receipt BEFORE INSERT ON chat_receipts
                          BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        assert send(client, customer, PHRASE, key).status_code == 502
        assert client.get('/api/handoffs').json()['requests'] == []
        with store.connect(write=True) as db:
            db.execute('DROP TRIGGER stop_handoff_receipt')
        assert send(client, customer, PHRASE, key).status_code == 200
        assert 'Ainda não há' in send(client, customer, 'sim').json()['reply']
        assert store.list() == []


def test_queue_requires_loopback_host_and_same_origin(tmp_path):
    app = create_app(tmp_path / 'access.db', 'demo')
    with local(app) as client:
        assert send(client, str(uuid4()), PHRASE).status_code == 200
        assert client.post('/api/handoffs/resolve', headers={'origin': 'http://other.test'},
                           json={'ticket_id': 1}).status_code == 403
        assert client.get('/api/handoffs', headers={'host': 'subdomain.other.test'}).status_code == 403
        assert client.post('/api/handoffs/resolve', json={'ticket_id': True}).status_code == 422
        assert client.get('/api/handoffs').json()['requests'][0]['id'] == 1
    with TestClient(app, base_url='http://127.0.0.1', client=('192.0.2.1', 50000)) as remote:
        assert remote.get('/api/handoffs').status_code == 403
        assert remote.post('/api/handoffs/resolve', json={'ticket_id': 1}).status_code == 403
