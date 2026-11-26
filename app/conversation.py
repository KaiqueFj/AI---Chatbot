import hashlib
import json
from contextlib import contextmanager
from sqlite3 import Connection
from threading import Lock
from typing import Iterator

from .agent import Agent
from .booking import BookingStore


class ChatConflict(ValueError):
    pass


class ConversationStore:
    def __init__(self, store: BookingStore, agent: Agent):
        self.store = store
        self.agent = agent
        self.sessions: dict[str, tuple[Lock, int]] = {}
        self.sessions_lock = Lock()
        with store.connect(write=True) as db:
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
        message = message.strip()
        message_hash = hashlib.sha256(message.encode()).hexdigest() if request_id else None
        with self.hold_session(session_id):
            if request_id is not None:
                with self.store.connect() as db:
                    cached = self.receipt(db, session_id, request_id, message_hash)
                if cached is not None:
                    return cached

            try:
                parsed = self.agent.interpret(message)
            except Exception:
                with self.store.connect(write=True) as db:
                    cached = self.receipt(db, session_id, request_id, message_hash)
                    if cached is not None:
                        return cached
                    prior = self.load(db, session_id)
                    state = prior.copy()
                    self.agent.disarm(state)
                    if state != prior:
                        self.save(db, session_id, state)
                raise

            # Inference has completed. Commit the action, draft and receipt together.
            with self.store.connect(write=True) as db:
                cached = self.receipt(db, session_id, request_id, message_hash)
                if cached is not None:
                    return cached
                prior = self.load(db, session_id)
                state = prior.copy()
                reply = self.agent.apply(session_id, parsed, state, db=db)
                if state != prior:
                    self.save(db, session_id, state)
                if request_id is not None:
                    db.execute(
                        'INSERT INTO chat_receipts(session_id, request_id, message_hash, reply) VALUES (?, ?, ?, ?)',
                        (session_id, request_id, message_hash, reply),
                    )
                return reply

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
    def load(db: Connection, session_id: str) -> dict[str, str | int | bool]:
        row = db.execute('SELECT state FROM chat_drafts WHERE session_id=?', (session_id,)).fetchone()
        return json.loads(row['state']) if row is not None else {}

    @staticmethod
    def save(db: Connection, session_id: str, state: dict[str, str | int | bool]) -> None:
        if state:
            db.execute(
                'INSERT INTO chat_drafts(session_id, state) VALUES (?, ?) '
                'ON CONFLICT(session_id) DO UPDATE SET state=excluded.state',
                (session_id, json.dumps(state)),
            )
        else:
            db.execute('DELETE FROM chat_drafts WHERE session_id=?', (session_id,))
