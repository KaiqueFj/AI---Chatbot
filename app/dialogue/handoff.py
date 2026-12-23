import re
from datetime import datetime, timezone
from time import time
from typing import Literal

from app.booking.store import BookingStore
from app.persistence.database import DatabaseConnection, whatsapp_send_slot


REQUEST = re.compile(
    r'(?:por favor,? )?(?:quero |preciso |gostaria de |posso |pode me deixar )?'
    r'falar com (?:um |uma )?(?:atendente|humano|humana|alguem|uma pessoa)'
    r'(?:,? por favor)?[.!? ]*'
)
SHOP_CONVERSATION = """
    EXISTS (SELECT 1 FROM whatsapp_outbox AS reply
            WHERE reply.session_id = handoff_requests.session_id AND reply.phone_number_id = ?)
"""
DASHBOARD_SCOPE = f"(substr(session_id, 1, 3) <> 'wa:' OR {SHOP_CONVERSATION})"


class HandoffStore:
    """Local queue and durable WhatsApp automation pause."""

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

    @staticmethod
    def is_paused(db: DatabaseConnection, session_id: str) -> bool:
        return db.execute("""
            SELECT 1 FROM handoff_requests
            WHERE session_id = ? AND resolved_at IS NULL AND taken_over_at IS NOT NULL
        """, (session_id,)).fetchone() is not None

    def open_requests(self, phone_number_id: str | None = None) -> list[dict]:
        with self.store.connect() as db:
            rows = db.execute(f"""
                SELECT id, created_at, taken_over_at, {SHOP_CONVERSATION} AS can_take_over
                FROM handoff_requests WHERE resolved_at IS NULL AND {DASHBOARD_SCOPE}
                ORDER BY id
            """, (phone_number_id, phone_number_id)).fetchall()
        requests = []
        for row in rows:
            created_at = row['created_at']
            if isinstance(created_at, datetime):
                created_at = created_at.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            request = {'id': row['id'], 'created_at': created_at}
            if row['can_take_over']:
                request['automation_paused'] = row['taken_over_at'] is not None
            requests.append(request)
        return requests

    def take_over(self, ticket_id: int, phone_number_id: str) -> Literal['paused', 'busy', 'missing']:
        with self.store.connect() as db:
            row = db.execute(f"""
                SELECT session_id, taken_over_at FROM handoff_requests
                WHERE id = ? AND resolved_at IS NULL AND {SHOP_CONVERSATION}
            """, (ticket_id, phone_number_id)).fetchone()
        if row is None:
            return 'missing'
        if row['taken_over_at'] is not None:
            return 'paused'
        session_id = row['session_id']
        with whatsapp_send_slot(self.store, session_id) as acquired:
            if not acquired:
                return 'busy'
            with self.store.connect(write=True) as db:
                now = int(time())
                # A send can still be running if its database lock connection failed.
                if db.execute("""
                    SELECT 1 FROM whatsapp_outbox
                    WHERE phone_number_id = ? AND session_id = ? AND delivery_state IS NULL
                      AND claim_token IS NOT NULL AND ready_at > ?
                    LIMIT 1
                """, (phone_number_id, session_id, now)).fetchone() is not None:
                    return 'busy'
                updated = db.execute("""
                    UPDATE handoff_requests SET taken_over_at = COALESCE(taken_over_at, ?)
                    WHERE id = ? AND resolved_at IS NULL
                """, (now, ticket_id)).rowcount
                if not updated:
                    return 'missing'
                db.execute('DELETE FROM chat_drafts WHERE session_id = ?', (session_id,))
                db.execute("""
                    UPDATE whatsapp_inbox SET status = 'completed', updated_at = ?, payload = NULL,
                        recipient = NULL, recipient_kind = NULL, worker_slot = NULL, claim_token = NULL,
                        failure_reason = NULL
                    WHERE phone_number_id = ? AND session_id = ? AND status <> 'completed'
                """, (now, phone_number_id, session_id))
                db.execute("""
                    UPDATE whatsapp_outbox SET delivery_state = 'cancelled', updated_at = ?, ready_at = 0,
                        recipient = '', recipient_kind = '', reply = '', claim_token = NULL, failure_reason = NULL,
                        confirmation_button_id = NULL
                    WHERE phone_number_id = ? AND session_id = ? AND delivery_state IS NULL
                """, (now, phone_number_id, session_id))
        return 'paused'

    def resolve(self, ticket_id: int, phone_number_id: str | None = None) -> bool:
        return self._close(ticket_id, phone_number_id, f'taken_over_at IS NULL AND {DASHBOARD_SCOPE}')

    def resume(self, ticket_id: int, phone_number_id: str) -> bool:
        return self._close(ticket_id, phone_number_id, f'taken_over_at IS NOT NULL AND {SHOP_CONVERSATION}')

    def _close(self, ticket_id: int, phone_number_id: str | None, scope: str) -> bool:
        with self.store.connect(write=True) as db:
            return db.execute(
                f"""UPDATE handoff_requests
                   SET resolved_at=coalesce(resolved_at, ?)
                   WHERE id=? AND {scope}""",
                (datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), ticket_id, phone_number_id),
            ).rowcount == 1
