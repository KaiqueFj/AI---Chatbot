import {addDays, appointmentsByDay, businessToday, calendarMonth, formatDay, moveMonth, weekDays} from './calendar.js';

const byId = id => document.getElementById(id);
const weekdays = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'];
const monthFormat = new Intl.DateTimeFormat('pt-BR', {month: 'long', year: 'numeric', timeZone: 'UTC'});
const currency = new Intl.NumberFormat('pt-BR', {style: 'currency', currency: 'BRL'});
export const money = value => currency.format(value);

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, action, className) {
  const node = element('button', text, className);
  node.type = 'button';
  node.addEventListener('click', action);
  return node;
}

export function setupAgenda(onRefresh) {
  const filter = byId('professional');
  const grid = byId('calendar-grid');
  const status = byId('agenda-status');
  const dialog = byId('appointment-dialog');
  const viewButtons = [...document.querySelectorAll('[data-calendar-view]')];
  let selectedDay = businessToday();
  let view = 'week';
  let services = {};
  let staff = [];
  let grouped = new Map();
  let state = 'loading';
  let request = 0;

  const serviceName = row => Object.hasOwn(services, row.service) ? services[row.service].name : row.service;
  const statusName = row => ({confirmed: 'Confirmado', cancelled: 'Cancelado'}[row.status] ?? row.status);
  const rowsFor = day => grouped.get(day) ?? [];
  const visibleRows = day => rowsFor(day).filter(row => !filter.value || row.professional === filter.value);

  function showDetails(row) {
    const values = [
      ['Agendamento', '#' + row.id],
      ['Serviço', serviceName(row)],
      ['Profissional', row.professional],
      ['Início', formatDay(row.start_at.slice(0, 10)) + ' · ' + row.start_at.slice(11, 16)],
      ['Término', formatDay(row.end_at.slice(0, 10)) + ' · ' + row.end_at.slice(11, 16)],
      ['Valor registrado', money(row.price)],
      ['Status', statusName(row)],
    ];
    byId('appointment-details').replaceChildren(...values.flatMap(([label, value]) => [
      element('dt', label), element('dd', value),
    ]));
    dialog.showModal();
  }

  function appointment(row) {
    const card = button(undefined, () => showDetails(row), 'appointment');
    card.dataset.status = row.status;
    card.setAttribute('aria-label', serviceName(row) + ', ' + row.professional + ', ' +
      row.start_at.slice(11, 16) + ', ' + statusName(row));
    card.append(
      element('span', row.start_at.slice(11, 16), 'appointment-time'),
      element('strong', serviceName(row)),
      element('small', row.professional),
      element('small', statusName(row), 'appointment-status'),
    );
    return card;
  }

  function dayCell(day, today) {
    const rows = visibleRows(day);
    const cell = element('div', undefined, 'calendar-cell');
    const dateButton = button(String(Number(day.slice(-2))), () => {
      selectedDay = day;
      renderCalendar();
    }, 'calendar-date');
    dateButton.dataset.day = day;
    dateButton.setAttribute('aria-label', formatDay(day, true) +
      (state === 'ready' ? ', ' + rows.length + ' agendamento(s)' : ''));
    dateButton.setAttribute('aria-pressed', String(day === selectedDay));
    if (day === today) dateButton.setAttribute('aria-current', 'date');
    if (view === 'month' && day.slice(0, 7) !== selectedDay.slice(0, 7)) cell.classList.add('outside-month');
    if (rows.length) {
      const count = element('span', String(rows.length), 'date-count');
      count.classList.toggle('only-cancelled', rows.every(row => row.status === 'cancelled'));
      dateButton.append(count);
    }
    cell.append(dateButton);
    if (view === 'week' && rows.length) {
      const entries = element('div', undefined, 'week-entries');
      entries.append(...rows.map(appointment));
      cell.append(entries);
    }
    return cell;
  }

  function renderCalendar() {
    const today = businessToday();
    const days = view === 'month' ? calendarMonth(selectedDay) : weekDays(selectedDay);
    byId('period-title').textContent = {
      day: () => formatDay(selectedDay, true),
      week: () => formatDay(days[0]) + ' a ' + formatDay(days[6]),
      month: () => monthFormat.format(new Date(selectedDay + 'T00:00:00Z')),
    }[view]();
    for (const control of viewButtons) {
      control.setAttribute('aria-pressed', String(control.dataset.calendarView === view));
    }
    grid.hidden = view === 'day';
    grid.className = 'calendar-grid ' + view;
    const focusedDay = grid.contains(document.activeElement) ? document.activeElement.dataset.day : null;
    grid.replaceChildren(...(view === 'day' ? [] : [
      ...weekdays.map(label => element('span', label, 'weekday')),
      ...days.map(day => dayCell(day, today)),
    ]));
    if (focusedDay) [...grid.querySelectorAll('[data-day]')].find(node => node.dataset.day === focusedDay)?.focus();

    status.textContent = {
      loading: 'Carregando agenda…', error: 'Não foi possível atualizar a agenda. Tente atualizar novamente.', ready: '',
    }[state];
    const results = byId('appointments');
    const rows = visibleRows(selectedDay);
    byId('day-agenda').hidden = state !== 'ready';
    byId('appointment-day').textContent = view === 'day' ? 'Horários do dia' : formatDay(selectedDay, true);
    results.replaceChildren(...(rows.length ? rows.map(appointment) : [
      element('p', filter.value ? 'Nenhum agendamento deste profissional no dia.' : 'Nenhum agendamento neste dia.', 'empty'),
    ]));
  }

  function renderOverview() {
    const days = weekDays(businessToday());
    const rows = days.flatMap(rowsFor);
    const confirmed = rows.filter(row => row.status === 'confirmed');
    const cancelled = rows.filter(row => row.status === 'cancelled');
    const ready = state === 'ready';
    byId('confirmed').textContent = ready ? confirmed.length : '—';
    byId('cancelled').textContent = ready ? cancelled.length : '—';
    byId('scheduled-value').textContent = ready ? money(confirmed.reduce((total, row) => total + row.price, 0)) : '—';
    byId('overview-status').textContent = {
      ready: formatDay(days[0]) + ' a ' + formatDay(days[6]),
      loading: 'Carregando indicadores…',
      error: 'Não foi possível carregar os indicadores. Abra a agenda para atualizar.',
    }[state];
    const chart = byId('week-chart');
    const team = byId('team-chart');
    chart.replaceChildren();
    team.replaceChildren();
    if (!ready) return;

    const daily = days.map(day => ({
      confirmed: rowsFor(day).filter(row => row.status === 'confirmed').length,
      cancelled: rowsFor(day).filter(row => row.status === 'cancelled').length,
    }));
    const peak = Math.max(1, ...daily.map(day => day.confirmed + day.cancelled));
    const plot = element('div', undefined, 'week-chart');
    daily.forEach(({confirmed, cancelled}, index) => {
      const column = element('div', undefined, 'chart-column');
      const bars = element('div', undefined, 'chart-bars');
      bars.setAttribute('role', 'img');
      bars.setAttribute('aria-label', weekdays[index] + ': ' + confirmed + ' confirmados, ' + cancelled + ' cancelados');
      bars.title = bars.getAttribute('aria-label');
      const activeBar = element('span', undefined, 'confirmed-bar');
      const cancelledBar = element('span', undefined, 'cancelled-bar');
      activeBar.style.height = (confirmed / peak * 100) + '%';
      cancelledBar.style.height = (cancelled / peak * 100) + '%';
      bars.append(activeBar, cancelledBar);
      column.append(element('strong', String(confirmed + cancelled)), bars, element('small', weekdays[index]));
      plot.append(column);
    });
    const legend = element('p', undefined, 'chart-legend');
    legend.append(element('span', 'Confirmados', 'confirmed-key'), element('span', 'Cancelados', 'cancelled-key'));
    chart.append(plot, legend);

    const totals = new Map();
    for (const row of confirmed) totals.set(row.professional, (totals.get(row.professional) ?? 0) + 1);
    const sorted = [...totals].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'pt-BR'));
    for (const [name, count] of sorted) {
      const entry = element('div', undefined, 'team-row');
      const track = element('div', undefined, 'team-track');
      const bar = element('span');
      bar.style.width = (count / sorted[0][1] * 100) + '%';
      track.append(bar);
      entry.append(element('span', name), element('strong', String(count)), track);
      team.append(entry);
    }
    if (!sorted.length) team.append(element('p', 'Nenhum agendamento confirmado nesta semana.', 'empty'));
  }

  function render() {
    const selected = filter.value;
    const professionals = new Set(staff);
    for (const rows of grouped.values()) for (const row of rows) professionals.add(row.professional);
    filter.replaceChildren(new Option('Todos', ''), ...[...professionals]
      .sort((a, b) => a.localeCompare(b, 'pt-BR')).map(name => new Option(name, name)));
    filter.value = professionals.has(selected) ? selected : '';
    renderCalendar();
    renderOverview();
  }

  function move(offset) {
    selectedDay = view === 'month' ? moveMonth(selectedDay, offset) : addDays(selectedDay, view === 'week' ? offset * 7 : offset);
    renderCalendar();
  }
  byId('previous-period').addEventListener('click', () => move(-1));
  byId('next-period').addEventListener('click', () => move(1));
  byId('today').addEventListener('click', () => {
    selectedDay = businessToday();
    renderCalendar();
  });
  filter.addEventListener('change', renderCalendar);
  for (const control of viewButtons) {
    control.addEventListener('click', () => {
      view = control.dataset.calendarView;
      renderCalendar();
    });
  }
  byId('agenda-refresh').addEventListener('click', onRefresh);
  render();

  return {
    setCatalog(catalog, professionals) {
      services = catalog;
      staff = professionals;
      render();
    },
    clear() {
      request++;
      dialog.close();
      byId('appointment-details').replaceChildren();
      filter.value = '';
      grouped.clear();
      selectedDay = businessToday();
      view = 'week';
      state = 'loading';
      render();
    },
    async refresh(load, isCurrent) {
      const current = ++request;
      const refresh = byId('agenda-refresh');
      refresh.disabled = true;
      try {
        const {appointments} = await load();
        if (!isCurrent() || current !== request) return;
        grouped = appointmentsByDay(appointments);
        state = 'ready';
      } catch {
        if (!isCurrent() || current !== request) return;
        grouped.clear();
        state = 'error';
      }
      refresh.disabled = false;
      render();
    },
  };
}
