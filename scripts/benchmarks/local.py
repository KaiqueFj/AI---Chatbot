"""Measure the local chat path, live conversation, or cold and warm Ollama calls."""
import argparse
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4


def report(label, values):
    if values:
        print(label, 'n=', len(values), 'median_ms=', round(statistics.median(values) * 1000, 2),
              'min_ms=', round(min(values) * 1000, 2), 'max_ms=', round(max(values) * 1000, 2), flush=True)


def measure_demo(path):
    from app.main import create_app
    from fastapi.testclient import TestClient

    times = []
    session = str(uuid4())
    with TestClient(create_app(path, 'demo')) as client:
        for sample in range(65):
            body = {'session_id': session, 'request_id': str(uuid4()), 'message': 'Quais são os preços?'}
            started = time.perf_counter()
            response = client.post('/api/chat', json=body)
            elapsed = time.perf_counter() - started
            response.raise_for_status()
            if sample >= 5:
                times.append(elapsed)
    report('demo_http', times)


def measure_ollama():
    import pytest
    from openai.resources.chat.completions import Completions

    measurements = []
    original = Completions.create

    def measure(self, *args, **kwargs):
        started = time.perf_counter()
        try:
            return original(self, *args, **kwargs)
        finally:
            measurements.append(time.perf_counter() - started)

    Completions.create = measure
    try:
        result = pytest.main(['-q', '-p', 'no:cacheprovider', '--live-ollama', 'tests/ai/test_live_ollama.py'])
    finally:
        Completions.create = original
    report('ollama_sdk', measurements)
    return result


OLLAMA_URL = 'http://127.0.0.1:11434'
OLLAMA_MODEL = 'qwen2.5:3b'
COLD_WARM_CASES = (
    ('availability', 'opa, tem horário amanhã dps das 18h?', {'intent': 'book'}),
    ('indirect_service', 'queria aparar os pelos do rosto', {'intent': 'book', 'service': 'barba'}),
    ('weekday_change', 'na vdd quero sexta', {'intent': 'book'}),
)


def running_model(client):
    response = client.get('/api/ps')
    response.raise_for_status()
    return any(model['name'] == OLLAMA_MODEL for model in response.json()['models'])


def unload_model(client):
    if running_model(client):
        response = client.post('/api/generate', json={
            'model': OLLAMA_MODEL, 'keep_alive': 0, 'stream': False,
        })
        response.raise_for_status()
    deadline = time.monotonic() + 10
    while running_model(client):
        if time.monotonic() >= deadline:
            raise RuntimeError('Ollama did not unload the benchmark model.')
        time.sleep(0.1)


def measure_cold_warm(rounds):
    from datetime import datetime
    from unittest.mock import patch

    import httpx
    from openai.resources.chat.completions import Completions

    from app import agent

    original = Completions.create
    samples = []
    timings = {'cold': [], 'warm': []}
    failures = 0

    def measure(self, *args, **kwargs):
        started = time.perf_counter()
        response = None
        try:
            response = original(self, *args, **kwargs)
            return response
        finally:
            elapsed = time.perf_counter() - started
            usage = getattr(response, 'usage', None)
            samples.append((elapsed, getattr(usage, 'prompt_tokens', None),
                            getattr(usage, 'completion_tokens', None)))

    env = {'AI_MODEL': OLLAMA_MODEL, 'OLLAMA_BASE_URL': f'{OLLAMA_URL}/v1', 'NO_PROXY': '127.0.0.1'}
    with (
        httpx.Client(base_url=OLLAMA_URL, timeout=15, trust_env=False) as client,
        patch.dict(os.environ, env),
        patch.object(agent, 'now', return_value=datetime(2026, 11, 23, 9)),
        patch.object(Completions, 'create', measure),
    ):
        for run in range(1, rounds + 1):
            for name, message, expected in COLD_WARM_CASES:
                unload_model(client)
                for phase in ('cold', 'warm'):
                    if running_model(client) != (phase == 'warm'):
                        raise RuntimeError(f'Ollama model residency changed before the {phase} sample.')
                    samples.clear()
                    try:
                        parsed = agent.parse_ai(message, 'ollama')
                        outcome = 'pass' if all(parsed.get(k) == v for k, v in expected.items()) else 'wrong_intent_or_service'
                    except Exception as exc:
                        outcome = type(exc).__name__
                    failures += outcome != 'pass'
                    if samples:
                        elapsed, input_tokens, output_tokens = samples[0]
                        if outcome == 'pass':
                            timings[phase].append(elapsed)
                        print(
                            f'round={run} case={name} phase={phase} sdk_ms={elapsed * 1000:.2f}'
                            f' input_tokens={input_tokens} output_tokens={output_tokens} outcome={outcome}',
                            flush=True,
                        )
                    else:
                        print(f'round={run} case={name} phase={phase} outcome={outcome} no_sdk_call', flush=True)
    for phase, values in timings.items():
        report(f'ollama_{phase}', values)
    print(f'classification_failures={failures}', flush=True)
    return int(failures > 0)


def measure_business_info(path):
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from openai.resources.chat.completions import Completions

    from app.agent import info
    from app.main import create_app

    questions = (
        ('saturday_hours', 'Vocês abrem no sábado?'),
        ('opening_hours', 'Qual é o horário de funcionamento?'),
        ('catalog', 'Quais serviços vocês oferecem?'),
    )
    original = Completions.create
    provider_calls = 0
    failures = 0
    times = []

    def count(self, *args, **kwargs):
        nonlocal provider_calls
        provider_calls += 1
        return original(self, *args, **kwargs)

    env = {'AI_MODEL': OLLAMA_MODEL, 'OLLAMA_BASE_URL': f'{OLLAMA_URL}/v1', 'NO_PROXY': '127.0.0.1'}
    with (
        patch.dict(os.environ, env),
        patch.object(Completions, 'create', count),
        TestClient(create_app(path, 'ollama')) as client,
    ):
        for name, message in questions:
            before = provider_calls
            started = time.perf_counter()
            response = client.post('/api/chat', json={'session_id': str(uuid4()), 'message': message})
            elapsed = time.perf_counter() - started
            correct = response.status_code == 200 and response.json().get('reply') == info()
            failures += not correct
            if correct:
                times.append(elapsed)
            print(
                f'case={name} http_ms={elapsed * 1000:.2f} provider_calls={provider_calls - before}'
                f' status={response.status_code} catalog_reply={correct}',
                flush=True,
            )
    report('business_info_http', times)
    print(f'business_info_provider_calls={provider_calls} failures={failures}', flush=True)
    return int(failures > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-ollama', action='store_true', help='Also run the local live evaluation')
    parser.add_argument('--cold-warm', action='store_true', help='Unload the local benchmark model before each paired measurement')
    parser.add_argument('--rounds', type=int, default=1, help='Cold/warm passes over the three classifier cases')
    parser.add_argument('--business-info', action='store_true', help='Measure standalone catalog and opening-hours requests')
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('--rounds must be at least 1')
    sys.path.insert(0, str(Path.cwd()))
    if args.cold_warm:
        result = measure_cold_warm(args.rounds)
        if result or not (args.live_ollama or args.business_info):
            return result
    with tempfile.TemporaryDirectory(prefix='barber-benchmark-') as scratch:
        path = Path(scratch) / 'benchmark.db'
        os.environ['DB_PATH'] = str(path)
        if args.business_info:
            result = measure_business_info(path)
            if result or not args.live_ollama:
                return result
        measure_demo(path)
        return measure_ollama() if args.live_ollama else 0


if __name__ == '__main__':
    sys.exit(main())
