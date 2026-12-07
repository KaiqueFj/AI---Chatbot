from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openai.resources.chat.completions import Completions

from app import agent, booking
from app.booking import BookingStore
from app.main import create_app

MODEL = 'qwen2.5:3b'
BASE_URL = 'http://127.0.0.1:11434/v1'


@pytest.fixture
def live_environment(pytestconfig, monkeypatch, tmp_path):
    if not pytestconfig.getoption('--live-ollama'):
        pytest.skip('Pass --live-ollama to exercise the local model')

    monkeypatch.setenv('AI_MODEL', MODEL)
    monkeypatch.setenv('OLLAMA_BASE_URL', BASE_URL)
    monkeypatch.setenv('NO_PROXY', '127.0.0.1')

    # Use a Monday morning so the availability scenario works any day of the week.
    def monday():
        return datetime(2026, 11, 23, 9)

    monkeypatch.setattr(agent, 'now', monday)
    monkeypatch.setattr(booking, 'now', monday)

    calls = []
    original = Completions.create

    def trace(completions, *args, **kwargs):
        response = original(completions, *args, **kwargs)
        calls.append((str(completions._client.base_url).rstrip('/'), response.model))
        return response

    monkeypatch.setattr(Completions, 'create', trace)
    path = tmp_path / 'live.db'
    store = BookingStore(path)
    return path, store, calls


def live_sender(client, session_id, calls):
    def send(message, expected, *, provider=True, request_id=None):
        call_count = len(calls)
        response = client.post('/api/chat', json={
            'session_id': session_id, 'message': message, 'request_id': request_id or str(uuid4()),
        })
        assert response.status_code == 200, (message, response.text)
        assert response.json()['mode'] == 'ollama'
        assert expected in response.json()['reply'], (message, response.json()['reply'])
        assert calls[call_count:] == ([(BASE_URL, MODEL)] if provider else [])
        return response.json()['reply']

    return send


def test_live_ollama_portuguese_booking_and_cancellation(live_environment):
    path, store, calls = live_environment
    session_id = str(uuid4())
    with TestClient(create_app(path, 'ollama')) as client:
        send = live_sender(client, session_id, calls)

        send('qnt fica corte?', 'Corte de cabelo: R$ 45', provider=False)
        send('opa, tem horário amanhã dps das 18h?', 'Qual serviço deseja', provider=False)
        request_id = str(uuid4())
        original_reply = send('queria aparar os pelos do rosto', '18:30 com Pedro', request_id=request_id)
        assert send(
            'queria aparar os pelos do rosto', '18:30 com Pedro', provider=False, request_id=request_id,
        ) == original_reply
        send('na vdd quero sexta', '18:30 com Pedro', provider=False)
        send('o primeiro horário tá bom', 'Confirmar Barba com Lucas no dia 2026-11-27 às 18:30', provider=False)
        alternatives = send('esse horário não vai dar', '19:00 com Lucas', provider=False)
        assert '18:30 com Lucas' not in alternatives
        send('sim', 'Ainda não há', provider=False)
        assert store.list() == []
        send('sete e meia da noite com Pedro', 'Confirmar Barba com Pedro no dia 2026-11-27 às 19:30')
        assert store.list() == []
        send('sim', 'Agendamento confirmado', provider=False)
        send('sim', 'Ainda não há', provider=False)
        appointment, = store.list()
        assert appointment['service'] == 'barba'
        assert appointment['professional'] == 'Pedro'
        assert appointment['start_at'] == '2026-11-27T19:30:00'
        assert appointment['status'] == 'confirmed'
        send(f"cancela meu horário #{appointment['id']}", 'Responda “sim”')
        assert store.list()[0]['status'] == 'confirmed'
        send('sim', 'Agendamento cancelado', provider=False)

    cancelled, = BookingStore(path).list()
    assert cancelled['id'] == appointment['id']
    assert cancelled['status'] == 'cancelled'


def test_live_ollama_natural_follow_ups_reuse_only_the_previous_barber(live_environment, monkeypatch):
    path, store, calls = live_environment
    session_id = str(uuid4())
    with monkeypatch.context() as past_clock:
        past_clock.setattr(booking, 'now', lambda: datetime(2026, 11, 20, 9))
        previous = store.book(session_id, 'combo', '2026-11-21', 'Pedro', '10:00')

    with TestClient(create_app(path, 'ollama')) as client:
        send = live_sender(client, session_id, calls)
        send('tem horário hj?', 'Qual serviço deseja', provider=False)
        send('queria dar um trato no cabelo', '09:30 com Lucas', provider=False)
        send('pode ser o primeiro horário', 'Confirmar Corte de cabelo com Lucas no dia 2026-11-23 às 09:30', provider=False)
        send('na verdade prefiro sexta', '09:00 com Lucas', provider=False)
        send('sim', 'Ainda não há', provider=False)
        assert store.list(session_id) == [previous]
        send('sete e meia da noite com Pedro', 'Confirmar Corte de cabelo com Pedro no dia 2026-11-27 às 19:30')
        send('tem algo mais cedo?', '09:00 com Pedro', provider=False)
        send('qualquer barbeiro serve', '09:00 com Lucas', provider=False)
        beard_options = send('esquece, quero só a barba', '09:00 com Lucas', provider=False)
        assert 'Responda “sim”' not in beard_options
        assert store.list(session_id) == [previous]
        send(
            'pode ser o primeiro horário', 'Confirmar Barba com Lucas no dia 2026-11-27 às 09:00', provider=False,
        )
        send(
            'pode ser com o mesmo da última vez?',
            'Confirmar Barba com Pedro no dia 2026-11-27 às 09:00',
            provider=False,
        )
        assert store.list(session_id) == [previous]
        send('sim', 'Agendamento confirmado', provider=False)

    past, scheduled = store.list(session_id)
    assert past == previous
    assert (scheduled['service'], scheduled['professional'], scheduled['start_at'], scheduled['status']) == (
        'barba', 'Pedro', '2026-11-27T09:00:00', 'confirmed',
    )
