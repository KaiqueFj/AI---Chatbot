import re
from datetime import datetime, timezone

from .booking import BookingStore
from .database import DatabaseConnection


REQUEST = re.compile(
    r'(?:por favor,? )?(?:quero |preciso |gostaria de |posso |pode me deixar )?'
    r'falar com (?:um |uma )?(?:atendente|humano|humana|alguem|uma pessoa)'
    r'(?:,? por favor)?[.!? ]*'
)


class HandoffStore:
    """Local queue for requests that an operator can review and close."""

    def __init__(self, store: BookingStore):
        self.store = store

    def request(self, db: DatabaseConnection, session_id: str) -> int:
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
        requests = [dict(row) for row in rows]
        for request in requests:
            if isinstance(request['created_at'], datetime):
                request['created_at'] = request['created_at'].astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        return requests

    def resolve(self, ticket_id: int) -> bool:
        with self.store.connect(write=True) as db:
            return db.execute(
                """UPDATE handoff_requests
                   SET resolved_at=coalesce(resolved_at, ?)
                   WHERE id=?""",
                (datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), ticket_id),
            ).rowcount == 1
