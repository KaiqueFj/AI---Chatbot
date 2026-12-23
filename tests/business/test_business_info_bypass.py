from datetime import datetime

import pytest

from app.agent import Agent
from app.booking.store import BookingStore
from app.ai.turn_plan import TurnPlan


@pytest.fixture
def agent(tmp_path, monkeypatch):
    clock = datetime(2026, 11, 26, 12)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    return Agent(BookingStore(tmp_path / 'info.db'), 'ollama')


@pytest.mark.parametrize('message', [
    'Vocês abrem no sábado?',
    'Qual é o horário de funcionamento?',
    'Quais serviços vocês oferecem?',
])
def test_explicit_business_information_bypasses_inference(agent, monkeypatch, message):
    action = {'kind': 'catalog'} if 'serviços' in message else {'kind': 'business_info', 'topic': 'hours'}
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda *args, **kwargs: TurnPlan(actions=[action]))
    reply = agent.reply('synthetic-customer', message, {})
    if 'sábado' in message:
        assert reply.startswith('Sim. Atendemos')
    elif 'serviços' in message:
        assert all(name in reply for name in ('Corte de cabelo', 'Barba', 'Cabelo e barba'))
    else:
        assert 'segunda a sábado, 09h às 20h' in reply


@pytest.mark.parametrize(('message', 'uses_provider'), [
    ('Vocês abrem no sábado? Quero marcar corte às 18h', False),
    ('Tem horário no sábado às 18h?', True),
])
def test_availability_and_grounded_mixed_requests(agent, monkeypatch, message, uses_provider):
    calls = []

    def classify(text, provider, **kwargs):
        calls.append((text, provider))
        actions = []
        if 'abrem' in text.lower():
            actions.append({'kind': 'business_info', 'topic': 'hours', 'day': '2026-11-28'})
        actions.append({'kind': 'availability', 'service': 'corte', 'professional': 'Pedro',
                        'day': '2026-11-28', 'time': '18:00'})
        return TurnPlan(actions=actions)

    monkeypatch.setattr('app.agent.parse_turn_plan', classify)
    state = {'service': 'corte', 'professional': 'Pedro'}
    reply = agent.reply('synthetic-customer', message, state)
    assert calls == [(message, 'ollama')]
    if 'Vocês abrem' in message:
        assert 'Sim. Atendemos' in reply
    assert 'Confirmar Corte de cabelo com Pedro' in reply
    assert '2026-11-28 às 18:00' in reply
    assert agent.store.list('synthetic-customer') == []


def test_indirect_service_request_still_uses_provider(agent, monkeypatch):
    calls = []

    def classify(text, provider, **kwargs):
        calls.append((text, provider))
        return TurnPlan(actions=[{'kind': 'book', 'service': 'barba', 'day': '2026-11-28',
                                  'time': '18:00', 'professional': 'Pedro'}])

    monkeypatch.setattr('app.agent.parse_turn_plan', classify)
    message = 'Quero aparar os pelos do rosto no sábado às 18h com Pedro'
    reply = agent.reply('synthetic-customer', message, {})
    assert calls == [(message, 'ollama')]
    assert 'Confirmar Barba com Pedro' in reply
    assert '2026-11-28 às 18:00' in reply
    assert agent.store.list('synthetic-customer') == []
