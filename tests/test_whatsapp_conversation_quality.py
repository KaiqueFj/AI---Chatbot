import re
from datetime import datetime
from time import perf_counter

import pytest

from app.agent import Agent, parse_turn_plan
from app import agent
from app.booking import BookingStore
from app.catalog import load_catalog, normalize
from app.conversation import ConversationStore
from app.schedule import load_schedule
from app.turn_plan import TurnPlan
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


@pytest.fixture
def salon_selection(tmp_path, monkeypatch):
    for module in ('app.agent', 'app.booking'):
        monkeypatch.setattr(f'{module}.now', lambda: datetime(2030, 6, 3, 8))
    store = BookingStore(tmp_path / 'selection.db', catalog=load_catalog('examples/barbershop_profile/catalog.json'),
                         schedule=load_schedule('examples/barbershop_profile/schedule.json'))
    chat = ConversationStore(store, Agent(store, 'openai', whatsapp_format=True))
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'book'}]))
    offers = chat.reply('fictional', 'Quero marcar corte feminino amanhã', 'start')
    assert '09:30 com Camila' in offers
    return chat


@pytest.mark.parametrize('plan', [
    {'kind': 'book', 'time': '09:30', 'professional': 'Camila'},
    {'kind': 'clarify'},
    {'kind': 'book', 'professional': 'Inexistente'},
    {'kind': 'book', 'professional': 'John', 'time': '11:30'},
])
def test_salon_uncertain_name_retains_time_until_explicit_selection(salon_selection, monkeypatch, plan):
    chat = salon_selection
    calls = []

    def interpret(message, mode, **kwargs):
        calls.append(message)
        return TurnPlan(actions=[plan])

    monkeypatch.setattr(agent, 'parse_turn_plan', interpret)
    reply = chat.reply('fictional', '09:30 com a Camilla', 'typo')
    assert calls == ['09:30 com a Camilla']
    assert '09:30' in reply and 'Camila' in reply and 'Inexistente' not in reply
    assert ('Você quis dizer Camila' in reply) == (plan.get('professional') == 'Camila')
    assert 'Você quis dizer John' not in reply
    with chat.store.connect() as db:
        draft = chat.load(db, 'fictional')
    assert (draft['service'], draft['day'], draft['time']) == ('corte_feminino', '2030-06-04', '09:30')
    assert 'pending_book' not in draft and 'professional' not in draft
    assert all(slot['time'] == '09:30' for slot in draft['offered_slots'])
    assert chat.store.list() == []

    restarted = ConversationStore(chat.store, Agent(chat.store, 'openai', whatsapp_format=True))
    proposal = restarted.process_turn('fictional', 'Camila', 'selection', confirmation_guard=lambda *_: False)
    assert 'Camila' in proposal.text and '09:30' in proposal.text and 'Responda “sim”' in proposal.text
    assert calls == ['09:30 com a Camilla'] and chat.store.list() == []
    restarted.process_turn('fictional', 'sim', 'wrong', confirmation_guard=lambda db, ref: ref == 'typo')
    assert chat.store.list() == []
    guard = lambda db, ref: ref == 'selection'
    restarted.process_turn('fictional', 'sim', 'ok', confirmation_guard=guard)
    assert restarted.process_turn('fictional', 'sim', 'ok', confirmation_guard=guard).replayed
    appointment, = chat.store.list()
    assert (appointment['professional'], appointment['start_at']) == ('Camila', '2030-06-04T09:30:00')


@pytest.mark.parametrize('answer', ['com a Camila', 'Tanto faz', 'Qualquer uma'])
def test_salon_direct_professional_answer_needs_no_planner(salon_selection, monkeypatch, answer):
    chat = salon_selection
    chat.reply('fictional', '09:30', 'time')
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: pytest.fail('unnecessary inference'))
    proposal = chat.reply('fictional', answer, 'selection')
    assert '09:30' in proposal and 'Responda “sim”' in proposal
    assert chat.store.list() == []


@pytest.mark.parametrize('answer', ['Camilla', 'Não quero Camila', 'Camila ou Bruna'])
def test_salon_uncertain_professional_cannot_authorize_booking(salon_selection, monkeypatch, answer):
    chat = salon_selection
    chat.reply('fictional', '09:30', 'time')
    plan = TurnPlan(actions=[{'kind': 'book', 'professional': 'Camila'}])
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: plan)
    reply = chat.reply('fictional', answer, 'uncertain')
    assert 'Profissionais disponíveis' in reply and 'Responda “sim”' not in reply
    assert ('Você quis dizer' in reply) == (answer == 'Camilla')
    assert 'nome do profissional' in chat.reply('fictional', 'sim', 'premature')
    assert chat.store.list() == []
    with chat.store.connect() as db:
        state = chat.load(db, 'fictional')
    assert state['time'] == '09:30' and 'pending_book' not in state and 'professional' not in state
    proposal = chat.reply('fictional', 'Bruna', 'selection')
    assert 'Bruna' in proposal and '09:30' in proposal and 'Responda “sim”' in proposal
    assert chat.store.list() == []


def test_salon_name_before_time_narrows_offers_without_inference(salon_selection, monkeypatch):
    chat = salon_selection
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: pytest.fail('unnecessary inference'))
    reply = chat.reply('fictional', 'Camila', 'name')
    assert '09:30 com Camila' in reply and 'John' not in reply
    with chat.store.connect() as db:
        draft = chat.load(db, 'fictional')
    assert (draft['service'], draft['day'], draft['professional']) == ('corte_feminino', '2030-06-04', 'Camila')
    assert 'pending_book' not in draft and 'time' not in draft
    assert {slot['professional'] for slot in draft['offered_slots']} == {'Camila'}
    proposal = chat.reply('fictional', '09:30', 'time')
    assert 'Camila' in proposal and '09:30' in proposal and 'Responda “sim”' in proposal
    assert chat.store.list() == []


@pytest.mark.parametrize('failure', ['timeout', 'empty', 'invalid'])
def test_salon_optional_suggestion_failure_keeps_booking_flow(salon_selection, monkeypatch, failure):
    from types import SimpleNamespace

    import httpx
    from openai import APITimeoutError
    from openai.resources.chat.completions import Completions

    calls = []

    def create(self, **request):
        calls.append(request['model'])
        if failure == 'timeout':
            raise APITimeoutError(request=httpx.Request('POST', 'https://fictional.invalid'))
        if failure == 'empty':
            return SimpleNamespace(choices=[])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='invalid'))])

    monkeypatch.setenv('AI_MODEL', 'gpt-4.1-mini')
    monkeypatch.setenv('OPENAI_API_KEY', 'fictional')
    monkeypatch.setattr(Completions, 'create', create)
    monkeypatch.setattr(agent, 'parse_turn_plan', parse_turn_plan)
    chat = salon_selection
    reply = chat.reply('fictional', '09:30 com a Camilla', 'typo')
    assert 'Profissionais disponíveis' in reply and '09:30' in reply and 'Você quis dizer' not in reply
    with chat.store.connect() as db:
        draft = chat.load(db, 'fictional')
    assert 'pending_book' not in draft and 'professional' not in draft
    proposal = chat.reply('fictional', 'Camila', 'name')
    assert 'Camila' in proposal and '09:30' in proposal and 'Responda “sim”' in proposal
    assert calls == ['gpt-4.1-mini'] and chat.store.list() == []


def test_salon_uncertain_name_does_not_select_last_available_professional(salon_selection, monkeypatch):
    chat = salon_selection
    for name in ('Camila', 'Bruna', 'Mariana'):
        chat.store.book('other-' + name, 'corte_feminino', '2030-06-04', name, '09:30')
    plan = TurnPlan(actions=[{'kind': 'book', 'professional': 'Camila'}])
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: plan)
    reply = chat.reply('fictional', '09:30 com a Camilla', 'typo')
    assert '09:30' in reply and 'John' in reply and 'Camila' not in reply
    with chat.store.connect() as db:
        assert 'pending_book' not in chat.load(db, 'fictional')
    assert chat.store.list('fictional') == []


def test_salon_exact_selection_rechecks_availability(salon_selection, monkeypatch):
    chat = salon_selection
    chat.reply('fictional', '09:30', 'time')
    chat.store.book('other', 'corte_feminino', '2030-06-04', 'Camila', '09:30')
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: pytest.fail('unnecessary inference'))
    reply = chat.reply('fictional', 'Camila', 'selection')
    assert 'não está disponível' in reply and 'Responda “sim”' not in reply
    with chat.store.connect() as db:
        assert 'pending_book' not in chat.load(db, 'fictional')
    assert chat.store.list('fictional') == []


@pytest.mark.parametrize('mode', ['demo', 'ollama'])
def test_salon_follow_up_uses_persisted_topic_without_selecting_it(tmp_path, monkeypatch, mode):
    catalog = load_catalog('examples/barbershop_profile/catalog.json')
    store = BookingStore(tmp_path / 'salon-context.db', catalog=catalog)
    customer = 'fictional-context'
    with store.connect(write=True) as db:
        ConversationStore.save(db, customer, {
            'service': 'corte_feminino', 'day': '2030-06-07', 'time': '14:00', 'professional': 'John',
            'pending_book': {'operation': 'book'},
        })

    def misleading_plan(*args, **kwargs):
        return TurnPlan.model_validate({'actions': [{'kind': 'prices', 'service': 'corte_feminino'}]})

    monkeypatch.setattr(agent, 'parse_turn_plan', misleading_plan)
    chat = ConversationStore(store, Agent(store, mode, whatsapp_format=True))
    assert 'Hidratação capilar custa R$ 100' in chat.reply(customer, 'Quanto custa hidratação capilar?', None)
    restarted = ConversationStore(store, Agent(store, mode, whatsapp_format=True))
    assert 'Hidratação capilar custa R$ 100' in restarted.reply(customer, 'Quanto custa esse serviço?', None)
    assert 'De qual serviço' in restarted.reply(customer, 'Quanto custa esse corte?', None)
    assert 'Hidratação capilar leva 75 min.' in restarted.reply(customer, 'E quanto tempo leva?', None)
    with store.connect() as db:
        draft = ConversationStore.load(db, customer)
    assert {key: draft[key] for key in ('service', 'day', 'time', 'professional')} == {
        'service': 'corte_feminino', 'day': '2030-06-07', 'time': '14:00', 'professional': 'John',
    }
    assert 'pending_book' not in draft
    assert 'confirmado' not in restarted.reply(customer, 'sim', None).lower()
    assert store.list(customer) == []


@pytest.mark.parametrize('mode', ['demo', 'ollama'])
def test_salon_follow_up_clarifies_after_comparison_and_across_senders(tmp_path, monkeypatch, mode):
    catalog = load_catalog('examples/barbershop_profile/catalog.json')
    store = BookingStore(tmp_path / 'salon-ambiguous.db', catalog=catalog)
    chat = ConversationStore(store, Agent(store, mode, whatsapp_format=True))
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: TurnPlan.model_validate({
        'actions': [{'kind': 'prices', 'service': 'corte_feminino'}],
    }))
    chat.reply('fictional-first', 'Quanto custa o corte feminino e a hidratação capilar?', None)
    for customer in ('fictional-first', 'fictional-other'):
        for message in ('Quanto custa?', 'Quanto custa esse serviço?'):
            reply = chat.reply(customer, message, None)
            assert 'De qual serviço' in reply
            assert 'R$' not in reply
        assert store.list(customer) == []


def test_an_approved_faq_can_name_multiple_services(tmp_path, monkeypatch):
    catalog = load_catalog('examples/barbershop_profile/catalog.json')
    store = BookingStore(tmp_path / 'salon-faq.db', catalog=catalog)
    receptionist = Agent(store, 'ollama', whatsapp_format=True)
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: pytest.fail('FAQ needs no plan'))
    message = 'Qual a diferença entre coloração e tonalização?'
    draft = {}

    assert receptionist.reply('fictional-faq', message, draft) == catalog.find_faq(message).answer
    assert 'pending_book' not in draft
    assert store.list('fictional-faq') == []


def test_payment_follow_up_requires_an_approved_faq(tmp_path, monkeypatch):
    catalog = load_catalog('examples/barbershop_profile/catalog.json')
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: TurnPlan.model_validate({
        'actions': [{'kind': 'clarify'}],
    }))
    for name, current in [('configured', catalog), ('unconfigured', catalog.model_copy(update={'faqs': ()}))]:
        store = BookingStore(tmp_path / f'{name}.db', catalog=current)
        receptionist = Agent(store, 'ollama', whatsapp_format=True)
        reply = receptionist.reply('fictional-payment', 'E cartão vocês aceitam?', {})
        assert ('Aceitamos Pix, dinheiro e cartões' in reply) == (name == 'configured')
        assert store.list('fictional-payment') == []


@pytest.mark.parametrize('correct_service', [False, True])
def test_salon_slot_references_across_information_and_service_corrections(tmp_path, monkeypatch, correct_service):
    for module in ('app.agent', 'app.booking'):
        monkeypatch.setattr(f'{module}.now', lambda: datetime(2030, 6, 3, 8))
    catalog = load_catalog('examples/barbershop_profile/catalog.json')
    store = BookingStore(tmp_path / 'salon-ordinal.db', catalog=catalog)
    chat = ConversationStore(store, Agent(store, 'ollama', whatsapp_format=True))
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: TurnPlan.model_validate({
        'actions': [{'kind': 'book'}],
    }))
    customer = 'fictional-ordinal'
    offers = chat.reply(customer, 'Quero agendar corte feminino sexta à tarde com John', None)
    _, second, *_ = slot_times(offers)
    information = chat.reply(customer, 'Quanto custa corte feminino? Aceita Pix?', None)
    assert 'Corte feminino custa R$ 95' in information
    assert 'Aceitamos Pix' in information
    chat = ConversationStore(store, Agent(store, 'ollama', whatsapp_format=True))
    assert 'leva 60 min.' in chat.reply(customer, 'E quanto tempo leva?', None)
    assert 'Não encontrei essa opção' in chat.reply('fictional-other', 'Pode ser a segunda opção', None)
    with store.connect() as db:
        assert 'pending_book' not in ConversationStore.load(db, customer)

    if not correct_service:
        proposal = chat.reply(customer, 'Pode ser a segunda opção', None)
        assert 'Responda “sim”' in proposal
        with store.connect() as db:
            pending = ConversationStore.load(db, customer)['pending_book']
        assert (pending['service'], pending['day'], pending['time'], pending['professional']) == (
            'corte_feminino', '2030-06-07', second, 'John',
        )
        assert store.list() == []
        return

    comparison = chat.reply(customer, 'Quero agendar corte feminino e hidratação capilar', None)
    assert 'Qual serviço ou pacote você prefere?' in comparison
    assert 'Não encontrei essa opção' in chat.reply(customer, 'Pode ser a segunda opção', None)
    corrected = chat.reply(customer, 'Na verdade, quero só hidratação capilar', None)
    assert 'Hidratação capilar' in corrected
    with store.connect() as db:
        draft = ConversationStore.load(db, customer)
    assert draft['service'] == 'hidratacao'
    assert draft['day'] == '2030-06-07'
    assert draft['professional'] == 'John'
    assert store.list(customer) == []


@pytest.mark.parametrize('exact_time, first_offer', [('14h', '12:00'), ('11h', '09:00')])
def test_salon_service_correction_after_payment_question(tmp_path, monkeypatch, exact_time, first_offer):
    for module in ('app.agent', 'app.booking'):
        monkeypatch.setattr(f'{module}.now', lambda: datetime(2030, 6, 3, 8))
    store = BookingStore(tmp_path / 'salon-correction.db',
                         catalog=load_catalog('examples/barbershop_profile/catalog.json'))
    chat = ConversationStore(store, Agent(store, 'ollama', whatsapp_format=True))
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: TurnPlan(
        actions=[{'kind': 'clarify'}],
    ))
    customer = 'fictional-correction'
    chat.reply(customer, 'Quero agendar corte feminino sexta à tarde com John', None)
    assert 'Responda “sim”' in chat.reply(customer, f'Pode ser às {exact_time} com John', None)
    assert 'Aceitamos Pix' in chat.reply(customer, 'Aceita pix ?', None)
    corrected = chat.reply(customer, 'Na realidade eu quero hidratação capilar', None)
    assert 'Hidratação capilar' in corrected
    assert slot_times(corrected)[0] == first_offer
    with store.connect() as db:
        draft = ConversationStore.load(db, customer)
    assert (draft['service'], draft['day'], draft['professional']) == ('hidratacao', '2030-06-07', 'John')
    assert 'time' not in draft and 'pending_book' not in draft
    chat.reply(customer, 'sim', None)
    assert store.list() == []


@pytest.mark.parametrize('mode', ['demo', 'ollama'])
@pytest.mark.parametrize(('message', 'expected_prices', 'expected'), [
    ('Quanto custa o corte feminino e a hidratação capilar?', 2,
     ('Corte feminino custa R$ 95', 'Hidratação capilar custa R$ 100')),
    ('Qual o valor e a duração do corte feminino?', 1, ('Corte feminino custa R$ 95 e leva 60 min.',)),
    ('Quanto custa corte feminino e escova?', 1, ('Corte feminino e escova custa R$',)),
    ('Quanto custa o corte feminino e a hidratação capilar? Aceita Pix?', 2,
     ('Corte feminino custa R$ 95', 'Hidratação capilar custa R$ 100', 'Aceitamos Pix')),
    ('Quanto custa hidratação capilar? Abre segunda?', 1,
     ('Hidratação capilar custa R$ 100', 'Estamos fechados na segunda')),
])
def test_salon_named_service_information_is_focused(
    tmp_path, monkeypatch, mode, message, expected_prices, expected,
):
    catalog = load_catalog('examples/barbershop_profile/catalog.json')
    store = BookingStore(tmp_path / 'salon.db', catalog=catalog,
                         schedule=load_schedule('examples/barbershop_profile/schedule.json'))
    receptionist = Agent(store, mode, whatsapp_format=True)
    draft = {'service': 'corte_feminino', 'day': '2030-06-07', 'pending_book': {'operation': 'book'}}

    calls = []

    def incorrect_plan(current_message, *args, **kwargs):
        calls.append(current_message)
        return TurnPlan.model_validate({'actions': [{'kind': 'list'}]})

    monkeypatch.setattr(agent, 'parse_turn_plan', incorrect_plan)
    reply = receptionist.reply('fictional-customer', message, draft)

    assert calls == ([message] if mode == 'ollama' and ('Pix' in message or 'Abre' in message) else [])
    assert reply.count(' custa R$ ') == expected_prices
    assert all(fragment in reply for fragment in expected), reply
    assert draft['service'] == 'corte_feminino' and draft['day'] == '2030-06-07'
    assert 'pending_book' not in draft
    assert store.list('fictional-customer') == []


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
        past_time.setattr('app.booking.now', lambda: datetime(2030, 6, 2, 8))
        past_time.setattr('app.agent.now', lambda: datetime(2030, 6, 2, 8))
        past = conversation.store.book(customer, 'barba', '2030-06-03', 'Pedro', '10:00')
    monkeypatch.setattr('app.booking.now', lambda: datetime(2030, 6, 3, 11))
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


@pytest.mark.parametrize('mode', ['demo', 'ollama'])
@pytest.mark.parametrize('message', ['Você poderia me explicar o que dá pra fazer por aqui?',
                                     'O que posso fazer por aqui?'])
def test_whatsapp_explains_how_it_can_help(conversation, monkeypatch, mode, message):
    conversation = ConversationStore(conversation.store, Agent(conversation.store, mode, whatsapp_format=True))
    monkeypatch.setattr(agent, 'parse_turn_plan', lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'clarify'}]))
    _, future = seed_past_and_future(conversation, monkeypatch)
    customer = 'intent-customer'
    before = conversation.store.list(customer)

    reply = conversation.reply(customer, message, None)

    assert all(term in normalize(reply) for term in ('servicos', 'precos', 'horarios', 'agendar', 'reagendar', 'cancelar'))
    assert f'#{future["id"]}' not in reply
    assert conversation.store.list(customer) == before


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
    from app.turn_plan import TurnPlan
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


def test_information_disarms_delivered_proposal(channel):
    webhook = channel()
    accept(webhook, 'wamid.old-request', 'Quero corte amanhã às 10h com Pedro')
    assert webhook.inbox.process_one() == 'completed'
    old = acknowledge_proposal(webhook, 'wamid.old-proposal')
    accept(webhook, 'wamid-price-check', 'Qual o preço do corte?')
    assert webhook.inbox.process_one() == 'completed'
    accept(webhook, 'wamid-confirm-after-price', 'sim', reply_to=old)
    assert webhook.inbox.process_one() == 'completed'
    assert webhook.inbox.store.list() == []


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
