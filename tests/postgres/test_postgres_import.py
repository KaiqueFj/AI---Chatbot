import sqlite3
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingStore
from app.main import create_app


def chat(client, session, message, request_id=None):
    response = client.post('/api/chat', json={
        'session_id': session, 'message': message, 'request_id': request_id,
    })
    assert response.status_code == 200
    return response.json()['reply']


def local_client(app):
    return TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))


def test_import_preserves_bookings_quotes_replays_and_history(postgres, tmp_path, monkeypatch):
    from scripts.database.import_sqlite import ImportRejected, import_sqlite, verify_sqlite

    _, schema, dsn = postgres
    clock = datetime(2030, 6, 3, 8)
    monkeypatch.setattr('app.agent.now', lambda: clock)
    monkeypatch.setattr('app.booking.store.now', lambda: clock)
    monkeypatch.setenv('CONVERSATION_HISTORY_ENABLED', '1')
    source = tmp_path / 'SQLite snapshot.db'
    confirmed, pending, handoff, request_id = (str(uuid4()) for _ in range(4))
    sqlite_store = BookingStore(source)
    with local_client(create_app(source, 'demo')) as client:
        chat(client, confirmed, 'Quero corte amanhã às 10h com Lucas')
        receipt = chat(client, confirmed, 'sim', request_id)
        assert 'Agendamento confirmado' in receipt
        proposal = chat(client, pending, 'Quero barba amanhã às 12h com Pedro')
        assert 'R$ 35 (30 min)' in proposal and '“sim”' in proposal
        assert 'fila local' in chat(client, handoff, 'Quero falar com um atendente')
    with sqlite_store.connect(write=True) as db:
        db.execute("""
            INSERT INTO whatsapp_outbox (id, session_id, request_id, phone_number_id, recipient_kind,
                                        recipient, reply, ready_at, claim_token, confirmation_button_id)
            VALUES (41, ?, 'pending-proposal', 'synthetic-phone', 'phone', 'synthetic-recipient',
                    ?, 12345, 'synthetic-claim', ?)
        """, (pending, proposal, 'confirm:' + '1' * 32))
        db.execute("""
            INSERT INTO whatsapp_delivery_attempts (id, outbox_id, phone_number_id, callback_token, updated_at)
            VALUES (50, 41, 'synthetic-phone', 'synthetic-callback-token', 12345)
        """)
        db.execute("""
            INSERT INTO whatsapp_inbox (id, phone_number_id, message_id, session_id, request_id,
                message_type, payload, recipient_kind, recipient, attempts, ready_at, created_at, updated_at)
            VALUES (42, '123456', 'wamid.synthetic', 'wa:synthetic', 'inbound-request',
                'text', 'Quanto custa o corte?', 'phone', '5511999999999', 1, 130, 100, 115)
        """)
    original_appointments = sqlite_store.list()
    original_bytes = source.read_bytes()

    assert import_sqlite(source, dsn, schema=schema) == {
        'appointments': 1, 'chat_drafts': 1, 'chat_receipts': 1, 'handoff_requests': 1, 'chat_history': 4,
        'whatsapp_outbox': 1, 'whatsapp_inbox': 1, 'whatsapp_delivery_attempts': 1, 'business_profile': 0,
    }
    assert all(result.identical for result in verify_sqlite(source, dsn, schema=schema).values())
    assert source.read_bytes() == original_bytes
    pg_store = BookingStore(postgres_dsn=dsn, postgres_schema=schema)
    assert pg_store.list() == original_appointments
    with pg_store.connect(write=True) as db:
        imported_button = db.execute('SELECT confirmation_button_id FROM whatsapp_outbox WHERE id = 41').fetchone()
        assert imported_button['confirmation_button_id'] == 'confirm:' + '1' * 32
        row = db.execute("""
            INSERT INTO whatsapp_outbox (session_id, request_id, phone_number_id, recipient_kind, recipient, reply)
            VALUES ('extra-session', 'extra-request', 'synthetic-phone', 'phone', 'synthetic-recipient', 'Reply')
            RETURNING id
        """).fetchone()
        assert row['id'] > 41
    with pytest.raises(ImportRejected, match='contains application data'):
        import_sqlite(source, dsn, schema=schema)

    app = create_app(mode='demo', postgres_dsn=dsn, postgres_schema=schema)
    with local_client(app) as client:
        assert chat(client, confirmed, 'sim', request_id) == receipt
        assert len(pg_store.list()) == 1
        assert 'Agendamento confirmado' in chat(client, pending, 'sim')
        existing, imported_draft_booking = sorted(pg_store.list(), key=lambda row: row['id'])
        assert imported_draft_booking['id'] > existing['id']
        assert imported_draft_booking['price'] == 35
        assert imported_draft_booking['end_at'] == '2030-06-04T12:30:00'
        turns = client.post('/api/customer/conversation', json={'session_id': confirmed}).json()['turns']
        assert turns[-1]['reply'] == receipt and len(turns) == 2
        [open_handoff] = client.get('/api/handoffs').json()['requests']
        assert client.post('/api/handoffs/resolve', json={'ticket_id': open_handoff['id']}).status_code == 204
        assert 'fila local' in chat(client, handoff, 'Quero falar com um atendente')
        [next_handoff] = client.get('/api/handoffs').json()['requests']
        assert next_handoff['id'] > open_handoff['id']


def test_import_failure_leaves_all_destination_tables_empty(postgres, tmp_path, monkeypatch):
    from scripts.database.import_sqlite import ImportRejected, import_sqlite

    connect, schema, dsn = postgres
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    source = tmp_path / 'invalid.db'
    store = BookingStore(source)
    store.book('synthetic', 'corte', '2030-06-04', 'Lucas', '10:00')
    with store.connect(write=True) as db:
        db.execute('INSERT INTO chat_drafts(session_id, state) VALUES (?, ?)', ('synthetic', '[]'))

    with pytest.raises(ImportRejected, match='JSON object'):
        import_sqlite(source, dsn, schema=schema)

    from psycopg import sql

    with connect() as db:
        for table in ('appointments', 'chat_drafts', 'chat_receipts', 'handoff_requests', 'chat_history', 'whatsapp_outbox'):
            assert db.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(schema, table))).fetchone() == (0,)
    with store.connect(write=True) as db:
        db.execute('UPDATE chat_drafts SET state = ? WHERE session_id = ?', ('{}', 'synthetic'))
    assert import_sqlite(source, dsn, schema=schema)['appointments'] == 1


def test_import_reads_legacy_appointments_only_database(postgres, tmp_path):
    from contextlib import closing

    from scripts.database.import_sqlite import import_sqlite

    _, schema, dsn = postgres
    source = tmp_path / 'legacy.db'
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("""
            CREATE TABLE appointments (
                id INTEGER PRIMARY KEY, customer_id TEXT NOT NULL, service TEXT NOT NULL,
                professional TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
                price INTEGER NOT NULL, status TEXT NOT NULL
            )
        """)
        db.execute("""
            INSERT INTO appointments
            VALUES (41, 'synthetic', 'barba', 'Pedro', '2030-06-04T11:00:00', '2030-06-04T11:30:00', 50, 'cancelled')
        """)

    counts = import_sqlite(source, dsn, schema=schema)
    assert counts == {'appointments': 1, 'chat_drafts': 0, 'chat_receipts': 0, 'handoff_requests': 0,
                      'chat_history': 0, 'whatsapp_outbox': 0, 'whatsapp_inbox': 0, 'whatsapp_delivery_attempts': 0, 'business_profile': 0}
    store = BookingStore(postgres_dsn=dsn, postgres_schema=schema)
    assert store.list()[0]['id'] == 41
    assert store.list()[0]['status'] == 'cancelled'


def test_verification_detects_content_changes_even_when_counts_match(postgres, tmp_path, monkeypatch, capsys):
    import sys

    from psycopg import sql

    from scripts.database import import_sqlite as importer

    connect, schema, dsn = postgres
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    source = tmp_path / 'comparison.db'
    store = BookingStore(source)
    store.book('synthetic-owner', 'corte', '2030-06-04', 'Lucas', '10:00')
    with store.connect(write=True) as db:
        db.execute('INSERT INTO chat_drafts(session_id, state) VALUES (?, ?)',
                   ('synthetic-owner', '{"pending_book":true,"professional":"Lucas"}'))

    importer.import_sqlite(source, dsn, schema=schema)
    assert all(result.identical for result in importer.verify_sqlite(source, dsn, schema=schema).values())
    with connect() as db:
        db.execute(sql.SQL('UPDATE {} SET price = price + 1').format(sql.Identifier(schema, 'appointments')))
        db.execute(
            sql.SQL("UPDATE {} SET state = jsonb_set(state, %s::text[], '1')").format(
                sql.Identifier(schema, 'chat_drafts'),
            ),
            (['pending_book'],),
        )

    verification = importer.verify_sqlite
    comparisons = verification(source, dsn, schema=schema)
    mismatches = {table for table, result in comparisons.items() if not result.identical}
    assert mismatches == {'appointments', 'chat_drafts'}
    assert all(result.sqlite_rows == result.postgres_rows for result in comparisons.values())

    monkeypatch.setenv('BARBER_POSTGRES_DSN', dsn)
    monkeypatch.setattr(sys, 'argv', ['import_sqlite', '--verify', str(source)])
    monkeypatch.setattr(importer, 'verify_sqlite', lambda path, dsn: verification(path, dsn, schema=schema))
    with pytest.raises(SystemExit) as error:
        importer.main()
    assert error.value.code == 1
    output = capsys.readouterr().out
    assert 'appointments: SQLite 1, PostgreSQL 1 (mismatch)' in output
    assert 'synthetic-owner' not in output and 'professional' not in output and dsn not in output


def test_import_accepts_v1_source_with_empty_outbox(postgres, tmp_path):
    from contextlib import closing

    from scripts.database.import_sqlite import import_sqlite, verify_sqlite
    from app.persistence.migrations import MIGRATIONS

    _, schema, dsn = postgres
    source = tmp_path / 'v1.db'
    with closing(sqlite3.connect(source)) as db, db:
        for statement in MIGRATIONS[0]:
            db.execute(statement)
        db.execute('PRAGMA user_version = 1')

    assert import_sqlite(source, dsn, schema=schema)['whatsapp_outbox'] == 0
    assert verify_sqlite(source, dsn, schema=schema)['whatsapp_outbox'].identical


def test_import_preserves_saved_business_profile(postgres, tmp_path):
    from app.business.profile import BusinessProfile, read_profile
    from scripts.database.import_sqlite import import_sqlite, verify_sqlite

    _, schema, dsn = postgres
    source = tmp_path / 'profile.db'
    store = BookingStore(source)
    profile = BusinessProfile(catalog=store.catalog, schedule=store.schedule)
    with store.connect(write=True) as db:
        db.execute("INSERT INTO business_profile (id, revision, profile) VALUES (1, 3, ?)",
                   (profile.model_dump_json(),))
    assert import_sqlite(source, dsn, schema=schema)['business_profile'] == 1
    assert verify_sqlite(source, dsn, schema=schema)['business_profile'].identical
    with BookingStore(postgres_dsn=dsn, postgres_schema=schema).connect() as db:
        assert read_profile(db, profile) == (3, profile)
