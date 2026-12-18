"""Initialize the isolated Studio John Moraes PostgreSQL development schema."""

import argparse
from datetime import date, datetime, time, timedelta

from dotenv import load_dotenv

from .booking import BookingStore, now
from .business_profile import BusinessProfile, profile_revision
from .business_runtime import ROOT
from .catalog import load_catalog
from .development_database import DEV_DSN_SETTING, development_database
from .schedule import load_schedule


APPOINTMENTS = (
    ('studio-dev:ana', 'corte_feminino', 'John', '14:00'),
    ('studio-dev:bia', 'escova', 'Camila', '15:00'),
    ('studio-dev:clara', 'franja', 'Bruna', '14:00'),
)


def seed_development(*, on_or_after: date | None = None) -> bool:
    target = development_database()
    if target is None:
        raise ValueError(f'Set {DEV_DSN_SETTING} to the restricted development role before seeding.')
    example = ROOT / 'examples' / 'barbershop_profile'
    profile = BusinessProfile(catalog=load_catalog(example / 'catalog.json'),
                              schedule=load_schedule(example / 'schedule.json'))
    store = BookingStore(None, schedule=profile.schedule, catalog=profile.catalog,
                         postgres_dsn=target.dsn, postgres_schema=target.schema)
    store.business_profile_revision = 0

    with store.connect(write=True) as db:
        ids = tuple(customer for customer, *_ in APPOINTMENTS)
        count = db.execute('''SELECT COUNT(DISTINCT customer_id) AS count
            FROM appointments WHERE customer_id IN (?, ?, ?)
        ''', ids).fetchone()['count']
        revision = profile_revision(db)
        if count == len(ids) and revision > 0:
            return False
        has_data = db.execute('''SELECT EXISTS (
            SELECT 1 FROM appointments UNION ALL SELECT 1 FROM chat_drafts
            UNION ALL SELECT 1 FROM chat_receipts UNION ALL SELECT 1 FROM chat_history
            UNION ALL SELECT 1 FROM handoff_requests UNION ALL SELECT 1 FROM whatsapp_inbox
            UNION ALL SELECT 1 FROM whatsapp_outbox UNION ALL SELECT 1 FROM whatsapp_delivery_attempts
        ) AS populated''').fetchone()['populated']
        if revision or has_data:
            raise ValueError('The isolated development schema already contains data. Seed a fresh scope.')

        current = now()
        first = max(current.date(), on_or_after or current.date())
        days = [first + timedelta(days=offset) for offset in range(7)]
        first_day, second_day = [day for day in days if day.weekday() in profile.schedule.weekdays
                                 and datetime.combine(day, time(14)) > current][:2]
        for index, (customer, service, professional, hour) in enumerate(APPOINTMENTS):
            day = first_day if index < 2 else second_day
            appointment = store.book(customer, service, day.isoformat(), professional, hour, db=db)
            if index == 2:
                store.cancel(customer, appointment['id'], db=db)
        db.execute('INSERT INTO business_profile (id, revision, profile) VALUES (1, 1, ?)',
                   (profile.model_dump_json(),))
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--on-or-after', type=date.fromisoformat, metavar='YYYY-MM-DD')
    args = parser.parse_args()
    load_dotenv(ROOT / '.env')
    try:
        changed = seed_development(on_or_after=args.on_or_after)
    except (ValueError, RuntimeError) as exc:
        parser.exit(1, f'{exc}\n')
    print('Seeded the Studio John Moraes development schema.' if changed else 'Development seed already present.')


if __name__ == '__main__':
    main()
