import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { ref } from 'vue'
import {
  datasourceOperationErrorMessage,
  datasourceUploadErrorMessage,
  isFileUploadDatasource
} from '../src/pages/lens/datasourceHelpers.js'
import { lensConfigurationErrorMessage } from '../src/utils/lensConfigurationErrors.js'

async function handler(file, name, extras = {}) {
  const source = await readFile(
    new URL(`../src/${file}`, import.meta.url),
    'utf8'
  )
  const body = source.match(new RegExp(`async function ${name}\\([^]*?\\n}`))[0]
  const events = []
  const context = vm.createContext({
    ref,
    props: { embedded: true },
    emit: (event, payload) =>
      events.push({
        event,
        payload: JSON.parse(JSON.stringify(payload ?? null))
      }),
    t: (key) => key,
    showSuccess() {},
    showInfo() {},
    showError() {},
    extractErrorMessage: (error) => error.message,
    datasourceOperationErrorMessage,
    datasourceUploadErrorMessage,
    lensConfigurationErrorMessage,
    ...extras
  })
  vm.runInContext(body, context)
  return { run: (code) => vm.runInContext(code, context), events }
}

test('model save emits continuation only after the server accepts a valid tested form', async () => {
  let release
  let fail
  let focusedAlert = false
  const requests = []
  const state = {
    canManageModels: ref(false),
    form: {
      provider: 'openai',
      model_type: 'llm',
      is_active: true,
      is_default: false
    },
    originalDefault: ref(false),
    formSaving: ref(false),
    formMessage: ref(''),
    connectionTestRevision: 0,
    connectionTestFailure: ref(null),
    formMessageSuccess: ref(false),
    setupFormAlert: ref({ focus: () => (focusedAlert = true) }),
    document: { activeElement: {} },
    nextTick: async () => {},
    formErrorMessage: (error) => error.message,
    configFormElement: ref({ reportValidity: () => true }),
    submitDisabled: ref(false),
    editingId: ref(''),
    buildFormConfigPayload: () => ({ model: 'test-model' }),
    llmAdminApi: {
      postLLMConfig: (body) => {
        requests.push(body)
        return new Promise((resolve, reject) => {
          release = resolve
          fail = reject
        })
      }
    },
    closeConfigModal() {},
    loadAll() {}
  }
  const { run, events } = await handler(
    'admin/pages/LLM/Config.vue',
    'submitConfigForm',
    state
  )
  await run('submitConfigForm(true)')
  assert.equal(release, undefined)
  assert.equal(events.length, 0)
  state.canManageModels.value = true
  const rejected = run('submitConfigForm(true)')
  assert.equal(Object.hasOwn(requests[0], 'is_default'), false)
  fail(new Error('Configuration service unavailable'))
  await rejected
  assert.equal(events.length, 0)
  assert.equal(state.formMessage.value, 'Configuration service unavailable')
  assert.equal(focusedAlert, true)
  assert.equal(state.formSaving.value, false)
  state.form.is_default = true
  const saving = run('submitConfigForm(true)')
  assert.equal(requests[1].is_default, true)
  assert.equal(events.length, 0)
  assert.equal(state.formSaving.value, true)
  release({ uuid: 'created-model' })
  await saving
  assert.deepEqual(events, [{ event: 'saved', payload: { advance: true } }])
  assert.equal(state.formSaving.value, false)
  state.submitDisabled.value = true
  await run('submitConfigForm(true)')
  assert.equal(events.length, 1)
  state.submitDisabled.value = false
  state.configFormElement.value.reportValidity = () => false
  await run('submitConfigForm(true)')
  assert.equal(events.length, 1)
})

test('assistant save failure retains inputs and does not signal continuation', async () => {
  let closed = false
  const state = {
    saving: ref(false),
    formError: ref(''),
    form: ref({ name: 'Kept draft' }),
    selectedVisionModelIsEligible: () => true,
    buildPayload: () => ({ name: 'Kept draft' }),
    createAssistant() {},
    updateAssistant() {},
    saveByMode: async () => {
      throw Object.assign(new Error('Invalid skill binding'), {
        response: {
          data: {
            data: {
              mcp_bindings: [
                'Add values for the required environment variables for "Internal": PRIVATE_MCP_TOKEN.'
              ]
            }
          }
        }
      })
    },
    closeDrawer: () => {
      closed = true
    },
    load() {}
  }
  const { run, events } = await handler(
    'pages/lens/Assistants.vue',
    'save',
    state
  )
  await run('save(true)')
  assert.equal(closed, false)
  assert.equal(state.form.value.name, 'Kept draft')
  assert.equal(
    state.formError.value,
    'lensAdmin.environmentErrors.requiredValues'
  )
  assert.equal(events.length, 0)
})

test('file upload without a plugin key skips connection and keeps the draft for retry', async () => {
  let createCount = 0
  let uploadCount = 0
  let closed = false
  const state = {
    createdUuids: [],
    saving: ref(false),
    formError: ref(''),
    mode: ref('create'),
    form: ref({
      name: 'Draft upload',
      source_type: 'upload'
    }),
    pendingUploadFiles: ref([{ name: 'guide.md', size: 3 }]),
    uploadBaselineNames: ref([]),
    dataSources: ref([]),
    isFileUploadDatasource,
    canSaveDatasource: () =>
      assert.fail('File uploads do not use a connection'),
    buildCreatePayloads: async () => [{ name: 'Draft upload' }],
    buildPayload: () => ({ name: 'Draft upload' }),
    getDataSourceUploadLimits: async () => ({ max_bytes: 100 }),
    isSupportedUploadFile: () => true,
    createDataSource: async () => {
      createCount++
      return { uuid: 'created-upload' }
    },
    updateDataSource: async (uuid) => {
      assert.equal(uuid, 'created-upload')
    },
    uploadDataSourceFile: async (uuid) => {
      assert.equal(uuid, 'created-upload')
      uploadCount++
      if (uploadCount === 1)
        throw new Error('DATASOURCE_UPLOAD_SESSION_NOT_FOUND')
    },
    deleteDataSourceUpload() {},
    closeDrawer: () => {
      closed = true
    },
    load() {}
  }
  const { run, events } = await handler(
    'pages/lens/DataSources.vue',
    'save',
    state
  )
  await run('save(true)')
  assert.equal(closed, false)
  assert.equal(state.form.value.name, 'Draft upload')
  assert.equal(state.form.value.uuid, 'created-upload')
  assert.equal(state.pendingUploadFiles.value.length, 1)
  assert.equal(events.length, 0)
  assert.equal(
    state.formError.value(),
    'lensNodeErrors.datasourceUploadInterrupted'
  )
  await run('save(true)')
  assert.equal(createCount, 1)
  assert.equal(uploadCount, 2)
  assert.equal(closed, true)
  assert.equal(events[0].event, 'saved')
  assert.equal(events[0].payload.advance, true)
  assert.deepEqual(Array.from(events[0].payload.createdUuids), [
    'created-upload'
  ])
})

test('paused knowledge uploads show a localized recovery message in both upload paths', async () => {
  const file = { name: 'guide.md', size: 3 }
  const row = { uuid: 'paused-upload', source_type: 'upload' }
  const messages = []
  let language = 'en'
  const pausedMessage = {
    en: 'Resume before uploading',
    es: 'Habilítala antes de subir archivos'
  }
  const state = {
    saving: ref(false),
    formError: ref(''),
    mode: ref('edit'),
    form: ref(row),
    pendingUploadFiles: ref([file]),
    uploadTarget: ref(row),
    isFileUploadDatasource,
    getDataSourceUploadLimits: async () => ({ max_bytes: 100 }),
    isSupportedUploadFile: () => true,
    buildPayload: () => ({}),
    updateDataSource: async () => {},
    uploadDataSourceFile: async () => {
      throw Object.assign(new Error('Conflict'), {
        response: {
          data: {
            data: { detail: 'DATASOURCE_DISABLED: PRIVATE_UPLOAD_TOKEN' }
          }
        }
      })
    },
    showError: (message) => messages.push(message),
    input: { target: { files: [file], value: 'guide.md' } },
    t: (key) =>
      key === 'lensAdmin.messages.uploadPaused' ? pausedMessage[language] : key
  }
  const drawer = await handler('pages/lens/DataSources.vue', 'save', state)
  const direct = await handler(
    'pages/lens/DataSources.vue',
    'handleDirectUpload',
    state
  )
  await drawer.run('save()')
  await direct.run('handleDirectUpload(input)')
  assert.equal(state.formError.value(), pausedMessage.en)
  assert.deepEqual(
    messages.map((message) => message()),
    [pausedMessage.en, pausedMessage.en]
  )
  language = 'es'
  assert.equal(state.formError.value(), pausedMessage.es)
  assert.deepEqual(
    messages.map((message) => message()),
    [pausedMessage.es, pausedMessage.es]
  )
  assert.equal(state.pendingUploadFiles.value.length, 1)
  assert.equal(drawer.events.length, 0)
  assert.equal(state.uploadTarget.value, null)
})

test('upload retries explain a missing session and mask unknown backend details', () => {
  const t = (key) => key
  const error = (detail) => ({
    response: { data: { data: { detail } } }
  })
  assert.equal(
    datasourceUploadErrorMessage(
      error('DATASOURCE_DISABLED: INTERNAL_STORAGE_TOKEN /private/provider'),
      'Upload failed',
      t
    ),
    'lensAdmin.messages.uploadPaused'
  )
  assert.equal(
    datasourceUploadErrorMessage(
      error('DATASOURCE_UPLOAD_SESSION_NOT_FOUND'),
      'Upload failed',
      t
    ),
    'lensNodeErrors.datasourceUploadInterrupted'
  )
  assert.equal(
    datasourceUploadErrorMessage(
      error('Provider error: INTERNAL_STORAGE_TOKEN'),
      'Upload failed',
      t
    ),
    'Upload failed'
  )
  assert.equal(
    datasourceUploadErrorMessage(
      new Error('Provider error: INTERNAL_STORAGE_TOKEN'),
      'Upload failed',
      t
    ),
    'Upload failed'
  )
})

test('datasource actions retain known reasons without showing diagnostic suffixes', () => {
  const t = (key) => key
  const fallback = 'Operation failed'
  const message = (detail) =>
    datasourceOperationErrorMessage(
      { response: { data: { detail } } },
      fallback,
      t
    )
  const diagnostic = 'FIXTURE_STORAGE_TOKEN=fixture-value at /private/provider'
  assert.equal(
    message(`DATASOURCE_DISABLED: ${diagnostic}`),
    'lensAdmin.knowledgeBulk.reasons.disabled'
  )
  assert.equal(
    message(`DATASOURCE_SYNC_IN_PROGRESS: ${diagnostic}`),
    'lensAdmin.knowledgeBulk.reasons.running'
  )
  assert.equal(
    message(`DATASOURCE_UNAVAILABLE: ${diagnostic}`),
    'lensNodeErrors.datasourceUnavailable'
  )
  assert.equal(
    message(`LENSNODE_OFFLINE: ${diagnostic}`),
    'lensNodeErrors.offline'
  )
  assert.equal(message(diagnostic), fallback)
})
