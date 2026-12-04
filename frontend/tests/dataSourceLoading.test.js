import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

const defer = () => {
  let resolve, reject
  const promise = new Promise((yes, no) => {
    resolve = yes
    reject = no
  })
  return { promise, resolve, reject }
}

async function createLoader() {
  const source = await readFile(
    new URL('../src/pages/lens/DataSources.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('let loadRequestId = 0')
  const end = source.indexOf('\nasync function loadPluginIcons', start)
  const requests = [],
    applied = []
  const context = vm.createContext({
    AbortController,
    selectedSourceIds: { value: [] },
    loading: { value: false },
    loadError: { value: false },
    formError: { value: '' },
    pageActive: true,
    knowledgeViewInitialized: true,
    totalDataSources: { value: 0 },
    knowledgeSummary: { value: null },
    summaryUnavailable: { value: false },
    knowledgeScope: { value: 'tenant' },
    lensnodes: { value: [] },
    credentials: { value: [] },
    connections: { value: [] },
    plugins: { value: [] },
    pluginManifests: { value: {} },
    pluginIconUrls: { value: {} },
    llmConfigOptions: { value: [] },
    stopDynamicRefresh() {},
    updateDynamicRefresh() {},
    revokePluginIconUrls() {},
    datasourceListParams: () => ({}),
    getDataSourceSummary: async () => ({ total: 1, failed: 0 }),
    normalizeList: (v) => v,
    applyDataSourceRows: (v) => applied.push(v),
    listDataSources: () => {
      const request = defer()
      requests.push(request)
      return request.promise
    },
    listLensNodes: async () => [],
    listCredentials: async () => [],
    listConnections: async () => [],
    listPlugins: async () => [],
    llmAdminApi: { getLLMConfigAll: async () => [] },
    getPluginManifest: async () => ({}),
    loadPluginIcons: async () => ({}),
    extractErrorMessage: (error) => error.message,
    t: (key) => key,
    URL: { revokeObjectURL() {} }
  })
  vm.runInContext(source.slice(start, end), context)
  return { context, requests, applied }
}

test('newest knowledge list response wins over a delayed earlier response', async () => {
  const { context, requests, applied } = await createLoader()
  const first = vm.runInContext('load()', context)
  const second = vm.runInContext('load()', context)
  requests[1].resolve(['new'])
  await second
  requests[0].resolve(['old'])
  await first
  assert.deepEqual(applied, [['new']])
  assert.equal(context.knowledgeSummary.value.total, 1)
  assert.equal(context.loading.value, false)
})

test('a summary request failure does not hide the knowledge list', async () => {
  const { context, requests, applied } = await createLoader()
  context.getDataSourceSummary = async () => {
    throw new Error('summary unavailable')
  }
  const load = vm.runInContext('load()', context)
  requests[0].resolve(['available'])
  await load
  assert.deepEqual(applied, [['available']])
  assert.equal(context.knowledgeSummary.value, null)
  assert.equal(context.summaryUnavailable.value, true)
  assert.equal(context.loadError.value, false)
})

test('knowledge load failure stays visible until retry succeeds', async () => {
  const { context, requests, applied } = await createLoader()
  const first = vm.runInContext('load()', context)
  requests[0].reject(new Error('offline'))
  await first
  assert.equal(context.loadError.value, true)
  assert.deepEqual(applied, [])
  const second = vm.runInContext('load()', context)
  assert.equal(context.loading.value, true)
  assert.equal(context.loadError.value, true)
  requests[1].reject(new Error('still offline'))
  await second
  assert.equal(context.loadError.value, true)
  assert.deepEqual(applied, [])
  const third = vm.runInContext('load()', context)
  assert.equal(context.loadError.value, true)
  requests[2].resolve(['restored'])
  await third
  assert.equal(context.loadError.value, false)
  assert.deepEqual(applied, [['restored']])
})

async function createPoller(overrides) {
  const source = await readFile(
    new URL('../src/pages/lens/DataSources.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function refreshDataSourceRows()')
  const end = source.indexOf('\nfunction startDynamicRefresh()', start)
  const guardStart = source.indexOf('function isPageRequestCurrent(')
  const guardEnd = source.indexOf(
    '\nasync function refreshKnowledgeSummary',
    guardStart
  )
  const context = vm.createContext({
    dynamicRefreshTimer: { value: null },
    dynamicRefreshInFlight: { value: false },
    dynamicRefreshSnapshot: { value: '' },
    dynamicRefreshDelay: { value: 5000 },
    knowledgeScope: { value: 'tenant' },
    summaryUnavailable: { value: false },
    selectedDataSource: { value: null },
    pageActive: true,
    shouldRefreshDataSources: () => true,
    hasRunningDataSourceSync: () => true,
    refreshKnowledgeSummary() {},
    updateDynamicRefresh() {},
    stopDynamicRefresh() {},
    ...overrides
  })
  vm.runInContext(
    `let loadRequestId = 1\n${source.slice(guardStart, guardEnd)}\n${source.slice(start, end)}`,
    context
  )
  return context
}

test('a status response started before a new list load cannot change its rows', async () => {
  const request = defer()
  const rows = [{ uuid: 'same-source', status: 'new' }]
  const context = await createPoller({
    dataSources: { value: rows },
    listDataSourceSyncStatuses: () => request.promise,
    mergeDataSourceSyncStatuses: () => [{ uuid: 'same-source', status: 'old' }],
    nextSyncStatusRefreshDelay: (delay) => delay,
    applyCompletedTaskResults() {}
  })
  const refresh = vm.runInContext('refreshDataSourceRows()', context)
  vm.runInContext('loadRequestId++', context)
  request.resolve([{ uuid: 'same-source', status: 'old' }])
  await refresh
  assert.equal(context.dataSources.value, rows)
  assert.equal(context.dynamicRefreshInFlight.value, false)
})

test('a recovered failure on the last page returns to an existing page', async () => {
  let loadedPage = null
  const context = await createPoller({
    dataSources: { value: [{ uuid: 'recovered' }] },
    failedOnly: { value: true },
    currentPage: { value: 2 },
    pageSize: { value: 20 },
    listDataSourceSyncStatuses: async () => [{ uuid: 'recovered' }],
    mergeDataSourceSyncStatuses: (rows) => rows,
    nextSyncStatusRefreshDelay: (delay) => delay,
    hasDataSourceSyncFailure: () => false,
    applyCompletedTaskResults() {},
    datasourceListParams: () => ({ sync_failed: 'true' }),
    listDataSources: async () => ({ count: 20 }),
    load: async () => {
      loadedPage = context.currentPage.value
    }
  })
  await vm.runInContext('refreshDataSourceRows()', context)
  assert.equal(loadedPage, 1)
  assert.equal(context.dynamicRefreshInFlight.value, false)
})
