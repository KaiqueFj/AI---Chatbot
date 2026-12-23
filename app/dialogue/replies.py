"""Customer-facing business information and booking prompts."""

from collections.abc import Iterable

from app.booking.store import BUSINESS
from app.business.catalog import Catalog, DEFAULT_CATALOG, Service
from app.business.schedule import ScheduleSettings


WHATSAPP_GREETING = 'Olá! Vou cuidar do seu atendimento. Como posso ajudar hoje?'
DISPLAY_WEEKDAYS = ('segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado', 'domingo')


def _service_price(service: Service) -> str:
    return f'{service.name}: R$ {service.price} ({service.minutes} min)'


def whatsapp_list(title: str, items: Iterable[str]) -> str:
    lines = [f'*{title}*']
    lines.extend(f'- {item}' for item in items)
    return '\n'.join(lines)


def info(hours: str = BUSINESS['hours'], catalog: Catalog = DEFAULT_CATALOG, *, name: str = BUSINESS['name'],
         whatsapp_format: bool = False) -> str:
    prices = [_service_price(service) for service in catalog.services.values()]
    if whatsapp_format:
        services = whatsapp_list('Serviços', prices)
        professionals = whatsapp_list('Profissionais', catalog.professionals)
    else:
        services = '\n'.join(f'• {price}' for price in prices)
        professionals = 'Profissionais: ' + ' e '.join(catalog.professionals) + '.'
    address = BUSINESS['address'] if catalog is DEFAULT_CATALOG else catalog.address
    parts = [f'{name} — {hours}.', services]
    if address:
        parts.append(address)
    parts.append(professionals)
    return '\n'.join(parts)


def confirmation_prompt(action: str, details: str, question: str | None) -> str:
    instruction = 'Responda “sim” para confirmar.'
    if question is not None:
        return f'{question}\n{details}.\n{instruction}'
    return f'{action} {details}? {instruction}'


def information_reply(
    parsed: dict,
    *,
    catalog: Catalog,
    schedule: ScheduleSettings,
    profile_revision: int | None,
    business_name: str,
    whatsapp_format: bool,
) -> str:
    if parsed.get('faq_answer'):
        return parsed['faq_answer']
    topic = parsed.get('topic')
    if topic == 'address' and profile_revision and catalog.address:
        return f'Nosso endereço é {catalog.address}.'
    if topic == 'hours':
        hours_reply = f'Atendemos {schedule.hours.lower()}.'
        if 'weekday' in parsed:
            weekday = parsed['weekday']
            is_open = weekday in schedule.weekdays
            if whatsapp_format:
                preposition = 'no' if weekday >= 5 else 'na'
                opening = 'Abrimos' if is_open else 'Estamos fechados'
                return f'{opening} {preposition} {DISPLAY_WEEKDAYS[weekday]}. {hours_reply}'
            prefix = 'Sim.' if is_open else 'Nesse dia, estamos fechados.'
            return f'{prefix} {hours_reply}'
        return hours_reply
    if topic == 'duration':
        service = catalog.services[parsed['service']]
        if whatsapp_format:
            return f'{service.name} leva {service.minutes} min.'
        return f'{service.name}: {service.minutes} min.'
    if topic == 'prices':
        selected_service = catalog.services.get(parsed.get('service'))
        if whatsapp_format and selected_service is not None:
            return (f'{selected_service.name} custa R$ {selected_service.price} '
                    f'e leva {selected_service.minutes} min.')
        services = (selected_service,) if selected_service else catalog.services.values()
        prices = (_service_price(service) for service in services)
        if whatsapp_format and selected_service is None:
            return whatsapp_list('Preços', prices)
        return '\n'.join(f'{price}.' for price in prices)
    if topic == 'services':
        services = (_service_price(service) for service in catalog.services.values())
        listing = (whatsapp_list('Serviços', services) if whatsapp_format
                   else 'Serviços: ' + '; '.join(services) + '.')
        return listing + '\n' + 'Profissionais: ' + ', '.join(catalog.professionals) + '.'
    if topic == 'professionals':
        if whatsapp_format:
            first, last = catalog.professionals[:-1], catalog.professionals[-1]
            names = f'{", ".join(first)} e {last}' if first else last
            return f'Nossa equipe tem {names}.'
        return 'Profissionais: ' + ', '.join(catalog.professionals) + '.'
    return info(schedule.hours, catalog, name=business_name, whatsapp_format=whatsapp_format)
