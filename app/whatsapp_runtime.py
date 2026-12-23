"""Launch the single-shop WhatsApp service on a private loopback listener."""

import os
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI

from app.business.runtime import ROOT, create_conversations, load_business_profile
from app.dialogue.conversation import ConversationStore
from app.whatsapp.audio import MetaVoiceTranscriber, local_voice_transcriber
from app.whatsapp.http import create_whatsapp_http_app
from app.whatsapp.outbox import Delivery
from app.whatsapp.sender import MetaWhatsAppSender
from app.whatsapp.webhook import WhatsAppWebhook


@dataclass(frozen=True)
class WhatsAppSettings:
    phone_number_id: str
    api_version: str
    app_secret: bytes = field(repr=False)
    access_token: str = field(repr=False)
    verify_token: str = field(repr=False)
    identity_key: bytes = field(repr=False)
    whisper_model_path: Path | None = None

    @classmethod
    def from_environment(cls) -> 'WhatsAppSettings':
        if os.getenv('BARBER_WHATSAPP_ENABLED') != '1':
            raise ValueError('Set BARBER_WHATSAPP_ENABLED=1 to start the WhatsApp service.')
        phone_number_id = required('BARBER_WHATSAPP_PHONE_NUMBER_ID', r'[0-9]{1,32}')
        api_version = required('BARBER_WHATSAPP_API_VERSION', r'v[1-9][0-9]{0,2}\.[0-9]{1,3}')
        app_secret = required('BARBER_WHATSAPP_APP_SECRET', r'[!-~]{16,256}')
        access_token = required('BARBER_WHATSAPP_ACCESS_TOKEN', r'[!-~]{1,4096}')
        verify_token = required('BARBER_WHATSAPP_VERIFY_TOKEN', r'[A-Za-z0-9_-]{32,128}')
        identity_key = required('BARBER_WHATSAPP_IDENTITY_KEY', r'[0-9a-fA-F]{64}')
        model_path = os.getenv('BARBER_WHATSAPP_WHISPER_MODEL_PATH', '').strip()
        return cls(phone_number_id, api_version, app_secret.encode(), access_token,
                   verify_token, bytes.fromhex(identity_key), Path(model_path) if model_path else None)


def required(name: str, pattern: str) -> str:
    value = os.getenv(name, '')
    if not re.fullmatch(pattern, value):
        raise ValueError(f'Missing or invalid setting: {name}.')
    return value


def create_whatsapp_service(
    settings: WhatsAppSettings, conversations: ConversationStore, *,
    transport: httpx.BaseTransport | None = None, poll_seconds: float = 1.0,
) -> FastAPI:
    webhook = WhatsAppWebhook(
        conversations, app_secret=settings.app_secret, verify_token=settings.verify_token,
        phone_number_id=settings.phone_number_id, identity_key=settings.identity_key,
    )
    transcribe = local_voice_transcriber(settings.whisper_model_path) if settings.whisper_model_path else None

    @contextmanager
    def open_sender() -> Iterator[Callable[[Delivery], str]]:
        with httpx.Client(timeout=10.0, follow_redirects=False, trust_env=False, transport=transport) as client:
            if transcribe is not None:
                webhook.inbox.transcribe_audio = MetaVoiceTranscriber(
                    client, api_version=settings.api_version, phone_number_id=settings.phone_number_id,
                    access_token=settings.access_token, transcribe=transcribe,
                )
            sender = MetaWhatsAppSender(
                client, api_version=settings.api_version, phone_number_id=settings.phone_number_id,
                access_token=settings.access_token,
            )
            try:
                yield sender.send
            finally:
                webhook.inbox.transcribe_audio = None

    return create_whatsapp_http_app(webhook, open_sender, poll_seconds=poll_seconds)


def create_app(*, transport: httpx.BaseTransport | None = None) -> FastAPI:
    load_dotenv(ROOT / '.env')
    settings = WhatsAppSettings.from_environment()
    if os.getenv('BARBER_TENANTS_PATH'):
        raise ValueError('The WhatsApp service requires a single-shop configuration.')
    if bool(os.getenv('DB_PATH')) == bool(os.getenv('BARBER_POSTGRES_DSN')):
        raise ValueError('Set exactly one of DB_PATH or BARBER_POSTGRES_DSN for the WhatsApp service.')
    schedule, catalog = load_business_profile()
    conversations = create_conversations(schedule=schedule, catalog=catalog, whatsapp_format=True, use_saved_profile=True)
    return create_whatsapp_service(settings, conversations, transport=transport)


def main() -> None:
    uvicorn.run(create_app(), host='127.0.0.1', port=8001, access_log=False, proxy_headers=False)


if __name__ == '__main__':
    main()
