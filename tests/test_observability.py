import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from sqlite3 import connect
from threading import Event
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from httpx import Request
from openai import APIConnectionError, APITimeoutError

from app.booking import BookingStore, now
from app.main import create_app


def send(client, session, message, request_id=None, headers=None):
    body = {'session_id': str(session), 'message': message}
    if request_id is not None:
        body['request_id'] = str(request_id)
    return client.post('/api/chat', json=body, headers=headers)


def scrape(client):
    response = client.get('/metrics')
    assert response.status_code == 200
    assert 'text/plain' in response.headers['content-type']
    samples = []
    for line in response.text.splitlines():
        match = re.fullmatch(r'([\w:]+)(?:\{(.*)\})?\s+(\S+)', line)
        if match:
            name, fields, value = match.groups()
            labels = dict(re.findall(r'(\w+)="([^"]*)"', fields or ''))
            samples.append((name, labels, float(value)))
    return response.text, samples


def total(samples, name, **labels):
    return sum(
        value
        for metric, fields, value in samples
        if name == metric and all(fields.get(key) == expected for key, expected in labels.items())
    )


@pytest.fixture
def day():
    candidate = now().date() + timedelta(days=1)
    if candidate.weekday() == 6:
        candidate += timedelta(days=1)
    return candidate.isoformat()


def test_request_metrics_and_logs_leave_out_untrusted_values(tmp_path, caplog, local_client):
    user_message = 'synthetic-sensitive-message-4abb6c9a'
    provided_correlation = 'untrusted-correlation-09a2ee28'
    unknown_route = '/api/untrusted-path-588ceff0'
    unknown_method = 'UNTRUSTEDMETHOD77'
    query = 'secret-query-9a9d20f1'
    session, key = uuid4(), uuid4()
    caplog.set_level(logging.INFO, logger='barber_ai.telemetry')

    with local_client(create_app(tmp_path / 'metrics.db', 'demo')) as client:
        first = send(
            client, session, user_message, key, headers={'X-Request-ID': provided_correlation},
        )
        assert first.status_code == 200
        first_id = first.headers['x-request-id']
        assert UUID(first_id).version == 4

        replay = send(client, session, user_message, key)
        assert replay.status_code == 200
        assert replay.headers['x-request-id'] != first_id
        conflict = send(client, session, 'mensagem diferente', key)
        assert conflict.status_code == 409

        invalid = client.post('/api/chat', json={'session_id': 'bad-id', 'message': user_message})
        assert invalid.status_code == 422
        missing = client.get(f'{unknown_route}?token={query}')
        assert missing.status_code == 404
        client.request(unknown_method, '/api/chat')
        text, samples = scrape(client)

    for status, count in [('200', 2), ('409', 1), ('422', 1)]:
        assert total(samples, 'barber_api_requests_total', method='POST', route='/api/chat', status=status) == count
    assert total(samples, 'barber_api_request_duration_seconds_count', method='POST', route='/api/chat') == 4
    assert total(samples, 'barber_conversation_turns_total', outcome='success') == 1
    assert total(samples, 'barber_conversation_turns_total', outcome='replay') == 1
    assert total(samples, 'barber_conversation_turns_total', outcome='conflict') == 1
    assert total(samples, 'barber_ai_bypassed_total', reason='deterministic') == 1
    assert total(samples, 'barber_ai_bypassed_total', reason='replay') == 1
    assert total(samples, 'barber_conversation_events_total', event='replay') == 1

    log_messages = [
        record.getMessage() for record in caplog.records if record.name == 'barber_ai.telemetry'
    ]
    assert log_messages
    logs = [json.loads(message) for message in log_messages]
    linked = [item for item in logs if item.get('correlation_id') == first_id]
    assert linked
    assert all(item['event'] for item in linked)
    assert any(item.get('correlation_id') == replay.headers['x-request-id'] for item in logs)
    for secret in (user_message, provided_correlation, unknown_route, unknown_method, query, str(session), str(key)):
        assert secret not in text
        assert all(secret not in message for message in log_messages)
    assert first_id not in text


def test_provider_duration_tokens_and_safe_error_logging(tmp_path, monkeypatch, caplog, local_client):
    entered = Event()
    release = Event()
    provider_secret = 'synthetic-provider-exception-secret-218fd8a6'
    customer_message = 'synthetic-provider-customer-message-969fc592'
    calls = 0

    class Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def create(self, **kwargs):
            nonlocal calls
            calls += 1
            if calls > 1:
                error = APITimeoutError(request=Request('POST', 'http://localhost/v1/chat/completions'))
                error.args = (provider_secret,)
                raise error
            entered.set()
            assert release.wait(timeout=15)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(
                    content='{"actions":[{"kind":"human_assistance"}]}'))],
                usage=SimpleNamespace(prompt_tokens=12, completion_tokens=34, total_tokens=46),
            )

    monkeypatch.setattr('openai.OpenAI', Client)
    monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')
    caplog.set_level(logging.INFO, logger='barber_ai.telemetry')
    session, request_id = uuid4(), uuid4()
    with local_client(create_app(tmp_path / 'metrics.db', 'ollama')) as client:
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(send, client, session, customer_message, request_id)
            try:
                assert entered.wait(timeout=5)
                _, active = scrape(client)
                assert total(active, 'barber_api_requests_in_progress') == 1
                assert total(active, 'barber_ai_inference_duration_seconds_count') == 0
            finally:
                release.set()
            success = future.result(timeout=5)
            assert success.status_code == 200
            assert 'explicar melhor' in success.json()['reply']

        failure = send(client, session, 'outra mensagem que passa pela IA')
        assert failure.status_code == 502
        assert provider_secret not in failure.text
        text, samples = scrape(client)

    identity = {'provider': 'ollama', 'model': 'qwen2.5:3b'}
    assert total(samples, 'barber_ai_inference_total', **identity, outcome='success') == 1
    assert total(samples, 'barber_ai_inference_total', **identity, outcome='timeout') == 1
    assert total(samples, 'barber_ai_inference_duration_seconds_count', **identity) == 2
    assert total(samples, 'barber_ai_inference_duration_seconds_sum', **identity) > 0
    assert total(samples, 'barber_ai_tokens_total', **identity, direction='input') == 12
    assert total(samples, 'barber_ai_tokens_total', **identity, direction='output') == 34
    assert total(samples, 'barber_conversation_turns_total', outcome='provider_error') == 1
    assert total(samples, 'barber_conversation_turn_duration_seconds_count') == 2
    assert total(samples, 'barber_conversation_intents_total', intent='unknown', source='provider_guard') == 1
    assert total(samples, 'barber_api_requests_in_progress') == 0
    messages = [record.getMessage() for record in caplog.records if record.name == 'barber_ai.telemetry']
    assert any(json.loads(message).get('correlation_id') == failure.headers['x-request-id'] for message in messages)
    for secret in (provider_secret, customer_message, str(session), str(request_id)):
        assert secret not in text
        assert all(secret not in message for message in messages)


def test_booking_metrics_follow_committed_transactions(tmp_path, day, local_client):
    path = tmp_path / 'metrics.db'
    session, competing_session, duplicate_session, key = (uuid4() for _ in range(4))
    with local_client(create_app(path, 'demo')) as client:
        message = f'corte {day} 10h com Pedro'
        assert 'Confirmar' in send(client, session, message).json()['reply']
        assert 'Confirmar' in send(client, competing_session, message).json()['reply']
        with closing(connect(path)) as db, db:
            db.execute("""
                CREATE TRIGGER fail_receipt BEFORE INSERT ON chat_receipts
                BEGIN
                    SELECT RAISE(ABORT, 'synthetic write failure');
                END
            """)
        assert send(client, session, 'sim', key).status_code == 502
        assert client.get('/api/appointments').json()['appointments'] == []
        _, rolled_back = scrape(client)
        assert total(rolled_back, 'barber_booking_operations_total', operation='book', outcome='success') == 0
        assert total(rolled_back, 'barber_booking_operations_total', operation='book', outcome='storage_error') == 1
        assert total(rolled_back, 'barber_conversation_turns_total', outcome='storage_error') == 1
        with closing(connect(path)) as db, db:
            db.execute('DROP TRIGGER fail_receipt')

        first = send(client, session, 'sim', key)
        assert 'Agendamento confirmado' in first.json()['reply']
        assert send(client, session, 'sim', key).json() == first.json()
        assert 'indisponível' in send(client, competing_session, 'sim').json()['reply']
        assert 'Ainda não há' in send(client, session, 'sim').json()['reply']
        appointment, = client.get('/api/appointments').json()['appointments']
        assert 'Cancelar' in send(client, session, f"cancelar {appointment['id']}").json()['reply']
        assert 'Agendamento cancelado' in send(client, session, 'sim').json()['reply']

        assert 'Confirmar' in send(client, duplicate_session, message).json()['reply']
        BookingStore(path).book(str(duplicate_session), 'corte', day, 'Pedro', '10:00')
        assert 'indisponível' in send(client, duplicate_session, 'sim').json()['reply']
        _, samples = scrape(client)

    assert total(samples, 'barber_booking_operations_total', operation='book', outcome='success') == 1
    assert total(samples, 'barber_booking_operations_total', operation='book', outcome='duplicate') == 1
    assert total(samples, 'barber_booking_operations_total', operation='book', outcome='conflict') == 1
    assert total(samples, 'barber_booking_operations_total', operation='cancel', outcome='success') == 1
    assert total(samples, 'barber_booking_operation_duration_seconds_count', operation='book') == 4
    assert total(samples, 'barber_booking_confirmations_total', outcome='required') == 4
    assert total(samples, 'barber_booking_confirmations_total', outcome='success') == 2
    assert total(samples, 'barber_booking_confirmations_total', outcome='no_proposal') == 1
    assert total(samples, 'barber_conversation_state_transitions_total') >= 4


@pytest.mark.parametrize('outcome', ['connection_error', 'invalid_response', 'provider_error', 'configuration_error'])
def test_model_errors_are_distinct_from_business_validation(tmp_path, monkeypatch, outcome, local_client):
    request = Request('POST', 'http://127.0.0.1/v1/chat/completions')

    def create(**kwargs):
        if outcome == 'connection_error':
            raise APIConnectionError(request=request)
        if outcome == 'provider_error':
            raise RuntimeError('synthetic provider error')
        assert outcome == 'invalid_response'
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"actions":[{"kind":"invalid"}]}'))],
            usage=None,
        )

    class Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    monkeypatch.setattr('openai.OpenAI', Client)
    if outcome == 'configuration_error':
        monkeypatch.delenv('AI_MODEL', raising=False)
    else:
        monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')

    session = uuid4()
    with local_client(create_app(tmp_path / 'metrics.db', 'ollama')) as client:
        # An explicit confirmation with no proposal is a normal business response.
        business = send(client, session, 'sim')
        assert business.status_code == 200
        assert 'Ainda não há' in business.json()['reply']
        # Exercise provider failures with an indirect request that requires inference.
        failed = send(client, session, 'O que eu coloco no GPS pra chegar até aí?')
        if outcome == 'invalid_response':
            assert failed.status_code == 200
            assert 'explicar melhor' in failed.json()['reply']
        else:
            assert failed.status_code == 502
        _, samples = scrape(client)

    assert total(samples, 'barber_ai_inference_total', provider='ollama', outcome=outcome) == 1
    assert total(samples, 'barber_ai_inference_total', provider='ollama') == 1
    assert total(samples, 'barber_conversation_turns_total', outcome='success') == (
        2 if outcome == 'invalid_response' else 1
    )
    assert total(samples, 'barber_conversation_turns_total', outcome='provider_error') == (
        0 if outcome == 'invalid_response' else 1
    )
    assert total(samples, 'barber_booking_confirmations_total', outcome='no_proposal') == 1


def test_unhandled_exception_has_correlated_500_response(tmp_path, monkeypatch, caplog, local_client):
    sentinel = 'synthetic-unhandled-storage-error-43b5fe11'

    def fail(*args, **kwargs):
        raise RuntimeError(sentinel)

    monkeypatch.setattr(BookingStore, 'list', fail)
    caplog.set_level(logging.INFO, logger='barber_ai.telemetry')
    with local_client(create_app(tmp_path / 'metrics.db', 'demo'), raise_server_exceptions=False) as client:
        error = client.get('/api/appointments', headers={'x-request-id': 'client-controlled'})
        assert error.status_code == 500
        assert sentinel not in error.text
        correlation = error.headers['x-request-id']
        assert UUID(correlation).version == 4
        text, samples = scrape(client)

    assert total(samples, 'barber_api_requests_total', method='GET', route='/api/appointments', status='500') == 1
    assert not any(value in text for value in (sentinel, correlation, 'client-controlled'))
    messages = [record.getMessage() for record in caplog.records if record.name == 'barber_ai.telemetry']
    assert all(sentinel not in message for message in messages)
    assert any(
        item.get('correlation_id') == correlation and item.get('status') == '500'
        for item in map(json.loads, messages)
    )
