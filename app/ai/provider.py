"""Structured AI requests shared by the classifier and turn planner."""

import json
import os
from collections.abc import Callable
from datetime import date
from time import perf_counter
from typing import Literal, TypeVar

from pydantic import BaseModel, Field, StrictInt, field_validator

from app.observability import events as telemetry


class IntentClassification(BaseModel):
    intent: Literal['book', 'info', 'confirm', 'reset', 'cancel', 'list', 'handoff', 'unknown']
    service: Literal['corte', 'barba', 'combo'] | None = None


class ParsedIntent(IntentClassification):
    day: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    professional: Literal['Lucas', 'Pedro'] | None = None
    time: str | None = Field(default=None, pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    after: str | None = Field(default=None, pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    appointment_id: StrictInt | None = Field(default=None, gt=0, le=2**63-1)

    @field_validator('day')
    @classmethod
    def validate_day(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)
        return value


PLANNER_INPUT_LIMIT = 6_000
COMPACT_PLANNER_INPUT_LIMIT = 12_000
OLLAMA_PLANNER_INPUT_LIMIT = 12_000
PLANNER_FRAMING_RESERVE = 500


class PlannerInputTooLarge(RuntimeError):
    """Mandatory context cannot fit even without conversation history."""


def planner_input_bound(request: dict) -> int:
    """Conservative request-size bound used by the planner and hosted acceptance guard."""
    payload = json.dumps(request, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return len(payload) + PLANNER_FRAMING_RESERVE


def fit_planner_history(
    request: dict, context: dict, message: str, history: list[dict[str, str]] | None,
    *, input_limit: int = PLANNER_INPUT_LIMIT,
) -> None:
    """Fit recent turns around mandatory context and the current request."""
    history_window = [{key: str(item.get(key, ''))[:500] for key in ('message', 'reply')}
                      for item in (history or [])[-4:]]
    while True:
        context['historico'] = history_window
        compact = json.dumps(context, ensure_ascii=False, separators=(',', ':'))
        request['messages'][-1]['content'] = f'Contexto: {compact}\nPedido atual: {message[:2000]}'
        if planner_input_bound(request) <= input_limit:
            return
        if len(history_window) > 1:
            history_window.pop(0)
        elif history_window and 'reply' in history_window[0]:
            history_window[0].pop('reply')
        elif history_window and len(history_window[0]['message']) > 1:
            recent_message = history_window[0]['message']
            history_window[0]['message'] = recent_message[:len(recent_message) // 2]
        elif history_window:
            history_window.clear()
        else:
            raise PlannerInputTooLarge('O contexto obrigatório excede o limite de entrada do planejador.')


_Result = TypeVar('_Result', bound=BaseModel)


def complete(mode: str, build_request: Callable[[str], dict], result_type: type[_Result]) -> _Result:
    """Run one validated completion and record its outcome without logging the payload."""
    from openai import (
        APIConnectionError,
        APIResponseValidationError,
        APITimeoutError,
        AuthenticationError,
        OpenAI,
        PermissionDeniedError,
    )

    model = os.getenv('AI_MODEL')
    started = perf_counter()
    outcome = 'configuration_error'
    usage = None
    try:
        if not model:
            raise RuntimeError('Defina AI_MODEL no arquivo .env.')
        if mode == 'ollama':
            client = OpenAI(
                base_url=os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434/v1'),
                api_key='ollama', timeout=45, max_retries=0,
            )
        elif mode == 'openai':
            key = os.getenv('OPENAI_API_KEY')
            if not key:
                raise RuntimeError('Defina OPENAI_API_KEY no arquivo .env.')
            client = OpenAI(api_key=key, timeout=45, max_retries=0)
        else:
            raise RuntimeError('Modo de IA inválido.')

        with client:
            request = build_request(model)
            outcome = 'provider_error'
            response = client.chat.completions.create(**request)
        outcome = 'invalid_response'
        usage = getattr(response, 'usage', None)
        result = result_type.model_validate_json(response.choices[0].message.content or '{}')
        outcome = 'success'
        return result
    except APITimeoutError:
        outcome = 'timeout'
        raise
    except APIConnectionError:
        outcome = 'connection_error'
        raise
    except APIResponseValidationError:
        outcome = 'invalid_response'
        raise
    except (AuthenticationError, PermissionDeniedError):
        outcome = 'configuration_error'
        raise
    finally:
        telemetry.provider_result(
            mode if mode in ('ollama', 'openai') else 'unknown', model, outcome, perf_counter() - started,
            input_tokens=_usage_tokens(usage, 'prompt_tokens'),
            output_tokens=_usage_tokens(usage, 'completion_tokens'),
        )


def _usage_tokens(usage: object, field: str) -> int | None:
    value = getattr(usage, field, None)
    return value if type(value) is int and value >= 0 else None
