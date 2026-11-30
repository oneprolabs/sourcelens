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
    selectedSourceIds: { value: [] },
    loading: { value: false },
    loadError: { value: '' },
    formError: { value: '' },
    pageActive: true,
    knowledgeViewInitialized: true,
    totalDataSources: { value: 0 },
    knowledgeSummary: { value: null },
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
  assert.equal(context.loadError.value, '')
})

test('knowledge load failure stays visible until retry succeeds', async () => {
  const { context, requests, applied } = await createLoader()
  const first = vm.runInContext('load()', context)
  requests[0].reject(new Error('offline'))
  await first
  assert.equal(context.loadError.value, 'lensAdmin.messages.loadFailed')
  assert.deepEqual(applied, [])
  const second = vm.runInContext('load()', context)
  requests[1].resolve(['restored'])
  await second
  assert.equal(context.loadError.value, '')
  assert.deepEqual(applied, [['restored']])
})

test('a status response started before a new list load cannot change its rows', async () => {
  const source = await readFile(
    new URL('../src/pages/lens/DataSources.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function refreshDataSourceRows()')
  const end = source.indexOf('\nfunction startDynamicRefresh()', start)
  const request = defer()
  const rows = [{ uuid: 'same-source', status: 'new' }]
  const context = vm.createContext({
    dynamicRefreshTimer: { value: null },
    dynamicRefreshInFlight: { value: false },
    dynamicRefreshSnapshot: { value: '' },
    dynamicRefreshDelay: { value: 5000 },
    dataSources: { value: rows },
    selectedDataSource: { value: null },
    pageActive: true,
    shouldRefreshDataSources: () => true,
    listDataSourceSyncStatuses: () => request.promise,
    mergeDataSourceSyncStatuses: () => [{ uuid: 'same-source', status: 'old' }],
    nextSyncStatusRefreshDelay: (delay) => delay,
    applyCompletedTaskResults() {},
    updateDynamicRefresh() {},
    stopDynamicRefresh() {}
  })
  vm.runInContext(`let loadRequestId = 1\n${source.slice(start, end)}`, context)
  const refresh = vm.runInContext('refreshDataSourceRows()', context)
  vm.runInContext('loadRequestId++', context)
  request.resolve([{ uuid: 'same-source', status: 'old' }])
  await refresh
  assert.equal(context.dataSources.value, rows)
  assert.equal(context.dynamicRefreshInFlight.value, false)
})

test('a recovered failure on the last page returns to an existing page', async () => {
  const source = await readFile(
    new URL('../src/pages/lens/DataSources.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function refreshDataSourceRows()')
  const end = source.indexOf('\nfunction startDynamicRefresh()', start)
  let loadedPage = null
  const context = vm.createContext({
    dynamicRefreshTimer: { value: null },
    dynamicRefreshInFlight: { value: false },
    dynamicRefreshSnapshot: { value: '' },
    dynamicRefreshDelay: { value: 5000 },
    dataSources: { value: [{ uuid: 'recovered' }] },
    failedOnly: { value: true },
    currentPage: { value: 2 },
    pageSize: { value: 20 },
    pageActive: true,
    shouldRefreshDataSources: () => true,
    listDataSourceSyncStatuses: async () => [{ uuid: 'recovered' }],
    mergeDataSourceSyncStatuses: (rows) => rows,
    nextSyncStatusRefreshDelay: (delay) => delay,
    hasDataSourceSyncFailure: () => false,
    applyCompletedTaskResults() {},
    datasourceListParams: () => ({ sync_failed: 'true' }),
    listDataSources: async () => ({ count: 20 }),
    load: async () => {
      loadedPage = context.currentPage.value
    },
    updateDynamicRefresh() {},
    stopDynamicRefresh() {}
  })
  vm.runInContext(`let loadRequestId = 1\n${source.slice(start, end)}`, context)
  await vm.runInContext('refreshDataSourceRows()', context)
  assert.equal(loadedPage, 1)
  assert.equal(context.dynamicRefreshInFlight.value, false)
})
