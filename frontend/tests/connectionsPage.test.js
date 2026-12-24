import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'
import { datasourceAccessMessage } from '../src/pages/lens/datasourceHelpers.js'
import {
  lensNodeErrorMessage,
  lensRequestErrorCode
} from '../src/utils/lensNodeErrors.js'

const source = await readFile(
  new URL('../src/pages/lens/Connections.vue', import.meta.url),
  'utf8'
)
const script = source
  .split('<script setup>')[1]
  .split('</script>')[0]
  .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')

function page(overrides = {}) {
  const user = vue.reactive({ delegation: null })
  const context = vm.createContext({
    ...vue,
    AbortController,
    onMounted() {},
    onBeforeUnmount() {},
    defineProps: () => ({ embedded: false }),
    defineEmits: () => () => {},
    useI18n: () => ({ t: (key) => key, te: () => false }),
    useUserStore: () => user,
    useRoute: () => ({ query: {} }),
    useRouter: () => ({ replace() {} }),
    useToast: () => ({ showError() {}, showSuccess() {} }),
    emptyValue: '—',
    lensNodeErrorMessage,
    lensRequestErrorCode,
    datasourceAccessMessage,
    translatedPluginDisplayName: (plugin) => plugin?.display_name,
    listConnections: async () => [],
    getConnectionUsage: async () => null,
    listPlugins: async () => [{ key: 'github', display_name: 'GitHub' }],
    getPluginManifest: async (key) => ({
      key,
      tools: [{ key: 'read' }],
      connection_schema: { type: 'object', properties: {} }
    }),
    ...overrides
  })
  const scope = vue.effectScope()
  scope.run(() => vm.runInContext(script, context))
  return {
    run: (code) => vm.runInContext(code, context),
    user,
    stop: () => scope.stop()
  }
}

test('connection validation translates a saved outcome in the current locale', async (t) => {
  const language = vue.ref('en')
  const privateDetail = 'INTERNAL_FIXTURE_TOKEN=hidden at /srv/internal'
  const state = page({
    useI18n: () => ({
      t: (key, values) =>
        `${language.value}:${key}${values ? ':' + values.count : ''}`,
      te: () => false
    }),
    listConnections: async () =>
      ['unknown', 'known', 'working'].map((uuid) => ({
        uuid,
        plugin_key: 'github',
        status: 'active',
        updated_at: '2026-11-30'
      })),
    validateConnection: async (uuid) => {
      if (uuid !== 'working')
        throw {
          response: {
            data: {
              detail:
                uuid === 'known'
                  ? `SECRET_VERSION_DISABLED: ${privateDetail}`
                  : privateDetail
            }
          }
        }
    }
  })
  t.after(() => state.stop())
  await state.run('load()')
  const messages = [
    'validationFailed',
    'validationCredentialUnavailable',
    'validationSuccessNoResources:0'
  ]
  for (const [index, message] of messages.entries()) {
    language.value = 'en'
    state.run(`detailConnection.value = connections.value[${index}]`)
    await state.run('validateRow(detailConnection.value)')
    assert.equal(
      state.run('detailValidation.value.message'),
      `en:lensAdmin.connections.${message}`
    )
    language.value = 'es'
    assert.equal(
      state.run('detailValidation.value.message'),
      `es:lensAdmin.connections.${message}`
    )
  }
  state.run("detailConnection.value.updated_at = '2026-12-01'")
  assert.equal(state.run('detailValidation.value'), null)
})

test('late usage results from a closed connection do not replace the current names', async () => {
  const requests = new Map()
  const state = page({
    listConnections: async () =>
      ['old', 'current'].map((uuid) => ({
        uuid,
        name: uuid,
        plugin_key: 'github'
      })),
    getConnectionUsage: (uuid, signal) =>
      new Promise((resolve) => requests.set(uuid, { signal, resolve }))
  })
  await state.run('load()')
  state.run('openConnectionDetail(connections.value[0])')
  await vue.nextTick()
  state.run(
    'closeConnectionDetail(); openConnectionDetail(connections.value[1])'
  )
  await vue.nextTick()
  assert.equal(requests.get('old').signal.aborted, true)
  requests
    .get('current')
    .resolve({ datasources: { items: [{ name: 'Current' }] } })
  await vue.nextTick()
  requests.get('old').resolve({ datasources: { items: [{ name: 'Old' }] } })
  await vue.nextTick()
  assert.equal(
    state.run('connectionUsage.value.datasources.items[0].name'),
    'Current'
  )
  state.stop()
})

test('a failed connection refresh removes old rows and retry keeps the filter', async () => {
  let rows = [{ uuid: 'old', name: 'Project', plugin_key: 'github' }]
  const language = vue.ref('en')
  const state = page({
    useI18n: () => ({
      t: (key) => `${language.value}:${key}`,
      te: () => false
    }),
    listConnections: async () => {
      if (!rows) throw new Error('Unavailable')
      return rows
    }
  })
  assert.equal(await state.run('load()'), true)
  state.run("connectionSearch.value = 'project'")
  state.run('openConnectionDetail(connections.value[0])')
  rows = null
  assert.equal(await state.run('load()'), false)
  assert.equal(
    state.run('listError.value'),
    'en:lensAdmin.connections.loadFailed'
  )
  language.value = 'es'
  assert.equal(
    state.run('listError.value'),
    'es:lensAdmin.connections.loadFailed'
  )
  assert.equal(state.run('connections.value.length'), 0)
  assert.equal(state.run('connectionDetailOpen.value'), false)
  rows = [
    { uuid: 'new', name: 'Project docs', plugin_key: 'github' },
    { uuid: 'other', name: 'Other docs', plugin_key: 'github' }
  ]
  assert.equal(await state.run('load()'), true)
  assert.equal(state.run('listError.value'), '')
  assert.equal(state.run('filteredConnections.value.length'), 1)
  assert.equal(state.run('filteredConnections.value[0].uuid'), 'new')
  state.run('clearConnectionFilters()')
  assert.equal(state.run('filteredConnections.value.length'), 2)
  state.stop()
})

test('embedded setup refuses to replace a requested plugin whose schema is unavailable', async () => {
  let mount
  const events = []
  const state = page({
    defineProps: () => ({ embedded: true, initialPluginKey: 'jira' }),
    onMounted: (callback) => {
      mount = callback
    },
    defineEmits: () => (event) => events.push(event),
    useToast: () => ({ showError: (error) => events.push(error) }),
    listPlugins: async () => [{ key: 'github' }, { key: 'jira' }],
    getPluginManifest: async (key) => ({
      key,
      ...(key === 'github' && {
        connection_schema: { type: 'object', properties: {} }
      })
    })
  })
  await mount()
  assert.equal(state.run('drawerOpen.value'), false)
  assert.equal(state.run('canSave.value'), false)
  assert.deepEqual(events, ['catalog.connectorFieldsLoadFailed', 'close'])
  state.stop()
})

test('readonly delegation can inspect a connection but cannot mutate or validate it', async () => {
  const calls = []
  const state = page({
    listConnections: async () => [
      { uuid: 'docs', name: 'Project', plugin_key: 'github', status: 'active' }
    ],
    updateConnection: () => calls.push('update'),
    validateConnection: () => calls.push('validate'),
    deleteConnection: () => calls.push('delete')
  })
  assert.equal(await state.run('load()'), true)
  state.user.delegation = { mode: 'readonly' }
  state.run('openConnectionDetail(connections.value[0])')
  assert.equal(state.run('detailConnection.value.uuid'), 'docs')
  await state.run('toggleDetailConnectionStatus()')
  await state.run('validateRow(detailConnection.value)')
  state.run('requestRemoveRow(detailConnection.value)')
  state.run('editDetailConnection()')
  assert.equal(state.run('validatingUuid.value'), '')
  assert.equal(state.run('deleteTarget.value'), null)
  assert.equal(state.run('drawerOpen.value'), false)
  assert.equal(state.run('detailConnection.value.status'), 'active')
  assert.deepEqual(calls, [])
  state.stop()
})

test('a slower connection list failure cannot replace a successful refresh', async () => {
  let rejectOldRequest
  let calls = 0
  const state = page({
    listConnections: () =>
      ++calls === 1
        ? new Promise((_, reject) => (rejectOldRequest = reject))
        : Promise.resolve([
            { uuid: 'new', name: 'Current', plugin_key: 'github' }
          ])
  })
  const stale = state.run('load()')
  assert.equal(await state.run('load()'), true)
  rejectOldRequest(new Error('Late failure'))
  await stale
  assert.equal(state.run('connections.value[0].uuid'), 'new')
  assert.equal(state.run('listError.value'), '')
  state.stop()
})

test('a missing manifest keeps tenant connections visible and disables only unsafe actions until retry', async () => {
  const pluginKeys = ['github', 'jira']
  const manifests = await Promise.all(
    pluginKeys.map(async (key) =>
      JSON.parse(
        await readFile(
          new URL(`../../plugins/${key}/plugin.json`, import.meta.url),
          'utf8'
        )
      )
    )
  )
  let failed = false
  let validations = 0
  const state = page({
    listConnections: async () =>
      pluginKeys.map((key) => ({
        uuid: key,
        plugin_key: key,
        name: key,
        status: 'active',
        allowed_scope: { repositories: ['example/docs'] }
      })),
    listPlugins: async () =>
      manifests.map(({ key, datasource, plugin_type }) => ({
        key,
        datasource,
        plugin_type
      })),
    getPluginManifest: async (key) => {
      if (key === 'github' && failed) throw new Error('Unavailable')
      return manifests.find((plugin) => plugin.key === key)
    },
    validateConnection: async () => {
      validations++
    }
  })
  assert.equal(await state.run('load()'), true)
  assert.equal(state.run('startEdit(connections.value[0])'), true)
  failed = true
  assert.equal(await state.run('load()'), true)
  assert.equal(state.run('listError.value'), '')
  assert.equal(state.run('manifestLoadFailed.value'), true)
  assert.equal(state.run('filteredConnections.value.length'), 2)
  assert.deepEqual(Array.from(state.run('connectedServiceKeys.value')), [
    'github',
    'jira'
  ])
  assert.equal(state.run('drawerOpen.value'), false)
  assert.equal(state.run('canSave.value'), false)
  state.run('openConnectionDetail(connections.value[0])')
  state.run('editDetailConnection()')
  assert.equal(state.run('connectionDetailOpen.value'), true)
  assert.equal(state.run('drawerOpen.value'), false)
  await state.run('validateRow(detailConnection.value)')
  assert.equal(validations, 0)
  assert.equal(state.run('startEdit(connections.value[1])'), true)
  state.run('closeDrawer()')
  failed = false
  assert.equal(await state.run('load()'), true)
  assert.equal(state.run('manifestLoadFailed.value'), false)
  assert.equal(state.run('filteredConnections.value.length'), 2)
  await state.run('editDetailConnection()')
  assert.equal(state.run('drawerOpen.value'), true)
  assert.equal(state.run('canSave.value'), true)
  state.stop()
})

test('row details open the editor with persisted state and status actions refresh data', async () => {
  let saved = {
    uuid: 'docs',
    name: 'Project',
    plugin_key: 'github',
    status: 'active',
    datasource_count: 1
  }
  const patched = []
  const state = page({
    listConnections: async () => [{ ...saved }],
    updateConnection: async (uuid, patch) => {
      assert.equal(uuid, 'docs')
      patched.push(patch)
      saved = { ...saved, ...patch }
      return saved
    }
  })
  await state.run('load()')
  state.run('openConnectionDetail(connections.value[0])')
  assert.equal(state.run('connectionDetailOpen.value'), true)
  assert.equal(state.run('drawerOpen.value'), false)
  assert.equal(state.run('detailConnection.value.name'), 'Project')
  state.run('requestRemoveRow(detailConnection.value)')
  assert.equal(state.run('deleteTarget.value'), null)
  await state.run('toggleDetailConnectionStatus()')
  assert.deepEqual(JSON.parse(JSON.stringify(patched)), [
    { status: 'disabled' }
  ])
  assert.equal(state.run('detailConnection.value.status'), 'disabled')
  await state.run('editDetailConnection()')
  assert.equal(state.run('connectionDetailOpen.value'), false)
  assert.equal(state.run('drawerOpen.value'), true)
  assert.equal(state.run('form.value.name'), 'Project')
  assert.equal(state.run('form.value.status'), 'disabled')
  state.run("form.value.name = 'Draft'")
  state.stop()
})
