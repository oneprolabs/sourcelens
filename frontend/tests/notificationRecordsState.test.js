import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileStyle, parse } from '@vue/compiler-sfc'

const ref = (value) => ({ value })

test('dark delivery errors style the records page and drawer without coloring the root', async () => {
  const file = new URL(
    '../src/admin/pages/Notifications/Records.vue',
    import.meta.url
  )
  const { descriptor } = parse(await readFile(file, 'utf8'))
  const { code, errors } = compileStyle({
    source: descriptor.styles[0].content,
    filename: file.pathname,
    id: 'data-v-records-test',
    scoped: true
  })
  assert.deepEqual(errors, [])
  assert.match(
    code,
    /:root\[data-theme='dark'\]\s+:is\(\.records-page,\s*\.notification-record-detail-drawer\)\s+\.record-delivery-error\s*\{/
  )
  assert.doesNotMatch(code, /:root\[data-theme='dark'\]\s*\{/)
})

test('notification records show load errors and ignore stale responses', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Notifications/Records.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function fetchRecords()')
  const end = source.indexOf('\nonMounted(', start)
  assert.ok(start >= 0 && end > start)
  const requests = []
  let pendingFilter = true
  const context = vm.createContext({
    listRequestId: 0,
    loading: ref(false),
    listError: ref(''),
    hasLoaded: ref(false),
    records: ref([]),
    sourceApps: ref([]),
    providerTypes: ref([]),
    counts: ref(null),
    total: ref(0),
    page: ref(1),
    pageSize: ref(20),
    preferencesStore: { currentTimezone: 'Asia/Shanghai' },
    filters: ref({
      search: '',
      start_date: '2026-11-17',
      end_date: '2026-11-20'
    }),
    initialWindow: ref(null),
    notificationsAdminApi: {
      getRecords: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    },
    cancelDebouncedFetch: () => (pendingFilter = false),
    t: (key) => key
  })
  vm.runInContext(source.slice(start, end), context)
  const oldRequest = vm.runInContext('fetchRecords()', context)
  assert.equal(pendingFilter, false)
  context.filters.value.search = 'example'
  const currentRequest = vm.runInContext('fetchRecords()', context)
  requests[1].resolve({
    results: [{ uuid: 'new' }],
    total: 1,
    source_apps: ['lens', 'task'],
    provider_types: ['custom', 'wecom']
  })
  await currentRequest
  requests[0].reject(new Error('late failure'))
  await oldRequest
  assert.equal(context.records.value[0].uuid, 'new')
  assert.deepEqual(context.sourceApps.value, ['lens', 'task'])
  assert.deepEqual(context.providerTypes.value, ['custom', 'wecom'])
  assert.equal(context.listError.value, '')
  assert.equal(requests[1].params.search, 'example')
  assert.equal(requests[1].params.timezone, 'Asia/Shanghai')

  const failed = vm.runInContext('fetchRecords()', context)
  requests[2].reject(new Error('PRIVATE_PROVIDER_CONFIG at /private/transport'))
  await failed
  assert.equal(context.listError.value, 'notificationManagement.loadFailed')
  assert.equal(context.records.value[0].uuid, 'new')
  assert.deepEqual(context.providerTypes.value, ['custom', 'wecom'])
  const retry = vm.runInContext('fetchRecords()', context)
  assert.equal(context.loading.value, true)
  assert.equal(context.listError.value, 'notificationManagement.loadFailed')
  requests[3].resolve({ results: [], total: 0 })
  await retry
  assert.equal(context.listError.value, '')
  assert.equal(context.hasLoaded.value, true)
  assert.equal(context.records.value.length, 0)
  assert.equal(context.loading.value, false)

  context.filters.value.source_app = 'task'
  const staleOptions = vm.runInContext('fetchRecords()', context)
  context.filters.value.source_app = 'lens'
  const latestOptions = vm.runInContext('fetchRecords()', context)
  requests[5].resolve({
    results: [{ uuid: 'latest' }],
    total: 1,
    status_counts: { total: 1 },
    source_apps: ['lens', 'task'],
    provider_types: ['email']
  })
  await latestOptions
  requests[4].resolve({
    results: [{ uuid: 'obsolete' }],
    total: 99,
    status_counts: { total: 99 },
    source_apps: ['obsolete'],
    provider_types: ['obsolete']
  })
  await staleOptions
  assert.equal(requests[5].params.source_app, 'lens')
  assert.equal(context.records.value[0].uuid, 'latest')
  assert.equal(context.counts.value.total, 1)
  assert.equal(context.loading.value, false)
  assert.deepEqual(context.sourceApps.value, ['lens', 'task'])
  assert.deepEqual(context.providerTypes.value, ['email'])
})

test('notification detail ignores obsolete responses and allows retry after failure', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Notifications/Records.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('async function fetchDetail(')
  const end = source.indexOf('\nasync function fetchRecords()', start)
  const openStart = source.indexOf('function openDetail(')
  const openEnd = source.indexOf('\nfunction closeDetail()', openStart)
  assert.ok(start >= 0 && end > start)
  assert.ok(openStart >= 0 && openEnd > openStart)
  const requests = []
  const context = vm.createContext({
    detailRequestId: 0,
    detailTrigger: null,
    detailLoading: ref(false),
    detailErrorKey: ref(''),
    detailRecord: ref(null),
    detailVisible: ref(false),
    selectedRecordUuid: ref(null),
    notificationsAdminApi: {
      getRecord: (uuid) =>
        new Promise((resolve, reject) =>
          requests.push({ uuid, resolve, reject })
        )
    },
    t: (key) => key
  })
  vm.runInContext(source.slice(openStart, openEnd), context)
  vm.runInContext(source.slice(start, end), context)
  const oldRequest = vm.runInContext('openDetail("first")', context)
  const trigger = {}
  context.trigger = trigger
  const currentRequest = vm.runInContext(
    'openDetail("second", trigger)',
    context
  )
  assert.equal(context.detailTrigger, trigger)
  assert.deepEqual(
    requests.map(({ uuid }) => uuid),
    ['first', 'second']
  )
  requests[1].reject(new Error('PRIVATE_PROVIDER_CONFIG at /private/transport'))
  await currentRequest
  requests[0].resolve({ uuid: 'first' })
  await oldRequest
  assert.equal(context.detailRecord.value, null)
  assert.equal(
    context.detailErrorKey.value,
    'notificationManagement.loadFailed'
  )
  assert.equal(context.detailLoading.value, false)

  const retry = vm.runInContext('fetchDetail()', context)
  assert.equal(
    context.detailErrorKey.value,
    'notificationManagement.loadFailed'
  )
  await vm.runInContext('fetchDetail()', context)
  assert.equal(requests.length, 3)
  requests[2].resolve({ uuid: 'second' })
  await retry
  assert.equal(context.detailRecord.value.uuid, 'second')
  assert.equal(context.detailErrorKey.value, '')
  assert.equal(context.detailLoading.value, false)

  const oldLanguage = vm.runInContext('fetchDetail()', context)
  const newLanguage = vm.runInContext('fetchDetail({ refresh: true })', context)
  requests[4].resolve({ uuid: 'second', title: 'Nuevo título' })
  await newLanguage
  requests[3].resolve({ uuid: 'second', title: 'Old title' })
  await oldLanguage
  assert.equal(context.detailRecord.value.title, 'Nuevo título')
})

test('changing filters invalidates pending results before the debounce', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Notifications/Records.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('function onFiltersChanged()')
  const end = source.indexOf('\n}', start) + 2
  assert.ok(start >= 0 && end > start)
  let scheduled = 0
  const context = vm.createContext({
    listRequestId: 4,
    page: ref(3),
    loading: ref(false),
    debouncedFetch: () => scheduled++
  })
  vm.runInContext(source.slice(start, end), context)
  vm.runInContext('onFiltersChanged()', context)
  assert.equal(context.listRequestId, 5)
  assert.equal(context.page.value, 1)
  assert.equal(context.loading.value, true)
  assert.equal(scheduled, 1)
})

test('clear all removes the actual date range and restores results', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Notifications/Records.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('function clearAllFilters()')
  const end = source.indexOf('\nfunction openDetail', start)
  assert.ok(start >= 0 && end > start)
  let calls = 0
  let focused = false
  const context = vm.createContext({
    initialWindow: ref({ start_date: '2026-11-20', end_date: '2026-11-23' }),
    filters: ref({ search: 'missing', status: 'failed' }),
    page: ref(4),
    fetchRecords: () => calls++,
    nextTick: (callback) => callback(),
    searchInputRef: ref({ focus: () => (focused = true) })
  })
  vm.runInContext(source.slice(start, end), context)
  vm.runInContext('clearAllFilters()', context)
  assert.equal(context.initialWindow.value, null)
  assert.equal(
    Object.values(context.filters.value).every((value) => !value),
    true
  )
  assert.equal(context.page.value, 1)
  assert.equal(calls, 1)
  assert.equal(focused, true)
})

test('record row opens details without interrupting interactive controls or text selection', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Notifications/Records.vue', import.meta.url),
    'utf8'
  )
  assert.ok(source.includes('@click="openDetailFromRow($event, r.uuid)"'))
  const start = source.indexOf('function openDetailFromRow(')
  const end = source.indexOf('\nfunction openDetail(', start)
  assert.ok(start >= 0 && end > start)
  const opened = []
  let selection = { isCollapsed: true }
  const context = vm.createContext({
    openDetail: (uuid) => opened.push(uuid),
    window: { getSelection: () => selection }
  })
  vm.runInContext(source.slice(start, end), context)
  const event = {
    button: 0,
    target: { closest: () => null }
  }
  context.openDetailFromRow(event, 'record-1')
  assert.deepEqual(opened, ['record-1'])
  context.openDetailFromRow(
    { ...event, target: { closest: () => ({}) } },
    'control'
  )
  selection = { isCollapsed: false }
  context.openDetailFromRow(event, 'selection')
  selection = { isCollapsed: true }
  for (const override of [
    { button: 1 },
    { ctrlKey: true },
    { metaKey: true },
    { shiftKey: true },
    { altKey: true },
    { defaultPrevented: true }
  ]) {
    context.openDetailFromRow({ ...event, ...override }, 'modified')
  }
  assert.deepEqual(opened, ['record-1'])
})
