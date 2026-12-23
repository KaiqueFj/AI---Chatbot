"""Fetch shop-scoped WhatsApp voice notes and transcribe them on the local CPU."""

import json
import re
from collections.abc import Callable
from io import BytesIO
from itertools import chain
from pathlib import Path
from time import monotonic

import httpx


MAX_AUDIO_BYTES = 1_048_576
SAMPLE_RATE = 16_000
MAX_AUDIO_SECONDS = 60
MAX_VOICE_TEXT = 1000
MEDIA_TIMEOUT_SECONDS = 10
MEDIA_ID_PATTERN = r'^[0-9]{1,32}$'


class AudioUnavailable(ValueError):
    """A voice note could not be safely transcribed."""


class MetaVoiceTranscriber:
    def __init__(
        self, client: httpx.Client, *, api_version: str, phone_number_id: str, access_token: str,
        transcribe: Callable[[bytes], str],
    ):
        self._client = client
        self._graph = f'https://graph.facebook.com/{api_version}'
        self._phone_number_id = phone_number_id
        self._headers = {'Authorization': f'Bearer {access_token}', 'Accept-Encoding': 'identity'}
        self._transcribe = transcribe

    def __call__(self, media_id: str) -> str:
        if not re.fullmatch(MEDIA_ID_PATTERN, media_id):
            raise AudioUnavailable('Invalid media ID.')
        deadline = monotonic() + MEDIA_TIMEOUT_SECONDS
        metadata_body = self._read(
            f'{self._graph}/{media_id}', 16_384, deadline, params={'phone_number_id': self._phone_number_id},
        )
        try:
            metadata = json.loads(metadata_body)
        except ValueError:
            raise AudioUnavailable('Invalid media metadata.') from None
        if not isinstance(metadata, dict) or metadata.get('id') != media_id:
            raise AudioUnavailable('Media did not match the request.')
        mime, link = metadata.get('mime_type'), metadata.get('url')
        if not isinstance(mime, str) or mime.split(';', 1)[0].strip().lower() != 'audio/ogg':
            raise AudioUnavailable('Unsupported voice-note format.')
        try:
            url = httpx.URL(link) if isinstance(link, str) else httpx.URL('')
        except (httpx.InvalidURL, ValueError):
            raise AudioUnavailable('Invalid media URL.') from None
        if (url.scheme != 'https' or url.host != 'lookaside.fbsbx.com'
                or url.port not in (None, 443) or url.userinfo):
            raise AudioUnavailable('Invalid media URL.')
        return self._transcribe(self._read(url, MAX_AUDIO_BYTES, deadline))

    def _read(
        self, url: str | httpx.URL, limit: int, deadline: float, *, params: dict[str, str] | None = None,
    ) -> bytes:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise AudioUnavailable('Media download timed out.')
        try:
            with self._client.stream(
                'GET', url, params=params, headers=self._headers, auth=None,
                follow_redirects=False, timeout=remaining,
            ) as response:
                if not response.is_success or response.headers.get('Content-Encoding', 'identity') != 'identity':
                    raise AudioUnavailable('Media download failed.')
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > limit or monotonic() >= deadline:
                        raise AudioUnavailable('Media download exceeded its limits.')
                    body.extend(chunk)
                return bytes(body)
        except httpx.RequestError:
            raise AudioUnavailable('Media download failed.') from None


def local_voice_transcriber(model_path: Path) -> Callable[[bytes], str]:
    if not all((model_path / name).is_file() for name in ('config.json', 'model.bin', 'tokenizer.json')):
        raise ValueError('Set BARBER_WHATSAPP_WHISPER_MODEL_PATH to a local CTranslate2 model directory.')
    try:
        import av
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError:
        raise ValueError('Install requirements-whatsapp-audio.txt to enable voice notes.') from None

    model = WhisperModel(str(model_path.resolve()), device='cpu', compute_type='int8', cpu_threads=2,
                         local_files_only=True)

    def transcribe(content: bytes) -> str:
        chunks = []
        sample_count = 0
        resampler = av.AudioResampler(format='flt', layout='mono', rate=SAMPLE_RATE)
        try:
            with av.open(BytesIO(content), format='ogg', mode='r') as container:
                if len(container.streams.audio) != 1:
                    raise AudioUnavailable('Expected one Opus voice stream.')
                codec = container.streams.audio[0].codec_context
                if codec.name != 'opus' or codec.channels not in (1, 2):
                    raise AudioUnavailable('Expected one Opus voice stream.')
                for frame in chain(container.decode(audio=0), (None,)):
                    for mono in resampler.resample(frame):
                        sample_count += mono.samples
                        if sample_count > SAMPLE_RATE * MAX_AUDIO_SECONDS:
                            raise AudioUnavailable('Voice note exceeded its duration limit.')
                        chunks.append(mono.to_ndarray().reshape(-1))
            if not chunks:
                raise AudioUnavailable('Voice note contained no audio.')
            segments, _ = model.transcribe(np.concatenate(chunks), language='pt', beam_size=1, vad_filter=True,
                                            condition_on_previous_text=False)
            parts = []
            length = 0
            for segment in segments:
                text = segment.text.strip()
                length += len(text) + 1
                if length > MAX_VOICE_TEXT + 1:
                    raise AudioUnavailable('Transcription exceeded its length limit.')
                parts.append(text)
            return ' '.join(parts).strip()
        except (av.FFmpegError, RuntimeError, ValueError):
            raise AudioUnavailable('Voice note could not be transcribed.') from None

    return transcribe
