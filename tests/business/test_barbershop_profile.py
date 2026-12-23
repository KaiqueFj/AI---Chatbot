import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.agent import Agent
from app.booking.store import BookingConflict, BookingError, BookingStore
from app.business.catalog import Catalog, load_catalog
from app.dialogue.conversation import ConversationStore
from app.business.schedule import load_schedule
from app.auth.tenants import load_tenants


PROFILE = Path('examples/barbershop_profile')
CATALOG = Path(__file__).parents[1] / 'fixtures' / 'barbershop_catalog.json'
SENDER = 'synthetic-profile-customer'


@pytest.fixture
def rehearsal(tmp_path, monkeypatch):
    def monday():
        return datetime(2030, 6, 3, 8)

    monkeypatch.setattr('app.agent.now', monday)
    monkeypatch.setattr('app.booking.store.now', monday)
    catalog = load_catalog(str(CATALOG))
    schedule = load_schedule(str(PROFILE / 'schedule.json'))
    store = BookingStore(tmp_path / 'profile.db', catalog=catalog, schedule=schedule)
    return store, ConversationStore(store, Agent(store))


@pytest.mark.parametrize(('phrase', 'service_id'), [
    ('Degradê', 'corte'),
    ('barboterapia', 'barba'),
    ('cortar cabelo e fazer a barba', 'corte_barba'),
    ('cabelo, barba e sobrancelha', 'corte_barba_sobrancelha'),
    ('aparar a sobrancelha', 'sobrancelha'),
])
def test_catalog_resolves_individual_and_package_aliases(rehearsal, phrase, service_id):
    store, _ = rehearsal
    assert store.catalog.explicit_service(phrase) == service_id


def test_normalized_alias_collision_and_dangling_faq_are_rejected(rehearsal):
    store, _ = rehearsal
    data = store.catalog.model_dump(mode='json')
    data['services']['barba']['aliases'].append('DÉGRADÊ')
    with pytest.raises(ValidationError, match='identify a single service'):
        Catalog.model_validate(data)
    data = store.catalog.model_dump(mode='json')
    next(faq for faq in data['faqs'] if faq['source'] == 'duration')['service'] = 'missing'
    with pytest.raises(ValidationError, match='configured service'):
        Catalog.model_validate(data)


def test_alternative_services_disarm_existing_confirmation(rehearsal, monkeypatch):
    store, chat = rehearsal
    proposal = chat.reply(SENDER, 'Quero combo amanhã às 10h com Pedro', str(uuid4()))
    assert 'Corte de cabelo e barba' in proposal and 'R$ 70 (60 min)' in proposal
    chat.agent.mode = 'ollama'

    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'clarify'}]))
    clarification = chat.reply(SENDER, 'Na verdade quero corte ou barba', str(uuid4()))
    assert 'Qual serviço ou pacote' in clarification
    assert 'Ainda não há um agendamento' in chat.reply(SENDER, 'sim', str(uuid4()))
    assert store.list() == []


def test_prices_hours_and_duration_follow_configuration_without_enabling_pending_policies(rehearsal):
    store, chat = rehearsal
    assert chat.reply(SENDER, 'Quanto custa o combo premium?', None) == (
        'Corte, barba e sobrancelha: R$ 80 (60 min).'
    )
    assert chat.reply(SENDER, 'Quanto tempo demora o corte?', None) == 'Corte de cabelo: 30 min.'
    assert chat.reply(SENDER, 'Quanto tempo demora a barba?', None) == 'Barba: 30 min.'
    assert chat.reply(SENDER, 'Quanto tempo demora o combo?', None) == 'Corte de cabelo e barba: 60 min.'
    assert chat.reply(SENDER, 'Quanto tempo demora a sobrancelha?', None) == 'Design de sobrancelha: 15 min.'
    assert chat.reply(SENDER, 'Quanto tempo demora o combo premium?', None) == 'Corte, barba e sobrancelha: 60 min.'
    assert chat.reply(SENDER, 'Funciona no final de semana?', None) == f'Atendemos {store.schedule.hours.lower()}.'
    assert 'não tenho essa informação confirmada' in chat.reply(SENDER, 'Aceita Pix?', None)
    assert 'não tenho o endereço confirmado' in chat.reply(SENDER, 'Qual é o endereço?', None)
    summary = chat.reply(SENDER, 'Quais serviços vocês oferecem?', None)
    assert 'Barbearia Ponto Certo' in summary
    assert 'Endereço fictício' not in summary
    assert 'R$ 15 (15 min)' in summary
    assert store.list() == []


def test_faq_information_does_not_create_or_skip_actions(rehearsal):
    store, chat = rehearsal
    status = chat.reply(SENDER, 'Tem alguém para me atender?', None)
    assert 'posso registrar' in status.lower()
    assert chat.handoffs.open_requests() == []
    assert 'fila local' in chat.reply(SENDER, 'Quero falar com um atendente', str(uuid4()))
    assert len(chat.handoffs.open_requests()) == 1

    booking = store.book(SENDER, 'corte', '2030-06-04', 'Pedro', '10:00')
    assert 'número do agendamento' in chat.reply(SENDER, 'Como cancelo meu agendamento?', None)
    assert store.list()[0]['status'] == 'confirmed'
    assert 'Responda “sim”' in chat.reply(SENDER, f"Cancelar #{booking['id']}", None)
    assert store.list()[0]['status'] == 'confirmed'


def test_unknown_policies_get_direct_answers_in_ollama_mode(rehearsal, monkeypatch):
    store, chat = rehearsal
    chat.agent.mode = 'ollama'

    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'clarify'}]))
    assert chat.reply(SENDER, 'Tem taxa se eu cancelar em cima da hora?', None).startswith(
        'Ainda não tenho confirmação sobre taxas de cancelamento.'
    )
    assert chat.reply(SENDER, 'Vocês funcionam em feriados?', None) == (
        'Ainda não tenho confirmação sobre o funcionamento em feriados.'
    )
    monkeypatch.setattr(store, 'catalog', Catalog.model_validate({
        **store.catalog.model_dump(),
        'faqs': [{'questions': ['Vocês abrem no feriado?'], 'answer': 'Fechamos nos feriados.'}],
    }))
    assert chat.reply(SENDER, 'Vocês abrem no feriado?', None) == 'Fechamos nos feriados.'
    assert store.list() == []


def test_duration_is_independent_of_start_grid_and_overlap_checks_use_actual_time(rehearsal):
    store, _ = rehearsal
    day = '2030-06-04'
    assert store.schedule.slot_minutes == 30
    short = store.book(SENDER, 'sobrancelha', day, 'Pedro', '09:30')
    assert short['start_at'] == '2030-06-04T09:30:00'
    assert short['end_at'] == '2030-06-04T09:45:00'
    assert short['price'] == 15
    with pytest.raises(BookingError):
        store.book('another-customer', 'sobrancelha', day, 'Pedro', '09:45')
    with pytest.raises(BookingConflict):
        store.book('another-customer', 'corte_barba', day, 'Pedro', '09:00')
    with pytest.raises(BookingConflict):
        store.book(SENDER, 'corte_barba', day, 'Lucas', '09:00')
    store.book('another-customer', 'corte_barba', day, 'Pedro', '10:00')


def test_tenant_can_point_to_its_own_catalog_and_schedule(tmp_path, monkeypatch):
    path = tmp_path / 'tenants.json'
    catalog = tmp_path / 'local-catalog.json'
    catalog.write_bytes(CATALOG.read_bytes())
    schedule = tmp_path / 'local-schedule.json'
    schedule.write_bytes((PROFILE / 'schedule.json').read_bytes())
    monkeypatch.setenv('BARBER_TENANT_TEST_DSN', 'postgresql://example@127.0.0.1/example')
    path.write_text(json.dumps({'profile-test': {
        'name': 'Sala de demonstração', 'database_env': 'BARBER_TENANT_TEST_DSN',
        'admin_user_ids': [str(uuid4())], 'catalog_path': catalog.name, 'schedule_path': schedule.name,
    }}), encoding='utf-8')
    tenant, = load_tenants(path)
    assert load_catalog(tenant.catalog_path).business_name == 'Barbearia Ponto Certo'
    assert load_schedule(tenant.schedule_path).slot_minutes == 30
