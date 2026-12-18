"""Bounded, untrusted natural-language interpretation for one conversation turn."""

from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator


ActionKind = Literal[
    'greeting', 'business_info', 'catalog', 'prices', 'professionals', 'availability',
    'appointment_lookup', 'book', 'reschedule', 'cancel', 'human_assistance', 'clarify',
]
FollowUp = Literal[
    'ordinal', 'reject_time', 'earlier', 'same_professional', 'any_professional',
    'clarify_repeat', 'clarify_professional',
]
SLOT_FIELDS = (
    'service', 'day', 'professional', 'time', 'after', 'after_exclusive',
    'before', 'before_inclusive', 'excluded_time', 'follow_up', 'ordinal',
)
ACTION_FIELDS = {
    'greeting': (), 'business_info': ('topic', 'day', 'weekday'), 'catalog': ('service',),
    'prices': ('service',), 'professionals': (), 'availability': SLOT_FIELDS,
    'book': SLOT_FIELDS, 'appointment_lookup': (),
    'reschedule': ('appointment_id', 'appointment_day', 'day', 'professional', 'time'),
    'cancel': ('appointment_id',), 'human_assistance': (), 'clarify': (),
}


class TurnAction(BaseModel):
    """A constrained interpretation, never an executable database operation."""

    model_config = ConfigDict(extra='forbid')

    kind: ActionKind
    topic: Literal['hours', 'address', 'general'] | None = None
    weekday: StrictInt | None = Field(default=None, ge=0, le=6)
    service: str | None = Field(default=None, min_length=1, max_length=80)
    day: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    professional: str | None = Field(default=None, min_length=1, max_length=80)
    time: str | None = Field(default=None, pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    after: str | None = Field(default=None, pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    after_exclusive: StrictBool | None = None
    before: str | None = Field(default=None, pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    before_inclusive: StrictBool | None = None
    excluded_time: str | None = Field(default=None, pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    appointment_id: StrictInt | None = Field(default=None, gt=0, le=2**63 - 1)
    appointment_day: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    follow_up: FollowUp | None = None
    ordinal: StrictInt | None = Field(default=None, ge=1, le=10)

    @field_validator('day', 'appointment_day')
    @classmethod
    def valid_date(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)
        return value

    @model_validator(mode='after')
    def arguments_match_action(self) -> Self:
        if any(getattr(self, name) is not None for name in self.model_fields_set - set(ACTION_FIELDS[self.kind]) - {'kind'}):
            raise ValueError('arguments do not apply to this action')
        if (self.ordinal is not None) != (self.follow_up == 'ordinal'):
            raise ValueError('ordinal and its follow-up must be supplied together')
        if ((self.after_exclusive is not None and self.after is None)
                or (self.before_inclusive is not None and self.before is None)):
            raise ValueError('a boundary flag requires its time')
        if self.time is not None and any((self.after, self.before, self.excluded_time)):
            raise ValueError('use an exact time or time preferences')
        if self.kind == 'business_info' and (self.day or self.weekday is not None) and self.topic != 'hours':
            raise ValueError('business dates apply to opening hours only')
        return self


class TurnPlan(BaseModel):
    model_config = ConfigDict(extra='forbid')

    actions: list[TurnAction] = Field(min_length=1, max_length=4)

    @classmethod
    def provider_schema(cls, *, strict: bool = False) -> dict:
        """Expose only applicable fields in each action shape to constrained decoders."""
        schema = cls.model_json_schema()
        properties = schema.pop('$defs')['TurnAction']['properties']
        kinds_by_fields: dict[tuple[str, ...], list[str]] = {}
        for kind, fields in ACTION_FIELDS.items():
            # A catalog lists services. Use the explicit prices action for a single service.
            kinds_by_fields.setdefault(() if kind == 'catalog' else fields, []).append(kind)
        variants = []
        for fields, kinds in kinds_by_fields.items():
            variant = {'kind': {'type': 'string', 'enum': kinds}}
            for field in fields:
                # Omission means no change. Null carries no separate meaning.
                options = properties[field]['anyOf']
                if strict and field == 'appointment_id':
                    integer, absent = options
                    options = [{key: value for key, value in integer.items() if key != 'exclusiveMinimum'}
                               | {'minimum': 1}, absent]
                variant[field] = {'anyOf': options} if strict else next(
                    option for option in options if option['type'] != 'null'
                )
            if not strict and kinds == ['business_info']:
                variants.append({
                    'type': 'object', 'additionalProperties': False, 'required': ['kind', 'topic'],
                    'properties': {'kind': variant['kind'], 'topic': {'type': 'string', 'enum': ['address', 'general']}},
                })
                variant['topic'] = {'type': 'string', 'enum': ['hours']}
                variants.append({'type': 'object', 'properties': variant, 'required': ['kind', 'topic'],
                                 'additionalProperties': False})
                continue
            variants.append({'type': 'object', 'properties': variant, 'required': list(variant) if strict else ['kind'],
                             'additionalProperties': False})
        schema['properties']['actions']['items'] = {'anyOf': variants}
        return schema

    @model_validator(mode='after')
    def bounded_mutation(self) -> Self:
        stateful = {'availability', 'book', 'reschedule', 'cancel', 'human_assistance'}
        if sum(action.kind in stateful for action in self.actions) > 1:
            raise ValueError('a turn may contain at most one stateful action')
        if any(action.kind == 'human_assistance' for action in self.actions) and len(self.actions) > 1:
            raise ValueError('human assistance must be requested on its own')
        return self
