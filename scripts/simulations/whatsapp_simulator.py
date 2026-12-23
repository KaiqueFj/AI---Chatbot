"""Replay fictional inbound messages through the conversation engine on a local scratch database."""

import argparse
import json
import os
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, TextIO
from urllib.parse import urlsplit

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from app.agent import Agent
from app.booking.store import BookingStore
from app.business.catalog import load_catalog
from app.dialogue.conversation import ChatConflict, ConversationStore
from app.business.schedule import load_schedule


class InboundMessage(BaseModel):
    model_config = ConfigDict(extra='forbid')

    sender: Annotated[str, StringConstraints(pattern=r'^[a-z][a-z0-9-]{0,63}$')]
    message_id: Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9_-]{1,128}$')]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class WhatsAppSimulator:
    def __init__(self, conversations: ConversationStore):
        self.conversations = conversations

    def receive(self, event: InboundMessage) -> str | None:
        turn = self.conversations.process_turn(f'wa-sim:{event.sender}', event.text, event.message_id)
        return None if turn.replayed else turn.text


def replay_messages(source: TextIO, simulator: WhatsAppSimulator) -> int:
    for line_number, line in enumerate(source, start=1):
        if not line.strip():
            continue
        try:
            event = InboundMessage.model_validate_json(line)
        except ValidationError:
            print(f'Line {line_number}: invalid simulated message.', file=sys.stderr)
            return 1
        try:
            reply = simulator.receive(event)
        except ChatConflict:
            print(f'Line {line_number}: message ID was reused with different text.', file=sys.stderr)
            return 1
        except Exception as error:
            print(f'Line {line_number}: conversation failed ({type(error).__name__}).', file=sys.stderr)
            return 1
        if reply is not None:
            print(json.dumps({'sender': event.sender, 'message_id': event.message_id, 'reply': reply}))
    return 0


def require_local_ollama() -> None:
    load_dotenv(Path(__file__).resolve().parents[2] / '.env')
    try:
        url = urlsplit(os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434/v1'))
        valid = (
            url.scheme == 'http'
            and url.hostname in {'localhost', '127.0.0.1', '::1'}
            and url.username is None
            and url.path.rstrip('/') == '/v1'
            and not url.query and not url.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('Ollama mode requires a local HTTP OLLAMA_BASE_URL ending in /v1.')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, help='Read a UTF-8 JSON Lines file instead of stdin.')
    parser.add_argument('--mode', choices=('demo', 'ollama'), default='demo')
    parser.add_argument('--catalog', help='Use a custom business catalog JSON file.')
    parser.add_argument('--schedule', help='Use custom opening hours and booking rules JSON.')
    args = parser.parse_args()
    try:
        if args.mode == 'ollama':
            require_local_ollama()
        catalog = load_catalog(args.catalog)
        schedule = load_schedule(args.schedule)
    except ValueError as error:
        parser.error(str(error))
    try:
        source = args.input.open(encoding='utf-8-sig') if args.input else nullcontext(sys.stdin)
        with source as messages, TemporaryDirectory(prefix='barber-wa-sim-') as directory:
            store = BookingStore(Path(directory) / 'simulation.db', catalog=catalog, schedule=schedule)
            simulator = WhatsAppSimulator(ConversationStore(store, Agent(store, args.mode)))
            return replay_messages(messages, simulator)
    except (OSError, UnicodeError) as error:
        print(f'Simulation could not read input or open scratch storage ({type(error).__name__}).',
              file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
