"""Serve only the signed WhatsApp webhook and run its inbox and outbox workers."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractContextManager, asynccontextmanager, nullcontext
from time import perf_counter

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.responses import PlainTextResponse, Response

from app.observability.logging import configure_logging
from app.observability.metrics import Telemetry
from app.observability.middleware import RequestTelemetryMiddleware
from app.observability.events import (
    whatsapp_delivery_result,
    whatsapp_delivery_status,
    whatsapp_inbound_health,
    whatsapp_inbound_received,
    whatsapp_inbound_result,
    whatsapp_outbound_health,
    whatsapp_worker_context,
)
from app.whatsapp.inbox import WORKER_SLOTS
from app.whatsapp.outbox import Delivery
from app.whatsapp.webhook import (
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
    webhook: WhatsAppWebhook, send: Callable[[Delivery], str], *, poll_seconds: float = 1.0,
) -> FastAPI:
    return create_whatsapp_http_app(webhook, lambda: nullcontext(send), poll_seconds=poll_seconds)


def create_whatsapp_http_app(
    webhook: WhatsAppWebhook, open_sender: Callable[[], AbstractContextManager[Callable[[Delivery], str]]],
    *, poll_seconds: float = 1.0,
) -> FastAPI:
    if not 0 < poll_seconds <= 60:
        raise ValueError('Choose a positive worker polling interval no greater than 60 seconds.')
    metrics = Telemetry()

    async def wait_for_poll(stop: asyncio.Event, seconds: float) -> None:
        try:
            await asyncio.wait_for(stop.wait(), timeout=seconds)
        except TimeoutError:
            pass

    async def run_delivery(stop: asyncio.Event, send: Callable[[Delivery], str]) -> None:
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
            await wait_for_poll(stop, poll_seconds)

    async def run_inbound(stop: asyncio.Event, slot: int, last_poll: dict[int, float]) -> None:
        while not stop.is_set():
            started = perf_counter()
            with whatsapp_worker_context(metrics):
                try:
                    outcome = await run_in_threadpool(webhook.inbox.process_one, slot)
                except Exception:
                    outcome = 'storage_error'
                else:
                    last_poll[slot] = perf_counter()
                if outcome != 'empty':
                    whatsapp_inbound_result(outcome, perf_counter() - started)
            if outcome in ('empty', 'storage_error'):
                await wait_for_poll(stop, poll_seconds)

    async def sample_queue_health(stop: asyncio.Event, last_poll: dict[int, float]) -> None:
        while not stop.is_set():
            try:
                queue = await run_in_threadpool(webhook.inbox.queue_stats)
            except Exception:
                queue = None
            whatsapp_inbound_health(metrics, int(perf_counter() - min(last_poll.values())), queue)
            try:
                outbound = await run_in_threadpool(webhook.outbox.queue_stats, webhook.phone_number_id)
            except Exception:
                outbound = None
            whatsapp_outbound_health(metrics, outbound)
            await wait_for_poll(stop, 15)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        with open_sender() as send:
            stop = asyncio.Event()
            last_poll = dict.fromkeys(WORKER_SLOTS, perf_counter())
            workers = [
                asyncio.create_task(run_delivery(stop, send)),
                asyncio.create_task(sample_queue_health(stop, last_poll)),
                *(asyncio.create_task(run_inbound(stop, slot, last_poll)) for slot in WORKER_SLOTS),
            ]
            try:
                yield
            finally:
                stop.set()
                await asyncio.gather(*workers)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    app.state.telemetry = metrics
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
            receipt = await run_in_threadpool(webhook.receive, bytes(body), signatures[0])
        except WebhookAuthenticationError:
            return reply_status(403)
        except WebhookPayloadError:
            return reply_status(400)
        except Exception:
            logger.warning('WhatsApp webhook could not persist a notification.')
            return reply_status(503)
        whatsapp_inbound_received(receipt.accepted, receipt.duplicates)
        for state in receipt.delivery_states:
            whatsapp_delivery_status(state)
        return reply_status(200)

    return app
