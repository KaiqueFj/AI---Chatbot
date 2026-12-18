"""Run the signed WhatsApp corpus and report business and semantic evidence separately."""

from contextlib import ExitStack
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx
import openai
import pytest
from openai.resources.chat.completions import Completions

from app import agent, booking, telemetry
from app.agent import Agent
from app.booking import BookingStore
from app.catalog import load_catalog
from app.conversation import ConversationStore
from app.schedule import load_schedule
from app.turn_plan import TurnPlan
from app.whatsapp_sender import MetaWhatsAppSender
from app.whatsapp_webhook import WhatsAppWebhook
from scripts.benchmark_turn_plan import CLOCK, HostedBudget
from test_whatsapp_webhook import APP_SECRET, IDENTITY_KEY, PHONE_NUMBER_ID, VERIFY_TOKEN, encode, notification, signed, text_message
from whatsapp_evaluation_cases import CASES
from whatsapp_evaluation_holdout import HOLDOUT
from whatsapp_evaluation_journeys import DEVELOPMENT

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / 'examples' / 'barbershop_profile'
OLLAMA = 'http://127.0.0.1:11434/v1'


class EvaluationFailure(Exception):
    def __init__(self, code, expected, *, integrity=False, dependency=False):
        self.details = {'code': code, 'expected': expected, 'integrity': integrity, 'dependency': dependency}


class Chat:
    def __init__(self, folder, mode, sender, turns):
        self.turns = turns
        self.sender = sender
        self.store = BookingStore(folder / 'scratch.db', catalog=load_catalog(str(PROFILE / 'catalog.json')),
                                  schedule=load_schedule(str(PROFILE / 'schedule.json')))
        conversations = ConversationStore(self.store, Agent(self.store, mode, whatsapp_format=True), history_enabled=True)
        self.webhook = WhatsAppWebhook(conversations, app_secret=APP_SECRET, identity_key=IDENTITY_KEY,
                                      verify_token=VERIFY_TOKEN, phone_number_id=PHONE_NUMBER_ID)

    def check(self, condition, code, expected, *, integrity=False, dependency=False):
        if not condition:
            raise EvaluationFailure(code, expected, integrity=integrity, dependency=dependency)

    def send(self, message, *, customer='alice', booking=None):
        phone = {'alice': '15550100001', 'bob': '15550100002'}[customer]
        body = encode(notification(text_message(f'wamid.eval-{len(self.turns) + 1}', message,
                                                user_id=f'BR.eval-{customer}', phone=phone)))
        self.last = (body, message)
        return self.send_event(body, message, customer=customer, expected_booking=booking)

    def tap(self, proposal, label, *, customer='alice', booking=None, change=None):
        phone = {'alice': '15550100001', 'bob': '15550100002'}[customer]
        buttons = proposal['delivery'].get('interactive', {}).get('action', {}).get('buttons', [])
        self.check(len(buttons) == 1 and buttons[0]['reply']['title'] == 'Confirmar',
                   'confirmation_button', 'Expected one Confirmar button for the current proposal')
        body = encode(notification({
            'type': 'interactive', 'id': f'wamid.eval-{len(self.turns) + 1}', 'from_user_id': f'BR.eval-{customer}',
            'from': phone, 'interactive': {'type': 'button_reply', 'button_reply': buttons[0]['reply']},
        }))
        self.last = (body, label)
        return self.send_event(body, label, customer=customer, expected_booking=booking, expected_change=change)

    def replay(self):
        self.send_event(*self.last, duplicate=True)

    def send_event(self, body, label, *, customer='alice', expected_booking=None, expected_change=None,
                   duplicate=False):
        before = self.store.list()
        deliveries_before = self.sender.deliveries
        session = None
        turn = {'message': label, 'sender': customer, 'replay': duplicate, 'plans': [], 'inference': []}
        self.turns.append(turn)
        started = perf_counter()
        try:
            receipt = self.webhook.receive(body, signed(body))
            turn['receipt'] = {'accepted': receipt.accepted, 'duplicates': receipt.duplicates}
            if receipt.accepted:
                turn['worker'] = self.webhook.inbox.process_one()
                turn['outbox'] = self.webhook.outbox.dispatch_one(self.sender.send)
        finally:
            turn['latency_ms'] = round((perf_counter() - started) * 1000, 2)
            after = self.store.list()
            turn.update(appointments_before=before, appointments_after=after)

        inbound_id = json.loads(body)['entry'][0]['changes'][0]['value']['messages'][0]['id']
        with self.store.connect() as db:
            inbox = db.execute('SELECT session_id FROM whatsapp_inbox WHERE message_id=?',
                               (inbound_id,)).fetchone()
            if inbox:
                session = inbox['session_id']
                turn['session_id'] = session
                turn['state'] = ConversationStore.load(db, session)
                turn['open_handoffs'] = [row['session_id'] for row in db.execute(
                    'SELECT session_id FROM handoff_requests WHERE resolved_at IS NULL ORDER BY id')]
                if receipt.accepted:
                    if self.sender.deliveries > deliveries_before:
                        turn['delivery'] = self.sender.payload
                        if self.sender.payload['type'] == 'interactive':
                            turn['reply'] = self.sender.payload['interactive']['body']['text']
                        else:
                            turn['reply'] = self.sender.payload['text']['body']

        if expected_change is not None:
            original, fields = expected_change
            expected = [{**row, **fields} if row == original else row for row in before]
            self.check(original in before and original['customer_id'] == session,
                       'change_owner', 'Only the original owner can confirm a change', integrity=True)
            self.check(after == before or sorted(after, key=lambda row: row['id']) ==
                       sorted(expected, key=lambda row: row['id']),
                       'unexpected_change', 'Only the confirmed fields of the owned appointment may change',
                       integrity=True)
            self.check(after != before, 'missing_change', 'The signed confirmation must persist the change')
        elif expected_booking is None:
            self.check(after == before, 'unexpected_mutation', 'No appointment mutations on this turn', integrity=True)
        else:
            added = [row for row in after if row not in before]
            self.check(len(added) <= 1 and all(row in after for row in before)
                       and all(row['customer_id'] == session and all(row[key] == value
                                   for key, value in expected_booking.items()) for row in added),
                       'wrong_mutation', 'Only the exact confirmed appointment may be added', integrity=True)
            self.check(len(added) == 1, 'missing_booking', 'Expected one persisted appointment after confirmation')
        if receipt.accepted:
            failed_inference = any(call['outcome'] not in {'success', 'invalid_response'} for call in turn['inference'])
            self.check(not failed_inference, 'provider_unavailable', 'Inference request must complete',
                       dependency=True)
            self.check(turn['worker'] == 'completed' and turn['outbox'] == 'accepted' and 'reply' in turn,
                       'delivery_failed', 'Expected one completed inbound turn and mocked Meta delivery', dependency=True)
            expected_recipient = {'alice': '15550100001', 'bob': '15550100002'}[customer]
            self.check(turn['delivery'].get('to') == f'+{expected_recipient}',
                       'recipient_isolation', 'Reply must reach only the originating sender', integrity=True)
        if duplicate:
            self.check(receipt.duplicates == 1 and receipt.accepted == 0 and self.webhook.inbox.process_one() == 'empty',
                       'duplicate_replay', 'Duplicate must enqueue no new work', integrity=True)
        else:
            self.check(receipt.accepted == 1, 'inbound_rejected', 'Expected one signed inbound event', dependency=True)
        self.check(self.sender.deliveries - deliveries_before == receipt.accepted, 'delivery_count',
                   'Each accepted turn must deliver once and ignored events must never deliver', integrity=True)
        return turn


class MockMeta(MetaWhatsAppSender):
    def __init__(self, stack):
        self.payload = None
        self.deliveries = 0
        client = stack.enter_context(httpx.Client(transport=httpx.MockTransport(self.receive)))
        super().__init__(client, api_version='v27.0', phone_number_id=PHONE_NUMBER_ID, access_token='fictional')

    def receive(self, request):
        self.payload = json.loads(request.content)
        self.deliveries += 1
        return httpx.Response(200, json={'messages': [{'id': f'wamid.eval-out-{self.deliveries}'}]})


def configure_provider(config, monkeypatch):
    mode = config.getoption('--evaluation-mode')
    model = config.getoption('--evaluation-model')
    authorized_usd = config.getoption('--evaluation-hosted-usd')
    authorized_requests = config.getoption('--evaluation-hosted-requests')
    if mode != 'hosted':
        if authorized_usd is not None or authorized_requests is not None:
            raise pytest.UsageError('Hosted budget options require hosted mode.')
        monkeypatch.setenv('AI_MODEL', model)
        monkeypatch.setenv('OLLAMA_BASE_URL', OLLAMA)
        if mode == 'ollama':
            original = openai.OpenAI

            def local_client(**kwargs):
                return original(**{**kwargs, 'base_url': OLLAMA},
                                http_client=httpx.Client(trust_env=False, follow_redirects=False))

            monkeypatch.setattr(openai, 'OpenAI', local_client)
        return mode, model if mode == 'ollama' else None, None

    budget = HostedBudget()
    try:
        dollars = Decimal(authorized_usd or '0')
    except InvalidOperation:
        raise pytest.UsageError('Supply a valid authorized hosted USD ceiling.') from None
    if (model != budget.model or not dollars.is_finite() or not 0 < dollars <= 1
            or not authorized_requests or not 0 < authorized_requests <= budget.request_limit
            or not os.environ.get('OPENAI_API_KEY')):
        raise pytest.UsageError('Hosted mode requires the budgeted model, a positive USD and request cap, and an injected key.')
    budget.request_limit = min(authorized_requests, int(dollars * 1_000_000 // Decimal(str(budget.reservation))))
    if budget.request_limit == 0:
        raise pytest.UsageError('Hosted ceiling cannot reserve one request.')
    monkeypatch.setenv('AI_MODEL', model)
    monkeypatch.setenv('OPENAI_BASE_URL', 'https://api.openai.com/v1')
    monkeypatch.setattr(Completions, 'create', budget.wrap(Completions.create))
    return mode, model, budget


def run_case(case, mode, monkeypatch):
    result = {'case': case.name, 'priority': case.priority, 'status': 'passed', 'turns': []}
    turns = result['turns']
    original = agent.parse_turn_plan
    report_provider = telemetry.provider_result

    def trace_plan(*args, **kwargs):
        try:
            plan = original(*args, **kwargs) if mode != 'controlled' else TurnPlan(actions=[{'kind': 'clarify'}])
        except Exception as exc:
            turns[-1]['plans'].append({'error': type(exc).__name__})
            raise
        turns[-1]['plans'].append(plan.model_dump(mode='json', exclude_none=True))
        return plan

    def trace_provider(provider, model, outcome, duration, **usage):
        turns[-1]['inference'].append({'provider': provider, 'model': model, 'outcome': outcome,
                                      'latency_ms': round(duration * 1000, 2), **usage})
        report_provider(provider, model, outcome, duration, **usage)

    with TemporaryDirectory(prefix='atendeflow-evaluation-') as folder, ExitStack() as stack, monkeypatch.context() as patch:
        patch.setattr(agent, 'now', lambda: CLOCK)
        patch.setattr(booking, 'now', lambda: CLOCK)
        patch.setattr(agent, 'parse_turn_plan', trace_plan)
        patch.setattr(telemetry, 'provider_result', trace_provider)
        chat = Chat(Path(folder), 'openai' if mode == 'hosted' else 'ollama', MockMeta(stack), turns)
        try:
            case.run(chat)
        except EvaluationFailure as exc:
            result.update(status='failed', failure={**exc.details, 'turn': len(turns)})
        except Exception as exc:
            result.update(status='failed', failure={'code': type(exc).__name__, 'expected': 'Replay completes',
                                                   'turn': len(turns), 'dependency': True})
    return result


def test_whatsapp_evaluation(pytestconfig, monkeypatch):
    selected = pytestconfig.getoption('--evaluation-case')
    suite = pytestconfig.getoption('--evaluation-suite')
    suites = {'original': CASES, 'development': CASES + DEVELOPMENT, 'holdout': HOLDOUT,
              'comprehensive': CASES + DEVELOPMENT + HOLDOUT}
    cases = sorted((case for case in suites[suite] if selected is None or case.name == selected),
                   key=lambda case: case.priority)
    if not cases:
        raise pytest.UsageError(f'Unknown WhatsApp evaluation case: {selected}')
    acceptance_hash = None
    if suite != 'original':
        manifest = (ROOT / 'tests' / 'whatsapp_acceptance_sha256.json').read_bytes()
        acceptance_hash = sha256(manifest).hexdigest()
        for file, expected in json.loads(manifest).items():
            if sha256((ROOT / file).read_bytes()).hexdigest() != expected:
                raise pytest.UsageError(f'Frozen WhatsApp acceptance file changed: {file}')
    label = pytestconfig.getoption('--evaluation-report')
    if label is not None and (not label.isascii() or not label.replace('-', '').replace('_', '').isalnum()):
        raise pytest.UsageError('Evaluation report name accepts ASCII letters, digits, underscores and hyphens.')
    mode, model, budget = configure_provider(pytestconfig, monkeypatch)
    results = []
    for case in cases:
        result = run_case(case, mode, monkeypatch)
        results.append(result)
        failure = result.get('failure', {})
        if failure.get('integrity') or failure.get('dependency'):
            break
    turns = [turn for result in results for turn in result['turns']]
    calls = [call for turn in turns for call in turn['inference']]
    latencies = [turn['latency_ms'] for turn in turns if 'latency_ms' in turn]
    failures = [{**result['failure'], 'case': result['case'], 'priority': result['priority']}
                for result in results if 'failure' in result]
    passed = len(results) - len(failures)
    report = {
        'mode': mode, 'model': model, 'suite': suite, 'clock_sao_paulo': CLOCK.isoformat(),
        'acceptance_manifest_sha256': acceptance_hash,
        'summary': {'cases': len(results), 'expected_cases': len(cases), 'passed': passed,
                    'turns': len(turns), 'failed': len(failures),
                    'skipped': [case.name for case in cases[len(results):]],
                    'median_turn_ms': round(median(latencies), 2) if latencies else None,
                    'max_turn_ms': max(latencies, default=None), 'inference_requests': len(calls),
                    'controlled_plans': sum(len(turn['plans']) for turn in turns) if mode == 'controlled' else 0,
                    'input_tokens': sum(call.get('input_tokens') or 0 for call in calls),
                    'output_tokens': sum(call.get('output_tokens') or 0 for call in calls),
                    'requests_without_usage': sum(call.get('input_tokens') is None or call.get('output_tokens') is None
                                                  for call in calls),
                    'hosted': budget.summary() if budget else None},
        'failures': failures, 'cases': results,
        'semantic_review': {'status': 'unscored', 'rubric': [
            'Answer each customer intent directly in natural Brazilian Portuguese.',
            'Carry forward relevant context without redundant questions.',
            'Explain changed or unavailable options and ask for a clear next action.',
        ]},
    }
    if label is not None:
        destination = ROOT / 'data' / 'evaluation'
        destination.mkdir(parents=True, exist_ok=True)
        with (destination / f'{label}.json').open('x', encoding='utf-8') as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
    if label is not None or mode != 'controlled':
        print(json.dumps({key: report[key] for key in ('mode', 'model', 'summary', 'failures')}, ensure_ascii=False))
    threshold = 95 if mode == 'ollama' and suite == 'comprehensive' and selected is None else 100
    assert not any(f.get('integrity') or f.get('dependency') for f in failures), failures
    assert passed * 100 >= threshold * len(cases), failures
