import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, nextTick, ref } from 'vue'
import { runRequestFailureMessage } from '../src/utils/runFailureMessages.js'

import {
  formatOperationMetric,
  hasOperationMetric,
  resolveFleetSummary
} from '../src/admin/utils/operationsSummary.js'

async function createPage(
  listLensNodePage,
  listGlobalSettings = async () => []
) {
  const source = await readFile(
    new URL('../src/pages/lens/LensNodes.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let unmount
  const context = vm.createContext({
    computed,
    nextTick,
    ref,
    setTimeout,
    clearTimeout,
    formatOperationMetric,
    hasOperationMetric,
    resolveFleetSummary,
    listLensNodePage,
    useI18n: () => ({ t: (key) => key }),
    useRouter: () => ({}),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    useShortDateTime: () => () => '',
    listGlobalSettings,
    normalizeList: (payload) => payload?.results || [],
    runRequestFailureMessage,
    EMPTY_VALUE: '—',
    onMounted() {},
    onUnmounted: (fn) => {
      unmount = fn
    }
  })
  vm.runInContext(script, context)
  context.unmount = () => unmount()
  return context
}

test('filters request the first page and ignore late responses', async () => {
  const requests = []
  const context = await createPage(
    (params) => new Promise((resolve) => requests.push({ params, resolve }))
  )
  vm.runInContext(
    "currentPage.value = 3; searchInput.value = ' Beta '; applySearch()",
    context
  )
  vm.runInContext("selectStatus('offline')", context)
  assert.equal(requests[0].params.page, 1)
  assert.equal(requests[1].params.search, 'Beta')
  assert.equal(requests[1].params.status, 'offline')
  requests[1].resolve({
    count: 1,
    results: [{ name: 'new', status: 'offline' }]
  })
  await new Promise(setImmediate)
  requests[0].resolve({
    count: 1,
    results: [{ name: 'old', status: 'online' }]
  })
  await new Promise(setImmediate)
  assert.equal(vm.runInContext('lensnodes.value[0].name', context), 'new')
  assert.equal(vm.runInContext('fleetSummaryData.value.offline', context), null)
})

test('unhealthy shortcut requests affected shared nodes and can be turned off', async () => {
  const requests = []
  const context = await createPage(async (params) => {
    requests.push(params)
    return {
      count: 1,
      results: [{ name: 'offline node' }],
      fleet_summary: {
        shared_unhealthy: 2,
        shared_unhealthy_tenants: 1,
        shared_unhealthy_assistants: 3
      }
    }
  })
  vm.runInContext(
    "currentPage.value = 3; visibilityFilter.value = 'private'; searchInput.value = 'other'; queueSearch(); toggleSharedUnhealthy()",
    context
  )
  await new Promise(setImmediate)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].page, 1)
  assert.equal(requests[0].search, undefined)
  assert.equal(requests[0].status, 'shared_unhealthy')
  assert.equal(requests[0].visibility, undefined)
  assert.equal(vm.runInContext('sharedUnhealthyCount.value', context), 2)
  assert.equal(vm.runInContext('sharedUnhealthyTenants.value', context), '1')
  assert.equal(vm.runInContext('sharedUnhealthyAssistants.value', context), '3')

  vm.runInContext(
    "searchInput.value = 'still applied'; toggleSharedUnhealthy()",
    context
  )
  await new Promise(setImmediate)
  assert.equal(requests[1].search, 'still applied')
  assert.equal(requests[1].status, undefined)
})

test('visibility filter is sent with other filters and reset clears it', async () => {
  const requests = []
  const context = await createPage(async (params) => {
    requests.push(params)
    return { count: 0, results: [] }
  })
  vm.runInContext(
    "currentPage.value = 3; searchInput.value = ' node '; statusFilter.value = 'online'; visibilityFilter.value = 'partial'; applySearch()",
    context
  )
  await new Promise(setImmediate)
  assert.equal(requests[0].page, 1)
  assert.equal(requests[0].search, 'node')
  assert.equal(requests[0].status, 'online')
  assert.equal(requests[0].visibility, 'partial')
  vm.runInContext('resetFilters()', context)
  await new Promise(setImmediate)
  assert.equal(requests[1].visibility, undefined)
})

test('failed loads do not present old data as an empty successful result', async () => {
  const context = await createPage(async () => {
    throw new Error('offline')
  })
  await vm.runInContext('load()', context)
  assert.equal(vm.runInContext('loadError.value', context), true)
  assert.equal(vm.runInContext('totalFleetNodes.value', context), null)
})

test('an invalid later page returns to the first page with its filters intact', async () => {
  const requests = []
  const context = await createPage(async (params) => {
    requests.push(params)
    if (params.page === 2) throw { response: { status: 404 } }
    return { count: 1, results: [{ name: 'remaining node' }] }
  })
  await vm.runInContext(
    "currentPage.value = 2; search.value = 'node'; statusFilter.value = 'online'; load()",
    context
  )
  assert.deepEqual(
    requests.map((request) => request.page),
    [2, 1]
  )
  assert.equal(requests[1].search, 'node')
  assert.equal(requests[1].status, 'online')
  assert.equal(vm.runInContext('currentPage.value', context), 1)
  assert.equal(
    vm.runInContext('lensnodes.value[0].name', context),
    'remaining node'
  )
  assert.equal(vm.runInContext('loadError.value', context), false)
})

test('first page or settings 404 remains an error rather than retrying', async () => {
  for (const failingSettings of [false, true]) {
    const requests = []
    const notFound = { response: { status: 404 } }
    const context = await createPage(
      async (params) => {
        requests.push(params)
        if (!failingSettings) throw notFound
        return { count: 25, results: [] }
      },
      async () => {
        if (failingSettings) throw notFound
        return []
      }
    )
    const page = failingSettings ? 2 : 1
    await vm.runInContext(`currentPage.value = ${page}; load()`, context)
    assert.equal(requests.length, 1)
    assert.equal(vm.runInContext('currentPage.value', context), page)
    assert.equal(vm.runInContext('loadError.value', context), true)
  }
})

test('a late invalid-page error cannot reset a newer filter request', async () => {
  let rejectOld
  const requests = []
  const context = await createPage((params) => {
    requests.push(params)
    if (params.page === 2)
      return new Promise((_, reject) => (rejectOld = reject))
    return Promise.resolve({ count: 1, results: [{ name: 'filtered node' }] })
  })
  const previous = vm.runInContext('currentPage.value = 2; load()', context)
  vm.runInContext("searchInput.value = 'filtered'; applySearch()", context)
  await new Promise(setImmediate)
  rejectOld({ response: { status: 404 } })
  await previous
  assert.equal(requests.length, 2)
  assert.equal(vm.runInContext('currentPage.value', context), 1)
  assert.equal(
    vm.runInContext('lensnodes.value[0].name', context),
    'filtered node'
  )
  assert.equal(vm.runInContext('loadError.value', context), false)
})

test('visibility action opens the selected node at its visibility tab', async () => {
  const context = await createPage(async () => ({ count: 0, results: [] }))
  await vm.runInContext(
    "handleRowAction({ uuid: 'node-a', enrollment_status: 'approved', visibility: { kind: 'shared' } }, 'visibility')",
    context
  )
  assert.equal(vm.runInContext('detailNode.value.uuid', context), 'node-a')
  assert.equal(vm.runInContext('showDetailDrawer.value', context), true)
  assert.equal(vm.runInContext('detailInitialTab.value', context), 'visibility')
  vm.runInContext('closeDetail(); openDetail({ uuid: "node-a" })', context)
  assert.equal(vm.runInContext('detailInitialTab.value', context), 'overview')
})

test('a policy save refreshes the list even after its drawer closes', async () => {
  let resolveSave
  let listCalls = 0
  const context = await createPage(async () => {
    listCalls += 1
    return { count: 0, results: [] }
  })
  context.pendingSave = new Promise((resolve) => (resolveSave = resolve))
  vm.runInContext(
    "detailNode.value = { uuid: 'first' }; trackPolicySave(pendingSave); closeDetail()",
    context
  )
  assert.equal(listCalls, 0)
  resolveSave({ version: 1 })
  await new Promise(setImmediate)
  assert.equal(listCalls, 1)
})

test('failed saves and saves completed after leaving the page do not refresh', async () => {
  let rejectSave
  let resolveSave
  let listCalls = 0
  const context = await createPage(async () => {
    listCalls += 1
    return { count: 0, results: [] }
  })
  context.failedSave = new Promise((_, reject) => (rejectSave = reject))
  vm.runInContext('trackPolicySave(failedSave)', context)
  rejectSave(new Error('save failed'))
  await new Promise(setImmediate)
  assert.equal(listCalls, 0)

  context.pendingSave = new Promise((resolve) => (resolveSave = resolve))
  vm.runInContext('trackPolicySave(pendingSave)', context)
  context.unmount()
  resolveSave({ version: 1 })
  await new Promise(setImmediate)
  assert.equal(listCalls, 0)
})

test('a completed save refreshes only the matching open detail', async () => {
  let resolveSave
  const context = await createPage(async () => ({ count: 0, results: [] }))
  context.pendingSave = new Promise((resolve) => (resolveSave = resolve))
  vm.runInContext(
    "detailNode.value = { uuid: 'first' }; trackPolicySave(pendingSave); closeDetail(); detailNode.value = { uuid: 'second' }",
    context
  )
  resolveSave({ version: 1 })
  await new Promise(setImmediate)
  assert.equal(vm.runInContext('policyRefreshVersion.value', context), 0)

  context.nextSave = Promise.resolve({ version: 2 })
  vm.runInContext('trackPolicySave(nextSave)', context)
  await new Promise(setImmediate)
  assert.equal(vm.runInContext('policyRefreshVersion.value', context), 1)
})

test('status changes apply pending search and clearing search preserves status', async () => {
  const requests = []
  const context = await createPage(async (params) => {
    requests.push(params)
    return { count: 0, results: [] }
  })
  vm.runInContext("searchInput.value = '  node-a  '; queueSearch()", context)
  vm.runInContext("selectStatus('offline')", context)
  await new Promise(setImmediate)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].search, 'node-a')
  assert.equal(requests[0].status, 'offline')
  vm.runInContext('clearSearch()', context)
  await new Promise(setImmediate)
  assert.equal(requests[1].search, undefined)
  assert.equal(requests[1].status, 'offline')
  vm.runInContext('resetFilters()', context)
  await new Promise(setImmediate)
  assert.equal(requests[2].search, undefined)
  assert.equal(requests[2].status, undefined)
})

test('clearing a node search returns focus to its input', async () => {
  const context = await createPage(async () => ({ count: 0, results: [] }))
  context.searchFieldStub = {
    focused: false,
    focus() {
      this.focused = true
    }
  }
  vm.runInContext(
    "searchField.value = searchFieldStub; searchInput.value = 'node'; clearSearch()",
    context
  )
  assert.equal(context.searchFieldStub.focused, true)
})
