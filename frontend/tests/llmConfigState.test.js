import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, nextTick, reactive, ref, watch } from 'vue'

import { useTableSelection } from '../src/composables/useTableSelection.js'
import { lensRequestErrorCode } from '../src/utils/lensNodeErrors.js'
import { modelErrorMessage } from '../src/utils/modelErrors.js'

const source = await readFile(
  new URL('../src/admin/pages/LLM/Config.vue', import.meta.url),
  'utf8'
)

test('model filters reset pagination and clear selections when the visible page changes', async () => {
  const configList = ref(
    Array.from({ length: 25 }, (_, index) => ({
      uuid: String(index),
      provider: index % 2 ? 'other' : 'openai',
      is_active: index % 3 !== 0,
      config: { model: `Model-${index}` }
    }))
  )
  const context = vm.createContext({
    computed,
    watch,
    configList,
    searchInput: ref(''),
    statusFilter: ref('all'),
    providerFilter: ref(''),
    currentPage: ref(2),
    pageSize: ref(10),
    providerLabel: (value) => (value === 'openai' ? 'OpenAI' : value),
    t: (key) => key
  })
  vm.runInContext(
    source.slice(
      source.indexOf('const statusTabs ='),
      source.indexOf('\nconst {\n  allSelected,')
    ),
    context
  )
  const paged = vm.runInContext('pagedConfigList', context)
  const selection = useTableSelection(paged, (row) => row.uuid)
  selection.setAllSelected(true)
  assert.equal(selection.selectedRows.value.length, 10)

  context.searchInput.value = '  MODEL-1  '
  await nextTick()
  assert.equal(context.currentPage.value, 1)
  assert.equal(selection.selectedRows.value.length, 0)
  assert.equal(vm.runInContext('filteredConfigList.value.length', context), 11)
  context.providerFilter.value = 'openai'
  context.statusFilter.value = 'active'
  await nextTick()
  const matches = vm.runInContext('filteredConfigList.value', context)
  assert.ok(matches.length > 0)
  assert.ok(
    matches.every(
      (row) =>
        row.provider === 'openai' &&
        row.is_active &&
        row.config.model.includes('1')
    )
  )
  context.searchInput.value = 'no such model'
  await nextTick()
  assert.equal(paged.value.length, 0)
})

test('model list ignores stale responses and distinguishes failures from an empty list', async () => {
  const requests = []
  const context = vm.createContext({
    listRequestId: 0,
    loading: ref(false),
    loadError: ref(false),
    configList: ref([{ uuid: 'previous' }]),
    clearSelection: () => {},
    console: { error: () => {} },
    llmAdminApi: {
      getLLMConfigAll: () =>
        new Promise((resolve, reject) => requests.push({ resolve, reject }))
    }
  })
  const start = source.indexOf('async function loadAll()')
  const end = source.indexOf('\nfunction openAddModal()', start)
  vm.runInContext(source.slice(start, end), context)
  const older = vm.runInContext('loadAll()', context)
  const latest = vm.runInContext('loadAll()', context)
  requests[1].resolve([{ uuid: 'latest' }])
  await latest
  requests[0].reject(new Error('old request'))
  await older
  assert.equal(context.configList.value[0].uuid, 'latest')
  assert.equal(context.loadError.value, false)
  const failure = vm.runInContext('loadAll()', context)
  requests[2].reject(new Error('offline'))
  await failure
  assert.equal(context.loadError.value, true)
  assert.equal(context.configList.value[0].uuid, 'latest')
  const retry = vm.runInContext('loadAll()', context)
  requests[3].resolve([])
  await retry
  assert.equal(context.loadError.value, false)
  assert.equal(context.configList.value.length, 0)
})

test('mobile model summaries describe catalogued modalities without guessing from other tags', async () => {
  const { llm } = JSON.parse(
    await readFile(
      new URL('../src/admin/locales/zh-CN.json', import.meta.url),
      'utf8'
    )
  )
  const context = vm.createContext({
    getRowCapabilities: (row) => row,
    rowCapabilitiesLabel: (row) => row.join(' · '),
    t: (key, { value } = {}) =>
      llm.config[key.split('.').at(-1)].replace('{value}', value)
  })
  const summary = vm.runInContext(
    source.slice(
      source.indexOf('function rowCapabilityLines('),
      source.indexOf('function getProviderEditableParams(')
    ) + '\nrowCapabilityLines',
    context
  )
  assert.deepEqual(
    [...summary(['text-to-text', 'vision', 'long-context'])],
    ['输入：文本、图片', '输出：文本']
  )
  assert.deepEqual(
    [...summary(['text-to-image'])],
    ['输入：文本', '输出：图片']
  )
  assert.deepEqual(
    [...summary(['text-to-text', 'multimodal'])],
    ['输入：文本', '输出：文本']
  )
  assert.deepEqual([...summary(['reasoning'])], ['reasoning'])
})

test('chat model vision settings honor the catalog and persist manual overrides', () => {
  const catalog = ref(['text-to-text'])
  const form = reactive({
    provider: 'openai',
    model_type: 'llm',
    config: { model: 'text-model' }
  })
  const context = vm.createContext({
    computed,
    form,
    selectedModelInfo: computed(() => ({ capabilities: catalog.value })),
    managedInFallbackDrawer: ref(false),
    fallbackRefs: ref([]),
    getProviderEditableParams: () => ['model'],
    CORE_CONFIG_PARAMS: new Set(['model'])
  })
  for (const [start, end] of [
    ['const visionEnabled =', 'const selectedModelCapabilityLabels ='],
    ['function updateModelId(', 'function getRowCapabilities('],
    ['function buildFormConfigPayload(', 'async function testConnection(']
  ]) {
    vm.runInContext(
      source.slice(source.indexOf(start), source.indexOf(end)),
      context
    )
  }
  const checked = () => vm.runInContext('visionEnabled.value', context)
  const payload = (editing) => ({
    ...vm.runInContext(`buildFormConfigPayload(${editing})`, context)
  })

  assert.equal(checked(), false)
  form.config.supports_vision = true
  assert.equal(checked(), true)
  assert.equal(payload(false).supports_vision, true)

  vm.runInContext('updateModelId("catalog-model")', context)
  catalog.value = ['text-to-text', 'vision']
  assert.equal(checked(), true)
  assert.equal('supports_vision' in payload(false), false)
  assert.equal(payload(true).supports_vision, null)
  assert.equal(payload(true).vision, null)

  form.config = { model: 'catalog-model', vision: true }
  assert.equal(checked(), true)
  form.config.supports_vision = false
  assert.equal(checked(), false)
  assert.equal(payload(true).supports_vision, false)

  form.model_type = 'decision'
  assert.equal('supports_vision' in payload(true), false)
})

test('changing model parameters invalidates both pending and completed connection tests', async () => {
  const requests = []
  const revealed = []
  const trigger = {}
  const otherField = {}
  const document = { activeElement: trigger, body: {} }
  const connectionTestedSuccess = ref(false)
  const canManageModels = ref(false)
  const context = vm.createContext({
    reactive,
    watch,
    computed,
    ref,
    canManageModels,
    fallbackRefs: ref(['', '', '']),
    connectionTestedSuccess,
    connectionTestRevision: 0,
    configFormElement: ref({ reportValidity: () => true }),
    testLoading: ref(false),
    testResultElement: ref({
      scrollIntoView: (options) => revealed.push(options.block)
    }),
    nextTick: async () => {},
    trigger,
    document,
    formMessage: ref(''),
    editingId: ref(null),
    buildFormConfigPayload: () => ({ model: 'qa-model' }),
    lensRequestErrorCode,
    modelErrorMessage,
    llmAdminApi: {
      postLLMConfigTest: () => new Promise((resolve) => requests.push(resolve))
    },
    t: (key) => key
  })
  vm.runInContext(
    source.slice(
      source.indexOf('const connectionTestFailure'),
      source.indexOf('let connectionTestRevision')
    ) +
      source.slice(
        source.indexOf('function modelTestFailureMessage'),
        source.indexOf('const statusTabs')
      ) +
      source.slice(
        source.indexOf('const form = reactive('),
        source.indexOf('const providersFromModels')
      ) +
      source.slice(
        source.indexOf('async function testConnection('),
        source.indexOf('async function submitConfigForm')
      ),
    context
  )
  const form = vm.runInContext('form', context)
  const getMessage = () =>
    vm.runInContext('connectionTestMessage.value', context)
  await vm.runInContext('testConnection()', context)
  assert.equal(requests.length, 0)
  canManageModels.value = true
  const staleTest = vm.runInContext('testConnection()', context)
  const duplicateTest = vm.runInContext('testConnection()', context)
  assert.equal(requests.length, 1)
  await duplicateTest
  form.config.temperature = 0.8
  requests.shift()({ ok: true })
  await staleTest
  assert.equal(connectionTestedSuccess.value, false)

  const currentTest = vm.runInContext(
    'testConnection({ currentTarget: trigger })',
    context
  )
  requests.shift()({ ok: true })
  await currentTest
  assert.equal(connectionTestedSuccess.value, true)
  assert.deepEqual(revealed, ['nearest'])
  assert.equal(document.activeElement, trigger)

  context.fallbackRefs.value[0] = 'other-model'
  assert.equal(connectionTestedSuccess.value, false)
  assert.equal(getMessage(), '')

  const successfulRetest = vm.runInContext('testConnection()', context)
  requests.shift()({ ok: true })
  await successfulRetest
  const failedRetest = vm.runInContext(
    'testConnection({ currentTarget: trigger })',
    context
  )
  document.activeElement = otherField
  requests.shift()({
    ok: false,
    detail: 'Provider error: INTERNAL_MODEL_TOKEN'
  })
  await failedRetest
  assert.equal(connectionTestedSuccess.value, false)
  assert.equal(getMessage(), 'llm.config.testFailed')
  assert.deepEqual(revealed, ['nearest'])
  form.is_default = true
  assert.equal(getMessage(), 'llm.config.testFailed')
  form.config.api_key = 'different-placeholder'
  assert.equal(getMessage(), '')
})
