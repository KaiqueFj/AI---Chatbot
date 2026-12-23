"""Pure date and time parsing for normalized Brazilian Portuguese requests."""

import re
from datetime import date, timedelta

from app.business.catalog import normalize


WEEKDAYS = ('segunda', 'terca', 'quarta', 'quinta', 'sexta', 'sabado', 'domingo')

SPOKEN_HOURS = {
    'uma': 1, 'duas': 2, 'tres': 3, 'quatro': 4, 'cinco': 5, 'seis': 6,
    'sete': 7, 'oito': 8, 'nove': 9, 'dez': 10, 'onze': 11, 'doze': 12,
    'treze': 13, 'quatorze': 14, 'catorze': 14, 'quinze': 15,
    'dezesseis': 16, 'dezessete': 17, 'dezoito': 18, 'dezenove': 19, 'vinte': 20,
}
SPOKEN_MINUTES = {'meia': 30, 'quinze': 15, 'quarenta e cinco': 45}
SPOKEN_TIME = re.compile(
    r'(?:^|\b(?:as|das|pelas|depois|dps|apos)\s+)'
    rf'(?P<hour>{"|".join(SPOKEN_HOURS)})\b'
    r'(?: horas?)?'
    rf'(?: e (?P<minute>{"|".join(SPOKEN_MINUTES)})\b)?'
    r'(?! e\b)(?: (?:da|de) (?P<period>manha|tarde|noite|madrugada)\b)?'
)


NUMERIC_TIME = re.compile(
    r'\b(?P<hour>[01]?\d|2[0-3])(?:[:h](?P<minute>[0-5]\d)|h)\b'
    r'(?: (?:da|de) (?P<period>manha|tarde|noite|madrugada)\b)?'
)
LOWER_TIME = re.compile(r'\b(depois|dps|apos|a partir)(?: das| as| de)?\s*$')
UPPER_TIME = re.compile(r'\b(antes|ate)(?: das| as| de)?\s*$')
EXCLUDED_TIME = re.compile(r'\b(?:menos|exceto|nao (?:quero|pode ser))(?: as| pelas)?\s*$')
TIME_PREFERENCES = ('after', 'after_exclusive', 'before', 'before_inclusive', 'excluded_time')
UNRESOLVED_CLOCK = re.compile(
    r'\b(?:entre|antes|ate|depois|dps|apos|a partir|menos|exceto)(?: das| as| de)?\s+'
    rf'(?:\d{{1,2}}h?|{"|".join(SPOKEN_HOURS)})\b'
)


def _clock_value(match: re.Match[str], *, spoken: bool = False) -> str | None:
    if spoken:
        hour, minute = SPOKEN_HOURS[match['hour']], SPOKEN_MINUTES.get(match['minute'], 0)
    else:
        hour, minute = int(match['hour']), int(match['minute'] or 0)
    period = match['period']
    if ((spoken and hour <= 12 and not period) or (hour >= 12 and period == 'manha')
            or (hour > 12 and period == 'madrugada')):
        return None
    if hour == 12 and period in ('noite', 'madrugada'):
        hour = 0
    elif hour < 12 and period in ('tarde', 'noite'):
        hour += 12
    return f'{hour:02}:{minute:02}'


def clock_fields(message: str, professionals: tuple[str, ...] = ()) -> dict[str, str | bool]:
    # Transcriptions can spell out the hour unit. Require an explicit clock marker to avoid matching durations.
    message = re.sub(r'(?<=\bas )(\d{1,2}) horas?\b(?! e )', r'\1h', message)
    numeric = list(NUMERIC_TIME.finditer(message))
    spoken = SPOKEN_TIME.search(message) if not numeric else None
    if spoken and spoken.start('hour') == 0:
        names = '|'.join(re.escape(normalize(name)) for name in professionals)
        if not re.fullmatch(rf'(?: com (?:{names}))?[.!? ]*', message[spoken.end():]):
            spoken = None

    if not numeric and spoken is None:
        if re.fullmatch(r'\d{1,2}', message) and int(message) < 24:
            return {'time': f'{int(message):02}:00'}
        if UNRESOLVED_CLOCK.search(message):
            return {'ambiguous_time': True}
        periods = set(re.findall(r'\b(?:a|de|da|pela) (manha|tarde|noite)\b', message))
        if len(periods) > 1 or re.search(r'\b(?:nao|menos|exceto) (?:a|de|da|pela) (?:manha|tarde|noite)\b', message):
            return {'ambiguous_time': True}
        if periods == {'manha'}:
            return {'before': '12:00'}
        if periods == {'tarde'}:
            return {'after': '12:00', 'before': '18:00'}
        if periods == {'noite'}:
            return {'after': '18:00'}
        return {}

    matches = numeric if numeric else [spoken]
    constraints: dict[str, str | bool] = {}
    previous_end = 0
    for match in matches:
        value = _clock_value(match, spoken=spoken is not None)
        if value is None:
            return {'ambiguous_time': True}
        prefix = message[previous_end:match.start('hour')]
        previous_end = match.end()
        if EXCLUDED_TIME.search(prefix):
            field = 'excluded_time'
        elif lower := LOWER_TIME.search(prefix):
            field = 'after'
            constraints['after_exclusive'] = lower[1] != 'a partir'
        elif upper := UPPER_TIME.search(prefix):
            field = 'before'
            constraints['before_inclusive'] = upper[1] == 'ate'
        elif re.search(r'\bentre\s*$', prefix):
            field = 'after'
            constraints['after_exclusive'] = False
        elif 'after' in constraints and re.fullmatch(r'\s+e\s+', prefix) and re.search(
            r'\bentre\s*$', message[:matches[0].start('hour')]
        ):
            field = 'before'
            constraints['before_inclusive'] = True
        else:
            field = 'time'
        if field in constraints:
            return {'ambiguous_time': True}
        constraints[field] = value

    lower, upper = constraints.get('after'), constraints.get('before')
    incomplete_range = re.search(r'\bentre\s*$', message[:matches[0].start('hour')]) and not upper
    if (incomplete_range or (lower and upper and lower >= upper)
            or ('time' in constraints and any(key in constraints for key in TIME_PREFERENCES))):
        return {'ambiguous_time': True}
    return constraints


def within_time_preferences(clock: str, state: dict) -> bool:
    minimum, maximum = state.get('after'), state.get('before')
    return (
        (not minimum or clock > minimum or (clock == minimum and not state.get('after_exclusive')))
        and (not maximum or clock < maximum or (clock == maximum and state.get('before_inclusive')))
        and clock != state.get('excluded_time')
    )


def parse_calendar_fields(message: str, today: date) -> dict[str, str | bool]:
    references = list(re.finditer(
        rf'\b(?:depois de amanha|amanha|hoje|hj|{"|".join(WEEKDAYS)})\b'
        r'|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}(?:/\d{4})?\b',
        message,
    ))
    if not references:
        return {}
    match = references[0]
    if len(references) > 1 or re.search(r'\bnao (?:quero |pode ser )?$', message[:match.start()]):
        return {'ambiguous_day': True}

    value = match[0]
    offsets = {'hoje': 0, 'hj': 0, 'amanha': 1, 'depois de amanha': 2}
    if value in offsets:
        return {'day': (today + timedelta(days=offsets[value])).isoformat()}
    if value in WEEKDAYS:
        offset = (WEEKDAYS.index(value) - today.weekday()) % 7
        if offset == 0 and re.search(r'\bproxim[oa]\b', message):
            offset = 7
        return {'day': (today + timedelta(days=offset)).isoformat()}

    if '/' not in value:
        return {'day': value}
    day, month, *year = map(int, value.split('/'))
    try:
        return {'day': date(year[0] if year else today.year, month, day).isoformat()}
    except ValueError:
        return {'day': 'invalid'}
