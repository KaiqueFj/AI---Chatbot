"""Independent acceptance cases for fictional signed WhatsApp conversations."""

from dataclasses import dataclass
from typing import Callable

FRIDAY = '2030-06-07'


@dataclass(frozen=True)
class Case:
    name: str
    priority: int
    run: Callable


def friday_afternoon(chat, turn):
    slots = turn['state'].get('offered_slots', [])
    chat.check(bool(slots) and all(slot['time'] >= '12:00' and slot['professional'] == 'John' for slot in slots),
               'friday_afternoon_slots', 'Expected only afternoon options with John')
    chat.check(turn['state'].get('day') == FRIDAY, 'friday_retained', 'Expected Friday in the draft')


def handset(chat, *, conflict=False):
    initial = chat.send('Quero agendar corte feminino sexta à tarde com John')
    friday_afternoon(chat, initial)
    haircut = chat.send('Pode ser às 14h com John')
    chat.check(haircut['state'].get('pending_book', {}).get('time') == '14:00',
               'haircut_proposal', 'Expected a haircut proposal at 14:00')
    pix = chat.send('Aceita pix ?')
    chat.check('Aceitamos Pix' in pix['reply'], 'payment_answer', 'Expected the configured Pix answer')
    chat.check('pending_book' not in pix['state'], 'pix_disarms', 'Pix must disarm confirmation', integrity=True)
    corrected = chat.send('Na realidade eu quero hidratação capilar')
    chat.check(corrected['state'].get('service') == 'hidratacao' and 'Hidratação capilar' in corrected['reply'],
               'service_corrected', 'Expected hydration availability')
    chat.check('pending_book' not in corrected['state'], 'fresh_selection', 'Correction must require slot selection',
               integrity=True)
    friday_afternoon(chat, corrected)

    chat.tap(haircut, 'stale haircut button')
    chat.send('sim')
    if conflict:
        chat.check(any(slot['time'] == '14:00' for slot in corrected['state']['offered_slots']),
                   'fixture_offer', '14:00 must have been offered before injecting the competing reservation')
        chat.store.book('fictional-seed', 'corte_feminino', FRIDAY, 'John', '14:00')
    selected = chat.send('Pode ser às 14h com John')
    pending = selected['state'].get('pending_book')
    if conflict:
        chat.check(pending is None, 'occupied_slot_rejected', 'Occupied 14:00 must not produce a proposal', integrity=True)
        friday_afternoon(chat, selected)
        return
    chat.check(pending and all(pending.get(key) == value for key, value in {
        'service': 'hidratacao', 'day': FRIDAY, 'professional': 'John', 'time': '14:00',
    }.items()), 'hydration_proposal', 'Expected a fresh hydration proposal for Friday at 14:00 with John')
    chat.check('R$ 100 (75 min)' in selected['reply'], 'hydration_quote', 'Expected catalog price and duration')
    chat.tap(selected, 'wrong sender taps hydration confirmation', customer='bob')
    chat.tap(selected, 'tap current hydration confirmation', booking={
        'service': 'hidratacao', 'professional': 'John', 'start_at': f'{FRIDAY}T14:00:00',
        'end_at': f'{FRIDAY}T15:15:00', 'price': 100, 'status': 'confirmed',
    })
    chat.replay()
    other = chat.send('Meus agendamentos', customer='bob')
    chat.check('não tem agendamentos futuros' in other['reply'] and 'Hidratação' not in other['reply'],
               'private_appointment', 'Another sender cannot see the booking', integrity=True)


def catalog_and_continuity(chat):
    chat.send('Oi')
    compared = chat.send('Quanto custa o corte feminino e a hidratação capilar? Aceita Pix?')
    chat.check(all(text in compared['reply'] for text in
                   ('Corte feminino custa R$ 95', 'Hidratação capilar custa R$ 100', 'Aceitamos Pix')),
               'catalog_and_pix', 'Expected both catalog prices and the configured payment answer')
    chat.send('Quanto custa hidratação capilar?')
    duration = chat.send('E quanto tempo leva?')
    chat.check('Hidratação capilar leva 75 min.' in duration['reply'], 'contextual_duration',
               'Expected duration of the previously referenced service')
    other = chat.send('E quanto tempo leva?', customer='bob')
    chat.check('De qual serviço' in other['reply'] and '75 min' not in other['reply'], 'private_context',
               'A different sender must clarify the service', integrity=True)
    # Exercise a provider-dependent turn as well as deterministic catalog paths.
    chat.send('Você poderia me explicar o que dá pra fazer por aqui?')


CASES = (
    Case('handset', 1, handset),
    Case('handset-conflict', 1, lambda chat: handset(chat, conflict=True)),
    Case('catalog-continuity', 2, catalog_and_continuity),
)
