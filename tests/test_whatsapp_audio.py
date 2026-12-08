import json
from dataclasses import replace
from time import time

import httpx
import pytest

from app.whatsapp_audio import MAX_AUDIO_BYTES, AudioUnavailable, MetaVoiceTranscriber
from app.whatsapp_runtime import WhatsAppSettings, create_whatsapp_service
from test_whatsapp_runtime import local_client, recorded_submission, wait_until
from test_whatsapp_webhook import (
    APP_SECRET, IDENTITY_KEY, PHONE_NUMBER_ID, VERIFY_TOKEN, encode, make_webhook, notification, signed, text_message,
)


MEDIA_ID = '1234567'
MEDIA_URL = 'https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1234567&ext=fixture'
ENDPOINT = '/webhooks/whatsapp'


def audio_event(message_id, *, timestamp=None, reply_to=None):
    message = text_message(message_id, 'unused', phone='15550100001', timestamp=timestamp, reply_to=reply_to)
    del message['text']
    message.update(type='audio', audio={'id': MEDIA_ID, 'mime_type': 'audio/ogg; codecs=opus', 'voice': True})
    return encode(notification(message))


def service_settings():
    return WhatsAppSettings(PHONE_NUMBER_ID, 'v27.0', APP_SECRET, 'test-access-token', VERIFY_TOKEN, IDENTITY_KEY)


def test_runtime_transcribes_audio_after_enqueue_and_requires_text_or_button_to_confirm(tmp_path, monkeypatch):
    webhook, store = make_webhook(tmp_path / 'voice.db', monkeypatch)
    transcript = iter(('Quero marcar um corte de cabelo amanhã às 10 horas com o Pedro.', 'sim'))
    requests, replies = [], []

    def transcribe(content):
        assert content == b'fictional audio bytes'
        return next(transcript)

    monkeypatch.setattr('app.whatsapp_runtime.local_voice_transcriber', lambda _: transcribe)

    def mock_meta(request):
        requests.append(request)
        if request.method == 'GET' and request.url.host == 'graph.facebook.com':
            assert request.url.params['phone_number_id'] == PHONE_NUMBER_ID
            return httpx.Response(200, json={'id': MEDIA_ID, 'url': MEDIA_URL, 'mime_type': 'audio/ogg'})
        if request.method == 'GET':
            assert str(request.url) == MEDIA_URL
            assert request.headers['authorization'] == 'Bearer test-access-token'
            return httpx.Response(200, content=b'fictional audio bytes')
        replies.append(json.loads(request.content))
        return httpx.Response(200, json={'messages': [{'id': f'wamid.voice-out-{len(replies)}'}]})

    settings = replace(service_settings(), whisper_model_path=tmp_path / 'synthetic-model')
    app = create_whatsapp_service(settings, webhook.inbox.conversations,
                                  transport=httpx.MockTransport(mock_meta), poll_seconds=0.01)
    with local_client(app) as client:
        def post(body):
            return client.post(ENDPOINT, content=body, headers={'X-Hub-Signature-256': signed(body)})

        proposal = audio_event('wamid.voice-proposal')
        assert client.post(ENDPOINT, content=proposal, headers={'X-Hub-Signature-256': 'sha256=' + '0' * 64}
                           ).status_code == 403
        assert requests == []
        assert post(proposal).status_code == 200
        wait_until(lambda: len(replies) == 1)
        assert '10:00' in replies[0]['interactive']['body']['text'] and store.list() == []
        assert post(proposal).status_code == 200

        proposal_id = 'wamid.voice-out-1'
        wait_until(lambda: recorded_submission(store, proposal_id))
        now = int(time())
        delivery = notification()
        delivery['entry'][0]['changes'][0]['value']['statuses'] = [
            {'id': proposal_id, 'status': 'delivered', 'timestamp': str(now - 1)},
        ]
        assert post(encode(delivery)).status_code == 200
        spoken_confirmation = audio_event('wamid.voice-confirm', timestamp=now, reply_to=proposal_id)
        assert post(spoken_confirmation).status_code == 200
        wait_until(lambda: len(replies) == 2)
        assert 'escreva “sim”' in replies[1]['text']['body'] and store.list() == []
        assert post(spoken_confirmation).status_code == 200
        text_confirmation = encode(notification(text_message(
            'wamid.text-confirm', 'sim', phone='15550100001', reply_to=proposal_id,
        )))
        assert post(text_confirmation).status_code == 200
        wait_until(lambda: len(replies) == 3)
        booked, = store.list()
        assert booked['start_at'] == '2030-06-04T10:00:00'
        assert len([request for request in requests if request.method == 'GET']) == 4
        with store.connect() as db:
            assert db.execute("""
                SELECT COUNT(*) AS total FROM whatsapp_inbox WHERE message_type = 'audio' AND payload IS NOT NULL
            """).fetchone()['total'] == 0


@pytest.mark.parametrize('url', [
    'http://lookaside.fbsbx.com/file', 'https://lookaside.fbsbx.com.evil.invalid/file',
    'https://127.0.0.1/file', 'https://other@lookaside.fbsbx.com/file',
])
def test_media_credentials_only_go_to_the_configured_graph_and_approved_download_host(url):
    requests = []

    def response(request):
        requests.append(request)
        return httpx.Response(200, json={'id': MEDIA_ID, 'url': url, 'mime_type': 'audio/ogg'})

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        fetch = MetaVoiceTranscriber(client, api_version='v27.0', phone_number_id=PHONE_NUMBER_ID,
                                     access_token='test-access-token', transcribe=lambda _: pytest.fail('unexpected'))
        with pytest.raises(AudioUnavailable, match='Invalid media URL'):
            fetch(MEDIA_ID)
    assert [request.url.host for request in requests] == ['graph.facebook.com']


@pytest.mark.parametrize('download', [
    httpx.Response(302, headers={'Location': 'https://example.invalid/'}),
    httpx.Response(200, content=b'X' * (MAX_AUDIO_BYTES + 1)),
])
def test_download_rejects_redirects_and_oversized_bodies(download):
    def response(request):
        if request.url.host == 'graph.facebook.com':
            return httpx.Response(200, json={'id': MEDIA_ID, 'url': MEDIA_URL, 'mime_type': 'audio/ogg'})
        assert str(request.url) == MEDIA_URL
        return download

    with httpx.Client(transport=httpx.MockTransport(response), follow_redirects=True) as client:
        fetch = MetaVoiceTranscriber(client, api_version='v27.0', phone_number_id=PHONE_NUMBER_ID,
                                     access_token='test-access-token', transcribe=lambda _: pytest.fail('unexpected'))
        with pytest.raises(AudioUnavailable):
            fetch(MEDIA_ID)


@pytest.mark.parametrize('configured', [False, True])
def test_unavailable_voice_note_completes_once_with_text_fallback(tmp_path, monkeypatch, configured):
    webhook, store = make_webhook(tmp_path / 'fallback.db', monkeypatch)

    def failed_transcription(_):
        raise AudioUnavailable('synthetic failure')

    if configured:
        webhook.inbox.transcribe_audio = failed_transcription
    body = audio_event('wamid.voice-no-result')
    assert webhook.receive(body, signed(body)).accepted == 1
    assert webhook.inbox.process_one() == 'completed'
    assert webhook.receive(body, signed(body)).duplicates == 1
    assert webhook.inbox.process_one() == 'empty'
    assert store.list() == []
    with store.connect() as db:
        replies = db.execute('SELECT reply FROM whatsapp_outbox').fetchall()
        assert [row['reply'] for row in replies] == [
            'Não consegui entender o áudio. Pode enviar seu pedido por escrito?',
        ]
