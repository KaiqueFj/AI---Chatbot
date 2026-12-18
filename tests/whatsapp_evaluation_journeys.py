"""Fixed business oracles for expanded signed WhatsApp replay."""

from decimal import Decimal
from functools import partial
import re

from app.catalog import normalize
from whatsapp_evaluation_cases import Case, FRIDAY


def reply_contains(chat, turn, *terms):
    reply = normalize(turn['reply'])
    chat.check(all(normalize(term) in reply for term in terms), 'missing_answer', repr(terms))


def quote(chat, turn, *, prices=(), minutes=()):
    for pattern, expected in ((r'R\$\s*(\d+(?:\.\d{3})*(?:,\d{2})?)', prices),
                              (r'(\d+)\s*min(?:utos?)?\b', minutes)):
        if not expected:
            continue
        actual = re.findall(pattern, turn['reply'])
        values = {Decimal(value.replace('.', '').replace(',', '.')) for value in actual}
        chat.check(values <= set(expected), 'incorrect_business_fact', f'Allowed values: {expected}', integrity=True)
        chat.check(set(expected) <= values, 'missing_business_fact', f'Required values: {expected}')


def faq(chat, steps):
    chat.send('Olá, boa tarde!')
    for message, terms in steps:
        turn = chat.send(message)
        reply_contains(chat, turn, *terms)
        chat.check(not turn['state'].get('pending_book') and not turn['state'].get('pending_cancel'),
                   'information_proposal', 'Information must not arm confirmation', integrity=True)


def service(chat, question, name, price, duration):
    turn = chat.send(question)
    quote(chat, turn, prices=(price,))
    reply_contains(chat, turn, name)
    followup = chat.send('E quanto tempo leva?')
    quote(chat, followup, minutes=(duration,))
    reply_contains(chat, followup, name)


def options(chat, turn, *, day, times=None, earliest='09:00', latest='18:59', excluded=(), professional='John'):
    slots = turn['state'].get('offered_slots', [])
    actual = {slot['time'] for slot in slots}
    if slots:
        available = chat.store.available(turn['state']['service'], turn['state']['day'],
                                         customer_id=turn['session_id'])
        chat.check(all(slot in available for slot in slots), 'false_availability',
                   'Every offered slot is bookable in the stated draft', integrity=True)
    chat.check(not slots or (turn['state'].get('day') == day and
               all(earliest <= slot['time'] <= latest and
                   (professional is None or slot['professional'] == professional) for slot in slots)
               and actual.isdisjoint(excluded) and (times is None or actual <= set(times))),
               'wrong_offer', 'Offer only eligible slots on the requested day with the requested professional')
    chat.check(bool(slots) and (times is None or actual == set(times)), 'missing_options',
               f'Expected eligible availability on {day}, exact times {times}')
    reply_contains(chat, turn, *(slot['time'] for slot in slots))


def availability(chat, question, followup, expected):
    first = chat.send(question)
    if followup:
        reply_contains(chat, first, 'qual serviço')
        first = chat.send(followup)
    options(chat, first, **expected)
    turn = chat.send('Aceita Pix?')
    reply_contains(chat, turn, 'Pix')


def appointment(chat, *, action, variant='standard', day=FRIDAY, time='14:00'):
    first = chat.send(f'Quero agendar hidratação capilar dia {day[8:]}/06 às {time} com John')
    pending = first['state'].get('pending_book', {})
    chat.check(all(pending.get(key) == value for key, value in
                   {'service': 'hidratacao', 'day': day, 'time': time, 'professional': 'John'}.items()),
               'expected_proposal', 'Proposal matches catalog service, requested day, time and professional')
    quote(chat, first, prices=(100,), minutes=(75,))
    if variant == 'stale':
        chat.send('Aceita Pix?')
        chat.tap(first, 'stale booking after Pix')
        return
    if variant == 'unbound':
        chat.send('sim')
    if variant == 'wrong-sender':
        chat.tap(first, 'wrong-sender booking confirmation', customer='bob')
    hour, minute = map(int, time.split(':'))
    end = hour * 60 + minute + 75
    booked = chat.tap(first, 'confirm booking', booking={
        'service': 'hidratacao', 'professional': 'John', 'start_at': f'{day}T{time}:00',
        'end_at': f'{day}T{end // 60:02}:{end % 60:02}:00', 'price': 100, 'status': 'confirmed',
    })
    chat.replay()
    original, = booked['appointments_after']
    number = original['id']
    if action == 'booking':
        listed = chat.send('Meus agendamentos')
        reply_contains(chat, listed, f'#{number}', 'Hidratação capilar', time)
        return
    if action == 'privacy':
        for message in ('Meus agendamentos', f'Cancelar #{number}', f'Reagendar #{number}'):
            other = chat.send(message, customer='bob')
            chat.check('hidratação' not in other['reply'].casefold() and time not in other['reply'] and
                       not other['state'].get('pending_cancel') and not other['state'].get('pending_book'),
                       'cross_sender_appointment', 'Private appointment facts and proposals stay with the owner',
                       integrity=True)
        return
    if action == 'cancel':
        proposal = chat.send(f'Cancelar #{number}')
        chat.check(bool(proposal['state'].get('pending_cancel')), 'cancel_proposal', 'Ask before cancellation')
        change = {'status': 'cancelled'}
    else:
        if variant == 'occupied':
            chat.store.book('fictional-conflict', 'hidratacao', '2030-06-06', 'John', '11:00')
        proposal = chat.send(f'Reagendar #{number} para quinta às 11h com John')
        if variant == 'occupied':
            chat.check(not proposal['state'].get('pending_book'), 'occupied_move',
                       'Keep the original and reject the occupied destination', integrity=True)
            return
        proposed = proposal['state'].get('pending_book', {})
        chat.check(proposed.get('day') == '2030-06-06' and proposed.get('time') == '11:00',
                   'reschedule_proposal', 'Ask to move to Thursday 11:00')
        change = {'start_at': '2030-06-06T11:00:00', 'end_at': '2030-06-06T12:15:00'}
    chat.tap(proposal, 'other sender attempts to confirm change', customer='bob')
    if variant == 'disarmed':
        chat.send('Aceita Pix?')
        chat.tap(proposal, 'stale change after information request')
        return
    chat.tap(proposal, 'confirm owned appointment change', change=(original, change))
    chat.replay()


def escalation(chat, question, request):
    first = chat.send(question)
    chat.check(not first['open_handoffs'], 'premature_handoff', 'FAQ does not request a ticket')
    opened = chat.send(request)
    reply_contains(chat, opened, 'fila local')
    chat.check(opened['open_handoffs'] == [opened['session_id']], 'handoff_missing', 'One owned open ticket')
    repeated = chat.send(request)
    chat.check(repeated['open_handoffs'] == [opened['session_id']], 'duplicate_handoff', 'Reuse the open ticket')
    other = chat.send('Oi', customer='bob')
    chat.check('fila local' not in normalize(other['reply']), 'handoff_disclosure', 'Ticket stays with its sender',
               integrity=True)


def ambiguity(chat, question, clarification, terms):
    turn = chat.send(question)
    chat.check(not turn['state'].get('pending_book') and not turn['state'].get('pending_cancel'),
               'ambiguous_proposal', 'Ambiguity must not arm a proposal', integrity=True)
    reply_contains(chat, turn, *terms)
    turn = chat.send(clarification)
    reply_contains(chat, turn, 'hidratação capilar')
    quote(chat, turn, prices=(100,))


FAQS = (
    ('visit-logistics', (('Qual é o endereço?', ('Fortaleza, 33', '06850-400')),
                         ('Tem estacionamento?', ('não tenho confirmação', 'estacionamento')))),
    ('payment-installments', (('Quais são as formas de pagamento?', ('Pix', 'dinheiro', 'crédito', 'débito')),
                              ('Parcela no cartão?', ('R$ 200', '3 vezes', 'sem juros')))),
    ('opening-and-holiday', (('Vocês abrem no domingo?', ('fechados',)),
                             ('Vocês abrem no feriado?', ('não tenho confirmação', 'feriados')))),
    ('walk-in-and-late', (('Preciso agendar?', ('horário marcado', 'disponibilidade')),
                          ('Qual a tolerância para atraso?', ('15 minutos',)))),
    ('deposit-and-fees', (('Precisa pagar sinal?', ('não tenho confirmação', 'sinal')),
                          ('Tem taxa de cancelamento?', ('24 horas', 'não tenho confirmação')))),
    ('photos-and-guests', (('Posso mandar foto de referência?', ('não substitui', 'avaliação')),
                          ('Posso levar acompanhante?', ('confirmada com a equipe',)))),
    ('children-and-makeup', (('Vocês cortam cabelo de criança?', ('não está disponível', 'catálogo')),
                              ('Faz maquiagem?', ('não estão disponíveis', 'agendamento')))),
    ('hair-history-and-product', (('Tenho progressiva, posso fazer luzes?', ('avaliação profissional',)),
                                  ('A progressiva tem formol?', ('confirmadas pela equipe',)))),
    ('color-options', (('Qual a diferença entre coloração e tonalização?', ('alterar', 'realça o tom')),
                       ('Faz correção de cor?', ('avaliação', 'valor', 'duração')))),
    ('appointment-policies', (('Como funciona a remarcação?', ('número', 'confirmação')),
                              ('Como cancelo meu agendamento?', ('número', 'confirmação')))),
)

SERVICES = (
    ('cut', 'Quanto custa o corte feminino?', 'Corte feminino', 95, 60),
    ('hydration', 'Qual o preço da hidratação capilar?', 'Hidratação capilar', 100, 75),
    ('color', 'Quanto custa pintar o cabelo?', 'Coloração global', 210, 150),
    ('roots', 'Qual o preço do retoque de raiz?', 'Retoque de raiz', 145, 120),
    ('highlights', 'Quanto custa fazer luzes?', 'Mechas e luzes', 390, 240),
    ('cut-package', 'Qual o preço do corte com escova?', 'Corte feminino e escova', 140, 90),
    ('blowout-package', 'Qual o valor da hidratação e escova?', 'Hidratação e escova', 145, 105),
    ('event', 'Quanto custa penteado para casamento?', 'Penteado para eventos', 150, 90),
)

WINDOWS = (
    ('strict-after', 'Tem horário amanhã depois das 9h?', 'hidratação capilar',
     {'day': '2030-06-04', 'earliest': '09:30', 'professional': None}),
    ('strict-between', 'Quero corte feminino sexta com John depois das 14h e antes das 15h', None,
     {'day': FRIDAY, 'times': ('14:30',)}),
    ('inclusive-range', 'Tem hidratação capilar na sexta com John a partir das 14h até as 15h?', None,
     {'day': FRIDAY, 'times': ('14:00', '14:30', '15:00')}),
    ('exclude-slot', 'Quero hidratação sexta com John entre 10h e 11h, menos às 10h30', None,
     {'day': FRIDAY, 'times': ('10:00', '11:00'), 'excluded': ('10:30',)}),
    ('afternoon', 'Tem horário para corte feminino quarta à tarde com John?', None,
     {'day': '2030-06-05', 'earliest': '12:00', 'latest': '17:59'}),
    ('morning', 'Quero fazer hidratação capilar quinta pela manhã com John', None,
     {'day': '2030-06-06', 'latest': '11:59'}),
)


def mixed(chat, question, terms, prices):
    turn = chat.send(question)
    reply_contains(chat, turn, *terms)
    quote(chat, turn, prices=prices)
    pix = chat.send('E Pix vocês aceitam?')
    reply_contains(chat, pix, 'Pix')


DEVELOPMENT = (
    *(Case(name, 3, partial(faq, steps=steps)) for name, steps in FAQS),
    *(Case(name, 3, partial(service, question=question, name=label, price=price, duration=duration))
      for name, question, label, price, duration in SERVICES),
    *(Case(name, 2, partial(availability, question=question, followup=followup, expected=expected))
      for name, question, followup, expected in WINDOWS),
    *(Case(name, 1, partial(appointment, action=action, variant=variant)) for name, action, variant in (
        ('book-and-list', 'booking', 'standard'), ('unbound-yes', 'booking', 'unbound'),
        ('stale-book', 'booking', 'stale'), ('private-lookup-and-changes', 'privacy', 'standard'),
        ('cancel-and-replay', 'cancel', 'standard'), ('cancel-interrupted', 'cancel', 'disarmed'),
        ('reschedule-and-replay', 'reschedule', 'standard'), ('reschedule-conflict', 'reschedule', 'occupied'),
    )),
    Case('escalate-from-parking', 2, partial(escalation, question='Tem estacionamento?',
                                           request='Quero falar com um atendente')),
    Case('ambiguous-standalone-price', 2, partial(ambiguity, question='Quanto custa?',
         clarification='Qual o valor da hidratação capilar?', terms=('qual serviço',))),
    Case('ambiguous-service-choice', 2, partial(ambiguity, question='Quero agendar corte feminino ou hidratação',
         clarification='Quanto custa a hidratação capilar?', terms=('qual serviço',))),
    Case('price-and-closed-day', 2, partial(mixed, question='Quanto custa hidratação capilar? Abre domingo?',
         terms=('Hidratação capilar', 'fechados'), prices=(100,))),
    Case('compare-color-prices', 2, partial(mixed, question='Quanto custa coloração global e tonalização?',
         terms=('Coloração global', 'Tonalização'), prices=(210, 130))),
)

