import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileScript, compileStyle, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import * as vue from 'vue'

async function panel({ list, remove = async () => {} }) {
  const source = await readFile(
    new URL('../src/components/lens/SessionHistoryPanel.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const events = []
  const errors = []
  const props = vue.reactive({
    assistantSlug: 'assistant',
    assistantName: 'Assistant',
    shareRevision: 0
  })
  const context = vm.createContext({
    ...vue,
    defineProps: () => props,
    defineEmits:
      () =>
      (...args) =>
        events.push(args),
    useI18n: () => ({ t: (key) => key, locale: vue.ref('en') }),
    useToast: () => ({ showError: (message) => errors.push(message) }),
    listSessionHistory: list,
    deleteSession: remove,
    MessageSquare: 'message',
    Share2: 'share',
    Trash2: 'trash',
    useId: () => 'test-id',
    onMounted() {},
    onBeforeUnmount() {},
    setTimeout,
    clearTimeout
  })
  vm.runInContext(script, context)
  return {
    run: (code) => vm.runInContext(code, context),
    props,
    events,
    errors
  }
}

test('history requests the selected page and real status and time filters', async () => {
  const calls = []
  const page = await panel({
    list: async (slug, options) => {
      calls.push({ slug, options })
      return { count: 1, results: [{ uuid: 'one' }] }
    }
  })
  page.run(
    "page.value = 2; statusFilter.value = 'failed'; timeRange.value = 'older'; search.value = 'needle'"
  )
  await page.run('load()')
  assert.equal(calls.at(-1).slug, 'assistant')
  assert.equal(calls.at(-1).options.failed, true)
  assert.equal(calls.at(-1).options.search, 'needle')
  assert.ok(calls.at(-1).options.updatedBefore)
})

test('clearing history search preserves filters; clearing all resets them in one request', async () => {
  const calls = []
  const view = await panel({
    list: async (_, options) => {
      calls.push(options)
      return { count: 1, results: [{ uuid: 'one' }] }
    }
  })
  view.run(`
    statusFilter.value = 'failed'
    timeRange.value = 'older'
    search.value = 'before'
    searchInput.value = {
      focused: false,
      focus() { this.focused = true },
      matches() { return this.focused }
    }
  `)
  await vue.nextTick()
  calls.length = 0

  view.run("page.value = 3; search.value = 'pending'")
  await vue.nextTick()
  view.run('clearSearch()')
  await vue.nextTick()
  assert.equal(calls.length, 1)
  assert.equal(calls[0].page, 1)
  assert.equal(calls[0].search, '')
  assert.equal(calls[0].failed, true)
  assert.ok(calls[0].updatedBefore)
  assert.equal(view.run('searchInput.value.focused'), true)

  view.run("search.value = 'pending again'; clearFilters()")
  await vue.nextTick()
  assert.equal(calls.length, 2)
  assert.equal(calls[1].search, '')
  assert.equal(calls[1].page, 1)
  assert.equal(calls[1].failed, undefined)
  assert.equal(calls[1].updatedBefore, undefined)
})

test('history pagination selector requests the selected size on page one', async () => {
  const calls = []
  const page = await panel({
    list: async (slug, options) => {
      calls.push({ slug, options })
      return { count: 41, results: [{ uuid: 'one' }] }
    }
  })
  page.run('page.value = 3')
  const source = await readFile(
    new URL('../src/components/lens/SessionHistoryPanel.vue', import.meta.url),
    'utf8'
  )
  const tag = source.match(/<PaginationBar\s+v-if=[\s\S]*?\/>/)[0]
  const paginationSource = await readFile(
    new URL('../src/components/ui/PaginationBar.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(paginationSource)
  const script = compileScript(descriptor, {
    id: 'pagination',
    inlineTemplate: true
  })
    .content.replace(
      /^import[^]*? from ['"]([^'"]+)['"];?$/gm,
      (statement, module) => {
        if (module === 'vue') return statement
        if (module === 'vue-i18n')
          return 'const useI18n = () => ({t: (key) => key, n: String})'
        if (module === '@lucide/vue')
          return 'const ChevronLeft = "i", ChevronRight = "i"'
        if (module === './BaseSelect.vue')
          return 'const BaseSelect = globalThis.SelectStub'
        return 'const BaseButton = "button"'
      }
    )
    .replace(
      /import \{([^}]+)\} from ['"]vue['"]/g,
      (_, names) =>
        'const {' + names.replace(/\s+as\s+/g, ':') + '} = globalThis.vue'
    )
    .replace('export default', 'globalThis.component =')
  let select
  const context = vm.createContext({
    vue,
    SelectStub: {
      setup: (_, { emit }) => {
        select = emit
        return () => null
      }
    }
  })
  vm.runInContext(script, context)
  const app = vue.createSSRApp({
    setup: () => ({
      total: 41,
      page: page.run('page'),
      pageSize: page.run('pageSize'),
      changePage: page.run('changePage'),
      changePageSize: page.run('changePageSize')
    }),
    render: vue.compile(tag)
  })
  app.component('PaginationBar', context.component)
  await renderToString(app)
  select('update:modelValue', 10)
  await Promise.resolve()
  assert.equal(calls.at(-1).options.page, 1)
  assert.equal(calls.at(-1).options.pageSize, 10)
})

test('history loads a requested page before returning scroll and focus to the heading', async () => {
  const calls = []
  const view = await panel({
    list: async (_, options) => {
      calls.push(options)
      return { count: 180, results: [{ uuid: `page-${options.page}` }] }
    }
  })
  await view.run('load()')
  view.run(`
    panel.value = { scrollTop: 760 }
    heading.value = { focused: false, focus() { this.focused = true } }
    selected.value = ['page-1']
  `)

  await view.run('changePage(9)')
  assert.equal(calls.at(-1).page, 9)
  assert.equal(view.run('rows.value[0].uuid'), 'page-9')
  assert.equal(view.run('selected.value.length'), 0)
  assert.equal(view.run('panel.value.scrollTop'), 0)
  assert.equal(view.run('heading.value.focused'), true)

  await view.run('changePage(10)')
  assert.equal(calls.length, 2)
})

test('late results cannot replace a newer history search', async () => {
  const pending = []
  const page = await panel({
    list: () => new Promise((resolve) => pending.push(resolve))
  })
  const first = page.run('load()')
  const second = page.run('load()')
  pending[1]({ count: 1, results: [{ uuid: 'new' }] })
  await second
  pending[0]({ count: 1, results: [{ uuid: 'old' }] })
  await first
  assert.equal(page.run('rows.value[0].uuid'), 'new')
})

test('a failed history refresh clears stale selection and can retry', async () => {
  let attempts = 0
  const page = await panel({
    list: async () => {
      attempts++
      if (attempts === 1) throw new Error('offline')
      return { count: 1, results: [{ uuid: 'new' }] }
    }
  })
  page.run("selected.value = ['old']")
  await page.run('load()')
  assert.equal(page.run('selected.value.length'), 0)
  assert.equal(page.run('error.value'), true)
  await page.run('load()')
  assert.equal(page.run('error.value'), false)
  assert.equal(page.run('rows.value[0].uuid'), 'new')
})

test('history retry keeps its focused action available and only sends one request', async () => {
  let attempts = 0
  let finish
  const view = await panel({
    list: () => {
      if (++attempts === 1) return Promise.reject(new Error('offline'))
      return new Promise((resolve) => {
        finish = resolve
      })
    }
  })
  await view.run('load()')
  const retry = view.run('load({ retry: true })')
  assert.equal(view.run('error.value'), true)
  assert.equal(view.run('loading.value'), true)
  await view.run('load({ retry: true })')
  assert.equal(attempts, 2)
  view.run(`
    retryButton.value = { matches: () => true }
    heading.value = { focused: false, focus() { this.focused = true } }
  `)
  finish({ count: 1, results: [{ uuid: 'new' }] })
  await retry
  assert.equal(view.run('error.value'), false)
  assert.equal(view.run('heading.value.focused'), true)
})

test('history keeps filters after a failed refresh and updates the actual HTTP status on retry', async () => {
  let attempts = 0
  const options = []
  const page = await panel({
    list: async (_, filters) => {
      options.push(filters)
      attempts++
      if (attempts === 1) return { count: 1, results: [{ uuid: 'known' }] }
      if (attempts === 3) throw { response: { status: 503 } }
      if (attempts === 4) throw { response: { status: 500 } }
      return { count: 0, results: [] }
    }
  })
  await page.run('load()')
  page.run("statusFilter.value = 'failed'")
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(page.run('hasHistory.value'), true)
  assert.equal(page.run('rows.value.length'), 0)
  await page.run('load()')
  assert.equal(page.run('errorStatus.value'), 503)
  await page.run('load({ retry: true })')
  assert.equal(page.run('errorStatus.value'), 500)
  await page.run('load({ retry: true })')
  assert.equal(page.run('error.value'), false)
  assert.equal(page.run('errorStatus.value'), null)
  assert.deepEqual(
    options.slice(1).map((item) => item.failed),
    [true, true, true, true]
  )
  page.props.assistantSlug = 'other'
  await vue.nextTick()
  assert.equal(page.run('hasHistory.value'), false)
})

test('an older failed history request cannot replace the current error status', async () => {
  const pending = []
  const page = await panel({
    list: () =>
      new Promise((resolve, reject) => pending.push({ resolve, reject }))
  })
  const older = page.run('load()')
  const current = page.run('load()')
  pending[1].reject({ response: { status: 503 } })
  await current
  pending[0].reject({ response: { status: 403 } })
  await older
  assert.equal(page.run('errorStatus.value'), 503)
})

test('history explains when a reserved execution prevents deletion', async () => {
  const page = await panel({
    list: async () => ({ count: 1, results: [{ uuid: 'one' }] }),
    remove: async () => {
      throw { response: { data: { code: 'SESSION_PENDING_EXECUTION' } } }
    }
  })
  page.run("requestDelete({uuid: 'one'})")
  await page.run('deleteSelected()')
  assert.equal(page.errors[0], 'lens.history.deletePendingExecution')
  assert.equal(page.events.length, 0)
})

test('recent activity is displayed relative to the current time', async () => {
  const page = await panel({ list: async () => ({ count: 0, results: [] }) })
  const recent = new Date(Date.now() - 12 * 60000).toISOString()
  assert.equal(page.run(`formatRelativeDate('${recent}')`), '12 minutes ago')
  assert.equal(page.run('formatRelativeDate(null)'), '—')
})

test('history can clear all filters after an empty filtered result', async () => {
  const page = await panel({ list: async () => ({ count: 0, results: [] }) })
  assert.equal(page.run('hasActiveFilters.value'), false)
  page.run(
    "search.value = 'needle'; timeRange.value = 'week'; statusFilter.value = 'failed'"
  )
  assert.equal(page.run('hasActiveFilters.value'), true)
  page.run('clearFilters()')
  assert.equal(page.run('hasActiveFilters.value'), false)
  assert.equal(page.run('search.value'), '')
  assert.equal(page.run('timeRange.value'), 'all')
  assert.equal(page.run('statusFilter.value'), 'all')
})

async function renderEmptyHistory(
  search = '',
  disabled = false,
  rows = [],
  error = false,
  loading = false
) {
  const source = await readFile(
    new URL('../src/components/lens/SessionHistoryPanel.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const script = compileScript(descriptor, {
    id: 'history-panel',
    inlineTemplate: true
  })
    .content.replace(
      /^import[^]*? from ['"]([^'"]+)['"];?$/gm,
      (statement, module) => {
        if (module === 'vue') return statement
        if (module === 'vue-i18n')
          return "const useI18n = () => ({t: (key) => key, locale: ref('en')})"
        if (module === '@lucide/vue')
          return 'const AlertTriangle = "i", Clock = "i", MessageSquare = "i", Plus = "i", RefreshCw = "i", Search = "i", Share2 = "i", Trash2 = "i", X = "i"'
        if (module === '@/api/lens')
          return 'const deleteSession = () => {}, listSessionHistory = () => {}'
        if (module === '@/composables/useToast')
          return 'const useToast = () => ({showError: () => {}})'
        const component = module
          .split('/')
          .at(-1)
          .replace(/\.vue$/, '')
        return `const ${component} = 'div'`
      }
    )
    .replace(
      'const rows = ref([])',
      `const rows = ref(${JSON.stringify(rows)})`
    )
    .replace(
      'const hasHistory = ref(false)',
      `const hasHistory = ref(${rows.length > 0})`
    )
    .replace(
      "const search = ref('')",
      `const search = ref(${JSON.stringify(search)})`
    )
    .replace('const error = ref(false)', `const error = ref(${error})`)
    .replace('const loading = ref(false)', `const loading = ref(${loading})`)
    .replace(
      /import \{([^}]+)\} from ['"]vue['"]/g,
      (_, names) =>
        'const {' + names.replace(/\s+as\s+/g, ':') + '} = globalThis.vue'
    )
    .replace('export default', 'globalThis.component =')
  const context = vm.createContext({ vue, setTimeout, clearTimeout })
  vm.runInContext(script, context)
  return renderToString(
    vue.createSSRApp(context.component, {
      assistantSlug: 'assistant',
      disabled
    })
  )
}

test('initial history failure hides empty filters while active filters remain editable', async () => {
  const initial = await renderEmptyHistory('', false, [], true)
  assert.match(initial, /role="alert"/)
  assert.doesNotMatch(initial, /class="history-filters"/)
  assert.match(initial, /common.back/)
  const filtered = await renderEmptyHistory('needle', false, [], true)
  assert.match(filtered, /class="history-filters"/)
  assert.match(filtered, /value="needle"/)
})

test('initial history loading exposes one message and seven decorative rows', async () => {
  const html = await renderEmptyHistory('', false, [], false, true)
  assert.match(html, /role="status".*common.loading/)
  assert.equal(
    (html.match(/class="history-skeleton-row" aria-hidden="true"/g) || [])
      .length,
    7
  )
  assert.doesNotMatch(html, /class="history-filters"/)
  assert.doesNotMatch(html, /lens.history.startConversation/)
})

test('history dark-theme rules target their elements after scoped CSS compilation', async () => {
  const source = await readFile(
    new URL('../src/components/lens/SessionHistoryPanel.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const { code, errors } = compileStyle({
    source: descriptor.styles[0].content,
    filename: 'SessionHistoryPanel.vue',
    id: 'data-v-history-test',
    scoped: true
  })
  assert.deepEqual(errors, [])
  for (const target of ['history-panel', 'history-new', 'history-shared']) {
    assert.match(
      code,
      new RegExp(`:root\\[data-theme=['"]dark['"]\\] \\.${target}\\s*\\{`)
    )
  }
})

test('empty history offers a new conversation while empty filters offer a reset', async () => {
  const empty = await renderEmptyHistory('', true)
  assert.match(empty, /lens.history.noHistory/)
  assert.match(empty, /disabled[^>]*>\s*lens.history.startConversation/)
  assert.doesNotMatch(empty, /lens.history.clearFilters/)
  const filtered = await renderEmptyHistory('missing')
  assert.match(filtered, /lens.history.emptyFilterHint/)
  assert.match(filtered, /lens.history.clearFilters/)
  assert.doesNotMatch(filtered, /lens.history.startConversation/)
})

test('history shows the shared badge and refreshes it after sharing changes', async () => {
  const html = await renderEmptyHistory('', false, [
    { uuid: 'one', title: 'Shared', message_count: 2, has_shared_qa: true }
  ])
  assert.match(html, /lens.history.shared/)
  let calls = 0
  const page = await panel({
    list: async () => {
      calls++
      return { count: 0, results: [] }
    }
  })
  page.props.shareRevision++
  await vue.nextTick()
  assert.equal(calls, 1)
})

test('history row actions open, share, and confirm deletion for the selected session', async () => {
  const page = await panel({ list: async () => ({ count: 0, results: [] }) })
  page.run("const row = { uuid: 'one', has_shareable_answer: true }")
  assert.equal(
    page.run(
      "rowActions(row).find((action) => action.key === 'share').disabled"
    ),
    false
  )
  assert.equal(
    page.run(
      "rowActions({}).find((action) => action.key === 'share').disabled"
    ),
    true
  )
  page.run(
    "handleRowAction('open', row); handleRowAction('share', row); handleRowAction('delete', row)"
  )
  assert.deepEqual(
    page.events.map(([event]) => event),
    ['open', 'share']
  )
  assert.equal(page.run('deleteTargets.value[0]'), 'one')
  assert.equal(page.run('selected.value.length'), 0)
})

test('partial delete reports failures and emits only successfully removed sessions', async () => {
  const page = await panel({
    list: async () => ({ count: 1, results: [{ uuid: 'failed' }] }),
    remove: async (uuid) => {
      if (uuid === 'failed') throw new Error('failed')
    }
  })
  page.run(`
    heading.value = { focused: false, focus() { this.focused = true } }
    deleteTargets.value = ['deleted', 'failed']
    rows.value = [{ uuid: 'deleted' }, { uuid: 'failed' }]
  `)
  await page.run('deleteSelected()')
  assert.equal(page.events[0][0], 'deleted')
  assert.deepEqual(Array.from(page.events[0][1]), ['deleted'])
  assert.deepEqual(page.errors, ['lens.history.deleteFailed'])
  assert.equal(page.run('rows.value[0].uuid'), 'failed')
  assert.equal(page.run('heading.value.focused'), true)
})
