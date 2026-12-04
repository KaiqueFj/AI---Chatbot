import hashlib
import hmac
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Event

import pytest

from app.agent import Agent
from app.booking import BookingStore
from app.conversation import ConversationStore
from app.whatsapp_outbox import HELD_READY_AT, LEASE_SECONDS, RETRY_SECONDS, PermanentDeliveryError, WhatsAppOutbox
from app.whatsapp_webhook import WhatsAppWebhook


APP_SECRET = b'synthetic-outbox-app-secret'
VERIFY_TOKEN = 'synthetic-outbox-verify-token'
IDENTITY_KEY = b'synthetic-outbox-identity-key-at-least-32-bytes'
PHONE_NUMBER_ID = '123456789012345'
RECIPIENT = 'BR.synthetic-customer'


def make_webhook(path, monkeypatch=None):
    if monkeypatch is not None:
        monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
        monkeypatch.setattr('app.booking.now', lambda: datetime(2030, 6, 3, 8))
    store = BookingStore(path)
    conversations = ConversationStore(store, Agent(store, 'demo'))
    webhook = WhatsAppWebhook(
        conversations,
        app_secret=APP_SECRET,
        verify_token=VERIFY_TOKEN,
        phone_number_id=PHONE_NUMBER_ID,
        identity_key=IDENTITY_KEY,
    )
    return webhook, store


def signed(body):
    return 'sha256=' + hmac.new(APP_SECRET, body, hashlib.sha256).hexdigest()


def body_for(message_id, text, *, sender=RECIPIENT):
    payload = {
        'object': 'whatsapp_business_account',
        'entry': [{
            'changes': [{
                'field': 'messages',
                'value': {
                    'metadata': {'phone_number_id': PHONE_NUMBER_ID},
                    'messages': [{
                        'id': message_id,
                        'type': 'text',
                        'from_user_id': sender,
                        'text': {'body': text},
                    }],
                },
            }],
        }],
    }
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def table_count(path, table):
    with sqlite3.connect(path) as db:
        return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]


def test_receive_enqueues_only_new_replies_and_duplicate_is_suppressed_before_and_after_ack(tmp_path):
    webhook, store = make_webhook(tmp_path / 'dedupe.db')
    body = body_for('wamid-dedupe-1', 'Quanto custa o corte?')

    replies = webhook.receive(body, signed(body))
    assert len(replies) == 1
    assert table_count(store.path, 'whatsapp_outbox') == 1

    assert webhook.receive(body, signed(body)) == []
    assert table_count(store.path, 'whatsapp_outbox') == 1

    sent = []
    assert webhook.outbox.dispatch_one(sent.append) == 'sent'
    assert len(sent) == 1
    assert sent[0].phone_number_id == PHONE_NUMBER_ID
    assert sent[0].recipient_kind == 'business_scoped_id'
    assert sent[0].recipient == RECIPIENT
    assert sent[0].text == replies[0].text
    assert table_count(store.path, 'whatsapp_outbox') == 0
    assert webhook.outbox.dispatch_one(sent.append) == 'empty'

    assert webhook.receive(body, signed(body)) == []
    assert table_count(store.path, 'whatsapp_outbox') == 0


def test_failed_booking_reply_is_retried_after_restart_without_duplicate_booking(tmp_path, monkeypatch):
    webhook, store = make_webhook(tmp_path / 'retry-booking.db', monkeypatch)
    clock = [1000.0]
    webhook.outbox.clock = lambda: clock[0]

    proposal_body = body_for('wamid-proposal', 'Quero corte amanhã às 10h com Pedro')
    proposal, = webhook.receive(proposal_body, signed(proposal_body))
    assert 'Confirmar' in proposal.text
    assert webhook.outbox.dispatch_one(lambda delivery: None) == 'sent'

    confirmation_body = body_for('wamid-booking-confirm', 'sim')
    confirmation, = webhook.receive(confirmation_body, signed(confirmation_body))
    assert 'Agendamento confirmado' in confirmation.text
    assert len(store.list()) == 1

    attempts = []

    def failed_send(delivery):
        attempts.append(delivery)
        raise RuntimeError('synthetic downstream send failure')

    assert webhook.outbox.dispatch_one(failed_send) == 'retry'
    assert len(attempts) == 1
    assert attempts[0].text == confirmation.text
    assert table_count(store.path, 'whatsapp_outbox') == 1
    assert len(store.list()) == 1

    clock[0] += RETRY_SECONDS - 1
    assert webhook.outbox.dispatch_one(lambda delivery: pytest.fail('Retry must wait for its backoff')) == 'empty'
    clock[0] += 1
    restarted_outbox = WhatsAppOutbox(store, clock=lambda: clock[0])
    delivered = []
    assert restarted_outbox.dispatch_one(delivered.append) == 'sent'
    assert delivered[0].text == confirmation.text
    assert delivered[0].recipient == RECIPIENT
    assert len(store.list()) == 1
    assert restarted_outbox.dispatch_one(delivered.append) == 'empty'


def test_outbox_insert_failure_rolls_back_booking_receipt_and_pending_state(tmp_path, monkeypatch):
    path = tmp_path / 'atomic-enqueue.db'
    webhook, store = make_webhook(path, monkeypatch)

    proposal = body_for('wamid-atomic-proposal', 'Quero corte amanhã às 10h com Pedro')
    assert webhook.receive(proposal, signed(proposal))
    assert webhook.outbox.dispatch_one(lambda delivery: None) == 'sent'
    assert table_count(path, 'chat_receipts') == 1

    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TRIGGER reject_outbox BEFORE INSERT ON whatsapp_outbox
            BEGIN
                SELECT RAISE(ABORT, 'synthetic outbox insert failure');
            END;
        """)

    confirmation = body_for('wamid-atomic-confirm', 'sim')
    with pytest.raises(sqlite3.IntegrityError, match='synthetic outbox insert failure'):
        webhook.receive(confirmation, signed(confirmation))

    assert store.list() == []
    assert table_count(path, 'chat_receipts') == 1
    assert table_count(path, 'chat_drafts') == 1
    assert table_count(path, 'whatsapp_outbox') == 0

    with sqlite3.connect(path) as db:
        db.execute('DROP TRIGGER reject_outbox')

    retried, = webhook.receive(confirmation, signed(confirmation))
    assert 'Agendamento confirmado' in retried.text
    assert len(store.list()) == 1
    assert table_count(path, 'chat_receipts') == 2
    assert table_count(path, 'whatsapp_outbox') == 1


def test_outbox_preserves_order_for_each_sender(tmp_path):
    webhook, store = make_webhook(tmp_path / 'sender-order.db')
    events = [
        body_for('wamid-order-a1', 'Quanto custa o corte?', sender='BR.sender-a'),
        body_for('wamid-order-b1', 'Quero falar com atendente', sender='BR.sender-b'),
        body_for('wamid-order-a2', 'Quero falar com atendente', sender='BR.sender-a'),
    ]
    for body in events:
        assert webhook.receive(body, signed(body))

    deliveries = []

    def capture(delivery):
        deliveries.append(delivery)

    assert webhook.outbox.dispatch_one(capture) == 'sent'
    assert webhook.outbox.dispatch_one(capture) == 'sent'
    assert webhook.outbox.dispatch_one(capture) == 'sent'

    a_positions = [index for index, item in enumerate(deliveries) if item.recipient == 'BR.sender-a']
    assert len(a_positions) == 2 and a_positions[0] < a_positions[1]
    assert 'R$ 45' in deliveries[a_positions[0]].text
    assert 'fila local' in deliveries[a_positions[1]].text
    assert webhook.outbox.dispatch_one(capture) == 'empty'


def test_expired_lease_can_be_reclaimed_without_stale_worker_deleting_new_claim(tmp_path):
    webhook, store = make_webhook(tmp_path / 'lease.db')
    body = body_for('wamid-lease-1', 'Quanto custa o corte?')
    webhook.receive(body, signed(body))
    clock = [2000.0]
    outbox = WhatsAppOutbox(store, clock=lambda: clock[0])
    entered = Event()
    release = Event()
    second_entered = Event()
    second_release = Event()
    first_deliveries = []
    second_deliveries = []

    def slow_send(delivery):
        first_deliveries.append(delivery)
        entered.set()
        assert release.wait(timeout=10)

    def reclaim_send(delivery):
        second_deliveries.append(delivery)
        second_entered.set()
        assert second_release.wait(timeout=10)

    with ThreadPoolExecutor(max_workers=2) as worker:
        first = worker.submit(outbox.dispatch_one, slow_send)
        try:
            assert entered.wait(timeout=5)
            assert outbox.dispatch_one(second_deliveries.append) == 'empty'
            clock[0] += LEASE_SECONDS
            second = worker.submit(outbox.dispatch_one, reclaim_send)
            assert second_entered.wait(timeout=5)
            release.set()
            assert first.result(timeout=10) == 'sent'
            assert table_count(store.path, 'whatsapp_outbox') == 1
        finally:
            release.set()
            second_release.set()
        assert second.result(timeout=10) == 'sent'

    assert len(first_deliveries) == len(second_deliveries) == 1
    assert first_deliveries[0].id == second_deliveries[0].id
    assert table_count(store.path, 'whatsapp_outbox') == 0
    assert outbox.dispatch_one(second_deliveries.append) == 'empty'


def test_postgres_runtime_role_can_retry_and_ack_outbox_delivery(postgres_runtime, monkeypatch):
    _, schema, runtime_dsn = postgres_runtime
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.now', lambda: datetime(2030, 6, 3, 8))
    store = BookingStore(postgres_dsn=runtime_dsn, postgres_schema=schema)
    conversations = ConversationStore(store, Agent(store, 'demo'))
    webhook = WhatsAppWebhook(
        conversations,
        app_secret=APP_SECRET,
        verify_token=VERIFY_TOKEN,
        phone_number_id=PHONE_NUMBER_ID,
        identity_key=IDENTITY_KEY,
    )
    clock = [3000.0]
    webhook.outbox.clock = lambda: clock[0]
    proposal = body_for('wamid-postgres-proposal', 'Quero corte amanhã às 10h com Pedro')
    assert webhook.receive(proposal, signed(proposal))
    assert webhook.outbox.dispatch_one(lambda delivery: None) == 'sent'
    confirmation = body_for('wamid-postgres-confirmation', 'sim')
    assert webhook.receive(confirmation, signed(confirmation))

    def failed_send(_delivery):
        raise ConnectionError('synthetic retry')

    assert webhook.outbox.dispatch_one(failed_send) == 'retry'
    assert len(store.list()) == 1
    assert webhook.receive(confirmation, signed(confirmation)) == []
    clock[0] += RETRY_SECONDS
    restarted = WhatsAppOutbox(store, clock=lambda: clock[0])
    delivered = []
    assert restarted.dispatch_one(delivered.append) == 'sent'
    assert len(delivered) == 1
    assert restarted.dispatch_one(delivered.append) == 'empty'

    rejected = body_for('wamid-postgres-held', 'Quais são os preços?')
    assert webhook.receive(rejected, signed(rejected))

    def permanently_failed(_delivery):
        raise PermanentDeliveryError('synthetic rejection')

    assert restarted.dispatch_one(permanently_failed) == 'held'
    with store.connect() as db:
        assert db.execute('SELECT ready_at FROM whatsapp_outbox').fetchone()['ready_at'] == HELD_READY_AT
    later = body_for('wamid-postgres-later', 'Meus agendamentos')
    assert webhook.receive(later, signed(later))
    assert restarted.dispatch_one(delivered.append) == 'sent'
    assert restarted.dispatch_one(delivered.append) == 'empty'
