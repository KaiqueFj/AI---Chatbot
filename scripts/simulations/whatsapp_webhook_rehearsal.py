"""Run the inbound webhook adapter with fictional signed events and scratch SQLite."""

import json
from datetime import timedelta
from hmac import digest
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from app.agent import Agent
from app.booking.store import BookingStore, now
from app.dialogue.conversation import ConversationStore
from app.whatsapp.outbox import RETRY_SECONDS, WhatsAppOutbox
from app.whatsapp.sender import MetaWhatsAppSender
from app.whatsapp.webhook import WhatsAppWebhook


def signed_message(
    secret: bytes, phone_number_id: str, message_id: str, text: str, *, reply_to: str | None = None,
    sender: str = 'BR.990000000000003',
) -> tuple[bytes, str]:
    body = json.dumps({
        'object': 'whatsapp_business_account',
        'entry': [{
            'id': '990000000000002',
            'changes': [{
                'field': 'messages',
                'value': {
                    'messaging_product': 'whatsapp',
                    'metadata': {'phone_number_id': phone_number_id},
                    'messages': [{
                        'type': 'text',
                        'id': message_id,
                        'from_user_id': sender,
                        'text': {'body': text},
                        **({'context': {'id': reply_to}} if reply_to else {}),
                    }],
                },
            }],
        }],
    }).encode()
    return body, 'sha256=' + digest(secret, body, 'sha256').hex()


def main() -> None:
    app_secret = b'local-rehearsal-only'
    verify_token = 'local-rehearsal-verify'
    phone_number_id = '990000000000001'
    day = now().date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)
    proposal = signed_message(app_secret, phone_number_id, 'wamid.rehearsal-1',
                              f'Quero corte dia {day:%d/%m} às 10h com Pedro')
    confirmation = signed_message(app_secret, phone_number_id, 'wamid.rehearsal-2', 'sim',
                                  reply_to='wamid.local-1')
    responses = iter(((200, 'wamid.local-1'), (429, None), (200, 'wamid.local-2')))

    def mock_meta(request: httpx.Request) -> httpx.Response:
        status, provider_id = next(responses)
        if status == 429:
            return httpx.Response(status, json={'error': {'code': 130429}})
        payload = json.loads(request.content)
        body = payload[payload['type']]['body']
        print(body['text'] if payload['type'] == 'interactive' else body)
        return httpx.Response(status, json={'messages': [{'id': provider_id}]})

    with (TemporaryDirectory(prefix='barber-wa-webhook-') as directory,
          httpx.Client(transport=httpx.MockTransport(mock_meta), trust_env=False) as client):
        store = BookingStore(Path(directory) / 'webhook.db')
        adapter = WhatsAppWebhook(
            ConversationStore(store, Agent(store)), app_secret=app_secret, verify_token=verify_token,
            phone_number_id=phone_number_id, identity_key=b'local-rehearsal-identities-only!',
        )
        print('Verificação:', adapter.verify_subscription('subscribe', verify_token, '12345'))
        sender = MetaWhatsAppSender(client, api_version='v27.0', phone_number_id=phone_number_id,
                                    access_token='local-rehearsal-only')
        delivery_clock = 1000
        worker = WhatsAppOutbox(store, clock=lambda: delivery_clock)
        adapter.receive(*proposal)
        adapter.inbox.process_one()
        worker.dispatch_one(sender.send)
        adapter.receive(*confirmation)
        adapter.inbox.process_one()
        first_attempt = worker.dispatch_one(sender.send)
        print('Primeira tentativa de envio:', first_attempt)
        print('Agendamentos salvos:', len(store.list()))
        print('Novos eventos na entrega repetida:', adapter.receive(*confirmation).accepted)
        delivery_clock += RETRY_SECONDS
        restarted = WhatsAppOutbox(BookingStore(Path(directory) / 'webhook.db'), clock=lambda: delivery_clock)
        print('Nova tentativa de envio:', restarted.dispatch_one(sender.send))
        print('Fila após o envio:', restarted.dispatch_one(sender.send))


if __name__ == '__main__':
    main()
