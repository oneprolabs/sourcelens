import assert from 'node:assert/strict'
import test from 'node:test'

import {
  calendarDays,
  dateInZone,
  reportTaskColors,
  shiftMonth
} from '../src/utils/reportCalendar.js'

test('calendar renders only weeks that intersect the selected month', () => {
  const february = calendarDays('2027-02')
  assert.equal(february.length, 28)
  assert.equal(february[0].date, '2027-02-01')
  assert.equal(february.at(-1).date, '2027-02-28')
  const may = calendarDays('2026-05')
  assert.equal(may.length, 35)
  assert.deepEqual(may[0], { date: '2026-04-27', day: 27, inMonth: false })
  assert.equal(may.at(-1).date, '2026-05-31')
  const august = calendarDays('2026-08')
  assert.equal(august.length, 42)
  assert.equal(august.at(-1).inMonth, false)
})

test('report date is computed in the workspace zone across a UTC month boundary', () => {
  const instant = '2026-12-31T18:00:00Z'
  assert.equal(dateInZone(instant, 'Asia/Shanghai'), '2027-01-01')
  assert.equal(dateInZone(instant, 'UTC'), '2026-12-31')
  assert.equal(shiftMonth('2026-12', 1), '2027-01')
})

test('authorized report tasks keep distinct colors when the list order changes', () => {
  const tasks = Array.from({ length: 13 }, (_, i) => ({ uuid: `task-${i}` }))
  const colors = reportTaskColors(tasks)
  assert.equal(new Set(colors.values()).size, tasks.length)
  assert.deepEqual(reportTaskColors([...tasks].reverse()), colors)
})
