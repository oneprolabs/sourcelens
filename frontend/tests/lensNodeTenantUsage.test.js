import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

async function panel(getUsage) {
  const source = await readFile(
    new URL('../src/pages/lens/LensNodeTenantUsagePanel.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const props = vue.reactive({ node: { uuid: 'first' } })
  let unmount
  const context = vm.createContext({
    ...vue,
    defineProps: () => props,
    defineEmits: () => () => {},
    useI18n: () => ({ t: (key) => key }),
    getLensNodeUsage: getUsage,
    onMounted() {},
    onUnmounted: (fn) => {
      unmount = fn
    }
  })
  vm.runInContext(script, context)
  return { run: (code) => vm.runInContext(code, context), props, unmount }
}

test('tenant usage supports paging and retry', async () => {
  const calls = []
  let fail = false
  const view = await panel(async (uuid, page) => {
    calls.push({ uuid, page })
    if (fail) throw new Error('unavailable')
    return { kind: 'shared', count: 21, results: [{ name: `page ${page}` }] }
  })
  await view.run('load()')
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

test('stale usage requests cannot replace a new node or closed panel', async () => {
  const requests = []
  const view = await panel(
    (uuid) => new Promise((resolve) => requests.push({ uuid, resolve }))
  )
  const first = view.run('load()')
  view.props.node = { uuid: 'second' }
  await vue.nextTick()
  requests[1].resolve({ count: 1, results: [{ name: 'second' }] })
  await vue.nextTick()
  requests[0].resolve({ count: 1, results: [{ name: 'first' }] })
  await first
  assert.equal(view.run('rows.value[0].name'), 'second')
  const closing = view.run('load()')
  view.unmount()
  requests[2].resolve({ count: 1, results: [{ name: 'late' }] })
  await closing
  assert.equal(view.run('rows.value[0].name'), 'second')
})

test('an expired usage page returns to the first page', async () => {
  const calls = []
  const view = await panel(async (uuid, page) => {
    calls.push({ uuid, page })
    if (page === 2) throw { response: { status: 404 } }
    return { kind: 'shared', count: 1, results: [{ name: 'remaining' }] }
  })
  view.run('page.value = 2')
  await view.run('load()')
  assert.deepEqual(calls, [
    { uuid: 'first', page: 2 },
    { uuid: 'first', page: 1 }
  ])
  assert.equal(view.run('page.value'), 1)
  assert.equal(view.run('rows.value[0].name'), 'remaining')
  assert.equal(view.run('error.value'), false)
  assert.equal(view.run('loading.value'), false)
})

test('a failed first-page fallback remains retryable without looping', async () => {
  const calls = []
  const view = await panel(async (uuid, page) => {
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

test('an outdated missing page cannot reset the new node page', async () => {
  const requests = []
  const view = await panel(
    (uuid, page) =>
      new Promise((resolve, reject) =>
        requests.push({ uuid, page, resolve, reject })
      )
  )
  view.run('page.value = 2')
  const first = view.run('load()')
  view.props.node = { uuid: 'second' }
  await vue.nextTick()
  requests[1].resolve({ count: 1, results: [{ name: 'second' }] })
  await vue.nextTick()
  requests[0].reject({ response: { status: 404 } })
  await first
  assert.equal(requests.length, 2)
  assert.equal(view.run('rows.value[0].name'), 'second')
  assert.equal(view.run('error.value'), false)
})
