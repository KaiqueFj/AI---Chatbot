import json
import re
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking import BookingStore
from app.turn_plan import TurnPlan
from app.main import create_app

TODAY = '2026-11-26'
TOMORROW = '2026-11-27'
FIRST_CHOICE = 'o primeiro horário tá bom'
REJECT_SLOT = 'esse horário não vai dar'
EARLIER = 'tem algo mais cedo?'
AVAILABILITY = 'corte amanhã depois das 15h'


def send(client, session, message, request_id=None):
    body = {'session_id': str(session), 'message': message}
    if request_id is not None:
        body['request_id'] = str(request_id)
    return client.post('/api/chat', json=body)


def reply(client, session, message):
    response = send(client, session, message)
    assert response.status_code == 200, response.text
    return response.json()['reply']


def displayed_slots(response):
    return re.findall(r'(?m)^\s*•\s*(\d{2}:\d{2}) com (Lucas|Pedro)\s*$', response)


def assert_proposal(response, service, day, slot):
    hour, professional = slot
    assert f'{service} com {professional}' in response
    assert day in response
    assert hour in response
    assert 'sim' in response.lower()
    assert 'Agendamento confirmado!' not in response


def assert_unarmed(client, session):
    response = reply(client, session, 'sim')
    assert 'Agendamento confirmado!' not in response
    assert 'Agendamento cancelado.' not in response


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    path = tmp_path / 'recovery.db'
    clock = datetime(2026, 11, 26, 8, 30)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    monkeypatch.setattr('app.booking.now', lambda: clock)
    provider_calls = []

    def classify(message, mode, **context):
        assert mode == 'ollama'
        provider_calls.append(message)
        if message == 'forçar falha do provedor':
            raise TimeoutError('synthetic provider failure')
        if 'aparar as pontas' in message:
            return TurnPlan(actions=[{'kind': 'book', 'service': 'corte'}])
        if message == 'Não preciso de nada':
            return TurnPlan(actions=[{'kind': 'clarify'}])
        if message in {FIRST_CHOICE, REJECT_SLOT, EARLIER}:
            return TurnPlan(actions=[{'kind': 'availability'}])
        return TurnPlan(actions=[{'kind': 'book'}])

    monkeypatch.setattr('app.agent.parse_turn_plan', classify)
    return path, BookingStore(path), provider_calls


def test_first_choice_selects_exact_offered_row_after_restart(scenario):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        offered = displayed_slots(reply(client, session, AVAILABILITY))
        assert len(offered) > 1

    with TestClient(create_app(path, 'ollama')) as client:
        other = uuid4()
        reply(client, other, FIRST_CHOICE)
        assert_unarmed(client, other)
        assert store.list() == []
        proposal = reply(client, session, FIRST_CHOICE)
        assert_proposal(proposal, 'Corte de cabelo', TOMORROW, offered[0])
        assert store.list() == []
        assert 'Agendamento confirmado!' in reply(client, session, 'sim')

    row, = store.list(str(session))
    assert (row['start_at'], row['professional']) == (f'{TOMORROW}T{offered[0][0]}:00', offered[0][1])
    assert row['status'] == 'confirmed'


def test_rejecting_pending_slot_disarms_it_and_offers_alternatives(scenario):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        assert_proposal(
            reply(client, session, 'corte amanhã 15h30 com Pedro'),
            'Corte de cabelo', TOMORROW, ('15:30', 'Pedro'),
        )
        alternatives = displayed_slots(reply(client, session, REJECT_SLOT))
        assert alternatives
        assert all(hour != '15:30' for hour, _ in alternatives)
        assert_unarmed(client, session)
        assert store.list() == []


@pytest.mark.parametrize('initial', [
    AVAILABILITY,
    'corte amanhã 15h30 com Pedro',
    'corte amanhã 15h30',
])
def test_earlier_request_only_offers_times_before_reference(scenario, initial):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        previous = reply(client, session, initial)
        prior_slots = displayed_slots(previous)
        reference = prior_slots[0][0] if initial == AVAILABILITY else '15:30'
        alternatives = displayed_slots(reply(client, session, EARLIER))
        assert alternatives
        assert all(hour < reference for hour, _ in alternatives)
        assert_unarmed(client, session)
        assert store.list() == []


def test_any_professional_clears_conflicting_preference(scenario):
    path, store, _ = scenario
    session = uuid4()
    store.book('synthetic-competing-customer', 'corte', TOMORROW, 'Pedro', '15:30')
    with TestClient(create_app(path, 'ollama')) as client:
        initial = displayed_slots(reply(client, session, 'corte amanhã depois das 15h com Pedro'))
        assert initial and all(professional == 'Pedro' for _, professional in initial)
        proposed = reply(client, session, 'qualquer barbeiro serve às 15h30')
        assert_proposal(proposed, 'Corte de cabelo', TOMORROW, ('15:30', 'Lucas'))
        assert store.list(str(session)) == []
        assert 'Agendamento confirmado!' in reply(client, session, 'sim')

    row, = store.list(str(session))
    assert row['professional'] == 'Lucas'
    assert row['start_at'] == f'{TOMORROW}T15:30:00'


def test_abbreviated_today_and_indirect_service_are_grounded(scenario):
    path, store, calls = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        message = 'quero aparar as pontas hj às 15h30 com Pedro'
        proposed = reply(client, session, message)
        assert message in calls
        assert_proposal(proposed, 'Corte de cabelo', TODAY, ('15:30', 'Pedro'))
        assert store.list() == []
        assert 'Agendamento confirmado!' in reply(client, session, 'sim')

    row, = store.list(str(session))
    assert row['service'] == 'corte'
    assert row['start_at'] == f'{TODAY}T15:30:00'


@pytest.mark.parametrize('interruption, status', [
    ('Não preciso de nada', 200),
    ('recomeçar', 200),
    ('forçar falha do provedor', 502),
])
def test_interruption_expires_displayed_offer_even_after_restart(scenario, interruption, status):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        assert displayed_slots(reply(client, session, AVAILABILITY))
        assert send(client, session, interruption).status_code == status

    with TestClient(create_app(path, 'ollama')) as client:
        chosen = reply(client, session, FIRST_CHOICE)
        assert 'Confirmar Corte de cabelo' not in chosen
        assert_unarmed(client, session)
        assert store.list() == []


def test_claimed_first_slot_never_silently_substitutes_new_first(scenario):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        offered = displayed_slots(reply(client, session, AVAILABILITY))
        assert len(offered) >= 2
        first_hour, first_professional = offered[0]
        assert 'R$ 45' in reply(client, session, 'Quais são os preços?')
        store.book('synthetic-competing-customer', 'corte', TOMORROW, first_professional, first_hour)
        recovered = reply(client, session, FIRST_CHOICE)
        alternatives = displayed_slots(recovered)
        assert alternatives
        assert offered[0] not in alternatives
        assert 'Confirmar Corte de cabelo' not in recovered
        assert_unarmed(client, session)
        assert store.list(str(session)) == []

        selected_hour, selected_professional = alternatives[0]
        new_proposal = reply(client, session, f'{selected_hour} com {selected_professional}')
        assert_proposal(new_proposal, 'Corte de cabelo', TOMORROW, alternatives[0])
        assert store.list(str(session)) == []
        assert 'Agendamento confirmado!' in reply(client, session, 'sim')

    own, = store.list(str(session))
    assert own['start_at'] == f'{TOMORROW}T{selected_hour}:00'
    assert own['professional'] == selected_professional



def test_ordinal_without_an_offer_never_creates_a_booking(scenario):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        selection = reply(client, session, FIRST_CHOICE)
        assert 'Responda “sim”' not in selection
        assert_unarmed(client, session)
        assert store.list() == []


def test_second_offered_row_keeps_its_professional_at_the_same_time(scenario):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        offered = displayed_slots(reply(client, session, AVAILABILITY))
        assert len(offered) >= 2
        assert offered[0][0] == offered[1][0]
        assert offered[0][1] != offered[1][1]
        assert 'R$ 45' in reply(client, session, 'Quais são os preços?')
        proposal = reply(client, session, 'o segundo horário tá bom')
        assert_proposal(proposal, 'Corte de cabelo', TOMORROW, offered[1])
        assert store.list() == []
        assert 'Agendamento confirmado!' in reply(client, session, 'sim')

    row, = store.list(str(session))
    assert (row['start_at'], row['professional']) == (f'{TOMORROW}T{offered[1][0]}:00', offered[1][1])


def test_replaying_expired_offer_does_not_rearm_ordinal_selection(scenario):
    path, store, _ = scenario
    session, request_id = uuid4(), uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        original = send(client, session, AVAILABILITY, request_id)
        assert original.status_code == 200
        assert displayed_slots(original.json()['reply'])
        reply(client, session, 'recomeçar')

    with TestClient(create_app(path, 'ollama')) as client:
        replay = send(client, session, AVAILABILITY, request_id)
        assert replay.status_code == 200
        assert replay.json() == original.json()
        selection = reply(client, session, FIRST_CHOICE)
        assert 'Responda “sim”' not in selection
        assert_unarmed(client, session)
        assert store.list() == []


@pytest.mark.parametrize('offer', [None, [
    {'time': '15:00', 'professional': 'Pedro'},
    {'time': '15:30+01:00', 'professional': 'Lucas'},
]], ids=['legacy-draft', 'malformed-offer'])
def test_ordinal_ignores_legacy_or_malformed_options(scenario, offer):
    path, store, _ = scenario
    session = uuid4()
    app = create_app(path, 'ollama')
    state = {'service': 'corte', 'day': TOMORROW, 'professional': 'Pedro', 'time': '15:00'}
    if offer is not None:
        state['offered_slots'] = offer
    with store.connect(write=True) as db:
        db.execute(
            'INSERT INTO chat_drafts(session_id, state) VALUES (?, ?)',
            (str(session), json.dumps(state)),
        )

    with TestClient(app) as client:
        selection = reply(client, session, FIRST_CHOICE)
        assert 'Responda “sim”' not in selection
        assert_unarmed(client, session)
        assert store.list() == []



def test_ordinal_selects_from_professionals_at_explicit_time(scenario):
    path, store, _ = scenario
    session = uuid4()
    with TestClient(create_app(path, 'ollama')) as client:
        options = reply(client, session, 'corte amanhã 15h30')
        assert options.index('Lucas') < options.index('Pedro')
        proposal = reply(client, session, 'a segunda opção')
        assert_proposal(proposal, 'Corte de cabelo', TOMORROW, ('15:30', 'Pedro'))
        assert store.list() == []
        assert 'Agendamento confirmado!' in reply(client, session, 'sim')

    row, = store.list(str(session))
    assert row['professional'] == 'Pedro'
    assert row['start_at'] == f'{TOMORROW}T15:30:00'
