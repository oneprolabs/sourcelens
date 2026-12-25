import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createI18n } from 'vue-i18n'
import { renderToString } from '@vue/server-renderer'
import {
  apiKeyStatusLabel,
  publicApiKeyStatus
} from '../src/admin/utils/apiKeyStatus.js'
import {
  apiKeyExpiryLabel,
  apiKeyLastUsedLabel,
  dateTimeLabel
} from '../src/admin/utils/apiKeyTime.js'

async function component(name, overrides = {}, props = {}) {
  const source = await readFile(
    new URL(
      `../src/admin/pages/${name.includes('/') ? name : `Management/${name}`}.vue`,
      import.meta.url
    ),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const events = []
  const successes = []
  const context = vm.createContext({
    ...vue,
    onMounted() {},
    onBeforeUnmount() {},
    defineProps: () => props,
    defineEmits:
      () =>
      (...args) =>
        events.push(args),
    useI18n: () => ({ t: (key) => key }),
    useRuntimeLabels: () => ({ runtimeLabel: () => '' }),
    useRoute: () => ({ query: {} }),
    useRouter: () => ({}),
    useToast: () => ({
      showSuccess: (...args) => successes.push(args),
      showError() {}
    }),
    window: { confirm: () => true },
    clearTimeout,
    setTimeout,
    Ban: {},
    Eye: {},
    FileText: {},
    Pause: {},
    Play: {},
    ThumbsDown: {},
    ThumbsUp: {},
    Download: {},
    RefreshCw: {},
    RotateCcw: {},
    Square: {},
    apiKeyStatusLabel,
    publicApiKeyStatus,
    apiKeyExpiryLabel,
    apiKeyLastUsedLabel,
    dateTimeLabel,
    Settings2: {},
    Trash2: {},
    getTenantApiKeys: async () => ({ results: [] }),
    listAssistants: async () => [],
    ...overrides
  })
  vm.runInContext(script, context)
  return { events, successes, run: (code) => vm.runInContext(code, context) }
}

test('bulk dialog freezes reviewed key versions and never offers batch rotation', async () => {
  const { run } = await component('TenantApiKeys')
  run(
    "keys.value = [{uuid: 'one', name: 'First', updated_at: 'v1'}]; selectedKeys.value = ['one']; openBulk('extend')"
  )
  run("keys.value[0].updated_at = 'v2'")
  assert.equal(run('bulkSelection.value[0].updated_at'), 'v1')
  assert.equal(run('bulkAction.value'), 'extend')
  run('closeBulk()')
  run("openBulk('rotate')")
  assert.equal(run('bulkAction.value'), '')
})

test('extension sends the reviewed snapshot once and only closes after the result', async () => {
  let release
  const payloads = []
  const { run, events } = await component(
    'ApiKeyBulkModal',
    {
      bulkUpdateTenantApiKeys: (payload) => {
        payloads.push(JSON.parse(JSON.stringify(payload)))
        return new Promise((resolve) => {
          release = resolve
        })
      }
    },
    {
      action: 'extend',
      keys: [{ uuid: 'one', name: 'First', updated_at: 'v1' }]
    }
  )
  const pending = run('save()')
  await run('save()')
  run('close()')
  assert.equal(payloads.length, 1)
  assert.deepEqual(payloads[0], {
    action: 'extend',
    days: 90,
    keys: [{ uuid: 'one', updated_at: 'v1' }]
  })
  assert.equal(events.length, 0)
  release({
    changed: 0,
    skipped: 1,
    skipped_items: [{ uuid: 'one', reason: 'never_expires' }]
  })
  await pending
  assert.equal(events[0][0], 'updated')
  assert.equal(run('result.value.skipped_items[0].reason'), 'never_expires')
  await run('save()')
  assert.equal(payloads.length, 1)
  run('close()')
  assert.equal(events[1][0], 'close')
})

test('the extension review counts disabled keys with future expiry and groups ineligible keys', async () => {
  const now = Date.now()
  const future = new Date(now + 86_400_000).toISOString()
  const past = new Date(now - 86_400_000).toISOString()
  const { run } = await component(
    'ApiKeyExtensionDrawer',
    {},
    {
      keys: [
        { status: 'active', expires_at: future },
        { status: 'disabled', expires_at: future },
        { status: 'active', expires_at: null },
        { status: 'active', expires_at: past },
        { status: 'revoked', expires_at: past }
      ]
    }
  )
  assert.equal(run('review.value.eligible'), 2)
  assert.equal(run('review.value.skipped'), 3)
  for (const field of ['never', 'expired', 'revoked']) {
    assert.equal(run(`review.value.${field}`), 1)
  }
})

test('a stale selection preserves the dialog and requires selecting keys again', async () => {
  let requests = 0
  const { run, events } = await component(
    'ApiKeyBulkModal',
    {
      bulkUpdateTenantApiKeys: async () => {
        requests++
        throw { response: { status: 409 } }
      }
    },
    { action: 'revoke', keys: [{ uuid: 'one', updated_at: 'v1' }] }
  )
  await run('save()')
  assert.equal(run('stale.value'), true)
  assert.equal(run('result.value'), null)
  assert.equal(events.length, 0)
  await run('save()')
  assert.equal(requests, 1)
})

test('list requests ignore late responses and clear selection on a fresh search', async () => {
  const releases = []
  const { run } = await component('TenantApiKeys', {
    getTenantApiKeys: () => new Promise((resolve) => releases.push(resolve))
  })
  run("selectedKeys.value = ['old']")
  const first = run('fetchKeys()')
  const second = run('fetchKeys()')
  releases[1]({
    count: 1,
    status_counts: { all: 9, active: 7 },
    results: [{ uuid: 'new' }]
  })
  await second
  releases[0]({
    count: 1,
    status_counts: { all: 2, active: 2 },
    results: [{ uuid: 'old' }]
  })
  await first
  assert.equal(run('keys.value[0].uuid'), 'new')
  assert.equal(run('statusCounts.value.all'), 9)
  assert.equal(run('selectedKeys.value.length'), 0)
})

test('tenant status totals stay independent of the filtered result count', async () => {
  const { run } = await component('TenantApiKeys', {
    getTenantApiKeys: async () => ({
      count: 1,
      status_counts: { all: 4, active: 2, disabled: 1, expired: 1, revoked: 0 },
      results: [{ uuid: 'one' }]
    })
  })
  run("statusFilter.value = 'active'; search.value = 'one'")
  await run('fetchKeys()')
  assert.equal(run('totalCount.value'), 1)
  assert.equal(run('statusCounts.value.all'), 4)
  assert.equal(run('statusCounts.value.revoked'), 0)
})

test('clearing a tenant key search cancels its pending request and preserves the status filter', async () => {
  const requests = []
  const timers = new Map()
  let nextTimer = 0
  const { run } = await component('TenantApiKeys', {
    getTenantApiKeys: async (params) => {
      requests.push(params)
      return { count: 1, results: [{ uuid: 'key-1' }] }
    },
    setTimeout: (callback) => {
      timers.set(++nextTimer, callback)
      return nextTimer
    },
    clearTimeout: (id) => timers.delete(id)
  })
  run(
    "statusFilter.value = 'active'; searchInput.value = 'pending'; currentPage.value = 3; queueSearch(); clearSearch()"
  )
  await Promise.resolve()
  assert.equal(timers.size, 0)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].status, 'active')
  assert.equal(requests[0].page, 1)
  assert.equal(Object.hasOwn(requests[0], 'search'), false)
  assert.equal(run('searchInput.value'), '')
})

test('tenant API key empty states distinguish an empty directory from filtered results and retry errors', async () => {
  let calls = 0
  const { run } = await component('TenantApiKeys', {
    getTenantApiKeys: async () => {
      calls++
      if (calls === 1) throw new Error('offline')
      return { count: 0, results: [] }
    }
  })

  await run('fetchKeys()')
  assert.equal(run('error.value'), 'management.apiKeyLoadFailed')
  assert.equal(run('hasFilters.value'), false)

  await run('fetchKeys()')
  assert.equal(run('error.value'), '')
  assert.equal(run('hasFilters.value'), false)

  run("search.value = 'missing'")
  assert.equal(run('hasFilters.value'), true)
  run(
    "searchInput.value = 'missing'; statusFilter.value = 'active'; resetFilters()"
  )
  await Promise.resolve()
  assert.equal(run('hasFilters.value'), false)
  assert.equal(run('searchInput.value'), '')
})

test('tenant API key empty and error states render their corresponding actions', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Management/TenantApiKeys.vue', import.meta.url),
    'utf8'
  )
  const start = source.search(/<div\s+v-else-if="error"/)
  const end = source.indexOf('<div v-else class="admin-list-table', start)
  assert.ok(start >= 0 && end > start)
  const template = `<div>${source
    .slice(start, end)
    .replace('v-else-if="error"', 'v-if="error"')}</div>`
  const render = vue.compile(template)
  const messages = {
    'management.apiKeyNoKeys': 'No keys',
    'management.tenantApiKeyCreate': 'Create key',
    'management.memberNoResults': 'No results',
    'management.memberClearFilters': 'Clear filters',
    'management.memberRetry': 'Retry'
  }
  async function renderState(state) {
    const app = vue.createSSRApp({
      setup: () => ({
        keys: [],
        search: '',
        hasFilters: false,
        error: '',
        mutating: false,
        createSaving: false,
        fetchKeys() {},
        resetFilters() {},
        openCreate() {},
        t: (key) => messages[key] || key,
        ...state
      }),
      render
    })
    app.component('BaseButton', {
      render() {
        return vue.h('button', this.$slots.default?.())
      }
    })
    for (const icon of ['AlertTriangle', 'Search', 'KeyRound', 'Plus']) {
      app.component(icon, { render: () => vue.h('span') })
    }
    return renderToString(app)
  }

  const empty = await renderState({})
  assert.match(empty, /No keys/)
  assert.match(empty, /Create key/)
  assert.doesNotMatch(empty, /Clear filters/)
  const filtered = await renderState({ hasFilters: true, search: 'missing' })
  assert.match(filtered, /No results/)
  assert.match(filtered, /Clear filters/)
  assert.doesNotMatch(filtered, /Create key/)
  const error = await renderState({ error: 'Offline' })
  assert.match(error, /Offline/)
  assert.match(error, /Retry/)
  assert.doesNotMatch(error, /No keys/)
})

test('tenant key list shows unused and expiring warnings without repeating the last-used value', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Management/TenantApiKeys.vue', import.meta.url),
    'utf8'
  )
  const desktopStart = source.indexOf(
    '<td class="px-4 py-3 text-sm text-ink-500">'
  )
  const desktopEnd = source.indexOf('<td class="px-4 py-3">', desktopStart)
  const mobileStart = source.indexOf(
    '<dl>',
    source.indexOf('class="admin-key-mobile-list"')
  )
  const mobileEnd = source.indexOf('</dl>', mobileStart) + '</dl>'.length
  const render = vue.compile(
    `<div><table><tbody><tr>${source.slice(desktopStart, desktopEnd)}</tr></tbody></table>${source.slice(mobileStart, mobileEnd)}</div>`
  )
  const messages = {
    'management.apiKeyInsights.neverUsed': 'Never used',
    'management.apiKeyInsights.longUnused': 'Long unused'
  }
  const renderKey = (key) =>
    renderToString(
      vue.createSSRApp({
        setup: () => ({
          key,
          t: (name) => messages[name] || name,
          dateTimeLabel: (value) => value || '',
          expiryLabel: () => 'Expiry',
          lastUsedLabel: (value) => (value ? 'Last used date' : 'Never'),
          statusLabel: () => 'Active'
        }),
        render
      })
    )

  const never = await renderKey({
    status: 'active',
    unused: true,
    expiring_soon: true
  })
  assert.equal((never.match(/Never used/g) || []).length, 2)
  assert.doesNotMatch(never, />Never</)
  assert.equal((never.match(/tenant-api-key-warning/g) || []).length, 4)
  assert.match(never, /admin-status-active/)
  const stale = await renderKey({
    status: 'active',
    unused: true,
    last_used_at: '2020-01-01'
  })
  assert.equal((stale.match(/Last used date/g) || []).length, 2)
  assert.equal((stale.match(/Long unused/g) || []).length, 2)
  const recent = await renderKey({
    status: 'disabled',
    unused: false,
    last_used_at: '2026-11-21'
  })
  assert.doesNotMatch(recent, /tenant-api-key-warning/)
  assert.match(recent, /admin-status-disabled/)
})

test('creation submits once and keeps its drawer open while saving', async () => {
  let release
  let requests = 0
  let copied
  const { run } = await component('TenantApiKeys', {
    navigator: { clipboard: { writeText: async (value) => (copied = value) } },
    createTenantApiKey: () => {
      requests++
      return new Promise((resolve) => {
        release = resolve
      })
    }
  })
  run("showCreate.value = true; createForm.name = 'CI'")
  const pending = run('createKey()')
  await run('createKey()')
  run('closeCreate()')
  assert.equal(requests, 1)
  assert.equal(run('showCreate.value'), true)
  release({ key: 'slk_ephemeral_test_value' })
  await pending
  assert.equal(run('createdSecret.value'), 'slk_ephemeral_test_value')
  assert.equal(run('secretName.value'), 'CI')
  await run('copySecret()')
  assert.equal(copied, 'slk_ephemeral_test_value')
  run('closeSecret()')
  assert.equal(run('createdSecret.value'), '')
  assert.equal(run('secretName.value'), '')
})

test('expired and revoked rows cannot invoke misleading enable or rotate actions', async () => {
  const { run } = await component('TenantApiKeys')
  assert.equal(
    run(
      "rowActions({ status: 'expired', raw_status: 'disabled' }).find(a => a.key === 'toggle').disabled"
    ),
    true
  )
  assert.equal(
    run(
      "rowActions({ status: 'revoked' }).filter(a => a.key !== 'detail').every(a => a.disabled)"
    ),
    true
  )
})

test('pagination uses the applied search and returns to a valid page after changes', async () => {
  const calls = []
  const { run } = await component('TenantApiKeys', {
    getTenantApiKeys: async (params) => {
      calls.push({ ...params })
      return { count: 5, results: params.page === 1 ? [{ uuid: 'first' }] : [] }
    }
  })
  run(
    "search.value = 'applied'; searchInput.value = 'draft'; currentPage.value = 2"
  )
  await run('fetchKeys()')
  assert.deepEqual(
    calls.map((params) => params.page),
    [2, 1]
  )
  assert.deepEqual(
    calls.map((params) => params.search),
    ['applied', 'applied']
  )
  assert.equal(run('currentPage.value'), 1)
  assert.equal(run('keys.value[0].uuid'), 'first')
})

test('tenant key page size selector sends the selected size to the API', async () => {
  const calls = []
  const tenant = await component('TenantApiKeys', {
    getTenantApiKeys: async (params) => {
      calls.push({ ...params })
      return { count: 80, results: [] }
    }
  })
  tenant.run('currentPage.value = 3')
  const tenantSource = await readFile(
    new URL('../src/admin/pages/Management/TenantApiKeys.vue', import.meta.url),
    'utf8'
  )
  const tag = tenantSource.match(/<PaginationBar\s+prototype[\s\S]*?\/>/)[0]
  const paginationSource = await readFile(
    new URL('../src/components/ui/PaginationBar.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(paginationSource)
  const script = compileScript(descriptor, {
    id: 'pagination',
    inlineTemplate: true
  })
    .content.replace(
      /^import[^]*? from ['"]([^'"]+)['"];?$/gm,
      (statement, module) => {
        if (module === 'vue') return statement
        if (module === 'vue-i18n')
          return 'const useI18n = () => ({t: (key) => key})'
        if (module === '@lucide/vue')
          return 'const ChevronLeft = "i", ChevronRight = "i"'
        if (module === './BaseSelect.vue')
          return 'const BaseSelect = globalThis.SelectStub'
        return 'const BaseButton = "button"'
      }
    )
    .replace(
      /import \{([^}]+)\} from ['"]vue['"]/g,
      (_, names) =>
        'const {' + names.replace(/\s+as\s+/g, ':') + '} = globalThis.vue'
    )
    .replace('export default', 'globalThis.component =')
  let select
  const context = vm.createContext({
    vue,
    SelectStub: {
      setup: (_, { emit }) => {
        select = emit
        return () => null
      }
    }
  })
  vm.runInContext(script, context)
  const app = vue.createSSRApp({
    setup: () => ({
      loading: false,
      error: '',
      totalCount: 80,
      pageSize: tenant.run('pageSize'),
      currentPage: tenant.run('currentPage'),
      changePageSize: tenant.run('changePageSize'),
      changePage() {}
    }),
    render: vue.compile(tag)
  })
  app.component('PaginationBar', context.component)
  await renderToString(app)
  select('update:modelValue', 50)
  await Promise.resolve()
  assert.equal(calls.at(-1).page_size, 50)
  assert.equal(calls.at(-1).page, 1)
  assert.equal(tenant.run('pageSize.value'), 50)
})

test('expired rotation explicitly renews for the confirmed 90 days', async () => {
  const calls = []
  const { run } = await component('TenantApiKeys', {
    rotateTenantApiKey: async (...args) => {
      calls.push(args)
      return { key: 'replacement' }
    }
  })
  const pendingKey = "{uuid: 'expired-key', name: 'Expired', status: 'expired'}"
  await run(`handleRowAction('rotate', ${pendingKey})`)
  await run('closeKeyReview()')
  await run('confirmKeyAction()')
  assert.equal(calls.length, 0)
  await run(`handleRowAction('rotate', ${pendingKey})`)
  await run('confirmKeyAction()')
  assert.equal(calls.length, 1)
  assert.equal(calls[0][0], 'expired-key')
  assert.equal(calls[0][1].expires_in_days, 90)
  assert.equal(run('createdSecret.value'), 'replacement')
  assert.equal(run('secretName.value'), 'Expired')
})

test('platform bulk modal uses only platform actions and the platform endpoint', async () => {
  const calls = []
  const { run } = await component(
    'ApiKeyBulkModal',
    {
      platformBulkApiKeyAction: async (payload) => {
        calls.push(payload)
        return { changed: 1, skipped: 0, notices: [] }
      },
      bulkUpdateTenantApiKeys: () =>
        assert.fail('Platform must not call tenant endpoint')
    },
    {
      platform: true,
      action: 'revoke',
      keys: [{ uuid: 'one', updated_at: 'v1' }]
    }
  )
  await run('save()')
  assert.equal(calls.length, 1)
  assert.equal(calls[0].action, 'revoke')
  assert.equal(Object.hasOwn(calls[0], 'days'), false)
  const invalid = await component(
    'ApiKeyBulkModal',
    {
      platformBulkApiKeyAction: () =>
        assert.fail('Platform must not enable keys')
    },
    {
      platform: true,
      action: 'enable',
      keys: [{ uuid: 'one', updated_at: 'v1' }]
    }
  )
  await invalid.run('save()')
})

test('platform page freezes bulk snapshots and ignores outdated list responses', async () => {
  const releases = []
  const { run } = await component('Platform/PlatformApiKeys', {
    getPlatformApiKeys: () => new Promise((resolve) => releases.push(resolve))
  })
  run(
    "rows.value = [{uuid: 'one', updated_at: 'v1'}]; selectedKeys.value = ['one']; openBulk('disable')"
  )
  run("rows.value[0].updated_at = 'v2'")
  assert.equal(run('bulkSelection.value[0].updated_at'), 'v1')
  const first = run('fetchKeys()')
  const second = run('fetchKeys()')
  releases[1]({
    count: 1,
    status_counts: { all: 5, active: 2 },
    results: [{ uuid: 'new' }]
  })
  await second
  releases[0]({
    count: 1,
    status_counts: { all: 20, active: 9 },
    results: [{ uuid: 'old' }]
  })
  await first
  assert.equal(run('rows.value[0].uuid'), 'new')
  assert.equal(run('statusCounts.value.all'), 5)
  assert.equal(run('selectedKeys.value.length'), 0)
})

test('platform status totals stay independent of filtered pagination', async () => {
  const { run } = await component('Platform/PlatformApiKeys', {
    getPlatformApiKeys: async () => ({
      count: 1,
      status_counts: { all: 5, active: 1, disabled: 1, expired: 2, revoked: 1 },
      results: [{ uuid: 'one' }]
    })
  })
  run("statusFilter.value = 'active'; search.value = 'one'")
  await run('fetchKeys()')
  assert.equal(run('totalCount.value'), 1)
  assert.equal(run('statusCounts.value.all'), 5)
  assert.equal(
    run('segments.value.find((item) => item.value === "expired").count'),
    2
  )
})

test('platform detail keeps unknown key states neutral and opens the selected row', async () => {
  const { run } = await component('Platform/PlatformApiKeys')
  assert.equal(run("statusLabel('active')"), 'management.apiKeyActive')
  assert.equal(
    run("statusLabel('PRIVATE_PROVIDER_TOKEN=fixture-value')"),
    'common.status.unknown'
  )
  assert.equal(run("statusLabel('')"), 'common.status.unknown')
  run("openDetail({uuid: 'one', key_display: 'slk_••••1234'})")
  await vue.nextTick()
  assert.equal(run('detail.value.uuid'), 'one')
  assert.equal(run('maskedKey(detail.value)'), 'slk_••••1234')
})

test('platform key rows use prototype relative expiry and last-used labels', async () => {
  const { run } = await component('Platform/PlatformApiKeys')
  const now = Date.parse('2026-11-21T00:00:00Z')
  assert.equal(
    run(`expiryLabel({ expires_at: '2026-11-24T00:00:00Z' }, ${now})`),
    'management.platformApiKeyExpiresIn'
  )
  assert.equal(
    run(`expiryLabel({ expires_at: '2026-11-20T00:00:00Z' }, ${now})`),
    'management.platformApiKeyExpiredAgo'
  )
  assert.equal(
    run(`expiryLabel({ expires_at: '2026-11-21T12:00:00Z' }, ${now})`),
    'management.platformApiKeyExpiresSoon'
  )
  assert.equal(
    run(`lastUsedLabel('2026-11-20T23:55:00Z', ${now})`),
    'time.minutesAgo'
  )
  assert.equal(
    run(`lastUsedLabel('2026-11-13T00:00:00Z', ${now})`),
    new Date('2026-11-13T00:00:00Z').toLocaleDateString()
  )
})

test('tenant and platform expiry labels handle plural forms and exact timestamps', async () => {
  const now = Date.parse('2026-11-21T00:00:00Z')
  for (const [language, one, three] of [
    ['zh-CN', '还有 1 天', '已于 3 天前过期'],
    ['en', 'Expires in 1 day', 'Expired 3 days ago'],
    ['es', 'Caduca en 1 día', 'Caducó hace 3 días']
  ]) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${language}.json`, import.meta.url),
        'utf8'
      )
    )
    const i18n = createI18n({
      legacy: false,
      locale: language,
      messages: { [language]: messages }
    })
    for (const page of ['TenantApiKeys', 'Platform/PlatformApiKeys']) {
      const { run } = await component(page, { useI18n: () => i18n.global })
      assert.equal(
        run(`expiryLabel({ expires_at: '2026-11-22T00:00:00Z' }, ${now})`),
        one
      )
      assert.equal(
        run(`expiryLabel({ expires_at: '2026-11-18T00:00:00Z' }, ${now})`),
        three
      )
      assert.equal(run("expiryLabel({expires_at: 'invalid'})"), 'invalid')
      assert.equal(run("dateTimeLabel('invalid')"), 'invalid')
      assert.equal(
        run(`lastUsedLabel('2026-11-13T00:00:00Z', ${now})`),
        new Date('2026-11-13T00:00:00Z').toLocaleDateString()
      )
    }
  }
})

test('platform filters reset after an empty result and failed requests can retry', async () => {
  const requests = []
  let fail = false
  const { run } = await component('Platform/PlatformApiKeys', {
    getPlatformApiKeys: async (params) => {
      requests.push({ ...params })
      if (fail) throw new Error('offline')
      return {
        count: params.search ? 0 : 1,
        results: params.search ? [] : [{ uuid: 'one' }]
      }
    }
  })
  run(
    "searchInput.value = 'missing'; statusFilter.value = 'active'; currentPage.value = 2"
  )
  run('applyFilters()')
  await new Promise(setImmediate)
  assert.equal(run('hasFilters.value'), true)
  assert.equal(run('rows.value.length'), 0)
  assert.equal(requests[0].search, 'missing')
  assert.equal(requests[0].page, 1)

  run('resetFilters()')
  await new Promise(setImmediate)
  assert.equal(run('hasFilters.value'), false)
  assert.equal(run('rows.value[0].uuid'), 'one')
  assert.equal(Object.hasOwn(requests[1], 'search'), false)
  assert.equal(Object.hasOwn(requests[1], 'status'), false)

  fail = true
  await run('fetchKeys()')
  assert.equal(run('error.value'), 'management.apiKeyLoadFailed')
  fail = false
  await run('fetchKeys()')
  assert.equal(run('error.value'), '')
  assert.equal(run('rows.value[0].uuid'), 'one')
})

test('platform key and notice pagination use the selected page size', async () => {
  const requests = []
  const page = await component('Platform/PlatformApiKeys', {
    getPlatformApiKeys: async (params) => {
      requests.push({ ...params })
      return { count: 0, results: [] }
    }
  })
  page.run('currentPage.value = 3; pageSize.value = 10; handlePageSizeChange()')
  assert.equal(requests[0].page, 1)
  assert.equal(requests[0].page_size, 10)

  const notices = await component('Platform/ApiKeyNotices', {
    getPlatformApiKeyNotices: async (params) => {
      requests.push({ ...params })
      return { count: 0, results: [] }
    }
  })
  notices.run('currentPage.value = 3; changePageSize(50)')
  assert.equal(requests[1].page, 1)
  assert.equal(requests[1].page_size, 50)
})

test('control notice errors use a translated reason or a localized fallback', async () => {
  const known = ['NO_ACTIVE_ADMINS', 'DELIVERY_FAILED']
  const internal = 'MAIL_PROVIDER_CREDENTIAL=fixture-value at /private/config'
  for (const locale of ['zh-CN', 'en', 'es']) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    ).management.apiKeyNotices
    const { run } = await component('Platform/ApiKeyNotices', {
      useI18n: () => ({
        t: (key) => messages[key.split('.').at(-1)] || key
      })
    })
    for (const code of known) {
      assert.equal(run(`noticeErrorLabel('${code}')`), messages[code])
    }
    const fallback = run(`noticeErrorLabel(${JSON.stringify(internal)})`)
    assert.equal(fallback, messages.unknownError)
    assert.ok(fallback)
    assert.doesNotMatch(fallback, /MAIL_PROVIDER_CREDENTIAL|fixture-value/)
    assert.equal(run("noticeErrorLabel('')"), '')
  }
})

test('single platform actions require confirmation and keep the reviewed key after a failed request', async () => {
  let release
  let fail
  const requests = []
  const { run } = await component('Platform/PlatformApiKeys', {
    platformApiKeyAction: (...args) => {
      requests.push(args)
      return new Promise((resolve, reject) => {
        release = resolve
        fail = reject
      })
    },
    getPlatformApiKeys: async () => ({ count: 0, results: [] })
  })
  run("forceAction({uuid: 'one', name: 'Key'}, 'disable')")
  assert.deepEqual(requests, [])
  run('cancelForceAction()')
  await run('confirmForceAction()')
  assert.deepEqual(requests, [])
  run(
    "forceAction({uuid: 'one', name: 'Key', tenant: {name: 'Tenant'}}, 'disable')"
  )
  const pending = run('confirmForceAction()')
  run('cancelForceAction()')
  await run('confirmForceAction()')
  assert.deepEqual(requests, [['one', 'disable']])
  fail(new Error('Unavailable'))
  await pending
  assert.equal(run('forceReview.value.tenant'), 'Tenant')
  assert.equal(run('forceError.value'), 'management.apiKeyForceFailed')
  run("forceAction({uuid: 'another'}, 'revoke')")
  const retry = run('confirmForceAction()')
  assert.equal(run('forceError.value'), '')
  release({ notification: { uuid: 'notice', status: 'pending' } })
  await retry
  assert.equal(run('forceReview.value'), null)
  assert.equal(run('notices.value[0].status'), 'pending')
  await run("forceAction({uuid: 'one'}, 'enable')")
  assert.deepEqual(requests, [
    ['one', 'disable'],
    ['one', 'disable']
  ])
})

test('notice retries show pending delivery without repeating credential control', async () => {
  let release
  let retries = 0
  const { run, events } = await component(
    'Platform/ApiKeyNotices',
    {
      retryPlatformApiKeyNotice: () => {
        retries++
        return new Promise((resolve) => {
          release = resolve
        })
      }
    },
    { notices: [{ uuid: 'notice', status: 'failed' }] }
  )
  const pending = run("retry({ uuid: 'notice', status: 'failed' })")
  await run("retry({ uuid: 'notice', status: 'failed' })")
  assert.equal(retries, 1)
  release({ uuid: 'notice', status: 'pending' })
  await pending
  assert.equal(events[0][0], 'updated')
  assert.equal(events[0][1][0].status, 'pending')
})

test('notice pagination can retrieve older failed notices and ignores a stale refresh', async () => {
  const props = vue.reactive({ notices: [] })
  const releases = []
  const calls = []
  const { run, events } = await component(
    'Platform/ApiKeyNotices',
    {
      getPlatformApiKeyNotices: (params) => {
        calls.push({ ...params })
        return new Promise((resolve) => releases.push(resolve))
      }
    },
    props
  )
  const pageRequest = run('totalCount.value = 40; changePage(1)')
  releases[0]({ count: 40, results: [{ uuid: 'older', status: 'failed' }] })
  await pageRequest
  assert.equal(calls[0].page, 2)
  assert.equal(events[0][1][0].uuid, 'older')
  const pending = run('refresh()')
  props.notices = [{ uuid: 'new', status: 'pending' }]
  await vue.nextTick()
  releases[1]({ count: 40, results: [{ uuid: 'stale', status: 'failed' }] })
  await pending
  assert.equal(events.length, 1)
})

test('revoked keys retain a read-only details entry', async () => {
  const { run } = await component('TenantApiKeys')
  await run(
    "handleRowAction('detail', { uuid: 'revoked', name: 'Old', status: 'revoked' })"
  )
  assert.equal(run('detailKey.value.uuid'), 'revoked')
  assert.equal(
    run(
      "rowActions(detailKey.value).find(item => item.key === 'detail').disabled"
    ),
    undefined
  )
})

test('risk summaries are replaced only by the latest list response', async () => {
  const releases = []
  const { run } = await component('TenantApiKeys', {
    getTenantApiKeys: () => new Promise((resolve) => releases.push(resolve))
  })
  const first = run('fetchKeys()')
  const second = run('fetchKeys()')
  releases[1]({
    results: [],
    count: 0,
    summary: { expiring_soon: 3, unused: 7 }
  })
  await second
  releases[0]({
    results: [],
    count: 0,
    summary: { expiring_soon: 0, unused: 0 }
  })
  await first
  assert.equal(run('summary.value.expiring_soon'), 3)
  assert.equal(run('summary.value.unused'), 7)
})

test('tenant key detail displays the masked identifier, actual scope and unknown statuses', async () => {
  const { run } = await component(
    'ApiKeyDetailDrawer',
    {
      watch() {},
      useI18n: () => ({
        t: (key, values) =>
          values?.count === undefined ? key : `${key}:${values.count}`
      })
    },
    { selected: { uuid: 'one' }, revision: 0 }
  )
  run(`detail.value = {
    status: 'PRIVATE_WORKER_TOKEN=fixture-value', key_display: 'slk_••••1234', scope: 'selected',
    assistant_count: 2, assistants: [{ uuid: 'a' }], calls_7d: 0
  }`)
  assert.equal(run('metadata.value[0].value'), 'common.status.unknown')
  assert.equal(run('metadata.value[1].value'), 'slk_••••1234')
  assert.equal(
    run(
      "metadata.value.find(item => item.label === 'management.apiKeyScope').value"
    ),
    'management.apiKeySelectedAssistants:2'
  )
  assert.equal(run('metadata.value.at(-1).value'), 0)
})

test('tenant key detail uses relative dates and retains exact timestamps', async () => {
  const { run } = await component(
    'ApiKeyDetailDrawer',
    {},
    {
      selected: { uuid: 'one' }
    }
  )
  const usedAt = new Date(Date.now() - 120000).toISOString()
  const expiresAt = new Date(Date.now() + 86400000 * 3).toISOString()
  run(
    `detail.value = ${JSON.stringify({
      status: 'active',
      scope: 'all',
      created_at: usedAt,
      last_used_at: usedAt,
      expires_at: expiresAt
    })}`
  )
  assert.equal(
    run(
      "metadata.value.find(item => item.label === 'management.apiKeyLastUsed').value"
    ),
    'time.minutesAgo'
  )
  assert.equal(
    run(
      "metadata.value.find(item => item.label === 'management.apiKeyExpiry').value"
    ),
    'management.platformApiKeyExpiresIn'
  )
  assert.equal(
    run(
      "metadata.value.find(item => item.label === 'management.apiKeyLastUsed').title"
    ),
    dateTimeLabel(usedAt)
  )
})

test('details discard a previous key response after selecting another key', async () => {
  const props = { selected: { uuid: 'one' }, revision: 0 }
  const releases = []
  const { run } = await component(
    'ApiKeyDetailDrawer',
    {
      getTenantApiKey: () => new Promise((resolve) => releases.push(resolve))
    },
    props
  )
  props.selected = { uuid: 'two' }
  const latest = run('load()')
  releases[1]({ uuid: 'two', name: 'Current', recent_calls: [] })
  await latest
  releases[0]({ uuid: 'one', name: 'Outdated', recent_calls: [] })
  await vue.nextTick()
  assert.equal(run('detail.value.uuid'), 'two')
  assert.equal(run('loading.value'), false)
})

test('platform detail loads the selected key and leaves tenant history unlinked', async () => {
  const seen = []
  const { run } = await component(
    'ApiKeyDetailDrawer',
    {
      getTenantApiKey: async () => assert.fail('Used the tenant endpoint'),
      getPlatformApiKey: async (uuid) => {
        seen.push(uuid)
        return {
          uuid,
          tenant: { name: 'Cross-tenant workspace' },
          recent_calls: [
            { id: 9, method: 'POST', route: '/calls' },
            { id: 8, method: 'POST', route: '/calls' }
          ],
          scope: 'selected',
          assistant_uuids: ['assistant-1', 'assistant-2'],
          assistants: [{ uuid: 'assistant-1' }]
        }
      },
      useI18n: () => ({
        t: (key, values) =>
          values?.count === undefined ? key : `${key}:${values.count}`
      })
    },
    { platform: true, selected: { uuid: 'selected-key' } }
  )
  await new Promise(setImmediate)
  assert.deepEqual(seen, ['selected-key'])
  assert.equal(run('detail.value.recent_calls[0].id'), 9)
  assert.equal(run('historyRoute.value'), null)
  assert.equal(run('commonRoute.value'), 'POST /calls')
  run("detail.value.recent_calls[1].route = '/other'")
  assert.equal(run('commonRoute.value'), '')
  assert.equal(
    run(
      "metadata.value.find(item => item.label === 'management.memberTenant').value"
    ),
    'Cross-tenant workspace'
  )
  assert.equal(
    run(
      "metadata.value.find(item => item.label === 'management.apiKeyScope').value"
    ),
    'management.apiKeySelectedAssistants:2'
  )
})

test('details can retry a failed fetch and never call an accepted request completed', async () => {
  let fail = true
  const { run } = await component(
    'ApiKeyDetailDrawer',
    {
      getTenantApiKey: async () => {
        if (fail) throw Error('Private server error')
        return { uuid: 'one', name: 'Recovered', recent_calls: [] }
      }
    },
    { selected: { uuid: 'one' } }
  )
  await run('load()')
  assert.equal(run('error.value'), 'management.apiKeyLoadFailed')
  assert.equal(run('detail.value'), null)
  fail = false
  await run('load()')
  assert.equal(run('detail.value.name'), 'Recovered')
  assert.equal(run('error.value'), '')
  assert.equal(
    run('callStatus({status_code: 201, run_status: "queued"})'),
    'management.apiKeyInsights.run_queued'
  )
  assert.equal(
    run('callStatus({status_code: 201, run_status: "failed"})'),
    'management.apiKeyInsights.run_failed'
  )
  assert.equal(
    run('callStatus({status_code: 403})'),
    'management.apiKeyInsights.rejected'
  )
  assert.equal(
    run('callStatus({status_code: 201})'),
    'management.apiKeyInsights.accepted'
  )
})

test('full history uses only the selected key UUID', async () => {
  const props = vue.reactive({
    selected: { uuid: 'one', name: 'Sensitive name' }
  })
  const { run } = await component(
    'ApiKeyDetailDrawer',
    { getTenantApiKey: async () => ({}) },
    props
  )
  assert.deepEqual(JSON.parse(run('JSON.stringify(historyRoute.value)')), {
    name: 'LensRunObservation',
    query: { api_key: 'one' }
  })
  props.selected = { uuid: 'two' }
  assert.equal(run('historyRoute.value.query.api_key'), 'two')
})

test('history sends the key source with other filters and clears it through the route', async () => {
  const params = []
  const replacements = []
  const { run } = await component('lens/RunObservation', {
    useRoute: () => ({
      path: '/management/lens/runs',
      query: { api_key: 'one', assistant: 'chat' }
    }),
    useRouter: () => ({ replace: (value) => replacements.push(value) }),
    useUserStore: () => ({}),
    useDebounceFn: (fn) => fn,
    getAdminRuns: async (value) => {
      params.push(value)
      return { results: [], total: 0 }
    },
    resolveRunSummary: () => ({ total: 0 })
  })
  run(
    "filters.value.api_key = 'one'; filters.value.assistant = 'chat'; filters.value.status = 'failed'"
  )
  await run('fetchRuns()')
  assert.equal(params[0].api_key, 'one')
  assert.equal(params[0].assistant, 'chat')
  assert.equal(params[0].monitor_status, 'failed')
  run('clearApiKeyFilter()')
  assert.deepEqual(JSON.parse(JSON.stringify(replacements[0].query)), {
    assistant: 'chat'
  })
  run('resetFilters()')
  assert.equal(run('filters.value.api_key'), '')
  assert.equal(params[1].api_key, undefined)
})

test('a stale history response cannot replace a different key filter result', async () => {
  const releases = []
  const { run } = await component('lens/RunObservation', {
    useRoute: () => ({ query: {} }),
    useRouter: () => ({}),
    useUserStore: () => ({}),
    useDebounceFn: (fn) => fn,
    getAdminRuns: () => new Promise((resolve) => releases.push(resolve)),
    resolveRunSummary: (data) => ({ total: data.total })
  })
  run("filters.value.api_key = 'old'")
  const old = run('fetchRuns()')
  run("filters.value.api_key = 'current'")
  const current = run('fetchRuns()')
  releases[1]({ results: [{ uuid: 'current' }], total: 1 })
  await current
  releases[0]({ results: [{ uuid: 'old' }], total: 9 })
  await old
  assert.equal(run('runs.value[0].uuid'), 'current')
  assert.equal(run('total.value'), 1)
  assert.equal(run('statusSummary.value.total'), 1)
})

test('creation sends the optional purpose and resets it for the next key', async () => {
  const payloads = []
  const { run } = await component('TenantApiKeys', {
    createTenantApiKey: async (data) => {
      payloads.push(data)
      return { key: 'test-only-key' }
    }
  })
  run("createForm.name = 'CI'; createForm.description = '  Summarize builds  '")
  await run('createKey()')
  assert.equal(payloads[0].description, 'Summarize builds')
  run('openCreate()')
  assert.equal(run('createForm.description'), '')
})

test('platform identification prefers the authoritative suffix and supports old responses', async () => {
  const { run } = await component('Platform/PlatformApiKeys')
  assert.equal(
    run(
      "maskedKey({ key_display: 'slk_••••X7Qz', key_prefix: 'slk_oldprefix' })"
    ),
    'slk_••••X7Qz'
  )
  assert.equal(
    run("maskedKey({ key_prefix: 'slk_legacy12' })"),
    'slk_legacy12••••'
  )
})

test('key settings preserve the reviewed version and update scope without rotating or renewing', async () => {
  const payloads = []
  const { run } = await component('TenantApiKeys', {
    updateTenantApiKey: async (uuid, data) => {
      payloads.push({ uuid, ...data })
      return { uuid }
    }
  })
  run(
    "openSettings({ uuid: 'one', name: 'CI', description: 'Purpose', scope: 'selected', assistant_uuids: ['a'], updated_at: 'v1', status: 'disabled' })"
  )
  assert.equal(run('createForm.description'), 'Purpose')
  run("createForm.assistantUuids.push('b'); createForm.name = 'Updated'")
  await run('createKey()')
  assert.equal(payloads[0].updated_at, 'v1')
  assert.equal(payloads[0].scope, 'selected')
  assert.equal(payloads[0].assistant_uuids.join(','), 'a,b')
  assert.equal(payloads[0].expires_in_days, undefined)
  assert.equal(payloads[0].status, undefined)
  assert.equal(run('createdSecret.value'), '')
  assert.equal(run('editingKey.value'), null)
})

test('conflicting settings retain the draft and do not retry or refresh the reviewed version', async () => {
  let requests = 0
  const { run } = await component('TenantApiKeys', {
    updateTenantApiKey: async () => {
      requests++
      throw { response: { status: 409 } }
    }
  })
  run(
    "openSettings({ uuid: 'one', name: 'CI', scope: 'all', updated_at: 'v1', status: 'active' }); createForm.description = 'Draft'"
  )
  await run('createKey()')
  assert.equal(requests, 1)
  assert.equal(run('showCreate.value'), true)
  assert.equal(run('editingKey.value.updated_at'), 'v1')
  assert.equal(run('createForm.description'), 'Draft')
  assert.equal(run('createError.value'), 'management.apiKeySettingsConflict')
})

test('settings never silently drop old selections and allow removing unavailable ones', async () => {
  const { run } = await component('TenantApiKeys', {
    listAssistants: async () => [{ uuid: 'known' }]
  })
  run(
    "openSettings({ uuid: 'key', name: 'CI', scope: 'selected', assistant_uuids: ['known', 'deleted'], updated_at: 'v1', status: 'active' })"
  )
  await run('fetchAssistants()')
  assert.equal(run('createForm.assistantUuids.join()'), 'known,deleted')
  assert.equal(run('unavailableSelections.value.join()'), 'deleted')
  run("removeUnavailableSelection('deleted')")
  assert.equal(run('createForm.assistantUuids.join()'), 'known')
})
