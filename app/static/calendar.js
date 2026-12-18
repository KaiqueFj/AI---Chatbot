const businessDate = new Intl.DateTimeFormat('pt-BR', {
  timeZone: 'America/Sao_Paulo',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

export function businessToday(now = new Date()) {
  const parts = Object.fromEntries(businessDate.formatToParts(now).map(({type, value}) => [type, value]));
  return [parts.year, parts.month, parts.day].join('-');
}

function civilDate(day) {
  return new Date(day + 'T00:00:00Z');
}

export function addDays(day, amount) {
  const date = civilDate(day);
  date.setUTCDate(date.getUTCDate() + amount);
  return date.toISOString().slice(0, 10);
}

export function weekDays(day) {
  const monday = addDays(day, -((civilDate(day).getUTCDay() + 6) % 7));
  return Array.from({length: 7}, (_, index) => addDays(monday, index));
}

export function moveMonth(day, offset) {
  const target = civilDate(day.slice(0, 7) + '-01');
  target.setUTCMonth(target.getUTCMonth() + offset);
  const end = new Date(target);
  end.setUTCMonth(end.getUTCMonth() + 1, 0);
  target.setUTCDate(Math.min(Number(day.slice(-2)), end.getUTCDate()));
  return target.toISOString().slice(0, 10);
}

export function calendarMonth(day) {
  const first = day.slice(0, 7) + '-01';
  const last = addDays(moveMonth(first, 1), -1);
  const start = weekDays(first)[0];
  const end = weekDays(last)[6];
  const days = [];
  for (let date = start; date <= end; date = addDays(date, 1)) days.push(date);
  return days;
}

export function appointmentsByDay(appointments) {
  const grouped = new Map();
  for (const appointment of appointments) {
    // The API stores appointment times as local São Paulo wall-clock values.
    const day = appointment.start_at.slice(0, 10);
    if (!grouped.has(day)) grouped.set(day, []);
    grouped.get(day).push(appointment);
  }
  for (const rows of grouped.values()) {
    rows.sort((a, b) => a.start_at.localeCompare(b.start_at) || a.id - b.id);
  }
  return grouped;
}

const shortDate = new Intl.DateTimeFormat('pt-BR', {day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC'});
const longDate = new Intl.DateTimeFormat('pt-BR', {dateStyle: 'full', timeZone: 'UTC'});

export function formatDay(day, long = false) {
  return (long ? longDate : shortDate).format(civilDate(day));
}
