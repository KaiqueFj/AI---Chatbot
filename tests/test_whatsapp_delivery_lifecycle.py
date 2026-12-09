from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient

from app.main import create_app
from app.whatsapp_http import create_whatsapp_rehearsal_app
from app.whatsapp_operations import WhatsAppOperations
from app.whatsapp_outbox import (
    MAX_DELIVERY_ATTEMPTS,
    SERVICE_WINDOW_SECONDS,
    PermanentDeliveryError,
    RetryableDeliveryError,
    WhatsAppOutbox,
)
from test_whatsapp_inbox import accept, channel, inbox_rows, turn_counts
from test_whatsapp_webhook import PHONE_NUMBER_ID, acknowledge_proposal, encode, notification, signed, text_message


ADMIN = 'synthetic-delivery-operator-token'
ADMIN_HEADERS = {'Authorization': f'Bearer {ADMIN}'}
OPERATIONS = '/api/admin/whatsapp'


def local_client(app, host='127.0.0.1'):
    return TestClient(app, base_url='http://127.0.0.1', client=(host, 50000))


def queue(webhook, message_id, message='Quanto custa o corte?', sender='BR.lifecycle'):
    assert accept(webhook, message_id, message, sender).accepted == 1
    assert webhook.inbox.process_one() == 'completed'


def outbound(webhook):
    with webhook.outbox.store.connect() as db:
        return [dict(row) for row in db.execute('SELECT * FROM whatsapp_outbox ORDER BY id')]


def status_body(meta_id, state, timestamp, *, phone=PHONE_NUMBER_ID, token=None):
    event = {'id': meta_id, 'status': state, 'timestamp': str(timestamp), 'recipient_id': '555000000001'}
    if token is not None:
        event['biz_opaque_callback_data'] = token
    payload = notification(phone_number_id=phone)
    payload['entry'][0]['changes'][0]['value']['statuses'] = [event]
    return encode(payload)


def post_status(client, meta_id, state, timestamp, *, valid=True, **kwargs):
    body = status_body(meta_id, state, timestamp, **kwargs)
    signature = signed(body) if valid else 'sha256=' + '0' * 64
    return client.post('/webhooks/whatsapp', content=body, headers={'X-Hub-Signature-256': signature})


def dashboard(webhook, monkeypatch, request):
    monkeypatch.setenv('BARBER_ADMIN_TOKEN', ADMIN)
    monkeypatch.setenv('BARBER_WHATSAPP_PHONE_NUMBER_ID', PHONE_NUMBER_ID)
    store = webhook.outbox.store
    if store.path is not None:
        config = {'db_path': store.path}
    else:
        _, schema, dsn = request.getfixturevalue('postgres_runtime')
        config = {'postgres_dsn': dsn, 'postgres_schema': schema}
    return create_app(mode='demo', **config)


def test_signed_statuses_correlate_and_ignore_stale_evidence(channel, caplog):
    webhook = channel()
    queue(webhook, 'wamid.probe-first')
    queue(webhook, 'wamid.probe-second')
    tokens = []

    def send(delivery):
        tokens.append(delivery.callback_token)
        return f'wamid.meta-{len(tokens)}'

    assert webhook.outbox.dispatch_one(send) == 'accepted'
    assert webhook.outbox.dispatch_one(send) == 'accepted'
    app = create_whatsapp_rehearsal_app(webhook, send)
    with local_client(app) as client:
        assert post_status(client, 'wamid.meta-1', 'read', 210, valid=False).status_code == 403
        assert post_status(client, 'wamid.meta-1', 'read', 210, phone='987654321', token=tokens[0]).status_code == 200
        assert post_status(client, 'wamid.meta-1', 'read', 210, token=tokens[1]).status_code == 200
        assert post_status(client, 'wamid.unknown', 'read', 210).status_code == 200
        assert [row['delivery_state'] for row in outbound(webhook)] == ['accepted', 'accepted']
        assert post_status(client, 'wamid.meta-1', 'sent', 200).status_code == 200
        assert post_status(client, 'wamid.meta-1', 'sent', 205).status_code == 200
        assert post_status(client, 'wamid.meta-1', 'failed', 202).status_code == 200
        assert [row['delivery_state'] for row in outbound(webhook)] == ['sent', 'accepted']
        assert post_status(client, 'wamid.meta-1', 'read', 210, token=tokens[0]).status_code == 200
        assert post_status(client, 'wamid.meta-1', 'read', 210).status_code == 200
        assert post_status(client, 'wamid.meta-1', 'delivered', 204).status_code == 200
        assert post_status(client, 'wamid.meta-1', 'failed', 220).status_code == 200
        assert post_status(client, 'wamid.meta-2', 'failed', 220).status_code == 200
    first, second = outbound(webhook)
    assert first['delivery_state'] == 'read' and first['failure_reason'] is None
    assert second['delivery_state'] == 'failed' and second['failure_reason'] == 'meta_delivery_failed'
    assert all(row['reply'] == row['recipient'] == '' for row in (first, second))
    metrics = app.state.telemetry.render()
    assert 'barber_whatsapp_deliveries_total{outcome="sent"} 1' in metrics
    assert 'barber_whatsapp_deliveries_total{outcome="read"} 1' in metrics
    assert 'barber_whatsapp_deliveries_total{outcome="failed"} 1' in metrics
    for private in ('wamid.meta-1', tokens[0], '555000000001'):
        assert private not in metrics and private not in caplog.text


def test_early_callback_survives_lost_api_response(channel):
    webhook = channel()
    queue(webhook, 'wamid.ambiguous')
    client = local_client(create_whatsapp_rehearsal_app(webhook, lambda _: 'wamid.unused'))

    def send(delivery):
        # The HTTP request is handled while the sender has no response.
        response = post_status(client, 'wamid.early', 'delivered', 221, token=delivery.callback_token)
        assert response.status_code == 200
        raise RetryableDeliveryError('Synthetic response loss')

    assert webhook.outbox.dispatch_one(send) == 'superseded'
    assert webhook.outbox.dispatch_one(send) == 'empty'
    row, = outbound(webhook)
    assert row['delivery_state'] == 'delivered' and row['attempts'] == 1


def test_later_delivery_id_cannot_bind_to_another_reply(channel):
    webhook = channel()
    queue(webhook, 'wamid.good-binding')
    queue(webhook, 'wamid.conflicting-binding')
    assert webhook.outbox.dispatch_one(lambda _: 'wamid.known') == 'accepted'
    assert webhook.outbox.dispatch_one(lambda _: 'wamid.known') == 'held'
    assert webhook.outbox.dispatch_one(lambda _: 'wamid.unused') == 'empty'
    accepted, held = outbound(webhook)
    assert accepted['delivery_state'] == 'accepted'
    assert held['delivery_state'] is None and held['failure_reason'] == 'correlation_conflict'


def test_existing_queued_replies_require_a_known_service_window(channel):
    webhook = channel()
    now = 200_000
    webhook.inbox.clock = lambda: now
    webhook.outbox.clock = lambda: now
    queue(webhook, 'wamid.v3-linked')
    with webhook.outbox.store.connect(write=True) as db:
        db.execute('UPDATE whatsapp_outbox SET created_at = 0, expires_at = NULL')
        db.execute("""
            INSERT INTO whatsapp_outbox (session_id, request_id, phone_number_id, recipient_kind, recipient, reply)
            VALUES ('unlinked', 'synthetic', ?, 'phone', '555500000001', 'Synthetic legacy reply')
        """, (PHONE_NUMBER_ID,))
    calls = []

    def send(delivery):
        calls.append(delivery.id)
        return 'wamid.v3-registered'

    assert webhook.outbox.dispatch_one(send) == 'accepted'
    assert webhook.outbox.dispatch_one(send) == 'held'
    linked, unlinked = outbound(webhook)
    assert calls == [linked['id']]
    assert linked['expires_at'] == now + SERVICE_WINDOW_SECONDS
    assert unlinked['failure_reason'] == 'unknown_window'


def test_bounded_backoff_provider_delay_restart_and_expiration(channel):
    webhook = channel()
    now = [200_000]
    webhook.inbox.clock = lambda: now[0]
    queue(webhook, 'wamid.retry-limit')
    sends = []

    def throttled(delivery):
        sends.append(delivery.id)
        raise RetryableDeliveryError('Synthetic throttle', retry_after=45)

    def restarted_outbox():
        return WhatsAppOutbox(webhook.outbox.store, clock=lambda: now[0], jitter=lambda low, high: high)

    for attempt, delay in enumerate((45, 60, 120), start=1):
        assert restarted_outbox().dispatch_one(throttled) == 'retry'
        row, = outbound(webhook)
        assert (row['attempts'], row['ready_at']) == (attempt, now[0] + delay)
        now[0] += delay - 1
        assert restarted_outbox().dispatch_one(throttled) == 'empty'
        now[0] += 1
    assert restarted_outbox().dispatch_one(throttled) == 'held'
    assert restarted_outbox().dispatch_one(throttled) == 'empty'
    assert len(sends) == MAX_DELIVERY_ATTEMPTS
    row, = outbound(webhook)
    assert row['failure_reason'] == 'retry_exhausted'
    late = text_message('wamid.expired-inbound', 'Meus agendamentos', user_id='BR.lifecycle')
    late['timestamp'] = str(now[0] - SERVICE_WINDOW_SECONDS)
    body = encode(notification(late))
    assert webhook.receive(body, signed(body)).accepted == 1
    assert webhook.inbox.process_one() == 'completed'
    assert restarted_outbox().dispatch_one(throttled) == 'held'
    assert outbound(webhook)[-1]['failure_reason'] == 'expired'
    assert len(sends) == MAX_DELIVERY_ATTEMPTS


def test_online_inbound_recovery_is_authorized_ordered_and_single_use(channel, monkeypatch, request):
    webhook = channel()
    queue(webhook, 'wamid.proposal', 'Quero corte amanhã às 10h com Pedro')
    assert accept(
        webhook, 'wamid.recover-confirm', 'sim', 'BR.lifecycle', reply_to=acknowledge_proposal(webhook),
    ).accepted == 1
    assert accept(webhook, 'wamid.next-turn', 'Meus agendamentos', 'BR.lifecycle').accepted == 1
    enqueue = WhatsAppOutbox.enqueue

    def fail_confirmation(db, text, **kwargs):
        enqueue(db, text, **kwargs)
        enqueue(db, text, **kwargs)

    monkeypatch.setattr(WhatsAppOutbox, 'enqueue', staticmethod(fail_confirmation))
    clock = [int(webhook.inbox.clock())]
    webhook.inbox.clock = lambda: clock[0]
    for seconds in (15, 30, 60):
        assert webhook.inbox.process_one() == 'retry'
        clock[0] += seconds
    assert webhook.inbox.process_one() == 'failed'
    assert webhook.inbox.process_one(1) == 'empty'
    assert turn_counts(webhook) == (0, 1, 1)
    monkeypatch.setattr(WhatsAppOutbox, 'enqueue', staticmethod(enqueue))
    _, failed, later = inbox_rows(webhook)

    app = dashboard(webhook, monkeypatch, request)
    client = local_client(app)
    assert client.get(OPERATIONS).status_code == 401
    report = client.get(OPERATIONS, headers=ADMIN_HEADERS)
    assert report.headers['cache-control'] == 'no-store'
    data = report.json()
    assert (data['pending_inbound'], data['blocked_conversations']) == (1, 1)
    assert data['oldest_pending_seconds'] >= 0
    operations = WhatsAppOperations(webhook.outbox.store, PHONE_NUMBER_ID, clock=lambda: later['created_at'] + 95)
    assert operations.review()['oldest_pending_seconds'] == 95
    row, = data['inbound']
    assert row['state'] == 'failed' and row['attempts'] == 4 and row['can_requeue']
    for private in (failed['message_id'], failed['recipient'], failed['session_id'], later['payload']):
        assert private not in report.text
    action = {'kind': 'inbound', 'id': row['id'], 'version': row['version']}
    assert client.post(OPERATIONS + '/requeue', json=action).status_code == 401
    assert client.post(OPERATIONS + '/requeue', json=action,
                       headers={**ADMIN_HEADERS, 'Origin': 'https://elsewhere.invalid'}).status_code == 403
    remote = local_client(app, host='192.0.2.12')
    assert remote.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code == 403

    ready = Barrier(2, timeout=5)

    def recover():
        ready.wait()
        return client.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code

    with ThreadPoolExecutor(max_workers=2) as threads:
        requests = [threads.submit(recover), threads.submit(recover)]
        assert sorted(request.result(timeout=5) for request in requests) == [204, 409]
    assert webhook.inbox.process_one() == 'completed'
    _, recovered, still_waiting = inbox_rows(webhook)
    assert recovered['request_id'] == failed['request_id'] and recovered['message_id'] == failed['message_id']
    assert still_waiting['status'] == 'pending'
    assert accept(webhook, 'wamid.recover-confirm', 'sim', 'BR.lifecycle').duplicates == 1
    assert webhook.inbox.process_one() == 'completed'
    assert turn_counts(webhook) == (1, 3, 3)
    assert client.get(OPERATIONS, headers=ADMIN_HEADERS).json()['oldest_pending_seconds'] is None
    assert client.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code == 409
    metrics = client.get('/metrics', headers=ADMIN_HEADERS).text
    assert 'barber_whatsapp_recovery_total{kind="inbound",outcome="requeued"} 1' in metrics
    assert 'barber_whatsapp_recovery_total{kind="inbound",outcome="conflict"} 2' in metrics


def test_outbound_recovery_preserves_order_and_refuses_stale_or_accepted_replies(channel, monkeypatch, request):
    webhook = channel()
    queue(webhook, 'wamid.first')
    queue(webhook, 'wamid.later')

    def rejected(_):
        raise PermanentDeliveryError('Synthetic channel rejection')

    assert webhook.outbox.dispatch_one(rejected) == 'held'
    first, later = outbound(webhook)
    client = local_client(dashboard(webhook, monkeypatch, request))
    report = client.get(OPERATIONS, headers=ADMIN_HEADERS).json()
    assert report['held_outbound'] == 1
    assert report['pending_outbound'] == 1
    assert report['accepted_outbound'] == 0
    operations = WhatsAppOperations(webhook.outbox.store, PHONE_NUMBER_ID, clock=lambda: later['created_at'] + 125)
    assert operations.review()['oldest_pending_outbound_seconds'] == 125
    other_shop = WhatsAppOperations(webhook.outbox.store, 'other-shop')
    assert other_shop.review()['pending_outbound'] == 0
    with webhook.outbox.store.connect(write=True) as db:
        db.execute('UPDATE whatsapp_outbox SET expires_at = ? WHERE id = ?',
                   (later['created_at'] + 125, later['id']))
    expired = operations.review()
    assert expired['pending_outbound'] == 0
    assert expired['oldest_pending_outbound_seconds'] is None
    with webhook.outbox.store.connect(write=True) as db:
        db.execute('UPDATE whatsapp_outbox SET expires_at = ? WHERE id = ?', (later['expires_at'], later['id']))
    assert report['outbound'][0]['id'] == str(first['id']) and report['outbound'][0]['can_requeue']
    action = {'kind': 'outbound', 'id': str(first['id']), 'version': 0}
    assert client.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code == 204
    assert client.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code == 409
    assert webhook.outbox.dispatch_one(rejected) == 'held'
    assert client.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code == 409
    sent = []

    def send(delivery):
        sent.append(delivery.id)
        return f'wamid.recovery-{delivery.id}'

    assert webhook.outbox.dispatch_one(send) == 'accepted'
    assert sent == [later['id']]
    accepted = client.get(OPERATIONS, headers=ADMIN_HEADERS).json()
    assert accepted['accepted_outbound'] == 1
    assert accepted['pending_outbound'] == 0
    assert accepted['held_outbound'] == 1
    action['version'] = 1
    assert client.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code == 409
    action = {'kind': 'outbound', 'id': str(later['id']), 'version': 0}
    assert client.post(OPERATIONS + '/requeue', json=action, headers=ADMIN_HEADERS).status_code == 409
    assert turn_counts(webhook) == (0, 2, 2)
