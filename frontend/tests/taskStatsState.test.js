import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

import { parseStatisticsCount } from '../src/admin/utils/statisticsState.js'

const ref = (value) => ({ value })

test('task statistics keeps the newest filter result and offers retry after an error', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/TaskManagement/Stats.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function fetchStats()')
  const end = source.indexOf('\nasync function fetchUserOptions()', start)
  const requests = []
  const context = vm.createContext({
    requestId: 0,
    loading: ref(false),
    loadFailed: ref(false),
    stats: ref(null),
    startDate: ref('2026-01-01'),
    endDate: ref('2026-12-31'),
    granularity: ref('year'),
    userScope: ref(''),
    preferencesStore: { currentTimezone: 'Asia/Shanghai' },
    taskManagementApi: {
      getStats: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    },
    extractResponseData: (data) => data,
    parseStatisticsCount
  })
  vm.runInContext(source.slice(start, end), context)
  const older = vm.runInContext('fetchStats()', context)
  context.userScope.value = '5'
  const newer = vm.runInContext('fetchStats()', context)
  requests[1].resolve({ total: 9 })
  await newer
  requests[0].reject(new Error('late failure'))
  await older
  assert.equal(context.stats.value.total, 9)
  assert.equal(context.loadFailed.value, false)
  assert.equal(requests[1].params.created_by, '5')
  assert.equal(requests[1].params.timezone, 'Asia/Shanghai')
  const failed = vm.runInContext('fetchStats()', context)
  requests[2].reject(new Error('offline'))
  await failed
  assert.equal(context.stats.value, null)
  assert.equal(context.loadFailed.value, true)
  const retry = vm.runInContext('fetchStats()', context)
  assert.equal(context.loadFailed.value, true)
  assert.equal(context.loading.value, true)
  requests[3].resolve({ total: 3 })
  await retry
  assert.equal(context.stats.value.total, 3)
  assert.equal(context.loadFailed.value, false)
  assert.equal(context.loading.value, false)

  const invalid = vm.runInContext('fetchStats()', context)
  requests[4].resolve({ total: 'VARIABLE=fixture-value' })
  await invalid
  assert.equal(context.stats.value, null)
  assert.equal(context.loadFailed.value, true)
})

test('task statistics defaults to the calendar date in the selected timezone', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/TaskManagement/Stats.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('function formatDate(date)')
  const end = source.indexOf('\nfunction onDayChange()', start)
  const context = vm.createContext({
    Date,
    preferencesStore: { currentTimezone: 'America/New_York' },
    formatInTimeZone: (_date, zone) =>
      zone === 'America/New_York' ? '2026-12-31' : '2027-01-01',
    calendarDateInTimeZone: (_date, zone) =>
      zone === 'America/New_York' ? '2026-12-31' : '2027-01-01',
    selectedDay: ref(''),
    selectedMonth: ref(0),
    selectedYear: ref(0),
    startDate: ref(''),
    endDate: ref(''),
    granularity: ref('day')
  })
  vm.runInContext(source.slice(start, end), context)
  vm.runInContext('setDefaultDates()', context)
  assert.equal(context.startDate.value, '2026-12-31')
  context.granularity.value = 'month'
  vm.runInContext('setDefaultDates()', context)
  assert.equal(context.startDate.value, '2026-12-01')
  assert.equal(context.endDate.value, '2026-12-31')
  context.preferencesStore.currentTimezone = 'Asia/Shanghai'
  context.granularity.value = 'year'
  vm.runInContext('setDefaultDates()', context)
  assert.equal(context.startDate.value, '2027-01-01')
  assert.equal(context.endDate.value, '2027-12-31')
})

test('task list and statistics use the preferred date across system DST gaps', () => {
  const list = new URL(
    '../src/admin/pages/TaskManagement/List.vue',
    import.meta.url
  )
  const stats = new URL(
    '../src/admin/pages/TaskManagement/Stats.vue',
    import.meta.url
  )
  const zoneUtils = new URL('../src/utils/timezone.js', import.meta.url)
  for (const timezone of ['America/New_York', 'America/Nuuk']) {
    const result = execFileSync(
      process.execPath,
      [
        '--input-type=module',
        '--eval',
        `
        import { readFileSync } from 'node:fs'
        import vm from 'node:vm'
        import { formatInTimeZone } from 'date-fns-tz'
        import { calendarDateInTimeZone, formatZonedTimestamp } from ${JSON.stringify(zoneUtils.href)}
        const list = readFileSync(new URL(${JSON.stringify(list.href)}), 'utf8')
        const stats = readFileSync(new URL(${JSON.stringify(stats.href)}), 'utf8')
        const instant = ${JSON.stringify(timezone === 'America/New_York' ? '2026-03-08T02:30:00Z' : '2026-03-28T23:30:00Z')}
        class FixedDate extends Date { constructor(...args) { super(...(args.length ? args : [instant])) } }
        const context = vm.createContext({ Date: FixedDate, preferencesStore: { currentTimezone: 'UTC' }, formatInTimeZone, calendarDateInTimeZone, formatZonedTimestamp })
        vm.runInContext(list.slice(list.indexOf('function formatDate(val)'), list.indexOf('async function loadTasks()')), context)
        vm.runInContext(stats.slice(stats.indexOf('function todayInPreferenceTimezone()'), stats.indexOf('function setDefaultDates()')), context)
        console.log(JSON.stringify({ row: vm.runInContext('formatDate(' + JSON.stringify(instant) + ')', context), today: vm.runInContext('todayInPreferenceTimezone()', context) }))
      `
      ],
      { env: { ...process.env, TZ: timezone }, encoding: 'utf8' }
    )
    assert.deepEqual(
      JSON.parse(result),
      timezone === 'America/New_York'
        ? { row: '2026-03-08 02:30', today: '2026-03-08' }
        : { row: '2026-03-28 23:30', today: '2026-03-28' }
    )
  }
})
