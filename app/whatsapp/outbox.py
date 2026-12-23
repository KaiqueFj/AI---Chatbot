"""Persist WhatsApp replies with their booking and deliver them outside the transaction."""

import re
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime, timezone
from random import randint
from time import time
from typing import Literal
from uuid import uuid4

from app.booking.store import BookingStore
from app.persistence.database import DatabaseConnection, whatsapp_send_slot
from app.whatsapp.delivery import META_MESSAGE_ID_PATTERN, DeliveryEvent, record_delivery


RETRY_SECONDS = 30
LEASE_SECONDS = 60
MAX_DELIVERY_ATTEMPTS = 4
SERVICE_WINDOW_SECONDS = 24 * 60 * 60
CONFIRMATION_BUTTON_PREFIX = 'confirm:'
CONFIRMATION_BUTTON_PATTERN = rf'^{CONFIRMATION_BUTTON_PREFIX}[0-9a-f]{{32}}$'
MAX_INTERACTIVE_BODY = 1024
# Reserved timestamp for a reply awaiting operator review. Supported by both databases.
HELD_READY_AT = 2**63 - 1
HELD_REVIEW_LIMIT = 25
RecipientKind = Literal['business_scoped_id', 'phone']
DeliveryStatus = Literal['empty', 'accepted', 'retry', 'held', 'superseded']


class RetryableDeliveryError(RuntimeError):
    def __init__(self, message: str, *, retry_after: int = 0):
        super().__init__(message)
        self.retry_after = retry_after


class PermanentDeliveryError(RuntimeError):
    """An automatic retry of this reply is inappropriate."""

    reason = 'provider_rejected'


@dataclass(frozen=True)
class Delivery:
    id: int
    phone_number_id: str = field(repr=False)
    recipient_kind: RecipientKind
    recipient: str = field(repr=False)
    text: str = field(repr=False)
    callback_token: str | None = field(default=None, repr=False)
    confirmation_button_id: str | None = field(default=None, repr=False)


def queued_at_utc(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).isoformat()


class WhatsAppOutbox:
    def __init__(
        self, store: BookingStore, *, clock: Callable[[], float] = time, jitter: Callable[[int, int], int] = randint,
    ):
        self.store = store
        self.clock = clock
        self.jitter = jitter

    @staticmethod
    def enqueue(
        db: DatabaseConnection, text: str, *, session_id: str, request_id: str, phone_number_id: str,
        recipient_kind: RecipientKind, recipient: str,
        created_at: int | None = None, expires_at: int | None = None,
        is_proposal: bool = False,
    ) -> None:
        queued_at = int(time()) if created_at is None else created_at
        button_id = (
            CONFIRMATION_BUTTON_PREFIX + uuid4().hex if is_proposal and len(text) <= MAX_INTERACTIVE_BODY else None
        )
        db.execute(
            """INSERT INTO whatsapp_outbox
               (session_id, request_id, phone_number_id, recipient_kind, recipient, reply,
                created_at, updated_at, expires_at, confirmation_button_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session_id, request_id, phone_number_id, recipient_kind, recipient, text, queued_at, queued_at,
             expires_at, button_id),
        )

    def held_for_review(
        self, *, phone_number_id: str,
    ) -> tuple[int, list[dict[str, int | str | None]]]:
        with self.store.connect() as db:
            rows = db.execute("""
                SELECT held.id, receipt.created_at, COUNT(*) OVER () AS total
                FROM whatsapp_outbox AS held
                LEFT JOIN chat_receipts AS receipt
                  ON held.session_id = receipt.session_id AND held.request_id = receipt.request_id
                WHERE held.ready_at = ? AND held.delivery_state IS NULL
                    AND held.phone_number_id = ?
                ORDER BY held.id
                LIMIT ?
            """, (HELD_READY_AT, phone_number_id, HELD_REVIEW_LIMIT)).fetchall()
        return (rows[0]['total'] if rows else 0, [
            {'id': row['id'], 'queued_at': queued_at_utc(row['created_at'])} for row in rows
        ])

    def queue_stats(self, phone_number_id: str) -> tuple[int, int]:
        with self.store.connect() as db:
            row = db.execute("""
                SELECT COUNT(*) AS depth, MIN(NULLIF(created_at, 0)) AS oldest
                FROM whatsapp_outbox
                WHERE phone_number_id = ? AND delivery_state IS NULL AND ready_at <> ?
            """, (phone_number_id, HELD_READY_AT)).fetchone()
        return row['depth'], max(0, int(self.clock()) - row['oldest']) if row['oldest'] is not None else 0

    def _claim(
        self, token: str, phone_number_id: str | None, send_slot: ExitStack,
    ) -> tuple[Delivery, int, int | None] | DeliveryStatus:
        with self.store.connect(write=True) as db:
            now = int(self.clock())
            candidates = db.execute("""
                SELECT candidate.id, candidate.phone_number_id, candidate.recipient_kind,
                       candidate.recipient, candidate.reply, candidate.attempts, candidate.created_at,
                       candidate.expires_at, candidate.confirmation_button_id, candidate.session_id
                FROM whatsapp_outbox AS candidate
                WHERE candidate.delivery_state IS NULL AND candidate.ready_at <= ?
                  AND (? OR candidate.phone_number_id = ?)
                  AND NOT EXISTS (
                    SELECT 1 FROM whatsapp_outbox AS earlier
                    WHERE earlier.session_id = candidate.session_id AND earlier.id < candidate.id
                      AND earlier.phone_number_id = candidate.phone_number_id
                      AND earlier.ready_at <> ? AND earlier.delivery_state IS NULL
                  )
                ORDER BY candidate.id
                LIMIT 16
            """, (now, phone_number_id is None, phone_number_id, HELD_READY_AT)).fetchall()
            for row in candidates:
                with ExitStack() as candidate_slot:
                    if candidate_slot.enter_context(whatsapp_send_slot(self.store, row['session_id'])):
                        send_slot.enter_context(candidate_slot.pop_all())
                        break
            else:
                return 'empty'
            expires_at = row['expires_at']
            if expires_at is None and row['created_at'] == 0:
                # A pre-v4 reply can use its durable inbound timestamp. Older
                # replies without that evidence need manual review.
                inbound = db.execute("""
                    SELECT inbound.created_at FROM whatsapp_inbox AS inbound JOIN whatsapp_outbox AS reply
                      ON inbound.session_id = reply.session_id AND inbound.request_id = reply.request_id
                     AND inbound.phone_number_id = reply.phone_number_id
                    WHERE reply.id = ?
                """, (row['id'],)).fetchone()
                if inbound is None:
                    self._hold(db, row['id'], now, 'unknown_window')
                    return 'held'
                expires_at = inbound['created_at'] + SERVICE_WINDOW_SECONDS
                db.execute('UPDATE whatsapp_outbox SET expires_at = ?, created_at = ? WHERE id = ?',
                           (expires_at, inbound['created_at'], row['id']))
            if expires_at is not None and expires_at <= now:
                self._hold(db, row['id'], now, 'expired')
                return 'held'
            if row['attempts'] >= MAX_DELIVERY_ATTEMPTS:
                self._hold(db, row['id'], now, 'retry_exhausted')
                return 'held'
            attempt = row['attempts'] + 1
            db.execute(
                """UPDATE whatsapp_outbox SET ready_at = ?, claim_token = ?, attempts = ?,
                   updated_at = ?, failure_reason = NULL WHERE id = ?""",
                (now + LEASE_SECONDS, token, attempt, now, row['id']),
            )
            db.execute("""
                INSERT INTO whatsapp_delivery_attempts (outbox_id, phone_number_id, callback_token, updated_at)
                VALUES (?, ?, ?, ?)
            """, (row['id'], row['phone_number_id'], token, now))
            delivery = Delivery(
                row['id'], row['phone_number_id'], row['recipient_kind'], row['recipient'], row['reply'], token,
                row['confirmation_button_id'],
            )
            return delivery, attempt, expires_at

    def dispatch_one(self, send: Callable[[Delivery], str], *, phone_number_id: str | None = None) -> DeliveryStatus:
        with ExitStack() as send_slot:
            token = uuid4().hex
            claim = self._claim(token, phone_number_id, send_slot)
            if isinstance(claim, str):
                return claim
            return self._send_claim(send, token, *claim)

    def _send_claim(
        self, send: Callable[[Delivery], str], token: str, delivery: Delivery, attempt: int, expires_at: int | None,
    ) -> DeliveryStatus:
        try:
            meta_id = send(delivery)
            if not isinstance(meta_id, str) or not re.fullmatch(META_MESSAGE_ID_PATTERN, meta_id):
                raise RetryableDeliveryError('Invalid WhatsApp acknowledgment.')
        except PermanentDeliveryError as error:
            return self._release(delivery.id, token, HELD_READY_AT, error.reason)
        except Exception as error:
            if attempt >= MAX_DELIVERY_ATTEMPTS:
                return self._release(delivery.id, token, HELD_READY_AT, 'retry_exhausted')
            maximum = RETRY_SECONDS * 2 ** (attempt - 1)
            delay = self.jitter(maximum // 2, maximum)
            if isinstance(error, RetryableDeliveryError):
                delay = max(delay, error.retry_after)
            ready_at = int(self.clock()) + delay
            if expires_at is not None and ready_at >= expires_at:
                return self._release(delivery.id, token, HELD_READY_AT, 'expired')
            return self._release(delivery.id, token, ready_at, 'transient')

        with self.store.connect(write=True) as db:
            now = int(self.clock())
            record_delivery(db, delivery.phone_number_id, DeliveryEvent(meta_id, 'accepted', None, token), now)
            bound = db.execute("""
                SELECT 1 FROM whatsapp_delivery_attempts WHERE callback_token = ? AND meta_message_id = ?
            """, (token, meta_id)).fetchone()
            if bound is not None:
                return 'accepted'
            current = db.execute('SELECT claim_token FROM whatsapp_outbox WHERE id = ?', (delivery.id,)).fetchone()
            if current['claim_token'] == token:
                self._hold(db, delivery.id, now, 'correlation_conflict')
                return 'held'
        return 'superseded'

    @staticmethod
    def _hold(db: DatabaseConnection, delivery_id: int, now: int, reason: str) -> None:
        db.execute("""
            UPDATE whatsapp_outbox SET ready_at = ?, updated_at = ?, claim_token = NULL, failure_reason = ?
            WHERE id = ?
        """, (HELD_READY_AT, now, reason, delivery_id))

    def _release(self, delivery_id: int, token: str, ready_at: int, reason: str) -> DeliveryStatus:
        with self.store.connect(write=True) as db:
            changed = db.execute(
                """UPDATE whatsapp_outbox SET ready_at = ?, claim_token = NULL, updated_at = ?, failure_reason = ?
                   WHERE id = ? AND claim_token = ?""",
                (ready_at, int(self.clock()), reason, delivery_id, token),
            ).rowcount
        if changed != 1:
            return 'superseded'
        return 'held' if ready_at == HELD_READY_AT else 'retry'
