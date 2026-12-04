"""Serve only the signed WhatsApp webhook and run its delivery worker."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractContextManager, asynccontextmanager, nullcontext

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import PlainTextResponse, Response

from .conversation import ChatConflict
from .telemetry import RequestTelemetryMiddleware, Telemetry, configure_logging, whatsapp_delivery_result
from .whatsapp_outbox import Delivery
from .whatsapp_webhook import (
    MAX_WEBHOOK_BYTES,
    WebhookAuthenticationError,
    WebhookPayloadError,
    WhatsAppWebhook,
)


LOOPBACK = {'localhost', '127.0.0.1', '::1'}
NO_STORE = {'Cache-Control': 'no-store'}
logger = logging.getLogger(__name__)


def reply_status(status_code: int) -> Response:
    return Response(status_code=status_code, headers=NO_STORE)


def is_loopback(request: Request) -> bool:
    return bool(request.client and request.client.host in LOOPBACK and request.url.hostname in LOOPBACK)


def create_whatsapp_rehearsal_app(
    webhook: WhatsAppWebhook, send: Callable[[Delivery], None], *, poll_seconds: float = 1.0,
) -> FastAPI:
    return create_whatsapp_http_app(webhook, lambda: nullcontext(send), poll_seconds=poll_seconds)


def create_whatsapp_http_app(
    webhook: WhatsAppWebhook, open_sender: Callable[[], AbstractContextManager[Callable[[Delivery], None]]],
    *, poll_seconds: float = 1.0,
) -> FastAPI:
    if not 0 < poll_seconds <= 60:
        raise ValueError('Choose a positive worker polling interval no greater than 60 seconds.')
    metrics = Telemetry()

    async def run_worker(stop: asyncio.Event, send: Callable[[Delivery], None]) -> None:
        while not stop.is_set():
            try:
                result = await run_in_threadpool(
                    webhook.outbox.dispatch_one, send, phone_number_id=webhook.phone_number_id,
                )
            except Exception:
                whatsapp_delivery_result(metrics, 'storage_error')
                result = 'empty'
            if result != 'empty':
                whatsapp_delivery_result(metrics, result)
                continue
            try:
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
            except TimeoutError:
                pass

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        with open_sender() as send:
            stop = asyncio.Event()
            worker = asyncio.create_task(run_worker(stop, send))
            try:
                yield
            finally:
                stop.set()
                await worker

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    configure_logging()
    app.add_middleware(RequestTelemetryMiddleware, telemetry=metrics)

    @app.get('/webhooks/whatsapp')
    async def verify_subscription(request: Request) -> Response:
        if not is_loopback(request):
            return reply_status(403)
        queries = [request.query_params.getlist(key) for key in ('hub.mode', 'hub.verify_token', 'hub.challenge')]
        if any(len(values) != 1 for values in queries):
            return reply_status(403)
        mode, token, challenge = (values[0] for values in queries)
        try:
            verified_challenge = webhook.verify_subscription(mode, token, challenge)
        except WebhookAuthenticationError:
            return reply_status(403)
        return PlainTextResponse(verified_challenge, headers=NO_STORE)

    @app.post('/webhooks/whatsapp')
    async def receive_message(request: Request) -> Response:
        if not is_loopback(request):
            return reply_status(403)
        signatures = request.headers.getlist('x-hub-signature-256')
        if len(signatures) != 1:
            return reply_status(403)
        body = bytearray()
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_WEBHOOK_BYTES:
                    return reply_status(413)
                body.extend(chunk)
        except ClientDisconnect:
            return reply_status(400)
        try:
            await run_in_threadpool(webhook.receive, bytes(body), signatures[0])
        except WebhookAuthenticationError:
            return reply_status(403)
        except WebhookPayloadError:
            return reply_status(400)
        except ChatConflict:
            return reply_status(409)
        except Exception:
            logger.warning('WhatsApp webhook could not process an inbound event.')
            return reply_status(503)
        return reply_status(200)

    return app
