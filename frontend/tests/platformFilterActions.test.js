import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'
import { renderToString } from '@vue/server-renderer'

function nodes(node) {
  if (!node || typeof node !== 'object') return []
  return [
    node,
    ...(Array.isArray(node.children) ? node.children.flatMap(nodes) : [])
  ]
}

for (const [file, fetchName] of [
  ['PlatformAudit', 'getPlatformAudit'],
  ['PlatformMembers', 'getPlatformMembers'],
  ['PlatformApiKeys', 'getPlatformApiKeys']
]) {
  test(`${file} debounces search and cancels a pending search on reset or unmount`, async () => {
    const source = await readFile(
      new URL(`../src/admin/pages/Platform/${file}.vue`, import.meta.url),
      'utf8'
    )
    const script = source
      .split('<script setup>')[1]
      .split('</script>')[0]
      .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
    const timers = new Map()
    const requests = []
    let id = 0
    let unmount
    const route = vue.reactive({ query: {} })
    const context = vm.createContext({
      computed: vue.computed,
      nextTick: vue.nextTick,
      ref: vue.ref,
      watch: vue.watch,
      useRoute: () => route,
      useRouter: () => ({
        async replace({ query }) {
          route.query = query
          await vue.nextTick()
        }
      }),
      useI18n: () => ({ t: (key) => key }),
      useToast: () => ({ showSuccess() {}, showError() {} }),
      useEnterTenant: () => ({}),
      onMounted() {},
      onBeforeUnmount: (callback) => {
        unmount = callback
      },
      setTimeout: (callback) => {
        timers.set(++id, callback)
        return id
      },
      clearTimeout: (timer) => timers.delete(timer),
      [fetchName]: async (params) => {
        requests.push(params)
        return { results: [], count: 0 }
      }
    })
    vm.runInContext(script, context)
    vm.runInContext(
      "currentPage.value = 3; searchInput.value = 'one'; queueSearch(); searchInput.value = ' two '; queueSearch()",
      context
    )
    assert.equal(timers.size, 1)
    const callback = [...timers.values()][0]
    timers.clear()
    callback()
    assert.equal(requests.length, 1)
    assert.equal(requests[0].page, 1)
    assert.equal(requests[0].search, 'two')

    vm.runInContext("tenantFilter.value = 'tenant'", context)
    await vue.nextTick()
    requests.length = 0
    vm.runInContext(
      "searchInput.value = 'later'; queueSearch(); clearSearch()",
      context
    )
    assert.equal(timers.size, 0)
    assert.equal(requests[0].search, undefined)
    assert.equal(requests[0].tenant, 'tenant')

    await vm.runInContext(
      "searchInput.value = 'later'; queueSearch(); resetFilters()",
      context
    )
    assert.equal(timers.size, 0)
    assert.equal(requests.length, 2)
    assert.equal(requests[1].search, undefined)
    assert.equal(requests[1].tenant, undefined)
    vm.runInContext("searchInput.value = 'leave'; queueSearch()", context)
    unmount()
    assert.equal(timers.size, 0)
  })
}

for (const [file, filters] of [
  [
    'PlatformAudit',
    [
      ['management.auditType', 'actionFilter'],
      ['management.platformTenant', 'tenantFilter'],
      ['management.auditResult', 'resultFilter']
    ]
  ],
  [
    'PlatformMembers',
    [
      ['management.memberTenant', 'tenantFilter'],
      ['management.memberRoleColumn', 'roleFilter']
    ]
  ],
  ['PlatformApiKeys', [['management.memberTenant', 'tenantFilter']]]
]) {
  test(`${file} applies each selected filter immediately`, async () => {
    const source = await readFile(
      new URL(`../src/admin/pages/Platform/${file}.vue`, import.meta.url),
      'utf8'
    )
    const marker = source.indexOf('class="admin-list-toolbar')
    const start = source.lastIndexOf('<form', marker)
    const end = source.indexOf('</form>', marker) + '</form>'.length
    const render = vue.compile(source.slice(start, end))
    const applied = []
    let cleared = 0
    const state = vue.reactive({
      t: (key) => key,
      actionFilter: '',
      tenantFilter: '',
      creatorFilter: '',
      roleFilter: '',
      resultFilter: '',
      statusFilter: '',
      searchInput: '',
      search: '',
      loading: false,
      hasLoaded: true,
      error: '',
      hasLoaded: true,
      totalCount: 1,
      rows: [{}],
      allSelected: false,
      selectedKeys: [],
      mutating: false,
      bulkAction: '',
      segments: [],
      tenants: [],
      hasFilters: false,
      applyFilters() {
        applied.push({ ...state })
      },
      queueSearch() {},
      clearSearch() {},
      resetFilters() {
        cleared++
      },
      selectPage() {},
      selectStatus() {}
    })
    let tree
    const select = { render: () => null }
    const button = { render: () => null }
    const createApp = () => {
      const app = vue.createSSRApp({
        setup: () => () => {
          tree = render(state, [])
          return tree
        }
      })
      app.component('BaseSelect', select)
      app.component('BaseButton', button)
      app.component('AdminNavIcon', { render: () => null })
      app.component('Search', { render: () => null })
      app.component('FilterX', { render: () => null })
      app.component('Plus', { render: () => null })
      app.component('X', { render: () => null })
      return app
    }
    await renderToString(createApp())

    assert.equal(nodes(tree).filter((node) => node.type === button).length, 0)
    state.searchInput = 'search text'
    await renderToString(createApp())
    const input = nodes(tree).find(
      (node) => node.type === 'input' && node.props.type === 'search'
    )
    let prevented = false
    input.props.onKeydown({
      key: 'Enter',
      preventDefault: () => {
        prevented = true
      }
    })
    assert.equal(prevented, true)
    assert.equal(applied.length, 1)
    const clear = nodes(tree).find((node) => node.type === button)
    assert.equal(clear.props.variant, 'ghost')
    clear.props.onClick()
    assert.equal(cleared, 1)
    applied.length = 0
    if (file === 'PlatformApiKeys') {
      vue.watch(() => state.tenantFilter, state.applyFilters, { flush: 'sync' })
    }

    for (const [label, key] of filters) {
      const control = nodes(tree).find(
        (node) => node.type === select && node.props['aria-label'] === label
      )
      assert.ok(control, `missing ${label}`)
      const handlers = control.props['onUpdate:modelValue']
      for (const handler of Array.isArray(handlers) ? handlers : [handlers]) {
        handler('selected')
      }
      assert.equal(state[key], 'selected')
      assert.equal(applied.at(-1)[key], 'selected')
    }
    assert.equal(applied.length, filters.length)
  })
}

for (const [file, searchKey, endMarker] of [
  [
    'PlatformTenants',
    'searchInput',
    '\n\n        <div\n          v-if="!loading'
  ],
  [
    'PlatformTenantStats',
    'search',
    '\n            <div class="tenant-stats-table-wrap">'
  ]
]) {
  test(`${file} renders separate keyword and all-filter clear controls`, async () => {
    const source = await readFile(
      new URL(`../src/admin/pages/Platform/${file}.vue`, import.meta.url),
      'utf8'
    )
    const marker = source.indexOf('class="admin-list-toolbar')
    const start = source.lastIndexOf('<div', marker)
    const end = source.indexOf(endMarker, marker)
    const render = vue.compile(source.slice(start, end))
    let tree
    const button = { render: () => null }
    const state = vue.reactive({
      t: (key) => key,
      tenants: [{}],
      rows: [{}],
      statusTabs: [],
      segments: [],
      statusFilter: 'active',
      loading: false,
      error: '',
      hasFilters: true,
      [searchKey]: 'query',
      page: 2,
      onSearchInput() {},
      clearSearch() {
        state[searchKey] = ''
        state.page = 1
      },
      clearFilters() {
        state.clearSearch()
        state.statusFilter = ''
        state.hasFilters = false
      }
    })
    const createApp = () => {
      const app = vue.createSSRApp({
        setup: () => () => {
          tree = render(state, [])
          return tree
        }
      })
      app.component('BaseButton', button)
      app.component('Search', { render: () => null })
      app.component('X', { render: () => null })
      return app
    }
    await renderToString(createApp())
    const keywordClear = nodes(tree).find(
      (node) =>
        node.type === 'button' &&
        node.props?.['aria-label'] === 'lensAdmin.datasourceSearch.clear'
    )
    assert.ok(keywordClear)
    keywordClear.props.onClick()
    assert.equal(state[searchKey], '')
    assert.equal(state.statusFilter, 'active')
    assert.equal(state.page, 1)
    await renderToString(createApp())
    assert.equal(
      nodes(tree).some(
        (node) =>
          node.type === 'button' &&
          node.props?.['aria-label'] === 'lensAdmin.datasourceSearch.clear'
      ),
      false
    )
    const allClear = nodes(tree).find((node) => node.type === button)
    assert.ok(allClear)
    allClear.props.onClick()
    assert.equal(state.statusFilter, '')
  })
}
