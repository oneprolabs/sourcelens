import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compile, computed, createSSRApp, nextTick, ref } from 'vue'
import { renderToString } from '@vue/server-renderer'

test('changing page size reloads the first page with the selected size', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformMembers.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let requested
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useRouter: () => ({}),
    useEnterTenant: () => ({}),
    onMounted() {},
    onBeforeUnmount() {},
    clearTimeout,
    setTimeout,
    getPlatformMembers: async (params) => {
      requested = params
      return { results: [], count: 0 }
    }
  })
  vm.runInContext(script, context)
  vm.runInContext(
    'currentPage.value = 3; pageSize.value = 10; handlePageSizeChange()',
    context
  )
  assert.equal(requested.page, 1)
  assert.equal(requested.page_size, 10)
})

test('older member requests cannot replace a newer filter result or error state', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformMembers.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const pending = []
  let unmount
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useRouter: () => ({}),
    useEnterTenant: () => ({}),
    onMounted() {},
    onBeforeUnmount: (callback) => {
      unmount = callback
    },
    clearTimeout,
    setTimeout,
    getPlatformMembers: () =>
      new Promise((resolve, reject) => pending.push({ resolve, reject }))
  })
  vm.runInContext(script, context)
  const first = vm.runInContext('fetchMembers()', context)
  const second = vm.runInContext('fetchMembers()', context)
  pending[1].resolve({ results: [{ id: 2 }], count: 1, counts: { active: 1 } })
  await second
  pending[0].reject(new Error('late error'))
  await first
  assert.equal(vm.runInContext('rows.value[0].id', context), 2)
  assert.equal(vm.runInContext('error.value', context), '')
  assert.equal(vm.runInContext('loading.value', context), false)

  const third = vm.runInContext('fetchMembers()', context)
  unmount()
  pending[2].resolve({ results: [{ id: 3 }], count: 1 })
  await third
  assert.equal(vm.runInContext('rows.value[0].id', context), 2)
})

test('member retry deduplicates requests and returns focus after recovery', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformMembers.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const pending = []
  const entered = []
  const retryButton = {}
  const document = { activeElement: retryButton, body: {} }
  const searchField = { focus: () => (document.activeElement = searchField) }
  const context = vm.createContext({
    computed,
    nextTick,
    ref,
    document,
    retryButton,
    searchFieldStub: searchField,
    useI18n: () => ({ t: (key) => key }),
    useRouter: () => ({}),
    useEnterTenant: () => ({ enterTenant: (id) => entered.push(id) }),
    onMounted() {},
    onBeforeUnmount() {},
    getPlatformMembers: (params) =>
      new Promise((resolve, reject) =>
        pending.push({ params, resolve, reject })
      )
  })
  vm.runInContext(script, context)
  vm.runInContext(
    "hasLoaded.value = true; rows.value = [{ id: 1 }]; search.value = 'query'",
    context
  )
  const first = vm.runInContext('fetchMembers()', context)
  vm.runInContext("enterCurrentTenant('tenant')", context)
  pending[0].reject(new Error('unavailable'))
  await first
  vm.runInContext("enterCurrentTenant('tenant')", context)
  assert.deepEqual(entered, [])
  assert.equal(
    vm.runInContext('error.value', context),
    'management.platformMembersLoadFailed'
  )
  vm.runInContext('searchField.value = searchFieldStub', context)
  const retry = vm.runInContext('fetchMembers(retryButton)', context)
  const duplicate = vm.runInContext('fetchMembers(retryButton)', context)
  assert.equal(pending.length, 2)
  await duplicate
  assert.equal(pending[1].params.search, 'query')
  assert.equal(
    vm.runInContext('error.value', context),
    'management.platformMembersLoadFailed'
  )
  pending[1].resolve({ results: [{ id: 2 }], count: 1 })
  await retry
  await nextTick()
  assert.equal(vm.runInContext('rows.value[0].id', context), 2)
  assert.equal(vm.runInContext('error.value', context), '')
  assert.equal(document.activeElement, searchField)
  vm.runInContext("enterCurrentTenant('tenant')", context)
  assert.deepEqual(entered, ['tenant'])
})

test('heading keeps the global member count when filters return no rows', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformMembers.vue', import.meta.url),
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
    useRouter: () => ({}),
    useEnterTenant: () => ({}),
    onMounted() {},
    onBeforeUnmount() {},
    clearTimeout,
    setTimeout,
    getPlatformMembers: async () => ({
      results: [],
      count: 0,
      counts: { active: 2, invited: 1, disabled: 1 }
    })
  })
  vm.runInContext(script, context)
  await vm.runInContext('fetchMembers()', context)
  const state = vm.runInContext(
    '({ counts: counts.value, totalCount: totalCount.value, loading: loading.value, error: error.value })',
    context
  )
  const heading = source.slice(
    source.indexOf('<h1'),
    source.indexOf('</h1>') + 5
  )
  const render = compile(heading)
  const html = await renderToString(
    createSSRApp({ render: () => render({ ...state, t: (key) => key }, []) })
  )

  assert.equal(state.totalCount, 0)
  assert.match(html, /admin-heading-count[^>]*>4</)
})
