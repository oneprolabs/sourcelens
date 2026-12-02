import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, effectScope, nextTick, reactive, ref, watch } from 'vue'
import { runRequestFailureMessage } from '../src/utils/runFailureMessages.js'

const flush = async () => {
  await new Promise(setImmediate)
  await nextTick()
}

async function createDrawer() {
  const source = await readFile(
    new URL('../src/pages/lens/LensNodeFormDrawer.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const props = reactive({
    show: true,
    mode: 'create',
    node: null,
    settings: []
  })
  const requests = [],
    emitted = [],
    timers = new Map()
  let timerId = 0,
    resolveCreate,
    rejectCreate
  const context = vm.createContext({
    computed,
    ref,
    watch,
    defineProps: () => props,
    defineEmits: () => (event) => emitted.push(event),
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    createLensNode: () =>
      new Promise((resolve, reject) => {
        resolveCreate = resolve
        rejectCreate = reject
      }),
    getLensNode: (uuid) =>
      new Promise((resolve, reject) =>
        requests.push({ uuid, resolve, reject })
      ),
    updateLensNode: async () => {},
    runRequestFailureMessage,
    lensNodeComposeSettings: () => ({}),
    buildLensNodeCompose: () => '',
    useComposeClipboard: () => ({
      copied: ref(false),
      copy() {},
      download() {}
    }),
    setTimeout: (callback) => {
      const id = ++timerId
      timers.set(id, callback)
      return id
    },
    clearTimeout: (id) => timers.delete(id)
  })
  const scope = effectScope()
  scope.run(() => vm.runInContext(script, context))
  return {
    context,
    emitted,
    props,
    requests,
    resolveCreate: (value) => resolveCreate(value),
    rejectCreate: (error) => rejectCreate(error),
    runTimer: () => {
      const [id, callback] = timers.entries().next().value
      timers.delete(id)
      callback()
    },
    stop: () => scope.stop()
  }
}

test('creation protects the one-time token and starts only one request', async () => {
  const drawer = await createDrawer()
  const { context, emitted } = drawer
  const first = vm.runInContext('createNode()', context)
  await vm.runInContext('createNode()', context)
  vm.runInContext('requestClose()', context)
  assert.deepEqual(emitted, [])
  drawer.resolveCreate({ uuid: 'one', name: 'lensnode', token: 'test' })
  await first
  await flush()
  assert.deepEqual(emitted, ['done'])
  assert.equal(drawer.requests.length, 1)
  vm.runInContext('requestClose()', context)
  assert.deepEqual(emitted, ['done', 'close'])
  drawer.stop()
})

test('node creation failure preserves the name and hides backend details', async () => {
  const drawer = await createDrawer()
  const { context, emitted } = drawer
  vm.runInContext("name.value = 'Test node'", context)
  const creation = vm.runInContext('createNode()', context)
  drawer.rejectCreate(new Error('PRIVATE_NODE_TOKEN at /private/config'))
  await creation
  assert.equal(
    vm.runInContext('formError.value', context),
    'lensAdmin.messages.saveFailed'
  )
  assert.equal(vm.runInContext('name.value', context), 'Test node')
  assert.equal(vm.runInContext('creating.value', context), false)
  assert.deepEqual(emitted, [])
  drawer.stop()
})

test('polling reflects node state, retries errors and ignores stale results', async () => {
  const drawer = await createDrawer()
  const { context, requests, props } = drawer
  const creation = vm.runInContext('createNode()', context)
  drawer.resolveCreate({ uuid: 'one', token: 'test' })
  await creation
  await flush()
  requests[0].resolve({ last_authenticated_at: 'now' })
  await flush()
  assert.deepEqual(
    Array.from(
      vm.runInContext('enrollmentSteps.value', context),
      (step) => step.complete
    ),
    [true, true, false, false]
  )
  drawer.runTimer()
  requests[1].reject(new Error('unavailable'))
  await flush()
  assert.equal(vm.runInContext('statusError.value', context), true)
  drawer.runTimer()
  requests[2].resolve({
    last_authenticated_at: 'now',
    last_heartbeat_at: 'now',
    status: 'online'
  })
  await flush()
  assert.equal(vm.runInContext('statusError.value', context), false)
  assert.deepEqual(
    Array.from(
      vm.runInContext('enrollmentSteps.value', context),
      (step) => step.complete
    ),
    [true, true, true, true]
  )
  drawer.runTimer()
  props.show = false
  await nextTick()
  requests[3].resolve({ status: 'offline' })
  await flush()
  assert.equal(vm.runInContext('enrollmentNode.value', context), null)
  drawer.stop()
})
