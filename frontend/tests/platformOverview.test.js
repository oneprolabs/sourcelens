import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, reactive, ref } from 'vue'
import { format, parseISO, subDays } from 'date-fns'
import { formatInTimeZone } from 'date-fns-tz'
import { compileScript, compileStyle, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import { createI18n, useI18n } from 'vue-i18n'
import * as vue from 'vue'
import { useDebounce } from '../src/composables/useDebounce.js'

async function setup(file, extras = {}) {
  const source = await readFile(
    new URL(`../src/admin/pages/${file}`, import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const context = vm.createContext({
    computed,
    ref,
    format,
    formatInTimeZone,
    parseISO,
    subDays,
    Intl,
    Date,
    onMounted() {},
    onBeforeUnmount() {},
    watch() {},
    usePreferencesStore: () => ({
      currentTimezone: 'UTC',
      resolvedTheme: 'light'
    }),
    useI18n: () => ({ t: (key) => key, locale: ref('en') }),
    ...extras
  })
  vm.runInContext(script, context)
  return (code) => vm.runInContext(code, context)
}

test('dashboard keeps currency totals separate and omits an undefined week-on-week change', async () => {
  const run = await setup('Platform/PlatformOverview.vue')
  run(
    'overview.value = { costs_7d: { USD: 1, CNY: 2 }, run_change_percent: null }'
  )
  const cost = run("cards.value.find(row => row.key === 'costs')")
  assert.match(cost.value, /1/)
  assert.match(cost.value, /2/)
  assert.match(cost.value, / · /)
  assert.equal(run("cards.value.find(row => row.key === 'runs').change"), null)
})

test('dashboard keeps its last data after a failed refresh and allows one retry at a time', async () => {
  let resolveRequest
  let requests = 0
  const run = await setup('Platform/PlatformOverview.vue', {
    getPlatformOverview: () => {
      requests += 1
      if (requests === 1) {
        return Promise.reject({ response: { data: { detail: 'Unavailable' } } })
      }
      return new Promise((resolve) => {
        resolveRequest = resolve
      })
    }
  })
  run('overview.value = { run_count_7d: 42 }')
  await run('fetchOverview()')
  assert.equal(run('overview.value.run_count_7d'), 42)
  assert.equal(run('error.value'), 'Unavailable')
  assert.equal(run('loading.value'), false)

  const retry = run('fetchOverview()')
  await run('fetchOverview()')
  assert.equal(requests, 2)
  assert.equal(run('error.value'), 'Unavailable')
  assert.equal(run('loading.value'), true)
  resolveRequest({ run_count_7d: 7 })
  await retry
  assert.equal(run('error.value'), '')
  assert.equal(run('overview.value.run_count_7d'), 7)
  assert.equal(run('loading.value'), false)
})

test('dashboard refresh consumes the latest server generation time and clears the error', async () => {
  const run = await setup('Platform/PlatformOverview.vue', {
    getPlatformOverview: async () => ({
      generated_at: '2026-11-14T01:00:00Z',
      run_count_7d: 3
    })
  })
  run("error.value = 'Previous error'")
  await run('fetchOverview()')
  assert.equal(run('error.value'), '')
  assert.equal(run('overview.value.generated_at'), '2026-11-14T01:00:00Z')
  assert.equal(run("cards.value.find(row => row.key === 'runs').value"), '3')
})

test('recent audit never treats an unknown result as success', async () => {
  const run = await setup('Platform/PlatformOverview.vue')
  assert.equal(run("resultLabel('success')"), 'management.auditSuccess')
  assert.equal(run("resultLabel('pending')"), 'pending')
  assert.equal(run('resultLabel(null)'), '—')
})

test('attention links preserve the exact server counting window and suppress zero-count items', async () => {
  const run = await setup('Platform/PlatformOverviewActivity.vue', {
    defineProps: () => ({
      overview: {
        attention: {
          offline_node_count: 0,
          notification_failure_count_7d: 2,
          stale_pending_tenant_count: 1,
          notification_start_at: '2026-11-07T01:30:00Z',
          notification_end_at: '2026-11-14T01:30:00Z'
        }
      }
    }),
    document: { documentElement: {} },
    getComputedStyle: () => ({ getPropertyValue: () => 'blue' }),
    usePreferencesStore: () => ({ resolvedTheme: 'light' }),
    ChartJS: { register() {} },
    ArcElement: {},
    BarElement: {},
    CategoryScale: {},
    LinearScale: {},
    Tooltip: {},
    WifiOff: {},
    Send: {},
    Clock: {}
  })
  assert.equal(run('attention.value.length'), 2)
  assert.equal(
    run(
      "attention.value.find(item => item.key === 'notifications').to.query.status"
    ),
    'failed'
  )
  assert.equal(
    run(
      "attention.value.find(item => item.key === 'notifications').to.query.start_date"
    ),
    '2026-11-07T01:30:00Z'
  )
  assert.match(
    run("attention.value.find(item => item.key === 'tenants').to"),
    /status=pending/
  )
})

test('dashboard chart colors respond to theme changes', async () => {
  const preferences = reactive({ resolvedTheme: 'light' })
  const run = await setup('Platform/PlatformOverviewActivity.vue', {
    defineProps: () => ({ overview: {} }),
    document: { documentElement: {} },
    getComputedStyle: () => ({ getPropertyValue: () => 'blue' }),
    usePreferencesStore: () => preferences,
    ChartJS: { register() {} },
    ArcElement: {},
    BarElement: {},
    CategoryScale: {},
    LinearScale: {},
    Tooltip: {}
  })
  assert.equal(run('barOptions.value.scales.y.grid.color'), '#e8e8ec')
  preferences.resolvedTheme = 'dark'
  assert.equal(run('barOptions.value.scales.y.grid.color'), '#2e3036')
  assert.equal(run('barOptions.value.scales.x.ticks.color'), '#9c9fa9')
})

test('overview dark styles compile to selectors that target the page elements', async () => {
  for (const [file, selectors] of [
    ['PlatformOverview.vue', ['.platform-overview-data-note']],
    [
      'PlatformOverviewActivity.vue',
      [
        '.overview-attention-count',
        '.overview-attention-icon.is-nodes',
        '.overview-attention-icon.is-notifications',
        '.overview-attention-icon.is-tenants'
      ]
    ]
  ]) {
    const source = await readFile(
      new URL(`../src/admin/pages/Platform/${file}`, import.meta.url),
      'utf8'
    )
    const style = parse(source).descriptor.styles[0]
    const compiled = compileStyle({
      source: style.content,
      id: 'test',
      scoped: true
    })
    assert.deepEqual(compiled.errors, [])
    for (const selector of selectors) {
      assert.ok(compiled.code.includes(`[data-theme='dark'] ${selector}`))
    }
  }
})

test('metric definitions only list scopes returned by the overview endpoint', async () => {
  const overview = reactive({
    tenant_count: 1,
    active_tenant_count: 1,
    pending_tenant_count: 0,
    suspended_tenant_count: 0,
    run_count_7d: 0,
    question_series_30d: [],
    top_tenants_7d: [],
    tokens_7d: 0,
    model_usage_7d: [],
    costs_7d: {},
    unpriced_calls_7d: 0,
    node_online_count: 0,
    node_total_count: 0,
    attention: {
      offline_node_count: 0,
      notification_failure_count_7d: 0,
      stale_pending_tenant_count: 0
    }
  })
  const run = await setup('Platform/PlatformOverviewMetricDefinitions.vue', {
    defineProps: () => ({ overview })
  })
  assert.equal(run('rows.value.length'), 7)
  assert.equal(run("rows.value.some((row) => row.key === 'attention')"), true)

  run('delete props.overview.attention.notification_failure_count_7d')
  assert.equal(run("rows.value.some((row) => row.key === 'attention')"), false)
  run('delete props.overview.pending_tenant_count')
  assert.equal(run("rows.value.some((row) => row.key === 'tenants')"), false)

  for (const localeFile of ['en.json', 'es.json', 'zh-CN.json']) {
    const locale = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${localeFile}`, import.meta.url),
        'utf8'
      )
    )
    const metrics = locale.platformOverview.metrics
    for (const key of [
      'title',
      'subtitle',
      'metric',
      'definition',
      'source',
      'status',
      'included'
    ]) {
      assert.ok(metrics[key], `${localeFile} is missing metrics.${key}`)
    }
    for (const { key } of run('definitions')) {
      for (const field of ['name', 'definition', 'source']) {
        assert.ok(
          metrics[key]?.[field],
          `${localeFile} is missing metrics.${key}.${field}`
        )
      }
    }
  }
})

test('model distribution totals match the visible segments and keep other models gray', async () => {
  const run = await setup('Platform/PlatformOverviewActivity.vue', {
    defineProps: () => ({
      overview: {
        model_usage_7d: [
          { model: 'one', tokens: 8200 },
          { model: 'two', tokens: 5200 },
          { model: '', tokens: 1100, other: true }
        ]
      }
    }),
    document: { documentElement: {} },
    getComputedStyle: () => ({ getPropertyValue: () => '#6384f4' }),
    usePreferencesStore: () => ({ resolvedTheme: 'light' }),
    ChartJS: { register() {} },
    ArcElement: {},
    BarElement: {},
    CategoryScale: {},
    LinearScale: {},
    Tooltip: {}
  })
  assert.equal(run('modelTotal.value'), 14500)
  assert.equal(run('compactNumber(modelTotal.value)'), '14.5K')
  assert.equal(run('modelData.value.datasets[0].backgroundColor[2]'), '#8d9099')
  assert.equal(
    run('modelColor(models.value[1], 1)'),
    run('modelData.value.datasets[0].backgroundColor[1]')
  )
})

test('overview renders nonempty model usage and localized attention counts', async () => {
  const source = await readFile(
    new URL(
      '../src/admin/pages/Platform/PlatformOverviewActivity.vue',
      import.meta.url
    ),
    'utf8'
  )
  const helpers = {}
  const script = compileScript(parse(source).descriptor, {
    id: 'overview-render',
    inlineTemplate: true
  })
    .content.replace(/import \{([^}]+)\} from "vue"/g, (_, names) => {
      for (const item of names.split(',')) {
        const [name, alias] = item.trim().split(/\s+as\s+/)
        helpers[alias || name] = vue[name]
      }
      return ''
    })
    .replace(/^import\s+[\s\S]*?from\s+['"][^'"]+['"]\n/gm, '')
    .replace('export default', 'globalThis.component =')
  const icon = { render: () => null }
  const chart = {
    props: ['data'],
    render() {
      return vue.h('canvas', {
        'data-colors': this.data.datasets[0].backgroundColor.join(',')
      })
    }
  }
  const context = vm.createContext({
    ...helpers,
    computed,
    useI18n,
    usePreferencesStore: () => ({ resolvedTheme: 'light' }),
    document: { documentElement: {} },
    getComputedStyle: () => ({ getPropertyValue: () => '#6384f4' }),
    ChartJS: { register() {} },
    ArcElement: {},
    BarElement: {},
    CategoryScale: {},
    LinearScale: {},
    Tooltip: {},
    ChevronRight: icon,
    ChartColumn: icon,
    CircleCheck: icon,
    Clock: icon,
    Layers: icon,
    Send: icon,
    WifiOff: icon,
    Bar: chart,
    Doughnut: chart,
    Intl,
    Date
  })
  vm.runInContext(script, context)
  for (const [locale, badge] of [
    ['zh-CN', '1 项'],
    ['en', '1 item'],
    ['es', '1 elemento']
  ]) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    const app = vue.createSSRApp(context.component, {
      overview: {
        model_usage_7d: [
          { model: 'alpha', tokens: 8200 },
          { model: '', tokens: 1100, other: true }
        ],
        attention: { offline_node_count: 1 }
      }
    })
    app.use(
      createI18n({ legacy: false, locale, messages: { [locale]: messages } })
    )
    app.component('router-link', {
      render() {
        return vue.h('a', this.$slots.default?.())
      }
    })
    const html = await renderToString(app)
    assert.match(html, /9\.3K/)
    assert.ok(html.includes(new Intl.NumberFormat(locale).format(9300)))
    assert.match(html, /alpha/)
    assert.match(html, /data-colors="#6384f4,#8d9099"/)
    assert.match(html, /style="background-color:#6384f4;/)
    assert.match(html, /style="background-color:#8d9099;/)
    assert.ok(html.includes(badge), `${locale}: ${badge}`)
  }
  const messages = JSON.parse(
    await readFile(
      new URL('../src/admin/locales/zh-CN.json', import.meta.url),
      'utf8'
    )
  )
  const emptyApp = vue.createSSRApp(context.component, { overview: {} })
  emptyApp.use(
    createI18n({
      legacy: false,
      locale: 'zh-CN',
      messages: { 'zh-CN': messages }
    })
  )
  emptyApp.component('router-link', { render: () => null })
  const emptyHtml = await renderToString(emptyApp)
  assert.match(emptyHtml, /暂无数据/)
  assert.match(emptyHtml, /还没有租户/)
  assert.match(emptyHtml, /一切正常/)
  assert.match(emptyHtml, /暂无模型用量/)
  assert.equal((emptyHtml.match(/overview-empty-icon/g) || []).length, 4)
})

test('notification drilldown uses the exact dashboard window until the user edits dates', async () => {
  const requests = []
  const run = await setup('Notifications/Records.vue', {
    useRoute: () => ({
      query: {
        status: 'failed',
        start_date: '2026-11-07T01:30:00Z',
        end_date: '2026-11-14T01:30:00Z'
      }
    }),
    useDebounce,
    notificationsAdminApi: {
      getRecords: async (params) => {
        requests.push(params)
        return { results: [], total: 0 }
      }
    }
  })
  await run('fetchRecords()')
  assert.equal(requests[0].status, 'failed')
  assert.equal(requests[0].start_date, '2026-11-07T01:30:00Z')
  run("filters.value.start_date = '2026-11-10'; onDateFilterChanged()")
  await run('fetchRecords()')
  assert.equal(requests.at(-1).start_date, '2026-11-10')
})
