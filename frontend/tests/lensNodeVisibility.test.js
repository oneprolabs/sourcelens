import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

async function panel(getVisibility, options = {}) {
  const source = await readFile(
    new URL('../src/pages/lens/LensNodeVisibilityPanel.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const props = vue.reactive({
    node: { uuid: 'first', enrollment_status: 'approved' },
    refreshVersion: 0
  })
  let unmount
  const events = []
  const context = vm.createContext({
    ...vue,
    defineProps: () => props,
    useI18n: () => ({ t: (key) => key }),
    getLensNodeVisibility: getVisibility,
    getLensNodePolicy:
      options.getPolicy ||
      (async () => ({ mode: 'legacy', version: 0, tenant_ids: [] })),
    saveLensNodePolicy:
      options.savePolicy ||
      (async (_uuid, payload) => ({
        ...payload,
        version: payload.version + 1
      })),
    defineEmits:
      () =>
      (...args) =>
        events.push(args),
    onMounted() {},
    onUnmounted: (fn) => {
      unmount = fn
    }
  })
  vm.runInContext(script, context)
  return {
    run: (code) => vm.runInContext(code, context),
    props,
    unmount,
    events
  }
}

test('visibility loads tenant pages and retries failed requests', async () => {
  const calls = []
  let fail = false
  const view = await panel(async (uuid, page) => {
    calls.push({ uuid, page })
    if (fail) throw new Error('unavailable')
    return { kind: 'shared', count: 21, results: [{ name: `page ${page}` }] }
  })
  await view.run('load()')
  assert.equal(view.run('rows.value[0].name'), 'page 1')
  view.run('changePage(2)')
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(calls.at(-1), { uuid: 'first', page: 2 })
  assert.equal(view.run('rows.value[0].name'), 'page 2')
  fail = true
  await view.run('load()')
  assert.equal(view.run('error.value'), true)
  assert.equal(view.run('rows.value.length'), 0)
  fail = false
  await view.run('load()')
  assert.equal(view.run('error.value'), false)
  assert.equal(view.run('rows.value[0].name'), 'page 2')
})

test('an expired visibility page returns to the first page without losing the draft', async () => {
  const calls = []
  const view = await panel(async (uuid, page) => {
    calls.push({ uuid, page })
    if (page === 2) throw { response: { status: 404 } }
    return {
      kind: 'shared',
      count: 1,
      results: [{ uuid: 'remaining', granted: true }]
    }
  })
  view.run(
    "editing.value = true; policyMode.value = 'whitelist'; selectedIds.value = ['remaining']; page.value = 2"
  )
  await view.run('load()')
  assert.deepEqual(calls, [
    { uuid: 'first', page: 2 },
    { uuid: 'first', page: 1 }
  ])
  assert.equal(view.run('page.value'), 1)
  assert.equal(view.run('rows.value[0].uuid'), 'remaining')
  assert.equal(view.run('editing.value'), true)
  assert.equal(view.run("selectedIds.value.includes('remaining')"), true)
  assert.equal(view.run('error.value'), false)
  assert.equal(view.run('loading.value'), false)
})

test('a missing first visibility page remains retryable and does not loop', async () => {
  const calls = []
  const view = await panel(async (_uuid, page) => {
    calls.push(page)
    throw { response: { status: 404 } }
  })
  view.run('page.value = 2')
  await view.run('load()')
  assert.deepEqual(calls, [2, 1])
  assert.equal(view.run('page.value'), 1)
  assert.equal(view.run('error.value'), true)
  assert.equal(view.run('loading.value'), false)
})

test('a stale missing visibility page cannot reset a new node', async () => {
  const requests = []
  const view = await panel(
    (uuid, page) =>
      new Promise((resolve, reject) =>
        requests.push({ uuid, page, resolve, reject })
      )
  )
  view.run('page.value = 2')
  const old = view.run('load()')
  view.props.node = { uuid: 'second', enrollment_status: 'approved' }
  await vue.nextTick()
  requests[1].resolve({ count: 1, results: [{ uuid: 'new' }] })
  await vue.nextTick()
  requests[0].reject({ response: { status: 404 } })
  await old
  assert.equal(requests.length, 2)
  assert.equal(view.run('rows.value[0].uuid'), 'new')
  assert.equal(view.run('error.value'), false)
})

test('concurrency distinguishes an unlimited node from a missing or invalid value', async () => {
  const view = await panel(async () => ({
    kind: 'shared',
    count: 0,
    results: []
  }))
  assert.equal(view.run('isUnlimitedConcurrency.value'), false)
  assert.equal(view.run('hasConcurrencyLimit.value'), false)
  view.props.node.tenant_concurrency_limit = null
  assert.equal(view.run('isUnlimitedConcurrency.value'), true)
  view.props.node.tenant_concurrency_limit = 6
  assert.equal(view.run('isUnlimitedConcurrency.value'), false)
  assert.equal(view.run('hasConcurrencyLimit.value'), true)
  view.props.node.tenant_concurrency_limit = 0
  assert.equal(view.run('hasConcurrencyLimit.value'), false)
})

test('editing preserves grants across pages and encodes blacklist exclusions', async () => {
  const tenants = Array.from({ length: 101 }, (_, index) => ({
    uuid: `tenant-${index}`,
    granted: index !== 100
  }))
  let submitted
  const view = await panel(
    async (_uuid, page, pageSize = 20) => ({
      kind: 'shared',
      count: tenants.length,
      results: tenants.slice((page - 1) * pageSize, page * pageSize)
    }),
    {
      savePolicy: async (_uuid, payload) => {
        submitted = payload
        return { version: 1 }
      }
    }
  )
  await view.run('load()')
  await view.run("beginEdit('blacklist')")
  assert.equal(view.run('selectedIds.value.length'), 1)
  view.run("toggleTenant('tenant-3')")
  await view.run('savePolicy()')
  assert.equal(submitted.mode, 'blacklist')
  assert.deepEqual([...submitted.tenant_ids].sort(), ['tenant-100', 'tenant-3'])
  assert.equal(submitted.tenant_snapshot.length, 101)
})

test('policy loading and saving cannot be interrupted by paging or selection', async () => {
  let resolvePolicy
  let resolveSave
  const view = await panel(
    async () => ({
      kind: 'shared',
      count: 21,
      results: [{ uuid: 'tenant-1', granted: true }]
    }),
    {
      getPolicy: () => new Promise((resolve) => (resolvePolicy = resolve)),
      savePolicy: () => new Promise((resolve) => (resolveSave = resolve))
    }
  )
  await view.run('load()')
  const editing = view.run("beginEdit('whitelist')")
  view.run('changePage(2)')
  assert.equal(view.run('page.value'), 1)
  resolvePolicy({ version: 0 })
  await editing
  assert.equal(view.run('editing.value'), true)
  const saving = view.run('savePolicy()')
  view.run('changePage(2)')
  view.run("toggleTenant('tenant-1')")
  assert.equal(view.run('page.value'), 1)
  assert.equal(view.run("selectedIds.value.includes('tenant-1')"), true)
  resolveSave({ version: 1 })
  await saving
  assert.equal(view.run('editing.value'), false)
  assert.equal(view.run('saving.value'), false)
})

test('the current policy mode survives reload and canceling a draft', async () => {
  const view = await panel(async () => ({
    kind: 'shared',
    policy_mode: 'blacklist',
    count: 1,
    results: [{ uuid: 'tenant-1', granted: true }]
  }))
  await view.run('load()')
  assert.equal(view.run('policyMode.value'), 'blacklist')
  await view.run("beginEdit('whitelist')")
  assert.equal(view.run('policyMode.value'), 'whitelist')
  view.run('cancelEdit()')
  assert.equal(view.run('policyMode.value'), 'blacklist')
})

test('blacklist checks mark excluded tenants and switching modes updates visibility', async () => {
  const view = await panel(async () => ({
    kind: 'shared',
    count: 2,
    results: [
      { uuid: 'allowed', granted: true },
      { uuid: 'excluded', granted: false }
    ]
  }))
  await view.run('load()')
  await view.run("beginEdit('blacklist')")
  assert.equal(view.run("isTenantSelected({uuid: 'excluded'})"), true)
  assert.equal(view.run("isTenantVisible({uuid: 'excluded'})"), false)
  assert.equal(view.run("isTenantVisible({uuid: 'allowed'})"), true)
  await view.run("beginEdit('whitelist')")
  assert.equal(view.run("isTenantVisible({uuid: 'excluded'})"), true)
  assert.equal(view.run("isTenantVisible({uuid: 'allowed'})"), false)
})

test('the draft identifies previously granted tenants that will lose access across pages', async () => {
  const tenants = Array.from({ length: 21 }, (_, index) => ({
    uuid: `tenant-${index}`,
    name: `Tenant ${index}`,
    granted: index !== 1
  }))
  const view = await panel(async (_uuid, page, pageSize = 20) => ({
    kind: 'shared',
    count: tenants.length,
    results: tenants.slice((page - 1) * pageSize, page * pageSize)
  }))
  await view.run('load()')
  await view.run("beginEdit('whitelist')")
  assert.equal(view.run('removedTenants.value.length'), 0)
  view.run("toggleTenant('tenant-20')")
  view.run("toggleTenant('tenant-1')")
  assert.deepEqual(
    [...view.run('removedTenants.value.map(tenant => tenant.name)')],
    ['Tenant 20']
  )
  view.run("toggleTenant('tenant-20')")
  assert.equal(view.run('removedTenants.value.length'), 0)
  view.run("beginEdit('blacklist')")
  assert.equal(view.run('removedTenants.value.length'), 20)
  view.run('cancelEdit()')
  assert.equal(view.run('removedTenants.value.length'), 0)
})

test('empty visibility warning reflects the complete draft across pages and modes', async () => {
  const tenants = Array.from({ length: 21 }, (_, index) => ({
    uuid: `tenant-${index}`,
    granted: index === 20
  }))
  const view = await panel(async (_uuid, page, pageSize = 20) => ({
    kind: 'shared',
    count: tenants.length,
    results: tenants.slice((page - 1) * pageSize, page * pageSize)
  }))
  await view.run('load()')
  await view.run("beginEdit('whitelist')")
  assert.equal(view.run('noVisibleTenants.value'), false)
  view.run("toggleTenant('tenant-20')")
  assert.equal(view.run('noVisibleTenants.value'), true)
  await view.run("beginEdit('blacklist')")
  assert.equal(view.run('noVisibleTenants.value'), false)
  for (const tenant of tenants) view.run(`toggleTenant('${tenant.uuid}')`)
  assert.equal(view.run('noVisibleTenants.value'), true)
  view.run('cancelEdit()')
  assert.equal(view.run('noVisibleTenants.value'), false)
})

test('a late save cannot unlock another save after switching away and back', async () => {
  const saves = []
  const view = await panel(
    async () => ({
      kind: 'shared',
      count: 1,
      results: [{ uuid: 'tenant-1', granted: true }]
    }),
    {
      savePolicy: () => new Promise((resolve) => saves.push(resolve))
    }
  )
  await view.run('load()')
  await view.run("beginEdit('whitelist')")
  const oldSave = view.run('savePolicy()')

  view.props.node = { uuid: 'second', enrollment_status: 'approved' }
  await vue.nextTick()
  view.props.node = { uuid: 'first', enrollment_status: 'approved' }
  await vue.nextTick()
  await new Promise((resolve) => setImmediate(resolve))
  await view.run("beginEdit('blacklist')")
  const newSave = view.run('savePolicy()')
  assert.equal(saves.length, 2)

  saves[0]({ version: 1 })
  await oldSave
  assert.equal(view.run('saving.value'), true)
  view.run("toggleTenant('tenant-1')")
  assert.equal(view.run('selectedIds.value.length'), 0)

  saves[1]({ version: 1 })
  await newSave
  assert.equal(view.run('saving.value'), false)
})

test('a save is handed to the node list before the drawer reload finishes', async () => {
  let resolveReload
  let requests = 0
  const view = await panel(() => {
    requests += 1
    if (requests === 3)
      return new Promise((resolve) => (resolveReload = resolve))
    return Promise.resolve({
      kind: 'shared',
      count: 1,
      results: [{ uuid: 'tenant-1', granted: true }]
    })
  })
  await view.run('load()')
  await view.run("beginEdit('whitelist')")
  const saving = view.run('savePolicy()')
  assert.equal(view.events.length, 1)
  assert.equal(view.events[0][0], 'save-started')
  await view.events[0][1]
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(typeof resolveReload, 'function')
  resolveReload({ kind: 'shared', count: 0, results: [] })
  await saving
})

test('a reopened visibility panel refreshes when an earlier save completes', async () => {
  let granted = true
  const view = await panel(async () => ({
    kind: 'shared',
    count: 1,
    results: [{ uuid: 'tenant-1', granted }]
  }))
  await view.run('load()')
  assert.equal(view.run('rows.value[0].granted'), true)
  granted = false
  view.props.refreshVersion += 1
  await vue.nextTick()
  await new Promise(setImmediate)
  assert.equal(view.run('rows.value[0].granted'), false)
})

test('an earlier save does not replace an active draft', async () => {
  let granted = true
  const view = await panel(async () => ({
    kind: 'shared',
    count: 1,
    results: [{ uuid: 'tenant-1', granted }]
  }))
  await view.run('load()')
  await view.run("beginEdit('whitelist')")
  granted = false
  view.props.refreshVersion += 1
  await vue.nextTick()
  assert.equal(view.run('rows.value[0].granted'), true)
  view.run('cancelEdit()')
  await new Promise(setImmediate)
  assert.equal(view.run('rows.value[0].granted'), false)
})

test('a deferred refresh runs if loading an edit fails', async () => {
  let rejectPolicy
  let granted = true
  const view = await panel(
    async () => ({
      kind: 'shared',
      count: 1,
      results: [{ uuid: 'tenant-1', granted }]
    }),
    { getPolicy: () => new Promise((_, reject) => (rejectPolicy = reject)) }
  )
  await view.run('load()')
  const editing = view.run("beginEdit('whitelist')")
  granted = false
  view.props.refreshVersion += 1
  await vue.nextTick()
  rejectPolicy(new Error('unavailable'))
  await editing
  await new Promise(setImmediate)
  assert.equal(view.run('rows.value[0].granted'), false)
})

test('late responses do not overwrite another node or a closed panel', async () => {
  const requests = []
  const view = await panel(
    (uuid) => new Promise((resolve) => requests.push({ uuid, resolve }))
  )
  const first = view.run('load()')
  view.props.node = { uuid: 'second' }
  await vue.nextTick()
  requests[1].resolve({
    kind: 'private',
    count: 1,
    results: [{ name: 'second' }]
  })
  await vue.nextTick()
  requests[0].resolve({
    kind: 'shared',
    count: 1,
    results: [{ name: 'first' }]
  })
  await first
  assert.equal(view.run('rows.value[0].name'), 'second')
  const closing = view.run('load()')
  view.unmount()
  requests[2].resolve({ kind: 'shared', count: 1, results: [{ name: 'late' }] })
  await closing
  assert.equal(view.run('rows.value[0].name'), 'second')
})
