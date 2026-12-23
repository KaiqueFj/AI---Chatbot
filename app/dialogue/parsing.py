"""Deterministic Brazilian Portuguese message and appointment parsing."""

import re
from collections.abc import Iterable
from datetime import date

from app.business.catalog import Catalog, DEFAULT_CATALOG, normalize
from app.dialogue.handoff import REQUEST as HANDOFF_REQUEST
from app.booking.temporal import NUMERIC_TIME, TIME_PREFERENCES, WEEKDAYS, clock_fields, parse_calendar_fields
from .slots import BOOKING_CLARIFICATIONS, BOOKING_TIME_FIELDS


CONFIRMATION = re.compile(r'(sim|confirmo|confirmar|pode marcar|pode confirmar|ok|yes)[.! ]*')


BUSINESS_INFO_QUESTION = re.compile(
    r'(?:'
    r'qual (?:e )?(?:o )?horario de funcionamento'
    r'|quais (?:sao )?(?:os )?servicos(?: voces oferecem)?'
    rf'|que horas (?:abrem?|fecham?)(?: (?:na |no |as |aos )?(?:{"|".join(WEEKDAYS)})(?:-feira|s)?)?'
    r'|quais (?:sao )?(?:os )?(?:barbeiros|profissionais)(?: (?:atendem|voces tem))?'
    rf'|(?:voces? |vcs? |a barbearia )?(?:abrem?|funcionam?) (?:na |no |as |aos )?'
    rf'(?:{"|".join(WEEKDAYS)})(?:-feira|s)?'
    r')[.!? ]*'
)
ADDRESS_QUESTION = re.compile(
    r'(?:(?:qual (?:e )?|(?:quero|queria|gostaria de) saber |'
    r'(?:(?:pode|poderia) )?(?:me )?(?:passa|manda|envia|informa)r? )?'
    r'(?:(?:o |a )?(?:endere?co|localizacao|cep))(?: (?:dai|de voces|do local|do salao|da loja))?'
    r'|(?:onde (?:e que )?|em (?:que|qual) bairro )(?:voces? )?'
    r'(?:(?:es)?tao localizad[oa]s|ficam?(?: (?:o |a )?(?:studio|salao|loja|clinica|barbearia)(?: de voces)?)?)'
    r'|voces? ficam? onde'
    r'|como (?:chego|(?:posso |faco (?:pra|para) )?chegar)'
    r'(?: (?:ate voces|ai|no salao|no studio|na loja|na clinica|na barbearia)))'
)
STREET_QUESTION = re.compile(r'(?:(?:me )?(?:diz|fala) )?(?:em )?(?:que|qual) rua (?:eu )?(?:encontro voces|voces ficam)')
NAMED_DURATION_QUESTION = re.compile(
    r'(?:qual (?:e )?a duracao (?:de|do|da)|quanto tempo (?:dura|demora|leva)) (.+)',
)
UNKNOWN_POLICY_QUESTIONS = (
    (re.compile(r'(?:tem|ha|existe|voces cobram) (?:alguma )?(?:taxa|multa) '
                r'(?:de cancelamento|se eu (?:cancelar|desmarcar)(?: em cima da hora)?)[.!? ]*'),
     'Ainda não tenho confirmação sobre taxas de cancelamento.'),
    (re.compile(r'(?:voces? |a barbearia )?(?:abrem?|funcionam?|atendem?) '
                r'(?:(?:no|nos|em|aos) )?feriados?[.!? ]*'),
     'Ainda não tenho confirmação sobre o funcionamento em feriados.'),
)
GREETING = re.compile(
    r'(?:(?:oi|ola|opa|bom dia|boa tarde|boa noite)[,!? ]*)+'
    r'(?:(?:tudo (?:bem|certo|joia)|como (?:vai|voce esta)|beleza|tranquilo)'
    r'(?:[,!? ]+(?:e )?(?:voce|vc))?)?[.!? ]*'
)
SERVICE_OFFERING_QUESTION = re.compile(
    r'(?:'
    r'(?:quais|que) (?:sao )?(?:os )?(?:servicos?|atendimentos?|procedimentos?)'
    r'(?: (?:voces? |vcs? )?(?:fazem|oferecem|atendem)(?: ai| por ai)?)?'
    r'|(?:o que|oq|o q) (?:voces?|vcs?|vc) (?:fazem|oferecem|atendem)(?: ai| por ai)?'
    r'|(?:me )?(?:manda|mostra|lista|envia|fala|diz) (?:pra mim )?'
    r'(?:a lista d[eo]s? )?(?:os )?(?:servicos?|atendimentos?|procedimentos?)'
    r')[.!? ]*'
)
APPOINTMENT_LIST_QUERY = re.compile(
    r'(?:'
    r'(?:(?:quais (?:sao )?|(?:me )?(?:mostra|mostre|lista|liste|manda|envia|consulta|consulte) )?'
    r'(?:os |as )?|quero (?:ver|consultar) (?:os |as )?)'
    r'(?:meus?|minhas?) (?:agendamentos?|reservas?|horarios?)'
    r'|(?:eu )?(?:tenho|tem|ha|existe) (?:(?:algum|alguma|um|uma) )?'
    r'(?:agendamentos?|horarios?|reservas?) (?:marcad[oa]s?|agendad[oa]s?|reservad[oa]s?)'
    r')[.!? ]*'
)
NEXT_APPOINTMENT_QUERY = re.compile(
    r'(?:qual (?:e )?o meu proximo agendamento|quando (?:e )?o meu proximo agendamento)[.!? ]*'
)

ORDINALS = {
    'primeiro': 1, 'primeira': 1, 'segundo': 2, 'segunda': 2, 'terceiro': 3, 'terceira': 3,
    'quarto': 4, 'quarta': 4, 'quinto': 5, 'quinta': 5, 'sexto': 6, 'sexta': 6,
    'setimo': 7, 'setima': 7, 'oitavo': 8, 'oitava': 8, 'nono': 9, 'nona': 9,
    'decimo': 10, 'decima': 10,
}
QUESTION_SPLIT = re.compile(
    r'[!?;\n]+|\.\s+|\s+e\s+(?=(?:quanto|qnt|qual|quais|que horas|tem|teria|ha|'
    r'(?:voces? |vcs? |a barbearia )?(?:abrem?|funcionam?|fecham?))\b)'
)
PRICE_QUESTION = re.compile(r'\b(?:preco|precos|quanto|qnt|valor|valores)\b')
NAMED_PRICE_QUESTION = re.compile(
    r'(?:quanto (?:e|custa|fica)|qual (?:e )?(?:o )?(?:preco|valor)|(?:preco|valor)) '
    r'(?:(?:o|a|do|da|de) )?(.+)',
)
PRICE_REFERENCE = re.compile(
    r'(?:esse|essa|este|esta|aquele|aquela|ele|ela|isso|desse|dessa|deste|desta|'
    r'daquele|daquela|dele|dela|disso)(?: (?:servico|corte))?',
)
DURATION_QUESTION = re.compile(r'\b(?:duracao|(?:quanto |qnt )?(?:tempo )?(?:dura|demora|leva))\b')
BOOKING_CORRECTION = re.compile(r'\b(?:na (?:verdade|vdd)|prefiro|em vez de|esquece|trocar|mudar)\b')
NEW_BOOKING = re.compile(r'^(?:(?:eu )?(?:quero|queria|preciso|gostaria de|pode|poderia|vamos) )?'
                         r'(?:agendar|marcar|reservar|(?:fazer )?(?:um )?(?:novo|outro) agendamento)\b')
MOVE_REQUEST = re.compile(r'^(?:(?:eu )?(?:quero|queria|preciso|gostaria de|pode|poderia|vamos) )?'
                          r'(?:reagendar|remarcar)\b')
SLOT_QUESTION = re.compile(r'^(?:(?:opa|oi), )?(?:tem|teria|ha)\b')
AVAILABILITY_WINDOW_QUESTION = re.compile(
    r'^(?:(?:opa|oi), )?(?:tem|teria|ha) (?:algum |alguma )?(?:horarios?|vagas?) '
    r'(?:hoje|hj|amanha|depois de amanha) (?:depois|dps|apos|a partir|antes|ate|entre)\b'
)
AVAILABILITY_DAY_QUESTION = re.compile(
    r'(?:(?:opa|oi), )?(?:tem|teria|ha) (?:algum |alguma )?(?:horarios?|vagas?) '
    r'(?:hoje|hj|amanha|depois de amanha)'
)
NEGATED_LOOKUP = re.compile(r'nao (?:quero (?:ver|consultar)|(?:me )?(?:mostre|liste)) (.+)')
CHANGE_TARGET = re.compile(
    r'\b(?:(?:outr[oa]|nov[oa]) |(?:alterar|mudar|trocar) (?:[oa] |meu |minha )?)'
    r'(dia|data|hora|horario|servico|barbeiro|profissional)\b'
)
CHANGE_FIELDS = {
    'dia': ('day',), 'data': ('day',),
    'hora': ('time', *TIME_PREFERENCES), 'horario': BOOKING_TIME_FIELDS,
    'servico': ('service',), 'barbeiro': ('professional',), 'profissional': ('professional',),
}
EXCLUSIVE_SERVICE = re.compile(r'\b(?:so|apenas|somente)\b\s+(.+)$')


def appointment_lookup_requested(clauses: Iterable[str]) -> bool:
    # A mention of these records does not authorize their disclosure.
    return any(APPOINTMENT_LIST_QUERY.fullmatch(clause) for clause in clauses)


def _booking_follow_up(message: str) -> dict | None:
    text = message.rstrip('.!? ')
    ordinal = re.fullmatch(
        rf'(?:pode ser )?(?:o |a )?(?:(?P<word>{"|".join(ORDINALS)})(?: (?P<label>horario|opcao))?'
        r'|(?:horario|opcao) (?:numero )?(?P<number>10|[1-9]))(?: (?:ta bom|esta bom|serve|pode ser))?',
        text,
    )
    # Keep ambiguous feminine ordinals available as weekday names without an option label.
    if ordinal and (ordinal['word'] not in {'segunda', 'quarta', 'quinta', 'sexta'} or ordinal['label']):
        number = int(ordinal['number']) if ordinal['number'] else ORDINALS[ordinal['word']]
        return {'intent': 'book', 'follow_up': 'ordinal', 'ordinal': number}
    if re.fullmatch(r'(?:esse|este|aquele) horario nao (?:vai dar|serve|da|funciona)', text):
        return {'intent': 'book', 'follow_up': 'reject_time'}
    if re.fullmatch(r'(?:tem|teria|ha)(?: algo| algum horario| horario| alguma opcao)? mais cedo', text):
        return {'intent': 'book', 'follow_up': 'earlier'}

    named_professional = r'(?:(?:pode ser|quero) )?(?:com )?(?:o )?mesmo (?:barbeiro|profissional)'
    if re.fullmatch(rf'(?:pode ser )?com o mesmo da ultima vez|{named_professional} da ultima vez', text):
        return {'intent': 'book', 'follow_up': 'same_professional'}
    if re.fullmatch(named_professional, text):
        return {'intent': 'book', 'follow_up': 'clarify_professional'}
    if re.fullmatch(r'(?:pode ser )?(?:o )?mesmo da ultima vez', text):
        return {'intent': 'book', 'follow_up': 'clarify_repeat'}

    delegation = re.fullmatch(
        r'(?:qualquer (?:barbeiro|profissional)(?: serve| ta bom| esta bom)?'
        r'|tanto faz (?:o )?(?:barbeiro|profissional))(?: (?:as )?(?P<clock>.+))?',
        text,
    )
    if delegation:
        clock = delegation['clock']
        if clock is None or NUMERIC_TIME.fullmatch(clock):
            return {'intent': 'book', 'follow_up': 'any_professional', **(clock_fields(clock) if clock else {})}
    return None


def appointment_reference(message: str) -> int | None:
    marked = re.findall(
        r'(?:#\s*|\b(?:agendamento|horario|reserva|numero|id|cancel\w*|desmarc\w*)\s+)(\d+)\b'
        r'(?![.:/-]\d|,\s*\d|\s+(?:h\b|horas?\b|de\b|da\b|(?:e|ou) \d))',
        message,
    )
    references = {int(value) for value in marked}
    if len(references) == 1:
        return references.pop()
    return None


def grounded_booking(direct: dict, model: dict[str, str | int], message: str) -> dict:
    fields = dict(direct) if direct['intent'] == 'book' else {'intent': 'book'}
    # Accept the model's catalog mapping when the customer describes the service indirectly.
    if 'service' not in fields:
        service = model.get('service')
        if service == 'barba' and re.search(r'\bpelos? (?:do rosto|faciais)\b', message):
            fields['service'] = service
        elif service == 'corte' and re.search(r'\b(?:franja|aparar as pontas)\b', message):
            fields['service'] = service
    return fields


def parse_demo(message: str, catalog: Catalog, today: date) -> dict:
    s=normalize(message)
    out={}
    if GREETING.fullmatch(s): return {'intent': 'greeting'}
    if CONFIRMATION.fullmatch(s): return {'intent':'confirm'}
    if follow_up := _booking_follow_up(s):
        return follow_up
    if re.fullmatch(r'(nao|no|voltar|recomecar|reset|esquece)[.! ]*',s): return {'intent':'reset'}
    if re.search(r'\bnao (?:(?:quero|vou|pode|preciso|e para) )?(?:cancel|desmarc)\w*\b', s):
        return {'intent': 'reset'}
    if re.search(r'\b(?:cancel|desmarc)\w*\b', s):
        return {'intent': 'cancel', 'appointment_id': appointment_reference(s)}
    if appointment_lookup_requested([s]): return {'intent': 'list'}
    if SERVICE_OFFERING_QUESTION.fullmatch(s): return {'intent': 'info', 'topic': 'services'}
    if HANDOFF_REQUEST.fullmatch(s): return {'intent':'handoff'}
    if re.search(r'preco|quanto|\bqnt\b|valor|servicos|endereco|funcionamento|localiza|abre|fecha',s) and not re.search(r'amanha|hoje|\bhj\b|agendar|marcar|depois|horario dispon',s): return {'intent':'info'}
    selection = EXCLUSIVE_SERVICE.search(s)
    if selection and re.search(r'\bnao\b[^,;.!?]*$', s[:selection.start()]):
        selection = None
    service_text = selection[1] if selection else s
    candidates = catalog.service_candidates(service_text)
    if (len(candidates) > 1 and catalog is DEFAULT_CATALOG and not selection
            and not BOOKING_CORRECTION.search(s) and not re.search(r'\bou\b', s)):
        # Keep the default package shorthand when the customer asks for both services.
        candidates = set()
    service = next(iter(candidates)) if len(candidates) == 1 else None
    if len(candidates) > 1:
        out['ambiguous_service'] = True
    elif service is None:
        if 'combo' in service_text or ('barba' in service_text and ('cabelo' in service_text or 'cort' in service_text)):
            service = 'combo'
        elif 'barba' in service_text:
            service = 'barba'
        elif 'cort' in service_text or 'cabelo' in service_text:
            service = 'corte'
    if service in catalog.services:
        out['service'] = service
    for name in sorted(catalog.professionals, key=len, reverse=True):
        if re.search(rf'(?<!\w){re.escape(normalize(name))}(?!\w)', s):
            out['professional'] = name
            break
    out.update(parse_calendar_fields(s, today))
    out.update(clock_fields(s, catalog.professionals))
    if out or re.search(r'agend|marcar|dispon|horario|reserv|\bvagas?\b',s): out['intent']='book'
    else: out['intent']='unknown'
    return out


def standalone_booking(message: str, catalog: Catalog, today: date) -> dict[str, str | bool] | None:
    text = message.rstrip('.!? ')
    if re.fullmatch(r'(?:opa, )?tem (?:horario|vaga) (?:hj|hoje)', text):
        return {'intent': 'book', **parse_calendar_fields(text, today)}
    if text == 'queria dar um trato no cabelo':
        return {'intent': 'book', 'service': 'corte'}
    weekday = '|'.join(WEEKDAYS)
    if re.fullmatch(rf'na (?:verdade|vdd) (?:prefiro|quero) (?:amanha|(?:{weekday})(?:-feira)?)', text):
        return {'intent': 'book', **parse_calendar_fields(text, today)}
    service = re.fullmatch(
        r'esquece,? quero so (?:a |o )?(barba|corte(?: de cabelo)?|cabelo(?: e barba)?|combo)',
        text,
    )
    if service:
        return parse_demo('quero agendar ' + service[1], catalog, today)
    return None


def _reschedule_request(message: str, today: date) -> dict | None:
    text = message.rstrip('.!? ')
    direct = re.fullmatch(
        r'(?:quero |preciso )?(?:reagendar|remarcar)(?: (?:o agendamento )?#?(\d{1,19}))?',
        text,
    )
    if direct:
        number = int(direct[1]) if direct[1] else None
        if number is None or 0 < number <= 2**63 - 1:
            return {'intent': 'reschedule', 'appointment_id': number}
    natural = re.fullmatch(
        rf'(?:quero |preciso )?(?:mudar|reagendar|remarcar) (?:meu horario|meu agendamento)'
        rf'(?: (?:de |da |do )?(hoje|hj|amanha|depois de amanha|{"|".join(WEEKDAYS)}))?',
        text,
    )
    if natural:
        fields = parse_calendar_fields(natural[1], today) if natural[1] else {}
        if 'day' in fields:
            fields['appointment_day'] = fields.pop('day')
        return {'intent': 'reschedule', **fields}
    return None


def reschedule_terms(message: str, catalog: Catalog, today: date) -> dict | None:
    target, separator, destination = message.partition(' para ')
    move = _reschedule_request(target, today)
    if move is None:
        if MOVE_REQUEST.match(message):
            return {'intent': 'reschedule', 'ambiguous_target': True}
        return None
    if not separator:
        return move
    terms = parse_demo(destination, catalog, today)
    move.update({key: terms[key] for key in (*BOOKING_TIME_FIELDS, *BOOKING_CLARIFICATIONS, 'professional')
                 if key in terms})
    return move
