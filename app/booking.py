import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, date, time, timedelta
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

from . import telemetry
from .schedule import ScheduleSettings

TZ = ZoneInfo('America/Sao_Paulo')
SERVICES = {'corte': {'name':'Corte de cabelo', 'price':45, 'minutes':30},
            'barba': {'name':'Barba', 'price':35, 'minutes':30},
            'combo': {'name':'Cabelo e barba', 'price':70, 'minutes':60}}
PROS = ['Lucas', 'Pedro']
BUSINESS = {'name':'Barbearia Demo', 'hours':ScheduleSettings().hours,
            'address':'Endereço fictício — ambiente de demonstração', 'professionals':PROS,
            'services':SERVICES}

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
    def __init__(self, path: str | Path, *, schedule: ScheduleSettings | None = None):
        self.schedule = schedule if schedule is not None else ScheduleSettings()
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY, customer_id TEXT NOT NULL, service TEXT NOT NULL,
                professional TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
                price INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'confirmed')''')
            db.execute('CREATE INDEX IF NOT EXISTS idx_slots ON appointments(professional, start_at, end_at)')
    @contextmanager
    def connect(
        self, *, write: bool = False, db: sqlite3.Connection | None = None
    ) -> Iterator[sqlite3.Connection]:
        if db is not None:
            # The outer transaction owns commit and rollback for a borrowed connection.
            if write and not db.in_transaction:
                raise ValueError('Booking writes require an active transaction.')
            yield db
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
    def bounds(self, service, day):
        if service not in SERVICES: raise BookingError('Serviço inválido.')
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
    def available(self, service, day, professional=None, after=None, *, customer_id=None, db: sqlite3.Connection | None = None, exclude_id: int | None = None, duration: timedelta | None = None):
        d = self.bounds(service, day)
        if professional and professional not in PROS: raise BookingError('Profissional inválido.')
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
        duration = duration or timedelta(minutes=SERVICES[service]['minutes'])
        slots = []
        with self.connect(db=db) as db:
            rows = db.execute("SELECT professional,customer_id,start_at,end_at FROM appointments WHERE status='confirmed' AND start_at < ? AND end_at > ? AND id IS NOT ?",(close.isoformat(), start.isoformat(), exclude_id)).fetchall()
        while start + duration <= close:
            end = start + duration
            if start > current and start.time() >= minimum:
                for p in ([professional] if professional else PROS):
                    if not any((r['professional']==p or r['customer_id']==customer_id) and r['start_at'] < end.isoformat() and r['end_at'] > start.isoformat() for r in rows):
                        slots.append({'time':start.strftime('%H:%M'),'professional':p})
            start += interval
        return slots
    def _validate_slot(self, service, day, professional, hour, duration=None):
        d = self.bounds(service, day)
        if professional not in PROS:
            raise BookingError('Profissional inválido.')
        try:
            t = time.fromisoformat(hour)
        except (ValueError, TypeError):
            raise BookingError('Horário inválido.') from None
        start = datetime.combine(d, t)
        end = start + (duration or timedelta(minutes=SERVICES[service]['minutes']))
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
            WHERE status='confirmed' AND (professional=? OR customer_id=?)
                AND start_at < ? AND end_at > ? AND id IS NOT ?
            """,
            (professional, customer_id, end, start, exclude_id),
        ).fetchall()
        if existing:
            exact = (customer_id, service, professional, start)
            error = BookingDuplicate if any(tuple(row) == exact for row in existing) else BookingConflict
            raise error('Esse horário acabou de ficar indisponível. Escolha outro.')

    def book(self, customer_id, service, day, professional, hour, *, db: sqlite3.Connection | None = None):
        with _measure_booking('book'):
            start, end = self._validate_slot(service, day, professional, hour)
            with self.connect(write=True, db=db) as db:
                self._check_overlap(db, customer_id, service, professional, start, end)
                cursor = db.execute(
                    'INSERT INTO appointments(customer_id,service,professional,start_at,end_at,price) VALUES (?,?,?,?,?,?)',
                    (customer_id, service, professional, start, end, SERVICES[service]['price']),
                )
                return dict(db.execute('SELECT * FROM appointments WHERE id=?', (cursor.lastrowid,)).fetchone())

    def future_appointment(
        self, customer_id: str, appointment_id: int, *, db: sqlite3.Connection | None = None,
    ) -> dict | None:
        with self.connect(db=db) as connection:
            row = connection.execute(
                """SELECT * FROM appointments WHERE customer_id=? AND id=?
                   AND status='confirmed' AND start_at>?""",
                (customer_id, appointment_id, now().isoformat()),
            ).fetchone()
        return dict(row) if row is not None else None

    @staticmethod
    def duration(appointment: dict) -> timedelta:
        return datetime.fromisoformat(appointment['end_at']) - datetime.fromisoformat(appointment['start_at'])

    def reschedule(
        self, customer_id: str, appointment_id: int, day: str, professional: str, hour: str,
        *, original_start: str, original_professional: str, db: sqlite3.Connection | None = None,
    ) -> dict:
        with _measure_booking('reschedule'), self.connect(write=True, db=db) as connection:
            appointment = self.future_appointment(customer_id, appointment_id, db=connection)
            if (appointment is None or appointment['start_at'] != original_start
                    or appointment['professional'] != original_professional):
                raise BookingError('O agendamento original não está mais disponível para alteração.')
            start, end = self._validate_slot(
                appointment['service'], day, professional, hour, self.duration(appointment),
            )
            if (start, professional) == (original_start, original_professional):
                raise BookingError('Escolha um novo horário ou profissional.')
            self._check_overlap(connection, customer_id, appointment['service'], professional, start, end, appointment_id)
            connection.execute(
                'UPDATE appointments SET professional=?, start_at=?, end_at=? WHERE id=? AND customer_id=?',
                (professional, start, end, appointment_id, customer_id),
            )
            return dict(connection.execute('SELECT * FROM appointments WHERE id=?', (appointment_id,)).fetchone())

    def last_past_professional(
        self, customer_id: str, *, db: sqlite3.Connection | None = None,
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
        return row['professional'] if row is not None and row['professional'] in PROS else None

    def list(self, customer_id=None, *, db: sqlite3.Connection | None = None):
        with self.connect(db=db) as db:
            if customer_id is None: rows = db.execute('SELECT * FROM appointments ORDER BY start_at,id').fetchall()
            else: rows = db.execute('SELECT * FROM appointments WHERE customer_id=? ORDER BY start_at,id',(customer_id,)).fetchall()
            return [dict(r) for r in rows]
    def cancel(self, customer_id, appointment_id, *, db: sqlite3.Connection | None = None):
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
