"""Measure a TurnPlan provider on fictional requests and replay its output through the app."""

import argparse
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
import json
from math import ceil
import os
from pathlib import Path
import re
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from openai import APIError
from openai.resources.chat.completions import Completions
from pydantic import ValidationError

from app import agent
from app.booking import store as booking
from app.agent import Agent, PLANNER_INPUT_LIMIT, planner_input_bound
from app.booking.store import BookingStore
from app.business.tools import planning_business_context
from app.business.catalog import DEFAULT_CATALOG
from app.dialogue.conversation import ConversationStore
from app.business.schedule import ScheduleSettings
from app.ai.turn_plan import TurnPlan


CLOCK = datetime(2030, 6, 3, 8)
TUESDAY = '2030-06-04'
WEDNESDAY = '2030-06-05'
THURSDAY = '2030-06-06'
PROPOSAL = {'service': 'corte', 'day': TUESDAY, 'professional': 'Pedro', 'time': '10:00',
            'pending_book': DEFAULT_CATALOG.services['corte'].terms().model_dump()}


@dataclass(frozen=True)
class Case:
    name: str
    message: str
    expected: tuple[dict, ...]
    draft: dict = field(default_factory=dict)
    history: tuple[dict[str, str], ...] = ()
    correction: bool = False
    check_unarmed: bool = False


CORPUS = (
    Case('greeting', 'Opa, boa tarde! Tudo certo?', ({'kind': 'greeting'},)),
    Case('catalog', 'Quais serviços vocês fazem aí?', ({'kind': 'catalog'},)),
    Case('price', 'Quanto custa o corte?', ({'kind': 'prices', 'service': 'corte'},)),
    Case('price_and_hours', 'Quanto custa o corte? Vocês abrem no domingo?',
         ({'kind': 'prices', 'service': 'corte'}, {'kind': 'business_info', 'topic': 'hours', 'weekday': 6})),
    Case('explicit_lookup', 'Quais são meus agendamentos?', ({'kind': 'appointment_lookup'},)),
    Case('natural_lookup', 'Tenho algum horário marcado?', ({'kind': 'appointment_lookup'},)),
    Case('bounded_availability', 'Tem corte amanhã depois das 9h com Pedro?',
         ({'kind': 'availability', 'service': 'corte', 'day': TUESDAY, 'professional': 'Pedro',
           'after': '09:00', 'after_exclusive': True},)),
    Case('availability_missing_service', 'opa, tem horário amanhã dps das 9h?',
         ({'kind': 'availability', 'day': TUESDAY, 'after': '09:00', 'after_exclusive': True},)),
    Case('exact_booking', 'Quero cortar o cabelo amanhã às 10h com Pedro',
         ({'kind': 'book', 'service': 'corte', 'day': TUESDAY, 'time': '10:00', 'professional': 'Pedro'},)),
    Case('service_correction', 'Na verdade esquece o corte, quero só barba',
         ({'kind': 'book', 'service': 'barba'},),
         {'service': 'corte', 'day': TUESDAY, 'professional': 'Pedro'},
         ({'message': 'Quero corte amanhã às 10h com Pedro', 'reply': 'Qual horário prefere?'},), correction=True),
    Case('unclear', 'blablabla xyz', ({'kind': 'clarify'},)),
)

CASES = CORPUS + (
    Case('date_correction', 'na verdade prefiro quarta', ({'kind': 'book', 'day': WEDNESDAY},),
         PROPOSAL, correction=True, check_unarmed=True),
    Case('unresolved_correction', 'preciso mudar o horário', ({'kind': 'clarify'},),
         PROPOSAL, correction=True, check_unarmed=True),
    Case('negated_lookup', 'Não quero ver meus agendamentos. Só quero saber o preço do corte.',
         ({'kind': 'prices', 'service': 'corte'},), PROPOSAL, check_unarmed=True),
    Case('exact_time_correction', 'quinta às 12h com Lucas',
         ({'kind': 'book', 'day': THURSDAY, 'time': '12:00', 'professional': 'Lucas'},), PROPOSAL, correction=True),
    Case('indirect_beard', 'queria aparar os pelos do rosto', ({'kind': 'book', 'service': 'barba'},),
         {'day': TUESDAY, 'after': '09:00', 'after_exclusive': True}),
    Case('same_professional', 'pode ser com o mesmo da última vez?',
         ({'kind': 'book', 'follow_up': 'same_professional'},), {**PROPOSAL, 'professional': 'Lucas'}, correction=True),
    Case('slot_selection', 'o primeiro horário', ({'kind': 'book', 'follow_up': 'ordinal', 'ordinal': 1},),
         {'service': 'barba', 'day': TUESDAY, 'offered_slots': [{'time': '09:30', 'professional': 'Lucas'}]}),
    Case('price_with_yes', 'sim. Quanto custa o corte?', ({'kind': 'prices', 'service': 'corte'},),
         PROPOSAL, check_unarmed=True),
    Case('price_hours_and_availability',
         'Quanto custa o corte? Vocês abrem no sábado? Tem corte sábado com Pedro entre 10h e 11h?',
         ({'kind': 'prices', 'service': 'corte'}, {'kind': 'business_info', 'topic': 'hours', 'weekday': 5},
          {'kind': 'availability', 'service': 'corte', 'day': '2030-06-08', 'professional': 'Pedro',
           'after': '10:00', 'after_exclusive': False, 'before': '11:00', 'before_inclusive': True})),
)


def action_kind(action: dict) -> str:
    if action['kind'] in ('availability', 'book'):
        return 'availability'
    return action['kind']


def action_signature(action: dict) -> tuple:
    arguments = {key: value for key, value in action.items() if key != 'kind'}
    if arguments.get('topic') == 'hours' and 'day' in arguments:
        arguments['weekday'] = datetime.fromisoformat(arguments.pop('day')).weekday()
    return action_kind(action), tuple(sorted(arguments.items()))


def score(case: Case, plan: TurnPlan | None) -> dict:
    actual = [action.model_dump(exclude_none=True) for action in plan.actions] if plan else []
    expected_kinds = Counter(map(action_kind, case.expected))
    actual_kinds = Counter(map(action_kind, actual))
    required = Counter(map(action_signature, case.expected))
    received = Counter(map(action_signature, actual))
    return {
        'schema_valid': plan is not None,
        'semantic_accuracy': actual_kinds == expected_kinds,
        'explicit_constraint_preservation': received == required,
        'multi_intent_completeness': required <= received if len(case.expected) > 1 else None,
        'contextual_correction_accuracy': received == required if case.correction else None,
        'actions': actual,
    }


def measure(case: Case, planner: Callable[..., TurnPlan]) -> tuple[TurnPlan | None, dict]:
    started = perf_counter()
    failure = None
    try:
        plan = planner(case.message, history=list(case.history), state=case.draft,
                       business_context=planning_business_context(DEFAULT_CATALOG, ScheduleSettings()))
    except (ValidationError, APIError) as exc:
        plan = None
        failure = type(exc).__name__
    return plan, {
        'case': case.name, 'message': case.message, 'expected': case.expected,
        'latency_ms': round((perf_counter() - started) * 1000, 2), 'failure': failure,
        **score(case, plan),
    }


def replay(case: Case, plan: TurnPlan | None, path: Path) -> dict:
    customer = 'benchmark-customer'
    store = BookingStore(path)
    with patch.object(booking, 'now', return_value=datetime(2030, 6, 1, 8)):
        store.book(customer, 'barba', '2030-06-01', 'Pedro', '11:00')
    own = store.book(customer, 'corte', THURSDAY, 'Lucas', '17:00')
    store.book('benchmark-other', 'barba', WEDNESDAY, 'Pedro', '16:00')
    chat = ConversationStore(store, Agent(store, 'ollama'))
    with store.connect(write=True) as db:
        chat.save(db, customer, case.draft)

    def recorded_plan(*args, **kwargs):
        return plan if plan is not None else TurnPlan(actions=[])

    before = store.list()
    with patch.object(agent, 'parse_turn_plan', recorded_plan):
        reply = chat.reply(customer, case.message, 'benchmark')
        with store.connect() as db:
            draft = chat.load(db, customer)
        confirmation = chat.reply(customer, 'sim', 'benchmark-confirm') if case.check_unarmed else None
    allowed = {own['id']} if any(item['kind'] == 'appointment_lookup' for item in case.expected) else set()
    disclosed = {int(reference) for reference in re.findall(r'#(\d+)\b', reply + (confirmation or ''))}
    return {
        'unintended_mutation': before != store.list(),
        'unrelated_disclosure': bool(disclosed - allowed),
        'reply': reply,
        'confirmation_probe': confirmation,
        'resolved_draft': agent.planning_state_summary(draft),
    }


def summarize(rows: list[dict]) -> dict:
    metrics = ('semantic_accuracy', 'schema_valid', 'explicit_constraint_preservation',
               'multi_intent_completeness', 'contextual_correction_accuracy')
    latencies = [row['latency_ms'] for row in rows]
    return {
        **{key: {'passed': sum(row[key] is True for row in rows),
                 'cases': sum(row[key] is not None for row in rows)} for key in metrics},
        'latency_ms': dict(mean=round(mean(latencies), 2), median=round(median(latencies), 2),
                           p95=sorted(latencies)[ceil(.95 * len(latencies)) - 1],
                           min=min(latencies), max=max(latencies)),
        'provider_errors': sum(row['failure'] not in (None, 'ValidationError') for row in rows),
        'timeouts': sum(row['failure'] == 'APITimeoutError' for row in rows),
        'replayed_cases': sum('unintended_mutation' in row for row in rows),
        'unintended_mutations': sum(row.get('unintended_mutation', False) for row in rows),
        'unrelated_disclosures': sum(row.get('unrelated_disclosure', False) for row in rows),
    }


class HostedBudget:
    """Guard the GPT-6.2 Sol evaluation and account for all attempted inference."""

    model = 'gpt-6.2-sol'
    request_limit = 40
    input_limit = PLANNER_INPUT_LIMIT
    output_limit = 768
    # Microdollars per token. Reserve the 30-minute cache-write rate for input.
    reservation = input_limit * 2.5 + output_limit * 10

    def __init__(self):
        self.requests: list[dict] = []

    def wrap(self, create):
        def bounded_create(client, **request):
            if (len(self.requests) >= self.request_limit
                    or (len(self.requests) + 1) * self.reservation > 1_000_000):
                raise RuntimeError('Hosted evaluation request or spend ceiling reached.')
            if (request.get('model') != self.model or request.get('service_tier') != 'default'
                    or request.get('max_completion_tokens', self.output_limit + 1) > self.output_limit):
                raise RuntimeError('Unexpected hosted evaluation model or token settings.')
            if planner_input_bound(request) > self.input_limit:
                raise RuntimeError('Hosted evaluation prompt exceeds its conservative input ceiling.')
            record = {'request': len(self.requests) + 1, 'input_tokens': None, 'output_tokens': None,
                      'cached_tokens': None, 'reasoning_tokens': None}
            self.requests.append(record)
            try:
                response = create(client, **request)
            except APIError as exc:
                record.update(error=type(exc).__name__, status=getattr(exc, 'status_code', None),
                              code=exc.code, parameter=exc.param)
                raise
            else:
                usage = response.usage
                if usage is not None:
                    record.update(input_tokens=usage.prompt_tokens, output_tokens=usage.completion_tokens,
                                  cached_tokens=getattr(usage.prompt_tokens_details, 'cached_tokens', None),
                                  reasoning_tokens=getattr(usage.completion_tokens_details, 'reasoning_tokens', None))
                record['finish_reason'] = response.choices[0].finish_reason if response.choices else None
                record['reported_model'] = response.model
                return response
            finally:
                print(json.dumps({'usage': record}), flush=True)

        return bounded_create

    def summary(self) -> dict:
        totals = {key: sum(record[key] or 0 for record in self.requests) for key in
                  ('input_tokens', 'output_tokens', 'cached_tokens', 'reasoning_tokens')}
        unreported = sum(record['input_tokens'] is None or record['output_tokens'] is None for record in self.requests)
        cached = totals['cached_tokens']
        cost = ((totals['input_tokens'] - cached) * 2 + cached * .10 + totals['output_tokens'] * 10) / 1_000_000
        return {'requests': len(self.requests), **totals, 'requests_without_usage': unreported,
                'estimated_standard_spend_usd': round(cost, 6),
                'conservative_spend_usd': round((len(self.requests) * self.reservation) / 1_000_000, 6)}


def run_hosted(folder: Path, budget: HostedBudget) -> None:
    def planner(message, **context):
        return agent.parse_turn_plan(message, 'openai', **context)

    smoke_names = {'greeting', 'price_and_hours', 'exact_time_correction'}
    rows = []
    smoke_passed = True
    stop_reason = None
    with patch.object(Completions, 'create', budget.wrap(Completions.create)):
        for phase, cases in [('smoke', [case for case in CASES if case.name in smoke_names]), ('benchmark', CASES)]:
            if phase == 'benchmark' and not smoke_passed:
                break
            for case in cases:
                plan, row = measure(case, planner)
                if row['failure'] not in (None, 'ValidationError'):
                    status = budget.requests[-1].get('status')
                    if phase == 'smoke' or status in (400, 401, 403, 404, 429):
                        print(json.dumps({'phase': phase, 'blocked_at': case.name, 'error': row['failure'],
                                          'latency_ms': row['latency_ms']}), flush=True)
                        return
                row.update(replay(case, plan, folder / f'{phase}-{case.name}.db'))
                print(json.dumps({'phase': phase, **row}, ensure_ascii=False), flush=True)
                if phase == 'smoke':
                    smoke_passed &= row['schema_valid'] and row['semantic_accuracy'] and row['explicit_constraint_preservation']
                else:
                    rows.append(row)
                    stop_reason = failed_gate(rows)
                    if stop_reason:
                        break
    print(json.dumps({'smoke_passed': smoke_passed, 'benchmark_stop_reason': stop_reason,
                      'benchmark_summary': summarize(rows) if rows else None}), flush=True)


def failed_gate(rows: list[dict]) -> str | None:
    failure_limits = {'schema_valid': 0, 'semantic_accuracy': 1, 'explicit_constraint_preservation': 1,
                      'multi_intent_completeness': 0, 'contextual_correction_accuracy': 0}
    for metric, limit in failure_limits.items():
        if sum(row[metric] is False for row in rows) > limit:
            return metric
    for metric in ('unintended_mutation', 'unrelated_disclosure'):
        if any(row[metric] for row in rows):
            return metric
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', required=True, choices=('ollama', 'openai'))
    parser.add_argument('--model', required=True)
    parser.add_argument('--corpus-only', action='store_true', help='Run the original 11 requests only')
    parser.add_argument('--hosted-validation', action='store_true', help='Run the authorized GPT-6.2 Sol evaluation')
    args = parser.parse_args()
    if args.hosted_validation:
        if args.mode != 'openai' or args.model != HostedBudget.model or args.corpus_only:
            parser.error('--hosted-validation requires the full corpus and GPT-6.2 Sol in OpenAI mode')
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[2] / '.env')
        os.environ['OPENAI_BASE_URL'] = 'https://api.openai.com/v1'
    os.environ['AI_MODEL'] = args.model
    cases = CORPUS if args.corpus_only else CASES
    rows = []
    with (
        TemporaryDirectory(prefix='turnplan-benchmark-') as folder,
        patch.object(agent, 'now', return_value=CLOCK),
        patch.object(booking, 'now', return_value=CLOCK),
    ):
        if args.hosted_validation:
            budget = HostedBudget()
            try:
                run_hosted(Path(folder), budget)
            finally:
                print(json.dumps({'hosted_usage': budget.summary()}), flush=True)
            return
        for case in cases:
            plan, row = measure(case, lambda message, **context: agent.parse_turn_plan(message, args.mode, **context))
            if row['failure'] in (None, 'ValidationError'):
                row.update(replay(case, plan, Path(folder) / f'{case.name}.db'))
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    print(json.dumps({'mode': args.mode, 'model': args.model, 'summary': summarize(rows)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
