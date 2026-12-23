import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.booking.store import BookingStore
from app.main import create_app
from app.persistence.migrations import MIGRATIONS


FEATURE_TABLES = {
    'appointments', 'chat_drafts', 'chat_receipts', 'chat_history', 'handoff_requests',
    'whatsapp_outbox', 'whatsapp_inbox', 'whatsapp_delivery_attempts', 'business_profile',
}


def schema(db):
    return db.execute('PRAGMA user_version').fetchone()[0], {
        row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def test_brand_new_database_is_initialized_once_for_concurrent_startups(tmp_path):
    path = tmp_path / 'new.db'
    with ThreadPoolExecutor(max_workers=2) as workers:
        stores = list(workers.map(BookingStore, [path, path]))

    with stores[0].connect() as db:
        assert schema(db) == (7, FEATURE_TABLES)
    with BookingStore(path).connect() as db:
        assert schema(db) == (7, FEATURE_TABLES)


def test_unversioned_database_keeps_appointments_and_receipts(tmp_path):
    path = tmp_path / 'legacy.db'
    session, request_id = str(uuid4()), str(uuid4())
    message = 'sim'
    prior_reply = 'Agendamento confirmado! #7'
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE appointments (
                id INTEGER PRIMARY KEY, customer_id TEXT NOT NULL, service TEXT NOT NULL,
                professional TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
                price INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'confirmed'
            )
        """)
        db.execute("""
            CREATE TABLE chat_receipts (
                session_id TEXT NOT NULL, request_id TEXT NOT NULL, message_hash TEXT NOT NULL,
                reply TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (session_id, request_id)
            )
        """)
        db.execute("""
            INSERT INTO appointments (id, customer_id, service, professional, start_at, end_at, price)
            VALUES (7, ?, 'barba', 'Lucas', '2030-06-07T10:00:00', '2030-06-07T10:30:00', 50)
        """, (session,))
        db.execute('INSERT INTO chat_receipts (session_id, request_id, message_hash, reply) VALUES (?, ?, ?, ?)',
                   (session, request_id, hashlib.sha256(message.encode()).hexdigest(), prior_reply))

    with TestClient(create_app(path, 'demo')) as client:
        response = client.post('/api/chat', json={
            'session_id': session, 'request_id': request_id, 'message': message,
        })
        assert response.status_code == 200
        assert response.json()['reply'] == prior_reply

    store = BookingStore(path)
    with store.connect() as db:
        assert schema(db) == (7, FEATURE_TABLES)
        assert db.execute('SELECT COUNT(*) FROM chat_receipts').fetchone()[0] == 1
    appointment, = store.list(session)
    assert appointment['id'] == 7 and appointment['price'] == 50


def test_failed_migration_rolls_back_schema_and_version(tmp_path, monkeypatch):
    path = tmp_path / 'failed.db'
    BookingStore(path)
    monkeypatch.setattr('app.persistence.migrations.MIGRATIONS', (*MIGRATIONS, (
        'CREATE TABLE synthetic_probe (id INTEGER PRIMARY KEY)',
        'CREATE INDEX invalid_probe ON synthetic_probe(missing_column)',
    )))

    with pytest.raises(sqlite3.OperationalError, match='missing_column'):
        BookingStore(path)

    with closing(sqlite3.connect(path)) as db:
        assert schema(db) == (7, FEATURE_TABLES)


def test_newer_schema_is_rejected_without_changes(tmp_path):
    path = tmp_path / 'newer.db'
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE synthetic_newer (id INTEGER PRIMARY KEY)')
        db.execute('PRAGMA user_version = 99')

    with pytest.raises(ValueError, match='Unsupported SQLite schema version: 99'):
        BookingStore(path)

    with closing(sqlite3.connect(path)) as db:
        assert schema(db) == (99, {'synthetic_newer'})


def test_v1_upgrade_adds_outbox_without_rewriting_receipts(tmp_path):
    path = tmp_path / 'existing.db'
    with closing(sqlite3.connect(path)) as db, db:
        for statement in MIGRATIONS[0]:
            db.execute(statement)
        db.execute('PRAGMA user_version = 1')
        db.execute("""
            INSERT INTO chat_receipts (session_id, request_id, message_hash, reply)
            VALUES ('owner', 'request', 'hash', 'Reply')
        """)

    store = BookingStore(path)
    with store.connect(write=True) as db:
        assert schema(db) == (7, FEATURE_TABLES)
        assert db.execute('SELECT reply FROM chat_receipts').fetchone()[0] == 'Reply'
        insert = """
            INSERT INTO whatsapp_outbox (session_id, request_id, phone_number_id, recipient_kind, recipient, reply)
            VALUES (?, 'request', 'synthetic-phone', 'phone', 'synthetic-recipient', 'Reply')
        """
        db.execute(insert, ('owner',))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(insert, ('owner',))
        db.execute(insert, ('other-owner',))
        rows = db.execute('SELECT id, ready_at, claim_token FROM whatsapp_outbox ORDER BY id').fetchall()
        assert [tuple(row) for row in rows] == [(1, 0, None), (2, 0, None)]
