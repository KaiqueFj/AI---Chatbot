"""Persist signed inbound messages and process one turn per conversation at a time."""

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from sqlite3 import Row
from time import time
from typing import Any, Literal
from uuid import uuid4

from app.dialogue.conversation import ChatConflict, ConversationStore
from app.persistence.database import DatabaseConnection, try_file_slot
from app.dialogue.handoff import HandoffStore
from app.whatsapp.audio import MAX_VOICE_TEXT, AudioUnavailable
from app.whatsapp.outbox import (SERVICE_WINDOW_SECONDS, RecipientKind,
                              WhatsAppOutbox)

WORKER_SLOTS = (0, 1)
MAX_ATTEMPTS = 4
RETRY_SECONDS = 15
InboundOutcome = Literal['empty', 'completed', 'retry', 'failed', 'lost']
InboxRow = Row | dict[str, Any]


@dataclass(frozen=True)
class InboundMessage:
    message_id: str = field(repr=False)
    session_id: str = field(repr=False)
    request_id: str = field(repr=False)
    message_type: str
    payload: str = field(repr=False)
    recipient_kind: RecipientKind
    recipient: str = field(repr=False)
    provider_sent_at: int | None = None


@dataclass(frozen=True)
class InboxQueueStats:
    depth: int
    oldest_seconds: int
    failed: int
    pending: int
    oldest_pending_seconds: int
    blocked_conversations: int


class ClaimLost(RuntimeError):
    pass


class WhatsAppInbox:
    def __init__(
        self, conversations: ConversationStore, phone_number_id: str, *, clock: Callable[[], float] = time,
    ):
        self.conversations = conversations
        self.store = conversations.store
        self.phone_number_id = phone_number_id
        self.clock = clock
        self.transcribe_audio: Callable[[str], str] | None = None
        self.sqlite_path = Path(self.store.path).resolve() if self.store.path is not None else None

    def enqueue(self, messages: list[InboundMessage], *, db: DatabaseConnection | None = None) -> int:
        """Insert the validated batch and return the number of original events."""
        if not messages:
            return 0
        inserted = 0
        with self.store.connect(write=True, db=db) as connection:
            now = int(self.clock())
            for message in messages:
                paused = HandoffStore.is_paused(connection, message.session_id)
                inserted += connection.execute("""
                    INSERT INTO whatsapp_inbox
                        (phone_number_id, message_id, session_id, request_id, message_type, payload,
                         recipient_kind, recipient, ready_at, created_at, updated_at, provider_sent_at, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (phone_number_id, message_id) DO NOTHING
                """, (self.phone_number_id, message.message_id, message.session_id, message.request_id,
                      message.message_type, None if paused else message.payload,
                      None if paused else message.recipient_kind, None if paused else message.recipient,
                      now, now, now, message.provider_sent_at, 'completed' if paused else 'pending')).rowcount
        return inserted

    def queue_stats(self) -> InboxQueueStats:
        with self.store.connect() as db:
            row = db.execute("""
                SELECT COUNT(*) AS depth, MIN(created_at) AS oldest,
                       COUNT(CASE WHEN status = 'failed' THEN 1 END) AS failed,
                       COUNT(CASE WHEN status = 'pending' THEN 1 END) AS pending,
                       MIN(CASE WHEN status = 'pending' THEN created_at END) AS oldest_pending,
                       COUNT(DISTINCT CASE WHEN status = 'failed' THEN session_id END) AS blocked
                FROM whatsapp_inbox WHERE phone_number_id = ? AND status <> 'completed'
            """, (self.phone_number_id,)).fetchone()
        now = int(self.clock())
        oldest = max(0, now - row['oldest']) if row['oldest'] is not None else 0
        oldest_pending = max(0, now - row['oldest_pending']) if row['oldest_pending'] is not None else 0
        return InboxQueueStats(row['depth'], oldest, row['failed'], row['pending'], oldest_pending, row['blocked'])

    def _candidate(self, db: DatabaseConnection, slot: int) -> InboxRow | None:
        return db.execute("""
            SELECT candidate.*
            FROM whatsapp_inbox AS candidate
            WHERE candidate.phone_number_id = ? AND candidate.status <> 'completed'
              AND ((candidate.status = 'processing' AND candidate.worker_slot = ?)
                   OR (candidate.status = 'pending' AND candidate.ready_at <= ?
                       AND NOT EXISTS (
                           SELECT 1 FROM whatsapp_inbox AS earlier
                           WHERE earlier.phone_number_id = candidate.phone_number_id
                             AND earlier.session_id = candidate.session_id AND earlier.id < candidate.id
                             AND earlier.status <> 'completed'
                       )))
            ORDER BY CASE WHEN candidate.status = 'processing' THEN 0 ELSE 1 END, candidate.id
            LIMIT 1
        """, (self.phone_number_id, slot, int(self.clock()))).fetchone()

    def _slot(self, slot: int) -> AbstractContextManager[bool]:
        if self.sqlite_path is not None:
            return try_file_slot(self.sqlite_path.with_name(f'{self.sqlite_path.name}-inbox-{slot}.lock'))
        assert self.store.postgres is not None
        return self.store.postgres.try_whatsapp_slot('inbox', slot)

    def process_one(self, slot: int = 0) -> InboundOutcome:
        if slot not in WORKER_SLOTS:
            raise ValueError('Invalid WhatsApp inbox worker slot.')
        # Avoid a write transaction and an ownership lock when the queue is idle.
        with self.store.connect() as db:
            if self._candidate(db, slot) is None:
                return 'empty'
        with self._slot(slot) as acquired:
            if not acquired:
                return 'empty'
            token = uuid4().hex
            with self.store.connect(write=True) as db:
                row = self._candidate(db, slot)
                if row is None:
                    return 'empty'
                if row['attempts'] >= MAX_ATTEMPTS:
                    self._fail(db, row['id'], row['claim_token'], 'interrupted', retry_at=None)
                    return 'failed'
                attempt = row['attempts'] + 1
                db.execute("""
                    UPDATE whatsapp_inbox SET status = 'processing', worker_slot = ?, claim_token = ?,
                                              attempts = ?, updated_at = ?, failure_reason = NULL
                    WHERE id = ?
                """, (slot, token, attempt, int(self.clock()), row['id']))
            return self._process_claim(row, token, attempt)

    def _process_claim(self, row: InboxRow, token: str, attempt: int) -> InboundOutcome:
        def guard_write(db: DatabaseConnection) -> None:
            if db.execute(
                "SELECT 1 FROM whatsapp_inbox WHERE id = ? AND status = 'processing' AND claim_token = ?",
                (row['id'], token),
            ).fetchone() is None:
                raise ClaimLost

        def complete(db: DatabaseConnection) -> None:
            changed = db.execute("""
                UPDATE whatsapp_inbox SET status = 'completed', updated_at = ?, payload = NULL,
                    recipient = NULL, recipient_kind = NULL, worker_slot = NULL, claim_token = NULL
                WHERE id = ? AND claim_token = ?
            """, (int(self.clock()), row['id'], token)).rowcount
            if changed != 1:
                raise ClaimLost

        def persist_reply(db: DatabaseConnection, text: str, is_proposal: bool) -> None:
            received_at = min(row['created_at'], row['provider_sent_at'] or row['created_at'])
            WhatsAppOutbox.enqueue(
                db, text, session_id=row['session_id'], request_id=row['request_id'],
                phone_number_id=self.phone_number_id, recipient_kind=row['recipient_kind'],
                recipient=row['recipient'], created_at=int(self.clock()),
                expires_at=received_at + SERVICE_WINDOW_SECONDS,
                is_proposal=is_proposal,
            )
            complete(db)

        try:
            button_id = reply_to = None
            message_type = row['message_type']
            if message_type == 'text':
                text = row['payload']
            elif message_type == 'text_reply':
                text, reply_to = json.loads(row['payload'])
            elif message_type == 'button_reply':
                text, button_id = 'sim', row['payload']
            elif message_type == 'audio':
                text = self._voice_text(row['payload'])
                if not text:
                    with self.store.connect(write=True) as db:
                        guard_write(db)
                        persist_reply(db, 'Não consegui entender o áudio. Pode enviar seu pedido por escrito?', False)
                    return 'completed'
            else:
                return self._record_failure(row['id'], token, 'unsupported_type')

            def confirmation_guard(db: DatabaseConnection, proposal: str) -> bool:
                return message_type != 'audio' and self._matches_proposal(db, row, proposal, reply_to, button_id)

            result = self.conversations.process_turn(
                row['session_id'], text, row['request_id'],
                persist_reply=persist_reply, guard_write=guard_write, confirmation_guard=confirmation_guard,
                interactive_confirmation=button_id is not None,
            )
            if result.replayed:
                # A receipt from before the inbox upgrade can already own this turn.
                with self.store.connect(write=True) as db:
                    complete(db)
        except ClaimLost:
            return 'lost'
        except ChatConflict:
            return self._record_failure(row['id'], token, 'receipt_conflict')
        except Exception:
            retry_at = int(self.clock()) + RETRY_SECONDS * 2 ** (attempt - 1) if attempt < MAX_ATTEMPTS else None
            return self._record_failure(row['id'], token, 'processing_error', retry_at=retry_at)
        return 'completed'

    def _voice_text(self, media_id: str) -> str:
        if self.transcribe_audio is None:
            return ''
        try:
            text = self.transcribe_audio(media_id).strip()
        except AudioUnavailable:
            return ''
        return text if len(text) <= MAX_VOICE_TEXT else ''

    def _matches_proposal(
        self, db: DatabaseConnection, row: InboxRow, proposal: str, reply_to: str | None, button_id: str | None,
    ) -> bool:
        if button_id is not None:
            # The signed callback returns an opaque ID from the dispatched button.
            # It can arrive before the separate send acknowledgment is stored.
            return db.execute("""
                SELECT 1 FROM whatsapp_outbox
                WHERE phone_number_id = ? AND session_id = ? AND request_id = ? AND confirmation_button_id = ?
            """, (self.phone_number_id, row['session_id'], proposal, button_id)).fetchone() is not None
        if reply_to is not None:
            evidence = """delivery.meta_message_id = ?
                AND delivery.delivery_state IN ('accepted', 'sent', 'delivered', 'read')"""
            reference = reply_to
        elif row['provider_sent_at'] is not None:
            # Equal timestamps cannot establish order at Meta's one-second precision.
            evidence = "delivery.provider_at < ? AND delivery.delivery_state IN ('delivered', 'read')"
            reference = row['provider_sent_at']
        else:
            return False
        return db.execute(f"""
            SELECT 1 FROM whatsapp_outbox AS reply JOIN whatsapp_delivery_attempts AS delivery
              ON delivery.outbox_id = reply.id
            WHERE reply.phone_number_id = ? AND delivery.phone_number_id = reply.phone_number_id
              AND reply.session_id = ? AND reply.request_id = ? AND {evidence}
            LIMIT 1
        """, (self.phone_number_id, row['session_id'], proposal, reference)).fetchone() is not None

    def _record_failure(
        self, row_id: int, token: str, reason: str, *, retry_at: int | None = None,
    ) -> InboundOutcome:
        with self.store.connect(write=True) as db:
            changed = self._fail(db, row_id, token, reason, retry_at=retry_at)
        if not changed:
            return 'lost'
        return 'retry' if retry_at is not None else 'failed'

    def _fail(
        self, db: DatabaseConnection, row_id: int, token: str, reason: str, *, retry_at: int | None,
    ) -> bool:
        now = int(self.clock())
        return db.execute("""
            UPDATE whatsapp_inbox SET status = ?, ready_at = ?, updated_at = ?, failure_reason = ?,
                                      worker_slot = NULL, claim_token = NULL
            WHERE id = ? AND status = 'processing' AND claim_token = ?
        """, ('pending' if retry_at is not None else 'failed', retry_at if retry_at is not None else now,
              now, reason, row_id, token)).rowcount == 1
