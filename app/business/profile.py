"""Versioned single-shop profile stored with the appointment database."""

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.business.catalog import Catalog, normalize
from app.business.schedule import ScheduleSettings

if TYPE_CHECKING:
    from app.booking.store import BookingStore
    from app.persistence.database import DatabaseConnection


class BusinessProfile(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)

    catalog: Catalog
    schedule: ScheduleSettings

    @field_serializer('schedule')
    def serialize_schedule(self, schedule: ScheduleSettings) -> dict:
        return {
            **schedule.model_dump(),
            'opens_at': schedule.opens_at.strftime('%H:%M'),
            'closes_at': schedule.closes_at.strftime('%H:%M'),
        }


class ProfileUpdate(BusinessProfile):
    revision: int = Field(strict=True, ge=0, lt=2**53 - 1)


class ProfileConflict(ValueError):
    pass


def profile_revision(db: 'DatabaseConnection') -> int:
    row = db.execute('SELECT revision FROM business_profile WHERE id=1').fetchone()
    return row['revision'] if row else 0


def read_profile(db: 'DatabaseConnection', fallback: BusinessProfile) -> tuple[int, BusinessProfile]:
    row = db.execute('SELECT revision, profile FROM business_profile WHERE id=1').fetchone()
    if row is None:
        return 0, fallback
    return row['revision'], BusinessProfile.model_validate_json(row['profile'])


def save_profile(store: 'BookingStore', update: ProfileUpdate, *, now_iso: str) -> int:
    proposed = BusinessProfile(catalog=update.catalog, schedule=update.schedule)
    fallback = BusinessProfile(catalog=store.catalog, schedule=store.schedule)
    with store.connect(write=True) as db:
        revision, current = read_profile(db, fallback)
        if update.revision != revision:
            raise ProfileConflict('O perfil foi alterado em outro painel. Reabra o editor antes de salvar.')
        if proposed == current:
            return revision

        professionals = {normalize(name) for name in proposed.catalog.professionals}
        future = db.execute(
            """SELECT DISTINCT service, professional FROM appointments
               WHERE status='confirmed' AND end_at>?""",
            (now_iso,),
        ).fetchall()
        if any(normalize(row['professional']) not in professionals for row in future):
            raise ProfileConflict('Há agendamentos ativos com um profissional removido. Mantenha seu nome no perfil.')
        if any(row['service'] not in proposed.catalog.services for row in future):
            raise ProfileConflict('Há agendamentos ativos para um serviço removido. Mantenha esse serviço no perfil.')

        revision += 1
        db.execute(
            """INSERT INTO business_profile (id, revision, profile) VALUES (1, ?, ?)
               ON CONFLICT (id) DO UPDATE SET revision=excluded.revision, profile=excluded.profile""",
            (revision, proposed.model_dump_json()),
        )
        return revision
