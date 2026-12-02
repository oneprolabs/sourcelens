import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, ref } from 'vue'

async function auditContext(getPlatformAudit, extras = {}) {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformAudit.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showError: extras.showError || (() => {}) }),
    onMounted() {},
    onBeforeUnmount() {},
    clearTimeout,
    setTimeout,
    getPlatformAudit,
    ...extras
  })
  vm.runInContext(script, context)
  return context
}

test('audit table displays local time to the minute and preserves invalid values', async () => {
  const context = await auditContext(async () => ({}))
  assert.equal(
    vm.runInContext(
      'formatAuditTableDate(new Date(2026, 0, 2, 3, 4, 5))',
      context
    ),
    '2026-01-02 03:04'
  )
  assert.equal(
    vm.runInContext("formatAuditTableDate('bad date')", context),
    'bad date'
  )
  assert.equal(vm.runInContext("formatDate('bad date')", context), 'bad date')
  assert.equal(vm.runInContext('formatAuditTableDate(null)', context), '—')
})

test('audit pagination uses the selected page size and ignores stale responses', async () => {
  const pending = []
  const context = await auditContext(
    (params) => new Promise((resolve) => pending.push({ params, resolve }))
  )
  vm.runInContext('currentPage.value = 3; fetchAudit()', context)
  vm.runInContext('pageSize.value = 10; handlePageSizeChange()', context)
  assert.equal(pending[1].params.page, 1)
  assert.equal(pending[1].params.page_size, 10)
  pending[1].resolve({ results: [{ uuid: 'new' }], count: 1 })
  await new Promise(setImmediate)
  pending[0].resolve({ results: [{ uuid: 'old' }], count: 50 })
  await new Promise(setImmediate)
  assert.equal(vm.runInContext('rows.value[0].uuid', context), 'new')
  assert.equal(vm.runInContext('totalCount.value', context), 1)
})

test('audit export uses all applied filters without pagination', async () => {
  let params
  let downloads = 0
  const context = await auditContext(async () => ({}), {
    exportPlatformAudit: async (value) => {
      params = value
      return 'all-filtered-rows'
    },
    URL: { createObjectURL: () => 'blob:test', revokeObjectURL() {} },
    document: { createElement: () => ({ click: () => downloads++ }) }
  })
  await vm.runInContext(
    "loaded.value = true; search.value = searchInput.value = 'node'; actionFilter.value = 'node.'; tenantFilter.value = 'tenant'; resultFilter.value = 'failed'; currentPage.value = 2; exportCsv()",
    context
  )
  assert.deepEqual(JSON.parse(JSON.stringify(params)), {
    search: 'node',
    action: 'node.',
    tenant: 'tenant',
    result: 'failed'
  })
  assert.equal(downloads, 1)
})

test('audit export keeps its download when the administrator changes pages or page size', async () => {
  let resolveExport
  let downloads = 0
  const context = await auditContext(async () => ({ results: [], count: 45 }), {
    exportPlatformAudit: () =>
      new Promise((resolve) => {
        resolveExport = resolve
      }),
    URL: { createObjectURL: () => 'blob:test', revokeObjectURL() {} },
    document: { createElement: () => ({ click: () => downloads++ }) }
  })
  await vm.runInContext(
    "searchInput.value = search.value = 'node'; fetchAudit()",
    context
  )
  const request = vm.runInContext('exportCsv()', context)
  vm.runInContext('goToPage(2)', context)
  assert.equal(vm.runInContext('currentPage.value', context), 2)
  assert.equal(vm.runInContext('exporting.value', context), true)
  vm.runInContext('pageSize.value = 10; handlePageSizeChange()', context)
  assert.equal(vm.runInContext('currentPage.value', context), 1)
  assert.equal(vm.runInContext('exporting.value', context), true)
  resolveExport('csv')
  await request
  assert.equal(downloads, 1)
  assert.equal(vm.runInContext('exporting.value', context), false)
})

test('audit export suppresses an obsolete error while a new search is pending', async () => {
  let rejectExport
  const errors = []
  const context = await auditContext(async () => ({ results: [], count: 0 }), {
    exportPlatformAudit: () =>
      new Promise((_, reject) => {
        rejectExport = reject
      }),
    setTimeout: () => undefined,
    showError: (message) => errors.push(message)
  })
  await vm.runInContext('fetchAudit()', context)
  const request = vm.runInContext('exportCsv()', context)
  vm.runInContext("searchInput.value = 'new'; queueSearch()", context)
  rejectExport(new Error('unavailable'))
  await request
  assert.deepEqual(errors, [])
  assert.equal(vm.runInContext('exporting.value', context), false)
})

test('audit export waits for the applied search and a successful retry', async () => {
  const pending = []
  let downloads = 0
  const context = await auditContext(
    (params) =>
      new Promise((resolve, reject) =>
        pending.push({ params, resolve, reject })
      ),
    {
      exportPlatformAudit: async () => 'csv',
      URL: { createObjectURL: () => 'blob:test', revokeObjectURL() {} },
      document: { createElement: () => ({ click: () => downloads++ }) }
    }
  )
  const initial = vm.runInContext('fetchAudit()', context)
  pending[0].resolve({ results: [{ uuid: 'old' }], count: 1 })
  await initial
  assert.equal(vm.runInContext('canExport.value', context), true)
  vm.runInContext("searchInput.value = 'new'; exportCsv()", context)
  assert.equal(downloads, 0)
  const search = vm.runInContext("search.value = 'new'; fetchAudit()", context)
  assert.equal(vm.runInContext('canExport.value', context), false)
  pending[1].reject(new Error('unavailable'))
  await search
  vm.runInContext('exportCsv()', context)
  assert.equal(downloads, 0)
  const retry = vm.runInContext('fetchAudit()', context)
  assert.equal(
    vm.runInContext('error.value', context),
    'management.platformAuditLoadFailed'
  )
  assert.equal(pending[2].params.search, 'new')
  pending[2].resolve({ results: [{ uuid: 'fresh' }], count: 1 })
  await retry
  assert.equal(vm.runInContext('error.value', context), '')
  await vm.runInContext('exportCsv()', context)
  assert.equal(downloads, 1)
})

test('audit export reports errors and ignores results after filters change', async () => {
  let resolveExport
  let downloads = 0
  const errors = []
  const context = await auditContext(async () => ({ results: [], count: 0 }), {
    exportPlatformAudit: () =>
      new Promise((resolve) => {
        resolveExport = resolve
      }),
    showError: (message) => errors.push(message),
    URL: { createObjectURL: () => 'blob:test', revokeObjectURL() {} },
    document: { createElement: () => ({ click: () => downloads++ }) }
  })
  const request = vm.runInContext('loaded.value = true; exportCsv()', context)
  assert.equal(vm.runInContext('canExport.value', context), false)
  vm.runInContext("searchInput.value = 'changed'", context)
  resolveExport('old-filter-rows')
  await request
  assert.equal(downloads, 0)
  context.exportPlatformAudit = async () => {
    throw new Error('unavailable')
  }
  await vm.runInContext("searchInput.value = ''; exportCsv()", context)
  assert.deepEqual(errors, ['llm.usage.exportFailed'])
  assert.equal(vm.runInContext('canExport.value', context), true)
})

test('audit filters preserve an empty result and retry a failed request', async () => {
  let failed = true
  const context = await auditContext(async (params) => {
    if (failed) throw { response: { data: { detail: 'Unavailable' } } }
    return {
      count: params.search ? 0 : 1,
      results: params.search ? [] : [{ uuid: 'new' }]
    }
  })
  vm.runInContext("searchInput.value = 'missing'; applyFilters()", context)
  await new Promise(setImmediate)
  assert.equal(vm.runInContext('hasFilters.value', context), true)
  assert.equal(vm.runInContext('rows.value.length', context), 0)
  assert.equal(
    vm.runInContext('error.value', context),
    'management.platformAuditLoadFailed'
  )
  failed = false
  await vm.runInContext('fetchAudit()', context)
  assert.equal(vm.runInContext('error.value', context), '')
  assert.equal(vm.runInContext('rows.value.length', context), 0)
  vm.runInContext('resetFilters()', context)
  await new Promise(setImmediate)
  assert.equal(vm.runInContext('hasFilters.value', context), false)
  assert.equal(vm.runInContext('rows.value[0].uuid', context), 'new')
})
