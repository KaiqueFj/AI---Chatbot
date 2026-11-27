import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

const source = await readFile(new URL('../app/static/calendar.js', import.meta.url), 'utf8');
const {addDays, appointmentsByDay, businessToday, formatDay, weekDays} =
  await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));

test('today follows São Paulo around midnight UTC', () => {
  assert.equal(businessToday(new Date('2026-11-27T02:59:59Z')), '2026-11-26');
  assert.equal(businessToday(new Date('2026-11-27T03:00:00Z')), '2026-11-27');
});

test('weeks start Monday and navigation crosses month and year boundaries', () => {
  assert.deepEqual(weekDays('2027-01-03'), [
    '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31',
    '2027-01-01', '2027-01-02', '2027-01-03',
  ]);
  assert.equal(addDays('2026-12-31', 7), '2027-01-07');
  assert.equal(addDays('2027-01-07', -7), '2026-12-31');
  assert.equal(formatDay('2026-12-31'), '31/12/2026');
});

test('appointments keep their local date and sort by time without dropping cancelled rows', () => {
  const rows = [
    {id: 1, start_at: '2026-11-27T19:30:00', status: 'confirmed'},
    {id: 2, start_at: '2026-11-27T09:00:00', status: 'cancelled'},
    {id: 3, start_at: '2026-11-28T09:00:00', status: 'confirmed'},
  ];
  const grouped = appointmentsByDay(rows);
  assert.deepEqual(grouped.get('2026-11-27'), [rows[1], rows[0]]);
  assert.deepEqual(grouped.get('2026-11-28'), [rows[2]]);
  assert.equal(grouped.get('2026-11-29'), undefined);
  assert.deepEqual(rows.map(row => row.id), [1, 2, 3]);
});
