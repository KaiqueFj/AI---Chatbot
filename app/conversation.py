import hashlib
import json
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from time import perf_counter
from typing import Iterator

from .agent import Agent
from .booking import BookingStore
from .database import DatabaseConnection
from .handoff import HandoffStore
from .history import ConversationHistory
from .telemetry import booking_transaction, bypass, confirmation_result, conversation_event, state_transition, turn_result


DraftState = dict[str, str | int | bool | dict | list[dict[str, str]]]


class ChatConflict(ValueError):
    pass


@dataclass(frozen=True)
class ConversationReply:
    text: str
    replayed: bool = False


class ConversationStore:
    def __init__(self, store: BookingStore, agent: Agent, *, history_enabled: bool = False):
        self.history_enabled = history_enabled
        self.store = store
        self.agent = agent
        self.handoffs = HandoffStore(store)
        self.sessions: dict[str, tuple[Lock, int]] = {}
        self.sessions_lock = Lock()
        with store.connect(write=True) as db:
            ConversationHistory.expire(db)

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
        return self.process_turn(session_id, message, request_id).text

    def process_turn(
        self, session_id: str, message: str, request_id: str | None, *,
        persist_reply: Callable[[DatabaseConnection, str, bool], None] | None = None,
        guard_write: Callable[[DatabaseConnection], None] | None = None,
        confirmation_guard: Callable[[DatabaseConnection, str], bool] | None = None,
        interactive_confirmation: bool = False,
    ) -> ConversationReply:
        if (persist_reply is not None or confirmation_guard is not None) and request_id is None:
            raise ValueError('Persisting a delivery requires a request ID.')
        if interactive_confirmation and confirmation_guard is None:
            raise ValueError('Interactive confirmation requires a proposal guard.')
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

                planner_state: DraftState | None = None
                try:
                    if interactive_confirmation:
                        bypass('deterministic')
                        parsed = {'intent': 'confirm', 'move_confirmation': True}
                    else:
                        with self.store.connect() as db:
                            planner_state = self.load(db, session_id)
                            planner_history = (ConversationHistory.read(db, session_id)
                                               if self.history_enabled else [])
                        if self.agent.mode in {'ollama', 'openai'}:
                            parsed = self.agent.interpret(message, history=planner_history, state=planner_state)
                        elif planner_state.get('information_topic'):
                            parsed = self.agent.interpret(message, state=planner_state)
                        else:
                            parsed = self.agent.interpret(message)
                except Exception:
                    with self.store.connect(write=True) as db:
                        cached = self.receipt(db, session_id, request_id, message_hash)
                        if cached is not None:
                            outcome = 'replay'
                            return self.replay(cached)
                        if guard_write is not None:
                            guard_write(db)
                        prior = self.load(db, session_id)
                        # A failed turn cannot leave superseded terms or discard a newer draft.
                        state = {} if prior == planner_state else prior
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
                    if guard_write is not None:
                        guard_write(db)
                    prior = self.load(db, session_id)
                    state = prior.copy()
                    stale_plan = False
                    if (self.agent.mode in {'ollama', 'openai'} and planner_state is not None
                            and prior != planner_state):
                        # Cross-process state changed while inference was in flight: never execute its stale plan.
                        stale_plan = True
                        conversation_event('stale_plan')
                    if stale_plan:
                        reply = 'A conversa foi atualizada enquanto eu preparava a resposta. Pode repetir seu pedido?'
                    elif parsed['intent'] == 'handoff':
                        state.clear()
                        ticket_id = self.handoffs.request(db, session_id)
                        reply = f'Pedido #{ticket_id} registrado na fila local de atendimento.'
                    elif interactive_confirmation and (
                        not (state.get('pending_book') or state.get('pending_cancel'))
                        or not isinstance(state.get('proposal_request_id'), str)
                    ):
                        confirmation_result('no_proposal')
                        reply = 'Essa proposta não está mais disponível. Se quiser, peça uma nova.'
                    else:
                        reply = self._apply_turn(db, session_id, request_id, parsed, state, confirmation_guard)
                    if (request_id is not None and self.agent.whatsapp_format and parsed['intent'] != 'greeting'
                            and (greeting := self.agent.greeting) is not None
                            and db.execute('SELECT 1 FROM chat_receipts WHERE session_id=? LIMIT 1',
                                           (session_id,)).fetchone() is None):
                        reply = f'{greeting}\n\n{reply}'
                    if not stale_plan and state != prior:
                        self.save(db, session_id, state)
                    if self.history_enabled:
                        ConversationHistory.record(db, session_id, message, reply)
                    if request_id is not None:
                        db.execute(
                            'INSERT INTO chat_receipts(session_id, request_id, message_hash, reply) VALUES (?, ?, ?, ?)',
                            (session_id, request_id, message_hash, reply),
                        )
                    if persist_reply is not None:
                        is_proposal = not stale_plan and state.get('proposal_request_id') == request_id
                        persist_reply(db, reply, is_proposal)

                state_transition(self.stage(prior), self.stage(state))
                if prior and parsed.get('intent') == 'reset':
                    conversation_event('recovery')
                outcome = 'success'
                return ConversationReply(reply)
        except ChatConflict:
            outcome = 'conflict'
            raise
        finally:
            turn_result(outcome, perf_counter() - started)

    def _apply_turn(
        self, db: DatabaseConnection, session_id: str, request_id: str | None, parsed: dict, state: DraftState,
        confirmation_guard: Callable[[DatabaseConnection, str], bool] | None,
    ) -> str:
        pending = state.get('pending_book') or state.get('pending_cancel')
        if confirmation_guard is not None and parsed['intent'] == 'confirm' and pending:
            proposal = state.get('proposal_request_id')
            if not isinstance(proposal, str):
                self.agent.disarm(state)
                confirmation_result('rejected')
                return 'Peça uma nova proposta antes de confirmar.'
            if not parsed.get('move_confirmation') or not confirmation_guard(db, proposal):
                confirmation_result('rejected')
                return 'Para confirmar, use a opção Responder na proposta atual e escreva “sim”.'

        reply = self.agent.apply(session_id, parsed, state, db=db)
        if confirmation_guard is not None:
            if not (state.get('pending_book') or state.get('pending_cancel')):
                state.pop('proposal_request_id', None)
            elif parsed['intent'] != 'confirm' and request_id is not None:
                state['proposal_request_id'] = request_id
        return reply

    @staticmethod
    def replay(reply: str) -> ConversationReply:
        bypass('replay')
        conversation_event('replay')
        return ConversationReply(reply, replayed=True)

    @staticmethod
    def stage(state: DraftState) -> str:
        if state.get('pending_cancel'):
            return 'pending_cancellation'
        if state.get('pending_book'):
            return 'pending_reschedule' if state.get('reschedule_id') is not None else 'pending_booking'
        return 'collecting' if state.keys() - {'information_service'} else 'empty'

    @staticmethod
    def receipt(
        db: DatabaseConnection, session_id: str, request_id: str | None, message_hash: str | None,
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
    def load(db: DatabaseConnection, session_id: str) -> DraftState:
        row = db.execute('SELECT state FROM chat_drafts WHERE session_id=?', (session_id,)).fetchone()
        if row is None:
            return {}
        state = row['state']
        return json.loads(state) if isinstance(state, str) else state

    @staticmethod
    def save(db: DatabaseConnection, session_id: str, state: DraftState) -> None:
        if state:
            db.execute(
                'INSERT INTO chat_drafts(session_id, state) VALUES (?, ?) '
                'ON CONFLICT(session_id) DO UPDATE SET state=excluded.state',
                (session_id, json.dumps(state)),
            )
        else:
            db.execute('DELETE FROM chat_drafts WHERE session_id=?', (session_id,))
