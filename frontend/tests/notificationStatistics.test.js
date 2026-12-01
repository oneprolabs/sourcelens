import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compile } from '@vue/compiler-dom'
import { compileScript, compileStyle, parse } from '@vue/compiler-sfc'
import * as vue from 'vue'
import { renderToString } from 'vue/server-renderer'
import {
  notificationSourceAppLabel,
  notificationSourceTypeLabel
} from '../src/admin/utils/notificationSources.js'
import { parseStatisticsCount } from '../src/admin/utils/statisticsState.js'

const source = await readFile(
  new URL('../src/admin/pages/Notifications/Stats.vue', import.meta.url),
  'utf8'
)

function deferredResponse() {
  let settle
  const promise = new Promise((resolve, reject) => {
    settle = { resolve, reject }
  })
  return { promise, ...settle }
}

function statisticsContext(getStats) {
  const ref = (value) => ({ value })
  const context = vm.createContext({
    statsRequestId: 0,
    statsData: ref(null),
    statsError: ref(false),
    loading: ref(false),
    statsErrorPanel: ref(null),
    statsRefresh: ref(null),
    nextTick: vue.nextTick,
    granularity: ref('day'),
    startDate: ref('2026-10-19'),
    endDate: ref('2026-10-19'),
    userScope: ref(''),
    parseStatisticsCount,
    preferencesStore: { currentTimezone: 'UTC' },
    notificationsAdminApi: { getStats }
  })
  const start = source.indexOf('async function fetchStats()')
  const end = source.indexOf('function goToRecords()', start)
  vm.runInContext(source.slice(start, end), context)
  return context
}

test('dark rate colors apply to the scoped statistics labels rather than the document', () => {
  const filename = 'Stats.vue'
  const { descriptor } = parse(source, { filename })
  const { code, errors } = compileStyle({
    source: descriptor.styles[0].content,
    filename,
    id: 'data-v-stats-test',
    scoped: true
  })
  assert.deepEqual(errors, [])
  assert.match(
    code,
    /\[data-theme='dark'\] \.rate-success\[data-v-stats-test\]\s*\{\s*color: #[0-9a-f]{6};/i
  )
  assert.match(
    code,
    /\[data-theme='dark'\] \.rate-failed\[data-v-stats-test\]\s*\{\s*color: #[0-9a-f]{6};/i
  )
  assert.doesNotMatch(code, /\[data-theme='dark'\]\s*\{/)
})

test('keyboard reload returns focus to the available refresh or retry action', async () => {
  for (const [fromError, succeed] of [
    [false, true],
    [false, false],
    [true, true],
    [true, false]
  ]) {
    const request = deferredResponse()
    const state = statisticsContext(() => request.promise)
    const document = { body: {} }
    const button = () => ({
      ownerDocument: document,
      disabled: false,
      focus() {
        assert.equal(state.loading.value, false)
        document.activeElement = this
      }
    })
    const retry = button()
    const refresh = button()
    document.activeElement = fromError ? retry : refresh
    state.statsError.value = fromError
    state.statsErrorPanel.value = { querySelector: () => retry }
    state.statsRefresh.value = { querySelector: () => refresh }

    const pending = state.refreshStats(
      fromError ? undefined : { currentTarget: refresh }
    )
    assert.equal(state.loading.value, true)
    document.activeElement = document.body
    if (succeed) request.resolve({ summary: { total: 27 } })
    else request.reject(new Error('Still unavailable'))
    await pending

    assert.equal(state.statsError.value, !succeed)
    assert.equal(document.activeElement, succeed ? refresh : retry)
  }
})

test('statistics retry does not steal focus or restore it for a superseded request', async () => {
  for (const superseded of [false, true]) {
    const requests = []
    const state = statisticsContext(() => {
      const request = deferredResponse()
      requests.push(request)
      return request.promise
    })
    const document = { body: {} }
    const filter = {}
    const button = {
      ownerDocument: document,
      focus: () => assert.fail('a stale or unfocused retry must not move focus')
    }
    document.activeElement = button
    state.statsError.value = true
    state.statsErrorPanel.value = { querySelector: () => button }
    state.statsRefresh.value = { querySelector: () => button }

    const handler = source.match(/@retry="(\w+)"/)[1]
    const pending = state[handler]()
    document.activeElement = superseded ? document.body : filter
    const newerRequest = superseded ? state.fetchStats() : null
    requests[0].resolve({ summary: { total: 27 } })
    await pending
    assert.equal(document.activeElement, superseded ? document.body : filter)
    if (newerRequest) {
      requests[1].resolve({ summary: { total: 42 } })
      await newerRequest
    }
  }
})

test('failed statistics remain distinguishable from an empty period and can recover', async () => {
  let fail = true
  const payload = { summary: { total: 3 } }
  const state = statisticsContext(async () => {
    if (fail) throw new Error('Network Error')
    return payload
  })

  await state.fetchStats()
  assert.equal(state.statsError.value, true)
  assert.equal(state.statsData.value, null)
  assert.equal(state.loading.value, false)

  fail = false
  await state.fetchStats()
  assert.equal(state.statsError.value, false)
  assert.equal(state.statsData.value, payload)
  assert.equal(state.loading.value, false)
})

test('an invalid summary count is a retryable error, not an empty period', async () => {
  let total = 'FIXTURE_PROVIDER_TOKEN=fixture-value at /private/provider'
  const state = statisticsContext(async () => ({ summary: { total } }))
  await state.fetchStats()
  assert.equal(state.statsError.value, true)
  assert.equal(state.statsData.value, null)

  total = 0
  await state.fetchStats()
  assert.equal(state.statsError.value, false)
  assert.equal(state.statsData.value.summary.total, 0)
})

test('an older filter response cannot replace the latest statistics', async () => {
  const requests = []
  const state = statisticsContext(
    () => new Promise((resolve) => requests.push(resolve))
  )
  const oldRequest = state.fetchStats()
  state.granularity.value = 'month'
  const latestRequest = state.fetchStats()
  const latest = { summary: { total: 9 } }
  requests[1](latest)
  await latestRequest
  requests[0]({ summary: { total: 1 } })
  await oldRequest
  assert.equal(state.statsData.value, latest)
})

test('a stale failure cannot clear the latest data or its loading state', async () => {
  const requests = []
  const state = statisticsContext(
    () => new Promise((resolve, reject) => requests.push({ resolve, reject }))
  )
  const oldRequest = state.fetchStats()
  const latestRequest = state.fetchStats()
  requests[0].reject(new Error('Old request failed'))
  await oldRequest
  assert.equal(state.loading.value, true)
  assert.equal(state.statsError.value, false)
  const latest = { summary: { total: 0 } }
  requests[1].resolve(latest)
  await latestRequest
  assert.equal(state.statsData.value, latest)
  assert.equal(state.statsError.value, false)
})

test('channel statistics merge legacy WeCom rows and retain webhook and custom providers', async () => {
  const { notificationChannelStats } = await import(
    '../src/admin/utils/notificationTargets.js'
  )
  const rows = notificationChannelStats([
    { provider_type: 'wechat', count: 2 },
    { provider_type: 'wecom', count: '3' },
    { provider_type: 'webhook', count: 1 },
    { provider_type: 'custom', count: 4, provider_display_name: 'Custom' }
  ])
  assert.equal(rows.filter((row) => row.provider_type === 'wecom').length, 1)
  assert.equal(
    rows.some((row) => row.provider_type === 'wechat'),
    false
  )
  assert.equal(rows.find((row) => row.provider_type === 'wecom').count, 5)
  assert.equal(rows.find((row) => row.provider_type === 'wecom').percent, 50)
  assert.equal(rows.find((row) => row.provider_type === 'webhook').count, 1)
  assert.equal(rows.find((row) => row.provider_type === 'custom').count, 4)
  assert.deepEqual(
    rows.filter((row) => row.count > 0).map((row) => row.provider_type),
    ['wecom', 'custom', 'webhook']
  )
  assert.equal(
    rows.reduce((sum, row) => sum + row.count, 0),
    10
  )
})

test('an invalid channel count is unknown and does not corrupt other totals', async () => {
  const { notificationChannelStats } = await import(
    '../src/admin/utils/notificationTargets.js'
  )
  const rows = notificationChannelStats([
    { provider_type: 'wechat', count: '2' },
    { provider_type: 'wecom', count: 3 },
    { provider_type: 'email', count: 'FIXTURE_PROVIDER_TOKEN' },
    null
  ])
  assert.equal(rows.find((row) => row.provider_type === 'wecom').count, 5)
  assert.equal(rows.find((row) => row.provider_type === 'email').count, null)
  assert.ok(rows.every((row) => row.percent === null))
})

test('the channel chart has a localized name and lists every channel in reading order', async () => {
  const section = source.match(
    /<section class="stats-panel">\s*<header class="channel-heading">[\s\S]*?<\/section>/
  )
  assert.ok(section)
  const { code } = compile(section[0], {
    mode: 'function',
    prefixIdentifiers: true
  })
  const render = vm.runInNewContext(`(function () { ${code} })()`, { Vue: vue })
  const ringSource = await readFile(
    new URL(
      '../src/admin/pages/Notifications/NotificationChannelRing.vue',
      import.meta.url
    ),
    'utf8'
  )
  const { content: ringCode } = compileScript(parse(ringSource).descriptor, {
    id: 'notification-channel-ring',
    inlineTemplate: true
  })
  const ringModule = ringCode.replace(
    /from (["'])vue\1/g,
    `from "${import.meta.resolve('vue')}"`
  )
  const { default: NotificationChannelRing } = await import(
    `data:text/javascript;base64,${Buffer.from(ringModule).toString('base64')}`
  )
  const names = [
    'Feishu',
    'DingTalk',
    'WeCom',
    'Email',
    'Webhook',
    'LegacyProviderABCDEF'
  ]
  const rows = names.map((label, i) => ({
    provider_type: label.toLowerCase(),
    label,
    count: 7 - i,
    color: '#12a594'
  }))

  for (const language of ['en', 'zh-CN', 'es']) {
    const { notificationManagement } = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${language}.json`, import.meta.url),
        'utf8'
      )
    )
    const labels = notificationManagement.stats
    const app = vue.createSSRApp({
      components: {
        NotificationChannelRing,
        BaseButton: (_props, { slots }) => vue.h('button', slots.default())
      },
      setup: () => ({
        t: (key) => labels[key.split('.').at(-1)],
        hasChannelRing: true,
        channelTotal: 27,
        channelBarData: rows,
        formatNum: String,
        formatRate: String,
        goToRecords() {}
      }),
      render
    })
    const html = await renderToString(app)
    assert.ok(html.includes(`aria-label="${labels.channelTitle}"`))
    assert.ok(html.includes(`${labels.total}: 27`))
    assert.ok(html.includes(labels.viewReport))
    const legend = html.match(/<ul role="list">([\s\S]*?)<\/ul>/)?.[1]
    assert.ok(legend, `${language}: the chart needs a readable channel list`)
    const entries = Array.from(
      legend.matchAll(/<li>.*?<span>([^<]+)<\/span><b>(\d+)<\/b><\/li>/g),
      ([, label, count]) => ({ label, count: Number(count) })
    )
    assert.deepEqual(
      entries,
      rows.map(({ label, count }) => ({ label, count }))
    )
  }
})

test('statistics failure and retry labels exist in every supported language', async () => {
  for (const language of ['en', 'zh-CN', 'es']) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${language}.json`, import.meta.url),
        'utf8'
      )
    )
    const stats = messages.notificationManagement.stats
    for (const key of ['loadErrorTitle', 'loadErrorDescription', 'retry']) {
      assert.equal(typeof stats[key], 'string', `${language}: ${key}`)
      assert.ok(stats[key].length > 0)
    }
  }
})

test('the source statistics table is named by its localized heading', async () => {
  const section = source.match(
    /<section class="stats-panel source-panel">[\s\S]*?<\/section>/
  )
  assert.ok(section)
  const { code } = compile(section[0], {
    mode: 'function',
    prefixIdentifiers: true
  })
  const render = vm.runInNewContext(`(function () { ${code} })()`, { Vue: vue })

  for (const language of ['en', 'zh-CN', 'es']) {
    const { notificationManagement, alertManagement } = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${language}.json`, import.meta.url),
        'utf8'
      )
    )
    const { common } = JSON.parse(
      await readFile(
        new URL(`../src/locales/${language}.json`, import.meta.url),
        'utf8'
      )
    )
    const labels = notificationManagement.stats
    const diagnostic = 'INTERNAL_CONFIG=fixture at /private/path'
    const app = vue.createSSRApp({
      setup: () => ({
        t: (key) =>
          key.split('.').reduce((value, field) => value[field], {
            notificationManagement,
            alertManagement,
            common
          }),
        bySource: [
          { source_app: 'lens', source_type: 'run_failed', count: 2 },
          { source_app: diagnostic, source_type: diagnostic, count: 4 }
        ],
        notificationSourceAppLabel,
        notificationSourceTypeLabel,
        formatNum: String
      }),
      render
    })
    const html = await renderToString(app)
    const nameId = html.match(/<table\b[^>]*\baria-labelledby="([^"]+)"/)?.[1]
    assert.ok(nameId, `${language}: the table needs an accessible name`)
    assert.ok(html.includes(`<h2 id="${nameId}">${labels.bySource}</h2>`))
    assert.ok(html.includes(alertManagement.unified.events.run_failed))
    assert.ok(html.includes(common.status.unknown))
    assert.ok(!html.includes(diagnostic))
  }
})
