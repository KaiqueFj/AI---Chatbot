import re
from datetime import datetime
from time import perf_counter

import pytest

from app.agent import Agent
from app import agent
from app.booking.store import BookingStore
from app.business.catalog import load_catalog, normalize
from app.dialogue.conversation import ConversationStore
from app.ai.turn_plan import TurnPlan
from .support import (
    accept, acknowledge_proposal, encode, notification, signed, turn_counts,
)


@pytest.fixture
def conversation(tmp_path, monkeypatch):
    for module in ('app.agent', 'app.booking.store'):
        monkeypatch.setattr(f'{module}.now', lambda: datetime(2030, 6, 3, 8))
    catalog = load_catalog('examples/barbershop_voice/catalog.json')
    store = BookingStore(tmp_path / 'quality.db', catalog=catalog)
    return ConversationStore(store, Agent(store, 'demo', whatsapp_format=True))


def slot_times(reply):
    return re.findall(r'(?m)^- (\d{2}:\d{2}) com ', reply)


INTENT_CASES = [
    ('Opa, boa tarde! Tudo certo?', 'greeting'),
    ('boa tarde', 'greeting'),
    ('Oi, tudo bem?', 'greeting'),
    ('Quais serviços vocês fazem aí?', 'services'),
    ('O que vocês fazem?', 'services'),
    ('Me manda os serviços', 'services'),
    ('Quanto custa o corte?', 'price'),
    ('Quais são meus agendamentos?', 'list'),
    ('Tenho algum horário marcado?', 'list'),
]


def seed_past_and_future(conversation, monkeypatch, customer='intent-customer'):
    with monkeypatch.context() as past_time:
        past_time.setattr('app.booking.store.now', lambda: datetime(2030, 6, 2, 8))
        past_time.setattr('app.agent.now', lambda: datetime(2030, 6, 2, 8))
        past = conversation.store.book(customer, 'barba', '2030-06-03', 'Pedro', '10:00')
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 11))
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 11))
    future = conversation.store.book(customer, 'corte', '2030-06-04', 'Lucas', '10:00')
    return past, future


@pytest.mark.parametrize(('message', 'kind'), INTENT_CASES)
@pytest.mark.parametrize('has_appointments', [False, True])
def test_explicit_current_intent_is_deterministic_and_does_not_mutate_appointments(
    conversation, monkeypatch, message, kind, has_appointments,
):
    def unexpected_inference(*args):
        pytest.fail(f'{message!r} has a clear deterministic intent')

    monkeypatch.setattr(agent, 'parse_ai', unexpected_inference)
    past, future = seed_past_and_future(conversation, monkeypatch) if has_appointments else (None, None)
    before = conversation.store.list('intent-customer')

    reply = conversation.reply('intent-customer', message, None)

    assert conversation.store.list('intent-customer') == before
    if kind == 'greeting':
        assert 'Barbearia Ponto Certo' in reply
        assert 'agendamento' not in reply.lower()
    elif kind == 'services':
        assert all(name in reply for name in ('Corte de cabelo', 'Barba', 'Cabelo e barba'))
        assert 'agendamento' not in reply.lower()
    elif kind == 'price':
        assert 'Corte de cabelo custa R$ 45 e leva 30 min.' in reply
        assert 'agendamento' not in reply.lower()
    elif kind == 'list' and has_appointments:
        assert f'#{future["id"]}' in reply
        assert f'#{past["id"]}' not in reply
    else:
        assert 'agendamentos futuros confirmados' in reply


def test_provider_cannot_list_appointments_without_a_current_list_request(conversation, monkeypatch):
    monkeypatch.setattr(agent, 'parse_ai', lambda *_: {'intent': 'list'})
    _, future = seed_past_and_future(conversation, monkeypatch)

    reply = conversation.reply('intent-customer', 'Me ajuda com uma dúvida', None)

    assert 'Seus agendamentos' not in reply
    assert f'#{future["id"]}' not in reply
    normalized_reply = normalize(reply)
    assert 'qual servico' in normalized_reply or 'o que voce precisa' in normalized_reply
    assert len(conversation.store.list('intent-customer')) == 2


def test_catalog_question_during_booking_disarms_proposal_without_booking(conversation, monkeypatch):
    def unexpected_inference(*args):
        pytest.fail('Booking proposal and catalog question should both route deterministically')

    monkeypatch.setattr(agent, 'parse_ai', unexpected_inference)
    customer = 'active-booking'
    proposal = conversation.reply(customer, 'Quero corte amanhÃ£ Ã s 10h com Pedro', None)
    assert 'confirmar' in proposal.lower()
    with conversation.store.connect() as db:
        pending = ConversationStore.load(db, customer)
    assert pending.get('pending_book')
    assert conversation.store.list(customer) == []

    services = conversation.reply(customer, 'Quais servicos voces fazem ai?', None)
    with conversation.store.connect() as db:
        after = ConversationStore.load(db, customer)

    assert all(name in services for name in ('Corte de cabelo', 'Barba', 'Cabelo e barba'))
    assert 'pending_book' not in after
    assert conversation.store.list(customer) == []
    confirmed = conversation.reply(customer, 'sim', None)
    assert 'ainda nao ha' in normalize(confirmed)
    assert conversation.store.list(customer) == []


@pytest.mark.parametrize('has_appointments', [False, True])
def test_local_ollama_intent_routing_keeps_clear_requests_deterministic(
    conversation, pytestconfig, monkeypatch, has_appointments,
):
    if not pytestconfig.getoption('--live-ollama'):
        pytest.skip('Pass --live-ollama to exercise the local WhatsApp model')
    monkeypatch.setenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1')
    monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')
    calls = []
    original = agent.parse_turn_plan

    def trace(message, mode, **context):
        calls.append(message)
        return original(message, mode, **context)

    monkeypatch.setattr(agent, 'parse_turn_plan', trace)
    conversation.agent.mode = 'ollama'
    customer = 'ollama-intent-existing' if has_appointments else 'ollama-intent-fresh'
    past, future = seed_past_and_future(conversation, monkeypatch, customer) if has_appointments else (None, None)
    before = conversation.store.list(customer)
    for message, kind in INTENT_CASES:
        previous_calls = len(calls)
        reply = conversation.reply(customer, message, None)
        if kind == 'greeting':
            assert 'Barbearia Ponto Certo' in reply
            assert 'agendamento' not in reply.lower()
        elif kind == 'services':
            assert all(name in reply for name in ('Corte de cabelo', 'Barba', 'Cabelo e barba'))
        elif kind == 'price':
            assert 'Corte de cabelo custa R$ 45 e leva 30 min.' in reply
        elif kind == 'list' and has_appointments:
            assert f'#{future["id"]}' in reply and f'#{past["id"]}' not in reply
        elif kind == 'list':
            assert 'agendamentos futuros confirmados' in reply
        assert len(calls) - previous_calls == (0 if kind == 'greeting' else 1)
    assert conversation.store.list(customer) == before

    unclear = conversation.reply(customer, 'Me ajuda com uma duvida', None)
    assert 'seus agendamentos' not in unclear.lower()
    if future is not None:
        assert f'#{future["id"]}' not in unclear
    assert len(calls) == sum(kind != 'greeting' for _, kind in INTENT_CASES) + 1


def test_answers_both_questions_with_validated_facts(conversation):
    reply = conversation.reply('test', 'Quanto custa o corte? Vocês abrem no domingo?', None)

    assert 'Corte de cabelo custa R$ 45 e leva 30 min.' in reply
    assert 'Estamos fechados no domingo.' in reply
    assert 'Endereço fictício' not in reply
    assert conversation.store.list() == []


def test_duration_prices_and_opening_hours_remain_distinct(conversation):
    reply = conversation.reply('test', 'Quanto tempo demora a barba? Qnt custa o corte? Que horas abre no sábado?',
                               None)
    assert 'Barba leva 30 min.' in reply
    assert 'Corte de cabelo custa R$ 45 e leva 30 min.' in reply
    assert 'Abrimos no sábado. Atendemos' in reply


def test_default_profile_answers_a_standalone_whatsapp_fact(tmp_path):
    store = BookingStore(tmp_path / 'default-facts.db')
    conversation = ConversationStore(store, Agent(store, 'demo', whatsapp_format=True))
    assert conversation.reply('test', 'Quanto custa o corte?', None) == (
        'Corte de cabelo custa R$ 45 e leva 30 min.'
    )
    assert conversation.reply('test', 'Quanto tempo demora a barba?', None) == 'Barba leva 30 min.'
    assert conversation.reply('test', 'Quais profissionais atendem?', None) == 'Nossa equipe tem Lucas e Pedro.'
    assert store.list() == []


def test_strict_after_and_day_survive_service_clarification(conversation):
    reply = conversation.reply('test', 'opa, tem horário amanhã dps das 9h?', None)
    assert 'Qual serviço' in reply
    reply = conversation.reply('test', 'queria dar um trato no cabelo', None)

    assert 'terça-feira, 04/06' in reply
    assert slot_times(reply) and all(slot > '09:00' for slot in slot_times(reply))
    assert conversation.store.list() == []


@pytest.mark.parametrize('first_action', [
    {'kind': 'availability', 'after': '2030-06-04'},
    {'kind': 'clarify'},
    {'kind': 'business_info', 'topic': 'hours'},
    {'kind': 'availability', 'service': 'corte'},
])
def test_planner_recovery_preserves_explicit_availability_window(conversation, monkeypatch, first_action):
    question = 'opa, tem horário amanhã dps das 9h?'
    plans = {
        question: first_action,
        'queria aparar os pelos do rosto': {'kind': 'clarify'},
        'a primeira opção': {'kind': 'availability', 'follow_up': 'ordinal', 'ordinal': 1},
    }
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda message, *_args, **_context: (
        TurnPlan.model_validate({'actions': [plans[message]]})
    ))
    conversation.agent.mode = 'ollama'
    customer = 'fictional-availability'
    reply = conversation.reply(customer, question, 'availability')
    assert 'Qual serviço' in reply
    with conversation.store.connect() as db:
        draft = ConversationStore.load(db, customer)
    assert draft['day'] == '2030-06-04' and draft['after'] == '09:00'
    assert draft['after_exclusive'] is True and 'pending_book' not in draft

    reply = conversation.reply(customer, 'queria aparar os pelos do rosto', 'service')
    assert 'Barba' in reply and 'terça-feira, 04/06' in reply
    assert slot_times(reply) and all(slot > '09:00' for slot in slot_times(reply))
    proposed = conversation.process_turn(customer, 'a primeira opção', 'proposal', confirmation_guard=lambda *_: False)
    assert '09:30' in proposed.text and 'sim' in proposed.text
    assert conversation.store.list() == []

    guard = lambda db, request: request == 'proposal'
    confirmed = conversation.process_turn(customer, 'sim', 'confirmation', confirmation_guard=guard)
    appointment, = conversation.store.list()
    assert appointment['service'] == 'barba' and appointment['start_at'] == '2030-06-04T09:30:00'
    replay = conversation.process_turn(customer, 'sim', 'confirmation', confirmation_guard=guard)
    assert replay.replayed and replay.text == confirmed.text and conversation.store.list() == [appointment]


def test_opening_hours_question_does_not_create_availability_draft(conversation, monkeypatch):
    plan = TurnPlan(actions=[{'kind': 'business_info', 'topic': 'hours'}])
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *_args, **_context: plan)
    conversation.agent.mode = 'ollama'
    reply = conversation.reply('test', 'Tem horário de funcionamento amanhã depois das 9h?', None)
    assert 'Atendemos' in reply and 'Qual serviço' not in reply
    with conversation.store.connect() as db:
        assert ConversationStore.load(db, 'test') == {}


@pytest.mark.parametrize('answer', ['Não quero barba', 'Quanto custa a barba?'])
def test_service_mention_after_availability_clarification_is_not_a_choice(conversation, monkeypatch, answer):
    assert 'Qual serviço' in conversation.reply('test', 'Tem horário amanhã depois das 9h?', None)
    plan = TurnPlan(actions=[{'kind': 'clarify'}])
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *_args, **_context: plan)
    conversation.agent.mode = 'ollama'
    assert not slot_times(conversation.reply('test', answer, None))
    assert conversation.store.list() == []


@pytest.mark.parametrize(('preference', 'expected'), [
    ('depois das 14h e antes das 15h', ['14:30']),
    ('a partir das 14h até as 15h', ['14:00', '14:30', '15:00']),
    ('entre 10h e 11h, menos às 10h30', ['10:00', '11:00']),
])
def test_time_bounds_and_exclusions_apply_to_available_slot_starts(conversation, preference, expected):
    message = f'Quero corte amanhã com Pedro {preference}'
    reply = conversation.reply('test', message, None)
    assert slot_times(reply) == expected
    assert conversation.store.list() == []


def test_mixed_business_and_booking_clauses_share_only_validated_context(conversation, monkeypatch):
    from app.ai.turn_plan import TurnPlan
    def plan(message, mode, **kwargs):
        if message.startswith('qnt custa'):
            return TurnPlan(actions=[
                {'kind': 'prices', 'service': 'corte'},
                {'kind': 'business_info', 'topic': 'hours', 'day': '2030-06-08'},
                {'kind': 'availability', 'service': 'corte', 'day': '2030-06-08', 'after': '10:00',
                 'before': '11:00', 'before_inclusive': True, 'professional': 'Pedro'},
            ])
        return TurnPlan(actions=[{'kind': 'availability', 'follow_up': 'ordinal', 'ordinal': 2}])

    monkeypatch.setattr('app.agent.parse_turn_plan', plan)
    conversation.agent.mode = 'ollama'
    reply = conversation.reply(
        'test', 'qnt custa o corte e vcs abrem no sábado? Tem vaga entre 10h e 11h com Pedro?', None,
    )
    assert 'Corte de cabelo custa R$ 45 e leva 30 min.' in reply
    assert 'Abrimos no sábado. Atendemos' in reply
    assert 'sábado, 08/06' in reply and slot_times(reply) == ['10:00', '10:30', '11:00']
    selected = conversation.reply('test', 'O segundo horário', None)
    assert '10:30' in selected and 'Pedro' in selected and 'sim' in selected
    assert conversation.store.list() == []


def test_second_boundary_preserves_first_preference_and_date(conversation):
    assert 'Qual serviço' in conversation.reply('test', 'Tem vaga amanhã depois das 9h?', None)
    answer = conversation.reply('test', 'Corte com Pedro até as 10h30', None)
    assert 'terça-feira, 04/06' in answer
    assert slot_times(answer) == ['09:30', '10:00', '10:30']
    assert conversation.store.list() == []


def test_inverted_and_ambiguous_times_ask_without_creating_a_proposal(conversation):
    reply = conversation.reply('test', 'Quero corte amanhã entre 15h e 10h com Pedro', None)
    assert 'intervalo' in reply and 'sim' not in reply
    reply = conversation.reply('test', 'entre nove e onze', None)
    assert '24 horas' in reply and not slot_times(reply)
    assert conversation.store.list() == []


def test_combined_question_cannot_turn_embedded_yes_into_confirmation(conversation):
    conversation.reply('test', 'Quero corte amanhã às 10h com Pedro', None)
    reply = conversation.reply('test', 'sim. Quanto custa o corte?', None)
    assert 'R$ 45' in reply and conversation.store.list() == []
    assert 'Ainda não há' in conversation.reply('test', 'sim', None)


def test_default_whatsapp_fallback_does_not_repeat_greeting(tmp_path):
    store = BookingStore(tmp_path / 'greeting.db')
    conversation = ConversationStore(store, Agent(store, 'demo', whatsapp_format=True))
    first = conversation.reply('test', 'blablabla', 'first')
    second = conversation.reply('test', 'blablabla', 'second')
    assert first.count('Olá!') == 1
    assert 'Olá!' not in second
    assert 'Posso consultar preços' in second


def test_whatsapp_confirmation_before_proposal_delivery_cannot_book(channel):
    webhook = channel()
    accept(webhook, 'wamid.premature-request', 'Quero corte amanhã às 10h com Pedro')
    accept(webhook, 'wamid.premature-yes', 'sim')

    assert webhook.inbox.process_one() == 'completed'
    assert webhook.inbox.process_one() == 'completed'
    assert turn_counts(webhook) == (0, 2, 2)


def mark_delivered(webhook, provider_id, provider_at):
    notification_body = notification()
    notification_body['entry'][0]['changes'][0]['value']['statuses'] = [{
        'id': provider_id, 'status': 'delivered', 'timestamp': str(provider_at),
    }]
    body = encode(notification_body)
    assert webhook.receive(body, signed(body)).delivery_states == ('delivered',)


def test_confirmation_needs_current_proposal_and_unambiguous_evidence(channel):
    webhook = channel()
    accept(webhook, 'wamid.old-request', 'Quero corte amanhã às 10h com Pedro')
    assert webhook.inbox.process_one() == 'completed'
    old = acknowledge_proposal(webhook, 'wamid.old-proposal')
    accept(webhook, 'wamid.new-request', 'Quero corte amanhã às 11h com Lucas')
    assert webhook.inbox.process_one() == 'completed'
    new = acknowledge_proposal(webhook, 'wamid.new-proposal')
    delivered_at = int(webhook.inbox.clock()) - 2
    mark_delivered(webhook, new, delivered_at)
    for event_id, message, metadata in (
        ('old', 'sim', {'reply_to': old}),
        ('ambiguous', 'ok', {'reply_to': new}),
        ('before', 'sim', {'timestamp': delivered_at - 1}),
        ('same', 'sim', {'timestamp': delivered_at}),
        ('unverified', 'sim', {}),
    ):
        accept(webhook, 'wamid.confirm-' + event_id, message, **metadata)
        assert webhook.inbox.process_one() == 'completed'
        assert webhook.inbox.store.list() == []

    accept(webhook, 'wamid.delivered-yes', 'sim', timestamp=delivered_at + 1)
    assert webhook.inbox.process_one() == 'completed'
    assert accept(webhook, 'wamid.delivered-yes', 'sim', timestamp=delivered_at + 1).duplicates == 1
    appointment, = webhook.inbox.store.list()
    assert (appointment['professional'], appointment['start_at']) == ('Lucas', '2030-06-04T11:00:00')


def test_local_ollama_portuguese_quality(conversation, pytestconfig, monkeypatch, record_property):
    if not pytestconfig.getoption('--live-ollama'):
        pytest.skip('Pass --live-ollama to exercise the local WhatsApp model')
    monkeypatch.setenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1')
    monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')
    conversation.agent.mode = 'ollama'
    calls = []
    interpret = agent.parse_turn_plan

    def trace(message, mode, **context):
        started = perf_counter()
        try:
            return interpret(message, mode, **context)
        finally:
            calls.append(perf_counter() - started)

    monkeypatch.setattr(agent, 'parse_turn_plan', trace)
    reply = conversation.reply('info', 'Quanto custa o corte? Vocês abrem no domingo?', None)
    assert 'Corte de cabelo custa R$ 45 e leva 30 min.' in reply
    assert 'Estamos fechados no domingo.' in reply
    assert len(calls) == 1
    assert 'Qual serviço' in conversation.reply('schedule', 'opa, tem horário amanhã dps das 9h?', None)
    assert len(calls) == 2

    slots = conversation.reply('schedule', 'queria aparar os pelos do rosto', None)
    assert 'terça-feira, 04/06' in slots
    assert len(calls) == 3 and slot_times(slots) and all(time > '09:00' for time in slot_times(slots))
    guard = lambda db, request: request == 'proposal'
    proposed = conversation.process_turn('schedule', 'o primeiro horário', 'proposal', confirmation_guard=guard)
    assert 'Barba' in proposed.text and 'sim' in proposed.text and conversation.store.list() == []
    assert len(calls) == 4
    confirmed = conversation.process_turn('schedule', 'sim', 'confirmation', confirmation_guard=guard)
    appointment, = conversation.store.list()
    assert appointment['service'] == 'barba'
    assert appointment['start_at'] == f'2030-06-04T{slot_times(slots)[0]}:00'
    replay = conversation.process_turn('schedule', 'sim', 'confirmation', confirmation_guard=guard)
    assert replay.replayed and replay.text == confirmed.text and conversation.store.list() == [appointment]
    assert len(calls) == 4
    record_property('local_ollama_inference_mean_ms', round(sum(calls) * 1000 / len(calls)))
