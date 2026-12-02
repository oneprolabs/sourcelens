import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

async function setup({ readonly = false, loadError = '', load } = {}) {
  const source = await readFile(
    new URL('../src/pages/lens/DataSources.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('onMounted(async () => {')
  const end = source.indexOf('\nonBeforeUnmount(', start)
  let mount
  let opened = 0
  let current = true
  const route = {
    path: '/management/lens/datasources',
    query: { create: '1', filter: 'mine' },
    hash: ''
  }
  const context = vm.createContext({
    onMounted: (fn) => (mount = fn),
    document: { addEventListener() {} },
    handleVisibilityChange() {},
    load: load || (async () => {}),
    route,
    router: {
      async replace(location) {
        route.query = Object.fromEntries(
          Object.entries(location.query).filter(
            ([, value]) => value !== undefined
          )
        )
      }
    },
    isCurrentDataSourcePage: () => current,
    readonly: { value: readonly },
    loadError: { value: loadError },
    pageActive: true,
    props: { embedded: false },
    startCreate: () => opened++
  })
  vm.runInContext(source.slice(start, end), context)
  return {
    mount: () => mount(),
    route,
    get opened() {
      return opened
    },
    leave: () => (current = false)
  }
}

test('overview shortcut opens creation once and preserves other query parameters', async () => {
  const page = await setup()
  await page.mount()
  assert.equal(page.opened, 1)
  assert.deepEqual(page.route.query, { filter: 'mine' })
  await page.mount()
  assert.equal(page.opened, 1)
})

test('shortcut does not open creation for readonly, failed loads or a departed page', async () => {
  for (const settings of [{ readonly: true }, { loadError: 'unavailable' }]) {
    const page = await setup(settings)
    await page.mount()
    assert.equal(page.opened, 0)
    assert.equal(page.route.query.create, undefined)
  }
  let release
  const page = await setup({
    load: () => new Promise((resolve) => (release = resolve))
  })
  const pending = page.mount()
  page.leave()
  release()
  await pending
  assert.equal(page.opened, 0)
})
