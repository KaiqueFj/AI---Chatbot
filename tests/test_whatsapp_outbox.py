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
from app.whatsapp_inbox import RETRY_SECONDS as INBOUND_RETRY_SECONDS
from app.whatsapp_outbox import HELD_READY_AT, LEASE_SECONDS, RETRY_SECONDS, PermanentDeliveryError, WhatsAppOutbox
from app.whatsapp_webhook import WhatsAppWebhook
from test_whatsapp_webhook import process_message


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


def body_for(message_id, text, *, sender=RECIPIENT, reply_to=None):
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
                        **({'context': {'id': reply_to}} if reply_to else {}),
                    }],
                },
            }],
        }],
    }
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def table_count(path, table):
    with sqlite3.connect(path) as db:
        predicate = ' WHERE delivery_state IS NULL' if table == 'whatsapp_outbox' else ''
        return db.execute(f'SELECT COUNT(*) FROM {table}{predicate}').fetchone()[0]


def acknowledge(delivery):
    return f'wamid.mock-{delivery.id}'


def capture_acknowledgment(deliveries):
    def send(delivery):
        deliveries.append(delivery)
        return acknowledge(delivery)
    return send


def test_receive_enqueues_only_new_replies_and_duplicate_is_suppressed_before_and_after_ack(tmp_path):
    webhook, store = make_webhook(tmp_path / 'dedupe.db')
    body = body_for('wamid-dedupe-1', 'Quanto custa o corte?')

    reply = process_message(webhook, body, signed(body))
    assert table_count(store.path, 'whatsapp_outbox') == 1

    assert webhook.receive(body, signed(body)).duplicates == 1
    assert table_count(store.path, 'whatsapp_outbox') == 1

    sent = []
    assert webhook.outbox.dispatch_one(capture_acknowledgment(sent)) == 'accepted'
    assert len(sent) == 1
    assert sent[0].phone_number_id == PHONE_NUMBER_ID
    assert sent[0].recipient_kind == 'business_scoped_id'
    assert sent[0].recipient == RECIPIENT
    assert sent[0].text == reply['text']
    assert table_count(store.path, 'whatsapp_outbox') == 0
    assert webhook.outbox.dispatch_one(acknowledge) == 'empty'
    with store.connect() as db:
        row = db.execute('SELECT delivery_state, reply, recipient FROM whatsapp_outbox').fetchone()
        assert tuple(row) == ('accepted', '', '')

    assert webhook.receive(body, signed(body)).duplicates == 1
    assert table_count(store.path, 'whatsapp_outbox') == 0


def test_failed_booking_reply_is_retried_after_restart_without_duplicate_booking(tmp_path, monkeypatch):
    webhook, store = make_webhook(tmp_path / 'retry-booking.db', monkeypatch)
    clock = [1000.0]
    webhook.outbox.clock = lambda: clock[0]
    webhook.outbox.jitter = lambda low, high: high

    proposal_body = body_for('wamid-proposal', 'Quero corte amanhã às 10h com Pedro')
    proposal = process_message(webhook, proposal_body, signed(proposal_body))
    assert 'Confirmar' in proposal['text']
    assert webhook.outbox.dispatch_one(acknowledge) == 'accepted'

    confirmation_body = body_for('wamid-booking-confirm', 'sim', reply_to='wamid.mock-1')
    confirmation = process_message(webhook, confirmation_body, signed(confirmation_body))
    assert 'Agendamento confirmado' in confirmation['text']
    assert len(store.list()) == 1

    attempts = []

    def failed_send(delivery):
        attempts.append(delivery)
        raise RuntimeError('synthetic downstream send failure')

    assert webhook.outbox.dispatch_one(failed_send) == 'retry'
    assert len(attempts) == 1
    assert attempts[0].text == confirmation['text']
    assert table_count(store.path, 'whatsapp_outbox') == 1
    assert len(store.list()) == 1

    clock[0] += RETRY_SECONDS - 1
    assert webhook.outbox.dispatch_one(lambda delivery: pytest.fail('Retry must wait for its backoff')) == 'empty'
    clock[0] += 1
    restarted_outbox = WhatsAppOutbox(store, clock=lambda: clock[0])
    delivered = []
    assert restarted_outbox.dispatch_one(capture_acknowledgment(delivered)) == 'accepted'
    assert delivered[0].text == confirmation['text']
    assert delivered[0].recipient == RECIPIENT
    assert len(store.list()) == 1
    assert restarted_outbox.dispatch_one(acknowledge) == 'empty'


def test_outbox_insert_failure_rolls_back_booking_receipt_and_pending_state(tmp_path, monkeypatch):
    path = tmp_path / 'atomic-enqueue.db'
    webhook, store = make_webhook(path, monkeypatch)
    clock = [1000]
    webhook.inbox.clock = lambda: clock[0]
    webhook.outbox.clock = lambda: clock[0]

    proposal = body_for('wamid-atomic-proposal', 'Quero corte amanhã às 10h com Pedro')
    process_message(webhook, proposal, signed(proposal))
    assert webhook.outbox.dispatch_one(acknowledge) == 'accepted'
    assert table_count(path, 'chat_receipts') == 1

    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TRIGGER reject_outbox BEFORE INSERT ON whatsapp_outbox
            BEGIN
                SELECT RAISE(ABORT, 'synthetic outbox insert failure');
            END;
        """)

    confirmation = body_for('wamid-atomic-confirm', 'sim', reply_to='wamid.mock-1')
    assert webhook.receive(confirmation, signed(confirmation)).accepted == 1
    assert webhook.inbox.process_one() == 'retry'

    assert store.list() == []
    assert table_count(path, 'chat_receipts') == 1
    assert table_count(path, 'chat_drafts') == 1
    assert table_count(path, 'whatsapp_outbox') == 0

    with sqlite3.connect(path) as db:
        db.execute('DROP TRIGGER reject_outbox')

    clock[0] += INBOUND_RETRY_SECONDS
    assert webhook.inbox.process_one() == 'completed'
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
        process_message(webhook, body, signed(body))

    deliveries = []

    capture = capture_acknowledgment(deliveries)
    assert webhook.outbox.dispatch_one(capture) == 'accepted'
    assert webhook.outbox.dispatch_one(capture) == 'accepted'
    assert webhook.outbox.dispatch_one(capture) == 'accepted'

    a_positions = [index for index, item in enumerate(deliveries) if item.recipient == 'BR.sender-a']
    assert len(a_positions) == 2 and a_positions[0] < a_positions[1]
    assert 'R$ 45' in deliveries[a_positions[0]].text
    assert 'fila local' in deliveries[a_positions[1]].text
    assert webhook.outbox.dispatch_one(capture) == 'empty'


def test_expired_lease_can_be_reclaimed_without_stale_failure_overwriting_new_claim(tmp_path):
    webhook, store = make_webhook(tmp_path / 'lease.db')
    body = body_for('wamid-lease-1', 'Quanto custa o corte?')
    process_message(webhook, body, signed(body))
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
        raise ConnectionError('synthetic late failure')

    def reclaim_send(delivery):
        second_deliveries.append(delivery)
        second_entered.set()
        assert second_release.wait(timeout=10)
        return acknowledge(delivery)

    with ThreadPoolExecutor(max_workers=2) as worker:
        first = worker.submit(outbox.dispatch_one, slow_send)
        try:
            assert entered.wait(timeout=5)
            assert outbox.dispatch_one(second_deliveries.append) == 'empty'
            clock[0] += LEASE_SECONDS
            second = worker.submit(outbox.dispatch_one, reclaim_send)
            assert second_entered.wait(timeout=5)
            release.set()
            assert first.result(timeout=10) == 'superseded'
            assert table_count(store.path, 'whatsapp_outbox') == 1
        finally:
            release.set()
            second_release.set()
        assert second.result(timeout=10) == 'accepted'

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
    process_message(webhook, proposal, signed(proposal))
    assert webhook.outbox.dispatch_one(acknowledge) == 'accepted'
    confirmation = body_for('wamid-postgres-confirmation', 'sim', reply_to='wamid.mock-1')
    process_message(webhook, confirmation, signed(confirmation))

    def failed_send(_delivery):
        raise ConnectionError('synthetic retry')

    assert webhook.outbox.dispatch_one(failed_send) == 'retry'
    assert len(store.list()) == 1
    assert webhook.receive(confirmation, signed(confirmation)).duplicates == 1
    clock[0] += RETRY_SECONDS
    restarted = WhatsAppOutbox(store, clock=lambda: clock[0])
    delivered = []
    assert restarted.dispatch_one(capture_acknowledgment(delivered)) == 'accepted'
    assert len(delivered) == 1
    assert restarted.dispatch_one(delivered.append) == 'empty'

    rejected = body_for('wamid-postgres-held', 'Quais são os preços?')
    process_message(webhook, rejected, signed(rejected))

    def permanently_failed(_delivery):
        raise PermanentDeliveryError('synthetic rejection')

    assert restarted.dispatch_one(permanently_failed) == 'held'
    with store.connect() as db:
        assert db.execute('SELECT ready_at FROM whatsapp_outbox WHERE delivery_state IS NULL').fetchone()['ready_at'] == HELD_READY_AT
    later = body_for('wamid-postgres-later', 'Meus agendamentos')
    process_message(webhook, later, signed(later))
    assert restarted.dispatch_one(capture_acknowledgment(delivered)) == 'accepted'
    assert restarted.dispatch_one(delivered.append) == 'empty'
