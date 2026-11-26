"""Measure the local chat path and, optionally, the live Ollama scenario."""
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
        result = pytest.main(['-q', '-p', 'no:cacheprovider', '--live-ollama', 'tests/test_live_ollama.py'])
    finally:
        Completions.create = original
    report('ollama_sdk', measurements)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live-ollama', action='store_true', help='Also run the local live evaluation')
    args = parser.parse_args()
    sys.path.insert(0, str(Path.cwd()))
    with tempfile.TemporaryDirectory(prefix='barber-benchmark-') as scratch:
        path = Path(scratch) / 'benchmark.db'
        os.environ['DB_PATH'] = str(path)
        measure_demo(path)
        return measure_ollama() if args.live_ollama else 0


if __name__ == '__main__':
    sys.exit(main())
