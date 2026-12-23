"""Synthetic signed events and worker assertions shared by WhatsApp tests."""

import hashlib
import hmac
import json
from datetime import datetime
from time import monotonic, sleep

import pytest

from app.agent import Agent
from app.booking.store import BookingStore
from app.dialogue.conversation import ConversationStore
from app.whatsapp.webhook import WhatsAppWebhook


APP_SECRET = b'synthetic-meta-app-secret-not-real'
VERIFY_TOKEN = 'synthetic-webhook-verification-token'
IDENTITY_KEY = b'synthetic-identity-hmac-key-with-at-least-32-bytes'
PHONE_NUMBER_ID = '123456789012345'


def open_channel(**database):
    store = BookingStore(**database)
    return WhatsAppWebhook(
        ConversationStore(store, Agent(store, 'demo')), app_secret=APP_SECRET,
        verify_token=VERIFY_TOKEN, phone_number_id=PHONE_NUMBER_ID, identity_key=IDENTITY_KEY,
    )


def make_webhook(path, monkeypatch=None):
    if monkeypatch is not None:
        monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
        monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    webhook = open_channel(path=path)
    return webhook, webhook.inbox.store


def signed(body):
    signature = hmac.new(APP_SECRET, body, hashlib.sha256).hexdigest()
    return 'sha256=' + signature


def notification(*messages, phone_number_id=PHONE_NUMBER_ID, field='messages'):
    return {
        'object': 'whatsapp_business_account',
        'entry': [{
            'changes': [{
                'field': field,
                'value': {
                    'metadata': {'phone_number_id': phone_number_id},
                    'messages': list(messages),
                },
            }],
        }],
    }


def text_message(message_id, text, *, user_id=None, phone=None, reply_to=None, timestamp=None):
    item = {'id': message_id, 'type': 'text', 'text': {'body': text}}
    if user_id is not None:
        item['from_user_id'] = user_id
    if phone is not None:
        item['from'] = phone
    if reply_to is not None:
        item['context'] = {'id': reply_to}
    if timestamp is not None:
        item['timestamp'] = str(timestamp)
    return item


def encode(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def process_message(webhook, body, signature):
    assert webhook.receive(body, signature).accepted == 1
    assert webhook.inbox.process_one() == 'completed'
    with webhook.inbox.store.connect() as db:
        return dict(db.execute("""
            SELECT recipient, recipient_kind, reply AS text FROM whatsapp_outbox ORDER BY id DESC LIMIT 1
        """).fetchone())


def acknowledge_proposal(webhook, provider_id='wamid.mock-proposal'):
    assert webhook.outbox.dispatch_one(lambda _: provider_id) == 'accepted'
    return provider_id


def accept(webhook, message_id, message, sender='BR.inbound-a', **metadata):
    body = encode(notification(text_message(message_id, message, user_id=sender, **metadata)))
    return webhook.receive(body, signed(body))


def inbox_rows(webhook):
    with webhook.inbox.store.connect() as db:
        return [dict(row) for row in db.execute('SELECT * FROM whatsapp_inbox ORDER BY id')]


def turn_counts(webhook):
    with webhook.inbox.store.connect() as db:
        return tuple(db.execute(f'SELECT COUNT(*) AS total FROM {table}').fetchone()['total']
                     for table in ('appointments', 'chat_receipts', 'whatsapp_outbox'))


def wait_until(predicate, *, timeout=5):
    deadline = monotonic() + timeout
    while not predicate():
        if monotonic() >= deadline:
            pytest.fail('The WhatsApp worker did not reach the expected state')
        sleep(0.01)


def recorded_submission(store, provider_id):
    with store.connect() as db:
        return db.execute('SELECT 1 FROM whatsapp_delivery_attempts WHERE meta_message_id = ?',
                          (provider_id,)).fetchone() is not None
