from datetime import datetime
from unittest.mock import patch

import pytest

from app.booking.store import BookingStore


@pytest.fixture
def rehearsal():
    pytest.importorskip('psycopg')
    from scripts.database import postgres_rehearsal

    return postgres_rehearsal


def test_rehearsal_source_rejects_a_non_loopback_host(rehearsal, tmp_path):
    config = tmp_path / 'source.env'
    config.write_text(
        'BARBER_POSTGRES_DSN=postgresql://test:synthetic-password@example.test:5432/barber\n',
        encoding='utf-8',
    )

    with pytest.raises(rehearsal.RehearsalRejected, match='loopback PostgreSQL'):
        rehearsal.local_dsn(config)


def test_rehearsal_supabase_requires_verified_tls(rehearsal, tmp_path):
    from psycopg.conninfo import conninfo_to_dict

    config = tmp_path / 'supabase.env'
    config.write_text(
        'BARBER_SUPABASE_DEV_DSN=postgresql://postgres.sample:synthetic@@aws-0-sa-east-1.pooler.supabase.com:5432/postgres\n',
        encoding='utf-8-sig',
    )
    ca = tmp_path / 'ca.crt'
    ca.touch()

    options = conninfo_to_dict(rehearsal.supabase_dsn(config, ca))
    assert options['password'] == 'synthetic@'
    assert options['sslmode'] == 'verify-full'
    assert options['sslrootcert'] == str(ca.resolve())


def test_rehearsal_sample_exercises_replay_and_a_pending_quote(rehearsal, tmp_path):
    source = BookingStore(tmp_path / 'source.db')
    restored = BookingStore(tmp_path / 'restored.db')
    clock = datetime(2030, 6, 3, 8)
    with patch('app.agent.now', return_value=clock), patch('app.booking.store.now', return_value=clock):
        sample = rehearsal.seed_sample(source)
        with source.connect() as source_db, restored.connect() as restored_db:
            source_db.backup(restored_db)
        rehearsal.verify_sample(restored, sample)

    assert len(source.list()) == 1
    assert len(restored.list()) == 2
