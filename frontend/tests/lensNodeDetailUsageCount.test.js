import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

async function drawer(getUsage) {
  const source = await readFile(
    new URL('../src/pages/lens/LensNodeDetailDrawer.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const props = vue.reactive({ show: false, node: null })
  const scope = vue.effectScope()
  const context = vm.createContext({
    ...vue,
    defineProps: () => props,
    defineEmits: () => () => {},
    useI18n: () => ({ t: (key) => key, locale: vue.ref('zh-CN') }),
    useShortDateTime: () => () => '',
    getLensNodeUsage: getUsage,
    onUnmounted: () => {}
  })
  scope.run(() => vm.runInContext(script, context))
  return { props, run: (code) => vm.runInContext(code, context), scope }
}

test('drawer loads the tenant usage count on open and ignores stale responses', async () => {
  const requests = []
  const view = await drawer(
    (uuid) => new Promise((resolve) => requests.push({ uuid, resolve }))
  )
  view.props.node = { uuid: 'first' }
  view.props.show = true
  await vue.nextTick()
  assert.equal(requests[0].uuid, 'first')
  view.props.node = { uuid: 'second' }
  await vue.nextTick()
  assert.equal(requests[1].uuid, 'second')
  requests[1].resolve({ count: 2 })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(view.run('usageCount.value'), 2)
  requests[0].resolve({ count: 9 })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(view.run('usageCount.value'), 2)
  view.props.show = false
  await vue.nextTick()
  assert.equal(view.run('usageCount.value'), null)
  view.scope.stop()
})

test('opening usage tab supersedes the initial count and failures do not invent zero', async () => {
  const requests = []
  const view = await drawer(
    () => new Promise((resolve, reject) => requests.push({ resolve, reject }))
  )
  view.props.node = { uuid: 'first' }
  view.props.show = true
  await vue.nextTick()
  view.run('setUsageCount(4)')
  requests[0].resolve({ count: 2 })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(view.run('usageCount.value'), 4)
  view.props.node = { uuid: 'second' }
  await vue.nextTick()
  requests[1].reject(new Error('unavailable'))
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(view.run('usageCount.value'), null)
  view.scope.stop()
})

test('malformed usage counts stay unavailable', async () => {
  const requests = []
  const view = await drawer(
    () => new Promise((resolve) => requests.push({ resolve }))
  )
  view.props.node = { uuid: 'first' }
  view.props.show = true
  await vue.nextTick()
  requests[0].resolve({ count: null })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(view.run('usageCount.value'), null)
  view.scope.stop()
})

test('drawer opens the requested tab and resets on the next ordinary open', async () => {
  const view = await drawer(async () => ({ count: 0 }))
  view.props.node = { uuid: 'first' }
  view.props.initialTab = 'visibility'
  view.props.show = true
  await vue.nextTick()
  assert.equal(view.run('activeTab.value'), 'visibility')
  view.props.show = false
  await vue.nextTick()
  view.props.initialTab = 'overview'
  view.props.show = true
  await vue.nextTick()
  assert.equal(view.run('activeTab.value'), 'overview')
  view.scope.stop()
})
