import json
import subprocess
import sys
from datetime import datetime

import pytest
from pydantic import ValidationError

from app.agent import Agent
from app.booking.store import BookingStore
from app.dialogue.conversation import ChatConflict, ConversationStore
from scripts.simulations.whatsapp_simulator import InboundMessage, WhatsAppSimulator


def simulator(path):
    store = BookingStore(path)
    conversations = ConversationStore(store, Agent(store, 'demo'))
    return WhatsAppSimulator(conversations), store


@pytest.mark.parametrize('payload', [
    {'sender': 'Alice', 'message_id': 'm1', 'text': 'Oi'},
    {'sender': '1alice', 'message_id': 'm1', 'text': 'Oi'},
    {'sender': 'alice_name', 'message_id': 'm1', 'text': 'Oi'},
    {'sender': 'alice', 'message_id': '', 'text': 'Oi'},
    {'sender': 'alice', 'message_id': 'message.id', 'text': 'Oi'},
    {'sender': 'alice', 'message_id': 'm1', 'text': '   '},
    {'sender': 'alice', 'message_id': 'm1', 'text': 'x' * 1001},
    {'sender': 'alice', 'message_id': 'm1', 'text': 'Oi', 'extra': 'ignored fields must fail'},
])
def test_inbound_message_rejects_invalid_or_extra_fields(payload):
    with pytest.raises(ValidationError):
        InboundMessage.model_validate(payload)


def test_inbound_message_accepts_limits_and_trims_text():
    message_id = 'm' * 128
    event = InboundMessage(sender='barber-1', message_id=message_id, text='  Oi  ')
    assert event.message_id == message_id
    assert event.text == 'Oi'


def test_receipts_survive_simulator_restart_and_reject_changed_text(tmp_path):
    path = tmp_path / 'simulator.db'
    event = InboundMessage(sender='alice', message_id='wamid-1', text='Onde fica a barbearia?')

    first_simulator, _ = simulator(path)
    original_reply = first_simulator.receive(event)
    assert original_reply and isinstance(original_reply, str)

    restarted_simulator, _ = simulator(path)
    assert restarted_simulator.receive(event) is None
    with pytest.raises(ChatConflict):
        restarted_simulator.receive(InboundMessage(
            sender='alice', message_id='wamid-1', text='Qual é o preço?',
        ))


def test_booking_confirmation_and_duplicate_message_ids_are_scoped_by_sender(
    tmp_path, monkeypatch,
):
    monkeypatch.setattr('app.agent.now', lambda: datetime(2030, 6, 3, 8))
    monkeypatch.setattr('app.booking.store.now', lambda: datetime(2030, 6, 3, 8))
    path = tmp_path / 'sender-isolation.db'
    whats_app, store = simulator(path)

    proposal = whats_app.receive(InboundMessage(
        sender='alice', message_id='same-id', text='Quero corte amanhã às 10h com Pedro',
    ))
    assert proposal and 'Confirmar' in proposal

    # The identical provider ID is independent for a different sender, whose state is empty.
    other_sender = whats_app.receive(InboundMessage(sender='bob', message_id='same-id', text='sim'))
    assert other_sender and 'Ainda não há' in other_sender

    confirmed = whats_app.receive(InboundMessage(sender='alice', message_id='confirm-1', text='sim'))
    assert confirmed and 'Agendamento confirmado' in confirmed
    booking, = store.list()
    assert booking['customer_id'] == 'wa-sim:alice'
    assert booking['start_at'] == '2030-06-04T10:00:00'
    assert store.list('wa-sim:bob') == []


def test_demo_cli_uses_scratch_storage_and_emits_only_new_replies(tmp_path):
    events = [
        {'sender': 'cli-user', 'message_id': 'cli-1', 'text': 'Qual o preço do corte?'},
        {'sender': 'cli-user', 'message_id': 'cli-1', 'text': 'Qual o preço do corte?'},
        {'sender': 'cli-user', 'message_id': 'cli-2', 'text': 'E o endereço?'},
    ]
    input_file = tmp_path / 'messages.jsonl'
    input_file.write_text(''.join(json.dumps(event, ensure_ascii=False) + '\n' for event in events), encoding='utf-8')

    result = subprocess.run(
        [sys.executable, '-m', 'scripts.simulations.whatsapp_simulator', '--input', str(input_file)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    records = [json.loads(line) for line in result.stdout.splitlines()]
    assert [record['message_id'] for record in records] == ['cli-1', 'cli-2']
    assert [record['sender'] for record in records] == ['cli-user', 'cli-user']
    assert all(record['reply'] for record in records)
    assert 'Traceback' not in result.stderr


def test_cli_returns_nonzero_for_malformed_input(tmp_path):
    input_file = tmp_path / 'invalid-messages.jsonl'
    input_file.write_text('{invalid-json\n', encoding='utf-8')

    result = subprocess.run(
        [sys.executable, '-m', 'scripts.simulations.whatsapp_simulator', '--input', str(input_file), '--mode', 'demo'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ''
    assert 'Traceback' not in result.stderr


def test_cli_returns_nonzero_for_message_id_conflict_after_emitting_prior_reply(tmp_path):
    input_file = tmp_path / 'conflict-messages.jsonl'
    input_file.write_text('\n'.join([
        json.dumps({'sender': 'cli-user', 'message_id': 'reuse', 'text': 'Uma pergunta'}),
        json.dumps({'sender': 'cli-user', 'message_id': 'reuse', 'text': 'Outra pergunta'}),
    ]) + '\n', encoding='utf-8')

    result = subprocess.run(
        [sys.executable, '-m', 'scripts.simulations.whatsapp_simulator', '--input', str(input_file), '--mode', 'demo'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    records = [json.loads(line) for line in result.stdout.splitlines()]
    assert [record['message_id'] for record in records] == ['reuse']
    assert 'Traceback' not in result.stderr


def test_ollama_cli_rejects_non_loopback_url_without_echoing_it(tmp_path):
    import os

    input_file = tmp_path / 'empty.jsonl'
    input_file.write_text('', encoding='utf-8')
    non_loopback_url = 'https://external.invalid/v1'
    environment = os.environ.copy()
    environment['OLLAMA_BASE_URL'] = non_loopback_url

    result = subprocess.run(
        [sys.executable, '-m', 'scripts.simulations.whatsapp_simulator', '--input', str(input_file), '--mode', 'ollama'],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert result.returncode != 0
    assert non_loopback_url not in result.stdout + result.stderr
    assert result.stdout == ''
    assert 'OLLAMA_BASE_URL' in result.stderr
    assert 'Traceback' not in result.stderr
