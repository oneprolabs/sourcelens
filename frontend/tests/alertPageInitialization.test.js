import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { collectPaginatedResults } from '../src/api/pagination.js'

const ref = (value) => ({ value })

async function componentFunction(path, name) {
  const source = await readFile(new URL(path, import.meta.url), 'utf8')
  let start = source.indexOf(`function ${name}(`)
  if (source.slice(start - 6, start) === 'async ') start -= 6
  const end = source.indexOf('\n}', start) + 2
  return source.slice(start, end)
}

test('tenant administrators load subscription choices from the scoped API', async () => {
  const context = vm.createContext({
    loading: ref(false),
    error: ref(''),
    ready: ref(false),
    catalog: ref({}),
    channels: ref([]),
    options: ref({}),
    page: ref(1),
    pageSize: ref(20),
    searchApplied: ref(''),
    listRequestId: 0,
    total: ref(0),
    ruleCount: ref(0),
    rules: ref([]),
    unavailableRuleCount: ref(0),
    alertsAdminApi: {
      getScopes: async () => ({
        assistants: [],
        datasources: [],
        lensnodes: [],
        users: [],
        groups: []
      }),
      getCatalog: async () => ({ run: ['run_failed'] }),
      getChannels: async () => ({
        results: [
          {
            uuid: 'mail',
            name: 'Email',
            channel_type: 'email',
            is_active: true
          }
        ]
      }),
      getRules: async () => ({
        count: 1,
        results: [{ uuid: 'rule', name: 'Failures' }]
      })
    },
    notificationsAdminApi: {
      getChannels: async () => {
        throw { response: { status: 403 } }
      }
    },
    listAssistants: async () => [],
    listDataSources: async () => [],
    listLensNodes: async () => [],
    managementApi: {
      getAllUsers: async () => [],
      getAllGroups: async () => []
    },
    collectPaginatedResults,
    choices: (rows) => rows,
    alertApiError: () => 'Forbidden'
  })
  for (const name of ['loadRules', 'initialize']) {
    vm.runInContext(
      await componentFunction('../src/admin/pages/Alerts/Rules.vue', name),
      context
    )
  }
  await vm.runInContext('initialize()', context)
  assert.equal(context.ready.value, true)
  assert.equal(context.error.value, '')
  assert.equal(context.rules.value[0].uuid, 'rule')
  assert.equal(context.options.value.channels[0].uuid, 'mail')
  assert.equal(context.channels.value[0].name, 'Email')
})

test('subscription search keeps the newest response and ignores an older failure', async () => {
  const requests = []
  const context = vm.createContext({
    page: ref(1),
    pageSize: ref(10),
    searchApplied: ref('first'),
    listRequestId: 0,
    rules: ref([]),
    total: ref(0),
    ruleCount: ref(0),
    unavailableRuleCount: ref(0),
    alertsAdminApi: {
      getRules: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    }
  })
  vm.runInContext(
    await componentFunction('../src/admin/pages/Alerts/Rules.vue', 'loadRules'),
    context
  )
  const older = vm.runInContext('loadRules()', context)
  context.searchApplied.value = 'second'
  const newer = vm.runInContext('loadRules()', context)
  requests[1].resolve({
    count: 1,
    rule_count: 8,
    unavailable_rule_count: 2,
    results: [{ name: 'second' }]
  })
  await newer
  requests[0].reject(new Error('late failure'))
  await older
  assert.equal(requests[1].params.search, 'second')
  assert.equal(context.rules.value[0].name, 'second')
  assert.equal(context.total.value, 1)
  assert.equal(context.ruleCount.value, 8)
  assert.equal(context.unavailableRuleCount.value, 2)
})

test('notification history keeps the newest search results and status totals', async () => {
  const requests = []
  const context = vm.createContext({
    page: ref(1),
    pageSize: ref(10),
    subject: ref(''),
    eventType: ref(''),
    assistant: ref('assistant-a'),
    status: ref(''),
    searchApplied: ref('first'),
    route: { query: {} },
    loadRequestId: 0,
    loading: ref(false),
    error: ref(''),
    events: ref([]),
    total: ref(0),
    counts: ref(null),
    alertApiError: () => 'Request failed',
    alertsAdminApi: {
      getEvents: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    }
  })
  vm.runInContext(
    await componentFunction('../src/admin/pages/Alerts/Events.vue', 'load'),
    context
  )
  const older = vm.runInContext('load()', context)
  context.searchApplied.value = 'second'
  const newer = vm.runInContext('load()', context)
  requests[1].resolve({
    count: 1,
    results: [{ uuid: 'new' }],
    status_counts: { total: 1 }
  })
  await newer
  requests[0].reject(new Error('late failure'))
  await older
  assert.equal(requests[1].params.search, 'second')
  assert.equal(requests[1].params.assistant_uuid, 'assistant-a')
  assert.equal(context.events.value[0].uuid, 'new')
  assert.equal(context.counts.value.total, 1)
  assert.equal(context.error.value, '')
  assert.equal(context.loading.value, false)
})

test('assistant options ignore an older scope response', async () => {
  const requests = []
  const context = vm.createContext({
    assistantsRequestId: 0,
    assistants: ref([]),
    assistantsLoading: ref(false),
    assistantsError: ref(false),
    alertsAdminApi: {
      getScopes: () => new Promise((resolve) => requests.push(resolve))
    }
  })
  vm.runInContext(
    await componentFunction(
      '../src/admin/pages/Alerts/Events.vue',
      'loadAssistants'
    ),
    context
  )
  const oldScope = context.loadAssistants()
  const newScope = context.loadAssistants()
  requests[1]({ assistants: [{ name: 'New scope' }] })
  await newScope
  requests[0]({ assistants: [{ name: 'Old scope' }] })
  await oldScope
  assert.equal(context.assistants.value[0].name, 'New scope')
  assert.equal(context.assistantsLoading.value, false)
})

test('message search ignores stale responses and errors', async () => {
  const requests = []
  const context = vm.createContext({
    page: ref(1),
    pageSize: ref(10),
    searchApplied: ref('first'),
    topicApplied: ref(''),
    requestId: 0,
    loading: ref(false),
    error: ref(''),
    messages: ref([]),
    total: ref(0),
    messageCount: ref(0),
    alertApiError: () => 'Request failed',
    alertsAdminApi: {
      getMessages: (params) =>
        new Promise((resolve, reject) =>
          requests.push({ params, resolve, reject })
        )
    }
  })
  vm.runInContext(
    await componentFunction('../src/admin/pages/Alerts/Messages.vue', 'load'),
    context
  )
  const older = vm.runInContext('load()', context)
  context.searchApplied.value = 'second'
  const newer = vm.runInContext('load()', context)
  requests[1].resolve({
    count: 1,
    message_count: 5,
    results: [{ uuid: 'new' }]
  })
  await newer
  requests[0].reject(new Error('late failure'))
  await older
  assert.equal(requests[1].params.search, 'second')
  assert.equal(context.messages.value[0].uuid, 'new')
  assert.equal(context.total.value, 1)
  assert.equal(context.messageCount.value, 5)
  assert.equal(context.error.value, '')
  assert.equal(context.loading.value, false)
})

test('message retry keeps the failure until fresh results arrive', async () => {
  const requests = []
  const context = vm.createContext({
    page: ref(1),
    pageSize: ref(10),
    searchApplied: ref('new filter'),
    topicApplied: ref(''),
    requestId: 0,
    loading: ref(false),
    error: ref(''),
    messages: ref([{ uuid: 'old' }]),
    total: ref(1),
    messageCount: ref(1),
    t: (key) => key,
    alertApiError: () => 'Request failed',
    alertsAdminApi: {
      getMessages: () =>
        new Promise((resolve, reject) => requests.push({ resolve, reject }))
    }
  })
  vm.runInContext(
    await componentFunction('../src/admin/pages/Alerts/Messages.vue', 'load'),
    context
  )
  const failed = context.load()
  requests[0].reject(new Error('offline'))
  await failed
  assert.equal(context.error.value, 'Request failed')
  const retry = context.load()
  assert.equal(context.loading.value, true)
  assert.equal(context.error.value, 'Request failed')
  requests[1].resolve({ count: 0, results: [] })
  await retry
  assert.equal(context.error.value, '')
  assert.equal(context.messages.value.length, 0)
  assert.equal(context.loading.value, false)
})

test('clearing message filters cancels a pending search and reloads the full first page', async () => {
  const requests = []
  let searchFocused = false
  const timers = new Map([[1, () => requests.push('stale timer')]])
  const searchInput = {
    get value() {
      return 'old query'
    },
    set value(value) {
      assert.equal(value, '')
      timers.delete(context.searchTimer)
      timers.set(2, () => requests.push('new timer'))
      context.searchTimer = 2
    }
  }
  const context = vm.createContext({
    searchInput,
    searchTimer: 1,
    clearTimeout: (timer) => timers.delete(timer),
    searchApplied: ref('old query'),
    topic: ref('old topic'),
    topicApplied: ref('old topic'),
    showTopic: ref(true),
    searchControl: ref({ focus: () => (searchFocused = true) }),
    nextTick: (callback) => callback(),
    load: (page) => requests.push(page)
  })
  vm.runInContext(
    await componentFunction(
      '../src/admin/pages/Alerts/Messages.vue',
      'clearFilters'
    ),
    context
  )
  context.clearFilters()
  for (const callback of timers.values()) callback()
  assert.deepEqual(requests, [1])
  assert.equal(context.searchApplied.value, '')
  assert.equal(context.topic.value, '')
  assert.equal(context.topicApplied.value, '')
  assert.equal(context.showTopic.value, false)
  assert.equal(searchFocused, true)
})

test('notification retry reloads a failed event catalog before the list', async () => {
  let catalogRequests = 0
  let listRequests = 0
  const context = vm.createContext({
    loadRequestId: 0,
    loading: ref(false),
    error: ref(''),
    catalog: ref({}),
    page: ref(1),
    t: (key) => key,
    alertApiError: () => 'Request failed',
    alertsAdminApi: {
      getCatalog: async () => {
        catalogRequests += 1
        if (catalogRequests === 1) throw new Error('offline')
        return { run: ['run_failed'] }
      }
    },
    load: async () => {
      listRequests += 1
      context.error.value = ''
    }
  })
  vm.runInContext(
    await componentFunction(
      '../src/admin/pages/Alerts/Events.vue',
      'initialize'
    ),
    context
  )
  await context.initialize()
  assert.equal(context.error.value, 'Request failed')
  assert.equal(listRequests, 0)
  await context.initialize()
  assert.equal(catalogRequests, 2)
  assert.equal(listRequests, 1)
  assert.equal(context.catalog.value.run[0], 'run_failed')
  assert.equal(context.error.value, '')
})

test('publication dialog opens on HTTP when randomUUID is unavailable', async () => {
  const utility = await readFile(
    new URL('../src/utils/uuid.js', import.meta.url),
    'utf8'
  )
  const start = utility.indexOf('function generateUUID(')
  const end = utility.indexOf('\n}', start) + 2
  const context = vm.createContext({
    crypto: {
      getRandomValues: (bytes) => {
        bytes.fill(7)
        return bytes
      }
    },
    form: ref({}),
    topic: ref('release.ready'),
    selectedTranslationLanguage: ref('es'),
    publishError: ref(''),
    published: ref(false),
    showPublisher: ref(false)
  })
  vm.runInContext(utility.slice(start, end), context)
  vm.runInContext(
    await componentFunction(
      '../src/admin/pages/Alerts/Messages.vue',
      'openPublisher'
    ),
    context
  )
  vm.runInContext('openPublisher()', context)
  assert.equal(context.showPublisher.value, true)
  assert.match(
    context.form.value.idempotency_key,
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
  )
})

test('publication translations can be added and removed without duplicate languages', async () => {
  const form = ref({ topic: 'release.ready', translations: {} })
  const selectedTranslationLanguage = ref('en-US')
  let submitted
  const context = vm.createContext({
    form,
    selectedTranslationLanguage,
    availableLanguages: {
      get value() {
        return ['zh-CN', 'en-US', 'es'].filter(
          (language) => !(language in form.value.translations)
        )
      }
    },
    publishing: ref(false),
    publishError: ref(''),
    showPublisher: ref(true),
    published: ref(false),
    searchInput: ref(''),
    searchApplied: ref(''),
    topic: ref(''),
    topicApplied: ref(''),
    alertsAdminApi: {
      publishMessage: async (payload) => (submitted = payload)
    },
    load: async () => {},
    alertApiError: () => 'failed'
  })
  for (const name of ['addTranslation', 'removeTranslation', 'publish']) {
    vm.runInContext(
      await componentFunction('../src/admin/pages/Alerts/Messages.vue', name),
      context
    )
  }

  context.addTranslation()
  form.value.translations['en-US'] = { title: 'Title', body: 'Body' }
  context.addTranslation()
  context.addTranslation()
  assert.equal(Object.keys(form.value.translations).length, 3)
  assert.equal(selectedTranslationLanguage.value, '')
  context.removeTranslation('es')
  assert.equal(selectedTranslationLanguage.value, 'es')
  context.addTranslation()
  await context.publish()
  assert.equal(
    JSON.stringify(submitted.translations),
    JSON.stringify({ 'en-US': { title: 'Title', body: 'Body' } })
  )
})

test('empty notification statistics users stay within notification scope', async () => {
  let globalRequests = 0
  const context = vm.createContext({
    userOptions: ref([]),
    notificationsAdminApi: { getUsers: async () => [] },
    llmAdminApi: {
      getUsers: async () => {
        globalRequests += 1
        return [{ id: 9, username: 'foreign' }]
      }
    }
  })
  vm.runInContext(
    await componentFunction(
      '../src/admin/pages/Notifications/Stats.vue',
      'fetchUserOptions'
    ),
    context
  )
  await vm.runInContext('fetchUserOptions()', context)
  assert.equal(context.userOptions.value.length, 0)
  assert.equal(globalRequests, 0)
})
