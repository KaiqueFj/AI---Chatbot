"""Windows development launcher. The application processes stay independent."""

import argparse
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path
from threading import Thread
from uuid import uuid4

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'frontend'
NEXT = FRONTEND / 'node_modules/next/dist/bin/next'
HOST = '127.0.0.1'
API = f'http://{HOST}:8000'
PANEL = f'http://{HOST}:3000'
CHANNEL = f'http://{HOST}:8001'
HOOK = '/webhooks/whatsapp'


PRIVATE_PREFIXES = ('BARBER_', 'AI_', 'BUSINESS_', 'CONVERSATION_', 'OLLAMA_', 'OPENAI_', 'DB_PATH')


def clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith(PRIVATE_PREFIXES)}


def provider_env(values: dict[str, str | None]) -> dict[str, str]:
    mode = (values.get('AI_MODE') or '').strip().lower()
    if mode not in ('demo', 'ollama', 'openai'):
        raise SystemExit('Configure AI_MODE no .env: demo, ollama ou openai.')
    settings = {'AI_MODE': mode}
    if mode == 'demo':
        return settings
    required = ('AI_MODEL', 'OPENAI_API_KEY') if mode == 'openai' else ('AI_MODEL',)
    for key in required:
        value = (values.get(key) or '').strip()
        if not value:
            raise SystemExit(f'Configure {key} no .env para AI_MODE={mode}.')
        settings[key] = value
    if mode == 'ollama':
        for key in ('OLLAMA_BASE_URL', 'OLLAMA_TIMEOUT_SECONDS'):
            if value := values.get(key):
                settings[key] = value
    return settings


def backend_env() -> dict[str, str]:
    env = clean_env()
    values = dotenv_values(ROOT / '.env', interpolate=False)
    if not (values.get('BARBER_POSTGRES_DEV_DSN') or '').strip():
        raise SystemExit('Configure BARBER_POSTGRES_DEV_DSN no .env ou use npm run dev -- --offline.')
    env.update(provider_env(values))
    # Keep shared database credentials and channel secrets out of the dashboard.
    for key, value in values.items():
        if value is None or not key.startswith(PRIVATE_PREFIXES):
            continue
        if key.startswith(('AI_', 'OLLAMA_', 'OPENAI_')):
            continue
        if key.startswith(('BARBER_WHATSAPP_', 'BARBER_POSTGRES_')) and key != 'BARBER_POSTGRES_DEV_DSN':
            continue
        env[key] = value
    env['PYTHON_DOTENV_DISABLED'] = '1'
    return env


def studio_env() -> dict[str, str]:
    # Both Python entrypoints call load_dotenv. An older version could load a real DSN.
    if tuple(map(int, version('python-dotenv').split('.')[:2])) < (1, 2):
        raise SystemExit('Atualize com .venv\\Scripts\\python.exe -m pip install -U "python-dotenv>=1.2,<2"')
    profile = ROOT / 'examples/barbershop_profile'
    return dict(clean_env(), PYTHON_DOTENV_DISABLED='1',
                BUSINESS_CATALOG_PATH=str(profile / 'catalog.json'),
                BUSINESS_SCHEDULE_PATH=str(profile / 'schedule.json'))


def whatsapp_envs() -> tuple[dict[str, str], dict[str, str]]:
    from unittest.mock import patch

    from app.admin_auth import load_supabase_admin_auth, load_supabase_customer_auth
    from app.whatsapp_runtime import WhatsAppSettings

    backend = backend_env()
    # Share only the restricted database and Studio profile. Neither child loads .env implicitly.
    channel = dict(studio_env(), BARBER_POSTGRES_DEV_DSN=backend['BARBER_POSTGRES_DEV_DSN'])
    channel.update({k: v for k, v in backend.items() if k.startswith(('AI_', 'OLLAMA_', 'OPENAI_'))})
    api = channel.copy()
    for key in ('BARBER_ADMIN_AUTH_MODE', 'BARBER_ADMIN_USER_IDS', 'BARBER_SUPABASE_AUTH_URL',
                'BARBER_SUPABASE_AUTH_KEY', 'BARBER_CUSTOMER_AUTH_MODE'):
        api[key] = backend.get(key, '')
    with patch.dict(os.environ, api, clear=True):
        if load_supabase_admin_auth() is None:
            raise SystemExit('Configure BARBER_ADMIN_AUTH_MODE=supabase no perfil de desenvolvimento.')
        load_supabase_customer_auth()

    values = dotenv_values(ROOT / '.env.whatsapp-test', interpolate=False)
    incompatible = ('BARBER_TENANTS_PATH', 'BARBER_POSTGRES_DSN', 'BARBER_POSTGRES_DEV_DSN',
                    'BARBER_ADMIN_AUTH_MODE', 'BARBER_CUSTOMER_AUTH_MODE')
    if not values or any(values.get(key) for key in incompatible):
        raise SystemExit('Confira .env.whatsapp-test. Configure o banco e o login no .env.')
    for key in ('BUSINESS_CATALOG_PATH', 'BUSINESS_SCHEDULE_PATH'):
        if values.get(key) and (ROOT / values[key]).resolve() != Path(channel[key]).resolve():
            raise SystemExit(f'Confira {key} em .env.whatsapp-test. Use examples/barbershop_profile.')
    for name in ('ENABLED', 'PHONE_NUMBER_ID', 'API_VERSION', 'APP_SECRET', 'ACCESS_TOKEN',
                 'VERIFY_TOKEN', 'IDENTITY_KEY'):
        key = 'BARBER_WHATSAPP_' + name
        channel[key] = values.get(key) or ''
    # Reuse the runtime's validation without starting its workers.
    with patch.dict(os.environ, channel, clear=True):
        try:
            WhatsAppSettings.from_environment()
        except ValueError as exc:
            raise SystemExit(f'Confira .env.whatsapp-test. {exc}') from None
    return api, channel


def check_ports(ports: list[int]) -> None:
    busy = []
    for port in ports:
        with socket.socket() as sock:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind((HOST, port))
            except OSError:
                busy.append(str(port))
    if busy:
        raise SystemExit(f'Portas indisponíveis: {", ".join(busy)}. Encerre a sessão anterior com Ctrl+C.')


def tunnel_output(process: subprocess.Popen) -> None:
    # Never forward raw tunnel logs. They can include the verification query string.
    for line in process.stdout:
        match = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com(?=\s|$)', line)
        if match:
            print(f'[Meta] Callback URL: {match[0]}{HOOK}')
            print('[Meta] Use BARBER_WHATSAPP_VERIFY_TOKEN e confira a assinatura de messages.')
        elif 'status 429' in line:
            print('[Cloudflare] Limite 429. Aguarde antes de tentar novamente.')
        elif 'Registered tunnel connection' in line:
            print('[Cloudflare] Túnel conectado. Valide o callback na Meta.')
    print('[Cloudflare] Túnel encerrado. O painel continua local, sem este ingresso público.')


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        process.terminate()
    process.wait(timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--whatsapp', action='store_true')
    mode.add_argument('--offline', action='store_true')
    parser.add_argument('--no-tunnel', action='store_true')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.no_tunnel and not args.whatsapp:
        parser.error('--no-tunnel requer dev:whatsapp')
    if not NEXT.is_file():
        raise SystemExit('Execute npm ci --prefix frontend antes de iniciar.')
    tunnel = args.whatsapp and not args.no_tunnel
    cloud = ROOT / '.venv/cloudflared.exe'
    if tunnel and not cloud.is_file():
        cloud = shutil.which('cloudflared')
        if not cloud:
            raise SystemExit('Instale cloudflared ou use --no-tunnel com ingresso próprio.')
    if args.whatsapp:
        api_env, channel_env = whatsapp_envs()
        print('Perfil: PostgreSQL de desenvolvimento | login Supabase | WhatsApp de teste')
    elif args.offline:
        path = ROOT / '.venv' / f'studio-{uuid4().hex}.sqlite'
        api_env = dict(studio_env(), AI_MODE='demo', DB_PATH=str(path))
        print('Perfil: Studio John Moraes, SQLite novo, modo demo')
    else:
        api_env = backend_env()
        print('Perfil: PostgreSQL de desenvolvimento | Supabase (.env)')
    if not args.offline:
        print(f"AI_MODE={api_env['AI_MODE']} (.env)")
        if api_env['AI_MODE'] == 'openai':
            print('OpenAI: mensagens podem ser enviadas ao provedor e gerar custos.')
    check_ports([8000, 3000] + ([8001] if args.whatsapp else []))
    if args.check:
        print('OK | Pré-requisitos locais e portas. Nenhum serviço iniciado ou acesso externo testado.')
        return
    if args.whatsapp and input('Habilitar respostas REAIS, inclusive pendências deste número? Digite SIM: ').strip() != 'SIM':
        raise SystemExit('Cancelado. Nenhum serviço iniciado.')
    if args.offline:
        path.touch(exist_ok=False)
        print(f'Banco da sessão: .venv/{path.name}')

    services = {}

    def running() -> None:
        for name, process in services.items():
            if process.poll() is not None:
                raise SystemExit(f'{name} encerrou. Confira a saída acima.')

    def ready(url: str, expected: int = 200) -> None:
        deadline = time.monotonic() + 120
        with httpx.Client(trust_env=False, timeout=60) as client:
            while time.monotonic() < deadline:
                running()
                try:
                    response = client.get(url)
                except httpx.TransportError:
                    time.sleep(0.4)
                    continue
                if response.status_code == expected:
                    return
                raise SystemExit(f'{url} retornou HTTP {response.status_code}.')
        raise SystemExit(f'Sem resposta de {url}. Confira a saída acima.')

    public = clean_env()
    cloud_process = None
    try:
        print(f'[API] {API}')
        services['API'] = subprocess.Popen(
            [sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', HOST, '--port', '8000',
             '--no-access-log', '--no-proxy-headers'], cwd=ROOT, env=api_env)
        ready(API + '/api/business')
        if args.whatsapp:
            print(f'[WhatsApp] {CHANNEL}{HOOK}')
            services['WhatsApp'] = subprocess.Popen(
                [sys.executable, '-m', 'app.whatsapp_runtime', '--development-test-channel'],
                cwd=ROOT, env=channel_env)
            ready(CHANNEL + HOOK, 403)
        services['Next.js'] = subprocess.Popen(
            [os.getenv('npm_node_execpath', 'node'), NEXT, 'dev', '--webpack', '--hostname', HOST, '--port', '3000'],
            cwd=FRONTEND, env=dict(public, ATENDEFLOW_BACKEND_URL=API))
        ready(PANEL + '/api/dashboard/business')
        print(f'[Pronto] Painel {PANEL} | Ctrl+C encerra esta sessão.')
        if tunnel:
            cloud_process = subprocess.Popen(
                [cloud, 'tunnel', '--no-autoupdate', '--url', CHANNEL, '--http-host-header', f'{HOST}:8001'],
                env=public, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
            Thread(target=tunnel_output, args=(cloud_process,), daemon=True).start()
        while True:
            running()
            time.sleep(0.5)
    except KeyboardInterrupt:
        print('Encerrando a sessão...')
        time.sleep(1)  # Console Ctrl+C reaches all foreground children on Windows.
    finally:
        if cloud_process:
            stop(cloud_process)
        for process in reversed(services.values()):
            stop(process)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, EOFError) as exc:
        sys.exit(f'Falha local ({type(exc).__name__}). Confira as dependências e a configuração do perfil.')
