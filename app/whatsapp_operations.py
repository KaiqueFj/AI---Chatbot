"""Metadata-only queue review and guarded recovery for the private dashboard."""

from collections.abc import Callable
from datetime import datetime, timezone
from time import time
from typing import Literal

from .booking import BookingStore
from .whatsapp_outbox import HELD_READY_AT, HELD_REVIEW_LIMIT


RecoveryKind = Literal['inbound', 'outbound']
INBOUND_RECOVERABLE = "failure_reason IN ('processing_error', 'interrupted')"
OUTBOUND_RECOVERABLE = """
    item.delivery_state IS NULL AND item.ready_at = ?
    AND item.failure_reason IN ('provider_rejected', 'retry_exhausted')
    AND item.expires_at > ?
    AND NOT EXISTS (
        SELECT 1 FROM whatsapp_delivery_attempts AS later JOIN whatsapp_outbox AS newer
          ON newer.id = later.outbox_id
        WHERE newer.phone_number_id = item.phone_number_id AND newer.session_id = item.session_id
          AND newer.id > item.id
    )
"""


def _utc(value: int) -> str | None:
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if value else None


def _public_row(row) -> dict:
    return {
        'id': str(row['id']), 'version': row['recovery_version'], 'state': row['state'],
        'category': row['failure_reason'], 'attempts': row['attempts'],
        'created_at': _utc(row['created_at']), 'updated_at': _utc(row['updated_at']),
        'can_requeue': bool(row['can_requeue']),
    }


class WhatsAppOperations:
    def __init__(self, store: BookingStore, phone_number_id: str, *, clock: Callable[[], float] = time):
        self.store = store
        self.phone_number_id = phone_number_id
        self.clock = clock

    def review(self) -> dict:
        with self.store.connect() as db:
            inbound_counts = db.execute("""
                SELECT COUNT(CASE WHEN status = 'pending' THEN 1 END) AS pending,
                    COUNT(DISTINCT CASE WHEN status = 'failed' THEN session_id END) AS blocked
                FROM whatsapp_inbox WHERE phone_number_id = ? AND status IN ('pending', 'failed')
            """, (self.phone_number_id,)).fetchone()
            held_count = db.execute("""
                SELECT COUNT(*) AS held FROM whatsapp_outbox
                WHERE phone_number_id = ? AND delivery_state IS NULL AND ready_at = ?
            """, (self.phone_number_id, HELD_READY_AT)).fetchone()['held']
            inbound = db.execute(f"""
                SELECT id, recovery_version, attempts, failure_reason, created_at, updated_at, status AS state,
                       CASE WHEN {INBOUND_RECOVERABLE} THEN 1 ELSE 0 END AS can_requeue
                FROM whatsapp_inbox WHERE phone_number_id = ? AND status = 'failed'
                ORDER BY id LIMIT ?
            """, (self.phone_number_id, HELD_REVIEW_LIMIT)).fetchall()
            outbound = db.execute(f"""
                SELECT id, recovery_version, attempts, failure_reason, created_at, updated_at,
                    CASE WHEN delivery_state IS NOT NULL THEN delivery_state
                         WHEN ready_at = ? THEN 'held' WHEN claim_token IS NOT NULL THEN 'sending'
                         ELSE 'queued' END AS state,
                    CASE WHEN {OUTBOUND_RECOVERABLE} THEN 1 ELSE 0 END AS can_requeue
                FROM whatsapp_outbox AS item WHERE phone_number_id = ?
                ORDER BY CASE WHEN delivery_state IS NULL AND ready_at = ? THEN 0 ELSE 1 END,
                         CASE WHEN delivery_state IS NULL AND ready_at = ? THEN id ELSE -id END
                LIMIT ?
            """, (HELD_READY_AT, HELD_READY_AT, int(self.clock()), self.phone_number_id,
                  HELD_READY_AT, HELD_READY_AT, HELD_REVIEW_LIMIT)).fetchall()
        return {
            'pending_inbound': inbound_counts['pending'], 'blocked_conversations': inbound_counts['blocked'],
            'held_outbound': held_count, 'inbound': [_public_row(row) for row in inbound],
            'outbound': [_public_row(row) for row in outbound],
        }

    def requeue(self, kind: RecoveryKind, item_id: int, version: int) -> bool:
        with self.store.connect(write=True) as db:
            now = int(self.clock())
            if kind == 'inbound':
                changed = db.execute(f"""
                    UPDATE whatsapp_inbox AS item SET status = 'pending', attempts = 0, ready_at = ?,
                        updated_at = ?, failure_reason = NULL, recovery_version = recovery_version + 1
                    WHERE id = ? AND phone_number_id = ? AND recovery_version = ? AND status = 'failed'
                      AND {INBOUND_RECOVERABLE} AND NOT EXISTS (
                        SELECT 1 FROM whatsapp_inbox AS earlier WHERE earlier.phone_number_id = item.phone_number_id
                          AND earlier.session_id = item.session_id AND earlier.id < item.id
                          AND earlier.status <> 'completed'
                      )
                """, (now, now, item_id, self.phone_number_id, version)).rowcount
            else:
                changed = db.execute(f"""
                    UPDATE whatsapp_outbox AS item SET attempts = 0, ready_at = ?, updated_at = ?,
                        failure_reason = NULL, recovery_version = recovery_version + 1
                    WHERE id = ? AND phone_number_id = ? AND recovery_version = ? AND {OUTBOUND_RECOVERABLE}
                """, (now, now, item_id, self.phone_number_id, version, HELD_READY_AT, now)).rowcount
        return changed == 1
