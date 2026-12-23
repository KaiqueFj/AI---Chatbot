"use client";

import { useEffect, useRef } from "react";
import FullCalendar from "@fullcalendar/react";
import dayGrid from "@fullcalendar/daygrid";
import ptBr from "@fullcalendar/core/locales/pt-br";
import { Button } from "@/components/ui/button";
import type { Appointment, Service } from "@/lib/contracts";
import { dateKey, formatDay, utcDay, weekdays } from "@/lib/dates";
import { AppointmentButton } from "./appointment-button";

const plugins = [dayGrid];
export function CalendarGrid({ view, day, today, grouped, ready, services, onSelect, onOpen }: {
  view: "week" | "month"; day: string; today: string; grouped: Map<string, Appointment[]>; ready: boolean;
  services: Record<string, Service>; onSelect: (day: string) => void; onOpen: (row: Appointment) => void;
}) {
  const calendar = useRef<FullCalendar>(null);
  useEffect(() => {
    const instance = calendar.current?.getApi();
    if (instance && (day < dateKey(instance.view.currentStart) || day >= dateKey(instance.view.currentEnd))) {
      // FullCalendar can call flushSync during navigation. Wait for React's commit to finish.
      let cancelled = false;
      queueMicrotask(() => {
        if (!cancelled) instance.gotoDate(day);
      });
      return () => { cancelled = true; };
    }
  }, [day, view]);

  return <div className={"calendar-grid " + view}>
    <FullCalendar key={view} ref={calendar} plugins={plugins} locale={ptBr} firstDay={1}
      headerToolbar={false} initialView={view === "week" ? "dayGridWeek" : "dayGridMonth"}
      initialDate={day} now={today} timeZone="UTC" height="auto" fixedWeekCount={false}
      dayHeaderContent={({ date }) => weekdays[(date.getUTCDay() + 6) % 7]}
      dayCellContent={({ date }) => {
        // This grid represents calendar dates. The API's appointment timestamps are São Paulo wall time.
        const key = dateKey(date);
        const rows = ready ? grouped.get(key) ?? [] : [];
        return <div className="calendar-cell">
          <Button className="calendar-date" aria-current={key === today ? "date" : undefined} aria-pressed={key === day}
            aria-label={formatDay(key, true) + (ready ? ", " + rows.length + " agendamento(s)" : "")}
            onClick={() => {
              onSelect(key);
              if (view === "month" && utcDay(key).getUTCMonth() !== utcDay(day).getUTCMonth()) {
                requestAnimationFrame(() => document.querySelector<HTMLButtonElement>(".calendar-date[aria-pressed=true]")?.focus());
              }
            }}>
            {Number(key.slice(-2))}
            {rows.length > 0 && <span className={"date-count" + (rows.every((row) => row.status === "cancelled") ? " only-cancelled" : "")}>{rows.length}</span>}
          </Button>
          {view === "week" && rows.length > 0 && <div className="week-entries">
            {rows.map((row) => <AppointmentButton key={row.id} row={row} services={services} onOpen={onOpen} />)}
          </div>}
        </div>;
      }} />
  </div>;
}
