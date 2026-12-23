"use client";

import { Bar, BarChart, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { Intro, Panel } from "@/components/dashboard-ui";
import { Button } from "@/components/ui/button";
import { businessToday, formatWeek, money, weekdays, weekDays } from "@/lib/dates";
import { useAgenda } from "./agenda/agenda";

export function Overview({ openAgenda }: { openAgenda: () => void }) {
  const appointments = useAgenda();
  const days = weekDays(businessToday());
  const rows = appointments.data?.appointments.filter((row) => days.includes(row.start_at.slice(0, 10))) ?? [];
  const confirmed = rows.filter((row) => row.status === "confirmed");
  const cancelled = rows.filter((row) => row.status === "cancelled");
  const value = confirmed.reduce((sum, row) => sum + row.price, 0);
  const daily = days.map((date, index) => {
    const active = confirmed.filter((row) => row.start_at.startsWith(date)).length;
    const inactive = cancelled.filter((row) => row.start_at.startsWith(date)).length;
    return { day: weekdays[index], confirmed: active, cancelled: inactive, total: active + inactive };
  });
  const peak = Math.max(1, ...daily.map((row) => row.total));
  const totals = new Map<string, number>();
  for (const row of confirmed) totals.set(row.professional, (totals.get(row.professional) ?? 0) + 1);
  const team = [...totals].sort(([a, countA], [b, countB]) => countB - countA || a.localeCompare(b, "pt-BR"));
  const ready = appointments.isSuccess;

  return <>
    <Intro action={<Button onClick={openAgenda}>Abrir agenda →</Button>}>Indicadores da semana atual no horário de São Paulo.</Intro>
    <p id="overview-status" role="status">{ready ? formatWeek(days) : appointments.isError
      ? "Não foi possível carregar os indicadores. Abra a agenda para atualizar." : "Carregando indicadores…"}</p>
    <div className="stats">
      <article className="panel"><h2>Confirmados</h2><strong>{ready ? confirmed.length : "—"}</strong></article>
      <article className="panel"><h2>Cancelados</h2><strong>{ready ? cancelled.length : "—"}</strong></article>
      <article className="panel"><h2>Valor agendado</h2><strong>{ready ? money(value) : "—"}</strong><p>Valor dos horários confirmados, sem registro de recebimentos.</p></article>
    </div>
    <div className="overview-charts">
      <Panel><h2>Movimento da semana</h2>{ready && <>
        <div aria-hidden="true">
          <div className="chart-axis chart-totals">
            {daily.map(({ day, total }) => <strong key={day}>{total}</strong>)}
          </div>
          <ResponsiveContainer width="100%" height={122} minWidth={0}>
            <BarChart data={daily} maxBarSize={29} barCategoryGap="35%" margin={{ top: 0, right: 0, left: 0, bottom: 0 }} accessibilityLayer={false}>
              <XAxis dataKey="day" hide />
              <YAxis domain={[0, peak]} hide />
              <Bar dataKey="confirmed" stackId="activity" fill="var(--accent)" isAnimationActive={false} />
              <Bar dataKey="cancelled" stackId="activity" fill="var(--cancel-bar)" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
          <div className="chart-axis chart-days">
            {daily.map(({ day }) => <small key={day}>{day}</small>)}
          </div>
        </div>
        <ul className="sr-only">{daily.map((row) => <li key={row.day}>{row.day}: {row.confirmed} confirmados, {row.cancelled} cancelados</li>)}</ul>
        <p className="chart-legend"><span>Confirmados</span><span className="cancelled-key">Cancelados</span></p>
      </>}</Panel>
      <Panel><h2>Confirmados por profissional</h2>{ready && (team.length ? team.map(([name, count]) =>
        <div className="team-row" key={name}><span>{name}</span><strong>{count}</strong>
          <div className="team-track" aria-hidden="true"><span style={{ width: count / team[0][1] * 100 + "%" }} /></div>
        </div>) : <p className="empty">Nenhum agendamento confirmado nesta semana.</p>)}</Panel>
    </div>
  </>;
}
