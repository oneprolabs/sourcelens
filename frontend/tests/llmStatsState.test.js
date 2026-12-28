import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { createI18n } from 'vue-i18n'

import { resolveCostPresentation } from '../src/admin/utils/llmCostPresentation.js'

const source = await readFile(
  new URL('../src/admin/pages/LLM/Stats.vue', import.meta.url),
  'utf8'
)
const ref = (value) => ({ value })
const computed = (get) => ({
  get value() {
    return get()
  }
})

function extract(start, end) {
  const from = source.indexOf(start)
  const to = source.indexOf(end, from)
  assert.ok(from >= 0 && to >= 0)
  return source.slice(from, to + end.length)
}

test('unpriced call notes use the correct singular and plural in every language', async () => {
  for (const [locale, expected] of Object.entries({
    en: [
      '0 calls have no pricing',
      '1 call has no pricing',
      '2 calls have no pricing'
    ],
    es: [
      '0 llamadas sin precio',
      '1 llamada sin precio',
      '2 llamadas sin precio'
    ],
    'zh-CN': ['0 次调用未计价', '1 次调用未计价', '2 次调用未计价']
  })) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    const i18n = createI18n({
      legacy: false,
      locale,
      messages: { [locale]: messages }
    })
    const context = vm.createContext({
      resolveCostPresentation,
      t: i18n.global.t
    })
    vm.runInContext(extract('function costCoverageNote(', '\n}'), context)
    for (const [count, note] of expected.entries()) {
      assert.equal(
        context.costCoverageNote({
          cost_status: 'partial',
          unpriced_calls: count
        }),
        note
      )
    }
  }
})

test('usage statistics distinguish an empty period from real calls', () => {
  const context = vm.createContext({
    statsData: ref(null),
    byModel: ref([]),
    computed
  })
  vm.runInContext(extract('const hasUsageData = computed(', '\n})'), context)
  const hasData = () => vm.runInContext('hasUsageData.value', context)

  context.statsData.value = { summary: { total_calls: 0, total_tokens: 0 } }
  assert.equal(hasData(), false)
  context.statsData.value = { summary: { total_calls: '0', total_tokens: '0' } }
  assert.equal(hasData(), false)
  context.statsData.value.summary.total_calls = 1
  assert.equal(hasData(), true)
  context.statsData.value.summary.total_calls = 0
  context.byModel.value = [{ model: 'example' }]
  assert.equal(hasData(), true)
})

test('performance trends exclude unmeasured models and retain actual zeroes', () => {
  const context = vm.createContext({
    expectedBuckets: ref(['first', 'second']),
    seriesByModel: ref([]),
    formatBucketLabel: (bucket) => bucket,
    MODEL_CHART_COLORS: ref(['#6384f4'])
  })
  vm.runInContext(
    extract('function buildSeriesByModelChartData(', '\n}'),
    context
  )
  const buildChart = () =>
    vm.runInContext(
      "buildSeriesByModelChartData('avg_output_tps', { useNullForMissing: true })",
      context
    )

  context.seriesByModel.value = [
    { model: 'unmeasured', bucket: 'first', avg_output_tps: null }
  ]
  assert.equal(buildChart(), null)

  context.seriesByModel.value.push({
    model: 'measured',
    bucket: 'second',
    avg_output_tps: 0
  })
  const { datasets } = buildChart()
  assert.deepEqual(
    Array.from(datasets, ({ label }) => label),
    ['measured']
  )
  assert.deepEqual(Array.from(datasets[0].data), [null, 0])
})

test('token charts group real values by bucket and use the active theme palette', () => {
  const context = vm.createContext({
    expectedBuckets: ref(['first', 'second']),
    seriesByModel: ref([
      { model: 'alpha', bucket: 'first', total_tokens: 4 },
      { model: 'beta', bucket: 'first', total_tokens: 3 },
      { model: 'alpha', bucket: 'second', total_tokens: 2 }
    ]),
    seriesItems: ref([
      { bucket: 'first', total_tokens: 7 },
      { bucket: 'second', total_tokens: 2 }
    ]),
    tokenPeak: ref(null),
    formatBucketLabel: (bucket) => bucket,
    isDarkTheme: ref(false),
    t: () => 'Total',
    computed
  })
  const from = source.indexOf('const MODEL_CHART_COLORS =')
  const to = source.indexOf('const seriesByModelTokensChartData', from)
  assert.ok(from >= 0 && to > from)
  vm.runInContext(source.slice(from, to), context)
  for (const [dark, firstColor] of [
    [false, '#6384f4'],
    [true, '#7893ff']
  ]) {
    context.isDarkTheme.value = dark
    const chart = vm.runInContext(
      "buildSeriesByModelChartData('total_tokens', { bars: true })",
      context
    )
    assert.deepEqual(Array.from(chart.labels), ['first', 'second'])
    assert.deepEqual(
      Array.from(chart.datasets, (series) => ({
        label: series.label,
        values: Array.from(series.data),
        fill: series.backgroundColor,
        legend: series.borderColor
      })),
      [
        {
          label: 'alpha',
          values: [4, 2],
          fill: firstColor,
          legend: firstColor
        },
        { label: 'beta', values: [3, 0], fill: '#19b5a0', legend: '#19b5a0' }
      ]
    )
    const line = vm.runInContext(
      'totalTokensChartData.value.datasets[0]',
      context
    )
    assert.deepEqual(Array.from(line.data), [7, 2])
    assert.equal(line.borderColor, firstColor)
    assert.notEqual(line.backgroundColor, firstColor)
    assert.equal(line.pointRadius, 0)
  }
  context.tokenPeak.value = { bucket: 'first' }
  const peakLine = vm.runInContext(
    'totalTokensChartData.value.datasets[0]',
    context
  )
  assert.ok(peakLine.pointRadius({ dataIndex: 0 }) > 0)
  assert.equal(peakLine.pointRadius({ dataIndex: 1 }), 0)
  assert.notEqual(
    peakLine.pointBackgroundColor({ dataIndex: 0 }),
    peakLine.borderColor
  )
})

test('statistics requests keep the latest result and expose failures for retry', async () => {
  const requests = []
  const context = vm.createContext({
    statsRequestId: 0,
    loading: ref(false),
    error: ref(''),
    statsData: ref(null),
    granularity: ref('day'),
    usageTimezone: ref('Asia/Shanghai'),
    selectedDate: ref('2026-11-20'),
    selectedMonth: ref('2026-11'),
    selectedYear: ref(2026),
    selectedUserId: ref(''),
    isPlatform: ref(false),
    t: () => 'Load failed',
    llmAdminApi: {
      getTokenStats: (params) =>
        new Promise((resolve, reject) => {
          requests.push({ params, resolve, reject })
        })
    }
  })
  vm.runInContext(extract('async function fetchStats()', '\n}'), context)
  const oldRequest = vm.runInContext('fetchStats()', context)
  context.granularity.value = 'year'
  context.usageTimezone.value = 'America/New_York'
  const newRequest = vm.runInContext('fetchStats()', context)
  requests[1].resolve({ summary: { total_calls: 3 } })
  await newRequest
  requests[0].reject(new Error('stale failure'))
  await oldRequest
  assert.equal(context.statsData.value.summary.total_calls, 3)
  assert.equal(context.error.value, '')
  assert.equal(context.loading.value, false)
  assert.equal(requests[1].params.start_date, '2026-01-01')
  assert.equal(requests[0].params.timezone, 'Asia/Shanghai')
  assert.equal(requests[1].params.timezone, 'America/New_York')

  const failedRequest = vm.runInContext('fetchStats()', context)
  requests[2].reject(new Error('network error'))
  await failedRequest
  assert.equal(context.statsData.value, null)
  assert.equal(context.error.value, 'Load failed')
  const retry = vm.runInContext('fetchStats()', context)
  assert.equal(context.error.value, '')
  requests[3].resolve({ summary: { total_calls: 0 } })
  await retry
  assert.equal(context.statsData.value.summary.total_calls, 0)
})

test('platform statistics use the aggregate endpoint without a user filter', async () => {
  const requests = []
  const context = vm.createContext({
    statsRequestId: 0,
    loading: ref(false),
    error: ref(''),
    statsData: ref(null),
    granularity: ref('day'),
    usageTimezone: ref('UTC'),
    selectedDate: ref('2026-11-20'),
    selectedUserId: ref('42'),
    isPlatform: ref(true),
    llmAdminApi: {
      getPlatformTokenStats: async (params) =>
        requests.push(['platform', params]),
      getTokenStats: async (params) => requests.push(['tenant', params])
    }
  })
  vm.runInContext(extract('async function fetchStats()', '\n}'), context)
  await vm.runInContext('fetchStats()', context)
  context.isPlatform.value = false
  await vm.runInContext('fetchStats()', context)

  assert.deepEqual(
    requests.map(([scope, params]) => [scope, params.user_id]),
    [
      ['platform', undefined],
      ['tenant', '42']
    ]
  )
})
