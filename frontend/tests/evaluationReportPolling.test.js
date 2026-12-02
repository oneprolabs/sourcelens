import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

const source = await readFile(new URL('../src/admin/pages/lens/EvaluationReport.vue', import.meta.url), 'utf8')
const ref = (value) => ({ value })

function functionSource(name) {
  let start = source.indexOf(`function ${name}(`)
  if (source.slice(start - 6, start) === 'async ') start -= 6
  return source.slice(start, source.indexOf('\n}', start) + 2)
}

function createContext(fetchResults) {
  let callback
  const context = vm.createContext({
    runUuid: ref('run'), page: ref(1), pageSize: ref(20), verdictFilter: ref('all'), issueFilter: ref(''),
    results: ref([]), resultsTotal: ref(0), resultsLoading: ref(false), resultsLoadError: ref(false),
    resultsRequestVersion: 0, disposed: false, pollTimer: null, isActive: ref(true), pollIntervalSeconds: 4,
    listEvaluationResults: fetchResults, showError: () => {}, errorMessage: String,
    loadRun: async () => {}, loadReport: async () => {},
    window: { setTimeout: (fn) => { callback = fn; return 1 }, clearTimeout: () => {} }
  })
  for (const name of ['loadResults', 'stopPoll', 'schedulePoll']) {
    vm.runInContext(functionSource(name), context)
  }
  return { context, tick: () => callback() }
}

test('polling refreshes case results while the batch is running and once more on completion', async () => {
  let calls = 0
  const { context, tick } = createContext(async () => ({ results: [{ passed: ++calls > 1 ? true : false }], count: 1 }))
  vm.runInContext('schedulePoll()', context)
  await tick()
  assert.equal(context.results.value[0].passed, false)
  context.loadRun = async () => { context.isActive.value = false }
  await tick()
  assert.equal(context.results.value[0].passed, true)
  assert.equal(calls, 2)
})

test('older poll results cannot overwrite a newly selected filter', async () => {
  let resolveOld
  let requestCount = 0
  let selectedParams
  const { context } = createContext((uuid, params) => {
    requestCount++
    if (requestCount === 1) return new Promise((resolve) => { resolveOld = resolve })
    selectedParams = { ...params }
    return Promise.resolve({ results: [{ passed: false }], count: 1 })
  })
  const old = vm.runInContext('loadResults({ quiet: true })', context)
  context.issueFilter.value = 'timeout'
  context.verdictFilter.value = 'false'
  await vm.runInContext('loadResults()', context)
  resolveOld({ results: [{ passed: true }], count: 1 })
  await old
  assert.deepEqual(selectedParams, { page: 1, page_size: 20, passed: 'false', issue: 'timeout' })
  assert.equal(context.results.value[0].passed, false)
})

test('temporary polling failures preserve the displayed results', async () => {
  const { context } = createContext(async () => { throw new Error('offline') })
  context.results.value = [{ passed: false }]
  await vm.runInContext('loadResults({ quiet: true })', context)
  assert.equal(context.results.value[0].passed, false)
  assert.equal(context.resultsLoadError.value, false)
})

test('a foreground failure stays visible until an explicit retry recovers', async () => {
  let calls = 0
  let rejectInitial
  const { context } = createContext(async () => {
    calls += 1
    if (calls === 1) return new Promise((_, reject) => { rejectInitial = reject })
    return { results: [{ passed: false }], count: 1 }
  })
  const initial = vm.runInContext('loadResults()', context)
  await vm.runInContext('loadResults({ quiet: true })', context)
  rejectInitial(new Error('offline'))
  await initial
  await vm.runInContext('loadResults({ quiet: true })', context)
  assert.equal(calls, 1)
  assert.equal(context.resultsLoadError.value, true)
  await vm.runInContext('loadResults()', context)
  assert.equal(context.resultsLoadError.value, false)
  assert.equal(context.results.value[0].passed, false)
})

test('retry reports a no-op without discarding the current results filter', async () => {
  const { context } = createContext(async () => ({}))
  Object.assign(context, {
    canWriteEvaluations: ref(true),
    actionLoading: ref(false),
    retryableCases: ref(2),
    retryEvaluationRun: async () => ({ retried_cases: 0 }),
    showSuccess: () => assert.fail('No cases were requeued'),
    showInfo: (message) => {
      context.notice = message
    },
    showError: (message) => assert.fail(message),
    t: (key) => key,
    nextTick: async () => {},
    reload: async () => {
      context.refreshed = true
    }
  })
  context.issueFilter.value = 'timeout'
  context.page.value = 2
  vm.runInContext(functionSource('retryRun'), context)
  await vm.runInContext('retryRun()', context)
  assert.equal(context.notice, 'evaluation.report.noCasesRetried')
  assert.equal(context.refreshed, true)
  assert.equal(context.issueFilter.value, 'timeout')
  assert.equal(context.page.value, 2)
})
