import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, nextTick, ref } from 'vue'
import { compileStyle, parse } from '@vue/compiler-sfc'
import { tenantStatusLabel } from '../src/admin/utils/tenantStatus.js'

async function createContext(listLensNodes, component = 'PlatformTenants.vue') {
  const source = await readFile(
    new URL(`../src/admin/pages/Platform/${component}`, import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const context = vm.createContext({
    computed,
    nextTick,
    ref,
    tenantStatusLabel,
    useI18n: () => ({ t: (key) => key, locale: ref('en') }),
    useRoute: () => ({ query: {} }),
    useEnterTenant: () => ({ enterTenant() {}, startingTenantId: ref(null) }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    defineProps: () => ({ tenant: null }),
    defineEmits: () => () => {},
    watch() {},
    onMounted() {},
    listLensNodes
  })
  vm.runInContext(script, context)
  return context
}

test('tenant summary distinguishes node load failure from an empty list and can retry', async () => {
  let calls = 0
  let finish
  const context = await createContext(async () => {
    calls += 1
    if (calls === 1) throw new Error('unavailable')
    return new Promise((resolve) => {
      finish = resolve
    })
  }, 'TenantSummaryDrawer.vue')
  await vm.runInContext('fetchSharedNodes()', context)
  assert.equal(vm.runInContext('nodesError.value', context), true)
  assert.equal(vm.runInContext('nodesLoading.value', context), false)
  const retry = vm.runInContext('fetchSharedNodes(true)', context)
  assert.equal(vm.runInContext('nodesLoading.value', context), true)
  assert.equal(vm.runInContext('nodesError.value', context), true)
  await vm.runInContext('fetchSharedNodes(true)', context)
  assert.equal(calls, 2)
  finish([])
  await retry
  assert.equal(vm.runInContext('nodesError.value', context), false)
  assert.equal(vm.runInContext('sharedNodes.value.length', context), 0)
  assert.equal(calls, 2)
})

test('tenant summary requests nodes for the selected tenant', async () => {
  let requested
  const context = await createContext(async (params) => {
    requested = params
    return []
  }, 'TenantSummaryDrawer.vue')
  vm.runInContext("props.tenant = { uuid: 'tenant-a' }", context)
  await vm.runInContext('fetchSharedNodes()', context)
  assert.equal(requested.tenant_uuid, 'tenant-a')
})

test('tenant summary keeps real node status and does not infer availability', async () => {
  const context = await createContext(
    async () => [{ uuid: 'node-1', name: 'Node', status: 'offline' }],
    'TenantSummaryDrawer.vue'
  )
  await vm.runInContext('fetchSharedNodes()', context)
  assert.equal(
    vm.runInContext('sharedNodes.value[0].status', context),
    'offline'
  )
  assert.equal(
    vm.runInContext("nodeStatusLabel({ status: 'offline' })", context),
    'lensAdmin.pages.lensnodes.status.offline'
  )
  assert.equal(
    vm.runInContext(
      "nodeStatusLabel({ status: 'online', token_revoked: true })",
      context
    ),
    'tenantSetup.nodeRevoked'
  )
  assert.equal(
    vm.runInContext(
      "nodeStatusLabel({ status: 'PRIVATE_NODE_TOKEN=fixture-value' })",
      context
    ),
    'common.status.unknown'
  )
  assert.equal(
    vm.runInContext("nodeStatusLabel({ status: '' })", context),
    'common.status.unknown'
  )
})

test('tenant summary formats counts without hiding zero or inventing missing values', async () => {
  const context = await createContext(async () => [], 'TenantSummaryDrawer.vue')
  assert.equal(vm.runInContext('formatNumber(12345)', context), '12,345')
  assert.equal(vm.runInContext('formatNumber(0)', context), '0')
  assert.equal(vm.runInContext('formatNumber(null)', context), '—')
})

test('tenant node status dark styles target status badges', async () => {
  const source = await readFile(
    new URL(
      '../src/admin/pages/Platform/TenantSummaryDrawer.vue',
      import.meta.url
    ),
    'utf8'
  )
  const style = parse(source).descriptor.styles[0]
  const compiled = compileStyle({
    source: style.content,
    id: 'test',
    scoped: true
  })
  assert.deepEqual(compiled.errors, [])
  for (const status of ['online', 'offline', 'unresponsive', 'draining']) {
    assert.ok(
      compiled.code.includes(
        `:root[data-theme='dark'] .tenant-node-status.is-${status}`
      )
    )
  }
})

test('tenant search matches every administrator email and preserves the slug fallback', async () => {
  const context = await createContext(async () => [])
  vm.runInContext(
    `tenants.value = [
      { name: 'Acme', slug: 'acme', admin_emails: ['first@example.com', 'second@example.com'] },
      { name: 'Beta', slug: 'beta' }
    ]; searchInput.value = 'SECOND@EXAMPLE'`,
    context
  )
  assert.equal(vm.runInContext('filteredTenants.value.length', context), 1)
  assert.equal(
    vm.runInContext('filteredTenants.value[0].slug', context),
    'acme'
  )
  assert.equal(
    vm.runInContext('tenantAdminEmails(tenants.value[0])', context),
    'first@example.com, second@example.com'
  )
  assert.equal(
    vm.runInContext('tenantAdminEmails(tenants.value[1])', context),
    ''
  )
})

test('clearing tenant search preserves status and returns to the first page', async () => {
  const context = await createContext(async () => [])
  vm.runInContext(
    `tenants.value = [
      { name: 'Alpha', slug: 'alpha', status: 'active' },
      { name: 'Beta', slug: 'beta', status: 'active' },
      { name: 'Gamma', slug: 'gamma', status: 'suspended' }
    ]; statusFilter.value = 'active'; searchInput.value = 'Alpha'; page.value = 2`,
    context
  )
  assert.equal(vm.runInContext('filteredTenants.value.length', context), 1)
  vm.runInContext('clearSearch()', context)
  assert.equal(vm.runInContext('page.value', context), 1)
  assert.equal(vm.runInContext('statusFilter.value', context), 'active')
  assert.equal(vm.runInContext('filteredTenants.value.length', context), 2)
  vm.runInContext('clearFilters()', context)
  assert.equal(vm.runInContext('filteredTenants.value.length', context), 3)
})

test('statistics summary ignores responses after another tenant is selected', async () => {
  const source = await readFile(
    new URL(
      '../src/admin/pages/Platform/PlatformTenantStats.vue',
      import.meta.url
    ),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const pending = []
  const context = vm.createContext({
    computed,
    nextTick,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useEnterTenant: () => ({ enterTenant() {}, startingTenantId: ref(null) }),
    onMounted() {},
    getPlatformTenants: () => new Promise((resolve) => pending.push(resolve)),
    Coins: {},
    Layers: {},
    MessageSquare: {},
    Zap: {}
  })
  vm.runInContext(script, context)
  const first = vm.runInContext(
    "selectedTenant.value = { uuid: 'a' }; loadSummary()",
    context
  )
  const second = vm.runInContext(
    "selectedTenant.value = { uuid: 'b' }; loadSummary()",
    context
  )
  pending[1]({ results: [{ uuid: 'b', name: 'New' }] })
  await second
  pending[0]({ results: [{ uuid: 'a', name: 'Old' }] })
  await first
  assert.equal(vm.runInContext('selectedTenant.value.name', context), 'New')
  assert.equal(vm.runInContext('summaryLoading.value', context), false)
})

test('statistics keeps a failed load visible until a retry succeeds', async () => {
  const source = await readFile(
    new URL(
      '../src/admin/pages/Platform/PlatformTenantStats.vue',
      import.meta.url
    ),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let failure = new Error('offline')
  const context = vm.createContext({
    computed,
    nextTick,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useEnterTenant: () => ({ enterTenant() {}, startingTenantId: ref(null) }),
    onMounted() {},
    getPlatformTenantStats: async () => {
      if (failure) throw failure
      return { results: [] }
    },
    Coins: {},
    Layers: {},
    MessageSquare: {},
    Zap: {}
  })
  vm.runInContext(script, context)
  await vm.runInContext('fetchStats()', context)
  assert.equal(vm.runInContext('error.value.requestId', context), '')
  failure = {
    response: { status: 503, headers: { 'x-request-id': 'ENV_VALUE=fixture' } }
  }
  await vm.runInContext('fetchStats()', context)
  assert.equal(vm.runInContext('error.value.requestId', context), '')
  failure = null
  await vm.runInContext('fetchStats()', context)
  assert.equal(vm.runInContext('rows.value.length', context), 0)
  assert.equal(vm.runInContext('error.value', context), null)
})

test('statistics retry preserves failure while loading and replaces old data', async () => {
  const source = await readFile(
    new URL(
      '../src/admin/pages/Platform/PlatformTenantStats.vue',
      import.meta.url
    ),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let request
  const context = vm.createContext({
    computed,
    nextTick,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useEnterTenant: () => ({}),
    onMounted() {},
    getPlatformTenantStats: () =>
      new Promise((resolve, reject) => {
        request = { resolve, reject }
      }),
    Coins: {},
    Layers: {},
    MessageSquare: {},
    Zap: {}
  })
  vm.runInContext(script, context)
  vm.runInContext("rows.value = [{ name: 'old' }]", context)
  const failed = vm.runInContext('fetchStats()', context)
  const requestId = '0123456789abcdef0123456789abcdef'
  request.reject({
    response: { status: 503, headers: { 'x-request-id': requestId } }
  })
  await failed
  assert.equal(vm.runInContext('error.value.requestId', context), requestId)
  const retry = vm.runInContext('fetchStats()', context)
  assert.equal(vm.runInContext('loading.value', context), true)
  assert.equal(vm.runInContext('error.value.requestId', context), requestId)
  request.resolve({ results: [{ name: 'fresh' }] })
  await retry
  assert.equal(vm.runInContext('rows.value[0].name', context), 'fresh')
  assert.equal(vm.runInContext('error.value', context), null)
})

test('statistics warning includes every tenant with a measured failure rate of at least 5%', async () => {
  const context = await createContext(async () => [], 'PlatformTenantStats.vue')
  vm.runInContext(
    `rows.value = [
      { name: 'One run', run_count: 1, failed_count: 1, fail_rate: 100 },
      { name: 'At threshold', run_count: 20, failed_count: 1, fail_rate: 5 },
      { name: 'Below threshold', run_count: 25, failed_count: 1, fail_rate: 4 },
      { name: 'No runs', run_count: 0, failed_count: 0, fail_rate: null }
    ]`,
    context
  )
  assert.equal(vm.runInContext('highFailureRows.value.length', context), 2)
  assert.equal(
    vm.runInContext('highFailureNames.value', context),
    'One run and At threshold'
  )
  vm.runInContext("locale.value = 'es'", context)
  assert.equal(
    vm.runInContext('highFailureNames.value', context),
    'One run y At threshold'
  )
  assert.equal(
    vm.runInContext('failureClass(rows.value[0])', context),
    'font-semibold text-danger-700'
  )
  vm.runInContext(
    `rows.value.push(
      { name: 'Third tenant', run_count: 10, failed_count: 1, fail_rate: 10 },
      { name: 'Fourth tenant', run_count: 10, failed_count: 1, fail_rate: 10 }
    )`,
    context
  )
  assert.equal(vm.runInContext('highFailureRows.value.length', context), 4)
  assert.match(
    vm.runInContext('highFailureNames.value', context),
    /Third tenant/
  )
  assert.doesNotMatch(
    vm.runInContext('highFailureNames.value', context),
    /Fourth tenant/
  )
  assert.equal(vm.runInContext('moreHighFailureTenants.value', context), 1)
})

test('statistics do not warn when the failure percentage rounds up to 5%', async () => {
  const context = await createContext(async () => [], 'PlatformTenantStats.vue')
  vm.runInContext(
    `rows.value = [
      { name: 'Almost at threshold', run_count: 401, failed_count: 20, fail_rate: 5 },
      { name: 'Just below threshold', run_count: 1001, failed_count: 50, fail_rate: 5 },
      { name: 'At threshold', run_count: 400, failed_count: 20, fail_rate: 5 }
    ]`,
    context
  )
  assert.equal(
    vm.runInContext('highFailureNames.value', context),
    'At threshold'
  )
  assert.equal(
    vm.runInContext('failureClass(rows.value[0])', context),
    'text-ink-700'
  )
  assert.equal(
    vm.runInContext('formatFailureRate(rows.value[0])', context),
    '4.99%'
  )
  assert.equal(
    vm.runInContext('formatFailureRate(rows.value[1])', context),
    '<5%'
  )
  assert.equal(
    vm.runInContext('formatFailureRate(rows.value[2])', context),
    '5%'
  )
  assert.equal(
    vm.runInContext(
      "sortKey.value = 'fail_rate'; filteredRows.value[0].name",
      context
    ),
    'At threshold'
  )
})

test('statistics format counts and decimal metrics in the selected language', async () => {
  const context = await createContext(async () => [], 'PlatformTenantStats.vue')
  const value = (expression) => vm.runInContext(expression, context)
  value("locale.value = 'es'")
  assert.equal(value('formatNumber(1234567)'), '1.234.567')
  assert.equal(
    value('formatCosts({ EUR: 1234.5, USD: 0.6 })'),
    'EUR 1234,50 / USD 0,60'
  )
  assert.equal(value('formatDuration(1250)'), '1,3 s')
  assert.equal(
    value(
      'formatFailureRate({ run_count: 401, failed_count: 20, fail_rate: 5 })'
    ),
    '4,99\u00a0%'
  )
  assert.equal(
    value(
      'formatFailureRate({ run_count: 1001, failed_count: 50, fail_rate: 5 })'
    ),
    '<5\u00a0%'
  )
  value("locale.value = 'en'")
  assert.equal(value('formatNumber(1234567)'), '1,234,567')
  assert.equal(
    value('formatCosts({ EUR: 1234.5, USD: 0.6 })'),
    'EUR 1,234.50 / USD 0.60'
  )
  assert.equal(value('formatDuration(1250)'), '1.3 s')
})

test('statistics paginate sorted results while CSV exports all filtered rows safely', async () => {
  const source = await readFile(
    new URL(
      '../src/admin/pages/Platform/PlatformTenantStats.vue',
      import.meta.url
    ),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let csv
  const context = vm.createContext({
    computed,
    nextTick,
    ref,
    useI18n: () => ({ t: (key) => key, locale: ref('es') }),
    useEnterTenant: () => ({ enterTenant() {}, startingTenantId: ref(null) }),
    onMounted() {},
    Coins: {},
    Layers: {},
    MessageSquare: {},
    Zap: {},
    Blob: class {
      constructor(parts) {
        csv = parts.join('')
      }
    },
    URL: { createObjectURL: () => 'blob:test', revokeObjectURL() {} },
    document: { createElement: () => ({ click() {} }) }
  })
  vm.runInContext(script, context)
  vm.runInContext(
    `rows.value = Array.from({ length: 25 }, (_, i) => ({
    name: i === 0 ? '=formula' : 'Tenant ' + i, slug: 'tenant-' + i,
    status: 'active', run_count: i, costs: { EUR: 1234.5, USD: 0.6 }
  })); page.value = 2`,
    context
  )
  assert.equal(vm.runInContext('visibleRows.value.length', context), 5)
  vm.runInContext('exportCsv()', context)
  assert.equal(csv.split('\n').length, 26)
  assert.match(csv, /"'=formula"/)
  assert.match(csv, /"EUR 1234\.50 \/ USD 0\.60"/)
  vm.runInContext("setStatusFilter('suspended')", context)
  assert.equal(vm.runInContext('page.value', context), 1)
  assert.equal(vm.runInContext('visibleRows.value.length', context), 0)
  vm.runInContext(
    "setStatusFilter('active'); search.value = 'missing'; page.value = 2; clearSearch()",
    context
  )
  assert.equal(vm.runInContext('search.value', context), '')
  assert.equal(vm.runInContext('statusFilter.value', context), 'active')
  assert.equal(vm.runInContext('page.value', context), 1)
  assert.equal(vm.runInContext('filteredRows.value.length', context), 25)
  vm.runInContext(
    "search.value = 'missing'; page.value = 2; clearFilters()",
    context
  )
  assert.equal(vm.runInContext('search.value', context), '')
  assert.equal(vm.runInContext('statusFilter.value', context), '')
  assert.equal(vm.runInContext('page.value', context), 1)
  assert.equal(vm.runInContext('filteredRows.value.length', context), 25)
  vm.runInContext('page.value = 2; setPageSize(10)', context)
  assert.equal(vm.runInContext('page.value', context), 1)
  assert.equal(vm.runInContext('pageSize.value', context), 10)
})
