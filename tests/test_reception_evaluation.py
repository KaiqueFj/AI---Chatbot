"""Opt-in scored replay. Use only the synthetic fixtures and loopback Ollama."""

from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory

import pytest
from openai.resources.chat.completions import Completions
from pydantic import ValidationError

from app import agent, booking, telemetry
from app.turn_plan import TurnPlan
from reception_cases import ALL, COMPARE, Turn
import test_whatsapp_evaluation as signed
from test_whatsapp_evaluation import CLOCK, ROOT, Chat, MockMeta, configure_provider


GYM = (
    (Turn('Boa noite, onde vcs ficam?', 'address', ('endereço fictício',)),
     Turn('Quais modalidades vcs oferecem?', 'faq', ('muay thai', 'jiu-jitsu'))),
    (Turn('Quanto custa a mensalidade, por favor?', 'faq', ('r$ 120',)),
     Turn('Quanto custa a aula individual?', 'prices', ('r$ 80',), {'service': 'aula_individual'})),
    (Turn('Quem faz parte da equipe aí?', 'professionals', ('instrutora marina',)),),
    (Turn('Que horas abre sábado?', 'hours', ('fechados', 'sábado', '07h', '21h'), {'weekday': 5}),),
)


def test_corpus_size():
    assert len({turn.message for case in ALL for turn in case}) >= 100
    assert sum(len(case) > 1 for case in ALL) >= 20


def signature(action):
    kind = action.get('intent', action.get('kind', 'info'))
    if kind in ('business_info', 'info'):
        return action.get('topic') or action.get('reference_topic') or ('faq' if action.get('faq_answer') else 'general')
    return {'availability': 'book', 'appointment_lookup': 'list', 'catalog': 'services',
            'clarify': 'unknown'}.get(kind, kind)


def score(expected, actions):
    intents = [signature(action) for action in actions]
    correct = sorted(intents) == sorted(expected.intent.split('+'))
    values = {key: value for action in actions for key, value in action.items()
              if key in ('service', 'day', 'time', 'professional', 'weekday', 'after', 'after_exclusive',
                         'before', 'before_inclusive', 'appointment_id') and value is not None}
    return {'intents': intents, 'args': values, 'intent_ok': correct, 'args_ok': correct and values == expected.args}


def assess(expected, turn):
    parsed = turn['parsed']
    actions = parsed.get('actions') or parsed.get('facts') or [parsed]
    if parsed.get('reference_topic') and turn.get('rendered'):
        actions = turn['rendered']
    result = score(expected, actions)
    reply = turn['reply'].casefold()
    clarification = any(term in reply for term in ('pode me explicar', 'de qual serviço', 'qual serviço deseja'))
    fallback = clarification or 'posso te informar sobre nossos serviços' in reply
    correct = (all(term in reply for term in expected.required)
               and not (expected.forbidden and re.search(expected.forbidden, reply))
               and (expected.intent == 'unknown' or not fallback or 'serviço' in expected.required))
    if expected.intent == 'book':
        correct = correct and all(turn['state'].get(k) == v for k, v in expected.args.items())
    if expected.intent not in {'book', 'confirm'}:
        assert not any(turn['state'].get(k) for k in ('pending_book', 'pending_cancel', 'reschedule_id'))
    result.update(message=expected.message, reply=turn['reply'], expected=expected.intent, expected_args=expected.args,
                  state={k: v for k, v in turn['state'].items() if k in
                         ('service', 'day', 'time', 'professional', 'information_service', 'information_topic')},
                  events=turn.get('events', []),
                  semantic=bool(correct), clarification=clarification and not correct, fallback=fallback and not correct,
                  ms=turn['latency_ms'], inference=turn['inference'], model=turn.get('model'))
    return result


def trace(monkeypatch, turns, expectations):
    interpret = agent.Agent.interpret
    render = agent.Agent._information_reply
    create = Completions.create

    def interpret_turn(*args, **kwargs):
        parsed = interpret(*args, **kwargs)
        turns[-1]['parsed'] = parsed
        return parsed

    def render_fact(self, fact):
        turns[-1].setdefault('rendered', []).append(fact)
        return render(self, fact)

    def raw_plan(*args, **kwargs):
        response = create(*args, **kwargs)
        content = response.choices[0].message.content or ''
        try:
            plan = TurnPlan.model_validate_json(content)
            actions = plan.model_dump(exclude_none=True)['actions']
            turns[-1]['model'] = {'valid': True, **score(expectations[turns[-1]['message']], actions)}
        except ValidationError as exc:
            turns[-1]['model'] = {'valid': False, 'intent_ok': False, 'args_ok': False,
                                  'errors': [{'type': error['type'], 'path': error['loc']} for error in exc.errors()]}
        return response

    def provider(provider, model, outcome, duration, **usage):
        turns[-1]['inference'].append({'outcome': outcome, 'ms': round(duration * 1000, 2), **usage})

    monkeypatch.setattr(agent.Agent, 'interpret', interpret_turn)
    monkeypatch.setattr(agent.Agent, '_information_reply', render_fact)
    monkeypatch.setattr(Completions, 'create', raw_plan)
    monkeypatch.setattr(telemetry, 'provider_result', provider)
    monkeypatch.setattr(telemetry, 'conversation_event',
                        lambda event: turns[-1].setdefault('events', []).append(event))


def accepted(row):
    # Positive phrases alone also matched the welcome text or a large unrelated catalog.
    # A conflicting-date case asks for clarification and may retain unrelated valid slots.
    conflict = row['expected'] == 'book' and not row['expected_args'] and 'day' not in row['args']
    answer = row['reply'].split('\n\n', 1)[-1].casefold()
    if row['expected'] == 'unknown' and not any(phrase in answer for phrase in (
            'pode me explicar', 'posso te informar', 'posso ajudar', 'não entendi')):
        return False
    return row['semantic'] and row['intent_ok'] and (row['args_ok'] or conflict)


def summary(cases):
    rows = [row for case in cases for row in case]
    models = [r['model'] for r in rows if r['model']]
    calls = [call['ms'] for r in rows for call in r['inference']]
    dialogs = [case for case in cases if len(case) > 1]
    return {
        'turns': len(rows), 'unique': len({r['message'] for r in rows}),
        **{key: sum(r[key] for r in rows) for key in ('intent_ok', 'args_ok', 'semantic', 'fallback')},
        'clarification': sum(r['clarification'] and r['expected'] != 'unknown'
                             and not (r['expected'] == 'book' and not r['expected_args']) for r in rows),
        'accepted': sum(map(accepted, rows)),
        'dialogs': len(dialogs), 'complete': sum(all(map(accepted, case)) for case in dialogs),
        'deterministic': sum(not row['inference'] for row in rows),
        'calls': len(calls), 'model': {key: sum(m[key] for m in models) for key in ('valid', 'intent_ok', 'args_ok')},
        'first_ms': calls[:1], 'rest_median_ms': median(calls[1:]) if len(calls) > 1 else None,
        'median_ms': median(r['ms'] for r in rows), 'max_ms': max(r['ms'] for r in rows),
    }


def test_reception(pytestconfig, monkeypatch):
    label = pytestconfig.getoption('--evaluation-report')
    if not label:
        pytest.skip('Use --evaluation-report with a fresh receipt name')
    assert re.fullmatch(r'[a-zA-Z0-9_-]+', label)
    if pytestconfig.getoption('--evaluation-mode') not in ('controlled', 'ollama'):
        raise pytest.UsageError('Reception evaluation supports only demo and local Ollama')
    mode, model, _ = configure_provider(pytestconfig, monkeypatch)
    mode = 'demo' if mode == 'controlled' else mode
    selection = pytestconfig.getoption('--evaluation-case')
    assert selection in (None, 'compare', 'gym')
    suite = {'compare': COMPARE, 'gym': GYM, None: ALL}[selection]
    if selection == 'gym':
        monkeypatch.setattr(signed, 'PROFILE', ROOT / 'examples' / 'martial_arts_gym')
    monkeypatch.setattr(agent, 'now', lambda: CLOCK)
    monkeypatch.setattr(booking, 'now', lambda: CLOCK)
    turns = []
    trace(monkeypatch, turns, {t.message: t for case in suite for t in case})
    report = ROOT / 'data' / 'evaluation' / f'{label}.jsonl'
    report.parent.mkdir(parents=True, exist_ok=True)
    results = []
    with report.open('x', encoding='utf-8') as output:
        files = [Path(agent.__file__).with_name(name + '.py') for name in
                 ('agent', 'catalog', 'turn_plan', 'conversation', 'business_tools')]
        files += [Path(__file__), ROOT / 'tests/reception_cases.py',
                  signed.PROFILE / 'catalog.json', signed.PROFILE / 'schedule.json']
        metadata = {'model': model, 'mode': mode, 'clock': CLOCK.isoformat(), 'suite': selection or 'all',
                    'sha256': {file.relative_to(ROOT).as_posix(): sha256(file.read_bytes()).hexdigest()
                               for file in files}}
        print(json.dumps(metadata), file=output)
        for case in suite:
            with TemporaryDirectory() as folder, ExitStack() as stack:
                chat = Chat(Path(folder), mode, MockMeta(stack), turns)
                rows = []
                for expected in case:
                    turn = chat.send(expected.message)
                    rows.append(assess(expected, turn))
                print(json.dumps(rows, ensure_ascii=False), file=output, flush=True)
                results.append(rows)
    print(json.dumps(summary(results)))
