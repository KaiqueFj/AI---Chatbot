from datetime import datetime

import pytest
from pydantic import ValidationError

from app.agent import Agent
from app.booking.store import BookingStore
from app.business.catalog import AssistantVoice, Catalog, DEFAULT_CATALOG
from app.business.schedule import ScheduleSettings


def catalog_with_voice(**voice_values):
    data = DEFAULT_CATALOG.model_dump(mode='json')
    data['business_name'] = 'Barbearia Sintética'
    data['voice'] = voice_values
    return Catalog.model_validate(data)


def agent_with_voice(path, *, schedule=None, mode='demo', **voice_values):
    catalog = catalog_with_voice(**voice_values)
    store = BookingStore(path, catalog=catalog, schedule=schedule)
    return Agent(store, mode), store, catalog


@pytest.mark.parametrize('voice_values', [
    {'greeting': ''},
    {'fallback': 'x' * 241},
    {'ask_service': '   '},
    {'booking_proposal': 'custom text', 'unexpected': 'unsupported'},
    {'focused_information': 'true'},
])
def test_voice_rejects_empty_oversized_or_unknown_configuration(voice_values):
    with pytest.raises(ValidationError):
        AssistantVoice.model_validate(voice_values)


def test_voice_defaults_preserve_existing_catalog_behavior(tmp_path):
    legacy = Catalog.model_validate(DEFAULT_CATALOG.model_dump(mode='json'))
    assert legacy.voice == AssistantVoice()
    assert legacy.voice.focused_information is False

    store = BookingStore(tmp_path / 'legacy-voice.db', catalog=legacy)
    answer = Agent(store, 'demo').reply('synthetic-customer', 'Oi', {})
    assert answer.startswith('Olá! Posso consultar preços')
    assert 'Barbearia Sintética' not in answer


def test_configured_greeting_uses_voice_without_ollama(tmp_path, monkeypatch):
    agent, _, catalog = agent_with_voice(
        tmp_path / 'greeting.db', mode='ollama', greeting='  Oi, que bom ter você por aqui!  ',
    )
    assert catalog.voice.greeting == 'Oi, que bom ter você por aqui!'

    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'greeting'}]))
    assert agent.reply('synthetic-customer', 'Opa!', {}) == 'Oi, que bom ter você por aqui!'


def test_focused_price_and_hours_use_catalog_and_schedule_without_ollama(tmp_path, monkeypatch):
    schedule = ScheduleSettings(weekdays=(0, 1, 2, 3, 4), opens_at='07:00', closes_at='21:00')
    agent, _, catalog = agent_with_voice(
        tmp_path / 'focused-info.db', mode='ollama', schedule=schedule, focused_information=True,
    )

    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'clarify'}]))
    prices = agent.reply('synthetic-customer', 'Quanto custa Corte de cabelo?', {})
    hours = agent.reply('synthetic-customer', 'Qual o horário de funcionamento?', {})

    assert prices == 'Corte de cabelo: R$ 45 (30 min).'
    assert 'Barba:' not in prices and 'Cabelo e barba:' not in prices
    assert hours == 'Atendemos segunda a sexta, 07h às 21h.'
    assert catalog.services['corte'].price == 45


def test_custom_booking_copy_keeps_backend_quote_confirmation_and_persisted_result(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    agent, store, _ = agent_with_voice(
        tmp_path / 'booking-voice.db',
        booking_proposal='Posso reservar esse horário para você?',
        booking_success='Prontinho, seu horário está reservado!',
    )
    state = {}

    proposal = agent.reply(
        'synthetic-customer', 'Quero corte amanhã às 10h com Pedro', state,
    )
    assert proposal.startswith('Posso reservar esse horário para você?\n')
    assert 'Corte de cabelo com Pedro' in proposal
    assert 'R$ 45 (30 min)' in proposal
    assert proposal.endswith('Responda “sim” para confirmar.')
    assert store.list() == []

    result = agent.reply('synthetic-customer', 'sim', state)
    assert result.startswith('Prontinho, seu horário está reservado!')
    assert '#1' in result and 'Corte de cabelo com Pedro' in result
    assert 'R$ 45' in result
    appointment, = store.list('synthetic-customer')
    assert appointment['price'] == 45
    assert appointment['start_at'] == '2030-06-04T10:00:00'


def test_custom_cancellation_proposal_and_success_still_require_confirmation(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    agent, store, _ = agent_with_voice(
        tmp_path / 'cancellation-voice.db',
        cancellation_proposal='Quer cancelar este horário?',
        cancellation_success='Certo, removi o agendamento.',
    )
    appointment = store.book('synthetic-customer', 'corte', '2030-06-04', 'Pedro', '10:00')
    state = {}

    proposal = agent.reply('synthetic-customer', f"cancelar #{appointment['id']}", state)
    assert proposal.startswith('Quer cancelar este horário?\n')
    assert 'Corte de cabelo com Pedro' in proposal and 'R$ 45' in proposal
    assert proposal.endswith('Responda “sim” para confirmar.')
    assert store.list('synthetic-customer')[0]['status'] == 'confirmed'

    result = agent.reply('synthetic-customer', 'sim', state)
    assert result == 'Certo, removi o agendamento.'
    assert store.list('synthetic-customer')[0]['status'] == 'cancelled'


def test_custom_reschedule_proposal_and_success_still_preserve_atomic_booking(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    agent, store, _ = agent_with_voice(
        tmp_path / 'reschedule-voice.db',
        reschedule_proposal='Prefere confirmar a troca deste horário?',
        reschedule_success='Tudo certo, alterei seu horário!',
    )
    original = store.book('synthetic-customer', 'corte', '2030-06-04', 'Pedro', '10:00')
    state = {}

    prompt = agent.reply('synthetic-customer', f"reagendar #{original['id']}", state)
    assert 'Vamos alterar' in prompt
    proposal = agent.reply('synthetic-customer', 'quarta às 11h', state)
    assert proposal.startswith('Prefere confirmar a troca deste horário?\n')
    assert '#1 de 2030-06-04 às 10:00 com Pedro para 2030-06-05 às 11:00 com Pedro' in proposal
    assert proposal.endswith('Responda “sim” para confirmar.')
    assert store.list('synthetic-customer') == [original]

    result = agent.reply('synthetic-customer', 'sim', state)
    assert result.startswith('Tudo certo, alterei seu horário!')
    updated, = store.list('synthetic-customer')
    assert updated['id'] == original['id']
    assert updated['start_at'] == '2030-06-05T11:00:00'
    assert updated['status'] == 'confirmed'


def test_custom_fallback_collection_prompts_and_no_availability(tmp_path, monkeypatch):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    agent, _, _ = agent_with_voice(
        tmp_path / 'collection-voice.db',
        fallback='Posso ajudar com seu próximo horário?',
        ask_service='Qual serviço você gostaria de fazer?',
        ask_day='Para qual dia quer marcar?',
        ask_slot='Qual horário fica melhor pra você?',
        no_availability='Não temos vagas nesse dia; escolha outra data.',
    )

    assert agent.reply('synthetic-customer', 'uma pergunta fora do escopo', {}) == (
        'Posso ajudar com seu próximo horário?'
    )
    assert agent.reply('synthetic-customer', 'quero agendar', {}).startswith(
        'Qual serviço você gostaria de fazer?\nServiços:'
    )
    assert agent.reply('synthetic-customer', 'corte', {}).startswith('Para qual dia quer marcar?')
    choice = agent.reply('synthetic-customer', 'corte amanhã', {})
    assert '• 09:00 com Lucas' in choice
    assert choice.endswith('Qual horário fica melhor pra você?')
    assert agent.reply('synthetic-customer', 'corte 2030-06-09', {}) == (
        'Corte de cabelo em 2030-06-09. Não temos vagas nesse dia; escolha outra data.'
    )
