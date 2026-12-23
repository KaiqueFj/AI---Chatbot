import json
from datetime import datetime

import httpx
import pytest

from app.booking.store import BookingStore
from app.main import create_app as create_panel
from app.whatsapp.outbox import WhatsAppOutbox
from app.whatsapp_runtime import WhatsAppSettings, create_app
from scripts.simulations.whatsapp_webhook_rehearsal import signed_message
from .support import recorded_submission, wait_until


PHONE_ID = '990000000000001'
VERIFY_TOKEN = 'synthetic-verify-token-for-whatsapp'
APP_SECRET = 'synthetic-app-secret'
ACCESS_TOKEN = 'synthetic-access-token'
ADMIN_TOKEN = 'synthetic-admin-token-for-runtime'
ENDPOINT = '/webhooks/whatsapp'


@pytest.fixture
def runtime_env(tmp_path, monkeypatch):
    db_path = tmp_path / 'shared.db'
    env = {
        'DB_PATH': str(db_path),
        'AI_MODE': 'demo',
        'BUSINESS_CATALOG_PATH': 'tests/fixtures/barbershop_catalog.json',
        'BUSINESS_SCHEDULE_PATH': 'examples/barbershop_profile/schedule.json',
        'BARBER_ADMIN_TOKEN': ADMIN_TOKEN,
        'BARBER_WHATSAPP_ENABLED': '1',
        'BARBER_WHATSAPP_PHONE_NUMBER_ID': PHONE_ID,
        'BARBER_WHATSAPP_API_VERSION': 'v27.0',
        'BARBER_WHATSAPP_APP_SECRET': APP_SECRET,
        'BARBER_WHATSAPP_ACCESS_TOKEN': ACCESS_TOKEN,
        'BARBER_WHATSAPP_VERIFY_TOKEN': VERIFY_TOKEN,
        'BARBER_WHATSAPP_IDENTITY_KEY': 'ab' * 32,
        'BARBER_WHATSAPP_WHISPER_MODEL_PATH': '',
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    def monday():
        return datetime(2030, 6, 3, 8)

    monkeypatch.setattr('app.agent.now', monday)
    monkeypatch.setattr('app.booking.store.now', monday)
    return db_path


@pytest.mark.parametrize(('setting', 'value', 'error'), [
    ('BARBER_WHATSAPP_ENABLED', '', 'BARBER_WHATSAPP_ENABLED'),
    ('BARBER_WHATSAPP_ACCESS_TOKEN', '', 'BARBER_WHATSAPP_ACCESS_TOKEN'),
    ('BARBER_WHATSAPP_API_VERSION', 'https://invalid-secret-value', 'BARBER_WHATSAPP_API_VERSION'),
    ('BARBER_WHATSAPP_IDENTITY_KEY', 'abc', 'BARBER_WHATSAPP_IDENTITY_KEY'),
    ('BARBER_TENANTS_PATH', 'tenants.json', 'single-shop'),
    ('DB_PATH', '', 'DB_PATH or BARBER_POSTGRES_DSN'),
    ('BARBER_POSTGRES_DSN', 'ambiguous', 'DB_PATH or BARBER_POSTGRES_DSN'),
])
def test_invalid_runtime_configuration_fails_before_database_creation(runtime_env, monkeypatch, setting, value, error):
    monkeypatch.setenv(setting, value)
    with pytest.raises(ValueError, match=error) as rejected:
        create_app()
    assert not runtime_env.exists()
    assert not value or value not in str(rejected.value)


def post(client, message_id, text, phone_number_id=PHONE_ID, *, reply_to=None):
    body, signature = signed_message(APP_SECRET.encode(), phone_number_id, message_id, text, reply_to=reply_to)
    return client.post(ENDPOINT, content=body, headers={'X-Hub-Signature-256': signature})


def outbound_text(request):
    payload = json.loads(request.content)
    content = payload[payload['type']]['body']
    return content['text'] if payload['type'] == 'interactive' else content


def test_launcher_and_private_panel_share_booking_and_held_reply_state(runtime_env, caplog, local_client):
    sends = []
    panel = create_panel()
    admin = {'Authorization': f'Bearer {ADMIN_TOKEN}'}
    store = BookingStore(runtime_env)
    with store.connect(write=True) as db:
        WhatsAppOutbox.enqueue(
            db, 'Synthetic reply for a different sender', session_id='other-phone', request_id='other-request',
            phone_number_id='990000000000009', recipient_kind='phone', recipient='5511990000000',
        )

    def mock_meta(request):
        assert request.url == f'https://graph.facebook.com/v27.0/{PHONE_ID}/messages'
        assert request.headers['authorization'] == f'Bearer {ACCESS_TOKEN}'
        sends.append(outbound_text(request))
        if len(sends) == 2:
            return httpx.Response(400, json={'error': {'code': 131047}})
        return httpx.Response(200, json={'messages': [{'id': f'wamid.synthetic-runtime-{len(sends)}'}]})

    secrets = repr(WhatsAppSettings.from_environment())
    assert all(value not in secrets for value in (APP_SECRET, ACCESS_TOKEN, VERIFY_TOKEN))
    with local_client(panel) as dashboard:
        with local_client(create_app(transport=httpx.MockTransport(mock_meta))) as webhook:
            for path in ('/', '/docs', '/openapi.json', '/metrics', '/api/chat', '/api/appointments',
                         '/api/admin/whatsapp-held'):
                assert webhook.get(path).status_code == 404
            assert dashboard.get(ENDPOINT).status_code == 404
            params = {
                'hub.mode': 'subscribe', 'hub.verify_token': VERIFY_TOKEN, 'hub.challenge': '12345',
            }
            challenge = webhook.get(ENDPOINT, params=params)
            assert challenge.status_code == 200 and challenge.text == '12345'
            trailing_slash = webhook.get(ENDPOINT + '/', params=params, follow_redirects=False)
            assert trailing_slash.status_code == 404 and 'location' not in trailing_slash.headers
            assert post(webhook, 'wamid.foreign', 'Qual o preço?', '990000000000009').status_code == 200
            assert post(webhook, 'wamid.request', 'Quero combo premium amanhã às 10h com Pedro').status_code == 200
            wait_until(lambda: len(sends) == 1)
            assert 'R$ 80 (60 min)' in sends[0]
            assert sends[0].startswith('Olá! Vou cuidar do seu atendimento na Barbearia Ponto Certo.')
            assert 'terça-feira, 04/06 às 10:00' in sends[0]
            assert '2030-06-04' not in sends[0]
            assert post(webhook, 'wamid.request', 'Quero combo premium amanhã às 10h com Pedro').status_code == 200
            assert dashboard.get('/api/appointments', headers=admin).json() == {'appointments': []}
            wait_until(lambda: recorded_submission(store, 'wamid.synthetic-runtime-1'))
            assert post(webhook, 'wamid.confirm', 'sim', reply_to='wamid.synthetic-runtime-1').status_code == 200

            def held():
                return dashboard.get('/api/admin/whatsapp-held', headers=admin).json()['total']

            wait_until(lambda: held() == 1)
            booking, = dashboard.get('/api/appointments', headers=admin).json()['appointments']
            assert (booking['service'], booking['price'], booking['status']) == ('corte_barba_sobrancelha', 80, 'confirmed')
            assert dashboard.get('/api/admin/whatsapp-held').status_code == 401

        with local_client(create_app(transport=httpx.MockTransport(mock_meta))) as restarted:
            assert post(restarted, 'wamid.confirm', 'sim').status_code == 200
            assert post(restarted, 'wamid.after-restart', 'Quanto custa o combo premium?').status_code == 200
            wait_until(lambda: len(sends) == 3)
            assert sends[-1] == 'Corte, barba e sobrancelha custa R$ 80 e leva 60 min.'
            assert dashboard.get('/api/appointments', headers=admin).json() == {'appointments': [booking]}

    assert all(value not in caplog.text for value in (APP_SECRET, ACCESS_TOKEN, VERIFY_TOKEN, 'wamid.confirm'))
    with store.connect() as db:
        untouched = db.execute("SELECT ready_at FROM whatsapp_outbox WHERE session_id = 'other-phone'").fetchone()
    assert untouched is not None and untouched['ready_at'] == 0


@pytest.mark.parametrize('mode', ['demo', 'ollama'])
def test_configured_business_whatsapp_booking_and_replay(runtime_env, tmp_path, monkeypatch, pytestconfig, mode, local_client):
    calls = []
    if mode == 'ollama':
        if not pytestconfig.getoption('--live-ollama'):
            pytest.skip('Pass --live-ollama to exercise the configured runtime with the local model')
        from openai.resources.chat.completions import Completions

        original = Completions.create

        def trace(client, *args, **kwargs):
            response = original(client, *args, **kwargs)
            calls.append((str(client._client.base_url).rstrip('/'), response.model))
            return response

        monkeypatch.setenv('AI_MODE', 'ollama')
        monkeypatch.setenv('AI_MODEL', 'qwen2.5:3b')
        monkeypatch.setenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434/v1')
        monkeypatch.setenv('NO_PROXY', '127.0.0.1')
        monkeypatch.setattr(Completions, 'create', trace)
    worker_timeout = 50 if mode == 'ollama' else 5
    catalog = {
        'business_name': 'Barbearia Horizonte Lilás',
        'services': {
            'corte_tesoura': {
                'name': 'Corte na tesoura', 'price': 67, 'minutes': 45, 'aliases': ['tesoura'],
            },
            'barba_toalha': {
                'name': 'Barba com toalha quente', 'price': 38, 'minutes': 30, 'aliases': ['toalha quente'],
            },
        },
        'professionals': ['Janaína', 'Ravi'],
        'voice': {'greeting': 'Olá! Você está falando com a Barbearia Horizonte Lilás.'},
    }
    schedule = {
        'weekdays': [2],
        'opens_at': '14:15',
        'closes_at': '16:00',
        'slot_minutes': 15,
        'booking_horizon_days': 14,
    }
    for setting, filename, config in (
        ('BUSINESS_CATALOG_PATH', 'catalog.json', catalog),
        ('BUSINESS_SCHEDULE_PATH', 'schedule.json', schedule),
    ):
        path = tmp_path / filename
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        monkeypatch.setenv(setting, str(path))

    replies = []

    def mock_meta(request):
        assert request.url == f'https://graph.facebook.com/v27.0/{PHONE_ID}/messages'
        assert json.loads(request.content)['recipient'] == 'BR.990000000000003'
        replies.append(outbound_text(request))
        return httpx.Response(200, json={'messages': [{'id': f'wamid.custom-reply-{len(replies)}'}]})

    transport = httpx.MockTransport(mock_meta)
    with local_client(create_app(transport=transport)) as webhook:
        store = BookingStore(runtime_env)

        def send(message_id, message, *, reply_to=None):
            count = len(replies)
            assert post(webhook, message_id, message, reply_to=reply_to).status_code == 200
            wait_until(lambda: len(replies) == count + 1, timeout=worker_timeout)
            return replies[-1]

        assert 'Barbearia Horizonte Lilás' in send('wamid.custom-greeting', 'Olá')
        assert calls == []
        services = send('wamid.custom-services', 'Quais serviços vocês oferecem?')
        assert [line for line in services.splitlines() if line.startswith('- ') and ': R$ ' in line] == [
            '- Corte na tesoura: R$ 67 (45 min)', '- Barba com toalha quente: R$ 38 (30 min)',
        ]
        if mode == 'demo':
            assert '*Profissionais*\n- Janaína\n- Ravi' in services
        facts = send('wamid.custom-facts', 'Quanto custa a tesoura? Vocês abrem na terça?')
        assert 'Corte na tesoura custa R$ 67 e leva 45 min.' in facts
        assert 'Estamos fechados na terça-feira. Atendemos quarta, 14h15 às 16h.' in facts

        availability = send('wamid.custom-slots', 'Quero tesoura quarta entre 14h45 e 16h com Janaína')
        assert '*Horários para quarta-feira, 05/06*' in availability
        assert [line for line in availability.splitlines() if line.startswith('- ')] == [
            '- 14:45 com Janaína', '- 15:00 com Janaína', '- 15:15 com Janaína',
        ]
        proposal = send('wamid.custom-select', 'O segundo horário')
        assert 'Corte na tesoura' in proposal and 'R$ 67 (45 min)' in proposal
        assert 'quarta-feira, 05/06 às 15:00' in proposal and 'Janaína' in proposal
        assert store.list() == []

        proposal_id = f'wamid.custom-reply-{len(replies)}'
        wait_until(lambda: recorded_submission(store, proposal_id))
        calls_before_confirmation = len(calls)
        booked = send('wamid.custom-confirm', 'sim', reply_to=proposal_id)
        assert len(calls) == calls_before_confirmation
        appointment, = store.list()
        assert 'Agendamento de Corte na tesoura para quarta-feira, 05/06 às 15:00.' in booked
        assert f"- Profissional: Janaína\n- Valor: R$ 67\n- Agendamento: #{appointment['id']}" in booked
        assert {
            field: appointment[field] for field in ('service', 'professional', 'start_at', 'end_at', 'price', 'status')
        } == {
            'service': 'corte_tesoura', 'professional': 'Janaína',
            'start_at': '2030-06-05T15:00:00', 'end_at': '2030-06-05T15:45:00',
            'price': 67, 'status': 'confirmed',
        }

    count = len(replies)
    with local_client(create_app(transport=transport)) as restarted:
        assert post(restarted, 'wamid.custom-confirm', 'sim', reply_to=proposal_id).status_code == 200
        assert post(restarted, 'wamid.custom-list', 'Meus agendamentos').status_code == 200
        wait_until(lambda: recorded_submission(store, f'wamid.custom-reply-{count + 1}'), timeout=worker_timeout)
        assert len(replies) == count + 1
        assert '*Seus agendamentos*' in replies[-1] and f"#{appointment['id']}" in replies[-1]
        assert store.list() == [appointment]
    if mode == 'ollama':
        assert calls == [('http://127.0.0.1:11434/v1', 'qwen2.5:3b')] * 5


def test_whatsapp_formats_options_and_full_booking_lifecycle(runtime_env, local_client):
    replies = []

    def mock_meta(request):
        replies.append(outbound_text(request))
        return httpx.Response(200, json={'messages': [{'id': f'wamid.synthetic-format-{len(replies)}'}]})

    store = BookingStore(runtime_env)
    with local_client(create_app(transport=httpx.MockTransport(mock_meta))) as webhook:
        def send(text):
            count = len(replies)
            reply_to = f'wamid.synthetic-format-{count}' if text == 'sim' else None
            if reply_to:
                wait_until(lambda: recorded_submission(store, reply_to))
            assert post(webhook, f'wamid.format-{count}', text, reply_to=reply_to).status_code == 200
            wait_until(lambda: len(replies) == count + 1)
            return replies[-1]

        greeting = send('Olá')
        assert greeting == 'Olá! Vou cuidar do seu atendimento na Barbearia Ponto Certo. Como posso ajudar hoje?'
        services = send('Quais serviços vocês oferecem?')
        assert '*Serviços*\n- Corte de cabelo: R$ 45' in services
        assert '*Profissionais*\n- Pedro\n- Lucas' in services
        assert 'Vou cuidar do seu atendimento' not in services

        information = send('Quanto custa o corte? Vocês abrem no domingo?')
        assert 'Corte de cabelo custa R$ 45 e leva 30 min.' in information
        assert 'Estamos fechados no domingo.' in information
        assert send('Quais profissionais atendem?') == 'Nossa equipe tem Pedro e Lucas.'
        assert store.list() == []

        availability = send('Quero corte amanhã')
        assert '*Horários para terça-feira, 04/06*\n- 09:00 com Pedro' in availability
        assert '*Profissionais disponíveis*\n- Pedro\n- Lucas' in send('10h')
        proposal = send('10h com Pedro')
        assert 'terça-feira, 04/06 às 10:00' in proposal and 'Responda “sim”' in proposal
        assert store.list() == []
        booked = send('sim')
        assert 'Agendamento de Corte de cabelo para terça-feira, 04/06 às 10:00.' in booked
        assert '- Profissional: Pedro\n- Valor: R$ 45\n- Agendamento: #1' in booked
        booking, = store.list()
        assert booking['start_at'] == '2030-06-04T10:00:00'

        assert 'terça-feira, 04/06' in send('reagendar #1')
        move = send('quarta às 11h com Lucas')
        assert 'quarta-feira, 05/06 às 11:00' in move
        assert store.list() == [booking]
        assert 'quarta-feira, 05/06 às 11:00' in send('sim')
        changed, = store.list()
        assert changed['id'] == booking['id'] and changed['start_at'] == '2030-06-05T11:00:00'

        listing = send('Meus agendamentos')
        assert '*Seus agendamentos*\n- #1' in listing and 'quarta-feira, 05/06' in listing
        assert 'quarta-feira, 05/06' in send('Cancelar #1')
        assert store.list() == [changed]
        assert 'cancelei seu horário' in send('sim')
        cancelled, = store.list()
        assert cancelled['id'] == booking['id'] and cancelled['status'] == 'cancelled'


def test_studio_dashboard_updates_apply_to_signed_whatsapp_after_restart(runtime_env, monkeypatch, local_client):
    monkeypatch.setenv('BUSINESS_CATALOG_PATH', 'examples/barbershop_profile/catalog.json')
    profile_path = '/api/admin/business-profile'
    admin = {'Authorization': f'Bearer {ADMIN_TOKEN}'}
    sends = []
    store = BookingStore(runtime_env)

    def mock_meta(request):
        sends.append(outbound_text(request))
        return httpx.Response(200, json={'messages': [{'id': f'wamid.profile-reply-{len(sends)}'}]})

    def turn(client, message, *, reply_to=None, **identity):
        number = len(sends) + 1
        body, signature = signed_message(APP_SECRET.encode(), PHONE_ID, f'wamid.profile-turn-{number}',
                                         message, reply_to=reply_to, **identity)
        response = client.post(ENDPOINT, content=body, headers={'X-Hub-Signature-256': signature})
        assert response.status_code == 200
        wait_until(lambda: recorded_submission(store, f'wamid.profile-reply-{number}'))
        return sends[-1]

    transport = httpx.MockTransport(mock_meta)
    previous_proposal = 'Quero corte feminino amanhã às 10h com John'
    with local_client(create_panel()) as dashboard, local_client(create_app(transport=transport)) as whatsapp:
        assert whatsapp.get(profile_path, headers=admin).status_code == 404
        assert 'R$ 95 (60 min)' in turn(whatsapp, previous_proposal)
        profile = dashboard.get(profile_path, headers=admin).json()['profile']
        catalog = profile['catalog']
        catalog['business_name'] = 'Studio John Moraes Teste'
        catalog['address'] = 'Rua de Teste, 42'
        catalog['professionals'].append('Beatriz')
        catalog['services']['corte_feminino'].update(price=125, minutes=45)
        catalog['voice']['booking_success'] = 'Horário reservado pela Júlia!'
        catalog['voice']['greeting'] = 'Olá, sou a Júlia do Studio John Moraes Teste.'
        catalog['faqs'].append({'questions': ['Posso levar um acompanhante?'],
                                'answer': 'Você pode trazer um acompanhante.'})
        catalog['faqs'].append({'questions': ['Qual a regra do sinal?'],
                                'answer': 'Neste teste não pedimos sinal.'})
        profile['schedule'].update(opens_at='11:00', closes_at='18:00')
        result = dashboard.put(profile_path, json={**profile, 'revision': 0}, headers=admin)
        assert result.status_code == 200, result.text
        assert dashboard.get('/api/business').json()['business']['services']['corte_feminino']['price'] == 95

    with local_client(create_panel()) as dashboard, local_client(create_app(transport=transport)) as whatsapp:
        business = dashboard.get('/api/business').json()
        assert business['business']['name'] == catalog['business_name']
        assert business['business']['address'] == catalog['address']
        assert business['customer_greeting'] == catalog['voice']['greeting']
        assert 'atualizar a proposta' in turn(whatsapp, 'sim', reply_to='wamid.profile-reply-1')
        assert store.list() == []
        other_sender = 'BR.990000000000004'
        assert turn(whatsapp, 'Olá', sender=other_sender) == catalog['voice']['greeting']
        assert 'Rua de Teste, 42' in turn(whatsapp, 'Qual é o endereço?')
        assert 'R$ 125' in turn(whatsapp, 'Quanto custa o corte feminino?')
        assert '45 min' in turn(whatsapp, 'Qual a duração do corte feminino?')
        assert '11h às 18h' in turn(whatsapp, 'Qual o horário de funcionamento?')
        assert 'Beatriz' in turn(whatsapp, 'Quais são os profissionais?')
        assert turn(whatsapp, 'Posso levar um acompanhante?') == 'Você pode trazer um acompanhante.'
        assert turn(whatsapp, 'Qual a regra do sinal?') == 'Neste teste não pedimos sinal.'
        assert 'R$ 125 (45 min)' in turn(whatsapp, 'Quero corte feminino amanhã às 11h com Beatriz')
        proposal_id = f'wamid.profile-reply-{len(sends)}'
        turn(whatsapp, 'sim', sender=other_sender, reply_to=proposal_id)
        assert store.list() == []
        assert 'proposta atual' in turn(whatsapp, 'sim')
        assert store.list() == []
        assert 'Horário reservado pela Júlia!' in turn(whatsapp, 'sim', reply_to=proposal_id)
        appointment, = store.list()
        assert (appointment['professional'], appointment['price']) == ('Beatriz', 125)
        assert appointment['start_at'] == '2030-06-04T11:00:00'
        assert appointment['end_at'] == '2030-06-04T11:45:00'

@pytest.mark.parametrize('launcher', [create_panel, create_app])
def test_selected_postgres_profile_required(runtime_env, monkeypatch, launcher):
    from unittest.mock import MagicMock
    from app.business.profile import BusinessProfile
    from app.business.catalog import load_catalog
    from app.business.schedule import ScheduleSettings

    monkeypatch.setenv('DB_PATH', '')
    monkeypatch.setenv('BARBER_POSTGRES_DSN', 'synthetic')
    monkeypatch.setenv('BARBER_POSTGRES_SCHEMA', 'barber_tenant_my_shop')
    database = MagicMock()
    monkeypatch.setattr('app.booking.store.PostgresDatabase', database)
    db = database.return_value.connect.return_value.__enter__.return_value
    query = db.execute.return_value.fetchone
    query.return_value = None
    with pytest.raises(ValueError, match='saved profile'):
        launcher()
    database.assert_called_once_with('synthetic', 'barber_tenant_my_shop')

    profile = BusinessProfile(catalog=load_catalog('examples/barbershop_voice/catalog.json'),
                              schedule=ScheduleSettings())
    query.return_value = {'revision': 2, 'profile': profile.model_dump_json()}
    agent = MagicMock()
    monkeypatch.setattr('app.business.runtime.Agent', agent)
    launcher()
    store = agent.call_args.args[0]
    assert store.catalog == profile.catalog
    assert store.business_profile_revision == 2


def test_schema_cannot_redirect_sqlite_or_select_arbitrary_schema(runtime_env, monkeypatch):
    monkeypatch.setenv('BARBER_POSTGRES_SCHEMA', 'public')
    with pytest.raises(ValueError, match='BARBER_POSTGRES_SCHEMA'):
        create_app()
    monkeypatch.setenv('DB_PATH', '')
    monkeypatch.setenv('BARBER_POSTGRES_DSN', 'synthetic')
    with pytest.raises(ValueError, match='BARBER_POSTGRES_SCHEMA'):
        create_app()
    assert not runtime_env.exists()


def test_large_catalog_replies_once_and_oversize_does_not_block_queue(runtime_env, monkeypatch, local_client):
    from types import SimpleNamespace

    from openai.resources.chat.completions import Completions

    from app.ai.provider import COMPACT_PLANNER_INPUT_LIMIT, planner_input_bound

    catalog = runtime_env.with_suffix('.json')
    catalog.write_text(json.dumps({
        'services': {f'service_{i}': {
            'name': f'Tratamento capilar especial número {i}', 'price': 75, 'minutes': 45,
            'aliases': [f'hidratação especial {i}', f'serviço alternativo {i}'],
        } for i in range(24)},
        'professionals': ['Ana', 'Beatriz'],
    }), encoding='utf-8')
    monkeypatch.setenv('BUSINESS_CATALOG_PATH', str(catalog))
    monkeypatch.setenv('AI_MODE', 'openai')
    monkeypatch.setenv('AI_MODEL', 'gpt-4.1-mini')
    monkeypatch.setenv('OPENAI_API_KEY', 'synthetic-key')
    requests, replies = [], []

    def completion(client, **request):
        requests.append(request)
        action = {'kind': 'prices', 'service': 'service_23'}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({'actions': [action]})))])

    def send(request):
        replies.append(outbound_text(request))
        return httpx.Response(200, json={'messages': [{'id': f'wamid.reply-{len(replies)}'}]})

    monkeypatch.setattr(Completions, 'create', completion)
    with local_client(create_app(transport=httpx.MockTransport(send))) as webhook:
        monkeypatch.setattr('app.agent.COMPACT_PLANNER_INPUT_LIMIT', 5_000)
        assert post(webhook, 'wamid.long', 'Queria conhecer os tratamentos').status_code == 200
        wait_until(lambda: len(replies) == 1, timeout=15)
        assert 'uma pergunta por vez' in replies[0] and not requests
        monkeypatch.setattr('app.agent.COMPACT_PLANNER_INPUT_LIMIT', COMPACT_PLANNER_INPUT_LIMIT)
        question = 'Estava pensando na hidratacao especial 23, qual seria o investimento?'
        assert post(webhook, 'wamid.price', question).status_code == 200
        wait_until(lambda: len(replies) == 2, timeout=15)
        assert post(webhook, 'wamid.price', question).status_code == 200
    request, = requests
    assert planner_input_bound(request) <= COMPACT_PLANNER_INPUT_LIMIT
    raw, current = request['messages'][-1]['content'].split('\nPedido atual: ')
    assert current == question
    services = json.loads(raw.removeprefix('Contexto: '))['estabelecimento']['services']
    assert len(services) == 24 and 'hidratação especial 23' in services['service_23']
    assert len(services['service_2']) == 1
    assert len(replies) == 2 and 'R$ 75' in replies[1]
    assert BookingStore(runtime_env).list() == []
