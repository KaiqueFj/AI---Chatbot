from datetime import timedelta
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from app.booking.store import BookingStore, BookingError, now
from app.main import create_app
from app.agent import Agent

@pytest.fixture
def day():
    d=now().date()+timedelta(days=1)
    while d.weekday()==6: d+=timedelta(days=1)
    return d.isoformat()
@pytest.fixture
def store(tmp_path): return BookingStore(tmp_path/'test.db')

def test_booking_and_overlap(store,day):
    a=store.book('a','combo',day,'Pedro','10:00')
    assert a['price']==70
    with pytest.raises(BookingError): store.book('b','corte',day,'Pedro','10:30')
    with pytest.raises(BookingError): store.book('a','corte',day,'Lucas','10:30')
    assert store.book('b','corte',day,'Lucas','10:30')['status']=='confirmed'
    assert store.book('c','corte',day,'Pedro','11:00')['status']=='confirmed'

def test_concurrent_booking(store,day):
    def attempt(n):
        try: store.book(str(n),'corte',day,'Pedro','12:00'); return True
        except BookingError: return False
    with ThreadPoolExecutor(max_workers=5) as pool: result=list(pool.map(attempt,range(5)))
    assert result.count(True)==1

@pytest.mark.parametrize('hour',['08:30','19:30','10:15','20:00'])
def test_invalid_combo_time(store,day,hour):
    with pytest.raises(BookingError): store.book('a','combo',day,'Pedro',hour)

def test_cancel_ownership(store,day):
    a=store.book('a','corte',day,'Pedro','10:00')
    with pytest.raises(BookingError): store.cancel('b',a['id'])
    store.cancel('a',a['id'])
    assert store.book('b','corte',day,'Pedro','10:00')['status']=='confirmed'

def test_chat_http(tmp_path,day, local_client):
    client=local_client(create_app(tmp_path/'http.db','demo')); sid=str(uuid4())
    def send(message):
        r=client.post('/api/chat',json={'session_id':sid,'message':message}); assert r.status_code==200; return r.json()['reply']
    assert 'R$ 45' in send('Quais são os preços?')
    assert 'disponíveis' in send(f'Quero cortar o cabelo {day} depois das 18h')
    assert 'Confirmar' in send('19h com Pedro')
    assert not client.get('/api/appointments').json()['appointments']
    assert 'Agendamento confirmado' in send('sim')
    assert 'Ainda não há' in send('sim')
    rows=client.get('/api/appointments').json()['appointments']; assert len(rows)==1
    assert 'confirmado' in send('Meus agendamentos')
    assert 'Cancelar' in send(f"cancelar {rows[0]['id']}")
    assert 'Agendamento cancelado' in send('sim')
    assert client.get('/api/appointments').json()['appointments'][0]['status']=='cancelled'
    assert client.get('/').status_code == 404
    assert client.get('/api/health').status_code == 200

def test_select_professional_after_time(store,day):
    agent=Agent(store); state={}
    assert 'Qual prefere?' in agent.reply('a',f'corte {day} 10h',state)
    assert 'Confirmar' in agent.reply('a','Pedro',state)
    assert 'confirmado' in agent.reply('a','sim',state)

def test_sunday_closed(store):
    d=now().date()+timedelta(days=1)
    while d.weekday()!=6: d+=timedelta(days=1)
    assert store.available('corte',d.isoformat())==[]
    with pytest.raises(BookingError): store.book('a','corte',d.isoformat(),'Lucas','10:00')

def test_failed_cancellation_invalidates_pending_booking(store, day):
    agent = Agent(store)
    state = {}
    assert 'Confirmar' in agent.reply('a', f'corte {day} 10h com Pedro', state)
    assert 'Informe o número' in agent.reply('a', 'cancelar', state)
    assert 'Ainda não há' in agent.reply('a', 'sim', state)
    assert store.list('a') == []


def test_unrelated_turn_invalidates_pending_cancellation(store, day):
    appointment = store.book('a', 'corte', day, 'Pedro', '10:00')
    agent = Agent(store)
    state = {}
    assert 'Cancelar' in agent.reply('a', f"cancelar {appointment['id']}", state)
    assert 'R$ 45' in agent.reply('a', 'quais são os preços?', state)
    assert 'Ainda não há' in agent.reply('a', 'sim', state)
    assert store.list('a')[0]['status'] == 'confirmed'


def test_availability_excludes_customer_overlap(store, day):
    store.book('a', 'combo', day, 'Pedro', '10:00')
    slots = store.available('corte', day, 'Lucas', '10:30', customer_id='a')
    assert not any(slot['time'] == '10:30' for slot in slots)
    assert {'time': '11:00', 'professional': 'Lucas'} in slots
    assert {'time': '10:30', 'professional': 'Lucas'} in store.available(
        'corte', day, 'Lucas', '10:30', customer_id='b'
    )


def test_availability_rejects_timezone_bearing_time(store, day):
    with pytest.raises(BookingError, match='Horário inválido'):
        store.available('corte', day, after='10:00+01:00')


@pytest.mark.parametrize('payload', [
    {'intent': 'book', 'after': '10:00+01:00'},
    {'intent': 'book', 'service': ['corte', 'barba']},
    {'intent': 'cancel', 'appointment_id': True},
])
def test_invalid_provider_payload(payload):
    from pydantic import ValidationError

    from app.agent import ParsedIntent

    with pytest.raises(ValidationError):
        ParsedIntent.model_validate(payload)


def test_explicit_price_uses_catalog_in_ollama_mode(store, monkeypatch):
    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan',
                        lambda *args, **kwargs: TurnPlan(actions=[{'kind': 'clarify'}]))
    reply = Agent(store, 'ollama').reply('synthetic', 'qnt fica cabelo e barba?', {})
    assert 'Cabelo e barba: R$ 70' in reply


def test_ollama_partial_turn_preserves_earlier_booking_details(store, day, monkeypatch):
    from app.ai.turn_plan import TurnPlan
    monkeypatch.setattr('app.agent.parse_turn_plan', lambda *args, **kwargs: TurnPlan(actions=[
        {'kind': 'book', 'service': 'corte', 'day': '2099-01-01', 'time': '17:00'},
    ]))
    state = {'service': 'combo', 'day': day}
    reply = Agent(store, 'ollama').reply('synthetic', '19h com Pedro', state)
    assert 'Confirmar Cabelo e barba com Pedro' in reply
    assert f'{day} às 19:00' in reply
    assert store.list('synthetic') == []
