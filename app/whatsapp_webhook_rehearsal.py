"""Replay fictional signed events with scratch SQLite or isolated development PostgreSQL."""

import argparse
import json
from datetime import timedelta
from hmac import digest
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
from threading import Event
from uuid import uuid4

import httpx
from dotenv import load_dotenv

from .agent import Agent
from .booking import BookingStore, now
from .business_profile import BusinessProfile, read_profile
from .business_runtime import ROOT, load_business_profile
from .conversation import ConversationStore
from .development_database import DEV_DSN_SETTING, development_database
from .whatsapp_outbox import RETRY_SECONDS, WhatsAppOutbox
from .whatsapp_runtime import WhatsAppSettings, create_app
from .whatsapp_sender import MetaWhatsAppSender
from .whatsapp_webhook import WhatsAppWebhook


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


def rehearse_development() -> int:
    from fastapi.testclient import TestClient

    load_dotenv(ROOT / '.env')
    target = development_database()
    if target is None:
        raise ValueError(f'Set {DEV_DSN_SETTING} to use the isolated development database.')
    schedule, catalog = load_business_profile()
    store = BookingStore(None, postgres_dsn=target.dsn, postgres_schema=target.schema)
    with store.connect() as db:
        revision, profile = read_profile(db, BusinessProfile(catalog=catalog, schedule=schedule))
    service = profile.catalog.services.get('corte_feminino')
    if not revision or service is None:
        raise ValueError('Load the Studio John Moraes development profile before rehearsing WhatsApp.')

    run = uuid4()
    phone_number_id = f'990{run.int % 10**18:018d}'
    message_id, reply_id = f'wamid.studio-{run.hex}', f'wamid.studio-reply-{run.hex}'
    sender = f'BR.studio-{run.hex}'
    settings = WhatsAppSettings(phone_number_id, 'v27.0', token_bytes(32), 'synthetic-access-token',
                                'synthetic-verify-token', token_bytes(32))
    body, signature = signed_message(settings.app_secret, phone_number_id, message_id,
                                     'Quanto custa o corte feminino?', sender=sender)
    sends = []
    sent = Event()

    def mock_meta(request: httpx.Request) -> httpx.Response:
        sends.append(json.loads(request.content))
        sent.set()
        return httpx.Response(200, json={'messages': [{'id': reply_id}]})

    app = create_app(settings=settings, transport=httpx.MockTransport(mock_meta))
    endpoint = '/webhooks/whatsapp'
    with TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000)) as client:
        if client.post(endpoint, content=body).status_code != 403:
            raise RuntimeError('The webhook did not reject the unsigned event.')
        for _ in range(2):
            response = client.post(endpoint, content=body, headers={'X-Hub-Signature-256': signature})
            if response.status_code != 200:
                raise RuntimeError(f'The webhook returned HTTP {response.status_code} for the signed event.')
        if not sent.wait(timeout=30):
            raise RuntimeError('The worker did not reach mocked Meta within 30 seconds.')

    expected = f'{service.name} custa R$ {service.price} e leva {service.minutes} min.'
    if (len(sends) != 1 or sends[0].get('recipient') != sender
            or expected not in sends[0].get('text', {}).get('body', '').splitlines()):
        raise RuntimeError('The worker did not send one quote matching the saved development profile.')
    with store.connect() as db:
        receipt = db.execute('SELECT status FROM whatsapp_inbox WHERE phone_number_id=? AND message_id=?',
                             (phone_number_id, message_id)).fetchone()
        delivery = db.execute('''SELECT delivery_state FROM whatsapp_delivery_attempts
            WHERE phone_number_id=? AND meta_message_id=?
        ''', (phone_number_id, reply_id)).fetchone()
    if receipt != {'status': 'completed'} or delivery != {'delivery_state': 'accepted'}:
        raise RuntimeError('The development database did not persist the completed event and accepted delivery.')
    return revision


def rehearse_sqlite() -> None:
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development', action='store_true', help='Use the isolated development PostgreSQL schema.')
    if not parser.parse_args().development:
        rehearse_sqlite()
        return
    try:
        revision = rehearse_development()
    except (ValueError, RuntimeError) as exc:
        parser.exit(1, f'{exc}\n')
    except Exception as exc:
        parser.exit(1, f'Development WhatsApp rehearsal failed ({type(exc).__name__}).\n')
    print(f'Verified development profile revision {revision}, signed replay and one mocked Meta delivery.')


if __name__ == '__main__':
    main()
