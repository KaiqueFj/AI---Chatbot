"""Run the inbound webhook adapter with fictional signed events and scratch SQLite."""

import json
from datetime import timedelta
from hmac import digest
from pathlib import Path
from tempfile import TemporaryDirectory

from .agent import Agent
from .booking import BookingStore, now
from .conversation import ConversationStore
from .whatsapp_outbox import RETRY_SECONDS, Delivery, WhatsAppOutbox
from .whatsapp_webhook import WhatsAppWebhook


def unavailable(_delivery: Delivery) -> None:
    raise ConnectionError('Synthetic send failure')


def show_reply(delivery: Delivery) -> None:
    print(delivery.text)


def signed_message(secret: bytes, phone_number_id: str, message_id: str, text: str) -> tuple[bytes, str]:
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
                        'from_user_id': 'BR.990000000000003',
                        'text': {'body': text},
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
    confirmation = signed_message(app_secret, phone_number_id, 'wamid.rehearsal-2', 'sim')
    with TemporaryDirectory(prefix='barber-wa-webhook-') as directory:
        store = BookingStore(Path(directory) / 'webhook.db')
        adapter = WhatsAppWebhook(
            ConversationStore(store, Agent(store)), app_secret=app_secret, verify_token=verify_token,
            phone_number_id=phone_number_id, identity_key=b'local-rehearsal-identities-only!',
        )
        print('Verificação:', adapter.verify_subscription('subscribe', verify_token, '12345'))
        delivery_clock = 1000
        worker = WhatsAppOutbox(store, clock=lambda: delivery_clock)
        adapter.receive(*proposal)
        worker.dispatch_one(show_reply)
        adapter.receive(*confirmation)
        first_attempt = worker.dispatch_one(unavailable)
        print('Primeira tentativa de envio:', first_attempt)
        print('Agendamentos salvos:', len(store.list()))
        print('Respostas na entrega repetida:', len(adapter.receive(*confirmation)))
        delivery_clock += RETRY_SECONDS
        restarted = WhatsAppOutbox(BookingStore(Path(directory) / 'webhook.db'), clock=lambda: delivery_clock)
        print('Nova tentativa de envio:', restarted.dispatch_one(show_reply))
        print('Fila após o envio:', restarted.dispatch_one(show_reply))


if __name__ == '__main__':
    main()
