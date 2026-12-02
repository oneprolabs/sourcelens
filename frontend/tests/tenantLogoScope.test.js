import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { nextTick, reactive, ref, watch } from 'vue'

test('late tenant logo responses cannot replace the current identity', async () => {
  const source = await readFile(
    new URL('../src/composables/useTenantLogo.js', import.meta.url),
    'utf8'
  )
  const requests = []
  const revoked = []
  const user = reactive({ userInfo: { id: 1, tenant: { uuid: 'a' } } })
  let dispose
  const context = vm.createContext({
    ref,
    watch,
    useUserStore: () => user,
    getTenantLogo: () => new Promise((resolve) => requests.push(resolve)),
    onBeforeUnmount: (callback) => (dispose = callback),
    URL: {
      createObjectURL: (image) => image.name,
      revokeObjectURL: (value) => revoked.push(value)
    }
  })
  vm.runInContext(
    source.replace(/^import .*\n/gm, '').replace('export function', 'function'),
    context
  )
  const logo = vm.runInContext('useTenantLogo()', context)
  user.userInfo.tenant.uuid = 'b'
  await nextTick()
  requests[1]({ size: 1, name: 'blob:b' })
  await nextTick()
  requests[0]({ size: 1, name: 'blob:a' })
  await nextTick()
  assert.equal(logo.value, 'blob:b')
  dispose()
  assert.deepEqual(revoked, ['blob:b'])
})
