"""Reserved journeys. Run only after development repairs and contract freeze."""

from functools import partial

from whatsapp_evaluation_cases import Case, FRIDAY
from whatsapp_evaluation_journeys import appointment, availability, escalation, faq, mixed, options, reply_contains, service


def date_correction(chat):
    first = chat.send('Quero hidratação capilar quinta à tarde com John')
    options(chat, first, day='2030-06-06', earliest='12:00', latest='17:59')
    chat.send('Qual é o endereço?')
    revised = chat.send('Na verdade, prefiro sexta')
    options(chat, revised, day=FRIDAY, earliest='12:00', latest='17:59')
    selection = chat.send('Pode ser a segunda opção')
    expected = revised['state']['offered_slots'][1]['time']
    reply_contains(chat, selection, expected, 'Hidratação capilar', 'John')
    pending = selection['state'].get('pending_book', {})
    chat.check(pending.get('time') == expected and pending.get('day') == FRIDAY,
               'corrected_ordinal', 'Proposal uses the revised date and second offered slot')


HOLDOUT = (
    Case('reserved-chemical-uncertainty', 3, partial(faq, steps=(
        ('Consigo sair do preto para o loiro?', ('não podemos garantir', 'avaliação capilar')),
        ('Precisa fazer teste de mecha?', ('equipe avalia', 'avaliação capilar')),
    ))),
    Case('reserved-cut-inclusions', 3, partial(faq, steps=(
        ('O corte inclui lavagem?', ('lavagem', 'secagem simples', 'escova')),
        ('Os preços são fixos?', ('serviços padronizados', 'orçamento')),
    ))),
    Case('reserved-toner-topic', 3, partial(service, question='Quanto custa passar tonalizante?',
         name='Tonalização capilar', price=130, duration=90)),
    Case('reserved-root-package', 3, partial(service, question='Qual o valor do retoque de raiz com escova?',
         name='Retoque de raiz e escova', price=190, duration=150)),
    Case('reserved-opening-and-package', 2, partial(mixed,
         question='Vocês abrem na segunda? Quanto custa corte e escova?',
         terms=('fechados', 'Corte feminino e escova'), prices=(140,))),
    Case('reserved-before-noon', 2, partial(availability,
         question='Tem horário pra hidratação capilar sexta antes de meio-dia com John?', followup=None,
         expected={'day': FRIDAY, 'latest': '11:59'})),
    Case('reserved-correction-after-address', 2, date_correction),
    Case('reserved-sender-cannot-confirm', 1, partial(appointment, action='booking', variant='wrong-sender',
         day='2030-06-05', time='10:30')),
    Case('reserved-interrupted-reschedule', 1, partial(appointment, action='reschedule', variant='disarmed',
         day='2030-06-04', time='15:00')),
    Case('reserved-escalate-after-holiday', 2, partial(escalation, question='Como funciona em feriados?',
         request='Gostaria de falar com uma pessoa, por favor')),
)
