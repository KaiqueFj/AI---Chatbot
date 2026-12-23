import json
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingConflict, BookingStore
from app.business.catalog import load_catalog
from app.main import create_app


TUESDAY = '2030-06-04'
WEDNESDAY = '2030-06-05'
SERVICE = {'name': 'Hidratação capilar', 'aliases': ['hidratar o cabelo'], 'price': 75, 'minutes': 60}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = datetime(2030, 6, 3, 8)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    path = tmp_path / 'catalog.json'
    monkeypatch.setenv('BUSINESS_CATALOG_PATH', str(path))

    def configure(service=None, *, professionals=('Júlia Nunes', 'Caio'), service_id='hidratacao'):
        contents = {'services': {service_id: service if service is not None else SERVICE},
                    'professionals': professionals}
        path.write_text(json.dumps(contents), encoding='utf-8-sig')
        return load_catalog(str(path))

    configure()
    return tmp_path / 'appointments.db', configure


def send(client, customer, message, request_id=None):
    response = client.post('/api/chat', json={
        'session_id': customer, 'message': message, 'request_id': request_id,
    })
    assert response.status_code == 200, response.text
    return response.json()['reply']


def propose(client, customer):
    return send(client, customer, 'Quero hidratar o cabelo amanhã às 10h com Julia Nunes')


def test_custom_catalog_and_quote_survive_restart_with_new_terms(setup, monkeypatch, local_client):
    path, configure = setup
    customer, new_customer, confirmation = (str(uuid4()) for _ in range(3))

    from app.ai.turn_plan import TurnPlan

    def planner(message, mode, **context):
        kind = 'catalog' if 'servi' in message.casefold() else 'book'
        return TurnPlan(actions=[{'kind': kind}])

    monkeypatch.setattr('app.agent.parse_turn_plan', planner)
    with local_client(create_app(path, 'ollama')) as client:
        business = client.get('/api/business').json()['business']
        assert business['services'] == {'hidratacao': {'name': SERVICE['name'], 'price': 75, 'minutes': 60}}
        assert business['professionals'] == ['Júlia Nunes', 'Caio']
        listing = send(client, customer, 'Quais serviços vocês oferecem?')
        assert 'Hidratação capilar: R$ 75 (60 min)' in listing and 'Júlia Nunes' in listing
        quote = propose(client, customer)
        assert 'com Júlia Nunes' in quote and 'R$ 75 (60 min)' in quote and '“sim”' in quote
        assert client.get('/api/appointments').json()['appointments'] == []

    catalog = configure({**SERVICE, 'price': 110, 'minutes': 30})
    with local_client(create_app(path, 'ollama')) as client:
        reply = send(client, customer, 'sim', confirmation)
        assert 'Agendamento confirmado!' in reply and 'R$ 75' in reply
        assert send(client, customer, 'sim', confirmation) == reply
        assert 'Ainda não há' in send(client, customer, 'sim')
        fresh = send(client, new_customer, 'Quero hidratar o cabelo amanhã às 11h com Julia Nunes')
        assert 'R$ 110 (30 min)' in fresh
        send(client, new_customer, 'sim')
    old, new = BookingStore(path, catalog=catalog).list()
    assert (old['start_at'], old['end_at'], old['price']) == (f'{TUESDAY}T10:00:00', f'{TUESDAY}T11:00:00', 75)
    assert (new['start_at'], new['end_at'], new['price']) == (f'{TUESDAY}T11:00:00', f'{TUESDAY}T11:30:00', 110)


def test_default_catalog_keeps_the_combo_for_haircut_and_beard(setup, monkeypatch):
    path, _ = setup
    monkeypatch.setenv('BUSINESS_CATALOG_PATH', '')
    with TestClient(create_app(path, 'demo')) as client:
        reply = send(client, str(uuid4()), 'Quero corte de cabelo e barba amanhã às 10h com Pedro')
    assert 'Confirmar Cabelo e barba' in reply and 'R$ 70 (60 min)' in reply


def test_overlap_at_confirmation_uses_original_quoted_duration(setup):
    path, configure = setup
    customer = str(uuid4())
    with TestClient(create_app(path, 'demo')) as client:
        assert '60 min' in propose(client, customer)

    catalog = configure({**SERVICE, 'minutes': 30}, professionals=('JULIA NUNES', 'Caio'))
    store = BookingStore(path, catalog=catalog)
    assert any(slot['time'] == '10:00' for slot in store.available('hidratacao', TUESDAY, 'Julia Nunes'))
    other = store.book('synthetic-other', 'hidratacao', TUESDAY, 'Julia Nunes', '10:30')
    with TestClient(create_app(path, 'demo')) as client:
        assert 'indisponível' in send(client, customer, 'sim')
    assert store.list() == [other]


@pytest.mark.parametrize('removed', ['service', 'professional'])
def test_removed_catalog_entry_invalidates_pending_booking(setup, removed):
    path, configure = setup
    customer = str(uuid4())
    with TestClient(create_app(path, 'demo')) as client:
        assert '“sim”' in propose(client, customer)

    if removed == 'service':
        configure({'name': 'Toalha quente', 'price': 20, 'minutes': 30}, service_id='toalha')
        reason = 'Serviço inválido'
    else:
        configure(professionals=('Caio',))
        reason = 'Profissional inválido'
    with TestClient(create_app(path, 'demo')) as client:
        assert reason in send(client, customer, 'sim')
    assert BookingStore(path).list() == []


def test_retired_service_can_be_rescheduled_at_original_terms(setup):
    path, configure = setup
    customer = str(uuid4())
    original = BookingStore(path, catalog=configure()).book(customer, 'hidratacao', TUESDAY, 'Júlia Nunes', '10:00')
    catalog = configure({'name': 'Toalha quente', 'price': 20, 'minutes': 30},
                        professionals=('Caio',), service_id='toalha')
    with TestClient(create_app(path, 'demo')) as client:
        assert 'R$ 75' in send(client, customer, 'meus agendamentos')
        assert 'Vamos alterar' in send(client, customer, f"reagendar #{original['id']}")
        assert '“sim”' in send(client, customer, 'quarta às 11h com Caio')
        assert 'Agendamento alterado!' in send(client, customer, 'sim')
    assert BookingStore(path, catalog=catalog).list() == [{
        **original, 'professional': 'Caio', 'start_at': f'{WEDNESDAY}T11:00:00', 'end_at': f'{WEDNESDAY}T12:00:00',
    }]


def test_capitalization_and_accents_cannot_bypass_existing_professional_overlap(setup):
    path, configure = setup
    before = BookingStore(path, catalog=configure())
    before.book('synthetic-first', 'hidratacao', TUESDAY, 'Júlia Nunes', '10:00')
    after = BookingStore(path, catalog=configure(professionals=('JULIA NUNES', 'Caio')))
    assert all(slot['time'] not in ('10:00', '10:30')
               for slot in after.available('hidratacao', TUESDAY, 'Julia Nunes'))
    with pytest.raises(BookingConflict):
        after.book('synthetic-second', 'hidratacao', TUESDAY, 'Julia Nunes', '10:30')


def test_legacy_proposal_needs_a_fresh_quote(setup):
    path, _ = setup
    customer = str(uuid4())
    store = BookingStore(path)
    with TestClient(create_app(path, 'demo')) as client:
        with store.connect(write=True) as db:
            db.execute('INSERT INTO chat_drafts(session_id, state) VALUES (?, ?)', (customer, json.dumps({
                'pending_book': True, 'service': 'hidratacao', 'day': TUESDAY,
                'professional': 'Júlia Nunes', 'time': '10:00',
            })))
        assert 'atualizar a proposta' in send(client, customer, 'sim')
        assert store.list() == []
        assert '“sim”' in propose(client, customer)
        assert 'confirmado' in send(client, customer, 'sim').lower()


@pytest.mark.parametrize('contents', [
    {'services': {}, 'professionals': ['Caio']},
    {'services': {'hidratacao': {**SERVICE, 'price': '75'}}, 'professionals': ['Caio']},
    {'services': {'hidratacao': {**SERVICE, 'minutes': 0}}, 'professionals': ['Caio']},
    {'services': {'INVALID KEY': SERVICE}, 'professionals': ['Caio']},
    {'services': {'hidratacao': SERVICE}, 'professionals': ['Júlia', 'Julia']},
    {'services': {'hidratacao': SERVICE, 'outro': {**SERVICE, 'name': 'Outro'}}, 'professionals': ['Caio']},
])
def test_invalid_catalog_prevents_app_startup(tmp_path, monkeypatch, contents):
    path = tmp_path / 'invalid.json'
    path.write_text(json.dumps(contents), encoding='utf-8')
    monkeypatch.setenv('BUSINESS_CATALOG_PATH', str(path))
    database = tmp_path / 'untouched.db'
    with pytest.raises(ValueError, match='Invalid BUSINESS_CATALOG_PATH'):
        create_app(database, 'demo')
    assert not database.exists()
