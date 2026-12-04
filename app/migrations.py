from sqlite3 import Connection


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
