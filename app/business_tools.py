"""Allowlisted mapping from validated TurnPlans to existing domain operations."""

from .catalog import Catalog
from .schedule import ScheduleSettings
from .turn_plan import TurnPlan


def planning_business_context(catalog: Catalog, schedule: ScheduleSettings, *, message: str | None = None) -> dict:
    # The application still resolves every alias. Only send relevant ones to the planner.
    mentioned = catalog.service_key(message) if message is not None else None
    return {
        'services': [
            {'id': key, 'name': service.name,
             'aliases': tuple(dict.fromkeys(alias for alias in service.aliases if alias not in (key, service.name)
                                            and (mentioned is None or catalog.service_key(alias) in mentioned)))}
            for key, service in catalog.services.items()
        ],
        'professionals': catalog.professionals,
        'opening_hours': schedule.hours,
        'open_weekdays': schedule.weekdays,
    }


def resolve_turn_plan(plan: TurnPlan, catalog: Catalog) -> dict:
    """Ground actions in configured records; the caller supplies authenticated identity."""
    actions: list[dict] = []
    terminal_count = 0
    for action in plan.actions:
        kind = action.kind
        if kind in {'catalog', 'prices', 'professionals', 'business_info'}:
            topic = {
                'catalog': 'prices' if action.service else 'services',
                'prices': 'prices', 'professionals': 'professionals',
                'business_info': action.topic or 'general',
            }[kind]
            fact = {'intent': 'info', 'topic': topic}
            if action.weekday is not None:
                fact['weekday'] = action.weekday
            if action.service:
                fact['service'] = (action.service if action.service in catalog.services
                                   else catalog.explicit_service(action.service))
                if fact['service'] is None:
                    return {'intent': 'unknown', 'clarify': True}
            if topic == 'hours' and action.day:
                # The deterministic renderer only answers weekday facts. Resolve ISO date locally.
                from datetime import date
                fact['weekday'] = date.fromisoformat(action.day).weekday()
            actions.append(fact)
            continue

        mapping = {
            'greeting': {'intent': 'greeting'},
            'appointment_lookup': {'intent': 'list'},
            'availability': {'intent': 'book'},
            'book': {'intent': 'book'},
            'reschedule': {'intent': 'reschedule'},
            'cancel': {'intent': 'cancel'},
            'human_assistance': {'intent': 'handoff'},
            'clarify': {'intent': 'unknown', 'clarify': True},
        }
        resolved = mapping[kind].copy()
        if action.service:
            service = (action.service if action.service in catalog.services
                       else catalog.explicit_service(action.service))
            if service is None:
                return {'intent': 'unknown', 'clarify': True}
            resolved['service'] = service
        if action.professional:
            professional = catalog.professional(action.professional)
            if professional is None:
                return {'intent': 'unknown', 'clarify': True}
            resolved['professional'] = professional
        for name in ('day', 'appointment_day', 'time', 'after', 'after_exclusive', 'before', 'before_inclusive',
                     'excluded_time', 'appointment_id', 'follow_up', 'ordinal'):
            value = getattr(action, name)
            if value is not None:
                resolved[name] = value
        terminal_count += int(resolved['intent'] not in {'greeting'})
        if terminal_count > 1:
            return {'intent': 'unknown', 'clarify': True}
        actions.append(resolved)

    if not actions:
        return {'intent': 'unknown', 'clarify': True}
    if len(actions) == 1 and actions[0]['intent'] == 'handoff':
        return actions[0]
    return {'intent': 'info', 'actions': actions}
