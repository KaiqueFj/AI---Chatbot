"""Shared booking fields and validation of previously offered choices."""

import re

from app.booking.temporal import TIME_PREFERENCES


BOOKING_TIME_FIELDS = ('day', 'time', *TIME_PREFERENCES)
BOOKING_FIELDS = ('service', 'professional', *BOOKING_TIME_FIELDS)
PROPOSAL_SLOT_FIELDS = ('service', 'day', 'professional', 'time')
APPOINTMENT_SNAPSHOT_FIELDS = ('id', 'service', 'start_at', 'end_at', 'professional', 'price')
BOOKING_CLARIFICATIONS = ('ambiguous_service', 'ambiguous_day', 'ambiguous_time')
MAX_OFFERED_SLOTS = 10
MAX_WHATSAPP_SLOTS = 6


def offered_slots(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list) or len(value) > MAX_OFFERED_SLOTS:
        return []
    for slot in value:
        if not (
            isinstance(slot, dict)
            and isinstance(slot.get('professional'), str)
            and isinstance(slot.get('time'), str)
            and re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', slot['time'])
        ):
            return []
    return value


def appointment_snapshot(appointment: dict) -> dict:
    return {key: appointment[key] for key in APPOINTMENT_SNAPSHOT_FIELDS}
