import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, date, time, timedelta
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

from app.observability import events as telemetry
from app.business.profile import profile_revision
from app.business.catalog import BookingTerms, Catalog, DEFAULT_CATALOG, normalize
from app.persistence.database import DatabaseConnection, POSTGRES_SCHEMA, PostgresDatabase
from app.persistence.migrations import migrate
from app.business.schedule import ScheduleSettings

TZ = ZoneInfo('America/Sao_Paulo')
BUSINESS = {'name':'Barbearia Demo', 'hours':ScheduleSettings().hours,
            'address':'Endereço fictício — ambiente de demonstração'}

def now():
    return datetime.now(TZ).replace(tzinfo=None)

class BookingError(ValueError):
    pass

class BookingConflict(BookingError):
    pass


class BookingDuplicate(BookingConflict):
    pass


@contextmanager
def _measure_booking(operation: str) -> Iterator[None]:
    started = perf_counter()
    outcome = 'storage_error'
    try:
        yield
    except BookingDuplicate:
        outcome = 'duplicate'
        raise
    except BookingConflict:
        outcome = 'conflict'
        raise
    except BookingError:
        outcome = 'rejected'
        raise
    else:
        outcome = 'success'
    finally:
        telemetry.booking_result(operation, outcome, perf_counter() - started)


class BookingStore:
    def __init__(
        self, path: str | Path | None = None, *, schedule: ScheduleSettings | None = None,
        catalog: Catalog = DEFAULT_CATALOG, postgres_dsn: str | None = None, postgres_schema: str = POSTGRES_SCHEMA,
    ):
        if (path is None) == (postgres_dsn is None):
            raise ValueError('Configure exactly one database backend.')
        self.catalog = catalog
        self.business_profile_revision: int | None = None
        self.schedule = schedule if schedule is not None else ScheduleSettings()
        self.path = str(path) if path is not None else None
        self.postgres = PostgresDatabase(postgres_dsn, postgres_schema) if postgres_dsn is not None else None
        if self.path is not None:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            with self.connect(write=True) as db:
                migrate(db)
    @contextmanager
    def connect(
        self, *, write: bool = False, db: DatabaseConnection | None = None
    ) -> Iterator[DatabaseConnection]:
        if db is not None:
            # The outer transaction owns commit and rollback for a borrowed connection.
            if write and not db.in_transaction:
                raise ValueError('Booking writes require an active transaction.')
            yield db
            return

        if self.postgres is not None:
            with self.postgres.connect(write=write) as postgres:
                yield postgres
            return

        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            if write:
                db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
    def _service_terms(self, service: str) -> BookingTerms:
        entry = self.catalog.services.get(service)
        if entry is None:
            raise BookingError('Serviço inválido.')
        return entry.terms()

    def _require_current_profile(self, db: DatabaseConnection) -> None:
        if self.business_profile_revision is not None and profile_revision(db) != self.business_profile_revision:
            raise BookingError('O estabelecimento está atualizando o atendimento. Tente novamente em instantes.')

    def _professional(self, name: str) -> str:
        professional = self.catalog.professional(name)
        if professional is None:
            raise BookingError('Profissional inválido.')
        return professional

    def _booking_date(self, day: str) -> date:
        try: d = date.fromisoformat(day)
        except (ValueError, TypeError): raise BookingError('Data inválida.')
        today = now().date()
        horizon = self.schedule.booking_horizon_days
        if not today <= d <= today + timedelta(days=horizon):
            if horizon == 0:
                raise BookingError('Escolha a data de hoje.')
            days = 'o próximo dia' if horizon == 1 else f'os próximos {horizon} dias'
            raise BookingError(f'Escolha uma data entre hoje e {days}.')
        return d
    def available(self, service, day, professional=None, after=None, *, customer_id=None, db: DatabaseConnection | None = None, exclude_id: int | None = None, duration: timedelta | None = None):
        duration = duration if duration is not None else timedelta(minutes=self._service_terms(service).minutes)
        d = self._booking_date(day)
        professionals = (self._professional(professional),) if professional else self.catalog.professionals
        if d.weekday() not in self.schedule.weekdays: return []
        if after:
            try: minimum = time.fromisoformat(after)
            except (ValueError, TypeError): raise BookingError('Horário inválido.')
            if minimum.tzinfo is not None: raise BookingError('Horário inválido.')
        else: minimum = self.schedule.opens_at
        start = datetime.combine(d, self.schedule.opens_at)
        close = datetime.combine(d, self.schedule.closes_at)
        interval = timedelta(minutes=self.schedule.slot_minutes)
        current = now()
        slots = []
        with self.connect(db=db) as db:
            rows = db.execute(
                """
                SELECT professional, customer_id, start_at, end_at
                FROM appointments
                WHERE status='confirmed' AND start_at < ? AND end_at > ?
                    AND (CAST(? AS BIGINT) IS NULL OR id <> ?)
                """,
                (close.isoformat(), start.isoformat(), exclude_id, exclude_id),
            ).fetchall()
        professional_keys = [(name, normalize(name)) for name in professionals]
        bookings = [(normalize(row['professional']), self._appointment_row(row)) for row in rows]
        while start + duration <= close:
            end = start + duration
            if start > current and start.time() >= minimum:
                for name, key in professional_keys:
                    if not any((booked_key == key or row['customer_id'] == customer_id)
                               and row['start_at'] < end.isoformat() and row['end_at'] > start.isoformat()
                               for booked_key, row in bookings):
                        slots.append({'time': start.strftime('%H:%M'), 'professional': name})
            start += interval
        return slots
    def _validate_slot(self, day: str, hour: str, duration: timedelta) -> tuple[str, str]:
        d = self._booking_date(day)
        try:
            t = time.fromisoformat(hour)
        except (ValueError, TypeError):
            raise BookingError('Horário inválido.') from None
        start = datetime.combine(d, t)
        end = start + duration
        opening = datetime.combine(d, self.schedule.opens_at)
        closing = datetime.combine(d, self.schedule.closes_at)
        interval = timedelta(minutes=self.schedule.slot_minutes)
        if (d.weekday() not in self.schedule.weekdays or t.tzinfo or start < opening
                or (start - opening) % interval or end > closing or start <= now()):
            raise BookingError('Horário fora do expediente ou indisponível.')
        return start.isoformat(), end.isoformat()

    @staticmethod
    def _check_overlap(db, customer_id, service, professional, start, end, exclude_id=None):
        existing = db.execute(
            """
            SELECT customer_id, service, professional, start_at
            FROM appointments
            WHERE status='confirmed' AND start_at < ? AND end_at > ?
                AND (CAST(? AS BIGINT) IS NULL OR id <> ?)
            """,
            (end, start, exclude_id, exclude_id),
        ).fetchall()
        key = normalize(professional)
        conflicts = [(BookingStore._appointment_row(row), normalize(row['professional'])) for row in existing]
        if any(row['customer_id'] == customer_id or booked_key == key for row, booked_key in conflicts):
            duplicate = any((row['customer_id'], row['service'], booked_key, row['start_at'])
                            == (customer_id, service, key, start) for row, booked_key in conflicts)
            error = BookingDuplicate if duplicate else BookingConflict
            raise error('Esse horário acabou de ficar indisponível. Escolha outro.')

    @staticmethod
    def _appointment_row(row) -> dict:
        appointment = dict(row)
        for field in ('start_at', 'end_at'):
            if isinstance(appointment.get(field), datetime):
                appointment[field] = appointment[field].isoformat()
        return appointment

    def book(
        self, customer_id, service, day, professional, hour, *,
        quote: BookingTerms | None = None, db: DatabaseConnection | None = None,
    ):
        with _measure_booking('book'):
            current = self._service_terms(service)
            terms = quote if quote is not None else current
            professional = self._professional(professional)
            start, end = self._validate_slot(day, hour, timedelta(minutes=terms.minutes))
            with self.connect(write=True, db=db) as db:
                self._require_current_profile(db)
                self._check_overlap(db, customer_id, service, professional, start, end)
                row = db.execute(
                    """
                    INSERT INTO appointments(customer_id, service, professional, start_at, end_at, price)
                    VALUES (?, ?, ?, ?, ?, ?) RETURNING *
                    """,
                    (customer_id, service, professional, start, end, terms.price),
                ).fetchone()
                return self._appointment_row(row)

    def future_appointment(
        self, customer_id: str, appointment_id: int, *, db: DatabaseConnection | None = None,
    ) -> dict | None:
        with self.connect(db=db) as connection:
            row = connection.execute(
                """SELECT * FROM appointments WHERE customer_id=? AND id=?
                   AND status='confirmed' AND start_at>?""",
                (customer_id, appointment_id, now().isoformat()),
            ).fetchone()
        return self._appointment_row(row) if row is not None else None

    @staticmethod
    def duration(appointment: dict) -> timedelta:
        return datetime.fromisoformat(appointment['end_at']) - datetime.fromisoformat(appointment['start_at'])

    def reschedule(
        self, customer_id: str, appointment_id: int, day: str, professional: str, hour: str,
        *, original_start: str, original_professional: str, db: DatabaseConnection | None = None,
    ) -> dict:
        with _measure_booking('reschedule'), self.connect(write=True, db=db) as connection:
            self._require_current_profile(connection)
            appointment = self.future_appointment(customer_id, appointment_id, db=connection)
            if (appointment is None or appointment['start_at'] != original_start
                    or appointment['professional'] != original_professional):
                raise BookingError('O agendamento original não está mais disponível para alteração.')
            professional = self._professional(professional)
            start, end = self._validate_slot(day, hour, self.duration(appointment))
            if (start, normalize(professional)) == (original_start, normalize(original_professional)):
                raise BookingError('Escolha um novo horário ou profissional.')
            self._check_overlap(connection, customer_id, appointment['service'], professional, start, end, appointment_id)
            row = connection.execute(
                """
                UPDATE appointments SET professional=?, start_at=?, end_at=?
                WHERE id=? AND customer_id=? RETURNING *
                """,
                (professional, start, end, appointment_id, customer_id),
            ).fetchone()
            return self._appointment_row(row)

    def last_past_professional(
        self, customer_id: str, *, db: DatabaseConnection | None = None,
    ) -> str | None:
        with self.connect(db=db) as db:
            row = db.execute(
                """
                SELECT professional
                FROM appointments
                WHERE customer_id = ? AND status = 'confirmed' AND end_at <= ?
                ORDER BY start_at DESC, id DESC
                LIMIT 1
                """,
                (customer_id, now().isoformat()),
            ).fetchone()
        return self.catalog.professional(row['professional']) if row is not None else None

    def appointment_summary(self, start: date, end_exclusive: date) -> dict[str, int]:
        with self.connect() as db:
            row = db.execute(
                """
                SELECT
                    COUNT(CASE WHEN status = 'confirmed' THEN 1 END) AS confirmed,
                    COUNT(CASE WHEN status = 'cancelled' THEN 1 END) AS cancelled,
                    COALESCE(SUM(CASE WHEN status = 'confirmed' THEN price ELSE 0 END), 0) AS scheduled_value
                FROM appointments
                WHERE start_at >= ? AND start_at < ?
                """,
                (start.isoformat(), end_exclusive.isoformat()),
            ).fetchone()
        return dict(row)

    def customer_history(self, customer_id: str, before_id: int | None = None) -> tuple[list[dict], int | None]:
        page_size = 25
        with self.connect() as db:
            rows = db.execute(
                """
                SELECT id, service, professional, start_at, end_at, price, status
                FROM appointments
                WHERE customer_id = ? AND id <= ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (customer_id, before_id - 1 if before_id is not None else 2**63 - 1, page_size + 1),
            ).fetchall()
        appointments = [
            {**self._appointment_row(row), 'service_name': self.catalog.service_name(row['service'])}
            for row in rows[:page_size]
        ]
        next_before_id = rows[page_size - 1]['id'] if len(rows) > page_size else None
        return appointments, next_before_id

    def list(self, customer_id=None, *, db: DatabaseConnection | None = None):
        with self.connect(db=db) as db:
            if customer_id is None: rows = db.execute('SELECT * FROM appointments ORDER BY start_at,id').fetchall()
            else: rows = db.execute('SELECT * FROM appointments WHERE customer_id=? ORDER BY start_at,id',(customer_id,)).fetchall()
            return [self._appointment_row(row) for row in rows]
    def cancel(self, customer_id, appointment_id, *, db: DatabaseConnection | None = None):
        with _measure_booking('cancel'), self.connect(write=True, db=db) as db:
            cursor = db.execute(
                """UPDATE appointments SET status='cancelled'
                   WHERE id=? AND customer_id=? AND status='confirmed' AND start_at>?""",
                (appointment_id, customer_id, now().isoformat()),
            )
            if cursor.rowcount != 1:
                cancelled = db.execute(
                    "SELECT 1 FROM appointments WHERE id=? AND customer_id=? AND status='cancelled'",
                    (appointment_id, customer_id),
                ).fetchone()
                error = BookingDuplicate if cancelled else BookingError
                raise error('Agendamento não encontrado, encerrado ou já cancelado.')
