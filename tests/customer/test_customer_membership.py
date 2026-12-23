import json
from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import create_application
from app.auth.tenants import load_tenants


CUSTOMER_ONE = '62db9823-64fc-4e18-90d6-298d66d038a1'
CUSTOMER_TWO = 'b0b66daf-c06b-401a-a717-08a7279e9a15'
ADMIN_ONE = '11db9823-64fc-4e18-90d6-298d66d038a1'
ADMIN_TWO = '22b66daf-c06b-401a-a717-08a7279e9a15'
CUSTOMER_TOKEN_ONE = 'customer-one.header.signature'
CUSTOMER_TOKEN_TWO = 'customer-two.header.signature'
ADMIN_TOKEN_ONE = 'admin-one.header.signature'
ADMIN_TOKEN_TWO = 'admin-two.header.signature'
PUBLISHABLE_KEY = 'sb_publishable_synthetic_membership_test_key_0123456789'


def configure_supabase(monkeypatch, *, customer_mode='supabase'):
    monkeypatch.setenv('BARBER_ADMIN_AUTH_MODE', 'supabase')
    monkeypatch.setenv('BARBER_ADMIN_USER_IDS', ADMIN_ONE + ',' + ADMIN_TWO)
    monkeypatch.setenv('BARBER_CUSTOMER_AUTH_MODE', customer_mode)
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_URL', 'https://syntheticref123.supabase.co')
    monkeypatch.setenv('BARBER_SUPABASE_AUTH_KEY', PUBLISHABLE_KEY)
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', '')


def membership_provider(monkeypatch):
    tokens = {
        CUSTOMER_TOKEN_ONE: CUSTOMER_ONE,
        CUSTOMER_TOKEN_TWO: CUSTOMER_TWO,
        ADMIN_TOKEN_ONE: ADMIN_ONE,
        ADMIN_TOKEN_TWO: ADMIN_TWO,
    }
    emails = {
        'one@example.test': CUSTOMER_TOKEN_ONE,
        'two@example.test': CUSTOMER_TOKEN_TWO,
        'admin-one@example.test': ADMIN_TOKEN_ONE,
        'admin-two@example.test': ADMIN_TOKEN_TWO,
    }

    def handler(request):
        assert request.url.host == 'syntheticref123.supabase.co'
        assert request.headers.get('apikey') == PUBLISHABLE_KEY
        if request.url.path.endswith('/token'):
            credentials = json.loads(request.read())
            email = credentials.get('email')
            if email is None:
                return httpx.Response(401, json={'message': 'synthetic invalid login'})
            return httpx.Response(200, json={'access_token': emails[email]})
        token = request.headers.get('authorization', '').removeprefix('Bearer ')
        user_id = tokens.get(token)
        if user_id is None:
            return httpx.Response(401, json={'message': 'synthetic invalid token'})
        return httpx.Response(200, json={
            'id': user_id,
            'email': next(email for email, candidate in emails.items() if candidate == token),
            'email_confirmed_at': '2030-01-01T00:00:00Z',
        })

    monkeypatch.setattr(
        'app.auth.admin.supabase_client',
        lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )


def write_manifest(path, entries):
    path.write_text(json.dumps(entries), encoding='utf-8')


def configure_tenant_dsn_env(monkeypatch, entries):
    for entry in entries.values():
        monkeypatch.setenv(entry['database_env'], 'postgresql://synthetic-role:synthetic-password@127.0.0.1/synthetic')


def test_customer_membership_manifest_keeps_legacy_default_and_distinguishes_empty_allowlist(
    tmp_path, monkeypatch,
):
    entries = {
        'legacy': {
            'name': 'Legacy Shop',
            'database_env': 'BARBER_TENANT_LEGACY_DSN',
            'admin_user_ids': [ADMIN_ONE],
        },
        'closed': {
            'name': 'Closed Shop',
            'database_env': 'BARBER_TENANT_CLOSED_DSN',
            'admin_user_ids': [ADMIN_TWO],
            'customer_user_ids': [],
        },
        'member': {
            'name': 'Member Shop',
            'database_env': 'BARBER_TENANT_MEMBER_DSN',
            'admin_user_ids': [ADMIN_ONE],
            'customer_user_ids': [CUSTOMER_ONE],
        },
    }
    path = tmp_path / 'tenants.json'
    write_manifest(path, entries)
    configure_tenant_dsn_env(monkeypatch, entries)

    tenants = {tenant.slug: tenant for tenant in load_tenants(path)}
    assert tenants['legacy'].customer_user_ids is None
    assert tenants['closed'].customer_user_ids == frozenset()
    assert tenants['member'].customer_user_ids == frozenset({UUID(CUSTOMER_ONE)})


def test_membership_configuration_requires_customer_auth_but_legacy_manifest_does_not(
    tmp_path, monkeypatch,
):
    entries = {
        'shop': {
            'name': 'Synthetic Shop',
            'database_env': 'BARBER_TENANT_SHOP_DSN',
            'admin_user_ids': [ADMIN_ONE],
            'customer_user_ids': [CUSTOMER_ONE],
        },
    }
    path = tmp_path / 'tenants.json'
    write_manifest(path, entries)
    configure_tenant_dsn_env(monkeypatch, entries)
    monkeypatch.setenv('BARBER_TENANTS_PATH', str(path))
    configure_supabase(monkeypatch, customer_mode='')
    monkeypatch.setattr('app.main.check_tenant_roles', lambda tenants: None)

    with pytest.raises(ValueError, match='BARBER_CUSTOMER_AUTH_MODE'):
        create_application()

    monkeypatch.setattr('app.main.create_app', lambda **kwargs: FastAPI())
    entries['shop'].pop('customer_user_ids')
    write_manifest(path, entries)
    assert load_tenants(path)[0].customer_user_ids is None
    assert create_application()


def test_tenant_customer_membership_isolated_and_removed_membership_revokes_old_token(
    postgres, tmp_path, monkeypatch,
):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    from app.persistence.postgres_migrations import migrate
    from scripts.database.postgres_roles import provision_runtime_role

    monkeypatch.setenv('AI_MODE', 'demo')
    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    configure_supabase(monkeypatch)
    membership_provider(monkeypatch)

    connect, _, admin_dsn = postgres
    suffix = uuid4().hex[:12]
    slugs = (f'member-a-{suffix}', f'member-b-{suffix}')
    schemas = tuple('barber_tenant_' + slug.replace('-', '_') for slug in slugs)
    roles = tuple(schema + '_app' for schema in schemas)
    passwords = (uuid4().hex, uuid4().hex)
    entries = {}
    runtime_dsns = []
    created_roles = []

    try:
        for index, (slug, schema, role, password) in enumerate(zip(slugs, schemas, roles, passwords)):
            with connect() as db:
                migrate(db, schema)
                provision_runtime_role(db, password, role=role, schema=schema)
            created_roles.append(role)
            dsn = make_conninfo(admin_dsn, user=role, password=password)
            runtime_dsns.append(dsn)
            env_name = f'BARBER_TENANT_MEMBERSHIP_{index}_DSN'
            monkeypatch.setenv(env_name, dsn)
            entries[slug] = {
                'name': f'Membership Shop {index + 1}',
                'database_env': env_name,
                'admin_user_ids': [ADMIN_ONE if index == 0 else ADMIN_TWO],
                'customer_user_ids': [CUSTOMER_ONE] if index == 0 else [CUSTOMER_ONE, CUSTOMER_TWO],
            }

        manifest = tmp_path / 'tenants.json'
        write_manifest(manifest, entries)
        monkeypatch.setenv('BARBER_TENANTS_PATH', str(manifest))
        app = create_application()
        path_a, path_b = (f'/t/{slug}' for slug in slugs)
        client = TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))

        with client:
            login_a = client.post(path_a + '/api/customer/sign-in', json={
                'email': 'one@example.test', 'password': 'synthetic-customer-password',
            })
            login_b = client.post(path_b + '/api/customer/sign-in', json={
                'email': 'one@example.test', 'password': 'synthetic-customer-password',
            })
            assert login_a.status_code == login_b.status_code == 200
            customer_headers = {'Authorization': f'Bearer {CUSTOMER_TOKEN_ONE}'}

            session_id = str(uuid4())
            request_id_a, request_id_b = str(uuid4()), str(uuid4())
            for path, message, request_id in ((path_a, 'Quero corte amanhã às 10h com Pedro', request_id_a),
                                              (path_b, 'Quero barba amanhã às 10h com Pedro', request_id_b)):
                proposal = client.post(path + '/api/chat', headers=customer_headers, json={
                    'session_id': session_id, 'message': message,
                })
                assert proposal.status_code == 200, proposal.text
                assert '“sim”' in proposal.json()['reply']
                booked = client.post(path + '/api/chat', headers=customer_headers, json={
                    'session_id': session_id, 'message': 'sim', 'request_id': request_id,
                })
                assert booked.status_code == 200, booked.text
                assert 'Agendamento confirmado' in booked.json()['reply']

            appointment_a = client.post(path_a + '/api/customer/appointments', headers=customer_headers, json={})
            appointment_b = client.post(path_b + '/api/customer/appointments', headers=customer_headers, json={})
            assert appointment_a.status_code == appointment_b.status_code == 200
            assert len(appointment_a.json()['appointments']) == len(appointment_b.json()['appointments']) == 1
            assert appointment_a.json()['appointments'][0]['service_name'] == 'Corte de cabelo'
            assert appointment_b.json()['appointments'][0]['service_name'] == 'Barba'
            assert client.post(path_a + '/api/customer/conversation', headers=customer_headers, json={}).json()['turns']
            assert client.post(path_b + '/api/customer/conversation', headers=customer_headers, json={}).json()['turns']

            login_two_b = client.post(path_b + '/api/customer/sign-in', json={
                'email': 'two@example.test', 'password': 'synthetic-customer-password',
            })
            assert login_two_b.status_code == 200
            user_two_headers = {'Authorization': f'Bearer {CUSTOMER_TOKEN_TWO}'}
            assert client.post(path_b + '/api/customer/appointments', headers=user_two_headers, json={}).status_code == 200
            assert client.post(path_a + '/api/customer/sign-in', json={
                'email': 'two@example.test', 'password': 'synthetic-customer-password',
            }).status_code == 403
            for path, payload in ((path_a + '/api/customer/appointments', {}),
                                  (path_a + '/api/customer/conversation', {}),
                                  (path_a + '/api/chat', {'message': 'Oi'})):
                assert client.post(path, headers=user_two_headers, json=payload).status_code == 403

            # Customer membership is separate from the tenant's admin allowlist.
            assert client.get(path_a + '/api/appointments', headers=customer_headers).status_code == 403
            admin_headers = {'Authorization': f'Bearer {ADMIN_TOKEN_ONE}'}
            assert client.get(path_a + '/api/appointments', headers=admin_headers).status_code == 200
            assert client.get(path_b + '/api/appointments', headers=admin_headers).status_code == 403

        # Rebuild the mounted applications with customer one removed from tenant A.
        entries[slugs[0]]['customer_user_ids'] = []
        write_manifest(manifest, entries)
        restarted = create_application()
        with TestClient(restarted, base_url='http://127.0.0.1', client=('127.0.0.1', 50000)) as restarted_client:
            assert restarted_client.post(path_a + '/api/customer/appointments', headers=customer_headers,
                                         json={}).status_code == 403
            assert restarted_client.post(path_a + '/api/customer/conversation', headers=customer_headers,
                                         json={}).status_code == 403
            assert restarted_client.post(path_a + '/api/chat', headers=customer_headers, json={
                'session_id': session_id, 'message': 'sim', 'request_id': request_id_a,
            }).status_code == 403
            # The same still-valid Supabase token remains admitted to tenant B.
            assert restarted_client.post(path_b + '/api/customer/appointments', headers=customer_headers,
                                         json={}).status_code == 200

        for dsn, schema in zip(runtime_dsns, schemas):
            with psycopg.connect(dsn) as db:
                assert db.execute(sql.SQL('SELECT count(*) FROM {}.appointments').format(
                    sql.Identifier(schema),
                )).fetchone() == (1,)
    finally:
        with connect() as db, db.transaction():
            for schema in schemas:
                db.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))
            for role in created_roles:
                db.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                db.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(role)))
