import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { parseStatisticsCount } from '../src/admin/utils/statisticsState.js'

const ref = (value) => ({ value })

test('notification statistics uses the latest filter result and supports retry', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Notifications/Stats.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function fetchStats()')
  const end = source.indexOf('\nfunction goToRecords()', start)
  assert.ok(start >= 0 && end > start)
  const requests = []
  const context = vm.createContext({
    statsRequestId: 0,
    loading: ref(false),
    statsError: ref(false),
    statsData: ref(null),
    parseStatisticsCount,
    startDate: ref('2026-11-20'),
    endDate: ref('2026-11-20'),
    granularity: ref('day'),
    userScope: ref(''),
    preferencesStore: { currentTimezone: 'Asia/Shanghai' },
    notificationsAdminApi: {
      getStats: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    }
  })
  vm.runInContext(source.slice(start, end), context)
  const oldRequest = vm.runInContext('fetchStats()', context)
  context.granularity.value = 'year'
  context.startDate.value = '2026-01-01'
  context.endDate.value = '2026-12-31'
  context.userScope.value = '5'
  const currentRequest = vm.runInContext('fetchStats()', context)
  requests[1].resolve({ summary: { total: 3 } })
  await currentRequest
  requests[0].reject(new Error('late failure'))
  await oldRequest
  assert.equal(context.statsData.value.summary.total, 3)
  assert.equal(context.statsError.value, false)
  assert.equal(requests[1].params.granularity, 'year')
  assert.equal(requests[1].params.start_date, '2026-01-01')
  assert.equal(requests[1].params.user_id, '5')
  assert.equal(requests[1].params.timezone, 'Asia/Shanghai')

  const failedRequest = vm.runInContext('fetchStats()', context)
  requests[2].reject(new Error('offline'))
  await failedRequest
  assert.equal(context.statsError.value, true)
  assert.equal(context.statsData.value, null)
  const retry = vm.runInContext('fetchStats()', context)
  assert.equal(context.statsError.value, true)
  assert.equal(context.loading.value, true)
  requests[3].resolve({ summary: { total: 0 } })
  await retry
  assert.equal(context.statsData.value.summary.total, 0)
  assert.equal(context.statsError.value, false)
  assert.equal(context.loading.value, false)
})
