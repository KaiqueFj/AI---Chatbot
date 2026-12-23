import json
from dataclasses import replace
from datetime import datetime

import httpx
import pytest

from app.agent import Agent
from app.booking.store import BookingStore
from app.dialogue.conversation import ConversationStore
from app.whatsapp.outbox import RETRY_SECONDS, Delivery, WhatsAppOutbox
from app.whatsapp.sender import MetaSendError, MetaWhatsAppSender
from app.whatsapp.webhook import WhatsAppWebhook
from scripts.simulations.whatsapp_webhook_rehearsal import signed_message


PHONE_ID = '990000000000001'
TOKEN = 'synthetic-token-only'
ACCEPTED = {'messages': [{'id': 'wamid.synthetic-accepted'}]}


def make_sender(client):
    return MetaWhatsAppSender(client, api_version='v27.0', phone_number_id=PHONE_ID, access_token=TOKEN)


@pytest.mark.parametrize(('kind', 'value', 'target'), [
    ('phone', '15550100001', {'to': '+15550100001'}),
    ('business_scoped_id', 'BR.990000000000003', {'recipient': 'BR.990000000000003'}),
])
def test_posts_one_text_request_for_the_configured_business_and_recipient(kind, value, target):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=ACCEPTED)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        make_sender(client).send(Delivery(1, PHONE_ID, kind, value, 'Horário confirmado.'))

    request, = requests
    assert request.method == 'POST'
    assert str(request.url) == f'https://graph.facebook.com/v27.0/{PHONE_ID}/messages'
    assert request.headers['Authorization'] == f'Bearer {TOKEN}'
    assert request.extensions['timeout']['read'] == 10.0
    assert json.loads(request.content) == {
        'messaging_product': 'whatsapp',
        'recipient_type': 'individual',
        **target,
        'type': 'text',
        'text': {'body': 'Horário confirmado.'},
    }


@pytest.mark.parametrize('response', [
    httpx.Response(429, json={'error': {'message': 'Do not log this body'}}),
    httpx.Response(503),
    httpx.Response(200, json={'messages': [{'id': ''}]}),
    httpx.Response(200, text='<html>Unexpected response</html>'),
    httpx.Response(200, json={'messages': [], 'error': {'message': TOKEN}}),
    httpx.Response(307, headers={'Location': 'https://other.invalid/messages'}),
])
def test_failure_or_invalid_ack_does_not_tell_the_outbox_to_delete(response):
    requests = []

    def handler(request):
        requests.append(request)
        return response

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        with pytest.raises(MetaSendError) as error:
            make_sender(client).send(Delivery(1, PHONE_ID, 'phone', '15550100001', 'Test reply.'))
    assert len(requests) == 1
    assert TOKEN not in str(error.value)
    assert 'Do not log this body' not in str(error.value)


def test_request_timeout_is_reported_without_its_private_details():
    def handler(request):
        raise httpx.ReadTimeout(TOKEN, request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(MetaSendError, match='request failed') as error:
            make_sender(client).send(Delivery(1, PHONE_ID, 'phone', '15550100001', 'Test reply.'))
    assert TOKEN not in str(error.value)


def test_retry_after_header_and_callback_data_are_preserved():
    def handler(request):
        assert json.loads(request.content)['biz_opaque_callback_data'] == 'test-callback'
        return httpx.Response(429, headers={'Retry-After': '75'})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(MetaSendError) as error:
            make_sender(client).send(Delivery(1, PHONE_ID, 'phone', '15550100001', 'Test reply.', 'test-callback'))
    assert error.value.retry_after == 75


def test_rejects_cross_business_or_invalid_pending_payload_before_request():
    valid = Delivery(1, PHONE_ID, 'phone', '15550100001', 'Test reply.')

    def unexpected_call(_request):
        pytest.fail('Invalid queued reply must be rejected before sending')

    with httpx.Client(transport=httpx.MockTransport(unexpected_call)) as client:
        sender = make_sender(client)
        for invalid in (
            replace(valid, phone_number_id='990000000000002'),
            replace(valid, recipient='not-a-number'),
            replace(valid, text=' '),
            replace(valid, text='a' * 4097),
        ):
            with pytest.raises(MetaSendError):
                sender.send(invalid)


def test_rate_limit_keeps_booking_confirmation_queued_until_meta_accepts(tmp_path, monkeypatch):
    def monday():
        return datetime(2030, 6, 3, 8)

    monkeypatch.setattr('app.agent.now', monday)
    monkeypatch.setattr('app.booking.store.now', monday)
    store = BookingStore(tmp_path / 'sender.db')
    secret = b'local-test-only'
    webhook = WhatsAppWebhook(
        ConversationStore(store, Agent(store)), app_secret=secret, verify_token='test-verify',
        phone_number_id=PHONE_ID, identity_key=b'synthetic-local-identity-key-32!',
    )
    clock = 1000
    worker = WhatsAppOutbox(store, clock=lambda: clock)
    proposal = signed_message(secret, PHONE_ID, 'wamid.test-proposal', 'Quero corte amanhã às 10h com Pedro')
    confirmation = signed_message(secret, PHONE_ID, 'wamid.test-confirmation', 'sim',
                                  reply_to='wamid.synthetic-1')
    attempts = []
    statuses = iter((200, 429, 200))

    def mock_meta(request):
        attempts.append(json.loads(request.content))
        status = next(statuses)
        payload = {'messages': [{'id': f'wamid.synthetic-{len(attempts)}'}]}
        return httpx.Response(status, json=payload if status == 200 else {'error': {'code': 130429}})

    with httpx.Client(transport=httpx.MockTransport(mock_meta)) as client:
        sender = make_sender(client)
        webhook.receive(*proposal)
        assert webhook.inbox.process_one() == 'completed'
        assert worker.dispatch_one(sender.send) == 'accepted'
        assert store.list() == []
        webhook.receive(*confirmation)
        assert webhook.inbox.process_one() == 'completed'
        assert worker.dispatch_one(sender.send) == 'retry'
        booked, = store.list()
        assert webhook.receive(*confirmation).duplicates == 1
        assert worker.dispatch_one(sender.send) == 'empty'
        clock += RETRY_SECONDS
        restarted = WhatsAppOutbox(BookingStore(store.path), clock=lambda: clock)
        assert restarted.dispatch_one(sender.send) == 'accepted'
        assert restarted.dispatch_one(sender.send) == 'empty'

    assert attempts[1].pop('biz_opaque_callback_data') != attempts[2].pop('biz_opaque_callback_data')
    assert attempts[1] == attempts[2]
    assert 'Agendamento confirmado' in attempts[2]['text']['body']
    assert store.list() == [booked]
