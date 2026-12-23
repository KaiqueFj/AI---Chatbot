"""Resolve deterministic and provider intents without granting access to persistence."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from pydantic import ValidationError

from app.observability import events as telemetry
from app.ai.provider import PlannerInputTooLarge
from app.business.tools import planning_business_context, resolve_turn_plan
from app.business.catalog import Catalog, DEFAULT_CATALOG, normalize
from app.business.schedule import ScheduleSettings
from app.booking.temporal import TIME_PREFERENCES, WEEKDAYS, parse_calendar_fields
from app.ai.turn_plan import TurnPlan
from . import parsing
from .slots import BOOKING_CLARIFICATIONS, BOOKING_FIELDS, BOOKING_TIME_FIELDS


@dataclass(frozen=True)
class IntentInterpreter:
    catalog: Catalog
    schedule: ScheduleSettings
    profile_revision: int | None
    mode: str
    greeting: str | None
    whatsapp_format: bool
    today: date
    classify: Callable[[str, str], dict]
    plan: Callable[..., TurnPlan]

    def _profile_fact(self, clause: str) -> dict | None:
        if not self.profile_revision:
            return None
        catalog = self.catalog
        question = clause.rstrip(' .!?')
        if catalog.address and (parsing.ADDRESS_QUESTION.fullmatch(question) or parsing.STREET_QUESTION.fullmatch(question)):
            return {'topic': 'address'}
        if duration := parsing.NAMED_DURATION_QUESTION.fullmatch(question):
            if service := catalog.explicit_service(duration[1]):
                if normalize(catalog.services[service].name) == duration[1]:
                    return {'topic': 'duration', 'service': service}
        return None

    def _business_fact(self, clause: str) -> dict | None:
        catalog = self.catalog
        if fact := self._profile_fact(clause):
            return fact
        if faq := catalog.find_faq(clause):
            return {'faq_answer': faq.answer, 'topic': faq.source, 'service': faq.service}
        for question, answer in parsing.UNKNOWN_POLICY_QUESTIONS:
            if question.fullmatch(clause):
                return {'faq_answer': answer}
        if parsing.PRICE_QUESTION.search(clause) and parsing.DURATION_QUESTION.search(clause):
            service = catalog.explicit_service(clause)
            return ({'topic': 'duration', 'service': service} if service
                    else {'faq_answer': 'De qual serviço você quer saber a duração?'})
        if parsing.BUSINESS_INFO_QUESTION.fullmatch(clause):
            if re.search(r'\b(?:barbeiros|profissionais)\b', clause):
                return {'topic': 'professionals'}
            if 'servicos' in clause:
                return {'topic': 'services'}
            day = re.search(r'\b(' + '|'.join(WEEKDAYS) + r')(?:-feira|s)?\b', clause)
            return {'topic': 'hours', **({'weekday': WEEKDAYS.index(day[1])} if day else {})}
        if parsing.PRICE_QUESTION.search(clause) and not parsing.NEW_BOOKING.match(clause) and not parsing.SLOT_QUESTION.match(clause):
            return {'topic': 'prices', 'service': catalog.explicit_service(clause)}
        return None

    def _combined_questions(self, normalized: str) -> dict | None:
        clauses = [clause.strip(' ,.') for clause in parsing.QUESTION_SPLIT.split(normalized) if clause.strip(' ,.')]
        if len(clauses) < 2:
            return None
        facts, remaining = [], []
        lookup = False
        for clause in clauses:
            if parsing.appointment_lookup_requested([clause]):
                lookup = True
            elif fact := self._business_fact(clause):
                if fact not in facts:
                    facts.append(fact)
            elif ((negated := parsing.NEGATED_LOOKUP.fullmatch(clause))
                  and parsing.appointment_lookup_requested([negated[1]])):
                continue
            elif not parsing.GREETING.fullmatch(clause):
                remaining.append(clause)
        if not facts:
            return None
        result = {'intent': 'info', 'facts': facts, 'lookup': lookup}
        if len(remaining) == 1:
            catalog = self.catalog
            clause = remaining[0]
            if move := parsing.reschedule_terms(clause, catalog, self.today):
                return {**move, 'facts': facts, 'lookup': lookup}
            request = parsing.standalone_booking(clause, catalog, self.today) or parsing.parse_demo(clause, catalog, self.today)
            if request['intent'] == 'book' and (
                parsing.NEW_BOOKING.match(remaining[0]) or parsing.SLOT_QUESTION.match(remaining[0])
                or (request.get('service') and request.get('day'))
            ):
                if parsing.NEW_BOOKING.match(remaining[0]):
                    request['new_booking'] = True
                services = {fact['service'] for fact in facts if fact.get('service')}
                if len(services) == 1 and not request.get('ambiguous_service'):
                    request.setdefault('service', next(iter(services)))
                weekdays = {fact['weekday'] for fact in facts if 'weekday' in fact}
                if len(weekdays) == 1 and 'day' not in request and not request.get('ambiguous_day'):
                    request.update(parse_calendar_fields(WEEKDAYS[next(iter(weekdays))], self.today))
                return {**request, 'facts': facts, 'lookup': lookup}
        if remaining:
            result['clarify_remaining'] = True
        return result

    def interpret(
        self, message: str, *, history: list[dict[str, str]] | None = None, state: dict | None = None,
    ) -> dict:
        normalized = normalize(message)
        if parsing.NEXT_APPOINTMENT_QUERY.fullmatch(normalized):
            telemetry.bypass('deterministic')
            telemetry.intent_result('list', 'deterministic')
            return {'intent': 'list', 'next_only': True}
        if self.mode in {'ollama', 'openai'}:
            return self._interpret_plan(message, normalized, history, state)
        return self._interpret_direct(message, normalized)

    def _interpret_plan(
        self, message: str, normalized: str, history: list[dict[str, str]] | None, state: dict | None,
    ) -> dict:
        catalog = self.catalog
        direct = parsing.reschedule_terms(normalized, catalog, self.today) or parsing.parse_demo(message, catalog, self.today)
        if (state and state.get('reschedule_id') is not None and normalized.startswith('para ')
                and direct['intent'] == 'book'
                and any(key in direct for key in (*BOOKING_TIME_FIELDS, *BOOKING_CLARIFICATIONS))):
            telemetry.bypass('deterministic')
            telemetry.intent_result('book', 'deterministic')
            return direct
        clauses = [clause.strip(' ,.') for clause in parsing.QUESTION_SPLIT.split(normalized) if clause.strip(' ,.')]
        lookup_requested = parsing.appointment_lookup_requested(clauses)
        explicit_lookup = direct['intent'] == 'list'
        # Confirmation is a protocol-like operation and remains deterministic.
        if direct['intent'] == 'confirm':
            direct['move_confirmation'] = re.fullmatch(
                r'(sim|confirmo|confirmar|pode confirmar)[.! ]*', normalized,
            ) is not None
            telemetry.bypass('deterministic')
            telemetry.intent_result('confirm', 'deterministic')
            return direct
        if direct['intent'] == 'handoff':
            telemetry.bypass('deterministic')
            telemetry.intent_result('handoff', 'deterministic')
            return direct
        if direct['intent'] == 'reset':
            telemetry.bypass('deterministic')
            telemetry.intent_result('reset', 'deterministic')
            return direct
        if direct['intent'] == 'greeting' and self.greeting is not None:
            telemetry.bypass('deterministic')
            telemetry.intent_result('greeting', 'deterministic')
            return direct
        combined = self._combined_questions(normalized)
        if combined:
            if combined['intent'] == 'reschedule' or (
                combined['intent'] == 'book' and direct['intent'] not in {'reschedule', 'cancel'}
            ):
                direct = {key: value for key, value in combined.items() if key != 'facts'}
        new_booking = direct['intent'] == 'book' and (
            parsing.NEW_BOOKING.match(normalized) or bool(combined and combined.get('new_booking'))
        )
        if new_booking:
            direct['new_booking'] = True
        if direct.get('ambiguous_service') and (new_booking or not parsing.PRICE_QUESTION.search(normalized)):
            telemetry.bypass('deterministic')
            telemetry.intent_result(direct['intent'], 'deterministic_guard')
            return direct
        booking_evidence = any(key in direct for key in (*BOOKING_FIELDS, *BOOKING_CLARIFICATIONS))
        correcting = bool(state and parsing.BOOKING_CORRECTION.search(normalized))
        availability_without_service = (
            not state and len(clauses) == 1 and not direct.get('service') and 'day' in direct
            and (parsing.AVAILABILITY_DAY_QUESTION.fullmatch(clauses[0]) is not None
                 or (('after' in direct or 'before' in direct)
                     and parsing.AVAILABILITY_WINDOW_QUESTION.match(clauses[0]) is not None))
        )
        service_answer = False
        if (state and 'service' not in state and 'day' in state and len(clauses) == 1
                and ('after' in state or 'before' in state)
                and not any(key in state for key in ('pending_book', 'pending_cancel', 'reschedule_id', 'original'))
                and (service := catalog.services.get(direct.get('service'))) is not None):
            label = re.sub(r'^(?:eu )?(?:quero|queria|prefiro)(?: [ao])? ', '', clauses[0])
            service_answer = catalog.service_key(label) in {
                catalog.service_key(name) for name in (service.name, *service.aliases)
            }
        explicit_booking = direct['intent'] == 'book' and (
            new_booking or direct.get('follow_up')
            or availability_without_service
            or service_answer
            or (booking_evidence and correcting)
            or (direct.get('service') and direct.get('day'))
            or (state and direct.get('time') and direct.get('professional'))
        )
        missing_change = None
        if state and direct['intent'] not in {'reschedule', 'cancel'} and not direct.get('follow_up'):
            missing_change = next((target for target in parsing.CHANGE_TARGET.findall(normalized)
                                   if not any(key in direct for key in parsing.CHANGE_FIELDS[target])), None)
        rejection = {'intent': 'unknown', 'clarify': True, 'discard_draft': True}
        if missing_change:
            rejection['missing_change'] = missing_change
        grounded_facts = []
        contextual_price = False
        fully_grounded = bool(clauses)
        for clause in clauses:
            fact = self._business_fact(clause)
            if fact is None:
                fully_grounded = False
                continue
            fact = {'intent': 'info', **fact}
            if fact not in grounded_facts:
                grounded_facts.append(fact)
        if fully_grounded:
            recovery = {'intent': 'info', 'actions': grounded_facts}
            if len(clauses) == 1 and grounded_facts[0].get('topic') == 'prices':
                service = catalog.services.get(grounded_facts[0].get('service'))
                price_question = parsing.NAMED_PRICE_QUESTION.fullmatch(clauses[0])
                if service and price_question and catalog.service_key(price_question[1]) in {
                    catalog.service_key(label) for label in (service.name, *service.aliases)
                }:
                    telemetry.bypass('deterministic')
                    telemetry.intent_result('info', 'deterministic')
                    return recovery
                contextual_price = bool(price_question and parsing.PRICE_REFERENCE.fullmatch(price_question[1]))
                fully_grounded = service is None and not contextual_price
        elif missing_change:
            recovery = rejection
        elif explicit_lookup:
            recovery = {'intent': 'list'}
        elif direct['intent'] in {'reschedule', 'cancel'}:
            recovery = direct
        elif combined and combined['intent'] == 'info':
            recovery = combined
        elif explicit_booking:
            recovery = {**direct, 'facts': grounded_facts} if grounded_facts else direct
        else:
            recovery = rejection
        try:
            business_context = planning_business_context(catalog, self.schedule)
            plan = self.plan(message, self.mode, history=history, state=state,
                                   business_context=business_context)
        except PlannerInputTooLarge:
            telemetry.intent_result('unknown', 'deterministic_guard')
            return {**rejection, 'input_too_large': True}
        except ValidationError:
            telemetry.intent_result('unknown', 'invalid_plan')
            return recovery
        if fully_grounded:
            telemetry.intent_result('info', 'provider')
            return recovery
        if missing_change:
            return rejection
        resolved = resolve_turn_plan(plan, catalog)
        if contextual_price:
            prices = [action for action in resolved.get('actions', [])
                      if action['intent'] == 'info' and action.get('topic') == 'prices']
            return {'intent': 'info', 'actions': prices} if prices else recovery
        if explicit_lookup:
            return {'intent': 'list'}
        if direct['intent'] in {'reschedule', 'cancel'}:
            # A current explicit operation takes precedence over slot and draft heuristics.
            telemetry.intent_result(direct['intent'], 'provider' if any(
                action['intent'] == direct['intent'] for action in resolved.get('actions', [])
            ) else 'deterministic_guard')
            return {'intent': 'info', 'actions': [*grounded_facts, direct]} if grounded_facts else direct
        if combined and combined['intent'] == 'info':
            telemetry.intent_result('info', 'provider')
            if combined.get('clarify_remaining'):
                topics = {fact.get('topic') for fact in grounded_facts}
                extra_facts = [action for action in resolved.get('actions', [])
                               if action['intent'] == 'info' and action.get('topic') not in topics]
                if extra_facts:
                    return {**combined, 'facts': [*combined['facts'], *extra_facts], 'clarify_remaining': False}
            return combined
        if resolved['intent'] == 'handoff':
            telemetry.intent_result('unknown', 'provider_guard')
            return recovery
        if grounded_facts:
            actions = resolved.setdefault('actions', [])
            fact_keys = {(fact.get('topic'), fact.get('service')) for fact in grounded_facts}
            actions[:] = [action for action in actions if action['intent'] != 'info'
                          or (action.get('topic'), action.get('service')) not in fact_keys]
            actions.extend(grounded_facts)
            if resolved.get('intent') == 'unknown':
                if resolved.get('clarify'):
                    actions.append({'intent': 'unknown', 'clarify': True})
                resolved['intent'] = 'info'
                resolved.pop('clarify', None)
        if resolved.get('intent') == 'unknown':
            telemetry.intent_result('unknown', 'provider_guard')
            return recovery
        actions = resolved.get('actions', [])
        if not lookup_requested:
            actions[:] = [action for action in actions if action['intent'] != 'list']
            if not actions and resolved['intent'] == 'info':
                telemetry.intent_result('unknown', 'provider_guard')
                return recovery
        booking_action = next((action for action in actions
                               if action.get('intent') == 'book'), None)
        if explicit_booking and (booking_action is None or direct.get('follow_up')):
            return recovery
        if (booking_action is None and not grounded_facts
                and (correcting or (state and direct['intent'] == 'book' and booking_evidence))):
            return rejection
        if booking_action is not None:
            # The planner routes the request. Only current-turn evidence supplies booking times.
            for key in (*BOOKING_FIELDS, 'follow_up', 'ordinal'):
                if key in direct:
                    booking_action[key] = direct[key]
                elif key != 'service' or availability_without_service or (state and key in state):
                    booking_action.pop(key, None)
            for key in BOOKING_CLARIFICATIONS:
                if key in direct:
                    booking_action[key] = direct[key]
            if new_booking:
                booking_action['new_booking'] = True
            if not booking_evidence and not new_booking and (correcting or (state and state.get('time'))):
                return rejection
        if any(action.get('clarify') for action in actions):
            if explicit_booking:
                return recovery
            if correcting or not grounded_facts:
                return rejection
        if any(action['intent'] in {'cancel', 'reschedule'} for action in actions):
            return rejection
        telemetry.intent_result(resolved.get('intent', 'unknown'), 'provider')
        return resolved


    def _interpret_direct(self, message: str, normalized: str) -> dict:
        # Only deterministic recognition can authorize a confirmation.
        if combined := self._combined_questions(normalized):
            telemetry.bypass('deterministic')
            telemetry.intent_result(combined['intent'], 'deterministic')
            return combined
        business_question = parsing.BUSINESS_INFO_QUESTION.fullmatch(normalized) is not None
        catalog = self.catalog
        if self.greeting is not None and parsing.GREETING.fullmatch(normalized):
            telemetry.bypass('deterministic')
            telemetry.intent_result('greeting', 'deterministic')
            return {'intent': 'greeting'}
        if fact := self._profile_fact(normalized):
            telemetry.bypass('deterministic')
            telemetry.intent_result('info', 'deterministic')
            return {'intent': 'info', **fact}
        faq = catalog.find_faq(message)
        for question, answer in parsing.UNKNOWN_POLICY_QUESTIONS:
            if question.fullmatch(normalized):
                telemetry.bypass('deterministic')
                telemetry.intent_result('info', 'deterministic')
                return {'intent': 'info', 'faq_answer': faq.answer if faq and faq.answer else answer}
        standalone = parsing.reschedule_terms(normalized, catalog, self.today) or parsing.standalone_booking(normalized, catalog, self.today)
        direct = {'intent': 'info'} if business_question else standalone or parsing.parse_demo(message, catalog, self.today)
        if direct['intent'] == 'book' and parsing.NEW_BOOKING.match(normalized):
            direct['new_booking'] = True
        booking_request = direct['intent'] == 'book' and (
            direct.get('ambiguous_service') or (direct.get('service') and direct.get('day'))
            or re.search(r'\b(?:quero|gostaria de|pode|poderia|vamos) (?:agendar|marcar|reservar)\b', normalized)
        )
        if (faq is not None and not booking_request and not direct.get('follow_up')
                and direct['intent'] not in {'confirm', 'cancel', 'reset', 'list', 'handoff', 'reschedule'}):
            telemetry.bypass('deterministic')
            telemetry.intent_result('info', 'deterministic')
            return {'intent': 'info', 'faq_answer': faq.answer, 'topic': faq.source, 'service': faq.service}
        named_professional = direct.get('professional')
        professional_choice = named_professional and re.fullmatch(
            rf'(?:pode ser )?(?:com )?{re.escape(normalize(named_professional))}[.!? ]*', normalized,
        )
        catalog_request = (catalog is not DEFAULT_CATALOG and direct['intent'] == 'book'
                           and (direct.get('ambiguous_service') or catalog.explicit_service(normalized)
                                is not None or professional_choice))
        explicit_price = direct['intent'] == 'info' and parsing.PRICE_QUESTION.search(normalized)
        if direct['intent'] == 'info' and (self.whatsapp_format or catalog.voice.focused_information):
            fact = self._business_fact(normalized) if self.whatsapp_format else None
            asks_hours = re.search(r'\b(?:funcionamento|abre|abrem|funcionam?|fecham?)\b', normalized) is not None
            if fact and fact.get('topic') in {'duration', 'professionals'}:
                direct.update(fact)
            elif explicit_price and not asks_hours:
                direct.update(topic='prices', service=catalog.explicit_service(normalized))
            elif asks_hours and not explicit_price:
                direct['topic'] = 'hours'
                if business_question and re.search(r'\b(?:abrem?|funcionam?)\b', normalized):
                    day = re.search(r'\b(' + '|'.join(WEEKDAYS) + r')(?:-feira|s)?\b', normalized)
                    if day:
                        direct['weekday'] = WEEKDAYS.index(day[1])
        if (direct['intent'] in ('confirm', 'reset', 'handoff', 'list') or direct.get('follow_up') or direct.get('topic')
                or (direct['intent'] == 'book' and any(key in direct for key in (*TIME_PREFERENCES, 'ambiguous_time')))
                or business_question or standalone is not None or explicit_price or catalog_request or self.mode == 'demo'):
            telemetry.bypass('deterministic')
            telemetry.intent_result(direct['intent'], 'deterministic')
            if direct['intent'] == 'confirm':
                direct['move_confirmation'] = re.fullmatch(r'(sim|confirmo|confirmar|pode confirmar)[.! ]*', normalized) is not None
            return direct

        parsed = self.classify(message, self.mode)
        telemetry.intent_result(parsed['intent'], 'provider')
        if parsed['intent'] == 'list' and direct['intent'] != 'list':
            # Appointment data is exposed only for an explicit current-turn query.
            parsed = {'intent': 'unknown'}
            telemetry.intent_result('unknown', 'provider_guard')
        if parsed['intent'] == 'cancel':
            return direct if direct['intent'] == 'cancel' else {
                'intent': 'cancel', 'appointment_id': parsing.appointment_reference(normalize(message)),
            }
        if parsed['intent'] == 'book':
            booking = parsing.grounded_booking(direct, parsed, normalized)
            if booking.get('service') not in catalog.services:
                booking.pop('service', None)
            return booking
        if parsed['intent'] == 'confirm':
            return {'intent': 'needs_explicit_confirmation'}
        if parsed['intent'] == 'handoff':
            return {'intent': 'clarify_handoff'}
        return parsed
