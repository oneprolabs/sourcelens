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
    defineEmits: () => () => {},
    onMounted() {},
    onBeforeUnmount() {},
    watch() {},
    useEnterTenant: () => ({ enterTenant() {} }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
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
  assert.deepEqual(Array.from(cost.amounts), ['$1.00', 'CN¥2.00'])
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
  assert.equal(run('error.value'), 'management.platformOverviewLoadFailed')
  assert.equal(run('loading.value'), false)

  const retry = run('fetchOverview()')
  await run('fetchOverview()')
  assert.equal(requests, 2)
  assert.equal(run('error.value'), 'management.platformOverviewLoadFailed')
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

test('creating the first tenant refreshes the overview and only delegates when requested', async () => {
  const activity = []
  const run = await setup('Platform/PlatformOverview.vue', {
    getPlatformOverview: async () => {
      activity.push('refresh')
      return { tenant_count: 1 }
    },
    useEnterTenant: () => ({
      enterTenant: async (uuid) => activity.push(uuid)
    })
  })
  const created = "{ invitation_delivered: true, tenant: { uuid: 'tenant-1' } }"
  run('showCreateTenant.value = true')
  await run(`handleTenantCreated(${created}, 'invite')`)
  assert.equal(run('showCreateTenant.value'), false)
  assert.equal(run('overview.value.tenant_count'), 1)
  assert.deepEqual(activity, ['refresh'])
  await run(`handleTenantCreated(${created}, 'proxy')`)
  assert.deepEqual(activity, ['refresh', 'refresh', 'tenant-1'])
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

test('overview dark styles compile to selectors that target the page elements', async () => {
  for (const [file, selectors] of [
    ['PlatformOverview.vue', ['.platform-overview-data-note']],
    [
      'PlatformOverviewActivity.vue',
      [
        '.overview-panel',
        '.overview-attention-panel',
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

test('model usage segments partition the ring by the exact token counts', async () => {
  const run = await setup('Platform/PlatformOverviewActivity.vue', {
    defineProps: () => ({
      overview: {
        model_usage_7d: [
          { model: 'one', tokens: 8100 },
          { model: 'two', tokens: 1800 },
          { model: '', tokens: 900, other: true },
          { model: 'no-usage', tokens: 0 }
        ]
      }
    })
  })
  assert.equal(run('modelTotal.value'), 10800)
  const segments = JSON.parse(run('JSON.stringify(modelSegments.value)'))
  assert.deepEqual(
    segments.map((row) => row.tokens),
    [8100, 1800, 900]
  )
  const circumference = 2 * Math.PI * 54
  for (const [index, share] of [0.75, 1 / 6, 1 / 12].entries()) {
    assert.ok(Math.abs(segments[index].length / circumference - share) < 1e-12)
    const previousLengths = segments
      .slice(0, index)
      .reduce((sum, segment) => sum + segment.length, 0)
    assert.ok(Math.abs(segments[index].offset + previousLengths) < 1e-12)
  }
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
  const context = vm.createContext({
    ...helpers,
    computed,
    ref,
    watch: vue.watch,
    useI18n,
    BaseButton: {
      render() {
        return vue.h('button', this.$slots.default?.())
      }
    },
    ChevronRight: icon,
    ChartColumn: icon,
    CircleCheck: icon,
    Clock: icon,
    Layers: icon,
    Send: icon,
    WifiOff: icon,
    QuestionTrendChart: icon,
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
        tenant_count: 2,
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
    assert.match(html, /<svg[^>]+viewBox="0 0 140 140"[^>]+role="img"/)
    assert.equal((html.match(/stroke-dasharray=/g) || []).length, 2)
    assert.match(html, /stroke="var\(--overview-model-other\)"/)
    assert.ok(
      html.includes(
        new Intl.NumberFormat(locale, {
          style: 'percent',
          minimumFractionDigits: 1,
          maximumFractionDigits: 1
        }).format(1100 / 9300)
      )
    )
    assert.ok(html.includes(badge), `${locale}: ${badge}`)
    assert.doesNotMatch(html, /overview-empty-action/)
  }
  const messages = JSON.parse(
    await readFile(
      new URL('../src/admin/locales/zh-CN.json', import.meta.url),
      'utf8'
    )
  )
  const emptyApp = vue.createSSRApp(context.component, {
    overview: { tenant_count: 0 }
  })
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
  assert.match(
    emptyHtml,
    /<button[^>]+overview-empty-action[^>]*>创建租户<\/button>/
  )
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
