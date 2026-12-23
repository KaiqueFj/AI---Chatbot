import json
import subprocess
import sys

import pytest
from pydantic import ValidationError

from app.agent import Agent
from app.booking.store import BookingStore
from app.business.catalog import Catalog, DEFAULT_CATALOG, load_catalog
from app.business.schedule import load_schedule


GYM_CATALOG = 'examples/martial_arts_gym/catalog.json'
GYM_SCHEDULE = 'examples/martial_arts_gym/schedule.json'
GYM_MESSAGES = 'examples/martial_arts_gym/messages.jsonl'


def test_gym_cli_answers_with_its_own_business_hours_and_faqs():
    result = subprocess.run(
        [
            sys.executable,
            '-m',
            'scripts.simulations.whatsapp_simulator',
            '--catalog',
            GYM_CATALOG,
            '--schedule',
            GYM_SCHEDULE,
            '--input',
            GYM_MESSAGES,
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    records = [json.loads(line) for line in result.stdout.splitlines()]
    assert [item['message_id'] for item in records] == ['gym-1', 'gym-2', 'gym-3', 'gym-4']
    assert 'Academia Horizonte' in records[0]['reply']
    assert 'Segunda a sexta, 07h às 21h' in records[0]['reply']
    assert 'R$ 120' in records[1]['reply']
    assert 'Muay Thai' in records[2]['reply'] and 'Jiu-jitsu' in records[2]['reply']
    assert 'Muay Thai às 19h' in records[3]['reply']
    assert 'Jiu-jitsu às 20h' in records[3]['reply']
    assert all('barbearia' not in item['reply'].lower() for item in records)
    assert 'Traceback' not in result.stderr


def test_faq_exact_match_ignores_accents_case_and_ending_punctuation():
    catalog = load_catalog(GYM_CATALOG)

    assert catalog.faq_answer('QUANTO CUSTA A MENSALIDADE!!!') == (
        'A mensalidade custa R$ 120 e inclui acesso às aulas em grupo de Muay Thai e Jiu-jitsu.'
    )
    assert catalog.faq_answer('quais modalidades voces oferecem.') == (
        'Na Academia Horizonte temos Muay Thai e Jiu-jitsu.'
    )
    assert catalog.faq_answer('Quanto custa a mensalidade hoje?') is None


def test_duplicate_normalized_faq_questions_are_rejected():
    catalog_data = DEFAULT_CATALOG.model_dump(mode='json')
    catalog_data['faqs'] = [
        {'questions': ['Quanto custa o plano?'], 'answer': 'Resposta A.'},
        {'questions': ['QUANTO CUSTA O PLANO!!!'], 'answer': 'Resposta B.'},
    ]

    with pytest.raises(ValidationError, match='FAQ questions must be unique'):
        Catalog.model_validate(catalog_data)


def test_faq_match_in_ollama_mode_uses_grounded_answer(tmp_path, monkeypatch):
    catalog = load_catalog(GYM_CATALOG)
    schedule = load_schedule(GYM_SCHEDULE)
    store = BookingStore(tmp_path / 'gym-faq.db', catalog=catalog, schedule=schedule)
    agent = Agent(store, 'ollama')

    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'clarify'}]))

    answer = agent.reply('synthetic-customer', 'Quanto custa a mensalidade?', {})
    assert catalog.faq_answer('Quanto custa a mensalidade?') in answer
    assert 'R$ 120' in answer


def test_default_barber_catalog_and_faq_behavior_remain_unchanged(tmp_path):
    store = BookingStore(tmp_path / 'default-business.db')
    assert store.catalog is DEFAULT_CATALOG
    answer = Agent(store, 'demo').reply('synthetic-customer', 'Quanto custa o corte?', {})
    assert 'Corte de cabelo' in answer
    assert 'R$ 45' in answer
    assert 'Academia Horizonte' not in answer


def test_faq_phrase_cannot_override_explicit_confirmation(tmp_path):
    data = load_catalog(GYM_CATALOG).model_dump(mode='json')
    data['faqs'] = [{'questions': ['sim'], 'answer': 'FAQ não deve confirmar reservas.'}]
    catalog = Catalog.model_validate(data)
    store = BookingStore(tmp_path / 'confirmation-priority.db', catalog=catalog)

    parsed = Agent(store, 'demo').interpret('sim')

    assert parsed['intent'] == 'confirm'
