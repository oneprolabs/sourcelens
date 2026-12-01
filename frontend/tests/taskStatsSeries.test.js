import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

import { parseStatisticsCount } from '../src/admin/utils/statisticsState.js'

test('task chart uses real status buckets and retains the legacy total fallback', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/TaskManagement/Stats.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('function bucketLabel(')
  const end = source.indexOf('\nconst seriesChartOptions', start)
  assert.ok(start >= 0 && end > start)
  const context = vm.createContext({
    seriesItems: { value: [] },
    granularity: { value: 'day' },
    parseStatisticsCount,
    statusColors: { value: { success: '#19b5a0', failure: '#d4503f' } },
    computed: (callback) => ({
      get value() {
        return callback()
      }
    }),
    t: (key) => key.split('.').at(-1)
  })
  vm.runInContext(
    source.slice(start, end) +
      '\nglobalThis.chart = seriesChartData; globalThis.axis = seriesAxisMax',
    context
  )

  context.seriesItems.value = [
    { bucket: '01:00', count: 5, success: 2, failure: 1 },
    { bucket: '02:00', count: 2, success: 0, failure: 2 },
    {
      bucket: 'VARIABLE=fixture-value',
      success: '12345',
      failure: 'VARIABLE=fixture-value'
    }
  ]
  let chart = context.chart.value
  assert.deepEqual(
    Array.from(chart.datasets, (item) => item.label),
    ['success', 'failure']
  )
  assert.deepEqual(Array.from(chart.datasets[0].data), [2, 0, 12345])
  assert.deepEqual(Array.from(chart.datasets[1].data), [1, 2, null])
  assert.deepEqual(Array.from(chart.labels), ['01:00', '02:00', '—'])
  assert.equal(context.axis.value, 20000)

  context.seriesItems.value = [{ bucket: '01:00', count: 5 }]
  chart = context.chart.value
  assert.equal(chart.datasets.length, 1)
  assert.equal(chart.datasets[0].label, 'total')
  assert.deepEqual(Array.from(chart.datasets[0].data), [5])
})
