export const BUSINESS_ZONE = "America/Sao_Paulo";
const businessDate = new Intl.DateTimeFormat("en-CA", {
  timeZone: BUSINESS_ZONE, year: "numeric", month: "2-digit", day: "2-digit",
});
export const businessToday = (now = new Date()) => businessDate.format(now);
export const utcDay = (day: string) => new Date(day + "T00:00:00Z");
export const dateKey = (date: Date) => date.toISOString().slice(0, 10);
export function addDays(day: string, amount: number) {
  const date = utcDay(day);
  date.setUTCDate(date.getUTCDate() + amount);
  return dateKey(date);
}
export function weekDays(day: string) {
  const monday = addDays(day, -((utcDay(day).getUTCDay() + 6) % 7));
  return Array.from({ length: 7 }, (_, index) => addDays(monday, index));
}
export function moveMonth(day: string, offset: number) {
  const date = utcDay(day.slice(0, 7) + "-01");
  date.setUTCMonth(date.getUTCMonth() + offset);
  const end = new Date(date);
  end.setUTCMonth(end.getUTCMonth() + 1, 0);
  date.setUTCDate(Math.min(Number(day.slice(-2)), end.getUTCDate()));
  return dateKey(date);
}

const shortDate = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeZone: "UTC" });
const longDate = new Intl.DateTimeFormat("pt-BR", { dateStyle: "full", timeZone: "UTC" });
const monthDate = new Intl.DateTimeFormat("pt-BR", { month: "long", year: "numeric", timeZone: "UTC" });
export const formatDay = (day: string, long = false) => (long ? longDate : shortDate).format(utcDay(day));
export const formatMonth = (day: string) => monthDate.format(utcDay(day));
export const formatWeek = (days: string[]) => formatDay(days[0]) + " a " + formatDay(days[6]);
export const weekdays = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

const instant = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: BUSINESS_ZONE });
export const formatInstant = (value: string | null) => value ? instant.format(new Date(value)) : "Data indisponível";
const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
export const money = (value: number) => brl.format(value);

export function appointmentsByDay<T extends { id: number; start_at: string; professional?: string }>(
  appointments: T[], filter = "",
) {
  const result = new Map<string, T[]>();
  for (const row of appointments) {
    if (filter && row.professional !== filter) continue;
    const date = row.start_at.slice(0, 10);
    const rows = result.get(date) ?? [];
    rows.push(row);
    result.set(date, rows);
  }
  for (const rows of result.values()) rows.sort((a, b) => a.start_at.localeCompare(b.start_at) || a.id - b.id);
  return result;
}
