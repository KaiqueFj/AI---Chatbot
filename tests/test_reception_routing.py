"""Focused regressions for information routing, boundaries and strict output recovery."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from openai.resources.chat.completions import Completions
from pydantic import ValidationError

from app.agent import Agent, parse_turn_plan
from app.booking import BookingStore
from app.catalog import Catalog, DEFAULT_CATALOG, load_catalog
from app.turn_plan import TurnPlan


@pytest.mark.parametrize('mode', ['demo', 'ollama'])
@pytest.mark.parametrize('whatsapp', [False, True])
def test_location_is_a_single_fact_in_both_channels(tmp_path, monkeypatch, mode, whatsapp):
    catalog = load_catalog('examples/martial_arts_gym/catalog.json')
    monkeypatch.setattr('app.agent.parse_turn_plan', lambda *_a, **_k: pytest.fail('unexpected inference'))
    store = BookingStore(tmp_path / 'gym.db', catalog=catalog)
    agent = Agent(store, mode, whatsapp_format=whatsapp)
    for message in ('Onde vocês estão localizados?', 'Qual o endereço de vocês?', 'Como posso chegar até vocês?',
                    'Oi! Pode me passar a localização daí, pfv?', 'Onde vcs ficam?', 'Qual o enderço da loja?',
                    'Onde fica a barbearia?'):
        assert agent.reply('fictional', message, {}) == f'Nosso endereço é {catalog.address}.'
    assert store.list() == []


def test_variants_are_unique_and_scoped_to_the_catalog():
    catalog = Catalog.model_validate({**DEFAULT_CATALOG.model_dump(), 'faqs': [
        {'questions': ['Aceita Pix?'], 'answer': 'A'},
        {'questions': ['Vocês aceitam Pix?'], 'answer': 'B'},
    ]})
    assert catalog.faq_answer('Aceita pix?') == 'A'
    assert catalog.faq_answer('Aceitam Pix?') is None
    other = catalog.model_copy(update={'faqs': catalog.faqs[1:]})
    assert other.faq_answer('Boa noite, vcs aceitam Pix?') == 'B'
    assert other.faq_answer('Não aceitam Pix?') is None
    assert other.faq_answer('Vocês aceitam Pix e fazem entrega?') is None


def test_hours_follow_up_does_not_change_a_booking(tmp_path, monkeypatch):
    agent = Agent(BookingStore(tmp_path / 'hours.db'), 'ollama', whatsapp_format=True)
    monkeypatch.setattr('app.agent.parse_turn_plan', lambda *a, **k: TurnPlan(actions=[{'kind': 'clarify'}]))
    state = {'service': 'barba', 'day': '2030-06-04'}
    agent.reply('fictional', 'Que horas vocês fecham?', state)
    assert state == {'service': 'barba', 'day': '2030-06-04'}
    assert agent.interpret('E no domingo?', state=state).get('topic') != 'hours'


def test_relative_hours_and_compound_location(tmp_path, monkeypatch):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 9, 19))
    agent = Agent(BookingStore(tmp_path / 'hours.db'), 'ollama', whatsapp_format=True)
    assert agent.interpret('E amanhã vocês abrem?') == {'intent': 'info', 'topic': 'hours', 'weekday': 0}
    assert agent.interpret('Hoje fecham?')['weekday'] == 6
    assert agent._direct_fact('Fica perto do centro e quero agendar') is None
    assert agent._direct_fact('Onde ficam e quais os preços?') is None


def test_local_schema_disallows_weekday_for_address():
    variants = TurnPlan.provider_schema()['properties']['actions']['items']['anyOf']
    address, = [v for v in variants if 'address' in v['properties'].get('topic', {}).get('enum', [])]
    assert set(address['properties']) == {'kind', 'topic'}
    assert not address['additionalProperties']


def test_unrelated_price_and_hours_cannot_answer_an_ungrounded_question(tmp_path, monkeypatch):
    agent = Agent(BookingStore(tmp_path / 'unrelated.db'), 'ollama', whatsapp_format=True)
    unrelated = TurnPlan(actions=[
        {'kind': 'prices', 'service': 'corte'},
        {'kind': 'business_info', 'topic': 'hours', 'weekday': 6},
    ])
    monkeypatch.setattr('app.agent.parse_turn_plan', lambda *args, **kwargs: unrelated)
    assert agent.interpret('Vai chover por aí?')['intent'] == 'unknown'
    assert agent.store.list() == []


def test_recover_only_single_grounded_address(monkeypatch):
    monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')
    address = {'kind': 'business_info', 'topic': 'address', 'weekday': 1}
    question = 'Em que rua vocês ficam?'
    raw = json.dumps({'actions': [address]})

    def respond(*args, **kwargs):
        assert 'Exemplos' not in kwargs['messages'][0]['content']
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw))])

    monkeypatch.setattr(Completions, 'create', respond)
    with pytest.raises(ValidationError):
        TurnPlan.model_validate_json(raw)
    assert parse_turn_plan(question, 'ollama').model_dump(exclude_none=True) == {
        'actions': [{'kind': 'business_info', 'topic': 'address'}],
    }
    with pytest.raises(ValidationError):
        parse_turn_plan('Onde fica e quanto custa?', 'ollama')
    for actions in ([address, {'kind': 'book'}], [{**address, 'weekday': True}],
                    [{**address, 'appointment_id': 1}], [{'kind': 'cancel', 'weekday': 1}]):
        raw = json.dumps({'actions': actions})
        with pytest.raises(ValidationError):
            parse_turn_plan(question, 'ollama')
    raw = '{'
    with pytest.raises(ValidationError):
        parse_turn_plan(question, 'ollama')
