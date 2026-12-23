import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient


ADMIN_ONE = '62db9823-64fc-4e18-90d6-298d66d038a1'
ADMIN_TWO = 'b0b66daf-c06b-401a-a717-08a7279e9a15'
TOKEN_ONE = 'tenant-one.header.signature'
TOKEN_TWO = 'tenant-two.header.signature'
PUBLISHABLE_KEY = 'sb_publishable_synthetic_test_key_0123456789'


@pytest.mark.parametrize('manifest_text', [
    '{}',
    '{"InvalidSlug":{"name":"Shop","database_env":"BARBER_TENANT_ONE_DSN","admin_user_ids":["62db9823-64fc-4e18-90d6-298d66d038a1"]}}',
    '{"one":{"name":"Shop","database_env":"BARBER_TENANT_ONE_DSN","admin_user_ids":[]}}',
    '{"one":{"name":"Shop","database_env":"BARBER_TENANT_ONE_DSN","admin_user_ids":["not-a-uuid"]}}',
    '{"one":{"name":"Shop","database_env":"BARBER_POSTGRES_DSN","admin_user_ids":["62db9823-64fc-4e18-90d6-298d66d038a1"]}}',
    '{"one":{"name":"Shop","database_env":"BARBER_TENANT_ONE_DSN","admin_user_ids":["62db9823-64fc-4e18-90d6-298d66d038a1"]},"two":{"name":"Other","database_env":"BARBER_TENANT_ONE_DSN","admin_user_ids":["b0b66daf-c06b-401a-a717-08a7279e9a15"]}}',
    '{"one":{"name":"Shop","database_env":"BARBER_TENANT_ONE_DSN","admin_user_ids":["62db9823-64fc-4e18-90d6-298d66d038a1"],"unexpected":true}}',
])
def test_tenant_manifest_rejects_invalid_configuration(tmp_path, monkeypatch, manifest_text):
    from app.auth.tenants import load_tenants

    path = tmp_path / 'tenants.json'
    path.write_text(manifest_text, encoding='utf-8')
    monkeypatch.setenv('BARBER_TENANT_ONE_DSN', 'synthetic-dsn')
    with pytest.raises(ValueError):
        load_tenants(path)


def test_tenant_manifest_requires_each_tenant_own_runtime_dsn(tmp_path, monkeypatch):
    from app.auth.tenants import load_tenants

    manifest = {
        'first-shop': {
            'name': 'Primeira Barbearia',
            'database_env': 'BARBER_TENANT_ONE_DSN',
            'admin_user_ids': [ADMIN_ONE],
        },
        'second-shop': {
            'name': 'Segunda Barbearia',
            'database_env': 'BARBER_TENANT_TWO_DSN',
            'admin_user_ids': [ADMIN_TWO],
        },
    }
    path = tmp_path / 'tenants.json'
    path.write_text(json.dumps(manifest), encoding='utf-8')
    monkeypatch.setenv('BARBER_TENANT_ONE_DSN', 'synthetic-one')
    monkeypatch.delenv('BARBER_TENANT_TWO_DSN', raising=False)
    with pytest.raises(ValueError, match='BARBER_TENANT_TWO_DSN'):
        load_tenants(path)


def test_tenant_mode_isolates_postgres_sessions_bookings_and_admins(
    postgres, tmp_path, monkeypatch
):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from fastapi.testclient import TestClient

    from app.main import create_application
    from datetime import datetime

    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    from app.persistence.postgres_migrations import migrate
    from scripts.database.postgres_roles import provision_runtime_role

    connect, _, admin_dsn = postgres
    suffix = uuid4().hex
    slugs = (f'iso-one-{suffix[:10]}', f'iso-two-{suffix[10:20]}')
    schemas = tuple('barber_tenant_' + slug.replace('-', '_') for slug in slugs)
    roles = tuple(schema + '_app' for schema in schemas)
    passwords = (uuid4().hex, uuid4().hex)
    dsns = []
    manifest = {}
    created_roles = []

    try:
        for index, (slug, schema, role, password) in enumerate(zip(slugs, schemas, roles, passwords)):
            with connect() as db:
                migrate(db, schema)
                provision_runtime_role(db, password, role=role, schema=schema)
            created_roles.append(role)
            dsns.append(make_conninfo(admin_dsn, user=role, password=password))
            manifest[slug] = {
                'name': f'Synthetic Shop {index + 1}',
                'database_env': f'BARBER_TENANT_{index + 1}_DSN',
                'admin_user_ids': [ADMIN_ONE if index == 0 else ADMIN_TWO],
            }
            monkeypatch.setenv(f'BARBER_TENANT_{index + 1}_DSN', dsns[-1])

        manifest_path = tmp_path / 'tenants.json'
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        monkeypatch.setenv('BARBER_TENANTS_PATH', str(manifest_path))
        monkeypatch.setenv('AI_MODE', 'demo')
        monkeypatch.setenv('BARBER_ADMIN_AUTH_MODE', 'supabase')
        monkeypatch.setenv('BARBER_SUPABASE_AUTH_URL', 'https://syntheticref123.supabase.co')
        monkeypatch.setenv('BARBER_SUPABASE_AUTH_KEY', PUBLISHABLE_KEY)
        monkeypatch.setenv('BARBER_ADMIN_USER_IDS', '')

        def provider_factory():
            def handler(request):
                assert request.url.host == 'syntheticref123.supabase.co'
                assert request.headers.get('apikey') == PUBLISHABLE_KEY
                token = request.headers.get('authorization')
                if token == f'Bearer {TOKEN_ONE}':
                    user_id = ADMIN_ONE
                elif token == f'Bearer {TOKEN_TWO}':
                    user_id = ADMIN_TWO
                else:
                    return httpx.Response(401, json={'message': 'synthetic unauthorized'})
                return httpx.Response(200, json={'id': user_id})

            return httpx.Client(transport=httpx.MockTransport(handler))

        monkeypatch.setattr('app.auth.admin.supabase_client', provider_factory)
        app = create_application()
        clients = [
            TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000)),
            TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000)),
        ]
        with clients[0] as first, clients[1] as second:
            paths = [f'/t/{slugs[0]}', f'/t/{slugs[1]}']
            session = str(uuid4())
            request_id = str(uuid4())
            for path, token in zip(paths, (TOKEN_ONE, TOKEN_TWO)):
                headers = {'Authorization': f'Bearer {token}'}
                assert first.get(path + '/api/admin/access', headers=headers).status_code == 204
                assert first.get(path + '/api/admin/access', headers={
                    'Authorization': f'Bearer {TOKEN_TWO if token == TOKEN_ONE else TOKEN_ONE}',
                }).status_code == 403
                assert first.post(path + '/api/customer/conversation', json={'session_id': session},
                                  headers={'Origin': 'http://127.0.0.1'}).status_code == 200

            assert first.get('/').status_code == 404
            assert first.get('/api/appointments').status_code == 404
            for path in paths:
                assert first.get(path + '/').status_code == 404
                assert first.get(path + '/api/health').status_code == 200
            assert first.get('/t/unknown/api/health').status_code == 404

            services = ('corte', 'barba')
            for client, path, service in zip((first, second), paths, services):
                proposal = client.post(path + '/api/chat', json={
                    'session_id': session, 'message': f'Quero {service} amanhã às 10h com Pedro',
                })
                assert proposal.status_code == 200, proposal.text
                assert '“sim”' in proposal.json()['reply']
                booked = client.post(path + '/api/chat', json={
                    'session_id': session, 'message': 'sim', 'request_id': request_id,
                })
                assert booked.status_code == 200, booked.text
                assert 'Agendamento confirmado' in booked.json()['reply']

            for client, path, token, service in zip((first, second), paths, (TOKEN_ONE, TOKEN_TWO), services):
                listing = client.get(path + '/api/appointments', headers={'Authorization': f'Bearer {token}'})
                assert listing.status_code == 200
                appointments = listing.json()['appointments']
                assert len(appointments) == 1
                assert appointments[0]['start_at'] == '2030-06-04T10:00:00'
                assert appointments[0]['service'] == service
                metrics = client.get(path + '/metrics', headers={'Authorization': f'Bearer {token}'})
                assert metrics.status_code == 200 and 'route="/api/chat"' in metrics.text
                assert all(slug not in metrics.text for slug in slugs)

        with psycopg.connect(dsns[0], autocommit=True) as db:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(sql.SQL('SELECT * FROM {}.appointments').format(sql.Identifier(schemas[1])))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(sql.SQL('UPDATE {}.appointments SET price = 0').format(sql.Identifier(schemas[1])))
        with psycopg.connect(dsns[1], autocommit=True) as db:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(sql.SQL('SELECT * FROM {}.appointments').format(sql.Identifier(schemas[0])))

        with connect() as db:
            db.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(
                sql.Identifier(schemas[1]), sql.Identifier(roles[0]),
            ))
        with pytest.raises(ValueError, match='dedicated restricted role'):
            create_application()
        with connect() as db:
            db.execute(sql.SQL('REVOKE USAGE ON SCHEMA {} FROM {}').format(
                sql.Identifier(schemas[1]), sql.Identifier(roles[0]),
            ))
    finally:
        with connect() as db, db.transaction():
            for schema in schemas:
                db.execute(sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(schema)))
            for role in created_roles:
                db.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
                db.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(role)))
