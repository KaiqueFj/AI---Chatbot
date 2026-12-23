"""Record application events in the current request or worker context."""
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING
from uuid import uuid4

from .logging import RequestContext, _log, _request
from .metrics import Telemetry

if TYPE_CHECKING:
    from app.whatsapp.inbox import InboxQueueStats

_booking_events: ContextVar[list[tuple[str, str, str, float | None]] | None] = ContextVar(
    'barber_booking_events', default=None,
)


def _count(name: str, event: str, **fields: str) -> None:
    if context := _request.get():
        _log(context, event, **context.telemetry.add(name, **fields))


def whatsapp_delivery_result(telemetry: Telemetry, outcome: str) -> None:
    labels = telemetry.add('whatsapp_deliveries_total', outcome=outcome)
    _log(RequestContext(telemetry, uuid4().hex), 'whatsapp.delivery', **labels)


def whatsapp_delivery_status(outcome: str) -> None:
    _count('whatsapp_deliveries_total', 'whatsapp.delivery', outcome=outcome)


def whatsapp_recovery_result(kind: str, outcome: str) -> None:
    _count('whatsapp_recovery_total', 'whatsapp.recovery', kind=kind, outcome=outcome)


def whatsapp_outbound_health(telemetry: Telemetry, queue: tuple[int, int] | None) -> None:
    context = RequestContext(telemetry, uuid4().hex)
    if queue is None:
        _log(context, 'whatsapp.outbound.health', outcome='storage_error')
        return
    depth, oldest = queue
    telemetry.set_gauge('whatsapp_outbound_queue_depth', depth)
    telemetry.set_gauge('whatsapp_outbound_oldest_seconds', oldest)
    _log(context, 'whatsapp.outbound.health', outcome='sampled', depth=depth, oldest_seconds=oldest)


@contextmanager
def whatsapp_worker_context(telemetry: Telemetry) -> Iterator[None]:
    token = _request.set(RequestContext(telemetry, uuid4().hex))
    try:
        yield
    finally:
        _request.reset(token)


def whatsapp_inbound_received(accepted: int, duplicates: int) -> None:
    if (context := _request.get()) and (accepted or duplicates):
        for outcome, count in (('accepted', accepted), ('duplicate', duplicates)):
            if count:
                context.telemetry.add('whatsapp_inbound_events_total', count, outcome=outcome)
        _log(context, 'whatsapp.inbound.received', accepted=accepted, duplicates=duplicates)


def whatsapp_inbound_result(outcome: str, duration: float) -> None:
    _result('whatsapp_inbound_processing_total', 'whatsapp_inbound_processing_duration_seconds',
            'whatsapp.inbound.processing', duration, outcome=outcome)


def whatsapp_inbound_health(
    telemetry: Telemetry, poll_age: int, queue: 'InboxQueueStats | None',
) -> None:
    telemetry.set_gauge('whatsapp_inbound_worker_poll_age_seconds', poll_age)
    context = RequestContext(telemetry, uuid4().hex)
    if queue is None:
        _log(context, 'whatsapp.inbound.health', outcome='storage_error', poll_age_seconds=poll_age)
        return
    telemetry.set_gauge('whatsapp_inbound_queue_depth', queue.depth)
    telemetry.set_gauge('whatsapp_inbound_oldest_seconds', queue.oldest_seconds)
    telemetry.set_gauge('whatsapp_inbound_failed_depth', queue.failed)
    telemetry.set_gauge('whatsapp_inbound_pending_depth', queue.pending)
    telemetry.set_gauge('whatsapp_inbound_oldest_pending_seconds', queue.oldest_pending_seconds)
    telemetry.set_gauge('whatsapp_inbound_blocked_conversations', queue.blocked_conversations)
    _log(context, 'whatsapp.inbound.health', outcome='sampled', poll_age_seconds=poll_age,
         depth=queue.depth, oldest_seconds=queue.oldest_seconds, failed=queue.failed,
         pending=queue.pending, oldest_pending_seconds=queue.oldest_pending_seconds,
         blocked_conversations=queue.blocked_conversations)


def _result(counter: str, histogram: str, event: str, duration: float, **fields: str) -> None:
    if context := _request.get():
        labels = context.telemetry.add(counter, **fields)
        context.telemetry.observe(histogram, duration, **fields)
        _log(context, event, duration_seconds=duration, **labels)


def provider_result(
    provider: str, model: str | None, outcome: str, duration: float, *,
    input_tokens: int | None = None, output_tokens: int | None = None,
) -> None:
    _result('ai_inference_total', 'ai_inference_duration_seconds', 'ai.inference',
            duration, provider=provider, model=model or 'other', outcome=outcome)
    if context := _request.get():
        for direction, amount in (('input', input_tokens), ('output', output_tokens)):
            if type(amount) is int and amount >= 0:
                context.telemetry.add('ai_tokens_total', amount, provider=provider,
                                      model=model or 'other', direction=direction)


def intent_result(intent: str, source: str) -> None:
    _count('conversation_intents_total', 'conversation.intent', intent=intent, source=source)


def bypass(reason: str) -> None:
    _count('ai_bypassed_total', 'ai.bypassed', reason=reason)


def conversation_event(event: str) -> None:
    if context := _request.get():
        labels = context.telemetry.add('conversation_events_total', event=event)
        _log(context, 'conversation.' + labels['event'])


def turn_result(outcome: str, duration: float) -> None:
    _result('conversation_turns_total', 'conversation_turn_duration_seconds',
            'conversation.turn', duration, outcome=outcome)


def state_transition(before: str, after: str) -> None:
    if before != after:
        _count('conversation_state_transitions_total', 'conversation.state_transition',
               from_state=before, to_state=after)


def _booking_result(kind: str, operation: str, outcome: str, duration: float | None) -> None:
    if kind == 'confirmation':
        _count('booking_confirmations_total', 'booking.confirmation', outcome=outcome)
    else:
        _result('booking_operations_total', 'booking_operation_duration_seconds',
                'booking.operation', duration or 0, operation=operation, outcome=outcome)


def booking_result(operation: str, outcome: str, duration: float) -> None:
    if (events := _booking_events.get()) is not None:
        events.append(('operation', operation, outcome, duration))
    else:
        _booking_result('operation', operation, outcome, duration)


def confirmation_result(outcome: str) -> None:
    if (events := _booking_events.get()) is not None:
        events.append(('confirmation', '', outcome, None))
    else:
        _booking_result('confirmation', '', outcome, None)


@contextmanager
def booking_transaction() -> Iterator[None]:
    events: list[tuple[str, str, str, float | None]] = []
    token = _booking_events.set(events)
    committed = False
    try:
        yield
        committed = True
    finally:
        _booking_events.reset(token)
        for kind, operation, outcome, duration in events:
            if not committed and outcome == 'success':
                outcome = 'storage_error'
            _booking_result(kind, operation, outcome, duration)
