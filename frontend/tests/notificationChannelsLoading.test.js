import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

async function loader() {
  const source = await readFile(
    new URL('../src/admin/pages/Notifications/Channels.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('let loadRequestId = 0')
  const end = source.indexOf('\nasync function submitForm()', start)
  const requests = []
  const context = vm.createContext({
    notificationsAdminApi: {
      getChannels: () =>
        new Promise((resolve, reject) => requests.push({ resolve, reject }))
    },
    loading: { value: false },
    loadError: { value: '' },
    list: { value: [] },
    currentPage: { value: 3 },
    totalPages: { value: 1 },
    normalizeConfig: (config) => config || {},
    t: (key) => key
  })
  vm.runInContext(source.slice(start, end), context)
  return { context, requests }
}

test('channel refresh ignores older failures and keeps the latest list', async () => {
  const { context, requests } = await loader()
  const old = vm.runInContext('loadList()', context)
  const current = vm.runInContext('loadList()', context)
  requests[1].resolve({ results: [{ uuid: 'new' }] })
  await current
  requests[0].reject(new Error('old failure'))
  await old
  assert.equal(context.list.value[0].uuid, 'new')
  assert.equal(context.loadError.value, '')
  assert.equal(context.loading.value, false)
  assert.equal(context.currentPage.value, 1)
})

test('channel load failure shows an error and a retry restores data', async () => {
  const { context, requests } = await loader()
  const first = vm.runInContext('loadList()', context)
  requests[0].reject(new Error('PRIVATE_PROVIDER_CONFIG at /private/transport'))
  await first
  assert.equal(context.loadError.value, 'notificationManagement.loadFailed')
  assert.equal(context.list.value.length, 0)
  const retry = vm.runInContext('loadList()', context)
  requests[1].resolve({ results: [{ uuid: 'restored' }] })
  await retry
  assert.equal(context.loadError.value, '')
  assert.equal(context.list.value[0].uuid, 'restored')
})
