"""Process-local telemetry with a bounded label vocabulary."""
from bisect import bisect_left
from dataclasses import dataclass, field
from threading import Lock


BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 45, 60)
ROUTES = frozenset(('/api/chat', '/api/business', '/api/appointments', '/api/appointments/summary', '/api/customer/appointments', '/api/customer/conversation', '/api/health', '/api/handoffs', '/api/handoffs/resolve', '/api/admin/access', '/api/admin/sign-in', '/api/customer/sign-in', '/api/admin/whatsapp-held',
                    '/api/admin/whatsapp', '/api/admin/whatsapp/requeue',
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
        ('source', frozenset(('provider', 'deterministic', 'provider_guard', 'deterministic_guard', 'invalid_plan'))),
    )),
    'conversation_events_total': ('counter', 'Conversation events.', (
        ('event', frozenset(('clarification', 'unsupported', 'replay', 'recovery', 'stale_plan'))),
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
        ('outcome', frozenset(('accepted', 'sent', 'delivered', 'read', 'failed', 'retry', 'held',
                              'superseded', 'storage_error'))),
    )),
    'whatsapp_outbound_queue_depth': ('gauge', 'WhatsApp outbound replies awaiting submission.', ()),
    'whatsapp_outbound_oldest_seconds': ('gauge', 'Age of the oldest WhatsApp reply awaiting submission.', ()),
    'whatsapp_recovery_total': ('counter', 'Private WhatsApp recovery outcomes.', (
        ('kind', frozenset(('inbound', 'outbound'))),
        ('outcome', frozenset(('requeued', 'conflict', 'storage_error'))),
    )),
    'whatsapp_inbound_events_total': ('counter', 'Validated WhatsApp inbound events.', (
        ('outcome', frozenset(('accepted', 'duplicate'))),
    )),
    'whatsapp_inbound_processing_total': ('counter', 'WhatsApp inbound worker outcomes.', (
        ('outcome', frozenset(('completed', 'retry', 'failed', 'lost', 'storage_error'))),
    )),
    'whatsapp_inbound_processing_duration_seconds': ('histogram', 'WhatsApp inbound processing time.', (
        ('outcome', frozenset(('completed', 'retry', 'failed', 'lost', 'storage_error'))),
    )),
    'whatsapp_inbound_queue_depth': ('gauge', 'Uncompleted WhatsApp inbound messages.', ()),
    'whatsapp_inbound_oldest_seconds': ('gauge', 'Age of the oldest uncompleted WhatsApp message.', ()),
    'whatsapp_inbound_failed_depth': ('gauge', 'WhatsApp inbound messages awaiting operator recovery.', ()),
    'whatsapp_inbound_pending_depth': ('gauge', 'WhatsApp inbound messages waiting to be processed.', ()),
    'whatsapp_inbound_oldest_pending_seconds': ('gauge', 'Age of the oldest pending WhatsApp message.', ()),
    'whatsapp_inbound_blocked_conversations': ('gauge', 'WhatsApp conversations with an unresolved failed message.', ()),
    'whatsapp_inbound_worker_poll_age_seconds': ('gauge', 'Age of the oldest inbound lane poll.', ()),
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

    def set_gauge(self, name: str, value: int) -> None:
        with self.lock:
            self.values[name] = {(): value}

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
