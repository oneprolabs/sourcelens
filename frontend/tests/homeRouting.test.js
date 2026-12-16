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
  let unmount
  const router = options.router || { replace() {}, push() {} }
  const user = options.user === null ? null : options.user || {}
  const state = {
    ...vue,
    onMounted: (callback) => {
      mounted = callback
    },
    onBeforeUnmount: (callback) => {
      unmount = callback
    },
    useI18n: () => ({ t: (key) => key }),
    useRouter: () => router,
    useUserStore: () => ({
      user,
      userHasFeature: options.userHasFeature || (() => false),
      checkAuth: options.checkAuth
    }),
    useLensStore: () => ({
      stageWorkspaceEntry: options.stageWorkspaceEntry || (() => () => {})
    }),
    listWorkspaceAssistants: options.listAssistants || (async () => []),
    readRecentChat: () => null,
    pickRecentAssistant: options.pickRecentAssistant || ((items) => items[0]),
    setTimeout: options.setTimeout || setTimeout,
    clearTimeout: options.clearTimeout || clearTimeout
  }
  const context = vm.createContext(state)
  vm.runInContext(script, context)
  const pending = mounted()
  if (options.waitForLoad !== false) await pending
  return {
    pending,
    unmount: () => unmount(),
    run: (code) => vm.runInContext(code, context)
  }
}

test('home enters the recent assistant when the list has one', async () => {
  const routes = []
  await home({
    listAssistants: async () => [{ slug: 'docs' }],
    router: { replace: (path) => routes.push(path), push() {} }
  })
  assert.deepEqual(routes, ['/lens/assistants/docs/chat'])
})

test('home stages the same workspace list for chat and skips disabled landing targets', async () => {
  const user = { id: 42 }
  const rows = [{ slug: 'disabled', is_enabled: false }, { slug: 'active' }]
  const events = []
  await home({
    user,
    listAssistants: async () => rows,
    stageWorkspaceEntry: (viewer, delegation, slug, list) => {
      assert.equal(viewer, user)
      assert.equal(delegation, undefined)
      assert.equal(list, rows)
      events.push(slug)
      return () => events.push('discard')
    },
    router: { replace: (path) => events.push(path) }
  })
  assert.deepEqual(events, [
    'active',
    '/lens/assistants/active/chat',
    'discard'
  ])
})

test('home retries a temporary profile failure before reading assistants', async () => {
  let profileChecks = 0
  let listCalls = 0
  const { run } = await home({
    user: null,
    checkAuth: async () => {
      if (++profileChecks === 1) throw { response: { status: 502 } }
      return true
    },
    listAssistants: async () => {
      listCalls++
      return []
    }
  })
  assert.equal(run('state.value'), 'error')
  assert.equal(run('errorStatus.value'), 502)
  assert.equal(listCalls, 0)
  await run('loadAssistants()')
  assert.equal(run('state.value'), 'empty')
  assert.equal(run('errorStatus.value'), null)
  assert.equal(listCalls, 1)
})

test('home redirects a rejected session without requesting protected data', async () => {
  const routes = []
  const { run } = await home({
    user: null,
    checkAuth: async () => false,
    listAssistants: async () =>
      assert.fail('assistant list requires a session'),
    router: {
      currentRoute: { value: { fullPath: '/?from=saved#bookmark' } },
      replace: (route) => routes.push(JSON.parse(JSON.stringify(route)))
    }
  })
  assert.deepEqual(routes, [
    { path: '/login', query: { next: '/?from=saved#bookmark' } }
  ])
  assert.equal(run('state.value'), 'loading')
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

test('home keeps a failed list visible while retrying and reports only the latest HTTP status', async () => {
  let calls = 0
  let failRetry
  const { run } = await home({
    listAssistants: async () => {
      calls += 1
      if (calls === 1) {
        throw Object.assign(new Error('service unavailable'), {
          response: { status: 503 }
        })
      }
      if (calls === 2) {
        return new Promise((resolve, reject) => (failRetry = reject))
      }
      return []
    }
  })

  assert.equal(run('state.value'), 'error')
  assert.equal(run('errorStatus.value'), 503)
  const retry = run('loadAssistants()')
  assert.equal(run('state.value'), 'error')
  assert.equal(run('refreshing.value'), true)
  await run('loadAssistants()')
  assert.equal(calls, 2)

  failRetry(new Error('connection closed'))
  await retry
  assert.equal(run('state.value'), 'error')
  assert.equal(run('errorStatus.value'), null)
  assert.equal(run('refreshing.value'), false)

  await run('loadAssistants()')
  assert.equal(run('state.value'), 'empty')
})

test('member refresh keeps the empty screen available and does not repeat an in-flight request', async () => {
  let calls = 0
  let completeRefresh
  const { run } = await home({
    listAssistants: async () => {
      calls += 1
      return calls === 1
        ? []
        : new Promise((resolve) => (completeRefresh = resolve))
    }
  })

  const refresh = run('loadAssistants()')
  assert.equal(run('state.value'), 'empty')
  assert.equal(run('refreshing.value'), true)
  await run('loadAssistants()')
  assert.equal(calls, 2)
  completeRefresh([])
  await refresh
  assert.equal(run('state.value'), 'empty')
  assert.equal(run('refreshing.value'), false)
})

test('home offers the workbench after five seconds and ignores a late assistant result after skipping', async () => {
  const routes = []
  let finishRequest
  let showSlowAction
  const { run, pending } = await home({
    waitForLoad: false,
    listAssistants: () => new Promise((resolve) => (finishRequest = resolve)),
    router: { replace: (path) => routes.push(path) },
    setTimeout: (callback, delay) => {
      assert.equal(delay, 5000)
      showSlowAction = callback
    },
    clearTimeout: () => {}
  })

  assert.equal(run('showWorkspaceLink.value'), false)
  showSlowAction()
  assert.equal(run('showWorkspaceLink.value'), true)
  await run('openWorkspace()')
  finishRequest([{ slug: 'docs' }])
  await pending
  assert.deepEqual(routes, ['/lens/chat'])
})

test('home keeps a route change made before a delayed assistant list resolves', async () => {
  const routes = []
  let finishRequest
  const { pending, unmount } = await home({
    waitForLoad: false,
    listAssistants: () => new Promise((resolve) => (finishRequest = resolve)),
    router: { replace: (path) => routes.push(path) }
  })
  unmount()
  finishRequest([{ slug: 'docs' }])
  await pending
  assert.deepEqual(routes, [])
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
