import re
from sqlite3 import Connection

from .booking import BookingStore


REQUEST = re.compile(
    r'(?:por favor,? )?(?:quero |preciso |gostaria de |posso |pode me deixar )?'
    r'falar com (?:um |uma )?(?:atendente|humano|humana|alguem|uma pessoa)'
    r'(?:,? por favor)?[.!? ]*'
)


class HandoffStore:
    """Local queue for requests that an operator can review and close."""

    def __init__(self, store: BookingStore):
        self.store = store
        with store.connect(write=True) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS handoff_requests (
                    id INTEGER PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                    resolved_at TEXT
                )
            """)
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS handoff_one_open_per_session
                ON handoff_requests(session_id) WHERE resolved_at IS NULL
            """)

    def request(self, db: Connection, session_id: str) -> int:
        db.execute(
            """INSERT INTO handoff_requests(session_id) VALUES (?)
               ON CONFLICT(session_id) WHERE resolved_at IS NULL DO NOTHING""",
            (session_id,),
        )
        return db.execute(
            'SELECT id FROM handoff_requests WHERE session_id=? AND resolved_at IS NULL',
            (session_id,),
        ).fetchone()['id']

    def open_requests(self) -> list[dict]:
        with self.store.connect() as db:
            rows = db.execute(
                'SELECT id, created_at FROM handoff_requests WHERE resolved_at IS NULL ORDER BY id',
            ).fetchall()
        return [dict(row) for row in rows]

    def resolve(self, ticket_id: int) -> bool:
        with self.store.connect(write=True) as db:
            return db.execute(
                """UPDATE handoff_requests
                   SET resolved_at=coalesce(resolved_at, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
                   WHERE id=?""",
                (ticket_id,),
            ).rowcount == 1
