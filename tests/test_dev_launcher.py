"""Local launcher checks. No external processes, accounts or network traffic."""

import sys
from types import SimpleNamespace

import pytest

from scripts import dev
from test_supabase_admin_auth import configure_supabase


@pytest.fixture
def profile(monkeypatch):
    configure_supabase(monkeypatch)
    settings = {k: v for k, v in dev.os.environ.items() if k.startswith(('BARBER_ADMIN_', 'BARBER_SUPABASE_'))}
    settings.update(BARBER_POSTGRES_DEV_DSN='restricted', AI_MODE='demo')
    values = {
        'BUSINESS_CATALOG_PATH': 'examples/barbershop_profile/catalog.json',
        'BUSINESS_SCHEDULE_PATH': 'examples/barbershop_profile/schedule.json',
        'BARBER_ADMIN_TOKEN': 'a' * 32,
        'BARBER_WHATSAPP_ENABLED': '1',
        'BARBER_WHATSAPP_API_VERSION': 'v27.0',
        'BARBER_WHATSAPP_PHONE_NUMBER_ID': '123',
        'BARBER_WHATSAPP_VERIFY_TOKEN': 'v' * 32,
        'BARBER_WHATSAPP_IDENTITY_KEY': '0' * 64,
        'BARBER_WHATSAPP_APP_SECRET': 's' * 16,
        'BARBER_WHATSAPP_ACCESS_TOKEN': 'fake',
    }
    monkeypatch.setattr(dev, 'dotenv_values', lambda path, **kwargs: values if path.name == '.env.whatsapp-test' else settings)
    return values, settings


def test_both_commands_ignore_stale_terminal(profile, monkeypatch):
    monkeypatch.setenv('BARBER_ADMIN_USER_IDS', 'stale')
    monkeypatch.setenv('BARBER_POSTGRES_DEV_DSN', 'other')
    monkeypatch.setenv('DB_PATH', 'other.sqlite')
    dashboard = dev.backend_env()
    api, channel = dev.whatsapp_envs()
    for env in dashboard, api, channel:
        assert env['BARBER_POSTGRES_DEV_DSN'] == 'restricted'
        assert 'DB_PATH' not in env
    for env in dashboard, api:
        assert env['BARBER_ADMIN_USER_IDS'] == profile[1]['BARBER_ADMIN_USER_IDS']
    assert dev.os.environ['BARBER_ADMIN_USER_IDS'] == 'stale'


def test_dashboard_only_loads_local_settings(monkeypatch, tmp_path):
    monkeypatch.setattr(dev, 'ROOT', tmp_path)
    (tmp_path / '.env').write_text(
        'BARBER_POSTGRES_DEV_DSN=isolated\nBARBER_POSTGRES_DSN=shared\n'
        'BARBER_WHATSAPP_ACCESS_TOKEN=fake\nAI_MODE=demo\n', encoding='utf-8')
    env = dev.backend_env()
    assert env['AI_MODE'] == 'demo' and env['PYTHON_DOTENV_DISABLED'] == '1'
    assert 'BARBER_POSTGRES_DSN' not in env and 'BARBER_WHATSAPP_ACCESS_TOKEN' not in env


def test_incomplete_development_profile_cannot_fall_back_to_shared_db(monkeypatch, tmp_path):
    monkeypatch.setattr(dev, 'ROOT', tmp_path)
    monkeypatch.setenv('BARBER_POSTGRES_DEV_DSN', 'stale')
    monkeypatch.setenv('BARBER_POSTGRES_DSN', 'shared')
    (tmp_path / '.env').write_text('AI_MODE=demo\n', encoding='utf-8')
    with pytest.raises(SystemExit, match='BARBER_POSTGRES_DEV_DSN'):
        dev.backend_env()


def test_offline_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('BARBER_POSTGRES_DEV_DSN', 'unused')
    monkeypatch.setenv('AI_MODE', 'openai')
    monkeypatch.setenv('BARBER_WHATSAPP_ENABLED', '1')
    monkeypatch.setattr(dev, 'dotenv_values', lambda *args, **kwargs: pytest.fail('read profile'))
    env = dev.studio_env()
    assert 'AI_MODE' not in env and env['PYTHON_DOTENV_DISABLED'] == '1'
    assert not any(key.startswith('BARBER_') for key in env)


@pytest.mark.parametrize('key', ['BARBER_POSTGRES_DSN', 'BARBER_POSTGRES_DEV_DSN',
                                 'BARBER_WHATSAPP_VERIFY_TOKEN', 'BUSINESS_CATALOG_PATH'])
def test_rejects_invalid_channel(profile, key):
    profile[0][key] = 'invalid'
    with pytest.raises(SystemExit):
        dev.whatsapp_envs()


@pytest.mark.parametrize('key', ['BARBER_POSTGRES_DEV_DSN', 'BARBER_ADMIN_AUTH_MODE'])
def test_whatsapp_requires_development_database_and_supabase_login(profile, monkeypatch, key):
    monkeypatch.setenv('BARBER_POSTGRES_DSN', 'shared')
    profile[1][key] = ''
    with pytest.raises(SystemExit, match=key):
        dev.whatsapp_envs()


def test_tunnel_does_not_log_queries(capsys):
    url = 'https://example.trycloudflare.com'
    dev.tunnel_output(SimpleNamespace(stdout=[
        f'| {url} |', f'error {url}/webhooks/whatsapp?hub.verify_token=private', 'status 429',
    ]))
    text = capsys.readouterr().out
    assert text.count(url + dev.HOOK) == 1 and 'private' not in text and '429' in text


@pytest.mark.parametrize('answer', ['SIM', 'no', 'check'])
def test_channel_lifecycle(monkeypatch, tmp_path, profile, answer):
    monkeypatch.setattr(dev, 'ROOT', tmp_path)
    (tmp_path / '.venv').mkdir()
    (tmp_path / '.venv/cloudflared.exe').touch()
    monkeypatch.setattr(dev, 'NEXT', tmp_path / 'next')
    dev.NEXT.touch()
    monkeypatch.setattr(dev, 'check_ports', lambda ports: None)
    monkeypatch.setattr(sys, 'argv', ['dev', '--whatsapp'] + (['--check'] if answer == 'check' else []))
    monkeypatch.setattr('builtins.input', lambda message: answer)
    monkeypatch.setenv('BARBER_POSTGRES_DSN', 'not-for-children')
    commands, stopped = [], []

    def spawn(command, *, env, **kwargs):
        process = SimpleNamespace(command=command, env=env, poll=lambda: None, stdout=[])
        commands.append(process)
        return process

    def interrupt(seconds):
        if seconds == 0.5:
            raise KeyboardInterrupt

    monkeypatch.setattr(dev.subprocess, 'Popen', spawn)
    monkeypatch.setattr(dev, 'stop', stopped.append)
    monkeypatch.setattr(dev.time, 'sleep', interrupt)
    monkeypatch.setattr(dev.httpx.Client, 'get', lambda self, url: SimpleNamespace(
        status_code=403 if url.endswith(dev.HOOK) else 200))
    if answer == 'no':
        with pytest.raises(SystemExit, match='Cancelado'):
            dev.main()
    else:
        dev.main()
    if answer != 'SIM':
        assert not commands and not list((tmp_path / '.venv').glob('*.sqlite'))
        return
    api, channel, ui, tunnel = commands
    assert api.env['BARBER_POSTGRES_DEV_DSN'] == channel.env['BARBER_POSTGRES_DEV_DSN'] == 'restricted'
    assert api.env['BARBER_ADMIN_AUTH_MODE'] == 'supabase'
    assert channel.env['BARBER_WHATSAPP_ACCESS_TOKEN'] == 'fake'
    assert '--development-test-channel' in channel.command
    assert 'BARBER_SUPABASE_AUTH_KEY' not in channel.env and 'BARBER_WHATSAPP_ACCESS_TOKEN' not in api.env
    assert all('BARBER_ADMIN_TOKEN' not in proc.env and 'BARBER_POSTGRES_DSN' not in proc.env for proc in commands)
    assert all('DB_PATH' not in proc.env and proc.env['PYTHON_DOTENV_DISABLED'] == '1' for proc in (api, channel))
    assert all('BARBER_POSTGRES_DEV_DSN' not in proc.env for proc in (ui, tunnel))
    assert all('BARBER_WHATSAPP_ACCESS_TOKEN' not in proc.env for proc in (ui, tunnel))
    assert ui.env['ATENDEFLOW_BACKEND_URL'] == dev.API
    assert tunnel.command[tunnel.command.index('--url') + 1] == dev.CHANNEL
    assert stopped == commands[::-1]


@pytest.mark.parametrize('mode', ['demo', 'ollama', 'openai'])
def test_provider_from_dotenv_reaches_both_runtimes(profile, monkeypatch, mode):
    from app import whatsapp_runtime as runtime

    profile[1].update(AI_MODE=mode, AI_MODEL='fictional', OPENAI_API_KEY='fake',
                      OLLAMA_BASE_URL='http://localhost:11434/v1', OLLAMA_TIMEOUT_SECONDS='12')
    monkeypatch.setenv('AI_MODE', 'stale')
    monkeypatch.setenv('OPENAI_API_KEY', 'stale')
    api, channel = dev.whatsapp_envs()
    for env in dev.backend_env(), api, channel:
        assert env['AI_MODE'] == mode
        assert env.get('AI_MODEL') == ('fictional' if mode != 'demo' else None)
        assert env.get('OPENAI_API_KEY') == ('fake' if mode == 'openai' else None)
        assert env.get('OLLAMA_TIMEOUT_SECONDS') == ('12' if mode == 'ollama' else None)
    monkeypatch.setattr(dev.os, 'environ', channel)
    monkeypatch.setattr(runtime, 'load_business_profile', lambda: (None, None))
    monkeypatch.setattr(runtime, 'create_conversations', lambda **kwargs: SimpleNamespace(
        mode=kwargs.get('mode') or dev.os.getenv('AI_MODE'), store=SimpleNamespace(business_profile_revision=1)))
    monkeypatch.setattr(runtime, 'create_whatsapp_service', lambda settings, conversations, **kw: conversations)
    assert runtime.create_app(development_test_channel=True).mode == mode


@pytest.mark.parametrize('mode,missing', [('', 'AI_MODE'), ('invalid', 'AI_MODE'),
                                         ('ollama', 'AI_MODEL'), ('openai', 'OPENAI_API_KEY')])
def test_invalid_provider_stops_both_launchers(profile, mode, missing):
    profile[1].update(AI_MODE=mode, AI_MODEL='fictional' if mode == 'openai' else '')
    for launch in dev.backend_env, dev.whatsapp_envs:
        with pytest.raises(SystemExit, match=missing):
            launch()
