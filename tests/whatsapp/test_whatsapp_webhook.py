import sqlite3

import pytest

from app.agent import Agent
from app.booking.store import BookingStore
from app.dialogue.conversation import ConversationStore
from app.whatsapp.webhook import (
    WebhookAuthenticationError,
    WebhookPayloadError,
    WhatsAppWebhook,
)
from .support import (
    APP_SECRET, IDENTITY_KEY, PHONE_NUMBER_ID, VERIFY_TOKEN, acknowledge_proposal,
    encode, make_webhook, notification, process_message, signed, text_message,
)


def database_counts(path):
    with sqlite3.connect(path) as db:
        return {
            'receipts': db.execute('SELECT COUNT(*) FROM chat_receipts').fetchone()[0],
            'drafts': db.execute('SELECT COUNT(*) FROM chat_drafts').fetchone()[0],
            'appointments': db.execute('SELECT COUNT(*) FROM appointments').fetchone()[0],
            'inbox': db.execute('SELECT COUNT(*) FROM whatsapp_inbox').fetchone()[0],
        }


def test_subscription_verification_requires_expected_mode_token_and_numeric_challenge(tmp_path):
    webhook, _ = make_webhook(tmp_path / 'subscription.db')

    assert webhook.verify_subscription('subscribe', VERIFY_TOKEN, '123456') == '123456'
    for mode, token, challenge in (
        ('subscribe', 'wrong-token', '123456'),
        ('not-subscribe', VERIFY_TOKEN, '123456'),
        ('subscribe', VERIFY_TOKEN, '123abc'),
    ):
        with pytest.raises(WebhookAuthenticationError):
            webhook.verify_subscription(mode, token, challenge)


@pytest.mark.parametrize('config', [
    {'app_secret': b'', 'verify_token': VERIFY_TOKEN, 'phone_number_id': PHONE_NUMBER_ID,
     'identity_key': IDENTITY_KEY},
    {'app_secret': APP_SECRET, 'verify_token': '', 'phone_number_id': PHONE_NUMBER_ID,
     'identity_key': IDENTITY_KEY},
    {'app_secret': APP_SECRET, 'verify_token': VERIFY_TOKEN, 'phone_number_id': 'not-a-number',
     'identity_key': IDENTITY_KEY},
    {'app_secret': APP_SECRET, 'verify_token': VERIFY_TOKEN, 'phone_number_id': PHONE_NUMBER_ID,
     'identity_key': b'too-short'},
])
def test_webhook_rejects_invalid_configuration(tmp_path, config):
    store = BookingStore(tmp_path / 'config.db')
    conversations = ConversationStore(store, Agent(store, 'demo'))
    with pytest.raises(ValueError, match='Invalid WhatsApp webhook configuration'):
        WhatsAppWebhook(conversations, **config)


def test_signed_raw_body_is_required_and_invalid_signature_has_no_effects(tmp_path):
    path = tmp_path / 'signature.db'
    webhook, _ = make_webhook(path)
    body = encode(notification(text_message('wamid-sig-1', 'Quero corte amanhã às 10h', user_id='BR.123456')))
    signature = signed(body)

    with pytest.raises(WebhookAuthenticationError):
        webhook.receive(body, None)
    with pytest.raises(WebhookAuthenticationError):
        webhook.receive(body, 'sha256=' + '0' * 64)
    with pytest.raises(WebhookAuthenticationError):
        webhook.receive(body + b' ', signature)

    assert database_counts(path) == {'receipts': 0, 'drafts': 0, 'appointments': 0, 'inbox': 0}


def test_verifies_batch_before_processing_any_text_message(tmp_path):
    path = tmp_path / 'batch-validation.db'
    webhook, _ = make_webhook(path)
    payload = notification(
        text_message('wamid-valid-first', 'Quero corte amanhã às 10h com Pedro', user_id='BR.123456'),
        text_message('wamid-invalid-second', '   ', user_id='BR.123456'),
    )
    body = encode(payload)

    with pytest.raises(WebhookPayloadError):
        webhook.receive(body, signed(body))

    assert database_counts(path) == {'receipts': 0, 'drafts': 0, 'appointments': 0, 'inbox': 0}


def test_ignores_status_non_text_and_other_phone_number_notifications(tmp_path):
    webhook, _ = make_webhook(tmp_path / 'ignored.db')
    status = {
        'field': 'messages',
        'value': {'metadata': {'phone_number_id': PHONE_NUMBER_ID}, 'statuses': [{'status': 'delivered'}]},
    }
    non_text = text_message('wamid-image', '', user_id='BR.123456')
    non_text['type'] = 'image'
    body = encode({
        'object': 'whatsapp_business_account',
        'entry': [{
            'changes': [
                status,
                {'field': 'messages', 'value': {
                    'metadata': {'phone_number_id': PHONE_NUMBER_ID}, 'messages': [non_text],
                }},
                {'field': 'messages', 'value': {
                    'metadata': {'phone_number_id': '987654321'}, 'messages': [
                        text_message('wamid-other-shop', 'Quero corte amanhã às 10h', user_id='BR.654321'),
                    ],
                }},
                {'field': 'account_alerts', 'value': {'notice': 'ignored'}},
            ],
        }],
    })

    receipt = webhook.receive(body, signed(body))
    assert (receipt.accepted, receipt.duplicates) == (0, 0)


def test_uses_phone_for_delivery_and_business_scoped_id_for_conversation(tmp_path, monkeypatch):
    webhook, store = make_webhook(tmp_path / 'identity.db', monkeypatch)
    same_phone = '5511999999999'
    first_body = encode(notification(text_message(
        'wamid-first-proposal', 'Quero corte amanhã às 10h com Pedro',
        user_id='BR.user-one', phone=same_phone,
    )))
    first_reply = process_message(webhook, first_body, signed(first_body))
    assert first_reply['recipient'] == same_phone
    assert first_reply['recipient_kind'] == 'phone'
    with store.connect() as db:
        queued = db.execute('SELECT recipient_kind, recipient FROM whatsapp_outbox').fetchone()
    assert (queued['recipient_kind'], queued['recipient']) == ('phone', same_phone)
    proposal_id = acknowledge_proposal(webhook)

    second_body = encode(notification(text_message(
        'wamid-second-confirm', 'sim', user_id='BR.user-two', phone=same_phone, reply_to=proposal_id,
    )))
    second_reply = process_message(webhook, second_body, signed(second_body))
    assert second_reply['recipient'] == same_phone
    assert second_reply['recipient_kind'] == 'phone'
    assert 'Ainda não há' in second_reply['text']
    assert store.list() == []

    confirm_body = encode(notification(text_message(
        'wamid-first-confirm', 'sim', user_id='BR.user-one', reply_to=proposal_id,
    )))
    confirmation = process_message(webhook, confirm_body, signed(confirm_body))
    assert confirmation['recipient'] == 'BR.user-one'
    assert confirmation['recipient_kind'] == 'business_scoped_id'
    assert 'Agendamento confirmado' in confirmation['text']
    appointment, = store.list()
    assert appointment['customer_id'].startswith('wa:')
    assert appointment['start_at'] == '2030-06-04T10:00:00'


def test_phone_fallback_is_used_when_business_scoped_id_is_absent(tmp_path):
    webhook, _ = make_webhook(tmp_path / 'phone-fallback.db')
    body = encode(notification(text_message(
        'wamid-phone-only', 'Quanto custa o corte?', phone='5511987654321',
    )))

    reply = process_message(webhook, body, signed(body))

    assert reply['recipient'] == '5511987654321'
    assert reply['recipient_kind'] == 'phone'
    assert 'R$ 45' in reply['text']


def test_duplicate_booking_confirmation_is_suppressed_after_adapter_restart(tmp_path, monkeypatch):
    path = tmp_path / 'dedup.db'
    webhook, store = make_webhook(path, monkeypatch)
    sender = {'user_id': 'BR.customer-unique'}

    proposal_body = encode(notification(text_message(
        'wamid-proposal', 'Quero corte amanhã às 10h com Pedro', **sender,
    )))
    process_message(webhook, proposal_body, signed(proposal_body))
    proposal_id = acknowledge_proposal(webhook)

    confirmation_body = encode(notification(text_message(
        'wamid-confirmation', 'sim', reply_to=proposal_id, **sender,
    )))
    confirmed = process_message(webhook, confirmation_body, signed(confirmation_body))
    assert 'Agendamento confirmado' in confirmed['text']
    assert len(store.list()) == 1

    restarted, restarted_store = make_webhook(path, monkeypatch)
    assert restarted.receive(confirmation_body, signed(confirmation_body)).duplicates == 1
    assert len(restarted_store.list()) == 1

    changed_body = encode(notification(text_message(
        'wamid-confirmation', 'cancelar 1', **sender,
    )))
    assert restarted.receive(changed_body, signed(changed_body)).duplicates == 1
    assert restarted.inbox.process_one() == 'empty'
    assert len(restarted_store.list()) == 1
