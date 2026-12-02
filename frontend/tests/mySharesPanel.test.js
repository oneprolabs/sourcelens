import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileStyle, parse } from '@vue/compiler-sfc'
import * as vue from 'vue'
import { applyShareReviewBatch } from '../src/admin/pages/lens/shareReviewBatch.js'

async function panel(rows, remove = async () => {}) {
  const source = await readFile(
    new URL('../src/components/lens/MySharesPanel.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  let mounted
  const emitted = []
  const copied = []
  const opened = []
  const errors = []
  const user = vue.reactive({ userInfo: { id: 1, tenant: { uuid: 'tenant' } } })
  const context = vm.createContext({
    ...vue,
    useId: () => 'test-id',
    Ban: {},
    Copy: {},
    ExternalLink: {},
    document: { activeElement: null },
    window: { open: (...args) => opened.push(args) },
    defineEmits:
      () =>
      (...args) =>
        emitted.push(args),
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({
      showSuccess() {},
      showError: (value) => errors.push(value)
    }),
    useUserStore: () => user,
    applyShareReviewBatch,
    listMyShares: async () => {
      if (typeof rows === 'function') return rows()
      if (rows instanceof Error) throw rows
      return rows
    },
    updateMyShare: async (_, payload) => ({ title: payload.title }),
    deleteShare: remove,
    copyToClipboard: async (value) => {
      copied.push(value)
      return true
    },
    formatDate: () => '2026-11-21',
    qaShareUrl: (token) => `/lens/qa/${token}`,
    onMounted: (callback) => {
      mounted = callback
    },
    onBeforeUnmount() {}
  })
  vm.runInContext(script, context)
  await mounted()
  return {
    run: (code) => vm.runInContext(code, context),
    emitted,
    copied,
    opened,
    errors,
    user
  }
}

test('my shares loads all rows and filters by title, listing and status', async () => {
  const page = await panel([
    {
      uuid: '1',
      title: 'GitLab sync',
      assistant_name: 'Operations Assistant',
      status: 'published',
      is_listed: true
    },
    { uuid: '2', title: 'MCP failure', status: 'hidden', is_listed: false }
  ])
  assert.equal(page.run('shares.value.length'), 2)
  page.run("searchQuery.value = 'gitlab'")
  assert.equal(page.run('filteredShares.value.length'), 1)
  page.run("searchQuery.value = 'operations'")
  assert.equal(page.run('filteredShares.value[0].uuid'), '1')
  page.run("searchQuery.value = ''; listedFilter.value = 'unlisted'")
  assert.equal(page.run('filteredShares.value[0].uuid'), '2')
  page.run("filterTab.value = 'published'")
  assert.equal(page.run('filteredShares.value.length'), 0)
})

test('dark-theme share error styles remain scoped to their intended elements', async () => {
  const source = await readFile(
    new URL('../src/components/lens/MySharesPanel.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const { code, errors } = compileStyle({
    source: descriptor.styles[0].content,
    filename: 'MySharesPanel.vue',
    id: 'data-v-shares-test',
    scoped: true
  })
  assert.deepEqual(errors, [])
  for (const target of [
    'my-shares-empty-action',
    'my-shares-load-error-icon'
  ]) {
    assert.match(
      code,
      new RegExp(`:root\\[data-theme=['"]dark['"]\\] \\.${target}\\s*\\{`)
    )
  }
})

test('clearing share filters restores the complete list', async () => {
  const page = await panel([
    { uuid: '1', title: 'Guide', status: 'published', is_listed: true },
    { uuid: '2', title: 'Notes', status: 'hidden', is_listed: false }
  ])
  page.run(
    "filterTab.value = 'hidden'; listedFilter.value = 'listed'; searchQuery.value = 'missing'"
  )
  assert.equal(page.run('filteredShares.value.length'), 0)
  page.run('clearFilters()')
  assert.equal(page.run('filterTab.value'), 'all')
  assert.equal(page.run('listedFilter.value'), '')
  assert.equal(page.run('searchQuery.value'), '')
  assert.equal(page.run('filteredShares.value.length'), 2)
})

test('clearing share search preserves the other filters and restores focus', async () => {
  const view = await panel([
    {
      uuid: 'matching',
      title: 'Guide',
      status: 'published',
      access_policy: 'public',
      is_listed: true
    },
    {
      uuid: 'unlisted',
      title: 'Notes',
      status: 'published',
      access_policy: 'public',
      is_listed: false
    },
    {
      uuid: 'restricted',
      title: 'Internal',
      status: 'published',
      access_policy: 'login',
      is_listed: true
    },
    {
      uuid: 'hidden',
      title: 'Old guide',
      status: 'hidden',
      access_policy: 'public',
      is_listed: true
    }
  ])
  view.run(`
    filterTab.value = 'published'
    accessFilter.value = 'public'
    listedFilter.value = 'listed'
    searchQuery.value = 'missing'
    searchInput.value = { focused: false, focus() { this.focused = true } }
    page.value = 2
    selected.value = ['matching']
  `)
  assert.equal(view.run('filteredShares.value.length'), 0)
  view.run('clearSearch()')
  assert.deepEqual(
    Array.from(view.run('filteredShares.value.map(row => row.uuid)')),
    ['matching']
  )
  assert.equal(view.run('page.value'), 1)
  assert.equal(view.run('selected.value.length'), 0)
  assert.equal(view.run('searchInput.value.focused'), true)
})

test('my shares filters and exposes the server-provided access mode', async () => {
  const page = await panel([
    {
      uuid: '1',
      title: 'Public',
      status: 'published',
      access_policy: 'public'
    },
    { uuid: '2', title: 'Tenant', status: 'published', access_policy: 'login' },
    {
      uuid: '3',
      title: 'Unavailable',
      status: 'published',
      access_policy: null
    }
  ])
  assert.equal(page.run('accessMode(shares.value[0])'), 'public')
  assert.equal(page.run('accessMode(shares.value[1])'), 'login')
  assert.equal(page.run('accessMode(shares.value[2])'), '')
  page.run("accessFilter.value = 'login'")
  assert.deepEqual(
    Array.from(page.run('filteredShares.value.map(row => row.uuid)')),
    ['2']
  )
  assert.equal(page.run('accessModeLabel(shares.value[2])'), '')
  page.run('clearFilters()')
  assert.equal(page.run('accessFilter.value'), '')
  assert.equal(page.run('filteredShares.value.length'), 3)
})

test('shares with a deleted assistant cannot be opened but can be removed', async () => {
  const page = await panel([
    { uuid: '1', token: 'a', title: 'Available', status: 'published' },
    {
      uuid: '2',
      token: 'b',
      title: 'Deleted assistant',
      status: 'published',
      availability_status: 'assistant_deleted'
    }
  ])
  assert.equal(
    page.run("filterTabs.value.find(tab => tab.key === 'published').count"),
    1
  )
  assert.equal(
    page.run(
      "filterTabs.value.find(tab => tab.key === 'assistant_deleted').count"
    ),
    1
  )
  page.run("filterTab.value = 'assistant_deleted'")
  assert.equal(page.run('filteredShares.value[0].uuid'), '2')
  assert.equal(
    page.run('statusLabel(filteredShares.value[0])'),
    'lens.qa.statusAssistantDeleted'
  )
  assert.deepEqual(
    Array.from(
      page.run(
        'rowActions(filteredShares.value[0]).map(action => action.disabled)'
      )
    ),
    [true, true, false]
  )
  await page.run('copyLink(filteredShares.value[0])')
  page.run("handleRowAction('preview', filteredShares.value[0])")
  assert.equal(page.copied.length, 0)
  assert.equal(page.opened.length, 0)
  page.run("handleRowAction('unshare', filteredShares.value[0])")
  assert.equal(page.run('deleteTarget.value.uuid'), '2')
})

test('my shares paginates the filtered list in prototype-sized pages', async () => {
  const page = await panel(
    Array.from({ length: 21 }, (_, index) => ({
      uuid: String(index),
      title: `Share ${index}`,
      status: 'published',
      is_listed: false
    }))
  )
  assert.equal(page.run('visibleShares.value.length'), 20)
  assert.equal(page.run('totalPages.value'), 2)
  await page.run(`
    resultsScroll.value = { scrollTop: 650 }
    resultsHeading.value = { focused: false, focus() { this.focused = true } }
    togglePage()
    changePage(2)
  `)
  assert.equal(page.run('visibleShares.value[0].uuid'), '20')
  assert.equal(page.run('visibleShares.value.length'), 1)
  assert.equal(page.run('selected.value.length'), 0)
  assert.equal(page.run('resultsScroll.value.scrollTop'), 0)
  assert.equal(page.run('resultsHeading.value.focused'), true)
  page.run('requestRemove(visibleShares.value[0])')
  await page.run('confirmRemove()')
  await vue.nextTick()
  assert.equal(page.run('page.value'), 1)
  assert.equal(page.run('totalPages.value'), 1)
  page.run('setPageSize(10)')
  assert.equal(page.run('visibleShares.value.length'), 10)
  assert.equal(page.run('totalPages.value'), 2)
  page.run('setPageSize(20); page.value = 2')
  page.run("searchQuery.value = 'Share 0'")
  assert.equal(page.run('page.value'), 1)
  assert.equal(page.run('visibleShares.value.length'), 1)
})

test('bulk unshare selects only active shares on the page and retains failures', async () => {
  const removed = []
  const page = await panel(
    [
      { uuid: '1', title: 'First', status: 'published', run_uuid: 'r1' },
      { uuid: '2', title: 'Second', status: 'published', run_uuid: 'r2' },
      { uuid: '3', title: 'Hidden', status: 'hidden' }
    ],
    async (id) => {
      if (id === '2') throw new Error('network')
      removed.push(id)
    }
  )
  page.run('togglePage()')
  assert.deepEqual(Array.from(page.run('selected.value')), ['1', '2'])
  await page.run('runBulkAction()')
  assert.deepEqual(removed, ['1'])
  assert.deepEqual(Array.from(page.run('selected.value')), ['2'])
  assert.deepEqual(Array.from(page.run('shares.value.map(row => row.uuid)')), [
    '2',
    '3'
  ])
  assert.equal(page.emitted[0][0], 'share-removed')
  assert.equal(page.emitted[0][1].run_uuid, 'r1')
  assert.deepEqual(page.errors, ['lens.qa.batchPartialFailure'])
})

test('bulk unshare stops before the next request when the signed-in user changes', async () => {
  let finishFirst
  const calls = []
  const page = await panel(
    [
      { uuid: '1', title: 'First', status: 'published' },
      { uuid: '2', title: 'Second', status: 'published' }
    ],
    (id) => {
      calls.push(id)
      return new Promise((resolve) => {
        finishFirst = resolve
      })
    }
  )
  page.run('togglePage()')
  const pending = page.run('runBulkAction()')
  page.user.userInfo = { id: 2, tenant: { uuid: 'another' } }
  finishFirst()
  await pending
  assert.deepEqual(calls, ['1'])
})

test('changing a filter clears the selected shares and returns to page one', async () => {
  const rows = Array.from({ length: 11 }, (_, index) => ({
    uuid: String(index),
    title: `Share ${index}`,
    status: 'published'
  }))
  const page = await panel(rows)
  page.run('setPageSize(10); page.value = 2; togglePage()')
  assert.deepEqual(Array.from(page.run('selected.value')), ['10'])
  page.run("searchQuery.value = 'Share'")
  assert.equal(page.run('page.value'), 1)
  assert.deepEqual(Array.from(page.run('selected.value')), [])
})

test('my shares dates use relative labels for recent rows and dates for older rows', async () => {
  const page = await panel([])
  assert.equal(
    page.run(
      `formatShareDate(new Date(Date.now() - 2 * 3600000).toISOString())`
    ),
    'time.hoursAgo'
  )
  assert.equal(
    page.run(
      `formatShareDate(new Date(Date.now() - 8 * 86400000).toISOString())`
    ),
    '2026-11-21'
  )
  assert.equal(page.run(`formatShareDate('')`), '—')
})

test('empty state can return to the chat entry without inventing a share', async () => {
  const page = await panel([])
  page.run('goToChat()')
  assert.deepEqual(page.emitted, [['go-to-chat']])
})

test('a failed list request is reported separately from an empty list', async () => {
  const page = await panel(new Error('offline'))
  assert.equal(page.run('loadError.value'), true)
  assert.equal(page.run('loading.value'), false)
})

for (const moveFocus of [false, true]) {
  test(`share retry keeps the error in place and ${moveFocus ? 'respects moved focus' : 'focuses recovered results'}`, async () => {
    const initialFailure = Object.assign(new Error('unavailable'), {
      response: { status: 503 }
    })
    const page = await panel(initialFailure)
    page.run(`
      globalThis.retry = {}
      document.activeElement = retry
      resultsHeading.value = { focused: false, focus() { this.focused = true } }
      globalThis.calls = 0
      listMyShares = () => new Promise((resolve, reject) => {
        calls++
        globalThis.complete = resolve
        globalThis.fail = reject
      })
    `)
    const firstRetry = page.run('load({ retry: true, trigger: retry })')
    assert.equal(page.run('loadError.value'), true)
    assert.equal(page.run('errorStatus.value'), 503)
    assert.equal(page.run('loading.value'), true)
    page.run('load({ retry: true, trigger: retry })')
    assert.equal(page.run('calls'), 1)
    page.run('fail({ response: { status: 502 } })')
    await firstRetry
    assert.equal(page.run('loadError.value'), true)
    assert.equal(page.run('errorStatus.value'), 502)
    assert.equal(page.run('loading.value'), false)
    assert.equal(page.run('document.activeElement === retry'), true)

    const recovery = page.run('load({ retry: true, trigger: retry })')
    if (moveFocus) page.run('document.activeElement = {}')
    page.run("complete([{ uuid: '1', title: 'Recovered' }])")
    await recovery
    assert.equal(page.run('loadError.value'), false)
    assert.equal(page.run('errorStatus.value'), null)
    assert.equal(page.run('shares.value[0].title'), 'Recovered')
    assert.equal(page.run('resultsHeading.value.focused'), !moveFocus)
  })
}

test('a network failure does not invent an HTTP status', async () => {
  const page = await panel(new Error('network unavailable'))
  assert.equal(page.run('loadError.value'), true)
  assert.equal(page.run('errorStatus.value'), null)
})

test('a delayed failure cannot replace a newer successful share load', async () => {
  let failFirst
  const page = await panel(async () => [])
  page.run(
    'listMyShares = () => new Promise((resolve, reject) => { globalThis.failFirst = reject })'
  )
  const older = page.run('load()')
  failFirst = page.run('failFirst')
  page.run("listMyShares = async () => [{ uuid: '2', title: 'Newer' }]")
  await page.run('load()')
  failFirst({ response: { status: 503 } })
  await older
  assert.equal(page.run('loadError.value'), false)
  assert.equal(page.run('errorStatus.value'), null)
  assert.equal(page.run('shares.value[0].title'), 'Newer')
})

test('renaming and revoking a share notify the conversation after success', async () => {
  const page = await panel([
    { uuid: '1', run_uuid: 'run-1', title: 'Old', status: 'published' }
  ])
  page.run("openDetail(shares.value[0]); editTitle.value = 'New'")
  await page.run('saveTitle()')
  assert.equal(page.emitted[0][0], 'share-updated')
  assert.equal(page.emitted[0][1].title, 'New')
  assert.equal(page.emitted[0][1].run_uuid, 'run-1')
  page.run('requestRemove(current.value)')
  await page.run('confirmRemove()')
  assert.equal(page.emitted[1][0], 'share-removed')
  assert.equal(page.emitted[1][1].run_uuid, 'run-1')
  assert.equal(page.run('shares.value.length'), 0)
})

test('revoking a selected share sends one request and focuses the results after removal', async () => {
  let finishRemoval
  const removed = []
  const page = await panel(
    [
      { uuid: '1', title: 'First', status: 'published' },
      { uuid: '2', title: 'Second', status: 'published' }
    ],
    (uuid) => {
      removed.push(uuid)
      return new Promise((resolve) => {
        finishRemoval = resolve
      })
    }
  )
  page.run(`
    resultsHeading.value = { focused: false, focus() { this.focused = true } }
    selected.value = ['1', '2']
    openDetail(shares.value[0])
    requestRemove(current.value)
  `)
  const first = page.run('confirmRemove()')
  const duplicate = page.run('confirmRemove()')
  assert.deepEqual(removed, ['1'])
  finishRemoval()
  await Promise.all([first, duplicate])
  assert.deepEqual(Array.from(page.run('selected.value')), ['2'])
  assert.equal(page.run('drawerOpen.value'), false)
  assert.equal(page.run('resultsHeading.value.focused'), true)
})

test('only published shares can be copied', async () => {
  const page = await panel([
    { uuid: '1', token: 'active', title: 'Active', status: 'published' },
    { uuid: '2', token: 'hidden', title: 'Hidden', status: 'hidden' }
  ])
  page.run('openDetail(shares.value[0])')
  await page.run('copyLink()')
  page.run('openDetail(shares.value[1])')
  await page.run('copyLink()')
  assert.deepEqual(page.copied, ['/lens/qa/active'])
})

test('share row actions target the selected share and protect unavailable links', async () => {
  const page = await panel([
    { uuid: '1', token: 'active', title: 'Active', status: 'published' },
    { uuid: '2', token: 'hidden', title: 'Hidden', status: 'hidden' }
  ])
  page.run(
    "openDetail(shares.value[1]); handleRowAction('copy', shares.value[0])"
  )
  await vue.nextTick()
  assert.deepEqual(page.copied, ['/lens/qa/active'])
  page.run("handleRowAction('preview', shares.value[0])")
  assert.deepEqual(page.opened, [
    ['/lens/qa/active', '_blank', 'noopener,noreferrer']
  ])
  page.run("handleRowAction('unshare', shares.value[0])")
  assert.equal(page.run('deleteTarget.value.uuid'), '1')
  page.run(
    "deleteTarget.value = null; handleRowAction('unshare', shares.value[1])"
  )
  assert.equal(page.run('deleteTarget.value'), null)
  assert.equal(
    page.run('rowActions(shares.value[1]).every(action => action.disabled)'),
    true
  )
})

test('my shares API loads every server page', async () => {
  const source = await readFile(
    new URL('../src/api/lens.js', import.meta.url),
    'utf8'
  )
  const definition = source
    .match(/export async function listMyShares\(\) \{[\s\S]*?\n\}/)[0]
    .replace('export ', '')
  const { collectPaginatedResults } = await import('../src/api/pagination.js')
  const pages = []
  const context = vm.createContext({
    collectPaginatedResults,
    unwrapResponse: (response) => response.data,
    api: {
      get: async (_, { params }) => {
        pages.push(params.page)
        return {
          data: {
            results: [{ uuid: String(params.page) }],
            count: 2,
            next: params.page === 1 ? 'next' : null
          }
        }
      }
    }
  })
  vm.runInContext(definition, context)
  const results = await vm.runInContext('listMyShares()', context)
  assert.deepEqual(pages, [1, 2])
  assert.equal(results.length, 2)
})
