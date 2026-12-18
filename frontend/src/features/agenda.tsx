"use client";

import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import dynamic from "next/dynamic";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Intro, Panel } from "@/components/dashboard-ui";
import { api } from "@/lib/api";
import { useAdmin } from "@/lib/admin";
import type { Appointment, BusinessInfo, Service } from "@/lib/contracts";
import { addDays, businessToday, formatDay, formatMonth, formatWeek, money, moveMonth, weekDays } from "@/lib/dates";

const CalendarGrid = dynamic(() => import("./calendar-grid").then((module) => module.CalendarGrid), {
  ssr: false,
  loading: () => <p role="status">Carregando calendário…</p>,
});
const appointmentsKey = ["appointments"];
function useAppointments() {
  const access = useAdmin();
  return useQuery({ queryKey: appointmentsKey, queryFn: ({ signal }) => api.appointments({ ...access, signal }) });
}
const AgendaContext = createContext<ReturnType<typeof useAppointments> | null>(null);
export function AgendaProvider({ children }: { children: ReactNode }) {
  return <AgendaContext.Provider value={useAppointments()}>{children}</AgendaContext.Provider>;
}
export function useAgenda() {
  const query = useContext(AgendaContext);
  if (!query) throw new Error("AgendaProvider is required");
  return query;
}

const labels = { day: "Dia", week: "Semana", month: "Mês" };
type View = keyof typeof labels;
const views: View[] = ["day", "week", "month"];
export const appointmentStatus = (row: Appointment) => row.status === "cancelled" ? "Cancelado" : "Confirmado";
const serviceName = (row: Appointment, services: Record<string, Service>) =>
  Object.hasOwn(services, row.service) ? services[row.service].name : row.service;

export function AppointmentButton({ row, services, onOpen, showEnd = false }: {
  row: Appointment; services: Record<string, Service>; onOpen: (row: Appointment) => void; showEnd?: boolean;
}) {
  const time = row.start_at.slice(11, 16);
  const name = serviceName(row, services);
  const status = appointmentStatus(row);
  return <Button className="appointment" data-status={row.status}
    aria-label={[name, row.professional, time, status].join(", ")} aria-haspopup="dialog" onClick={() => onOpen(row)}>
    <span className="appointment-time">{time}{showEnd && " – " + row.end_at.slice(11, 16)}</span>
    <strong>{name}</strong><small>{row.professional}</small><small className="appointment-status">{status}</small>
  </Button>;
}

export function Agenda({ config }: { config: BusinessInfo }) {
  const query = useAgenda();
  const [view, setView] = useState<View>("week");
  const [day, setDay] = useState(businessToday);
  const [professional, setProfessional] = useState("");
  const [details, setDetails] = useState<Appointment>();
  const { services, professionals, hours } = config.business;
  const today = businessToday();
  const appointments = query.data?.appointments;
  const staff = useMemo(() => Array.from(new Set([...professionals, ...(appointments ?? []).map((row) => row.professional)]))
    .sort((a, b) => a.localeCompare(b, "pt-BR")), [appointments, professionals]);
  const filter = staff.includes(professional) ? professional : "";
  const grouped = useMemo(() => {
    const result = new Map<string, Appointment[]>();
    for (const row of appointments ?? []) {
      if (filter && row.professional !== filter) continue;
      const date = row.start_at.slice(0, 10);
      const rows = result.get(date) ?? [];
      rows.push(row);
      result.set(date, rows);
    }
    for (const rows of result.values()) rows.sort((a, b) => a.start_at.localeCompare(b.start_at) || a.id - b.id);
    return result;
  }, [appointments, filter]);
  const dayRows = grouped.get(day) ?? [];
  const title = view === "day" ? formatDay(day, true) : view === "week" ? formatWeek(weekDays(day)) : formatMonth(day);
  const move = (amount: number) => setDay((value) => view === "month" ? moveMonth(value, amount) : addDays(value, amount * (view === "week" ? 7 : 1)));
  const values = details && [
    ["Agendamento", "#" + details.id], ["Serviço", serviceName(details, services)], ["Profissional", details.professional],
    ...([["Início", details.start_at], ["Término", details.end_at]].map(([label, value]) =>
      [label, formatDay(value.slice(0, 10)) + " · " + value.slice(11, 16)])),
    ["Valor registrado", money(details.price)], ["Status", appointmentStatus(details)],
  ];

  return <>
    <Intro action={<Button disabled={query.isFetching} onClick={() => void query.refetch()}>Atualizar agenda</Button>}>
      Consulte os horários e acompanhe os atendimentos da equipe.
    </Intro>
    <Panel className="calendar-panel" aria-label="Calendário">
      <div className="calendar-toolbar">
        <div className="period-controls">
          <Button aria-label="Período anterior" onClick={() => move(-1)}><ChevronLeft size={19} aria-hidden="true" /></Button>
          <Button aria-label="Próximo período" onClick={() => move(1)}><ChevronRight size={19} aria-hidden="true" /></Button>
          <Button onClick={() => setDay(businessToday())}>Hoje</Button>
        </div>
        <div className="calendar-filters">
          <div className="professional-filter">
            <label htmlFor="agenda-professional">Profissional</label>
            <select id="agenda-professional" value={filter} onChange={(event) => setProfessional(event.target.value)}>
              <option value="">Todos</option>
              {staff.map((name) => <option key={name}>{name}</option>)}
            </select>
          </div>
          <div className="segmented" role="group" aria-label="Visualização da agenda">
            {views.map((name) => <Button key={name} aria-pressed={view === name} onClick={() => setView(name)}>{labels[name]}</Button>)}
          </div>
        </div>
      </div>
      <div className="calendar-heading"><h2 aria-live="polite">{title}</h2>{hours && <p>{hours}</p>}</div>
      <p id="agenda-status" role="status">{query.isPending ? "Carregando agenda…" : query.isError ? "Não foi possível atualizar a agenda. Tente atualizar novamente." : ""}</p>
      {view !== "day" && <CalendarGrid view={view} day={day} today={today} grouped={grouped}
        ready={query.isSuccess} services={services} onSelect={setDay} onOpen={setDetails} />}
      {query.isSuccess && <section id="day-agenda" aria-labelledby="appointment-day">
        <h3 id="appointment-day">{view === "day" ? "Horários do dia" : formatDay(day, true)}</h3>
        <div id="appointments">
          {dayRows.length ? dayRows.map((row) => <AppointmentButton key={row.id} row={row} services={services} onOpen={setDetails} showEnd={view === "day"} />)
            : <p className="empty">{filter ? "Nenhum agendamento deste profissional no dia." : "Nenhum agendamento neste dia."}</p>}
        </div>
      </section>}
    </Panel>
    {config.admin_auth_mode === "none" && <p className="hint">Agenda local sem autenticação. Use apenas dados fictícios.</p>}
    {values && <Dialog title="Detalhes do agendamento" onClose={() => setDetails(undefined)}>
      <dl id="appointment-details">{values.map(([label, value]) => <div className="contents" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </Dialog>}
  </>;
}
