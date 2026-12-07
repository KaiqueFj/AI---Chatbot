import re
from datetime import datetime
from time import perf_counter

import pytest

from app.agent import Agent
from app import agent
from app.booking import BookingStore
from app.catalog import load_catalog
from app.conversation import ConversationStore
from test_whatsapp_inbox import accept, channel, turn_counts
from test_whatsapp_webhook import acknowledge_proposal, encode, notification, signed


@pytest.fixture
def conversation(tmp_path, monkeypatch):
    for module in ('app.agent', 'app.booking'):
        monkeypatch.setattr(f'{module}.now', lambda: datetime(2030, 6, 3, 8))
    catalog = load_catalog('examples/barbershop_voice/catalog.json')
    store = BookingStore(tmp_path / 'quality.db', catalog=catalog)
    return ConversationStore(store, Agent(store, 'demo', whatsapp_format=True))


def slot_times(reply):
    return re.findall(r'(?m)^- (\d{2}:\d{2}) com ', reply)


def test_answers_both_questions_with_validated_facts(conversation):
    reply = conversation.reply('test', 'Quanto custa o corte? Vocês abrem no domingo?', None)

    assert 'R$ 45' in reply and 'fechados' in reply
    assert 'Endereço fictício' not in reply
    assert conversation.store.list() == []


def test_duration_prices_and_opening_hours_remain_distinct(conversation):
    reply = conversation.reply('test', 'Quanto tempo demora a barba? Qnt custa o corte? Que horas abre no sábado?',
                               None)
    assert 'Barba: 30 min' in reply
    assert 'Corte de cabelo: R$ 45' in reply
    assert 'Sim. Atendemos' in reply


def test_strict_after_and_day_survive_service_clarification(conversation):
    reply = conversation.reply('test', 'opa, tem horário amanhã dps das 9h?', None)
    assert 'Qual serviço' in reply
    reply = conversation.reply('test', 'queria dar um trato no cabelo', None)

    assert 'terça-feira, 04/06' in reply
    assert slot_times(reply) and all(slot > '09:00' for slot in slot_times(reply))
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
    def unexpected_inference(*args):
        pytest.fail('Structured questions use the validated catalog and schedule')

    monkeypatch.setattr('app.agent.parse_ai', unexpected_inference)
    conversation.agent.mode = 'ollama'
    reply = conversation.reply(
        'test', 'qnt custa o corte e vcs abrem no sábado? Tem vaga entre 10h e 11h com Pedro?', None,
    )
    assert 'Corte de cabelo: R$ 45' in reply and 'Sim. Atendemos' in reply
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
    interpret = agent.parse_ai

    def trace(message, mode):
        started = perf_counter()
        result = interpret(message, mode)
        calls.append(perf_counter() - started)
        return result

    monkeypatch.setattr(agent, 'parse_ai', trace)
    reply = conversation.reply('info', 'Quanto custa o corte? Vocês abrem no domingo?', None)
    assert 'R$ 45' in reply and 'fechados' in reply
    assert 'Qual serviço' in conversation.reply('schedule', 'opa, tem horário amanhã dps das 9h?', None)
    assert calls == []

    slots = conversation.reply('schedule', 'queria aparar os pelos do rosto', None)
    assert 'terça-feira, 04/06' in slots
    assert len(calls) == 1 and slot_times(slots) and all(time > '09:00' for time in slot_times(slots))
    proposed = conversation.reply('schedule', 'o primeiro horário', None)
    assert 'Barba' in proposed and 'sim' in proposed and conversation.store.list() == []
    assert len(calls) == 1
    record_property('local_ollama_inference_ms', round(calls[0] * 1000))
