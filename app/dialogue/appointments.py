"""Appointment decisions share the caller's transaction and proposal checks."""

from datetime import datetime
from typing import TYPE_CHECKING

from pydantic import ValidationError

from app.observability import events as telemetry
from app.booking.store import BookingError
from app.business.catalog import BookingTerms, normalize
from app.persistence.database import DatabaseConnection
from app.dialogue.replies import confirmation_prompt, whatsapp_list
from app.booking.temporal import TIME_PREFERENCES, within_time_preferences
from .slots import (
    BOOKING_CLARIFICATIONS, BOOKING_TIME_FIELDS, MAX_OFFERED_SLOTS, PROPOSAL_SLOT_FIELDS,
    appointment_snapshot,
)

if TYPE_CHECKING:
    from ..agent import Agent


def start_reschedule(
    agent: "Agent", customer_id: str, parsed: dict, state: dict, *, db: DatabaseConnection | None,
    current_time: datetime,
) -> str:
    state.clear()
    if parsed.get('ambiguous_target'):
        return 'Qual agendamento você quer alterar? Informe o número, como em “reagendar #1”.'
    appointment_id = parsed.get('appointment_id')
    if appointment_id is not None:
        found = agent.store.future_appointment(customer_id, appointment_id, db=db)
    else:
        day = parsed.get('appointment_day')
        if day == 'invalid':
            return 'Informe a data do agendamento ou use “reagendar #” seguido do número.'
        candidates = [
            row for row in agent.store.list(customer_id, db=db)
            if row['status'] == 'confirmed' and row['start_at'] > current_time.isoformat()
            and (not day or row['start_at'].startswith(day + 'T'))
        ]
        if len(candidates) > 1:
            telemetry.conversation_event('clarification')
            return 'Qual agendamento quer alterar? Use “reagendar #” seguido do número.\n' + '\n'.join(
                ('- ' if agent.whatsapp_format else '') + agent.describe(row) for row in candidates[:10]
            )
        found = candidates[0] if candidates else None
    if found is None:
        return 'Não encontrei um agendamento futuro confirmado para alterar. Consulte “meus agendamentos”.'
    state.update({
        'reschedule_id': found['id'], 'service': found['service'], 'professional': found['professional'],
        'original': appointment_snapshot(found),
    })
    if any(key in parsed for key in (*BOOKING_TIME_FIELDS, *BOOKING_CLARIFICATIONS, 'professional')):
        requested_change = {'intent': 'book'}
        for key in (*BOOKING_TIME_FIELDS, *BOOKING_CLARIFICATIONS, 'professional'):
            if key in parsed:
                requested_change[key] = parsed[key]
        return agent._apply(customer_id, requested_change, state, db=db)
    return f'Vamos alterar {agent.describe(found)}. Para qual dia e horário você quer mudar?'


def propose_cancellation(
    agent: "Agent", customer_id: str, parsed: dict, state: dict, *, db: DatabaseConnection | None,
) -> str:
    voice = agent.store.catalog.voice
    appointment_id=parsed.get('appointment_id')
    if not isinstance(appointment_id, int) or isinstance(appointment_id, bool):
        telemetry.conversation_event('clarification')
        return 'Informe o número do agendamento: cancelar 1. Use “meus agendamentos” para consultar.'
    found = agent.store.future_appointment(customer_id, appointment_id, db=db)
    if not found: return 'Não encontrei um agendamento futuro confirmado com esse número.'
    state['pending_cancel'] = {'operation': 'cancel', 'original': appointment_snapshot(found)}
    telemetry.confirmation_result('required')
    return confirmation_prompt('Cancelar', agent.describe(found), voice.cancellation_proposal)


def confirm_proposal(
    agent: "Agent", customer_id: str, parsed: dict, state: dict, *, db: DatabaseConnection | None,
) -> str:
    catalog = agent.store.catalog
    voice = catalog.voice
    if 'pending_cancel' in state:
        proposal = state.pop('pending_cancel')
        if 'pending_book' in state or not isinstance(proposal, dict) or proposal.get('operation') != 'cancel':
            return agent._reject_proposal(state)
        original = proposal.get('original')
        try:
            with agent.store.connect(write=True, db=db) as transaction:
                if agent._proposal_target(customer_id, original, db=transaction) is None:
                    return agent._reject_proposal(state)
                agent.store.cancel(customer_id, original['id'], db=transaction)
        except BookingError as exc:
            telemetry.confirmation_result('rejected')
            return str(exc)
        except Exception:
            telemetry.confirmation_result('storage_error')
            raise
        state.clear()
        telemetry.confirmation_result('success')
        return voice.cancellation_success or 'Agendamento cancelado.'
    proposal = state.get('pending_book')
    if not proposal:
        telemetry.confirmation_result('no_proposal')
        telemetry.conversation_event('clarification')
        return 'Ainda não há um agendamento para confirmar. Qual serviço deseja?'
    moving_id = state.get('reschedule_id')
    operation = 'reschedule' if moving_id is not None else 'book'
    if (not isinstance(proposal, dict) or proposal.get('operation') != operation
            or any(not isinstance(proposal.get(key), str) or proposal[key] != state.get(key)
                   for key in PROPOSAL_SLOT_FIELDS)
            or proposal.get('original') != state.get('original')
            or (operation == 'book' and 'original' in state)):
        return agent._reject_proposal(state)
    if operation == 'reschedule' and not parsed.get('move_confirmation'):
        telemetry.conversation_event('clarification')
        return 'Para alterar o agendamento, responda “sim” para confirmar.'
    if (agent.store.business_profile_revision
            and proposal.get('profile_revision', 0) != agent.store.business_profile_revision):
        return agent._reject_proposal(state)
    state.pop('pending_book')
    try:
        if operation == 'reschedule':
            original = proposal.get('original')
            if not isinstance(original, dict) or original.get('id') != moving_id:
                return agent._reject_proposal(state)
            with agent.store.connect(write=True, db=db) as transaction:
                if agent._proposal_target(customer_id, original, db=transaction) is None:
                    return agent._reject_proposal(state)
                appointment = agent.store.reschedule(
                    customer_id, moving_id, proposal['day'], proposal['professional'], proposal['time'],
                    original_start=original['start_at'], original_professional=original['professional'],
                    db=transaction,
                )
        else:
            try:
                quote = BookingTerms.model_validate(proposal.get('quote'))
            except ValidationError:
                return agent._reject_proposal(state)
            appointment = agent.store.book(
                customer_id, proposal['service'], proposal['day'], proposal['professional'], proposal['time'],
                quote=quote, db=db,
            )
    except BookingError as exc:
        state.pop('time', None)
        telemetry.confirmation_result('rejected')
        return str(exc) + ' Informe outro horário.'
    except Exception:
        telemetry.confirmation_result('storage_error')
        raise
    state.clear()
    if operation == 'book':
        title = voice.booking_success or 'Agendamento confirmado!'
    else:
        title = voice.reschedule_success or 'Agendamento alterado!'
    telemetry.confirmation_result('success')
    if agent.whatsapp_format:
        start = appointment['start_at']
        service_name = catalog.service_name(appointment['service'])
        return (f"*{title}*\nAgendamento de {service_name} para {agent.date_label(start[:10])} às {start[11:16]}.\n"
                f"- Profissional: {appointment['professional']}\n- Valor: R$ {appointment['price']}\n"
                f"- Agendamento: #{appointment['id']}")
    return title + '\n' + agent.describe(appointment)


def prepare_booking(
    agent: "Agent", customer_id: str, parsed: dict, state: dict, *, db: DatabaseConnection | None,
    offered: list[dict[str, str]], proposed_time: str | None,
) -> str:
    catalog = agent.store.catalog
    voice = catalog.voice
    if parsed.get('ambiguous_service'):
        if 'reschedule_id' not in state:
            state.pop('service', None)
        state.pop('time', None)
        telemetry.conversation_event('clarification')
        return 'Você mencionou mais de um serviço. Qual serviço ou pacote você prefere?'
    moving = None
    if 'reschedule_id' in state or 'original' in state:
        moving = agent._proposal_target(customer_id, state.get('original'), db=db)
        if moving is None or moving['id'] != state.get('reschedule_id') or moving['service'] != state.get('service'):
            state.clear()
            return 'O agendamento original não está mais disponível para alteração. Envie um novo pedido.'
        if parsed.get('service') and parsed['service'] != moving['service']:
            return 'A alteração mantém o serviço original. Informe outro dia ou horário, ou diga “recomeçar”.'
    follow_up = parsed.get('follow_up')
    selected = None
    before = None
    excluded = None
    if follow_up == 'ordinal':
        ordinal = parsed['ordinal']
        if not 1 <= ordinal <= len(offered):
            state.pop('time', None)
            telemetry.conversation_event('clarification')
            return 'Não encontrei essa opção na lista. Informe o dia e o horário que prefere.'
        selected = offered[ordinal - 1]
        state['time'] = selected['time']
    elif follow_up == 'reject_time':
        state.pop('time', None)
        if proposed_time is None:
            telemetry.conversation_event('clarification')
            return 'Qual horário você quer trocar? Informe o dia e o horário que prefere.'
        excluded = proposed_time
        telemetry.conversation_event('recovery')
    elif follow_up == 'earlier':
        state.pop('time', None)
        before = proposed_time or (offered[0]['time'] if offered else None)
        if before is None:
            telemetry.conversation_event('clarification')
            return 'Qual horário devo usar como referência? Informe o dia e o horário que prefere.'
        state.pop('after', None)
        state.pop('after_exclusive', None)
        telemetry.conversation_event('recovery')
    elif follow_up == 'any_professional':
        state.pop('professional', None)
    elif follow_up == 'same_professional':
        professional = agent.store.last_past_professional(customer_id, db=db)
        if professional is None:
            state.pop('professional', None)
            telemetry.conversation_event('clarification')
            return 'Não encontrei um profissional de um agendamento anterior. Qual profissional você prefere?'
        state['professional'] = professional
    elif follow_up in ('clarify_repeat', 'clarify_professional'):
        state.pop('time', None)
        telemetry.conversation_event('clarification')
        if follow_up == 'clarify_professional':
            return 'Você quer manter o profissional da conversa atual ou marcar com o profissional da última vez?'
        return 'Você quer repetir o mesmo serviço ou marcar com o mesmo profissional?'
    if any(k in parsed for k in ('day', 'service', 'ambiguous_day', 'ambiguous_time', *TIME_PREFERENCES)):
        state.pop('time', None)
    if parsed.get('time') or parsed.get('ambiguous_time'):
        for key in TIME_PREFERENCES:
            state.pop(key, None)
    for k in ('service','day','professional','time'):
        v=parsed.get(k)
        if isinstance(v,str) and v: state[k]=v
    state.update({key: parsed[key] for key in TIME_PREFERENCES if key in parsed})
    if parsed.get('ambiguous_day'):
        state.pop('day', None)
        telemetry.conversation_event('clarification')
        return 'Qual dia você prefere? Pode informar uma data no formato DD/MM.'
    if parsed.get('ambiguous_time'):
        telemetry.conversation_event('clarification')
        return 'Pode informar um horário, ou um intervalo como “entre 10h e 12h”, no formato de 24 horas?'
    minimum, maximum = state.get('after'), state.get('before')
    if minimum and maximum and (minimum > maximum or (
        minimum == maximum and (state.get('after_exclusive') or not state.get('before_inclusive'))
    )):
        telemetry.conversation_event('clarification')
        return 'Os limites de horário não coincidem. Qual intervalo funciona para você?'
    if moving is None and state.get('service') not in catalog.services:
        state.pop('service', None)
        telemetry.conversation_event('clarification')
        if agent.whatsapp_format:
            options = whatsapp_list('Serviços', (service.name for service in catalog.services.values()))
            return f'{voice.ask_service or "Qual serviço deseja?"}\n{options}'
        names = ', '.join(service.name for service in catalog.services.values())
        if voice.ask_service:
            return f'{voice.ask_service}\nServiços: {names}.'
        return f'Qual serviço deseja? Temos {names}.'
    if not state.get('day'):
        telemetry.conversation_event('clarification')
        return voice.ask_day or 'Para qual dia? Pode dizer hoje, amanhã ou uma data (DD/MM).'
    if state.get('professional'):
        professional = catalog.professional(state['professional'])
        if professional is None:
            state.pop('professional', None)
            telemetry.conversation_event('clarification')
            if agent.whatsapp_format:
                options = whatsapp_list('Profissionais', catalog.professionals)
                return f'{voice.ask_professional or "Qual profissional prefere?"}\n{options}'
            professionals = ' e '.join(catalog.professionals)
            if voice.ask_professional:
                return f'{voice.ask_professional}\nProfissionais: {professionals}.'
            return f'Temos {professionals}. Qual profissional prefere?'
        state['professional'] = professional
    try:
        slots = agent.store.available(
            state['service'], state['day'], state.get('professional'),
            state.get('after'), customer_id=customer_id, db=db,
            exclude_id=moving['id'] if moving else None,
            duration=agent.store.duration(moving) if moving else None,
        )
    except BookingError as exc:
        state.pop('day', None)
        return str(exc) + ' Para qual data você quer consultar?'
    slots = [slot for slot in slots if within_time_preferences(slot['time'], state)]
    if moving and state['day'] == moving['start_at'][:10]:
        slots = [slot for slot in slots if (slot['time'], slot['professional']) !=
                 (moving['start_at'][11:16], catalog.professional(moving['professional']))]
    if before is not None:
        slots = [slot for slot in slots if slot['time'] < before]
    if excluded is not None:
        slots = [slot for slot in slots if slot['time'] != excluded]
    if state.get('time'):
        choices = [slot for slot in slots if slot['time'] == state['time']]
        if selected is not None:
            choices = [slot for slot in choices if normalize(slot['professional']) == normalize(selected['professional'])]
        if len(choices) > 1 and follow_up != 'any_professional':
            telemetry.conversation_event('clarification')
            offered_choices = choices[:MAX_OFFERED_SLOTS]
            state['offered_slots'] = offered_choices
            context = f"{catalog.service_name(state['service'])} em {agent.date_label(state['day'])}"
            if agent.whatsapp_format:
                options = whatsapp_list('Profissionais disponíveis', (slot['professional'] for slot in offered_choices))
                return f'{context}. {voice.ask_professional or "Qual profissional prefere?"}\n{options}'
            professionals = ' e '.join(slot['professional'] for slot in offered_choices)
            if voice.ask_professional:
                return f'{context}. {voice.ask_professional}\nDisponíveis nesse horário: {professionals}.'
            return f'{context}. Nesse horário temos {professionals}. Qual prefere?'
        if choices:
            slot = choices[0]
            state['professional'] = slot['professional']
            proposal = {key: state[key] for key in PROPOSAL_SLOT_FIELDS}
            if agent.store.business_profile_revision:
                proposal['profile_revision'] = agent.store.business_profile_revision
            telemetry.confirmation_result('required')
            if moving:
                state['pending_book'] = {**proposal, 'operation': 'reschedule', 'original': state['original'].copy()}
                details = (f"#{moving['id']} de {agent.date_label(moving['start_at'][:10])} às {moving['start_at'][11:16]} "
                           f"com {moving['professional']} para {agent.date_label(state['day'])} às {slot['time']} "
                           f"com {slot['professional']}")
                return confirmation_prompt('Alterar', details, voice.reschedule_proposal)
            service = catalog.services[state['service']]
            state['pending_book'] = {**proposal, 'operation': 'book', 'quote': service.terms().model_dump()}
            details = (f"{service.name} com {slot['professional']} no dia {agent.date_label(state['day'])} às {slot['time']}, "
                       f"por R$ {service.price} ({service.minutes} min)")
            return confirmation_prompt('Confirmar', details, voice.booking_proposal)
        state.pop('time', None)
        if follow_up == 'same_professional':
            state.pop('professional', None)
            telemetry.conversation_event('clarification')
            return 'Esse profissional não está disponível nesse horário. Você prefere outro profissional ou outro horário?'
        if selected is not None:
            telemetry.conversation_event('recovery')
        return 'Esse horário não está disponível. ' + agent.show_slots(slots, state)
    return agent.show_slots(slots, state)
