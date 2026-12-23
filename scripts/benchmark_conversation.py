"""Measure eight Portuguese conversation turns against warm local Ollama."""
import argparse
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter
from uuid import uuid4
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from openai.resources.chat.completions import Completions


OLLAMA_URL = 'http://127.0.0.1:11434'
OLLAMA_MODEL = 'qwen2.5:3b'
CLOCK = datetime(2030, 6, 3, 8)
MONDAY = '2030-06-03'
TUESDAY = '2030-06-04'
FRIDAY = '2030-06-07'


@dataclass(frozen=True)
class Case:
    name: str
    message: str
    draft: dict
    expected: dict
    outcome: str
    before: str | None = None


CUT = {'service': 'corte', 'day': MONDAY}
PROPOSED = {**CUT, 'time': '15:00', 'professional': 'Pedro', 'pending_book': True}
OFFERED = {'offered_slots': [
    {'time': '15:00', 'professional': 'Lucas'},
    {'time': '15:00', 'professional': 'Pedro'},
]}
CASES = (
    Case('today_abbreviation', 'tem horário hj?', {}, {'day': MONDAY}, 'ask_service'),
    Case('indirect_haircut', 'queria dar um trato no cabelo', {'day': MONDAY, 'after': '15:00'},
         CUT, 'offer'),
    Case('first_offered_slot', 'pode ser o primeiro horário', {**CUT, **OFFERED},
         {**CUT, 'professional': 'Lucas', 'time': '15:00'}, 'proposal'),
    Case('weekday_correction', 'na verdade prefiro sexta', {**PROPOSED, 'day': TUESDAY},
         {'service': 'corte', 'day': FRIDAY}, 'offer'),
    Case('earlier_slot', 'tem algo mais cedo?', {**PROPOSED, 'after': '15:00'},
         CUT, 'offer', before='15:00'),
    Case('any_professional', 'qualquer barbeiro serve', {**PROPOSED, 'time': '15:30'},
         {**CUT, 'professional': 'Lucas', 'time': '15:30'}, 'proposal'),
    Case('service_correction', 'esquece, quero só a barba', {**PROPOSED, 'service': 'combo'},
         {'service': 'barba', 'day': MONDAY}, 'offer'),
    Case('previous_professional', 'pode ser com o mesmo da última vez?',
         {**PROPOSED, 'service': 'barba', 'time': '16:00', 'professional': 'Lucas'},
         {'service': 'barba', 'day': MONDAY, 'professional': 'Pedro', 'time': '16:00'}, 'proposal'),
)


def emit(values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def model_resident(client):
    response = client.get('/api/ps')
    response.raise_for_status()
    return any(item['name'] == OLLAMA_MODEL for item in response.json()['models'])


def warm_model(client):
    resident = model_resident(client)
    if not resident:
        response = client.post('/api/generate', json={'model': OLLAMA_MODEL, 'stream': False})
        response.raise_for_status()
    if not model_resident(client):
        raise RuntimeError('The benchmark model did not become resident.')
    return resident


def seed_history(store, session, booking):
    # Temporarily use an earlier synthetic clock to create ordinary persisted history.
    with patch.object(booking, 'now', return_value=datetime(2030, 5, 29, 8)):
        store.book(str(uuid4()), 'corte', MONDAY, 'Pedro', '15:30')
        store.book(session, 'corte', '2030-05-30', 'Pedro', '10:00')
        cancelled = store.book(session, 'corte', '2030-06-01', 'Lucas', '10:00')
        store.cancel(session, cancelled['id'])
        store.book(session, 'barba', TUESDAY, 'Lucas', '16:00')


def classify_outcome(case, response, state):
    if response.status_code != 200:
        return 'http_error'
    payload = response.json()
    if payload.get('mode') != 'ollama':
        return 'unexpected_mode'
    if any(state.get(key) != value for key, value in case.expected.items()):
        return 'wrong_draft'
    reply = payload.get('reply', '')
    if case.outcome == 'proposal':
        if state.get('pending_book') and 'sim' in reply.lower() and all(
            str(case.expected[field]) in reply for field in ('professional', 'time')
        ):
            return 'pass'
        return 'missing_proposal'
    if state.get('pending_book') or state.get('pending_cancel'):
        return 'unexpected_proposal'
    if case.outcome == 'ask_service':
        return 'pass' if 'Qual serviço' in reply else 'missing_clarification'
    offers = state.get('offered_slots', [])
    if not offers or 'com ' not in reply:
        return 'missing_offer'
    if case.before and any(slot['time'] >= case.before for slot in offers):
        return 'wrong_relative_time'
    return 'pass'


def optional_sum(values):
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def measure(path, rounds):
    from app import agent
    from app.booking import store as booking
    from app.dialogue.conversation import ConversationStore
    from app.main import create_app

    original = Completions.create
    sdk_samples = []

    def trace(sdk, *args, **kwargs):
        if str(sdk._client.base_url).rstrip('/') != f'{OLLAMA_URL}/v1':
            raise RuntimeError('Benchmark inference must use loopback Ollama.')
        start = perf_counter()
        response = None
        try:
            response = original(sdk, *args, **kwargs)
            if response.model != OLLAMA_MODEL:
                raise RuntimeError('Unexpected Ollama model in the response.')
            return response
        finally:
            usage = getattr(response, 'usage', None)
            sdk_samples.append((perf_counter() - start, getattr(usage, 'prompt_tokens', None),
                                getattr(usage, 'completion_tokens', None)))

    history_session = str(uuid4())
    sessions = [{case.name: history_session if case.name == 'previous_professional' else str(uuid4())
                 for case in CASES} for _ in range(rounds)]
    observations = []
    all_sdk_ms = []
    prompts = []
    completions = []
    with (
        patch.object(agent, 'now', return_value=CLOCK),
        patch.object(booking, 'now', return_value=CLOCK),
        patch.object(Completions, 'create', trace),
        httpx.Client(base_url=OLLAMA_URL, trust_env=False, timeout=60) as ollama,
        TestClient(create_app(path, 'ollama')) as client,
    ):
        store = booking.BookingStore(path)
        seed_history(store, history_session, booking)
        original_bookings = store.list()
        initially_resident = warm_model(ollama)
        emit({'model': OLLAMA_MODEL, 'initially_resident': initially_resident, 'rounds': rounds})
        for round_number, sample in enumerate(sessions, 1):
            for case in CASES:
                session = sample[case.name]
                with store.connect(write=True) as db:
                    ConversationStore.save(db, session, case.draft)
                resident = model_resident(ollama)
                sdk_samples.clear()
                started = perf_counter()
                response = client.post('/api/chat', json={
                    'session_id': session, 'message': case.message, 'request_id': str(uuid4()),
                })
                elapsed_ms = (perf_counter() - started) * 1000
                with store.connect() as db:
                    state = ConversationStore.load(db, session)
                sdk_ms = [sample[0] * 1000 for sample in sdk_samples]
                all_sdk_ms.extend(sdk_ms)
                input_tokens = [sample[1] for sample in sdk_samples]
                output_tokens = [sample[2] for sample in sdk_samples]
                prompts.extend(input_tokens)
                completions.extend(output_tokens)
                row = {
                    'case': case.name, 'round': round_number, 'resident': resident,
                    'http_ms': round(elapsed_ms, 2), 'status': response.status_code,
                    'provider_calls': len(sdk_samples), 'sdk_ms': [round(value, 2) for value in sdk_ms],
                    'input_tokens': optional_sum(input_tokens), 'output_tokens': optional_sum(output_tokens),
                    'outcome': classify_outcome(case, response, state),
                }
                observations.append(row)
                emit(row)
        bookings_unchanged = store.list() == original_bookings
    passed = sum(row['outcome'] == 'pass' for row in observations)
    emit({
        'turns': len(observations), 'semantic_passes': passed, 'provider_calls': len(all_sdk_ms),
        'warm_turns': sum(row['resident'] for row in observations), 'bookings_unchanged': bookings_unchanged,
        'http_median_ms': round(median(row['http_ms'] for row in observations), 2),
        'http_total_ms': round(sum(row['http_ms'] for row in observations), 2),
        'sdk_median_ms': round(median(all_sdk_ms), 2) if all_sdk_ms else None,
        'sdk_total_ms': round(sum(all_sdk_ms), 2), 'input_tokens': optional_sum(prompts),
        'output_tokens': optional_sum(completions),
    })
    return int(passed != len(observations) or not bookings_unchanged)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, default=2, help='Repeat the same eight measured turns')
    parser.add_argument('--workspace', type=Path, default=Path(__file__).resolve().parents[1],
                        help='Run against another checkout for a before/after comparison')
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('--rounds must be positive')
    sys.path.insert(0, str(args.workspace.resolve()))
    with tempfile.TemporaryDirectory(prefix='barber-conversation-benchmark-') as scratch:
        path = Path(scratch) / 'benchmark.db'
        env = {
            'DB_PATH': str(path), 'AI_MODE': 'ollama', 'AI_MODEL': OLLAMA_MODEL,
            'OLLAMA_BASE_URL': f'{OLLAMA_URL}/v1', 'NO_PROXY': '127.0.0.1',
        }
        previous_log_level = logging.root.manager.disable
        logging.disable(logging.CRITICAL)
        try:
            with patch.dict(os.environ, env):
                return measure(path, args.rounds)
        finally:
            logging.disable(previous_log_level)


if __name__ == '__main__':
    sys.exit(main())
