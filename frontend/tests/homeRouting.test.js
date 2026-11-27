import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileStyle, parse } from '@vue/compiler-sfc'
import * as vue from 'vue'

async function home(options = {}) {
  const source = await readFile(
    new URL('../src/pages/Home.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  let mounted
  const router = options.router || { replace() {}, push() {} }
  const state = {
    ...vue,
    onMounted: (callback) => {
      mounted = callback
    },
    useRouter: () => router,
    useUserStore: () => ({
      user: options.user || {},
      userHasFeature: options.userHasFeature || (() => false)
    }),
    listAssistants: options.listAssistants || (async () => []),
    readRecentChat: () => null,
    pickRecentAssistant: options.pickRecentAssistant || ((items) => items[0]),
    setTimeout,
    clearTimeout
  }
  const context = vm.createContext(state)
  vm.runInContext(script, context)
  await mounted()
  return { context, run: (code) => vm.runInContext(code, context) }
}

test('home enters the recent assistant when the list has one', async () => {
  const routes = []
  await home({
    listAssistants: async () => [{ slug: 'docs' }],
    router: { replace: (path) => routes.push(path), push() {} }
  })
  assert.deepEqual(routes, ['/lens/assistants/docs/chat'])
})

test('home distinguishes an empty assistant list from an admin guide', async () => {
  const { run } = await home({
    listAssistants: async () => [],
    userHasFeature: (feature) => feature === 'admin_console'
  })
  assert.equal(run('state.value'), 'empty')
  assert.equal(run('variant.value'), 'admin')
})

test('home exposes a retryable error and clears it after a successful retry', async () => {
  let calls = 0
  const { run } = await home({
    listAssistants: async () => {
      calls += 1
      if (calls === 1) throw new Error('offline')
      return []
    }
  })
  assert.equal(run('state.value'), 'error')
  await run('loadAssistants()')
  assert.equal(run('state.value'), 'empty')
  assert.equal(calls, 2)
})

test('home dark background applies to the home shell rather than the document root', async () => {
  const source = await readFile(
    new URL('../src/pages/Home.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const css = compileStyle({
    source: descriptor.styles[0].content,
    id: 'data-v-home',
    scoped: true
  }).code
  assert.match(css, /:root\[data-theme='dark'\] \.home-shell\s*\{/)
  assert.doesNotMatch(css, /:root\[data-theme='dark'\]\s*\{/)
})
