import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier, Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agent import Agent
from app.booking import BookingStore
from app.conversation import ConversationStore
from app.main import create_app
from app.telemetry import Telemetry, whatsapp_inbound_health
from app.whatsapp_http import create_whatsapp_rehearsal_app
from app.whatsapp_inbox import MAX_ATTEMPTS, RETRY_SECONDS, InboxQueueStats
from app.whatsapp_outbox import WhatsAppOutbox
from app.whatsapp_sender import MetaWhatsAppSender
from app.whatsapp_webhook import WhatsAppWebhook
from test_whatsapp_webhook import (
    acknowledge_proposal,
    APP_SECRET,
    IDENTITY_KEY,
    PHONE_NUMBER_ID,
    VERIFY_TOKEN,
    encode,
    notification,
    signed,
    text_message,
)


def open_channel(**database):
    store = BookingStore(**database)
    return WhatsAppWebhook(
        ConversationStore(store, Agent(store, 'demo')), app_secret=APP_SECRET,
        verify_token=VERIFY_TOKEN, phone_number_id=PHONE_NUMBER_ID, identity_key=IDENTITY_KEY,
    )


@pytest.fixture(params=['sqlite', 'postgres'])
def channel(request, tmp_path, monkeypatch):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.now', lambda: datetime(2030, 6, 3, 8))
    if request.param == 'sqlite':
        config = {'path': tmp_path / 'inbox.db'}
    else:
        _, schema, dsn = request.getfixturevalue('postgres_runtime')
        config = {'postgres_dsn': dsn, 'postgres_schema': schema}

    def start():
        return open_channel(**config)

    return start


def accept(webhook, message_id, message, sender='BR.inbound-a', **metadata):
    body = encode(notification(text_message(message_id, message, user_id=sender, **metadata)))
    return webhook.receive(body, signed(body))


def inbox_rows(webhook):
    with webhook.inbox.store.connect() as db:
        return [dict(row) for row in db.execute('SELECT * FROM whatsapp_inbox ORDER BY id')]


def turn_counts(webhook):
    with webhook.inbox.store.connect() as db:
        return tuple(db.execute(f'SELECT COUNT(*) AS total FROM {table}').fetchone()['total']
                     for table in ('appointments', 'chat_receipts', 'whatsapp_outbox'))


def test_interactive_confirmation_tracks_current_proposal_and_replays_safely(channel):
    webhook = channel()
    store = webhook.inbox.store
    outbound = []

    def meta(request):
        outbound.append(json.loads(request.content))
        return httpx.Response(200, json={'messages': [{'id': f'wamid.out-{len(outbound)}'}]})

    with httpx.Client(transport=httpx.MockTransport(meta)) as client:
        sender = MetaWhatsAppSender(client, api_version='v27.0', phone_number_id=PHONE_NUMBER_ID,
                                    access_token='synthetic-test-token')

        def drain():
            assert webhook.inbox.process_one() == 'completed'
            assert webhook.outbox.dispatch_one(sender.send) == 'accepted'
            return outbound[-1]

        def proposal(message_id, text):
            assert accept(webhook, message_id, text, sender='BR.button-user', phone='15550100001').accepted == 1
            payload = drain()
            assert payload['type'] == 'interactive'
            interactive = payload['interactive']
            assert interactive['type'] == 'button'
            assert 'Responda “sim”' in interactive['body']['text']
            button, = interactive['action']['buttons']
            assert button['type'] == 'reply' and button['reply']['title'] == 'Confirmar'
            return button['reply']['id']

        def tap(message_id, button_id, *, customer='BR.button-user', shop=PHONE_NUMBER_ID):
            body = encode(notification({
                'type': 'interactive', 'id': message_id, 'from_user_id': customer, 'from': '15550100001',
                'interactive': {'type': 'button_reply', 'button_reply': {'id': button_id, 'title': 'ignored'}},
            }, phone_number_id=shop))
            return webhook.receive(body, signed(body))

        old = proposal('wamid.first', 'Quero corte amanhã às 10h com Pedro')
        current = proposal('wamid.corrected', '11h com Pedro')
        assert old != current and store.list() == []
        assert tap('wamid.wrong-shop', current, shop='123456789012346').accepted == 0
        assert tap('wamid.other-button', 'another-feature').accepted == 0
        for message_id, button_id, customer in (
            ('wamid.stale', old, 'BR.button-user'),
            ('wamid.wrong-sender', current, 'BR.other-user'),
            ('wamid.unknown', 'confirm:' + '0' * 32, 'BR.button-user'),
        ):
            assert tap(message_id, button_id, customer=customer).accepted == 1
            assert drain()['type'] == 'text'
            assert store.list() == []

        webhook = channel()
        assert tap('wamid.current', current).accepted == 1
        assert drain()['type'] == 'text'
        booking, = store.list()
        assert booking['start_at'] == '2030-06-04T11:00:00'
        counts = turn_counts(webhook)
        assert tap('wamid.current', current).duplicates == 1
        assert webhook.inbox.process_one() == 'empty'
        assert webhook.outbox.dispatch_one(sender.send) == 'empty'
        assert turn_counts(webhook) == counts
        assert tap('wamid.another-tap', current).accepted == 1
        assert 'não está mais disponível' in drain()['text']['body']
        assert store.list() == [booking]

        move = proposal('wamid.move', f"Reagendar #{booking['id']} para quarta às 11h com Lucas")
        assert tap('wamid.move-confirm', move).accepted == 1
        drain()
        moved, = store.list()
        assert (moved['id'], moved['start_at'], moved['professional']) == (
            booking['id'], '2030-06-05T11:00:00', 'Lucas',
        )

        cancel = proposal('wamid.cancel', f"Cancelar #{moved['id']}")
        assert tap('wamid.cancel-confirm', cancel).accepted == 1
        drain()
        cancelled, = store.list()
        assert cancelled['id'] == moved['id'] and cancelled['status'] == 'cancelled'


def test_operator_takeover_retires_automation_and_resumes_fresh_bookings(
    channel, local_client, request, monkeypatch,
):
    webhook = channel()
    store = webhook.inbox.store
    database = {}
    if store.path is None:
        _, schema, dsn = request.getfixturevalue('postgres_runtime')
        database = {'postgres_dsn': dsn, 'postgres_schema': schema}
    token = 'synthetic-operator-takeover-admin-token'
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', token)
    monkeypatch.setenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', PHONE_NUMBER_ID)
    headers = {'Authorization': f'Bearer {token}'}
    assert accept(webhook, 'wamid.old', 'Quero corte amanhã às 10h com Pedro').accepted == 1
    assert webhook.inbox.process_one() == 'completed'
    old = acknowledge_proposal(webhook)
    assert accept(webhook, 'wamid.handoff', 'Quero falar com um atendente').accepted == 1
    assert webhook.inbox.process_one() == 'completed'

    with local_client(create_app(store.path, 'demo', **database)) as dashboard:
        ticket, = dashboard.get('/api/handoffs', headers=headers).json()['requests']
        assert ticket['automation_paused'] is False
        body = {'ticket_id': ticket['id']}
        takeover = '/api/handoffs/takeover'
        resume = '/api/handoffs/resume'
        assert dashboard.post(takeover, json=body).status_code == 401
        assert dashboard.post(takeover, json=body, headers={
            **headers, 'Origin': 'https://example.org',
        }).status_code == 403
        assert dashboard.post(resume, json=body, headers=headers).status_code == 404

        sending, release_send = Event(), Event()

        def send(_):
            sending.set()
            assert release_send.wait(timeout=10)
            return 'wamid.handoff-ack'

        with ThreadPoolExecutor(max_workers=1) as threads:
            active = threads.submit(webhook.outbox.dispatch_one, send)
            try:
                assert sending.wait(timeout=5)
                assert dashboard.post(takeover, json=body, headers=headers).status_code == 409
            finally:
                release_send.set()
            assert active.result(timeout=5) == 'accepted'

        assert accept(webhook, 'wamid.unsent', 'Quero corte amanhã às 11h com Pedro').accepted == 1
        assert webhook.inbox.process_one() == 'completed'
        assert accept(webhook, 'wamid.in-flight', 'Quanto custa o corte?').accepted == 1
        assert accept(webhook, 'wamid.queued', 'sim', reply_to=old).accepted == 1
        interpreting, release_turn = Event(), Event()
        agent = webhook.inbox.conversations.agent
        interpret = agent.interpret

        def interpret_in_flight(message):
            interpreting.set()
            assert release_turn.wait(timeout=10)
            return interpret(message)

        monkeypatch.setattr(agent, 'interpret', interpret_in_flight)
        with ThreadPoolExecutor(max_workers=1) as threads:
            active = threads.submit(webhook.inbox.process_one)
            try:
                assert interpreting.wait(timeout=5)
                assert dashboard.post(takeover, json=body, headers=headers).status_code == 204
                assert dashboard.post(takeover, json=body, headers=headers).status_code == 204
            finally:
                release_turn.set()
            assert active.result(timeout=5) == 'lost'

        webhook = channel()
        ticket, = dashboard.get('/api/handoffs', headers=headers).json()['requests']
        assert ticket['automation_paused'] is True
        assert dashboard.post('/api/handoffs/resolve', json=body, headers=headers).status_code == 404
        monkeypatch.setenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', '123456789012346')
        with local_client(create_app(store.path, 'demo', **database)) as other_shop:
            assert other_shop.get('/api/handoffs', headers=headers).json()['requests'] == []
            assert other_shop.post(takeover, json=body, headers=headers).status_code == 404
            assert other_shop.post(resume, json=body, headers=headers).status_code == 404

        counts = turn_counts(webhook)
        assert accept(webhook, 'wamid.paused', 'sim', reply_to=old).accepted == 1
        assert webhook.inbox.process_one() == 'empty'
        assert webhook.outbox.dispatch_one(lambda _: pytest.fail('Retired reply was sent')) == 'empty'
        assert turn_counts(webhook) == counts
        for row in inbox_rows(webhook)[-3:]:
            assert (row['status'], row['payload'], row['recipient'], row['claim_token']) == (
                'completed', None, None, None,
            )
        assert accept(webhook, 'wamid.other', 'Quanto custa o corte?', 'BR.inbound-b').accepted == 1
        assert webhook.inbox.process_one() == 'completed'
        acknowledge_proposal(webhook, 'wamid.other-reply')

        assert dashboard.post(resume, json=body, headers=headers).status_code == 204
        assert dashboard.post(resume, json=body, headers=headers).status_code == 204
        assert dashboard.get('/api/handoffs', headers=headers).json()['requests'] == []
        assert accept(webhook, 'wamid.paused', 'sim', reply_to=old).duplicates == 1
        assert accept(webhook, 'wamid.fresh', 'Quero corte amanhã às 11h com Pedro').accepted == 1
        assert webhook.inbox.process_one() == 'completed'
        fresh = acknowledge_proposal(webhook, 'wamid.fresh-reply')
        assert accept(webhook, 'wamid.stale', 'sim', reply_to=old).accepted == 1
        assert webhook.inbox.process_one() == 'completed'
        assert store.list() == []
        assert accept(webhook, 'wamid.fresh-confirm', 'sim', reply_to=fresh).accepted == 1
        assert webhook.inbox.process_one() == 'completed'
        booking, = store.list()
        assert booking['start_at'] == '2030-06-04T11:00:00'
        counts = turn_counts(webhook)
        assert accept(webhook, 'wamid.fresh-confirm', 'sim', reply_to=fresh).duplicates == 1
        assert webhook.inbox.process_one() == 'empty'
        assert turn_counts(webhook) == counts


def test_concurrent_duplicates_create_one_job(channel):
    webhook = channel()
    arrival = Barrier(4, timeout=5)

    def deliver():
        arrival.wait()
        return accept(webhook, 'wamid.concurrent', 'Quanto custa o corte?')

    with ThreadPoolExecutor(max_workers=4) as threads:
        jobs = [threads.submit(deliver) for _ in range(4)]
        receipts = [job.result() for job in jobs]
    assert sorted((receipt.accepted, receipt.duplicates) for receipt in receipts) == [
        (0, 1), (0, 1), (0, 1), (1, 0),
    ]
    row, = inbox_rows(webhook)
    assert (row['phone_number_id'], row['message_id'], row['status']) == (
        PHONE_NUMBER_ID, 'wamid.concurrent', 'pending',
    )
    assert turn_counts(webhook) == (0, 0, 0)
    assert webhook.inbox.process_one() == 'completed'
    row, = inbox_rows(webhook)
    assert row['payload'] is None and row['recipient'] is None
    assert turn_counts(webhook) == (0, 1, 1)


def test_two_workers_protect_claim_and_order_while_other_conversation_progresses(channel, monkeypatch):
    webhook, competing_worker = channel(), channel()
    proposal = 'Quero corte amanhã às 10h com Pedro'
    accept(webhook, 'wamid.first', proposal)
    accept(webhook, 'wamid.second', 'sim')
    accept(webhook, 'wamid.other', 'Quanto custa o corte?', 'BR.inbound-b')
    entered, release = Event(), Event()
    agent = webhook.inbox.conversations.agent
    interpret = agent.interpret

    def blocked(message):
        assert message == proposal
        entered.set()
        assert release.wait(timeout=10)
        return interpret(message)

    monkeypatch.setattr(agent, 'interpret', blocked)
    with ThreadPoolExecutor(max_workers=1) as threads:
        first = threads.submit(webhook.inbox.process_one, 0)
        try:
            assert entered.wait(timeout=5)
            assert competing_worker.inbox.process_one(0) == 'empty'
            assert competing_worker.inbox.process_one(1) == 'completed'
            assert competing_worker.inbox.process_one(1) == 'empty'
            assert [row['status'] for row in inbox_rows(webhook)] == ['processing', 'pending', 'completed']
            assert turn_counts(webhook) == (0, 1, 1)
        finally:
            release.set()
        assert first.result(timeout=5) == 'completed'
    assert competing_worker.inbox.process_one(1) == 'completed'
    assert turn_counts(webhook) == (0, 3, 3)
    assert webhook.outbox.dispatch_one(lambda _: 'wamid.other-conversation-reply') == 'accepted'
    proposal_id = acknowledge_proposal(webhook)
    accept(webhook, 'wamid.fresh-confirmation', 'sim', reply_to=proposal_id)
    assert competing_worker.inbox.process_one(1) == 'completed'
    assert turn_counts(webhook) == (1, 4, 4)


class Interrupted(BaseException):
    """Simulate the worker exiting without running its error handler."""


@pytest.mark.parametrize('commit_before_exit', [False, True])
def test_worker_restart_recovers_without_repeating_booking_or_reply(channel, monkeypatch, commit_before_exit):
    webhook = channel()
    accept(webhook, 'wamid.propose', 'Quero corte amanhã às 10h com Pedro')
    assert webhook.inbox.process_one() == 'completed'
    accept(webhook, 'wamid.confirm', 'sim', reply_to=acknowledge_proposal(webhook))
    conversations = webhook.inbox.conversations
    process_turn = conversations.process_turn

    def exit_during_turn(*args, persist_reply, **kwargs):
        if commit_before_exit:
            process_turn(*args, persist_reply=persist_reply, **kwargs)
        else:
            def exit_after_writes(db, text, is_proposal):
                persist_reply(db, text, is_proposal)
                raise Interrupted

            process_turn(*args, persist_reply=exit_after_writes, **kwargs)
        raise Interrupted

    monkeypatch.setattr(conversations, 'process_turn', exit_during_turn)
    with pytest.raises(Interrupted):
        webhook.inbox.process_one()
    assert turn_counts(webhook) == ((1, 2, 2) if commit_before_exit else (0, 1, 1))
    assert inbox_rows(webhook)[-1]['status'] == ('completed' if commit_before_exit else 'processing')
    restarted = channel()
    assert accept(restarted, 'wamid.confirm', 'sim').duplicates == 1
    assert restarted.inbox.process_one() == ('empty' if commit_before_exit else 'completed')
    assert restarted.inbox.process_one(1) == 'empty'
    assert turn_counts(restarted) == (1, 2, 2)
    assert inbox_rows(restarted)[-1]['attempts'] == (1 if commit_before_exit else 2)


def test_postgres_superseded_attempt_cannot_commit_after_lock_session_dies(postgres_runtime, monkeypatch):
    connect, schema, runtime = postgres_runtime
    for module in ('app.agent', 'app.booking'):
        monkeypatch.setattr(f'{module}.now', lambda: datetime(2030, 6, 3, 8))

    stale = open_channel(postgres_dsn=runtime, postgres_schema=schema)
    replacement = open_channel(postgres_dsn=runtime, postgres_schema=schema)
    accept(stale, 'wamid.lock-proposal', 'Quero corte amanhã às 10h com Pedro')
    assert stale.inbox.process_one() == 'completed'
    accept(stale, 'wamid.lock-confirm', 'sim', reply_to=acknowledge_proposal(stale))
    old_entered, old_release = Event(), Event()
    new_entered, new_release = Event(), Event()

    def block_inference(webhook, entered, release):
        agent = webhook.inbox.conversations.agent
        interpret = agent.interpret

        def blocked(message):
            entered.set()
            assert release.wait(timeout=15)
            return interpret(message)

        monkeypatch.setattr(agent, 'interpret', blocked)

    block_inference(stale, old_entered, old_release)
    block_inference(replacement, new_entered, new_release)
    with ThreadPoolExecutor(max_workers=2) as threads:
        old = threads.submit(stale.inbox.process_one)
        try:
            assert old_entered.wait(timeout=5)
            old_claim = inbox_rows(stale)[-1]['claim_token']
            # This query selects only the advisory lock for our disposable schema and slot.
            with connect() as db:
                pid, = db.execute("""
                    SELECT pid FROM pg_catalog.pg_locks
                    WHERE locktype = 'advisory' AND granted AND objsubid = 2 AND objid = 0
                      AND database = (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
                      AND classid::bigint = (pg_catalog.hashtext(%s)::bigint & 4294967295)
                """, (f'atendeflow:whatsapp-inbox:{schema}',)).fetchone()
                assert db.execute('SELECT pg_catalog.pg_terminate_backend(%s, 5000)', (pid,)).fetchone() == (True,)
            new = threads.submit(replacement.inbox.process_one)
            assert new_entered.wait(timeout=5)
            assert inbox_rows(stale)[-1]['claim_token'] != old_claim
            old_release.set()
            assert old.result(timeout=5) == 'lost'
            assert turn_counts(stale) == (0, 1, 1)
        finally:
            old_release.set()
            new_release.set()
        assert new.result(timeout=5) == 'completed'
    assert accept(stale, 'wamid.lock-confirm', 'sim').duplicates == 1
    assert stale.inbox.process_one(1) == 'empty'
    assert turn_counts(stale) == (1, 2, 2)


def test_postgres_inbox_insert_failure_returns_503(postgres_runtime, caplog):
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    from app.postgres_roles import refresh_runtime_grants

    connect, schema, runtime = postgres_runtime
    role = conninfo_to_dict(runtime)['user']
    webhook = open_channel(postgres_dsn=runtime, postgres_schema=schema)
    app = create_whatsapp_rehearsal_app(webhook, lambda _: None)
    client = TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
    message_id, message, sender = 'wamid.denied-insert', 'Quanto custa o corte?', 'BR.insert-failure-test'
    body = encode(notification(text_message(message_id, message, user_id=sender)))
    signature = signed(body)
    headers = {'X-Hub-Signature-256': signature}

    with connect() as db:
        db.execute(sql.SQL('REVOKE INSERT ON {} FROM {}').format(
            sql.Identifier(schema, 'whatsapp_inbox'), sql.Identifier(role),
        ))
    assert client.post('/webhooks/whatsapp', content=body, headers=headers).status_code == 503
    assert inbox_rows(webhook) == []
    with connect() as db:
        refresh_runtime_grants(db, role=role, schema=schema)
    assert client.post('/webhooks/whatsapp', content=body, headers=headers).status_code == 200
    row, = inbox_rows(webhook)
    assert row['message_id'] == message_id and row['status'] == 'pending'
    assert turn_counts(webhook) == (0, 0, 0)
    for private_value in (message_id, message, sender, signature):
        assert private_value not in caplog.text


def test_transient_retry_exhaustion_blocks_only_failed_conversation(channel, monkeypatch, caplog):
    webhook = channel()
    clock = [1000]
    webhook.inbox.clock = lambda: clock[0]
    webhook.outbox.clock = lambda: clock[0]
    accept(webhook, 'wamid.prior', 'Quero corte amanhã às 10h com Pedro')
    assert webhook.inbox.process_one() == 'completed'
    accept(webhook, 'wamid.failing', 'sim', reply_to=acknowledge_proposal(webhook))
    clock[0] += 3
    accept(webhook, 'wamid.followup', 'Meus agendamentos')
    enqueue = WhatsAppOutbox.enqueue

    def unavailable(db, text, **kwargs):
        enqueue(db, text, **kwargs)
        if 'Agendamento confirmado' in text:
            # The outbox uniqueness violation must roll back the entire confirmation.
            enqueue(db, text, **kwargs)

    monkeypatch.setattr(WhatsAppOutbox, 'enqueue', staticmethod(unavailable))
    for attempt in range(MAX_ATTEMPTS - 1):
        assert webhook.inbox.process_one() == 'retry'
        assert webhook.inbox.process_one(1) == 'empty'
        assert turn_counts(webhook) == (0, 1, 1)
        clock[0] += RETRY_SECONDS * 2 ** attempt
    assert webhook.inbox.process_one() == 'failed'
    accept(webhook, 'wamid.unrelated', 'Quanto custa o corte?', 'BR.inbound-b')
    assert webhook.inbox.process_one() == 'completed'
    assert webhook.inbox.process_one() == 'empty'
    _, failed, waiting, _ = inbox_rows(webhook)
    assert (failed['attempts'], failed['status'], failed['failure_reason'], failed['payload']) == (
        MAX_ATTEMPTS, 'failed', 'processing_error', '["sim", "wamid.mock-proposal"]',
    )
    assert waiting['status'] == 'pending'
    stats = webhook.inbox.queue_stats()
    assert stats == InboxQueueStats(
        depth=2, oldest_seconds=clock[0] - 1000, failed=1, pending=1,
        oldest_pending_seconds=clock[0] - 1003, blocked_conversations=1,
    )
    telemetry = Telemetry()
    with caplog.at_level('INFO', logger='barber_ai.telemetry'):
        whatsapp_inbound_health(telemetry, poll_age=0, queue=stats)
    report = telemetry.render()
    assert 'barber_whatsapp_inbound_pending_depth 1' in report
    assert f'barber_whatsapp_inbound_oldest_pending_seconds {clock[0] - 1003}' in report
    assert 'barber_whatsapp_inbound_blocked_conversations 1' in report
    assert '"blocked_conversations":1' in caplog.text
    for private_value in (failed['message_id'], failed['session_id'], failed['recipient'], waiting['payload']):
        assert private_value not in report and private_value not in caplog.text

    # Use the private operator recovery procedure after fixing the failure.
    monkeypatch.setattr(WhatsAppOutbox, 'enqueue', staticmethod(enqueue))
    with webhook.inbox.store.connect(write=True) as db:
        requeue = """
            UPDATE whatsapp_inbox SET status = 'pending', attempts = 0, ready_at = 0,
                updated_at = ?, failure_reason = NULL
            WHERE id = ? AND phone_number_id = ? AND status = 'failed'
        """
        assert db.execute(requeue, (clock[0], failed['id'], '999')).rowcount == 0
        assert db.execute(requeue, (clock[0], failed['id'], PHONE_NUMBER_ID)).rowcount == 1
        assert db.execute(requeue, (clock[0], failed['id'], PHONE_NUMBER_ID)).rowcount == 0
    assert webhook.inbox.process_one() == 'completed'
    _, recovered, still_waiting, _ = inbox_rows(webhook)
    for identity_field in ('id', 'message_id', 'session_id', 'request_id', 'created_at'):
        assert recovered[identity_field] == failed[identity_field]
    assert still_waiting['status'] == 'pending'
    assert turn_counts(webhook) == (1, 3, 3)
    assert accept(webhook, 'wamid.failing', 'sim').duplicates == 1
    assert webhook.inbox.process_one() == 'completed'
    assert webhook.inbox.process_one() == 'empty'
    assert turn_counts(webhook) == (1, 4, 4)


def test_upgrade_replay_finishes_inbox_job_without_creating_an_outbound_reply(channel):
    webhook = channel()
    accept(webhook, 'wamid.legacy', 'Quanto custa o corte?')
    pending, = inbox_rows(webhook)
    webhook.inbox.conversations.process_turn(pending['session_id'], pending['payload'], pending['request_id'])
    assert webhook.inbox.process_one() == 'completed'
    assert turn_counts(webhook) == (0, 1, 0)
    assert inbox_rows(webhook)[0]['status'] == 'completed'
