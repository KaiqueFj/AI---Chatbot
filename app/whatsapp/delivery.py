"""Correlate Meta delivery evidence with the attempt recorded before sending."""

from dataclasses import dataclass, field
from typing import Literal

from app.persistence.database import DatabaseConnection


META_MESSAGE_ID_PATTERN = r'^wamid\.[A-Za-z0-9._+=/-]{1,250}$'
ProviderState = Literal['accepted', 'sent', 'delivered', 'read', 'failed']
STAGE = {'accepted': 0, 'sent': 1, 'delivered': 2, 'read': 3}


@dataclass(frozen=True)
class DeliveryEvent:
    meta_id: str = field(repr=False)
    state: ProviderState
    timestamp: int | None
    callback_token: str | None = field(default=None, repr=False)


def record_delivery(
    db: DatabaseConnection, shop: str, event: DeliveryEvent, now: int,
) -> str | None:
    by_id = db.execute("""
        SELECT * FROM whatsapp_delivery_attempts WHERE phone_number_id = ? AND meta_message_id = ?
    """, (shop, event.meta_id)).fetchone()
    if event.callback_token is not None:
        attempt = db.execute("""
            SELECT * FROM whatsapp_delivery_attempts WHERE phone_number_id = ? AND callback_token = ?
        """, (shop, event.callback_token)).fetchone()
        if (attempt is None or attempt['meta_message_id'] not in (None, event.meta_id)
                or (by_id is not None and by_id['id'] != attempt['id'])):
            return None
    else:
        attempt = by_id
    if attempt is None or not _advances(attempt['delivery_state'], attempt['provider_at'], event):
        return None

    db.execute("""
        UPDATE whatsapp_delivery_attempts
        SET meta_message_id = ?, delivery_state = ?, provider_at = ?, updated_at = ? WHERE id = ?
    """, (event.meta_id, event.state, event.timestamp, now, attempt['id']))
    # Several attempts can reach Meta after an ambiguous network result. The
    # best evidence across them describes the reply, including late callbacks.
    reply_id = attempt['outbox_id']
    best = db.execute("""
        SELECT delivery_state FROM whatsapp_delivery_attempts
        WHERE outbox_id = ? AND delivery_state IS NOT NULL
        ORDER BY CASE delivery_state WHEN 'read' THEN 4 WHEN 'delivered' THEN 3
                 WHEN 'sent' THEN 2 WHEN 'accepted' THEN 1 ELSE 0 END DESC
        LIMIT 1
    """, (reply_id,)).fetchone()['delivery_state']
    previous = db.execute('SELECT delivery_state FROM whatsapp_outbox WHERE id = ?', (reply_id,)).fetchone()
    if previous['delivery_state'] == best:
        return None
    db.execute("""
        UPDATE whatsapp_outbox SET delivery_state = ?, updated_at = ?, failure_reason = ?,
            claim_token = NULL, ready_at = 0, recipient = '', recipient_kind = '', reply = ''
        WHERE id = ?
    """, (best, now, 'meta_delivery_failed' if best == 'failed' else None, reply_id))
    return best


def _advances(previous: str | None, last_at: int | None, event: DeliveryEvent) -> bool:
    if previous is None:
        return True
    if event.state == 'accepted':
        return False
    if previous == event.state:
        return last_at is not None and event.timestamp is not None and event.timestamp > last_at
    if event.state == 'failed':
        return previous in ('accepted', 'sent') and (last_at is None or event.timestamp >= last_at)
    if previous == 'failed':
        return event.state in ('read', 'delivered') or event.timestamp > last_at
    # A read receipt proves delivery even if an earlier notification arrives later.
    return STAGE[event.state] > STAGE[previous]
