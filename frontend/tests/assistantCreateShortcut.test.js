import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

const assistantsPage = new URL(
  '../src/pages/lens/Assistants.vue',
  import.meta.url
)

async function setup({ readonly = false, listError = '', load } = {}) {
  const source = await readFile(assistantsPage, 'utf8')
  const start = source.indexOf('onMounted(async () => {')
  const end = source.indexOf('\nonBeforeUnmount(', start)
  let mount
  let opened = 0
  let openedConnection = ''
  const route = {
    path: '/management/lens/assistants',
    query: {
      create: '1',
      connection: 'requested-connection',
      filter: 'mine'
    },
    hash: '#create'
  }
  const requestedConnectionRef = { value: '' }
  const context = vm.createContext({
    onMounted: (fn) => (mount = fn),
    window: { addEventListener() {} },
    refreshModelsAfterSettings() {},
    load: load || (async () => {}),
    props: { embedded: false },
    route,
    router: {
      async replace(location) {
        route.query = Object.fromEntries(
          Object.entries(location.query).filter(
            ([, value]) => value !== undefined
          )
        )
        route.hash = location.hash
      }
    },
    readonly: { value: readonly },
    listError: { value: listError },
    requestedConnectionRef,
    startCreate: async () => {
      opened++
      openedConnection = requestedConnectionRef.value
    }
  })
  vm.runInContext(source.slice(start, end), context)
  return {
    mount: () => mount(),
    route,
    get opened() {
      return opened
    },
    get openedConnection() {
      return openedConnection
    }
  }
}

test('connection shortcut opens creation once and preserves other query parameters', async () => {
  const page = await setup()
  await page.mount()
  assert.equal(page.opened, 1)
  assert.equal(page.openedConnection, 'requested-connection')
  assert.deepEqual(page.route.query, { filter: 'mine' })
  assert.equal(page.route.hash, '#create')
})

test('connection shortcut does not open creation for readonly or failed loads', async () => {
  for (const settings of [{ readonly: true }, { listError: 'unavailable' }]) {
    const page = await setup(settings)
    await page.mount()
    assert.equal(page.opened, 0)
    assert.equal(page.route.query.create, undefined)
    assert.equal(page.route.query.connection, undefined)
  }
})

test('requested connection only preselects a visible connection and falls back to default', async () => {
  const source = await readFile(assistantsPage, 'utf8')
  const block = source.match(
    /function resolveRuntimeConnectionRef\([^]*?\n}\n/
  )[0]
  const context = vm.createContext({
    runtimeConnections: {
      value: [
        { ref: 'visible', default: false },
        { ref: 'default-connection', default: true }
      ]
    }
  })
  vm.runInContext(block, context)
  const resolve = (preferred) =>
    vm.runInContext(`resolveRuntimeConnectionRef(${JSON.stringify(preferred)})`, context)
  assert.equal(resolve('visible'), 'visible')
  assert.equal(resolve('missing'), 'default-connection')
  assert.equal(resolve(''), 'default-connection')
  context.runtimeConnections.value = []
  assert.equal(resolve('visible'), '')
})
