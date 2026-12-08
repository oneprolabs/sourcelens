import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { lensConfigurationErrorMessage } from '../src/utils/lensConfigurationErrors.js'
import { nextTick, ref as vueRef, watch } from 'vue'

import {
  invalidHistoryBudgetField,
  normalizeHistoryBudget
} from '../src/pages/lens/historyBudget.js'

const source = await readFile(
  new URL('../src/pages/lens/Settings.vue', import.meta.url),
  'utf8'
)

test('history budget normalizes missing and out-of-range values', () => {
  assert.deepEqual(normalizeHistoryBudget({ pairs: 99, message_chars: 100 }), {
    pairs: 20,
    message_chars: 200,
    total_chars: 32000
  })
  assert.deepEqual(normalizeHistoryBudget(null), {
    pairs: 20,
    message_chars: 2000,
    total_chars: 32000
  })
})

test('history budget validation reports the first invalid field', () => {
  assert.equal(invalidHistoryBudgetField({ pairs: 0 })?.key, 'pairs')
  assert.equal(
    invalidHistoryBudgetField({
      pairs: 2,
      message_chars: 200,
      total_chars: 100000
    }),
    undefined
  )
})

test('settings save validates all fields before sending and keeps budget as an object', async () => {
  const requests = []
  const definitions = [
    { key: 'retention.run_days', type: 'number', label: 'days' },
    { key: 'lens.history_budget', type: 'history_budget', label: 'budget' }
  ]
  const ref = (value) => ({ value })
  const budget = { pairs: 0, message_chars: 2000, total_chars: 32000 }
  const saveEvent = { currentTarget: { ownerDocument: {} } }
  const context = vm.createContext({
    saving: ref(false),
    registrationForm: ref(null),
    registrationPolicyKey: 'auth.registration_policy',
    registrationInvalid: ref(false),
    isNodeSettings: ref(false),
    formError: ref(''),
    settingDefinitions: ref(definitions),
    settingsForm: ref({
      'retention.run_days': 91,
      'lens.history_budget': budget
    }),
    initialSettings: ref({
      'retention.run_days': 90,
      'lens.history_budget': {
        pairs: 20,
        message_chars: 2000,
        total_chars: 32000
      }
    }),
    invalidHistoryBudgetField,
    t: (key) => key,
    lensConfigurationErrorMessage,
    showError: () => {},
    showSuccess: () => {},
    updateGlobalSettings: async (settings) => {
      requests.push(settings)
      return settings
    },
    updateSavedSetting: () => {},
    load: async () => {}
  })
  const start = source.indexOf('async function saveSettings(')
  const end = source.indexOf(
    '\nasync function updateScheduledTaskEnabled',
    start
  )
  vm.runInContext(source.slice(start, end), context)
  await context.saveSettings(saveEvent)
  assert.equal(requests.length, 0)
  assert.equal(context.saving.value, false)
  budget.pairs = 19
  await context.saveSettings(saveEvent)
  assert.equal(requests.length, 1)
  assert.equal(requests[0][1].key, 'lens.history_budget')
  assert.deepEqual(requests[0][1].value, budget)
  budget.pairs = 18
  assert.equal(context.initialSettings.value['lens.history_budget'].pairs, 19)
})

test('settings loading ignores stale responses and retries after a failure', async () => {
  const requests = []
  const ref = (value) => ({ value })
  const context = vm.createContext({
    loadRequestId: 0,
    loading: ref(false),
    formError: ref(''),
    loadError: ref(false),
    globalSettings: ref([]),
    systemHealth: ref([]),
    llmConfigOptions: ref([]),
    isNodeSettings: ref(true),
    listGlobalSettings: () =>
      new Promise((resolve, reject) => requests.push({ resolve, reject })),
    getSystemHealth: async () => [],
    llmAdminApi: {},
    normalizeList: (value) => value,
    hydrateSettingsForm: () => {},
    lensConfigurationErrorMessage,
    showError: () => {},
    t: (key) => key
  })
  const start = source.indexOf('async function load()')
  const end = source.indexOf('\nfunction hydrateSettingsForm()', start)
  vm.runInContext(source.slice(start, end), context)
  const oldRequest = vm.runInContext('load()', context)
  const latestRequest = vm.runInContext('load()', context)
  requests[1].resolve([{ key: 'latest' }])
  await latestRequest
  requests[0].reject(new Error('stale'))
  await oldRequest
  assert.equal(context.globalSettings.value[0].key, 'latest')
  assert.equal(context.loadError.value, false)
  const failing = vm.runInContext('load()', context)
  requests[2].reject(new Error('offline'))
  await failing
  assert.equal(context.loadError.value, true)
  assert.equal(context.formError.value(), 'lensAdmin.messages.loadFailed')
  const retry = vm.runInContext('load()', context)
  requests[3].resolve([{ key: 'recovered' }])
  await retry
  assert.equal(context.globalSettings.value[0].key, 'recovered')
  assert.equal(context.loadError.value, false)
})

function saveFixture({ registration = null } = {}) {
  const key = 'retention.run_days'
  const saving = vueRef(false)
  const document = { body: {} }
  const button = {
    ownerDocument: document,
    disabled: false,
    isConnected: true,
    focus() {
      assert.equal(this.disabled, false)
      document.activeElement = this
    }
  }
  document.activeElement = button
  watch(saving, (disabled) => {
    button.disabled = disabled
    if (disabled && document.activeElement === button)
      document.activeElement = document.body
  })
  const calls = []
  const requests = []
  const saved = []
  const registrationPolicyKey = 'auth.registration_policy'
  const context = vm.createContext({
    nextTick,
    saving,
    registrationForm: vueRef(registration),
    registrationInvalid: vueRef(
      registration?.hasChanges && !registration.canSave
    ),
    registrationPolicyKey,
    isNodeSettings: vueRef(false),
    formError: vueRef(''),
    settingDefinitions: vueRef([{ key, type: 'number', description: 'days' }]),
    settingsForm: vueRef({ [key]: 91 }),
    initialSettings: vueRef({ [key]: 90 }),
    t: (key) => key,
    lensConfigurationErrorMessage,
    showError: () => {},
    showSuccess: () => {},
    load: async () =>
      assert.fail('Saving global settings must preserve the mounted drafts'),
    updateSavedSetting: (setting) => saved.push(setting),
    updateGlobalSettings: (settings) => {
      calls.push(JSON.parse(JSON.stringify(settings)))
      return new Promise((resolve, reject) =>
        requests.push({ resolve, reject })
      )
    }
  })
  const start = source.indexOf('async function saveSettings(')
  const end = source.indexOf(
    'async function updateScheduledTaskEnabled(',
    start
  )
  vm.runInContext(source.slice(start, end), context)
  const save = () => {
    const event = { currentTarget: button }
    const pending = context.saveSettings(event)
    event.currentTarget = null
    return pending
  }
  return { key, requests, document, button, save, context, calls, saved }
}

test('one Save submits the regular and registration drafts together', async () => {
  const policy = {
    mode: 'join_tenant',
    tenant_uuid: 'demo',
    allowed_domains: ['example.invalid']
  }
  const registration = { hasChanges: true, canSave: true, payload: policy }
  const { key, requests, save, context, calls, saved } = saveFixture({
    registration
  })
  const pending = save()
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0], [
    { key, value: 91, description: 'days' },
    { key: 'auth.registration_policy', value: policy }
  ])
  assert.equal(context.initialSettings.value[key], 90)
  assert.deepEqual(saved, [])
  requests[0].resolve(calls[0])
  await pending
  assert.equal(context.initialSettings.value[key], 91)
  assert.deepEqual(saved[1].value, policy)
  assert.equal(context.formError.value, null)
})

test('a failed batch preserves both drafts and retries both changes', async () => {
  const policy = {
    mode: 'join_tenant',
    tenant_uuid: 'demo',
    allow_all_domains: true,
    allowed_domains: []
  }
  const registration = { hasChanges: true, canSave: true, payload: policy }
  const errors = [
    {
      error: {
        response: {
          status: 400,
          data: {
            data: {
              settings: { 'auth.registration_policy': { value: ['Invalid'] } }
            }
          }
        }
      },
      message: 'platformRegistration.invalid'
    },
    {
      error: { response: { status: 500 } },
      message: 'lensAdmin.messages.saveFailed'
    }
  ]
  for (const { error, message } of errors) {
    const { key, requests, save, context, calls, saved } = saveFixture({
      registration
    })
    const pending = save()
    requests[0].reject(error)
    await pending
    assert.equal(context.initialSettings.value[key], 90)
    assert.equal(context.settingsForm.value[key], 91)
    assert.deepEqual(context.registrationForm.value.payload, policy)
    assert.deepEqual(saved, [])
    assert.equal(context.formError.value(), message)
    const retry = save()
    assert.equal(calls.length, 2)
    assert.deepEqual(calls[1], calls[0])
    requests[1].resolve(calls[1])
    await retry
    assert.equal(context.initialSettings.value[key], 91)
    assert.deepEqual(saved[1].value, policy)
  }
})

test('an incomplete registration draft blocks the settings save before any writes', async () => {
  const { save, calls } = saveFixture({
    registration: { hasChanges: true, canSave: false }
  })
  await save()
  assert.deepEqual(calls, [])
})

test('a failed save re-enables and refocuses Save while preserving the unsaved draft', async () => {
  const { key, requests, document, button, save, context, calls } =
    saveFixture()
  const pending = save()
  await nextTick()
  assert.equal(document.activeElement, document.body)
  assert.equal(button.disabled, true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0][0].value, 91)

  requests[0].reject(new Error('Temporarily unavailable'))
  await pending

  assert.equal(context.formError.value(), 'lensAdmin.messages.saveFailed')
  assert.equal(context.settingsForm.value[key], 91)
  assert.equal(context.initialSettings.value[key], 90)
  assert.equal(document.activeElement, button)
})

test('saving does not steal focus after the user moves or after a successful save', async () => {
  for (const mode of ['moved', 'success', 'unmounted', 'not-focused']) {
    const { requests, calls, document, button, save } = saveFixture()
    if (mode === 'not-focused') document.activeElement = document.body
    const pending = save()
    await nextTick()
    const nextFocus = mode === 'moved' ? {} : document.body
    document.activeElement = nextFocus
    if (mode === 'unmounted') button.isConnected = false
    if (mode === 'success') requests[0].resolve(calls[0])
    else requests[0].reject(new Error('Temporarily unavailable'))
    await pending
    assert.equal(document.activeElement, nextFocus)
  }
})
