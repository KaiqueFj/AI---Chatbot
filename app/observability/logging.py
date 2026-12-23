"""Correlated structured event logging."""
import json
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone

from .metrics import Telemetry


LOGGER = logging.getLogger('barber_ai.telemetry')


def configure_logging() -> None:
    if LOGGER.level == logging.NOTSET:
        LOGGER.setLevel(logging.INFO)
    if not LOGGER.hasHandlers():
        LOGGER.addHandler(logging.StreamHandler())


@dataclass(frozen=True)
class RequestContext:
    telemetry: Telemetry
    correlation_id: str


_request: ContextVar[RequestContext | None] = ContextVar('barber_request', default=None)


def _log(context: RequestContext, event: str, **fields: str | int | float) -> None:
    try:
        LOGGER.info(json.dumps({
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'event': event, 'correlation_id': context.correlation_id, **fields,
        }, separators=(',', ':')))
    except Exception:
        # A user-supplied logging handler must not affect a committed operation.
        return
