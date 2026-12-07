from datetime import datetime

import pytest

from app.agent import Agent, info
from app.booking import BookingStore


@pytest.fixture
def agent(tmp_path, monkeypatch):
    clock = datetime(2026, 11, 26, 12)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    monkeypatch.setattr('app.booking.now', lambda: clock)
    return Agent(BookingStore(tmp_path / 'info.db'), 'ollama')


@pytest.mark.parametrize('message', [
    'Vocês abrem no sábado?',
    'Qual é o horário de funcionamento?',
    'Quais serviços vocês oferecem?',
])
def test_explicit_business_information_bypasses_inference(agent, monkeypatch, message):
    def unexpected_provider_call(*args):
        pytest.fail('Explicit business information should use the local catalog')

    monkeypatch.setattr('app.agent.parse_ai', unexpected_provider_call)
    assert agent.reply('synthetic-customer', message, {}) == info()


@pytest.mark.parametrize(('message', 'uses_provider'), [
    ('Vocês abrem no sábado? Quero marcar corte às 18h', False),
    ('Tem horário no sábado às 18h?', True),
])
def test_availability_and_grounded_mixed_requests(agent, monkeypatch, message, uses_provider):
    calls = []

    def classify(text, provider):
        calls.append((text, provider))
        return {'intent': 'book'}

    monkeypatch.setattr('app.agent.parse_ai', classify)
    state = {'service': 'corte', 'professional': 'Pedro'}
    reply = agent.reply('synthetic-customer', message, state)
    assert calls == ([(message, 'ollama')] if uses_provider else [])
    if not uses_provider:
        assert 'Sim. Atendemos' in reply
    assert 'Confirmar Corte de cabelo com Pedro' in reply
    assert '2026-11-28 às 18:00' in reply
    assert agent.store.list('synthetic-customer') == []


def test_indirect_service_request_still_uses_provider(agent, monkeypatch):
    calls = []

    def classify(text, provider):
        calls.append((text, provider))
        return {'intent': 'book', 'service': 'barba'}

    monkeypatch.setattr('app.agent.parse_ai', classify)
    message = 'Quero aparar os pelos do rosto no sábado às 18h com Pedro'
    reply = agent.reply('synthetic-customer', message, {})
    assert calls == [(message, 'ollama')]
    assert 'Confirmar Barba com Pedro' in reply
    assert '2026-11-28 às 18:00' in reply
    assert agent.store.list('synthetic-customer') == []
