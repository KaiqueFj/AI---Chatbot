import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Event
from time import monotonic, sleep

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import Agent
from app.booking.store import BookingStore
from app.dialogue.conversation import ConversationStore
from app.whatsapp.http import create_whatsapp_rehearsal_app
from app.whatsapp.outbox import HELD_READY_AT, RETRY_SECONDS
from app.whatsapp.sender import MetaWhatsAppSender
from app.whatsapp.webhook import MAX_WEBHOOK_BYTES, WhatsAppWebhook
from scripts.simulations.whatsapp_webhook_rehearsal import signed_message


PHONE_ID = '990000000000001'
SECRET = b'synthetic-webhook-secret'
VERIFY = 'synthetic-verify-token'
ENDPOINT = '/webhooks/whatsapp'


@pytest.fixture
def channel(tmp_path, monkeypatch):
    def monday():
        return datetime(2030, 6, 3, 8)

    monkeypatch.setattr('app.agent.now', monday)
    monkeypatch.setattr('app.booking.store.now', monday)
    store = BookingStore(tmp_path / 'http.db')
    webhook = WhatsAppWebhook(
        ConversationStore(store, Agent(store)), app_secret=SECRET, verify_token=VERIFY,
        phone_number_id=PHONE_ID, identity_key=b'synthetic-local-identity-key-32!',
    )
    return store, webhook


def client_for(app, *, host='127.0.0.1', base_url='http://127.0.0.1'):
    return TestClient(app, base_url=base_url, client=(host, 50000))


def post(client, message_id, message, *, reply_to=None):
    body, signature = signed_message(SECRET, PHONE_ID, message_id, message, reply_to=reply_to)
    return client.post(ENDPOINT, content=body, headers={'X-Hub-Signature-256': signature})


def queued_times(store):
    with store.connect() as db:
        return [row['ready_at'] for row in db.execute(
            'SELECT ready_at FROM whatsapp_outbox WHERE delivery_state IS NULL ORDER BY id',
        )]


def wait_until(predicate):
    deadline = monotonic() + 5
    while not predicate():
        if monotonic() >= deadline:
            pytest.fail('The local delivery worker did not reach the expected state')
        sleep(0.01)


def test_webhook_challenge_and_requests_require_local_authentic_input(channel):
    store, webhook = channel

    def unexpected_send(_delivery):
        pytest.fail('Unauthenticated webhook must not queue any delivery')

    app = create_whatsapp_rehearsal_app(webhook, unexpected_send, poll_seconds=0.01)
    params = {'hub.mode': 'subscribe', 'hub.verify_token': VERIFY, 'hub.challenge': '12345'}
    with client_for(app) as client:
        response = client.get(ENDPOINT, params=params)
        assert response.status_code == 200 and response.text == '12345'
        assert response.headers['cache-control'] == 'no-store'
        assert client.get(ENDPOINT, params={**params, 'hub.verify_token': 'wrong'}).status_code == 403
        duplicate_token = [*params.items(), ('hub.verify_token', VERIFY)]
        assert client.get(ENDPOINT, params=duplicate_token).status_code == 403

        body, valid = signed_message(SECRET, PHONE_ID, 'wamid.wrong', 'Quero corte amanhã às 10h com Pedro')
        assert client.post(ENDPOINT, content=body).status_code == 403
        assert client.post(ENDPOINT, content=body + b' ', headers={'X-Hub-Signature-256': valid}).status_code == 403
        duplicate_signature = [('X-Hub-Signature-256', valid), ('X-Hub-Signature-256', valid)]
        assert client.post(ENDPOINT, content=body, headers=duplicate_signature).status_code == 403
        assert client.post(ENDPOINT, content=b' ' * (MAX_WEBHOOK_BYTES + 1),
                           headers={'X-Hub-Signature-256': valid}).status_code == 413
    for remote in (client_for(app, host='192.0.2.10'), client_for(app, base_url='http://other.invalid')):
        assert remote.get(ENDPOINT, params=params).status_code == 403
        assert post(remote, 'wamid.remote', 'Quero corte amanhã às 10h com Pedro').status_code == 403

    assert store.list() == []
    assert queued_times(store) == []
    assert webhook.inbox.queue_stats().depth == 0


def test_acknowledges_while_inference_is_blocked(channel, monkeypatch):
    store, webhook = channel
    entered, release = Event(), Event()
    agent = webhook.inbox.conversations.agent
    interpret = agent.interpret

    def blocked(message):
        entered.set()
        assert release.wait(timeout=10)
        return interpret(message)

    monkeypatch.setattr(agent, 'interpret', blocked)
    sent = []

    def capture(delivery):
        sent.append(delivery)
        return 'wamid.blocked-reply'

    app = create_whatsapp_rehearsal_app(webhook, capture, poll_seconds=0.01)
    with client_for(app) as client, ThreadPoolExecutor() as executor:
        acknowledgment = executor.submit(post, client, 'wamid.blocked', 'Quanto custa o corte?')
        try:
            assert entered.wait(timeout=5)
            assert acknowledgment.result(timeout=2).status_code == 200
            assert post(client, 'wamid.blocked', 'Quanto custa o corte?').status_code == 200
            assert webhook.inbox.queue_stats().depth == 1
            assert queued_times(store) == [] and sent == []
        finally:
            release.set()
        wait_until(lambda: len(sent) == 1 and webhook.inbox.queue_stats().depth == 0)
    metrics = app.state.telemetry.render()
    assert 'barber_whatsapp_inbound_events_total{outcome="duplicate"} 1' in metrics
    assert 'barber_whatsapp_inbound_processing_total{outcome="completed"} 1' in metrics
    assert 'barber_whatsapp_inbound_processing_duration_seconds_count{outcome="completed"} 1' in metrics
    assert 'barber_api_request_duration_seconds_count{method="POST",route="/webhooks/whatsapp"} 2' in metrics
    assert 'barber_whatsapp_inbound_worker_poll_age_seconds ' in metrics


def test_webhook_returns_503_when_inbox_insert_fails(channel):
    store, webhook = channel
    with store.connect(write=True) as db:
        db.execute("""
            CREATE TRIGGER reject_inbox BEFORE INSERT ON whatsapp_inbox
            BEGIN SELECT RAISE(ABORT, 'synthetic inbox write failure'); END
        """)
    app = create_whatsapp_rehearsal_app(webhook, lambda _: 'wamid.retry-accepted', poll_seconds=0.01)
    with client_for(app) as client:
        assert post(client, 'wamid.write-failure', 'Quanto custa o corte?').status_code == 503
        assert webhook.inbox.queue_stats().depth == 0
        with store.connect(write=True) as db:
            db.execute('DROP TRIGGER reject_inbox')
        assert post(client, 'wamid.write-failure', 'Quanto custa o corte?').status_code == 200
        wait_until(lambda: webhook.inbox.queue_stats().depth == 0)


def test_http_worker_retries_transient_and_holds_permanent_failures(channel):
    store, webhook = channel
    now = 1000
    webhook.outbox.clock = lambda: now
    webhook.outbox.jitter = lambda low, high: high
    attempts = []

    def mock_meta(request):
        payload = json.loads(request.content)
        content = payload[payload['type']]['body']
        attempts.append(content['text'] if payload['type'] == 'interactive' else content)
        if code := {2: 130429, 4: 131047}.get(len(attempts)):
            return httpx.Response(400, json={'error': {'code': code}})
        return httpx.Response(200, json={'messages': [{'id': f'wamid.synthetic-{len(attempts)}'}]})

    with httpx.Client(transport=httpx.MockTransport(mock_meta)) as transport:
        sender = MetaWhatsAppSender(transport, api_version='v27.0', phone_number_id=PHONE_ID,
                                    access_token='synthetic-test-token')
        app = create_whatsapp_rehearsal_app(webhook, sender.send, poll_seconds=0.01)
        with client_for(app) as client:
            assert post(client, 'wamid.proposal', 'Quero corte amanhã às 10h com Pedro').status_code == 200
            wait_until(lambda: len(attempts) == 1 and queued_times(store) == [])
            assert store.list() == []

            assert post(client, 'wamid.confirm', 'sim', reply_to='wamid.synthetic-1').status_code == 200
            wait_until(lambda: queued_times(store) == [1000 + RETRY_SECONDS])
            booking, = store.list()
            assert post(client, 'wamid.confirm', 'sim').status_code == 200
            assert post(client, 'wamid.confirm', 'não').status_code == 200
            assert queued_times(store) == [1000 + RETRY_SECONDS]
            assert len(attempts) == 2

            now += RETRY_SECONDS
            wait_until(lambda: len(attempts) == 3 and queued_times(store) == [])
            assert attempts[1] == attempts[2]

            assert post(client, 'wamid.cancel', f"Cancelar #{booking['id']}").status_code == 200
            wait_until(lambda: queued_times(store) == [HELD_READY_AT])
            assert store.list() == [booking]
            assert post(client, 'wamid.list', 'Meus agendamentos').status_code == 200
            wait_until(lambda: len(attempts) == 5 and queued_times(store) == [HELD_READY_AT])

        with client_for(app) as client:
            now += RETRY_SECONDS * 2
            assert post(client, 'wamid.after-restart', 'Quanto custa o corte?').status_code == 200
            wait_until(lambda: len(attempts) == 6 and queued_times(store) == [HELD_READY_AT])
        assert len(attempts) == 6
        assert store.list() == [booking]
