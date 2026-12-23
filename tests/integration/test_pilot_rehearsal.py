"""Rehearse the configured barbershop over the simulated WhatsApp channel."""

from datetime import datetime

import pytest

from app.agent import Agent
from app.booking.store import BookingStore
from app.business.catalog import load_catalog
from app.dialogue.conversation import ConversationStore
from scripts.simulations.whatsapp_simulator import InboundMessage, WhatsAppSimulator


CATALOG = 'examples/barbershop_voice/catalog.json'
OLLAMA_URL = 'http://127.0.0.1:11434/v1'
OLLAMA_MODEL = 'qwen2.5:3b'


@pytest.mark.parametrize('mode', ['demo', 'ollama'])
def test_configured_barbershop_pilot_conversation(tmp_path, monkeypatch, pytestconfig, mode):
    calls = []
    if mode == 'ollama':
        if not pytestconfig.getoption('--live-ollama'):
            pytest.skip('Pass --live-ollama to rehearse with local Ollama')
        from openai.resources.chat.completions import Completions

        original = Completions.create

        def trace(client, *args, **kwargs):
            response = original(client, *args, **kwargs)
            calls.append((str(client._client.base_url).rstrip('/'), response.model))
            return response

        monkeypatch.setenv('OLLAMA_BASE_URL', OLLAMA_URL)
        monkeypatch.setenv('AI_MODEL', OLLAMA_MODEL)
        monkeypatch.setattr(Completions, 'create', trace)

    def monday():
        return datetime(2030, 6, 3, 8)

    monkeypatch.setattr('app.agent.now', monday)
    monkeypatch.setattr('app.booking.store.now', monday)
    catalog = load_catalog(CATALOG)
    store = BookingStore(tmp_path / 'pilot.db', catalog=catalog)
    simulator = WhatsAppSimulator(ConversationStore(store, Agent(store, mode)))

    def send(sender, message_id, text, expected):
        reply = simulator.receive(InboundMessage(sender=sender, message_id=message_id, text=text))
        assert reply is not None
        print(f'{sender}: {text}\nAssistente: {reply}\n')
        assert expected in reply
        return reply

    customer = 'cliente-a'
    send(customer, 'greeting', 'Opa!', 'Barbearia Ponto Certo')
    send(customer, 'price', 'qnt fica corte?', 'Corte de cabelo: R$ 45 (30 min).')
    send(customer, 'hours', 'Vocês abrem no domingo?', 'Nesse dia, estamos fechados.')
    assert calls == ([(OLLAMA_URL, OLLAMA_MODEL)] * 2 if mode == 'ollama' else [])

    send(customer, 'request', 'opa, tem horário amanhã dps das 9h?', 'Qual serviço você quer fazer?')
    assert calls == ([(OLLAMA_URL, OLLAMA_MODEL)] * 3 if mode == 'ollama' else [])
    first = send(customer, 'proposal', 'corte de cabelo amanhã às 10h com Pedro',
                 'Posso confirmar esse horário pra você?')
    assert '2030-06-04 às 10:00' in first
    assert store.list() == []

    send(customer, 'day-correction', 'na verdade prefiro quarta', 'Qual desses horários fica melhor pra você?')
    send(customer, 'new-slot', '11h com Pedro', '2030-06-05 às 11:00')
    send('cliente-b', 'wrong-sender', 'sim', 'Ainda não há um agendamento')
    assert store.list() == []

    send(customer, 'book', 'sim', 'Pronto, seu horário tá marcado!')
    booked, = store.list()
    assert booked['start_at'] == '2030-06-05T11:00:00'
    assert booked['price'] == 45
    assert booked['status'] == 'confirmed'
    number = booked['id']
    assert simulator.receive(InboundMessage(sender=customer, message_id='book', text='sim')) is None
    assert store.list() == [booked]

    send(customer, 'move', f'reagendar #{number}', 'Para qual dia e horário')
    move = send(customer, 'new-date', 'quinta às 12h com Lucas', 'Posso trocar seu horário?')
    assert '2030-06-06 às 12:00 com Lucas' in move
    assert store.list() == [booked]
    send(customer, 'confirm-move', 'sim', 'Pronto, seu horário foi alterado!')
    changed, = store.list()
    assert changed['id'] == number
    assert changed['price'] == booked['price']
    assert changed['start_at'] == '2030-06-06T12:00:00'

    send(customer, 'cancel', f'cancela meu horário #{number}', 'Posso cancelar esse agendamento?')
    assert store.list() == [changed]
    send(customer, 'confirm-cancel', 'sim', 'Pronto, cancelei seu horário.')
    cancelled, = store.list()
    assert cancelled['id'] == number
    assert cancelled['status'] == 'cancelled'
    if mode == 'ollama':
        assert set(calls) == {(OLLAMA_URL, OLLAMA_MODEL)}
