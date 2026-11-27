import hashlib
import json
from contextlib import contextmanager
from sqlite3 import Connection
from threading import Lock
from time import perf_counter
from typing import Iterator

from .agent import Agent
from .booking import BookingStore
from .handoff import HandoffStore
from .history import ConversationHistory
from .telemetry import booking_transaction, bypass, conversation_event, state_transition, turn_result


DraftState = dict[str, str | int | bool | list[dict[str, str]]]


class ChatConflict(ValueError):
    pass


class ConversationStore:
    def __init__(self, store: BookingStore, agent: Agent, *, history_enabled: bool = False):
        self.history_enabled = history_enabled
        self.store = store
        self.agent = agent
        self.handoffs = HandoffStore(store)
        self.sessions: dict[str, tuple[Lock, int]] = {}
        self.sessions_lock = Lock()
        with store.connect(write=True) as db:
            ConversationHistory.initialize(db)
            db.execute("""
                CREATE TABLE IF NOT EXISTS chat_drafts (
                    session_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS chat_receipts (
                    session_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    message_hash TEXT NOT NULL,
                    reply TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (session_id, request_id)
                )
            """)

    def history(self, session_id: str) -> list[dict[str, str]]:
        if not self.history_enabled:
            return []
        with self.store.connect() as db:
            return ConversationHistory.read(db, session_id)

    @contextmanager
    def hold_session(self, session_id: str) -> Iterator[None]:
        with self.sessions_lock:
            entry = self.sessions.get(session_id)
            lock, count = entry if entry is not None else (Lock(), 0)
            self.sessions[session_id] = lock, count + 1
        try:
            with lock:
                yield
        finally:
            with self.sessions_lock:
                _, count = self.sessions[session_id]
                if count == 1:
                    del self.sessions[session_id]
                else:
                    self.sessions[session_id] = lock, count - 1

    def reply(self, session_id: str, message: str, request_id: str | None) -> str:
        started = perf_counter()
        outcome = 'storage_error'
        message = message.strip()
        message_hash = hashlib.sha256(message.encode()).hexdigest() if request_id else None
        try:
            with self.hold_session(session_id):
                if request_id is not None:
                    with self.store.connect() as db:
                        cached = self.receipt(db, session_id, request_id, message_hash)
                    if cached is not None:
                        outcome = 'replay'
                        return self.replay(cached)

                try:
                    parsed = self.agent.interpret(message)
                except Exception:
                    with self.store.connect(write=True) as db:
                        cached = self.receipt(db, session_id, request_id, message_hash)
                        if cached is not None:
                            outcome = 'replay'
                            return self.replay(cached)
                        prior = self.load(db, session_id)
                        state = prior.copy()
                        self.agent.disarm(state)
                        recovered = state != prior
                        if recovered:
                            self.save(db, session_id, state)
                    if recovered:
                        state_transition(self.stage(prior), self.stage(state))
                        conversation_event('recovery')
                    outcome = 'provider_error'
                    raise

                # Inference is finished. Publish booking outcomes when SQLite commits.
                with booking_transaction(), self.store.connect(write=True) as db:
                    cached = self.receipt(db, session_id, request_id, message_hash)
                    if cached is not None:
                        outcome = 'replay'
                        return self.replay(cached)
                    prior = self.load(db, session_id)
                    state = prior.copy()
                    if parsed['intent'] == 'handoff':
                        state.clear()
                        ticket_id = self.handoffs.request(db, session_id)
                        reply = f'Pedido #{ticket_id} registrado na fila local de atendimento.'
                    else:
                        reply = self.agent.apply(session_id, parsed, state, db=db)
                    if state != prior:
                        self.save(db, session_id, state)
                    if self.history_enabled:
                        ConversationHistory.record(db, session_id, message, reply)
                    if request_id is not None:
                        db.execute(
                            'INSERT INTO chat_receipts(session_id, request_id, message_hash, reply) VALUES (?, ?, ?, ?)',
                            (session_id, request_id, message_hash, reply),
                        )

                state_transition(self.stage(prior), self.stage(state))
                if prior and parsed.get('intent') == 'reset':
                    conversation_event('recovery')
                outcome = 'success'
                return reply
        except ChatConflict:
            outcome = 'conflict'
            raise
        finally:
            turn_result(outcome, perf_counter() - started)

    @staticmethod
    def replay(reply: str) -> str:
        bypass('replay')
        conversation_event('replay')
        return reply

    @staticmethod
    def stage(state: DraftState) -> str:
        if state.get('pending_cancel'):
            return 'pending_cancellation'
        if state.get('pending_book'):
            return 'pending_reschedule' if state.get('reschedule_id') is not None else 'pending_booking'
        return 'collecting' if state else 'empty'

    @staticmethod
    def receipt(
        db: Connection, session_id: str, request_id: str | None, message_hash: str | None,
    ) -> str | None:
        if request_id is None:
            return None
        row = db.execute(
            'SELECT message_hash, reply FROM chat_receipts WHERE session_id=? AND request_id=?',
            (session_id, request_id),
        ).fetchone()
        if row is None:
            return None
        if row['message_hash'] != message_hash:
            raise ChatConflict('Este identificador já foi usado para outra mensagem.')
        return row['reply']

    @staticmethod
    def load(db: Connection, session_id: str) -> DraftState:
        row = db.execute('SELECT state FROM chat_drafts WHERE session_id=?', (session_id,)).fetchone()
        return json.loads(row['state']) if row is not None else {}

    @staticmethod
    def save(db: Connection, session_id: str, state: DraftState) -> None:
        if state:
            db.execute(
                'INSERT INTO chat_drafts(session_id, state) VALUES (?, ?) '
                'ON CONFLICT(session_id) DO UPDATE SET state=excluded.state',
                (session_id, json.dumps(state)),
            )
        else:
            db.execute('DELETE FROM chat_drafts WHERE session_id=?', (session_id,))
