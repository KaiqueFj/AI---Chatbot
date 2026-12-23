from sqlite3 import Connection


def whatsapp_delivery_migration(identity: str) -> tuple[str, ...]:
    return (
        'ALTER TABLE whatsapp_inbox ADD COLUMN provider_sent_at BIGINT',
        'ALTER TABLE whatsapp_inbox ADD COLUMN recovery_version INTEGER NOT NULL DEFAULT 0',
        'ALTER TABLE whatsapp_outbox ADD COLUMN created_at BIGINT NOT NULL DEFAULT 0',
        'ALTER TABLE whatsapp_outbox ADD COLUMN expires_at BIGINT',
        'ALTER TABLE whatsapp_outbox ADD COLUMN updated_at BIGINT NOT NULL DEFAULT 0',
        'ALTER TABLE whatsapp_outbox ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0',
        'ALTER TABLE whatsapp_outbox ADD COLUMN recovery_version INTEGER NOT NULL DEFAULT 0',
        'ALTER TABLE whatsapp_outbox ADD COLUMN delivery_state TEXT',
        'ALTER TABLE whatsapp_outbox ADD COLUMN failure_reason TEXT',
        """CREATE INDEX whatsapp_outbox_pending ON whatsapp_outbox(phone_number_id, ready_at, id)
           WHERE delivery_state IS NULL""",
        f"""
        CREATE TABLE whatsapp_delivery_attempts (
            id {identity},
            outbox_id BIGINT NOT NULL REFERENCES whatsapp_outbox(id),
            phone_number_id TEXT NOT NULL,
            callback_token TEXT NOT NULL UNIQUE,
            meta_message_id TEXT,
            delivery_state TEXT,
            provider_at BIGINT,
            updated_at BIGINT NOT NULL,
            UNIQUE (phone_number_id, meta_message_id)
        )
        """,
        'CREATE INDEX whatsapp_delivery_attempts_reply ON whatsapp_delivery_attempts(outbox_id, id)',
    )


def whatsapp_inbox_migration(identity: str) -> tuple[str, ...]:
    return (
        f"""
        CREATE TABLE whatsapp_inbox (
            id {identity},
            phone_number_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            message_type TEXT NOT NULL,
            payload TEXT,
            recipient_kind TEXT,
            recipient TEXT,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'processing', 'completed', 'failed')),
            attempts INTEGER NOT NULL DEFAULT 0,
            ready_at BIGINT NOT NULL,
            created_at BIGINT NOT NULL,
            updated_at BIGINT NOT NULL,
            worker_slot INTEGER,
            claim_token TEXT,
            failure_reason TEXT,
            UNIQUE (phone_number_id, message_id)
        )
        """,
        """CREATE INDEX whatsapp_inbox_active_session
           ON whatsapp_inbox(phone_number_id, session_id, id) WHERE status <> 'completed'""",
        """CREATE INDEX whatsapp_inbox_active
           ON whatsapp_inbox(phone_number_id, status, ready_at, id) WHERE status <> 'completed'""",
        """CREATE UNIQUE INDEX whatsapp_inbox_worker_slot
           ON whatsapp_inbox(phone_number_id, worker_slot) WHERE status = 'processing'""",
    )


WHATSAPP_BUTTON_MIGRATION = (
    'ALTER TABLE whatsapp_outbox ADD COLUMN confirmation_button_id TEXT',
)


MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        """
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY,
            customer_id TEXT NOT NULL,
            service TEXT NOT NULL,
            professional TEXT NOT NULL,
            start_at TEXT NOT NULL,
            end_at TEXT NOT NULL,
            price INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'confirmed'
        )
        """,
        'CREATE INDEX IF NOT EXISTS idx_slots ON appointments(professional, start_at, end_at)',
        'CREATE INDEX IF NOT EXISTS idx_customer_history ON appointments(customer_id, id)',
        'CREATE INDEX IF NOT EXISTS idx_appointments_start ON appointments(start_at)',
        """
        CREATE TABLE IF NOT EXISTS chat_drafts (
            session_id TEXT PRIMARY KEY,
            state TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_receipts (
            session_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            message_hash TEXT NOT NULL,
            reply TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (session_id, request_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS handoff_requests (
            id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
            resolved_at TEXT
        )
        """,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS handoff_one_open_per_session
        ON handoff_requests(session_id) WHERE resolved_at IS NULL
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL,
            message TEXT NOT NULL,
            reply TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )
        """,
        'CREATE INDEX IF NOT EXISTS chat_history_session ON chat_history(session_id, id)',
        'CREATE INDEX IF NOT EXISTS chat_history_expiration ON chat_history(created_at)',
    ),
    (
        """
        CREATE TABLE whatsapp_outbox (
            id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL,
            request_id TEXT NOT NULL,
            phone_number_id TEXT NOT NULL,
            recipient_kind TEXT NOT NULL,
            recipient TEXT NOT NULL,
            reply TEXT NOT NULL,
            ready_at INTEGER NOT NULL DEFAULT 0,
            claim_token TEXT,
            UNIQUE (session_id, request_id)
        )
        """,
        'CREATE INDEX whatsapp_outbox_session ON whatsapp_outbox(session_id, id)',
    ),
    whatsapp_inbox_migration('INTEGER PRIMARY KEY'),
    whatsapp_delivery_migration('INTEGER PRIMARY KEY'),
    WHATSAPP_BUTTON_MIGRATION,
    ('ALTER TABLE handoff_requests ADD COLUMN taken_over_at BIGINT',),
    ("""CREATE TABLE business_profile (
        id INTEGER PRIMARY KEY CHECK (id=1),
        revision INTEGER NOT NULL CHECK (revision>0),
        profile TEXT NOT NULL
    )""",),
)


def migrate(db: Connection) -> None:
    if not db.in_transaction:
        raise ValueError('Schema migration requires an active write transaction.')
    current = db.execute('PRAGMA user_version').fetchone()[0]
    if not 0 <= current <= len(MIGRATIONS):
        raise ValueError(f'Unsupported SQLite schema version: {current}.')
    for version, statements in enumerate(MIGRATIONS[current:], start=current + 1):
        for statement in statements:
            db.execute(statement)
        db.execute(f'PRAGMA user_version = {version}')
