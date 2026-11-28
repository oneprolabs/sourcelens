import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

const ref = (value) => ({ value })

function loadUsageFilters(source, context) {
  const start = source.indexOf('function usageRequestFilters()')
  const end = source.indexOf('\n}', start) + 2
  assert.ok(start >= 0 && end > start)
  vm.runInContext(source.slice(start, end), context)
}

test('usage filters retain the newest result and failed requests can be retried', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/LLM/Usage.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function fetchList()')
  const end = source.indexOf('\n}', start) + 2
  assert.ok(start >= 0 && end > start)

  const requests = []
  const context = vm.createContext({
    listRequestId: 0,
    loading: ref(false),
    error: ref(''),
    page: ref(1),
    pageSize: ref(20),
    usageTimezone: ref('Asia/Shanghai'),
    bucketFilter: ref(null),
    selectedUserId: ref(''),
    filters: { search: 'old', result: '', startDate: '', endDate: '' },
    items: ref([]),
    total: ref(0),
    t: () => 'Load failed',
    extractErrorMessage: (err, fallback) => fallback,
    llmAdminApi: {
      getLLMUsage: (params) =>
        new Promise((resolve, reject) => {
          requests.push({ params, resolve, reject })
        })
    }
  })
  loadUsageFilters(source, context)
  vm.runInContext(source.slice(start, end), context)
  const oldRequest = vm.runInContext('fetchList()', context)
  context.filters.search = 'new'
  context.filters.model = 'history'
  context.filters.result = 'transferred'
  const newRequest = vm.runInContext('fetchList()', context)
  requests[1].resolve({ results: [{ id: 'new' }], total: 1 })
  await newRequest
  requests[0].reject(new Error('stale failure'))
  await oldRequest
  assert.equal(context.items.value[0].id, 'new')
  assert.equal(context.total.value, 1)
  assert.equal(context.error.value, '')
  assert.equal(context.loading.value, false)
  assert.equal(requests[1].params.search, 'new')
  assert.equal(requests[1].params.model_exact, 'history')
  assert.equal(requests[1].params.result, 'transferred')
  assert.equal(requests[1].params.timezone, 'Asia/Shanghai')

  const failedRequest = vm.runInContext('fetchList()', context)
  requests[2].reject(new Error('network error'))
  await failedRequest
  assert.equal(context.items.value.length, 0)
  assert.equal(context.total.value, 0)
  assert.equal(context.error.value, 'Load failed')
  context.filters.model = ''
  const retry = vm.runInContext('fetchList()', context)
  assert.equal(context.error.value, '')
  assert.equal('model_exact' in requests[3].params, false)
  requests[3].resolve({ results: [], total: 0 })
  await retry
  assert.equal(context.loading.value, false)
  assert.equal(context.error.value, '')
})

test('typing a new search invalidates an in-flight list before the debounce', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/LLM/Usage.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('function onSearchInput()')
  const end = source.indexOf('\n}', start) + 2
  let debounceCalls = 0
  const context = vm.createContext({
    listRequestId: 7,
    loading: ref(false),
    error: ref('old error'),
    onModelInput: () => debounceCalls++
  })
  vm.runInContext(source.slice(start, end), context)
  vm.runInContext('onSearchInput()', context)
  assert.equal(context.listRequestId, 8)
  assert.equal(context.loading.value, true)
  assert.equal(context.error.value, '')
  assert.equal(debounceCalls, 1)
})

test('model options recover independently and retain their last good values on failure', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/LLM/Usage.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function fetchModelOptions()')
  const end = source.indexOf('\n}', start) + 2
  assert.ok(start >= 0 && end > start)

  const requests = []
  const context = vm.createContext({
    modelOptionsRequestId: 0,
    modelOptions: ref(['old-model']),
    modelOptionsLoading: ref(false),
    modelOptionsError: ref(false),
    filters: { model: 'old-model' },
    items: ref([{ id: 'usage-record' }]),
    error: ref(''),
    llmAdminApi: {
      getUsageModels: () =>
        new Promise((resolve, reject) => requests.push({ resolve, reject }))
    }
  })
  vm.runInContext(source.slice(start, end), context)
  const request = () => vm.runInContext('fetchModelOptions()', context)

  const invalid = request()
  requests[0].resolve({ results: ['unexpected-response'] })
  await invalid
  assert.deepEqual(context.modelOptions.value, ['old-model'])
  assert.equal(context.modelOptionsError.value, true)
  assert.equal(context.modelOptionsLoading.value, false)

  const unsupported = request()
  requests[1].reject({ response: { status: 404 } })
  await unsupported
  assert.deepEqual(context.modelOptions.value, ['old-model'])
  assert.equal(context.modelOptionsError.value, true)
  assert.equal(context.filters.model, 'old-model')
  assert.equal(context.error.value, '')
  assert.equal(context.items.value[0].id, 'usage-record')

  const stale = request()
  const fresh = request()
  assert.equal(context.modelOptionsLoading.value, true)
  requests[2].reject(new Error('stale failure'))
  await stale
  assert.equal(context.modelOptionsLoading.value, true)
  requests[3].resolve(['new-model'])
  await fresh
  assert.deepEqual(context.modelOptions.value, ['new-model'])
  assert.equal(context.modelOptionsError.value, false)
  assert.equal(context.modelOptionsLoading.value, false)
  assert.equal(context.filters.model, 'old-model')

  const empty = request()
  requests[4].resolve([])
  await empty
  assert.deepEqual(context.modelOptions.value, [])
  assert.equal(context.modelOptionsError.value, false)
})

test('a keyboard retry restores model filter focus without stealing a later focus', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/LLM/Usage.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function retryModelOptions(')
  const end = source.indexOf('\n}', start) + 2
  assert.ok(start >= 0 && end > start)

  const search = {}
  const document = { body: {} }
  const retry = {
    isConnected: true,
    focus: () => (document.activeElement = retry)
  }
  document.activeElement = retry
  const model = { focus: () => (document.activeElement = model) }
  const refresh = { focus: () => (document.activeElement = refresh) }
  document.getElementById = (id) =>
    id === 'llm-usage-model-filter' ? model : refresh
  let nextActive = document.body
  let recovered = true
  const context = vm.createContext({
    document,
    isMobile: ref(false),
    moreFiltersOpen: ref(false),
    fetchModelOptions: async () => {
      document.activeElement = nextActive
      return recovered
    },
    nextTick: async () => {}
  })
  vm.runInContext(source.slice(start, end), context)

  await context.retryModelOptions({ currentTarget: retry })
  assert.equal(document.activeElement, model)

  document.activeElement = retry
  context.isMobile.value = true
  await context.retryModelOptions({ currentTarget: retry })
  assert.equal(context.moreFiltersOpen.value, true)
  assert.equal(document.activeElement, model)

  document.activeElement = retry
  nextActive = search
  await context.retryModelOptions({ currentTarget: retry })
  assert.equal(document.activeElement, search)

  document.activeElement = retry
  nextActive = document.body
  model.disabled = true
  await context.retryModelOptions({ currentTarget: retry })
  assert.equal(document.activeElement, refresh)

  document.activeElement = retry
  recovered = false
  await context.retryModelOptions({ currentTarget: retry })
  assert.equal(document.activeElement, retry)
})

test('export uses selected filters, reports failures, and ignores completion after leaving', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/LLM/Usage.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function exportCsv()')
  const end = source.indexOf('\n}', start) + 2
  const requests = []
  const errors = []
  let downloads = 0
  const context = vm.createContext({
    exportRequestId: 0,
    exporting: ref(false),
    loading: ref(false),
    error: ref(''),
    usageTimezone: ref('America/New_York'),
    bucketFilter: ref({ bucket: '2026-01-31T01:00:00', granularity: 'day' }),
    usageCalendarDate: () => '2026-01-31',
    selectedUserId: ref('12'),
    filters: {
      search: 'model',
      model: 'history',
      result: 'transferred',
      startDate: '2026-01-01',
      endDate: '2026-01-31'
    },
    llmAdminApi: {
      exportLLMUsage: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    },
    URL: { createObjectURL: () => 'blob:test', revokeObjectURL: () => {} },
    document: { createElement: () => ({ click: () => downloads++ }) },
    showError: (message) => errors.push(message),
    t: () => 'Export failed'
  })
  loadUsageFilters(source, context)
  vm.runInContext(source.slice(start, end), context)
  const success = vm.runInContext('exportCsv()', context)
  assert.deepEqual(
    { ...requests[0].params },
    {
      timezone: 'America/New_York',
      bucket: '2026-01-31T01:00:00',
      bucket_granularity: 'day',
      user_id: '12',
      search: 'model',
      model_exact: 'history',
      result: 'transferred',
      start_date: '2026-01-01',
      end_date: '2026-01-31'
    }
  )
  requests[0].resolve({})
  await success
  assert.equal(downloads, 1)
  const failure = vm.runInContext('exportCsv()', context)
  requests[1].reject(new Error('network'))
  await failure
  assert.deepEqual(errors, ['Export failed'])
  const abandoned = vm.runInContext('exportCsv()', context)
  context.exportRequestId++
  requests[2].resolve({})
  await abandoned
  assert.equal(downloads, 1)
  assert.equal(context.exporting.value, false)
})
