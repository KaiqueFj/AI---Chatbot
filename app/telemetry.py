"""Process-local telemetry with a bounded label vocabulary."""
import json
import logging
from bisect import bisect_left
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from time import perf_counter
from uuid import uuid4


BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 45, 60)
ROUTES = frozenset(('/api/chat', '/api/business', '/api/appointments', '/api/appointments/summary', '/api/customer/appointments', '/api/customer/conversation', '/api/health', '/api/handoffs', '/api/handoffs/resolve', '/api/admin/access', '/api/admin/sign-in', '/api/customer/sign-in', '/api/admin/whatsapp-held',
                    '/docs', '/docs/oauth2-redirect', '/openapi.json', '/redoc', '/webhooks/whatsapp'))
STATIC = frozenset(('/', '/index.html', '/app.js', '/style.css'))
HTTP_LABELS = (
    ('method', frozenset(('GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS', 'CONNECT', 'TRACE'))),
    ('route', ROUTES | {'static'}),
)
AI_LABELS = (
    ('provider', frozenset(('ollama', 'openai'))),
    ('model', frozenset(('qwen2.5:3b', 'gpt-4.1-mini'))),
)
AI_RESULT = (*AI_LABELS, ('outcome', frozenset((
    'success', 'timeout', 'connection_error', 'invalid_response', 'configuration_error', 'provider_error',
))))
TURN_RESULT = (('outcome', frozenset(('success', 'replay', 'conflict', 'provider_error', 'storage_error'))),)
BOOKING_RESULT = (
    ('operation', frozenset(('book', 'cancel', 'reschedule'))),
    ('outcome', frozenset(('success', 'conflict', 'duplicate', 'rejected', 'storage_error'))),
)
STAGES = frozenset(('empty', 'collecting', 'pending_booking', 'pending_cancellation', 'pending_reschedule'))
SPECS = {
    'api_requests_total': ('counter', 'Completed HTTP requests.', (*HTTP_LABELS, (
        'status', frozenset(str(code) for code in range(100, 600)),
    ))),
    'api_request_duration_seconds': ('histogram', 'HTTP request duration.', HTTP_LABELS),
    'api_requests_in_progress': ('gauge', 'HTTP requests currently running.', ()),
    'ai_inference_total': ('counter', 'AI inference outcomes.', AI_RESULT),
    'ai_inference_duration_seconds': ('histogram', 'Provider call and response validation duration.', AI_RESULT),
    'ai_tokens_total': ('counter', 'AI tokens reported by the provider.', (
        *AI_LABELS, ('direction', frozenset(('input', 'output'))),
    )),
    'ai_bypassed_total': ('counter', 'Conversation turns resolved without inference.', (
        ('reason', frozenset(('deterministic', 'replay'))),
    )),
    'conversation_turns_total': ('counter', 'Conversation turn outcomes.', TURN_RESULT),
    'conversation_turn_duration_seconds': ('histogram', 'Conversation duration including lock wait.', TURN_RESULT),
    'conversation_intents_total': ('counter', 'Interpreted conversation intents.', (
        ('intent', frozenset(('book', 'info', 'confirm', 'reset', 'cancel', 'reschedule', 'list', 'handoff', 'greeting', 'unknown',
                             'needs_explicit_confirmation'))),
        ('source', frozenset(('provider', 'deterministic'))),
    )),
    'conversation_events_total': ('counter', 'Conversation events.', (
        ('event', frozenset(('clarification', 'unsupported', 'replay', 'recovery'))),
    )),
    'conversation_state_transitions_total': ('counter', 'Persisted conversation state transitions.', (
        ('from_state', STAGES), ('to_state', STAGES),
    )),
    'booking_operations_total': ('counter', 'Booking, cancellation and rescheduling outcomes.', BOOKING_RESULT),
    'booking_operation_duration_seconds': ('histogram', 'Appointment operation duration.', BOOKING_RESULT),
    'booking_confirmations_total': ('counter', 'Confirmation outcomes.', (
        ('outcome', frozenset(('required', 'no_proposal', 'success', 'rejected', 'storage_error'))),
    )),
    'whatsapp_deliveries_total': ('counter', 'WhatsApp delivery worker outcomes.', (
        ('outcome', frozenset(('sent', 'retry', 'held', 'storage_error'))),
    )),
}


def safe_labels(name: str, values: dict[str, str]) -> dict[str, str]:
    return {key: values[key] if values.get(key) in allowed else 'other'
            for key, allowed in SPECS[name][2]}


def format_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ''
    # All values originate in the fixed vocabularies above or in BUCKETS.
    return '{' + ','.join(f'{key}="{value}"' for key, value in labels) + '}'


@dataclass
class Histogram:
    bins: list[int] = field(default_factory=lambda: [0] * (len(BUCKETS) + 1))
    total: float = 0


class Telemetry:
    def __init__(self) -> None:
        self.lock = Lock()
        self.values: dict = {'api_requests_in_progress': {(): 0}}
        self.histograms: dict = {}

    def add(self, name: str, amount: int = 1, **fields: str) -> dict[str, str]:
        labels = safe_labels(name, fields)
        key = tuple(labels.items())
        with self.lock:
            samples = self.values.setdefault(name, {})
            samples[key] = samples.get(key, 0) + amount
        return labels

    def observe(self, name: str, duration: float, **fields: str) -> None:
        key = tuple(safe_labels(name, fields).items())
        with self.lock:
            samples = self.histograms.setdefault(name, {})
            sample = samples.get(key)
            if sample is None:
                sample = samples[key] = Histogram()
            sample.bins[bisect_left(BUCKETS, duration)] += 1
            sample.total += duration

    def render(self) -> str:
        with self.lock:
            values = {name: samples.copy() for name, samples in self.values.items()}
            histograms = {
                name: [(key, tuple(sample.bins), sample.total) for key, sample in samples.items()]
                for name, samples in self.histograms.items()
            }
        lines = []
        for name, (kind, description, _) in SPECS.items():
            if name not in values and name not in histograms:
                continue
            metric = 'barber_' + name
            lines.extend((f'# HELP {metric} {description}', f'# TYPE {metric} {kind}'))
            for key, value in sorted(values.get(name, {}).items()):
                lines.append(f'{metric}{format_labels(key)} {value}')
            for key, bins, total in sorted(histograms.get(name, ())):
                count = 0
                for boundary, bin_count in zip((*BUCKETS, '+Inf'), bins):
                    count += bin_count
                    bucket = format_labels((*key, ('le', str(boundary))))
                    lines.append(f'{metric}_bucket{bucket} {count}')
                labels = format_labels(key)
                lines.extend((f'{metric}_sum{labels} {total}', f'{metric}_count{labels} {count}'))
        return '\n'.join(lines) + '\n'


LOGGER = logging.getLogger('barber_ai.telemetry')


def configure_logging() -> None:
    if LOGGER.level == logging.NOTSET:
        LOGGER.setLevel(logging.INFO)
    if not LOGGER.hasHandlers():
        LOGGER.addHandler(logging.StreamHandler())


@dataclass(frozen=True)
class RequestContext:
    telemetry: Telemetry
    correlation_id: str


_request: ContextVar[RequestContext | None] = ContextVar('barber_request', default=None)
_booking_events: ContextVar[list[tuple[str, str, str, float | None]] | None] = ContextVar(
    'barber_booking_events', default=None,
)


def _log(context: RequestContext, event: str, **fields: str | int | float) -> None:
    try:
        LOGGER.info(json.dumps({
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'event': event, 'correlation_id': context.correlation_id, **fields,
        }, separators=(',', ':')))
    except Exception:
        # A user-supplied logging handler must not affect a committed operation.
        return


def _count(name: str, event: str, **fields: str) -> None:
    if context := _request.get():
        _log(context, event, **context.telemetry.add(name, **fields))


def whatsapp_delivery_result(telemetry: Telemetry, outcome: str) -> None:
    labels = telemetry.add('whatsapp_deliveries_total', outcome=outcome)
    _log(RequestContext(telemetry, uuid4().hex), 'whatsapp.delivery', **labels)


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


class RequestTelemetryMiddleware:
    def __init__(self, app, telemetry: Telemetry):
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        path = scope['path']
        root_path = scope.get('root_path', '').rstrip('/')
        if root_path and path.startswith(root_path + '/'):
            path = path[len(root_path):]
        measured = path != '/metrics'
        route = path if path in ROUTES else 'static' if path in STATIC else 'other'
        context = RequestContext(self.telemetry, uuid4().hex)
        started = perf_counter()
        status = '500'
        response_started = False
        token = _request.set(context if measured else None)
        if measured:
            self.telemetry.add('api_requests_in_progress')

        async def send_response(message):
            nonlocal status, response_started
            if message['type'] == 'http.response.start':
                status = str(message['status'])
                response_started = True
                headers = [(key, value) for key, value in message.get('headers', ()) if key.lower() != b'x-request-id']
                message = {**message, 'headers': [*headers, (b'x-request-id', context.correlation_id.encode('ascii'))]}
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        except Exception:
            if response_started:
                # A partial response cannot be replaced. Keep the original error out of server logs.
                raise RuntimeError('HTTP response interrupted.') from None
            await send_response({
                'type': 'http.response.start', 'status': 500,
                'headers': [(b'content-type', b'text/plain; charset=utf-8')],
            })
            await send_response({'type': 'http.response.body', 'body': b'Internal Server Error'})
        finally:
            try:
                if measured:
                    self.telemetry.add('api_requests_in_progress', -1)
                    _result('api_requests_total', 'api_request_duration_seconds', 'api.request',
                            perf_counter() - started, method=scope['method'], route=route, status=status)
            finally:
                _request.reset(token)
