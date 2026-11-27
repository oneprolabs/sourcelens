import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, ref } from 'vue'

test('platform key failure hides stale operations until the newest retry succeeds', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformApiKeys.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const requests = []
  let actions = 0
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({}),
    onMounted() {},
    onBeforeUnmount() {},
    getPlatformApiKeys: (params) =>
      new Promise((resolve, reject) =>
        requests.push({ params, resolve, reject })
      ),
    platformApiKeyAction: () => actions++,
    window: { confirm: () => true }
  })
  vm.runInContext(script, context)
  vm.runInContext(
    "rows.value = [{ uuid: 'old', name: 'Old' }]; selectedKeys.value = ['old']; search.value = 'filtered'",
    context
  )
  const failure = vm.runInContext('fetchKeys()', context)
  assert.equal(vm.runInContext('selectedKeys.value.length', context), 0)
  requests[0].reject(new Error('unavailable'))
  await failure
  assert.equal(
    vm.runInContext('error.value', context),
    'management.apiKeyLoadFailed'
  )
  vm.runInContext("selectedKeys.value = ['old']; openBulk('revoke')", context)
  await vm.runInContext("forceAction(rows.value[0], 'revoke')", context)
  assert.equal(vm.runInContext('bulkAction.value', context), '')
  assert.equal(actions, 0)

  const older = vm.runInContext('fetchKeys()', context)
  const retry = vm.runInContext('fetchKeys()', context)
  assert.equal(requests[2].params.search, 'filtered')
  assert.equal(
    vm.runInContext('error.value', context),
    'management.apiKeyLoadFailed'
  )
  requests[2].resolve({ results: [{ uuid: 'fresh' }], count: 1 })
  await retry
  requests[1].reject(new Error('late failure'))
  await older
  assert.equal(vm.runInContext('error.value', context), '')
  assert.equal(vm.runInContext('rows.value[0].uuid', context), 'fresh')
  assert.equal(vm.runInContext('loading.value', context), false)
})
