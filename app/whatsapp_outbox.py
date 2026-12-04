"""Persist WhatsApp replies with their booking and deliver them outside the transaction."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import time
from typing import Literal
from uuid import uuid4

from .booking import BookingStore
from .database import DatabaseConnection


RETRY_SECONDS = 30
LEASE_SECONDS = 60
# Reserved timestamp for a reply awaiting operator review. Supported by both databases.
HELD_READY_AT = 2**63 - 1
HELD_REVIEW_LIMIT = 25
RecipientKind = Literal['business_scoped_id', 'phone']
DeliveryStatus = Literal['empty', 'sent', 'retry', 'held']


class PermanentDeliveryError(RuntimeError):
    """An automatic retry of this reply is inappropriate."""


@dataclass(frozen=True)
class Delivery:
    id: int
    phone_number_id: str = field(repr=False)
    recipient_kind: RecipientKind
    recipient: str = field(repr=False)
    text: str = field(repr=False)


def queued_at_utc(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).isoformat()


class WhatsAppOutbox:
    def __init__(self, store: BookingStore, *, clock: Callable[[], float] = time):
        self.store = store
        self.clock = clock

    @staticmethod
    def enqueue(
        db: DatabaseConnection, text: str, *, session_id: str, request_id: str, phone_number_id: str,
        recipient_kind: RecipientKind, recipient: str,
    ) -> None:
        db.execute(
            """INSERT INTO whatsapp_outbox
               (session_id, request_id, phone_number_id, recipient_kind, recipient, reply)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (session_id, request_id, phone_number_id, recipient_kind, recipient, text),
        )

    def held_for_review(self) -> tuple[int, list[dict[str, int | str | None]]]:
        with self.store.connect() as db:
            rows = db.execute("""
                SELECT held.id, receipt.created_at, COUNT(*) OVER () AS total
                FROM whatsapp_outbox AS held
                LEFT JOIN chat_receipts AS receipt
                  ON held.session_id = receipt.session_id AND held.request_id = receipt.request_id
                WHERE held.ready_at = ?
                ORDER BY held.id
                LIMIT ?
            """, (HELD_READY_AT, HELD_REVIEW_LIMIT)).fetchall()
        return (rows[0]['total'] if rows else 0, [
            {'id': row['id'], 'queued_at': queued_at_utc(row['created_at'])} for row in rows
        ])

    def _claim(self, token: str, phone_number_id: str | None) -> Delivery | None:
        with self.store.connect(write=True) as db:
            now = int(self.clock())
            row = db.execute("""
                SELECT candidate.id, candidate.phone_number_id, candidate.recipient_kind,
                       candidate.recipient, candidate.reply
                FROM whatsapp_outbox AS candidate
                WHERE candidate.ready_at <= ?
                  AND (? OR candidate.phone_number_id = ?)
                  AND NOT EXISTS (
                    SELECT 1 FROM whatsapp_outbox AS earlier
                    WHERE earlier.session_id = candidate.session_id AND earlier.id < candidate.id
                      AND earlier.ready_at <> ?
                  )
                ORDER BY candidate.id
                LIMIT 1
            """, (now, phone_number_id is None, phone_number_id, HELD_READY_AT)).fetchone()
            if row is None:
                return None
            db.execute(
                'UPDATE whatsapp_outbox SET ready_at = ?, claim_token = ? WHERE id = ?',
                (now + LEASE_SECONDS, token, row['id']),
            )
            return Delivery(row['id'], row['phone_number_id'], row['recipient_kind'], row['recipient'], row['reply'])

    def dispatch_one(self, send: Callable[[Delivery], None], *, phone_number_id: str | None = None) -> DeliveryStatus:
        token = uuid4().hex
        delivery = self._claim(token, phone_number_id)
        if delivery is None:
            return 'empty'
        try:
            send(delivery)
        except PermanentDeliveryError:
            self._release(delivery.id, token, HELD_READY_AT)
            return 'held'
        except Exception:
            self._release(delivery.id, token, int(self.clock()) + RETRY_SECONDS)
            return 'retry'

        with self.store.connect(write=True) as db:
            db.execute('DELETE FROM whatsapp_outbox WHERE id = ? AND claim_token = ?', (delivery.id, token))
        return 'sent'

    def _release(self, delivery_id: int, token: str, ready_at: int) -> None:
        with self.store.connect(write=True) as db:
            db.execute(
                """UPDATE whatsapp_outbox SET ready_at = ?, claim_token = NULL
                   WHERE id = ? AND claim_token = ?""",
                (ready_at, delivery_id, token),
            )
