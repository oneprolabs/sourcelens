import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, ref } from 'vue'

test('tenant list retains its error until a failed request is successfully retried', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformTenants.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let request
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({}),
    useEnterTenant: () => ({}),
    useRoute: () => ({ query: {} }),
    onMounted() {},
    getPlatformTenants: () =>
      new Promise((resolve, reject) => {
        request = { resolve, reject }
      })
  })
  vm.runInContext(script, context)
  vm.runInContext("tenants.value = [{ name: 'existing' }]", context)

  const first = vm.runInContext('fetchTenants()', context)
  request.reject(new Error('unavailable'))
  await first
  assert.equal(
    vm.runInContext('error.value', context),
    'management.platformTenantsLoadFailed'
  )
  assert.equal(vm.runInContext('tenants.value.length', context), 1)

  const retry = vm.runInContext('fetchTenants()', context)
  assert.equal(vm.runInContext('loading.value', context), true)
  assert.equal(
    vm.runInContext('error.value', context),
    'management.platformTenantsLoadFailed'
  )
  request.resolve({ results: [{ name: 'fresh' }] })
  await retry
  assert.equal(vm.runInContext('error.value', context), '')
  assert.equal(vm.runInContext('tenants.value[0].name', context), 'fresh')
  assert.equal(vm.runInContext('loading.value', context), false)
})

test('tenant selection follows page and filter changes, and a conflict reloads without repeating the operation', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformTenants.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const requests = []
  const errors = []
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showError: (message) => errors.push(message) }),
    useEnterTenant: () => ({}),
    useRoute: () => ({ query: {} }),
    onMounted() {},
    updatePlatformTenantStatuses: async (payload) => {
      requests.push(payload)
      throw { response: { status: 409 } }
    },
    getPlatformTenants: async () => ({
      results: [{ uuid: 'one', name: 'One', status: 'suspended' }]
    })
  })
  vm.runInContext(script, context)
  vm.runInContext(
    `tenants.value = [
      { uuid: 'one', name: 'One', status: 'active' },
      { uuid: 'two', name: 'Two', status: 'pending' }
    ]; pageSize.value = 1; selectPage(true); page.value = 2; selectPage(true)`,
    context
  )
  assert.deepEqual(
    [...vm.runInContext('selectedIds.value', context)],
    ['one', 'two']
  )
  vm.runInContext('selectPage(false)', context)
  assert.deepEqual([...vm.runInContext('selectedIds.value', context)], ['one'])
  vm.runInContext('openBulk("suspend")', context)
  await vm.runInContext('submitBulk()', context)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].tenants[0].status, 'active')
  assert.equal(vm.runInContext('tenants.value[0].status', context), 'suspended')
  assert.equal(vm.runInContext('selectedIds.value.length', context), 0)
  assert.equal(errors[0], 'management.tenantBulk.changed')
  vm.runInContext(
    "selectedIds.value = ['one']; searchInput.value = 'one'; onSearchInput()",
    context
  )
  assert.equal(vm.runInContext('selectedIds.value.length', context), 0)
})

test('single tenant status action uses the reviewed row and leaves other selections intact', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformTenants.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const requests = []
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    useEnterTenant: () => ({}),
    useRoute: () => ({ query: {} }),
    onMounted() {},
    updatePlatformTenantStatuses: async (payload) => {
      requests.push(payload)
      return { changed: 1, skipped: 0 }
    },
    getPlatformTenants: async () => ({ results: [] })
  })
  vm.runInContext(script, context)
  vm.runInContext(
    `tenants.value = [
      { uuid: 'one', name: 'One', status: 'active', updated_at: 'v1' },
      { uuid: 'two', name: 'Two', status: 'active', updated_at: 'v2' }
    ]; selectedIds.value = ['one', 'two']; openSingleStatus(tenants.value[0])`,
    context
  )
  assert.equal(vm.runInContext('bulkAction.value', context), 'suspend')
  assert.equal(vm.runInContext('singleStatusTenant.value.name', context), 'One')
  await vm.runInContext('submitBulk()', context)
  assert.deepEqual(JSON.parse(JSON.stringify(requests[0])), {
    action: 'suspend',
    tenants: [{ uuid: 'one', status: 'active', updated_at: 'v1' }]
  })
  assert.deepEqual([...vm.runInContext('selectedIds.value', context)], ['two'])

  vm.runInContext(
    `openSingleStatus({ uuid: 'pending', status: 'pending' })`,
    context
  )
  assert.equal(vm.runInContext('bulkAction.value', context), '')

  vm.runInContext(
    `openSingleStatus({ uuid: 'one', name: 'One', status: 'suspended', updated_at: 'v3' })`,
    context
  )
  assert.equal(vm.runInContext('bulkAction.value', context), 'activate')
  vm.runInContext('closeStatusConfirmation()', context)
  await vm.runInContext('submitBulk()', context)
  assert.equal(requests.length, 1)
})

test('single tenant status conflict refreshes without retrying or clearing other selections', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Platform/PlatformTenants.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  let calls = 0
  const errors = []
  const context = vm.createContext({
    computed,
    ref,
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showError: (message) => errors.push(message) }),
    useEnterTenant: () => ({}),
    useRoute: () => ({ query: {} }),
    onMounted() {},
    updatePlatformTenantStatuses: async () => {
      calls++
      throw { response: { status: 409 } }
    },
    getPlatformTenants: async () => ({
      results: [{ uuid: 'one', status: 'suspended' }]
    })
  })
  vm.runInContext(script, context)
  vm.runInContext(
    `selectedIds.value = ['one', 'two'];
    openSingleStatus({ uuid: 'one', name: 'One', status: 'active', updated_at: 'v1' })`,
    context
  )
  await vm.runInContext('submitBulk()', context)
  assert.equal(calls, 1)
  assert.deepEqual(errors, ['management.tenantBulk.changed'])
  assert.equal(vm.runInContext('tenants.value[0].status', context), 'suspended')
  assert.deepEqual([...vm.runInContext('selectedIds.value', context)], ['two'])
  assert.equal(vm.runInContext('bulkAction.value', context), '')
})
