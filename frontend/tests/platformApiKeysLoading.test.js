import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

async function loadKeysPage(overrides, router) {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformApiKeys.vue', import.meta.url),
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
    watch,
    clearTimeout,
    useRoute: () =>
      reactive({
        get query() {
          return router.currentRoute.value.query
        }
      }),
    useRouter: () => router,
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({}),
    onMounted() {},
    onBeforeUnmount() {},
    ...overrides
  })
  vm.runInContext(script, context)
  return (code) => vm.runInContext(code, context)
}

test('platform key failure hides stale operations and retry preserves exact route scope', async () => {
  const requests = []
  let actions = 0
  const route = { query: { tenant: 't1', created_by: 'Exact-username' } }
  const run = await loadKeysPage({
    useRoute: () => route,
    getPlatformApiKeys: (params) =>
      new Promise((resolve, reject) =>
        requests.push({ params, resolve, reject })
      ),
    platformApiKeyAction: () => actions++,
    window: { confirm: () => true }
  })
  run(
    "rows.value = [{ uuid: 'old', name: 'Old' }]; selectedKeys.value = ['old']; search.value = 'filtered'"
  )
  const failure = run('fetchKeys()')
  assert.equal(run('selectedKeys.value.length'), 0)
  assert.equal(requests[0].params.tenant, 't1')
  assert.equal(requests[0].params.created_by, 'Exact-username')
  requests[0].reject(new Error('unavailable'))
  await failure
  assert.equal(run('error.value'), 'management.apiKeyLoadFailed')
  run("selectedKeys.value = ['old']; openBulk('revoke')")
  await run("forceAction(rows.value[0], 'revoke')")
  assert.equal(run('bulkAction.value'), '')
  assert.equal(actions, 0)

  const older = run('fetchKeys()')
  const retry = run('fetchKeys()')
  assert.equal(requests[2].params.search, 'filtered')
  assert.equal(requests[2].params.tenant, 't1')
  assert.equal(requests[2].params.created_by, 'Exact-username')
  assert.equal(run('error.value'), 'management.apiKeyLoadFailed')
  requests[2].resolve({ results: [{ uuid: 'fresh' }], count: 1 })
  await retry
  requests[1].reject(new Error('late failure'))
  await older
  assert.equal(run('error.value'), '')
  assert.equal(run('rows.value[0].uuid'), 'fresh')
  assert.equal(run('loading.value'), false)
})

test('clearing creator preserves tenant and status; clearing all removes scope from the URL', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/keys', component: {} }]
  })
  await router.push('/keys?tenant=t1&created_by=alice&other=keep')
  const requests = []
  let focused = false
  const run = await loadKeysPage(
    {
      focusSearch: () => {
        focused = true
      },
      getPlatformApiKeys: async (params) => {
        requests.push({ ...params })
      }
    },
    router
  )
  run(
    "searchField.value = { focus: focusSearch }; statusFilter.value = 'disabled'; currentPage.value = 4"
  )
  await run('clearCreator()')
  assert.deepEqual(router.currentRoute.value.query, {
    tenant: 't1',
    other: 'keep'
  })
  assert.deepEqual(requests, [
    { tenant: 't1', status: 'disabled', page: 1, page_size: 20 }
  ])
  assert.equal(focused, true)
  await run('resetFilters()')
  assert.deepEqual(router.currentRoute.value.query, { other: 'keep' })
  assert.deepEqual(requests[1], { page: 1, page_size: 20 })
})
