import re
from datetime import time
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


WEEKDAY_NAMES = ('segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo')


class ScheduleSettings(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    weekdays: tuple[Annotated[int, Field(strict=True, ge=0, le=6)], ...] = (0, 1, 2, 3, 4, 5)
    opens_at: time = time(9)
    closes_at: time = time(20)
    slot_minutes: int = Field(default=30, strict=True, ge=1, le=1440)
    booking_horizon_days: int = Field(default=60, strict=True, ge=0, le=365)

    @field_validator('opens_at', 'closes_at', mode='before')
    @classmethod
    def validate_time(cls, value: object) -> time:
        if not isinstance(value, str) or not re.fullmatch(r'[0-9]{2}:[0-9]{2}', value):
            raise ValueError('expected local time in HH:MM format')
        return time.fromisoformat(value)

    @model_validator(mode='after')
    def validate_schedule(self) -> Self:
        if not self.weekdays or len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError('weekdays must contain distinct days')
        if self.opens_at >= self.closes_at:
            raise ValueError('opens_at must be earlier than closes_at')
        return self

    @property
    def hours(self) -> str:
        weekdays = sorted(self.weekdays)
        names = [WEEKDAY_NAMES[day] for day in weekdays]
        if len(names) > 2 and weekdays[-1] - weekdays[0] == len(names) - 1:
            days = f'{names[0]} a {names[-1]}'
        elif len(names) == 1:
            days = names[0]
        else:
            days = f"{', '.join(names[:-1])} e {names[-1]}"
        opening = self.opens_at.strftime('%Hh%M').removesuffix('00')
        closing = self.closes_at.strftime('%Hh%M').removesuffix('00')
        return f'{days.capitalize()}, {opening} às {closing}'


def load_schedule(path: str | None) -> ScheduleSettings:
    if not path:
        return ScheduleSettings()
    try:
        contents = Path(path).read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError) as exc:
        raise ValueError('Could not read BUSINESS_SCHEDULE_PATH as UTF-8 JSON') from exc
    try:
        return ScheduleSettings.model_validate_json(contents)
    except ValidationError as exc:
        details = ', '.join(
            f"{'.'.join(map(str, error['loc'])) or 'schedule'} ({error['type']})"
            for error in exc.errors(include_input=False)
        )
        raise ValueError(f'Invalid BUSINESS_SCHEDULE_PATH configuration: {details}') from None
