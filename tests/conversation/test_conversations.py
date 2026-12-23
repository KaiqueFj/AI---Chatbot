import json
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openai.resources.chat.completions import Completions

from app.booking.store import BookingStore
from app.main import create_app


@pytest.fixture
def simulated_chat(tmp_path, monkeypatch):
    monday = datetime(2030, 6, 3, 8)
    monkeypatch.setattr("app.agent.now", lambda: monday)
    monkeypatch.setattr("app.booking.store.now", lambda: monday)
    monkeypatch.setenv("AI_MODEL", "synthetic-model")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")

    completions = {}

    def complete(_resource, *, messages, **_kwargs):
        current_message = messages[-1]["content"].rsplit('Pedido atual: ', 1)[-1]
        payload = completions.get(current_message)
        if payload is None:
            payload = next((value for key, value in completions.items() if key in current_message), None)
        if payload is None:
            from app.agent import parse_demo
            payload = parse_demo(current_message)
        if isinstance(payload, str):
            content = payload
        elif 'actions' in payload:
            content = json.dumps(payload)
        else:
            intent = payload.get('intent')
            kind = {
                'book': 'availability', 'info': 'business_info', 'cancel': 'cancel',
                'list': 'appointment_lookup', 'handoff': 'human_assistance', 'unknown': 'clarify',
            }.get(intent, 'clarify')
            action = {'kind': kind}
            if intent == 'info':
                action['topic'] = payload.get('topic') or ('prices' if payload.get('service') else 'general')
                if action['topic'] == 'prices' and payload.get('service'):
                    action['service'] = payload['service']
                elif action['topic'] == 'services':
                    action = {'kind': 'catalog'}
            for key in ('service', 'day', 'professional', 'time', 'after', 'after_exclusive',
                        'before', 'before_inclusive', 'excluded_time', 'appointment_id'):
                if key in payload:
                    action[key] = payload[key]
            content = json.dumps({'actions': [action]})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(Completions, "create", complete)
    db_path = tmp_path / "conversations.db"
    session_id = str(uuid4())
    with TestClient(create_app(db_path, "ollama")) as client:
        def send(message, status=200):
            response = client.post("/api/chat", json={"session_id": session_id, "message": message})
            assert response.status_code == status, response.text
            if status != 200:
                return response.json()["detail"]
            assert response.json()["mode"] == "ollama"
            return response.json()["reply"]

        yield send, BookingStore(db_path), session_id, completions


@pytest.mark.parametrize(("selection", "hour"), [
    ("com Pedro às sete e meia da noite", "19:30"),
    ("sete e meia da noite com Pedro", "19:30"),
    ("7h da noite com Pedro", "19:00"),
])
def test_time_with_professional_keeps_booking_context(simulated_chat, selection, hour):
    send, store, session_id, responses = simulated_chat
    responses.update({
        "Quero cortar o cabelo amanhã": {"intent": "book"},
        selection: {
            "intent": "book", "service": "combo", "day": "2030-06-06",
            "professional": "Lucas", "time": "19:30",
        },
    })

    assert "Horários disponíveis" in send("Quero cortar o cabelo amanhã")
    proposal = send(selection)
    assert "Confirmar Corte de cabelo com Pedro" in proposal
    assert f"2030-06-04 às {hour}" in proposal
    assert "R$ 45" in proposal
    assert store.list(session_id) == []

    assert "Agendamento confirmado" in send("sim")
    assert "Ainda não há" in send("sim")
    booking, = store.list(session_id)
    assert (booking["service"], booking["professional"], booking["price"], booking["start_at"], booking["status"]) == (
        "corte", "Pedro", 45, f"2030-06-04T{hour}:00", "confirmed",
    )


def test_spoken_time_without_period_requires_clarification(simulated_chat):
    send, store, session_id, responses = simulated_chat
    initial = "Quero um corte amanhã às 10h com Pedro"
    ambiguous = "com Pedro às sete e meia"
    responses[initial] = {"intent": "book"}
    responses[ambiguous] = {"intent": "book", "time": "19:30"}
    responses["19h30"] = {"intent": "book"}

    assert "2030-06-04 às 10:00" in send(initial)
    assert "formato de 24 horas" in send(ambiguous)
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == []
    assert "2030-06-04 às 19:30" in send("19h30")
    assert "Agendamento confirmado" in send("sim")
    booking, = store.list(session_id)
    assert booking["start_at"] == "2030-06-04T19:30:00"



@pytest.mark.parametrize(("message", "reply"), [
    ("12h da noite", "Esse horário não está disponível"),
    ("19h da manhã", "formato de 24 horas"),
])
def test_midnight_and_contradictory_period_cannot_propose_old_time(simulated_chat, message, reply):
    send, store, session_id, responses = simulated_chat
    initial = "Quero um corte amanhã às 10h com Pedro"
    responses[initial] = {"intent": "book"}
    responses[message] = {"intent": "book", "time": "12:00"}

    assert "2030-06-04 às 10:00" in send(initial)
    assert reply in send(message)
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == []


def test_competing_date_references_disarm_previous_proposal(simulated_chat):
    send, store, session_id, responses = simulated_chat
    initial = "Quero um corte amanhã às 10h com Pedro"
    correction = "não amanhã, sexta"
    responses[initial] = {"intent": "book"}
    responses[correction] = {"intent": "book", "day": "2030-06-07"}

    assert "2030-06-04 às 10:00" in send(initial)
    reply = send(correction).lower()
    assert "qual" in reply and ("dia" in reply or "data" in reply)
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == []


def test_model_maps_indirect_service_and_preserves_explicit_details(simulated_chat):
    send, store, session_id, responses = simulated_chat
    message = "Queria aparar os pelos do rosto amanhã às 10h com Pedro"
    responses[message] = {
        "intent": "book", "service": "barba", "day": "2030-06-05",
        "professional": "Lucas", "time": "17:30",
    }

    proposal = send(message)
    assert "Confirmar Barba com Pedro" in proposal
    assert "2030-06-04 às 10:00" in proposal
    assert store.list(session_id) == []
    assert "Agendamento confirmado" in send("sim")
    booking, = store.list(session_id)
    assert (booking["service"], booking["professional"], booking["start_at"]) == (
        "barba", "Pedro", "2030-06-04T10:00:00",
    )


def test_weekday_correction_replaces_previous_proposal(simulated_chat):
    send, store, session_id, responses = simulated_chat
    responses.update({
        "Quero um corte amanhã às 10h com Pedro": {"intent": "book"},
        "na vdd quero sexta": {
            "intent": "book", "day": "2030-06-06", "service": "barba", "professional": "Lucas",
        },
        "10h": {"intent": "book", "service": "combo", "day": "2030-06-05", "professional": "Lucas"},
    })

    assert "2030-06-04 às 10:00" in send("Quero um corte amanhã às 10h com Pedro")
    assert "Horários disponíveis" in send("na vdd quero sexta")
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == []

    proposal = send("10h")
    assert "Confirmar Corte de cabelo com Pedro" in proposal
    assert "2030-06-07 às 10:00" in proposal
    assert "Agendamento confirmado" in send("sim")
    booking, = store.list(session_id)
    assert (booking["service"], booking["professional"], booking["start_at"], booking["status"]) == (
        "corte", "Pedro", "2030-06-07T10:00:00", "confirmed",
    )


@pytest.mark.parametrize("ambiguous", [
    "cancela meu horário de amanhã às 10h",
    "cancelar 10/06",
    "cancela meu horário 10 de junho",
    "cancela meu horário 10.30",
])
def test_ambiguous_cancellation_requires_id_from_customer(simulated_chat, ambiguous):
    send, store, session_id, responses = simulated_chat
    for hour in range(9, 18):
        store.book("synthetic-other", "corte", "2030-06-03", "Lucas", f"{hour:02}:00")
    target = store.book(session_id, "corte", "2030-06-04", "Pedro", "10:00")
    assert target["id"] == 10
    responses[ambiguous] = {"intent": "cancel", "appointment_id": target["id"]}

    assert "Informe o número" in send(ambiguous)
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == [target]


def test_explicit_cancellation_waits_for_confirmation_and_cannot_repeat(simulated_chat):
    send, store, session_id, responses = simulated_chat
    target = store.book(session_id, "corte", "2030-06-04", "Pedro", "10:00")
    other = store.book(session_id, "corte", "2030-06-04", "Pedro", "11:00")
    message = f"Cancelar {target['id']}"
    responses[message] = {"intent": "cancel", "appointment_id": other["id"]}

    assert f"Cancelar #{target['id']}" in send(message)
    assert store.list(session_id) == [target, other]
    assert "Agendamento cancelado" in send("sim")
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == [{**target, "status": "cancelled"}, other]


def test_catalog_question_disarms_pending_cancellation(simulated_chat):
    send, store, session_id, responses = simulated_chat
    target = store.book(session_id, "corte", "2030-06-04", "Pedro", "10:00")
    message = f"Cancelar {target['id']}"
    responses[message] = {"intent": "cancel", "appointment_id": target["id"]}

    assert f"Cancelar #{target['id']}" in send(message)
    assert "Cabelo e barba: R$ 70" in send("qnt fica cabelo e barba?")
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == [target]


@pytest.mark.parametrize("invalid", ["{", {"intent": "book", "time": "19:00+01:00"}])
def test_malformed_ollama_output_clarifies_and_disarms_pending_proposal(simulated_chat, invalid):
    send, store, session_id, responses = simulated_chat
    responses["Quero um corte amanhã às 10h com Pedro"] = {"intent": "book"}
    responses["Preciso trocar o horário"] = invalid

    assert "Confirmar Corte de cabelo com Pedro" in send("Quero um corte amanhã às 10h com Pedro")
    assert "Para qual horário você quer mudar?" in send("Preciso trocar o horÃ¡rio")
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == []


@pytest.mark.parametrize("message", ["não cancela 1", "não quero cancelar meu agendamento 1"])
def test_negated_cancellation_leaves_appointment_confirmed(simulated_chat, message):
    send, store, session_id, responses = simulated_chat
    target = store.book(session_id, "corte", "2030-06-04", "Pedro", "10:00")
    responses["Cancelar 1"] = {"intent": "cancel", "appointment_id": target["id"]}
    responses[message] = {"intent": "cancel", "appointment_id": target["id"]}

    assert "Cancelar #1" in send("Cancelar 1")
    assert "Tudo bem" in send(message)
    assert "Ainda não há" in send("sim")
    assert store.list(session_id) == [target]
