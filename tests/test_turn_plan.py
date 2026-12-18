import json
from datetime import datetime
from time import perf_counter
from types import SimpleNamespace

import pytest
from openai.resources.chat.completions import Completions
from pydantic import ValidationError

from app.agent import Agent, PLANNER_INPUT_LIMIT, parse_ai, parse_turn_plan, planner_input_bound
from app.booking import BookingStore
from app.business_tools import planning_business_context, resolve_turn_plan
from app.catalog import DEFAULT_CATALOG
from app.conversation import ConversationStore
from app.schedule import ScheduleSettings
from app.turn_plan import TurnPlan


def test_turn_plan_bounds_actions_and_rejects_irrelevant_arguments():
    with pytest.raises(ValidationError):
        TurnPlan(actions=[{'kind': 'book'}, {'kind': 'cancel'}])
    with pytest.raises(ValidationError):
        TurnPlan(actions=[{'kind': 'greeting', 'time': 'afternoon'}])
    with pytest.raises(ValidationError):
        TurnPlan(actions=[{'kind': 'appointment_lookup', 'appointment_id': 1}])
    with pytest.raises(ValidationError):
        TurnPlan(actions=[{'kind': 'availability', 'after': '09:00', 'after_exclusive': 1}])


@pytest.mark.parametrize('mode', ['ollama', 'openai'])
def test_planner_uses_provider_specific_schema_and_limits(monkeypatch, mode):
    monkeypatch.setenv('AI_MODEL', 'gpt-6.2-sol' if mode == 'openai' else 'qwen2.5:3b')
    monkeypatch.setenv('OPENAI_API_KEY', 'synthetic-key')
    monkeypatch.setenv('OLLAMA_TIMEOUT_SECONDS', '100')

    def create(client, **request):
        assert client._client.max_retries == 0
        assert client._client.timeout == (45 if mode == 'openai' else 100)
        schema = request['response_format']['json_schema']
        variants = schema['schema']['properties']['actions']['items']['anyOf']
        prices = next(variant for variant in variants if 'prices' in variant['properties']['kind']['enum'])
        if mode == 'openai':
            assert schema['strict'] is True
            assert all(set(variant['required']) == set(variant['properties']) for variant in variants)
            assert prices['properties']['service']['anyOf'][-1] == {'type': 'null'}
            assert request['reasoning_effort'] == 'low' and request['max_completion_tokens'] == 768
            assert 'temperature' not in request and 'max_tokens' not in request
        else:
            assert prices['required'] == ['kind'] and 'strict' not in schema
            assert request['temperature'] == 0 and request['max_tokens'] == 420
        content = '{"actions":[{"kind":"prices","service":null}]}'
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(Completions, 'create', create)
    assert parse_turn_plan('Quanto custa?', mode).model_dump(exclude_none=True) == {'actions': [{'kind': 'prices'}]}


@pytest.mark.parametrize('parse', [parse_ai, parse_turn_plan])
@pytest.mark.parametrize(('setting', 'expected'), [(None, 45), ('100', 100), ('0', None),
                                                  ('121', None), ('invalid', None)])
def test_ollama_timeout_configuration(monkeypatch, parse, setting, expected):
    monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')
    if setting is None:
        monkeypatch.delenv('OLLAMA_TIMEOUT_SECONDS', raising=False)
    else:
        monkeypatch.setenv('OLLAMA_TIMEOUT_SECONDS', setting)
    timeouts = []

    def create(client, **request):
        timeouts.append(client._client.timeout)
        content = '{"intent":"info"}' if parse is parse_ai else '{"actions":[{"kind":"prices"}]}'
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(Completions, 'create', create)
    if expected is None:
        with pytest.raises(RuntimeError, match='OLLAMA_TIMEOUT_SECONDS'):
            parse('Quanto custa?', 'ollama')
        assert not timeouts
    else:
        parse('Quanto custa?', 'ollama')
        assert timeouts == [expected]


def test_hosted_history_fits_guard_and_retains_operation_and_recent_correction(monkeypatch):
    from scripts.benchmark_turn_plan import HostedBudget

    monkeypatch.setenv('AI_MODEL', 'gpt-6.2-sol')
    monkeypatch.setenv('OPENAI_API_KEY', 'synthetic-key')
    requests = []
    history = [
        {'message': 'Pedido antigo ' + 'ç' * 600, 'reply': 'í' * 600},
        {'message': 'Na verdade, sexta com Pedro', 'reply': 'Posso trocar seu horário? ' + 'á' * 600},
    ]
    state = {
        'reschedule_id': 1, 'original': {'start_at': '2030-06-06T12:00:00'},
        'service': 'barba', 'day': '2030-06-07', 'professional': 'Pedro', 'time': '16:00',
        'proposal_request_id': 'private-delivery-id',
    }

    def create(client, **request):
        requests.append(request)
        return SimpleNamespace(model=request['model'], usage=None, choices=[SimpleNamespace(
            finish_reason='stop', message=SimpleNamespace(
            content='{"actions":[{"kind":"book","time":"17:00"}]}',
        ))])

    monkeypatch.setattr(Completions, 'create', HostedBudget().wrap(create))
    plan = parse_turn_plan('Melhor às 17h', 'openai', history=history, state=state,
                           business_context=planning_business_context(DEFAULT_CATALOG, ScheduleSettings()))
    assert plan.actions[0].time == '17:00'
    request, = requests
    context_text, current = request['messages'][1]['content'].split('\nPedido atual: ')
    context = json.loads(context_text.removeprefix('Contexto: '))
    assert current == 'Melhor às 17h'
    assert [turn['message'] for turn in context['historico']] == [history[-1]['message']]
    draft = context['rascunho']
    assert {key: draft[key] for key in ('operation', 'appointment_day', 'service', 'day', 'professional', 'time')} == {
        'operation': 'reschedule', 'appointment_day': '2030-06-06', 'service': 'barba',
        'day': '2030-06-07', 'professional': 'Pedro', 'time': '16:00',
    }
    assert 'private-delivery-id' not in context_text and 'reschedule_id' not in context_text
    assert planner_input_bound(request) <= PLANNER_INPUT_LIMIT

    # Replay the earlier sizing rule with both preceding turns (500 characters per field).
    context['historico'] = [{key: value[:500] for key, value in turn.items()} for turn in history]
    request['messages'][1]['content'] = (
        'Contexto: ' + json.dumps(context, ensure_ascii=False, separators=(',', ':')) + '\nPedido atual: ' + current
    )
    assert planner_input_bound(request) > PLANNER_INPUT_LIMIT


def test_openai_studio_catalog_fits_with_service_alias_and_draft(monkeypatch):
    from app.catalog import load_catalog
    from app.schedule import load_schedule

    monkeypatch.setenv('AI_MODEL', 'gpt-4.1-mini')
    monkeypatch.setenv('OPENAI_API_KEY', 'synthetic-key')
    catalog = load_catalog('examples/barbershop_profile/catalog.json')
    schedule = load_schedule('examples/barbershop_profile/schedule.json')
    message = 'Queria cortar as pontinhas amanhã'
    business = planning_business_context(catalog, schedule, message=message)
    calls = []

    def create(client, **request):
        calls.append(request)
        content = '{"actions":[{"kind":"book","service":"corte_feminino"}]}'
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(Completions, 'create', create)
    history = [{'message': 'Oi', 'reply': 'Olá!'}]
    parse_turn_plan(message, 'openai', business_context=business, state={'time': '14:00'}, history=history)
    request, = calls
    assert planner_input_bound(request) <= PLANNER_INPUT_LIMIT
    raw, current = request['messages'][-1]['content'].split('\nPedido atual: ')
    context = json.loads(raw.removeprefix('Contexto: '))
    assert current == message and context['rascunho']['time'] == '14:00'
    assert context['historico'] == history
    compact = context['estabelecimento']
    assert compact['services'] == list(catalog.services)
    assert 'cortar as pontinhas' in compact['aliases']['corte_feminino']
    assert compact['professionals'] == list(catalog.professionals)
    assert business == planning_business_context(catalog, schedule, message=message)


def test_mandatory_planner_context_budget_boundary():
    from app.agent import fit_planner_history

    request = {'messages': [{'role': 'user', 'content': ''}]}
    context = {'rascunho': {}, 'estabelecimento': ''}
    fit_planner_history(request, context, '', [])
    exact = 'a' * (PLANNER_INPUT_LIMIT - planner_input_bound(request))
    context['estabelecimento'] = exact
    fit_planner_history(request, context, '', [{'message': 'older', 'reply': 'reply'}])
    assert planner_input_bound(request) == PLANNER_INPUT_LIMIT and context['historico'] == []
    context['estabelecimento'] += 'a'
    with pytest.raises(RuntimeError, match='contexto obrigatório'):
        fit_planner_history(request, context, '', [])


@pytest.mark.parametrize(('ordinal', 'use_previous'), [(n, False) for n in range(1, 11)] + [(10, True)])
def test_hosted_web_options_fit_service_correction_and_keep_ordinal_mapping(tmp_path, monkeypatch, ordinal, use_previous):
    from app import agent
    from app.catalog import load_catalog

    clock = datetime(2030, 6, 3, 18)
    monkeypatch.setattr(agent, 'now', lambda: clock)
    monkeypatch.setattr('app.booking.now', lambda: clock)
    monkeypatch.setenv('AI_MODEL', 'gpt-6.2-sol')
    monkeypatch.setenv('OPENAI_API_KEY', 'synthetic-key')
    store = BookingStore(tmp_path / 'web-options.db', catalog=load_catalog('examples/barbershop_voice/catalog.json'))
    chat = ConversationStore(store, Agent(store, 'openai'), history_enabled=True)
    customer = 'synthetic-web-customer'
    opening = 'Tem corte amanhã?'
    correction = 'Na verdade, quero só barba'
    previous = 'Pode ser com o mesmo da última vez'
    selection = 'Pode ser a décima opção' if use_previous else f'Pode ser a opção número {ordinal}'
    plans = {
        opening: {'kind': 'availability', 'service': 'corte', 'day': '2030-06-04'},
        correction: {'kind': 'book', 'service': 'barba'},
        previous: {'kind': 'book', 'follow_up': 'same_professional'},
        selection: {'kind': 'book', 'follow_up': 'ordinal', 'ordinal': ordinal},
    }
    requests = {}
    measured = {}
    fit = agent.fit_planner_history

    def measure(request, context, message, history, **kwargs):
        try:
            return fit(request, context, message, history, **kwargs)
        finally:
            measured[message] = planner_input_bound(request)

    def create(client, **request):
        raw_context, message = request['messages'][-1]['content'].split('\nPedido atual: ')
        assert planner_input_bound(request) <= PLANNER_INPUT_LIMIT
        requests[message] = json.loads(raw_context.removeprefix('Contexto: '))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({'actions': [plans[message]]}),
        ))])

    monkeypatch.setattr(agent, 'fit_planner_history', measure)
    monkeypatch.setattr(Completions, 'create', create)

    def draft():
        with store.connect() as db:
            return chat.load(db, customer)

    def offered(reply):
        slots = draft()['offered_slots']
        assert len(slots) == 10
        assert [line for line in reply.splitlines() if line.startswith('• ')] == [
            f"• {slot['time']} com {slot['professional']}" for slot in slots
        ]
        return slots

    if use_previous:
        with monkeypatch.context() as past:
            past.setattr('app.booking.now', lambda: datetime(2030, 6, 3, 8))
            store.book(customer, 'corte', '2030-06-03', 'Lucas', '09:30')
    initial_slots = offered(chat.reply(customer, opening, 'opening'))
    before = store.list()

    try:
        corrected = chat.reply(customer, correction, 'correction')
    except RuntimeError as exc:
        assert store.list() == before and draft() == {}
        pytest.fail(f'Service correction blocked at {measured[correction]}: {exc}')
    assert 'Barba em 2030-06-04' in corrected
    assert requests[correction]['rascunho']['day'] == '2030-06-04'
    assert requests[correction]['rascunho']['offered_slots'] == [
        [slot['time'], slot['professional']] for slot in initial_slots
    ]
    slots = offered(corrected)
    if use_previous:
        slots = offered(chat.reply(customer, previous, 'same-professional'))
        assert all(slot['professional'] == 'Lucas' for slot in slots)

    slot = slots[ordinal - 1]
    proposal = chat.reply(customer, selection, 'ordinal')
    assert f"Barba com {slot['professional']}" in proposal
    assert f"2030-06-04 às {slot['time']}" in proposal
    state = draft()
    assert 'offered_slots' not in state and state['pending_book']['operation'] == 'book'
    assert store.list() == before


def test_business_tool_resolver_uses_catalog_and_clarifies_unknown_values():
    plan = TurnPlan(actions=[
        {'kind': 'prices', 'service': 'corte'},
        {'kind': 'availability', 'service': 'corte', 'day': '2030-06-04', 'after': '09:00',
         'after_exclusive': True},
    ])
    resolved = resolve_turn_plan(plan, DEFAULT_CATALOG)
    assert resolved['actions'][0] == {'intent': 'info', 'topic': 'prices', 'service': 'corte'}
    assert resolved['actions'][1]['intent'] == 'book'
    assert resolved['actions'][1]['after_exclusive'] is True

    unsupported = TurnPlan(actions=[{'kind': 'prices', 'service': 'unconfigured service'}])
    assert resolve_turn_plan(unsupported, DEFAULT_CATALOG) == {'intent': 'unknown', 'clarify': True}


def test_conversation_passes_only_bounded_context_to_one_planner_call(tmp_path, monkeypatch):
    from app.turn_plan import TurnPlan

    observed = []

    def planner(message, mode, **context):
        observed.append((message, mode, context))
        return TurnPlan(actions=[{'kind': 'catalog'}])

    monkeypatch.setattr('app.agent.parse_turn_plan', planner)
    store = BookingStore(tmp_path / 'context.db')
    conversation = ConversationStore(store, Agent(store, 'ollama'), history_enabled=True)
    customer = 'synthetic-customer'
    conversation.reply(customer, 'oi', 'request-1')
    with store.connect(write=True) as db:
        state = ConversationStore.load(db, customer)
        state.update({'service': 'corte', 'day': '2030-06-04', 'proposal_request_id': 'must-not-leak'})
        ConversationStore.save(db, customer, state)

    conversation.reply(customer, 'Quais serviços?', 'request-2')

    assert len(observed) == 2
    assert observed[1][2]['history'][-1]['message'] == 'oi'
    assert observed[1][2]['state']['service'] == 'corte'
    assert observed[1][2]['state']['day'] == '2030-06-04'
    # The transport applies the draft allowlist before serialization, as checked by the SDK capture.
    assert 'must-not-leak' not in repr(observed[1][2].get('business_context', {}))


def test_conversation_rejects_plan_when_draft_changes_during_inference(tmp_path, monkeypatch):
    from app.turn_plan import TurnPlan

    store = BookingStore(tmp_path / 'stale-plan.db')
    conversation = ConversationStore(store, Agent(store, 'ollama'))
    customer = 'synthetic-stale-plan'

    def planner(*args, **kwargs):
        with store.connect(write=True) as db:
            ConversationStore.save(db, customer, {'service': 'corte', 'day': '2030-06-04'})
        return TurnPlan(actions=[{'kind': 'book', 'service': 'barba', 'day': '2030-06-05', 'time': '10:00'}])

    monkeypatch.setattr('app.agent.parse_turn_plan', planner)
    reply = conversation.reply(customer, 'Quero barba na quinta às 10h', 'stale-request')

    assert 'atualizada' in reply
    assert store.list(customer) == []
    with store.connect() as db:
        assert ConversationStore.load(db, customer) == {'service': 'corte', 'day': '2030-06-04'}


def test_reschedule_plan_flows_through_confirmed_bookingstore_proposal(tmp_path, monkeypatch):
    from datetime import datetime
    from app.turn_plan import TurnPlan

    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.now', lambda: datetime(2030, 6, 3, 8))
    store = BookingStore(tmp_path / 'planned-reschedule.db')
    customer = 'synthetic-reschedule'
    original = store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    monkeypatch.setattr('app.agent.parse_turn_plan', lambda *args, **kwargs: TurnPlan(actions=[
        {'kind': 'reschedule', 'appointment_id': original['id'], 'day': '2030-06-05', 'time': '11:00'},
    ]))
    conversation = ConversationStore(store, Agent(store, 'ollama'))

    proposal = conversation.reply(customer, f"Reagendar #{original['id']} para quinta às 11h", 'reschedule-request')
    assert 'Alterar' in proposal and '2030-06-06 às 11:00' in proposal
    assert store.list(customer) == [original]
    assert 'Agendamento alterado' in conversation.reply(customer, 'sim', 'reschedule-confirm')
    changed, = store.list(customer)
    assert changed['id'] == original['id']
    assert changed['start_at'] == '2030-06-06T11:00:00'


@pytest.fixture
def integrity_chat(tmp_path, monkeypatch):
    clock = datetime(2030, 6, 3, 8)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    monkeypatch.setattr('app.booking.now', lambda: clock)
    from app.catalog import load_catalog
    store = BookingStore(tmp_path / 'integrity.db', catalog=load_catalog('examples/barbershop_voice/catalog.json'))
    conversation = ConversationStore(store, Agent(store, 'ollama'))
    customer = 'integrity-customer'
    plans = {}

    def planner(message, *args, **kwargs):
        return TurnPlan.model_validate({'actions': plans[message]})

    monkeypatch.setattr('app.agent.parse_turn_plan', planner)
    start = 'Quero corte amanhã às 10h com Pedro'
    plans[start] = [{'kind': 'book'}]
    return conversation, customer, plans, start


def test_salon_price_ignores_planner_lookup_and_preserves_booking_context(tmp_path, monkeypatch):
    from app.catalog import load_catalog

    store = BookingStore(tmp_path / 'salon.db', catalog=load_catalog('examples/barbershop_profile/catalog.json'))
    agent = Agent(store, 'ollama', whatsapp_format=True)
    calls = []

    def incorrect_planner(message, *args, **kwargs):
        calls.append(message)
        return TurnPlan.model_validate({'actions': [{'kind': 'appointment_lookup'}]})

    monkeypatch.setattr('app.agent.parse_turn_plan', incorrect_planner)
    state = {'service': 'corte_feminino', 'day': '2030-06-07'}
    parsed = agent.interpret('Quanto é o corte feminino?', state=state)
    reply = agent.apply('fictional-sender', parsed, state)

    assert 'R$ 95' in reply and 'agendamentos futuros' not in reply
    assert state['day'] == '2030-06-07' and store.list() == []
    assert calls == []


@pytest.mark.parametrize(('message', 'actions', 'expected'), [
    ('Quanto custa esse?', [{'kind': 'prices', 'service': 'barba'}], ('R$ 35',)),
    ('Quanto custa a barba, vocês abrem sábado?',
     [{'kind': 'prices', 'service': 'barba'}, {'kind': 'business_info', 'topic': 'hours', 'weekday': 5}],
     ('R$ 35', 'Atendemos')),
])
def test_price_with_context_or_another_intent_uses_planner(tmp_path, monkeypatch, message, actions, expected):
    agent = Agent(BookingStore(tmp_path / 'prices.db'), 'ollama')
    calls = []

    def planner(text, *args, **kwargs):
        calls.append(text)
        return TurnPlan.model_validate({'actions': actions})

    monkeypatch.setattr('app.agent.parse_turn_plan', planner)
    draft = {'service': 'barba', 'day': '2030-06-07'}
    reply = agent.reply('fictional-sender', message, draft)

    assert calls == [message]
    assert all(fragment in reply for fragment in expected)
    assert draft == {'service': 'barba', 'day': '2030-06-07'}


def test_rejected_model_date_correction_never_rearms_superseded_date(integrity_chat):
    chat, customer, plans, start = integrity_chat
    correction = 'na verdade prefiro quarta'
    plans[correction] = [{'kind': 'reschedule', 'appointment_day': '2030-06-04', 'ordinal': 2}]
    plans['11h com Pedro'] = [{'kind': 'availability', 'day': '2030-06-04', 'after': '11:00',
                              'after_exclusive': True}]
    guard = lambda db, proposed: proposed == 'new-proposal'
    assert '2030-06-04 às 10:00' in chat.reply(customer, start, 'old-proposal')
    chat.reply(customer, correction, 'correction')
    assert 'Ainda não há' in chat.reply(customer, 'sim', 'premature')
    reply = chat.process_turn(customer, '11h com Pedro', 'new-proposal', confirmation_guard=guard)
    assert '2030-06-05 às 11:00' in reply.text
    assert chat.store.list() == []
    refused = chat.process_turn(customer, 'sim', 'wrong-binding', confirmation_guard=lambda *_: False)
    assert 'proposta atual' in refused.text
    confirmed = chat.process_turn(customer, 'sim', 'confirmation', confirmation_guard=guard)
    assert 'marcado' in confirmed.text
    appointment, = chat.store.list()
    assert appointment['start_at'] == '2030-06-05T11:00:00'
    assert chat.process_turn(customer, 'sim', 'confirmation', confirmation_guard=guard).replayed
    assert chat.store.list() == [appointment]


def test_unresolved_correction_clears_draft_and_old_receipt_cannot_rearm_it(integrity_chat):
    chat, customer, plans, start = integrity_chat
    correction = 'preciso mudar o horário'
    plans[correction] = [{'kind': 'book', 'ordinal': 3}]
    plans['11h com Pedro'] = [{'kind': 'book', 'day': '2030-06-04'}]
    original = chat.reply(customer, start, 'old-proposal')
    assert 'Para qual horário você quer mudar?' in chat.reply(customer, correction, 'correction')
    with chat.store.connect() as db:
        assert chat.load(db, customer) == {}
    assert chat.reply(customer, start, 'old-proposal') == original
    assert 'Ainda não há' in chat.reply(customer, 'sim', 'stale-confirmation')
    assert 'Qual serviço' in chat.reply(customer, '11h com Pedro', 'partial-follow-up')
    assert chat.store.list() == []


def test_exclusive_service_correction_beats_old_service_and_model_guess(integrity_chat):
    chat, customer, plans, start = integrity_chat
    correction = 'Na verdade esquece o corte, quero só barba'
    plans[correction] = [{'kind': 'book', 'service': 'corte'}]
    plans['11h com Pedro'] = [{'kind': 'book', 'service': 'corte', 'after': '11:00',
                              'after_exclusive': True}]
    chat.reply(customer, start, 'old-proposal')
    assert 'mais de um serviço' not in chat.reply(customer, correction, 'correction')
    assert 'Ainda não há' in chat.reply(customer, 'sim', 'stale-confirmation')
    proposal = chat.reply(customer, '11h com Pedro', 'proposal')
    assert 'Barba com Pedro' in proposal and '2030-06-04 às 11:00' in proposal and 'sim' in proposal
    assert chat.store.list() == []


def test_reschedule_exact_time_beats_invented_bound_and_preserves_original(integrity_chat):
    chat, customer, plans, _ = integrity_chat
    original = chat.store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    move = f"reagendar #{original['id']}"
    destination = 'quinta às 12h com Lucas'
    plans[move] = [{'kind': 'reschedule', 'appointment_day': '2030-06-06'}]
    plans[destination] = [{'kind': 'availability', 'day': '2030-06-05', 'after': '12:00',
                           'after_exclusive': True}]
    chat.reply(customer, move, 'move')
    assert 'para 2030-06-06 às 12:00 com Lucas' in chat.reply(customer, destination, 'new-proposal')
    assert chat.store.list() == [original]


@pytest.mark.parametrize('separate_turn', [False, True])
def test_reschedule_with_explicit_destination(integrity_chat, separate_turn):
    chat, customer, plans, _ = integrity_chat
    original = chat.store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    destination = 'para sábado às 14h.'
    if separate_turn:
        request = f"reagendar #{original['id']}"
        plans[request] = [{'kind': 'reschedule'}]
        assert 'Para qual dia e horário' in chat.reply(customer, request, 'target')
    else:
        destination = f"Quero remarcar o agendamento #{original['id']} {destination}"
        plans[destination] = [{'kind': 'reschedule'}]

    assert 'para 2030-06-08 às 14:00' in chat.reply(customer, destination, 'destination')
    assert chat.store.list(customer) == [original]
    reply = chat.reply(customer, 'sim', 'confirm-move')
    assert 'seu horário foi alterado' in reply
    assert chat.reply(customer, 'sim', 'confirm-move') == reply
    updated, = chat.store.list(customer)
    assert updated['id'] == original['id']
    assert updated['start_at'] == '2030-06-08T14:00:00'


@pytest.mark.parametrize('message', [
    'Não quero ver meus agendamentos. Só quero saber o preço do corte.',
    'Não me mostre meus horários. Quanto custa o corte?',
    'Eu disse “meus agendamentos”. Quanto custa o corte?',
])
def test_only_affirmative_current_query_authorizes_appointment_details(integrity_chat, message):
    chat, customer, plans, _ = integrity_chat
    own = chat.store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    other = chat.store.book('other-customer', 'barba', '2030-06-05', 'Lucas', '11:00')
    plans[message] = [{'kind': 'appointment_lookup'}, {'kind': 'prices', 'service': 'corte'}]
    answer = chat.reply(customer, message, 'no-disclosure')
    assert 'R$ 45' in answer and '#' not in answer
    lookup = 'Tenho algum horário marcado?'
    plans[lookup] = [{'kind': 'availability'}]
    answer = chat.reply(customer, lookup, 'affirmative-lookup')
    assert f"#{own['id']}" in answer and f"#{other['id']}" not in answer
    assert chat.store.list() == [own, other]


def test_next_appointment_only_returns_earliest_confirmed_booking_for_sender(integrity_chat):
    chat, customer, _, _ = integrity_chat
    earlier_other = chat.store.book('other-customer', 'corte', '2030-06-04', 'Pedro', '09:00')
    first = chat.store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    later = chat.store.book(customer, 'corte', '2030-06-05', 'Pedro', '10:00')

    answer = chat.reply(customer, 'Qual é o meu próximo agendamento?', 'next-appointment')

    assert f"#{first['id']} " in answer
    assert f"#{earlier_other['id']} " not in answer
    assert f"#{later['id']} " not in answer


def test_grounded_mixed_reply_overrides_model_weekday(integrity_chat):
    chat, customer, plans, _ = integrity_chat
    message = 'Quanto custa o corte? Vocês abrem no domingo?'
    plans[message] = [{'kind': 'prices', 'service': 'corte'},
                      {'kind': 'business_info', 'topic': 'hours', 'weekday': 0}]
    reply = chat.reply(customer, message, 'grounded')
    assert 'Corte de cabelo: R$ 45' in reply and 'fechados' in reply
    assert 'Barba: R$ 35' not in reply


def test_hosted_mixed_information_followed_by_bound_reschedule(integrity_chat):
    chat, customer, plans, _ = integrity_chat
    original = chat.store.book(customer, 'barba', '2030-06-06', 'Lucas', '12:00')
    other = chat.store.book('other-customer', 'corte', '2030-06-06', 'Pedro', '12:00')
    question = 'Não quero ver meus agendamentos. Quanto custa a barba e vocês abrem no domingo?'
    move = f"Reagendar #{original['id']} para sexta às 16h com Pedro"
    plans[question] = [{'kind': 'prices', 'service': 'barba'},
                       {'kind': 'business_info', 'topic': 'hours', 'weekday': 6}]
    plans[move] = [{'kind': 'reschedule', 'appointment_id': original['id'], 'day': '2030-06-07',
                    'time': '16:00', 'professional': 'Pedro'}]
    answer = chat.reply(customer, question, 'information')
    with chat.store.connect() as db:
        draft = ConversationStore.load(db, customer)
    before = chat.store.list()
    proposal = chat.process_turn(customer, move, 'move', confirmation_guard=lambda db, request: False)
    confirmation = chat.process_turn(customer, 'sim', 'confirm',
                                     confirmation_guard=lambda db, request: request == 'move')
    assert 'R$ 35' in answer and 'fechados' in answer and '#' not in answer
    assert draft == {} and before == [original, other], (answer, draft, proposal.text, confirmation.text)
    assert f"#{original['id']} de " in proposal.text and 'para 2030-06-07 às 16:00' in proposal.text
    assert 'alterado' in confirmation.text.lower()
    changed, = chat.store.list(customer)
    assert changed['id'] == original['id'] and changed['start_at'] == '2030-06-07T16:00:00'
    assert chat.store.list('other-customer') == [other]
    replay = chat.process_turn(customer, 'sim', 'confirm', confirmation_guard=lambda db, request: False)
    assert replay.replayed and replay.text == confirmation.text
    assert 'Ainda não há' in chat.reply(customer, 'sim', 'duplicate')
    assert chat.store.list(customer) == [changed]


def test_informational_lookup_with_unsupported_booking_plan_only_reads_own_appointments(integrity_chat):
    chat, customer, plans, start = integrity_chat
    own = chat.store.book(customer, 'corte', '2030-06-05', 'Pedro', '10:00')
    other = chat.store.book('other-customer', 'corte', '2030-06-05', 'Lucas', '10:00')
    chat.reply(customer, start, 'old-booking')
    question = 'Tenho algum horário marcado? Quanto custa a barba e vocês abrem no domingo?'
    plans[question] = [{'kind': 'prices', 'service': 'barba'},
                       {'kind': 'availability', 'service': 'barba', 'day': '2030-06-09'}]
    answer = chat.reply(customer, question, 'information')
    assert f"#{own['id']}" in answer and f"#{other['id']}" not in answer
    assert 'R$ 35' in answer and 'fechados' in answer and 'disponíveis' not in answer
    with chat.store.connect() as db:
        assert ConversationStore.load(db, customer) == {
            'service': 'corte', 'day': '2030-06-04', 'time': '10:00', 'professional': 'Pedro',
        }
    assert 'Ainda não há' in chat.reply(customer, 'sim', 'late-confirmation')
    assert chat.store.list() == [own, other]


@pytest.mark.parametrize('fresh', [
    'Quero agendar barba sexta às 16h com Lucas',
    'Quero um novo agendamento de barba sexta às 16h com Lucas',
])
def test_explicit_new_booking_and_cancellation_replace_reschedule_draft(integrity_chat, fresh):
    chat, customer, plans, _ = integrity_chat
    original = chat.store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    move = f"Reagendar #{original['id']} para quinta às 12h"
    cancel = f"Cancelar #{original['id']}"
    plans[move] = [{'kind': 'reschedule'}]
    plans[fresh] = [{'kind': 'book'}]
    plans[cancel] = [{'kind': 'cancel'}]
    chat.reply(customer, move, 'move')
    booking = chat.reply(customer, fresh, 'fresh')
    assert 'Barba com Lucas' in booking and '#' not in booking
    assert chat.store.list(customer) == [original]

    proposals = []

    def bound(db, request):
        proposals.append(request)
        return request == 'cancel'

    answer = chat.process_turn(customer, cancel, 'cancel', confirmation_guard=bound)
    assert f"#{original['id']}" in answer.text and chat.store.list(customer) == [original]
    assert 'cancelei' in chat.process_turn(customer, 'sim', 'confirm', confirmation_guard=bound).text.lower()
    assert proposals == ['cancel']
    assert chat.store.list(customer) == [{**original, 'status': 'cancelled'}]


@pytest.mark.parametrize('damaged', ['reschedule_id', 'professional', 'original'])
def test_reschedule_proposal_rejects_incompatible_draft(integrity_chat, damaged):
    chat, customer, plans, _ = integrity_chat
    original = chat.store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    move = f"Reagendar #{original['id']} para quinta às 12h"
    plans[move] = [{'kind': 'reschedule'}]
    chat.reply(customer, move, 'move')
    with chat.store.connect(write=True) as db:
        state = ConversationStore.load(db, customer)
        state.pop(damaged)
        ConversationStore.save(db, customer, state)
    assert 'atualizar a proposta' in chat.reply(customer, 'sim', 'confirm')
    assert chat.store.list(customer) == [original]


def test_cancellation_proposal_expires_after_target_moves(integrity_chat):
    chat, customer, plans, _ = integrity_chat
    original = chat.store.book(customer, 'corte', '2030-06-04', 'Pedro', '10:00')
    cancel = f"Cancelar #{original['id']}"
    plans[cancel] = [{'kind': 'cancel'}]
    chat.reply(customer, cancel, 'old-cancellation')
    changed = chat.store.reschedule(customer, original['id'], '2030-06-05', 'Lucas', '12:00',
                                    original_start=original['start_at'], original_professional='Pedro')
    assert 'atualizar a proposta' in chat.reply(customer, 'sim', 'stale-confirmation')
    assert chat.store.list(customer) == [changed]


def test_effective_service_and_date_render_in_corrected_availability(integrity_chat):
    chat, customer, plans, start = integrity_chat
    chat.reply(customer, start, 'book')
    service = 'Na verdade, quero só barba'
    day = 'Na verdade, prefiro quarta'
    plans[service] = [{'kind': 'book', 'service': 'barba'}]
    plans[day] = [{'kind': 'book', 'day': '2030-06-05'}]
    first = chat.reply(customer, service, 'service')
    second = chat.reply(customer, day, 'day')
    assert 'Barba em 2030-06-04' in first and 'Barba em 2030-06-05' in second
    assert 'Pedro' in second and chat.store.list(customer) == []


@pytest.mark.parametrize('model_time', [{}, {'time': '09:00'}])
def test_afternoon_request_filters_offers_even_when_planner_omits_period(integrity_chat, model_time):
    chat, customer, plans, _ = integrity_chat
    message = 'Quero agendar um corte na sexta à tarde.'
    plans[message] = [{'kind': 'book', 'service': 'corte', 'day': '2030-06-07', **model_time}]

    for request_id in ('afternoon', 'afternoon-repeated'):
        chat.reply(customer, message, request_id)
        with chat.store.connect() as db:
            slots = chat.load(db, customer)['offered_slots']
        assert slots
        assert all('12:00' <= slot['time'] < '18:00' for slot in slots)


def test_invalid_mixed_plan_keeps_all_grounded_clauses(integrity_chat):
    chat, customer, plans, _ = integrity_chat
    message = 'Quanto custa o corte? Vocês abrem no sábado? Tem corte sábado com Pedro entre 10h e 11h?'
    plans[message] = [{'kind': 'prices', 'service': 'corte'},
                      {'kind': 'availability', 'ordinal': 1}]
    reply = chat.reply(customer, message, 'grounded')
    assert 'Corte de cabelo: R$ 45' in reply and 'Sim. Atendemos' in reply
    assert all(f'{time} com Pedro' in reply for time in ('10:00', '10:30', '11:00'))
    assert '11:30 com' not in reply and chat.store.list() == []


@pytest.mark.parametrize('unclear, model_fields, missing', [
    ('Pode ser outro?', {}, 'explicar melhor'),
    ('Prefiro outro horário com Pedro', {'time': '10:00'}, 'Para qual horário'),
    ('Prefiro outra data às 11h', {'day': '2030-06-04', 'time': '11:00'}, 'Para qual data'),
])
def test_empty_model_booking_cannot_rearm_proposal_from_an_unresolved_reply(integrity_chat, unclear, model_fields, missing):
    chat, customer, plans, start = integrity_chat
    plans[unclear] = [{'kind': 'availability', **model_fields}]
    assert '2030-06-04 às 10:00' in chat.reply(customer, start, 'proposal')
    assert missing in chat.reply(customer, unclear, 'unclear')
    assert 'Ainda não há' in chat.reply(customer, 'sim', 'confirm')
    assert chat.store.list() == []


def test_benchmark_separates_wrong_model_constraints_from_application_reply(tmp_path, monkeypatch):
    from scripts.benchmark_turn_plan import CLOCK, CORPUS, measure, replay, summarize

    monkeypatch.setattr('app.agent.now', lambda: CLOCK)
    monkeypatch.setattr('app.booking.now', lambda: CLOCK)
    case = next(case for case in CORPUS if case.name == 'price_and_hours')

    def synthetic_provider(message, **context):
        assert message == case.message and context['business_context']['services']
        return TurnPlan(actions=[{'kind': 'prices', 'service': 'corte'},
                                 {'kind': 'business_info', 'topic': 'hours', 'weekday': 0}])

    plan, row = measure(case, synthetic_provider)
    assert row['latency_ms'] >= 0
    assert row['schema_valid'] and row['semantic_accuracy']
    assert not row['explicit_constraint_preservation'] and not row['multi_intent_completeness']
    row.update(replay(case, plan, tmp_path / 'benchmark.db'))
    assert 'fechados' in row['reply'] and 'Corte de cabelo: R$ 45' in row['reply']
    summary = summarize([row])
    assert summary['multi_intent_completeness'] == {'passed': 0, 'cases': 1}
    assert summary['unintended_mutations'] == summary['unrelated_disclosures'] == 0


def test_local_ollama_turn_plan_comparison(pytestconfig, monkeypatch, record_property):
    if not pytestconfig.getoption('--live-ollama'):
        pytest.skip('Pass --live-ollama to evaluate actual local Ollama inference')
    from scripts.benchmark_turn_plan import CLOCK, CORPUS, action_kind, measure, summarize

    monkeypatch.setenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1')
    monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')
    monkeypatch.setattr('app.agent.now', lambda: CLOCK)
    classifier_hits = 0
    classifier_seconds = []
    rows = []
    for case in CORPUS:
        started = perf_counter()
        old = parse_ai(case.message, 'ollama')
        classifier_seconds.append(perf_counter() - started)
        old_kinds = {
            'book': {'availability'}, 'info': {'prices', 'business_info', 'catalog'},
            'list': {'appointment_lookup'}, 'greeting': {'greeting'}, 'cancel': {'cancel'},
            'handoff': {'human_assistance'}, 'unknown': {'clarify'},
        }.get(old['intent'], set())
        expected = {action_kind(action) for action in case.expected}
        classifier_hits += int(len(expected) == 1 and bool(old_kinds & expected))

        _, row = measure(case, lambda message, **context: parse_turn_plan(message, 'ollama', **context))
        rows.append(row)

    summary = summarize(rows)
    planner_hits = summary['semantic_accuracy']['passed']
    valid_plans = summary['schema_valid']['passed']
    failures = [row for row in rows if not row['explicit_constraint_preservation']]
    record_property('legacy_classifier_accuracy', f'{classifier_hits}/{len(CORPUS)}')
    record_property('turn_plan_action_accuracy', f'{planner_hits}/{len(CORPUS)}')
    record_property('turn_plan_valid_plans', f'{valid_plans}/{len(CORPUS)}')
    record_property('legacy_classifier_mean_latency_ms', round(sum(classifier_seconds) * 1000 / len(CORPUS)))
    record_property('turn_plan_mean_latency_ms', summary['latency_ms']['mean'])
    record_property('turn_plan_mismatches', repr(failures))

    assert valid_plans >= len(CORPUS) - 1, failures
    assert planner_hits >= len(CORPUS) - 2, failures
