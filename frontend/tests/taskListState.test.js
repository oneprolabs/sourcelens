import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { nextTick as vueNextTick, ref as vueRef, watch as vueWatch } from 'vue'

const source = await readFile(
  new URL('../src/admin/pages/TaskManagement/List.vue', import.meta.url),
  'utf8'
)
const ref = (value) => ({ value })
const functionSource = (name, next) =>
  source.slice(
    source.indexOf(`async function ${name}`),
    source.indexOf(`\n${next}`, source.indexOf(`async function ${name}`))
  )

test('task list ignores stale responses and allows retry after failure', async () => {
  const requests = []
  const context = vm.createContext({
    listRequestId: 0,
    loading: ref(false),
    hasLoaded: ref(false),
    loadError: ref(''),
    tasks: ref([]),
    statusCounts: ref(null),
    currentPage: ref(1),
    pageSize: ref(20),
    totalCount: ref(0),
    totalPages: ref(1),
    filterStatus: ref(''),
    filterModule: ref(''),
    filterTaskName: ref('cleanup'),
    filterUserId: ref(''),
    filterStartDate: ref(''),
    filterEndDate: ref(''),
    searchQuery: ref('old'),
    preferencesStore: { currentTimezone: 'Asia/Shanghai' },
    taskManagementApi: {
      getExecutions: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    },
    extractResponseData: (data) => data,
    extractErrorMessage: () => 'Failed',
    t: (key) =>
      key === 'taskManagement.list.invalidSearch'
        ? 'Revise the search.'
        : 'Failed'
  })
  vm.runInContext(
    functionSource('loadTasks()', 'async function refreshProcessingTasks()'),
    context
  )
  const older = vm.runInContext('loadTasks()', context)
  context.searchQuery.value = 'new'
  context.preferencesStore.currentTimezone = 'America/New_York'
  const newer = vm.runInContext('loadTasks()', context)
  const counts = { all: 4, success: 1, failure: 2, started: 0, pending: 1 }
  requests[1].resolve({ results: [{ id: 2 }], count: 1, status_counts: counts })
  await newer
  requests[0].resolve({ results: [], count: 0, status_counts: { all: 0 } })
  await older
  assert.equal(context.tasks.value[0].id, 2)
  assert.deepEqual(context.statusCounts.value, counts)
  assert.equal(requests[1].params.include_status_counts, true)
  assert.equal(context.loadError.value, '')
  assert.equal(requests[1].params.keyword, 'new')
  assert.equal(requests[0].params.timezone, 'Asia/Shanghai')
  assert.equal(requests[1].params.timezone, 'America/New_York')
  assert.equal(requests[1].params.task_name, 'cleanup')
  const failed = vm.runInContext('loadTasks()', context)
  requests[2].reject(new Error('offline'))
  await failed
  assert.equal(context.loadError.value, 'Failed')
  assert.equal(context.statusCounts.value, null)
  const retry = vm.runInContext('loadTasks()', context)
  assert.equal(context.loadError.value, 'Failed')
  assert.equal(context.loading.value, true)
  requests[3].resolve({ results: [], count: 0 })
  await retry
  assert.equal(context.loadError.value, '')
  assert.equal(context.loading.value, false)
  assert.equal(context.statusCounts.value, null)
  const invalid = vm.runInContext('loadTasks()', context)
  requests[4].reject({
    response: {
      status: 400,
      data: { keyword: 'Invalid search: SEARCH_INTERNAL_PATH=/private/fixture' }
    }
  })
  await invalid
  assert.equal(context.loadError.value, 'Revise the search.')
})

test('changing the preferred timezone reloads page one without replacing selected dates', () => {
  let callback
  let reloads = 0
  const context = vm.createContext({
    watch: (_source, handler) => {
      callback = handler
    },
    preferencesStore: { currentTimezone: 'Asia/Shanghai' },
    currentPage: ref(3),
    filterStartDate: ref('2026-11-20'),
    filterEndDate: ref('2026-11-23'),
    loadTasks: () => reloads++
  })
  vm.runInContext(
    source.slice(
      source.indexOf('watch(\n  () => preferencesStore.currentTimezone'),
      source.indexOf('\nonMounted(')
    ),
    context
  )
  context.preferencesStore.currentTimezone = 'America/New_York'
  callback()
  assert.equal(context.currentPage.value, 1)
  assert.equal(context.filterStartDate.value, '2026-11-20')
  assert.equal(context.filterEndDate.value, '2026-11-23')
  assert.equal(reloads, 1)
})

test('task filter choices ignore stale responses and preserve choices on failure', async () => {
  const requests = []
  const errors = []
  const context = vm.createContext({
    optionsRequestId: 0,
    mounted: true,
    moduleOptions: ref([]),
    taskNameOptions: ref([]),
    userOptions: ref([]),
    taskManagementApi: {
      getFilterOptions: () =>
        new Promise((resolve, reject) => requests.push({ resolve, reject }))
    },
    showError: (message) => errors.push(message),
    t: () => 'Failed'
  })
  vm.runInContext(
    functionSource('fetchFilterOptions()', 'function refreshTasks()'),
    context
  )
  const older = vm.runInContext('fetchFilterOptions()', context)
  const newer = vm.runInContext('fetchFilterOptions()', context)
  const owners = [{ id: 17, label: 'tenant-owner' }]
  requests[1].resolve({ modules: ['new'], task_names: ['cleanup'], owners })
  await newer
  requests[0].resolve({ modules: ['old'], task_names: [], owners: [] })
  await older
  assert.deepEqual(context.moduleOptions.value, ['new'])
  const failed = vm.runInContext('fetchFilterOptions()', context)
  requests[2].reject(new Error('offline'))
  await failed
  assert.deepEqual(context.taskNameOptions.value, ['cleanup'])
  assert.deepEqual(context.userOptions.value, owners)
  assert.deepEqual(errors, ['Failed'])
  const legacyUnavailable = vm.runInContext('fetchFilterOptions()', context)
  requests[3].resolve({ modules: ['legacy'], task_names: [] })
  await legacyUnavailable
  assert.deepEqual(context.moduleOptions.value, ['legacy'])
  assert.deepEqual(context.userOptions.value, owners)
  const emptyHistory = vm.runInContext('fetchFilterOptions()', context)
  requests[4].resolve({ modules: [], task_names: [], owners: [] })
  await emptyHistory
  assert.deepEqual(context.userOptions.value, [])
})

for (const [label, respond] of [
  ['404', (request) => request.reject({ response: { status: 404 } })],
  [
    '200 with stale count',
    (request) => request.resolve({ results: [], count: 21 })
  ],
  ['unpaginated array', (request) => request.resolve([{ id: 1 }])]
]) {
  test(`expired task page (${label}) returns to page one with filters`, async () => {
    const requests = []
    const context = vm.createContext({
      listRequestId: 0,
      loading: ref(false),
      hasLoaded: ref(true),
      loadError: ref(''),
      tasks: ref([]),
      statusCounts: ref(null),
      currentPage: ref(2),
      pageSize: ref(20),
      totalCount: ref(20),
      totalPages: ref(2),
      filterStatus: ref('FAILURE'),
      filterModule: ref('module'),
      filterTaskName: ref('cleanup'),
      filterUserId: ref('7'),
      filterStartDate: ref('2026-11-20'),
      filterEndDate: ref('2026-11-23'),
      searchQuery: ref('needle'),
      preferencesStore: { currentTimezone: 'Asia/Shanghai' },
      taskManagementApi: {
        getExecutions: (params) =>
          new Promise((resolve, reject) =>
            requests.push({ params, resolve, reject })
          )
      },
      extractResponseData: (data) => data,
      extractErrorMessage: () => 'Failed',
      t: () => 'Failed'
    })
    vm.runInContext(
      functionSource('loadTasks()', 'async function refreshProcessingTasks()'),
      context
    )
    const pending = vm.runInContext('loadTasks()', context)
    respond(requests[0])
    await new Promise((resolve) => setImmediate(resolve))
    assert.equal(context.currentPage.value, 1)
    assert.equal(requests[1].params.page, 1)
    assert.equal(requests[1].params.task_name, 'cleanup')
    assert.equal(requests[1].params.created_by, '7')
    assert.equal(requests[1].params.keyword, 'needle')
    requests[1].reject({ response: { status: 404 } })
    await pending
    assert.equal(context.loadError.value, 'Failed')
    assert.equal(context.loading.value, false)
  })
}

test('a late expired-page response does not reset a newer filter', async () => {
  const requests = []
  const context = vm.createContext({
    listRequestId: 0,
    loading: ref(false),
    hasLoaded: ref(true),
    loadError: ref(''),
    tasks: ref([]),
    statusCounts: ref(null),
    currentPage: ref(3),
    pageSize: ref(20),
    totalCount: ref(0),
    totalPages: ref(1),
    filterStatus: ref(''),
    filterModule: ref(''),
    filterTaskName: ref(''),
    filterUserId: ref(''),
    filterStartDate: ref(''),
    filterEndDate: ref(''),
    searchQuery: ref('old'),
    preferencesStore: { currentTimezone: 'UTC' },
    taskManagementApi: {
      getExecutions: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    },
    extractResponseData: (data) => data,
    extractErrorMessage: () => 'Failed',
    t: () => 'Failed'
  })
  vm.runInContext(
    functionSource('loadTasks()', 'async function refreshProcessingTasks()'),
    context
  )
  const older = vm.runInContext('loadTasks()', context)
  context.currentPage.value = 2
  context.searchQuery.value = 'new'
  const newer = vm.runInContext('loadTasks()', context)
  requests[0].reject({ response: { status: 404 } })
  await older
  assert.equal(context.currentPage.value, 2)
  assert.equal(requests.length, 2)
  requests[1].resolve({ results: [{ id: 2 }], count: 40 })
  await newer
  assert.equal(context.tasks.value[0].id, 2)
})

test('polling reloads status totals before slow open detail enrichment on the All tab', async () => {
  let reloads = 0
  let resolveDetails
  const details = new Promise((resolve) => {
    resolveDetails = resolve
  })
  const context = vm.createContext({
    mounted: true,
    listRequestId: 1,
    loading: ref(false),
    loadError: ref(''),
    processingRefreshInFlight: ref(false),
    tasks: ref([{ id: 1, status: 'STARTED' }]),
    filterStatus: ref(''),
    showPreviewModal: ref(true),
    selectedTask: ref({ id: 1, status: 'STARTED', metadata: { marker: true } }),
    selectedTaskDetailsLoadedId: ref('1'),
    isProcessingStatus: (status) => status === 'STARTED',
    taskManagementApi: {
      getExecution: async () => ({ id: 1, status: 'SUCCESS' })
    },
    extractResponseData: (data) => data,
    loadTasks: async () => reloads++,
    loadSelectedTaskDetails: () => details
  })
  vm.runInContext(
    functionSource(
      'refreshProcessingTasks()',
      'function startProcessingRefresh()'
    ),
    context
  )
  const pending = vm.runInContext('refreshProcessingTasks()', context)
  try {
    await new Promise((resolve) => setImmediate(resolve))
    assert.equal(reloads, 1)
    assert.equal(context.selectedTask.value.status, 'SUCCESS')
    assert.equal(context.selectedTask.value.metadata.marker, true)
    assert.equal(context.tasks.value[0].status, 'STARTED')
  } finally {
    resolveDetails()
    await pending
  }
  assert.equal(context.processingRefreshInFlight.value, false)
})

test('a polled detail 404 reloads the list once while other failures leave it alone', async () => {
  let reloads = 0
  let status = 403
  const context = vm.createContext({
    mounted: true,
    listRequestId: 1,
    loading: ref(false),
    loadError: ref(''),
    processingRefreshInFlight: ref(false),
    tasks: ref([
      { id: 1, status: 'STARTED' },
      { id: 2, status: 'STARTED' }
    ]),
    filterStatus: ref('STARTED'),
    showPreviewModal: ref(false),
    selectedTask: ref(null),
    isProcessingStatus: () => true,
    taskManagementApi: {
      getExecution: async () => {
        throw status ? { response: { status } } : new Error('offline')
      }
    },
    extractResponseData: (data) => data,
    loadTasks: async () => reloads++
  })
  vm.runInContext(
    functionSource(
      'refreshProcessingTasks()',
      'function startProcessingRefresh()'
    ),
    context
  )
  await vm.runInContext('refreshProcessingTasks()', context)
  status = null
  await vm.runInContext('refreshProcessingTasks()', context)
  assert.equal(reloads, 0)
  status = 404
  await vm.runInContext('refreshProcessingTasks()', context)
  assert.equal(reloads, 1)
})

test('late polling results cannot overwrite a newer list', async () => {
  let resolveRequest
  const context = vm.createContext({
    mounted: true,
    listRequestId: 1,
    loading: ref(false),
    loadError: ref(''),
    processingRefreshInFlight: ref(false),
    tasks: ref([{ id: 1, status: 'STARTED' }]),
    showPreviewModal: ref(false),
    selectedTask: ref(null),
    isProcessingStatus: (status) => status === 'STARTED',
    taskManagementApi: {
      getExecution: () =>
        new Promise((resolve) => {
          resolveRequest = resolve
        })
    },
    extractResponseData: (data) => data
  })
  vm.runInContext(
    functionSource(
      'refreshProcessingTasks()',
      'function startProcessingRefresh()'
    ),
    context
  )
  const pending = vm.runInContext('refreshProcessingTasks()', context)
  context.listRequestId++
  context.tasks.value = [{ id: 1, status: 'SUCCESS' }]
  resolveRequest({ id: 1, status: 'STARTED' })
  await pending
  assert.equal(context.tasks.value[0].status, 'SUCCESS')
  assert.equal(context.processingRefreshInFlight.value, false)
})

test('task polling pauses while a filtered list is loading or has failed', async () => {
  let calls = 0
  const context = vm.createContext({
    mounted: true,
    listRequestId: 1,
    loading: ref(true),
    loadError: ref(''),
    processingRefreshInFlight: ref(false),
    tasks: ref([{ id: 1, status: 'STARTED' }]),
    isProcessingStatus: () => true,
    taskManagementApi: { getExecution: () => calls++ }
  })
  vm.runInContext(
    functionSource(
      'refreshProcessingTasks()',
      'function startProcessingRefresh()'
    ),
    context
  )
  await vm.runInContext('refreshProcessingTasks()', context)
  context.loading.value = false
  context.loadError.value = 'Failed'
  await vm.runInContext('refreshProcessingTasks()', context)
  assert.equal(calls, 0)
})

test('clearing task filters removes the date range along with other filters', () => {
  let reloads = 0
  let focused = false
  const context = vm.createContext({
    searchQuery: ref('term'),
    searchInputRef: ref({ focus: () => (focused = true) }),
    filterStatus: ref('FAILURE'),
    filterModule: ref('module'),
    filterTaskName: ref('cleanup'),
    filterUserId: ref('7'),
    filterStartDate: ref('2026-11-20'),
    filterEndDate: ref('2026-11-23'),
    onFilterChange: () => reloads++,
    nextTick: (callback) => callback()
  })
  vm.runInContext(
    source.slice(
      source.indexOf('function clearFilters()'),
      source.indexOf('\nfunction handlePageSizeChange()')
    ),
    context
  )
  vm.runInContext('clearFilters()', context)
  for (const key of [
    'searchQuery',
    'filterStatus',
    'filterModule',
    'filterTaskName',
    'filterUserId',
    'filterStartDate',
    'filterEndDate'
  ]) {
    assert.equal(context[key].value, '')
  }
  assert.equal(reloads, 1)
  assert.equal(focused, true)
})

function resizeTaskFilters(
  isCompact,
  focused,
  {
    withClear = true,
    withOptions = true,
    fromMobile = false,
    toMobile = false
  } = {}
) {
  const compactFilters = vueRef(isCompact)
  const mobileToolbar = vueRef(fromMobile)
  const secondaryFiltersOpen = vueRef(false)
  const ownerDocument = { body: {} }
  const element = (name) => ({
    focus() {
      ownerDocument.activeElement = this
    },
    matches: (selector) =>
      selector.split(', ').includes(name) ||
      (selector === '.task-list-clear-filters' && name.startsWith(selector))
  })
  const more = element('.task-list-more-filters')
  const compactClear = element('.task-list-clear-filters-compact')
  const wideClear = element('.task-list-clear-filters-wide')
  const mobileClear = element('.task-list-clear-filters-mobile')
  const extra = element('.task-list-extra-toggle')
  const search = element('search')
  const module = element('.task-list-secondary-selects button[role="combobox"]')
  const date = element('.task-list-dates input')
  const outside = element('outside')
  const controls = {
    more,
    compactClear,
    wideClear,
    mobileClear,
    extra,
    search,
    module,
    date,
    outside
  }
  const toolbar = {
    ownerDocument,
    contains: (node) =>
      node !== outside && Object.values(controls).includes(node),
    querySelector(selector) {
      if (selector === '.task-list-clear-filters') {
        if (!withClear) return null
        return compactFilters.value
          ? compactClear
          : mobileToolbar.value
            ? mobileClear
            : wideClear
      }
      if (selector === '.task-list-extra-toggle') {
        return mobileToolbar.value ? extra : null
      }
      if (selector.includes(':enabled')) {
        return withOptions ? module : date
      }
      return null
    }
  }
  const context = vm.createContext({
    compactFilters,
    mobileToolbar,
    secondaryFiltersOpen,
    filterToolbarRef: ref(toolbar),
    searchInputRef: ref(search),
    nextTick: vueNextTick,
    watch: vueWatch
  })
  const start = source.indexOf('\nwatch([compactFilters, mobileToolbar],')
  if (start >= 0) {
    const end = source.indexOf(
      '\nwatch(\n  () => preferencesStore.currentTimezone',
      start
    )
    vm.runInContext(source.slice(start, end), context)
  }
  ownerDocument.activeElement = controls[focused]
  // Represent the render phase when Vue removes the control focused at the old width.
  const stopRender = vueWatch(
    [compactFilters, mobileToolbar],
    ([isNarrow, isMobile]) => {
      const nextClear = isNarrow
        ? compactClear
        : isMobile
          ? mobileClear
          : wideClear
      const removed = [wideClear, mobileClear, compactClear].filter(
        (button) => button !== nextClear
      )
      if (!isNarrow) removed.push(more)
      if (isNarrow && !secondaryFiltersOpen.value) removed.push(module, date)
      if (removed.includes(ownerDocument.activeElement)) {
        ownerDocument.activeElement = ownerDocument.body
      }
    }
  )
  return {
    async resize(afterRender) {
      compactFilters.value = !compactFilters.value && !toMobile
      mobileToolbar.value = toMobile
      if (afterRender) vueNextTick(() => controls[afterRender].focus())
      await vueNextTick()
      await vueNextTick()
      stopRender()
      return ownerDocument.activeElement
    },
    controls
  }
}

test('entering compact width keeps the focused task filter visible', async () => {
  for (const filter of ['module', 'date']) {
    const resized = resizeTaskFilters(false, filter, { fromMobile: true })
    assert.equal(await resized.resize(), resized.controls[filter])
  }
})

test('leaving compact width takes focus from More Filters to the first available filter', async () => {
  const withModule = resizeTaskFilters(true, 'more')
  assert.equal(await withModule.resize(), withModule.controls.module)
  const withDate = resizeTaskFilters(true, 'more', { withOptions: false })
  assert.equal(await withDate.resize(), withDate.controls.date)
  const toMobile = resizeTaskFilters(true, 'more', { toMobile: true })
  assert.equal(await toMobile.resize(), toMobile.controls.extra)
})

test('replacing a focused Clear button transfers focus in either direction', async () => {
  const toWide = resizeTaskFilters(true, 'compactClear')
  assert.equal(await toWide.resize(), toWide.controls.wideClear)
  const toNarrow = resizeTaskFilters(false, 'wideClear')
  assert.equal(await toNarrow.resize(), toNarrow.controls.compactClear)
  const toMobile = resizeTaskFilters(true, 'compactClear', { toMobile: true })
  assert.equal(await toMobile.resize(), toMobile.controls.mobileClear)
  const fromMobile = resizeTaskFilters(false, 'mobileClear', {
    fromMobile: true
  })
  assert.equal(await fromMobile.resize(), fromMobile.controls.compactClear)
  const withoutClear = resizeTaskFilters(false, 'wideClear', {
    withClear: false
  })
  assert.equal(await withoutClear.resize(), withoutClear.controls.search)
})

test('resizing leaves the focused search or outside control alone', async () => {
  const inSearch = resizeTaskFilters(true, 'search')
  assert.equal(await inSearch.resize(), inSearch.controls.search)
  const movedOutside = resizeTaskFilters(true, 'more')
  assert.equal(
    await movedOutside.resize('outside'),
    movedOutside.controls.outside
  )
})

test('resizing the toolbar restores the same focused status without stealing focus', async () => {
  for (const initialMobile of [true, false]) {
    for (const moveOutside of [false, true]) {
      const mobileToolbar = vueRef(initialMobile)
      const ownerDocument = { body: {} }
      const outside = { focus: () => (ownerDocument.activeElement = outside) }
      const makeButtons = () => {
        const buttons = Array.from({ length: 5 }, () => ({
          matches: (selector) => selector === '.admin-status-tabs button',
          focus() {
            ownerDocument.activeElement = this
          }
        }))
        buttons.forEach(
          (button) => (button.parentElement = { children: buttons })
        )
        return buttons
      }
      let buttons = makeButtons()
      const toolbar = {
        ownerDocument,
        contains: (node) => buttons.includes(node),
        querySelectorAll: () => buttons
      }
      const context = vm.createContext({
        mobileToolbar,
        filterToolbarRef: ref(toolbar),
        nextTick: vueNextTick,
        watch: vueWatch
      })
      const start = source.indexOf('\nwatch(mobileToolbar,')
      const end = source.indexOf('\n// Read focus before Vue replaces', start)
      assert.ok(start >= 0 && end > start)
      vm.runInContext(source.slice(start, end), context)
      buttons[2].focus()
      const stop = vueWatch(mobileToolbar, () => {
        buttons = makeButtons()
        ownerDocument.activeElement = ownerDocument.body
      })
      mobileToolbar.value = !initialMobile
      if (moveOutside) vueNextTick(() => outside.focus())
      await vueNextTick()
      await vueNextTick()
      assert.equal(
        ownerDocument.activeElement,
        moveOutside ? outside : buttons[2]
      )
      stop()
    }
  }
})

test('the collapsed task filters summarize the effective values in each locale', async () => {
  const module = '同步-IntegrationDeHistorialDistribuido-EmbeddedWorkflow'
  const taskName = 'Sincronización-LongTaskName-重新计算资源索引'
  const owner = '用户-PlatformAccount-ConsolidaciónInternacional'
  const start = '2026-11-20'
  const end = '2026-11-23'
  const summarySource = source.slice(
    source.indexOf('const secondaryFilterSummary ='),
    source.indexOf('\nconst moduleOptions =')
  )

  for (const locale of ['zh-CN', 'en', 'es']) {
    const messages = JSON.parse(
      await readFile(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    const list = messages.taskManagement.list
    const context = vm.createContext({
      computed: (getter) => ({
        get value() {
          return getter()
        }
      }),
      t: (key) => key.split('.').reduce((dict, part) => dict[part], messages),
      filterModule: ref(''),
      filterTaskName: ref(''),
      filterUserId: ref(''),
      filterStartDate: ref(start),
      filterEndDate: ref(end),
      userOptions: ref([])
    })
    vm.runInContext(summarySource, context)
    const values = () =>
      Array.from(
        vm.runInContext('secondaryFilterSummary.value', context),
        ({ label, value }) => [label, value]
      )
    const needsFullRow = () =>
      vm.runInContext(
        'typeof summaryNeedsFullRow !== "undefined" && summaryNeedsFullRow.value',
        context
      )
    assert.deepEqual(values(), [[list.dateRange, `${start} – ${end}`]], locale)
    assert.equal(needsFullRow(), false, locale)

    context.filterModule.value = module
    context.filterTaskName.value = taskName
    context.filterUserId.value = '17'
    context.filterEndDate.value = ''
    assert.deepEqual(
      values(),
      [
        [list.module, module],
        [list.taskTypeFilter, taskName],
        [list.userFilter, '17'],
        [messages.lensRuns.startDate, start]
      ],
      locale
    )
    assert.equal(needsFullRow(), true, locale)

    context.userOptions.value = [{ id: 17, label: owner }]
    context.filterStartDate.value = ''
    context.filterEndDate.value = end
    assert.deepEqual(
      values().slice(2),
      [
        [list.userFilter, owner],
        [messages.lensRuns.endDate, end]
      ],
      locale
    )

    for (const key of [
      'filterModule',
      'filterTaskName',
      'filterUserId',
      'filterEndDate'
    ]) {
      context[key].value = ''
    }
    assert.deepEqual(values(), [], locale)
    context.filterTaskName.value = taskName
    assert.deepEqual(values(), [[list.taskTypeFilter, taskName]], locale)
    assert.equal(needsFullRow(), true, locale)
  }
})

test('opening tasks out of order shows only the latest selection', async () => {
  const requests = []
  const context = vm.createContext({
    mounted: true,
    previewRequestId: 0,
    BASIC_METADATA_FIELDS: '',
    selectedTaskDetailsLoading: ref(false),
    selectedTaskDetailsError: ref('stale error'),
    selectedTaskDetailsLoadedId: ref(null),
    selectedTask: ref(null),
    showPreviewModal: ref(false),
    taskManagementApi: {
      getExecution: (id) =>
        new Promise((resolve) => requests.push({ id, resolve }))
    },
    extractResponseData: (data) => data,
    showError: () => {},
    extractErrorMessage: () => '',
    t: () => ''
  })
  vm.runInContext(
    functionSource('handlePreview(task)', 'function closePreview()'),
    context
  )
  const older = vm.runInContext('handlePreview({id: 1})', context)
  const newer = vm.runInContext('handlePreview({id: 2})', context)
  requests[1].resolve({ id: 2 })
  await newer
  requests[0].resolve({ id: 1 })
  await older
  assert.equal(context.selectedTask.value.id, 2)
  assert.equal(context.showPreviewModal.value, true)
  assert.equal(context.selectedTaskDetailsError.value, '')
})
