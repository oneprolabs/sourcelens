import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

import { pickRecentAssistant } from '../src/utils/recentChat.js'

async function dashboard(loadAssistants) {
  const source = await readFile(
    new URL('../src/pages/Dashboard.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  let mounted
  let unmount
  const routes = []
  const context = vm.createContext({
    ...vue,
    onMounted: (callback) => {
      mounted = callback
    },
    onBeforeUnmount: (callback) => {
      unmount = callback
    },
    useRouter: () => ({ replace: (route) => routes.push(route) }),
    useI18n: () => ({ t: (key) => key }),
    useUserStore: () => ({ user: {} }),
    useLensStore: () => ({ loadAssistants }),
    readRecentChat: () => ({ assistantSlug: 'docs' }),
    pickRecentAssistant
  })
  vm.runInContext(script, context)
  return {
    routes,
    start: () => mounted(),
    unmount: () => unmount(),
    run: (code) => vm.runInContext(code, context)
  }
}

test('workspace HTTP failures retain the route and retry the actual assistant list', async () => {
  const requestId = '4e81e0c52ccd414090ca6b9edabc2281'
  let attempts = 0
  let finishRetry
  const page = await dashboard(async () => {
    if (++attempts === 1) {
      throw {
        response: { status: 503, headers: { 'x-request-id': requestId } }
      }
    }
    return new Promise((resolve) => {
      finishRetry = resolve
    })
  })
  await page.start()

  assert.deepEqual(page.routes, [])
  assert.equal(page.run('serviceError.value.status'), 503)
  assert.equal(page.run('serviceError.value.requestId'), requestId)
  const retry = page.run('redirectToChat()')
  await page.run('redirectToChat()')
  assert.equal(attempts, 2)
  assert.equal(page.run('serviceError.value.requestId'), requestId)
  finishRetry([
    { slug: 'other', status: 'active' },
    { slug: 'docs', status: 'active' }
  ])
  await retry
  assert.deepEqual(page.routes, ['/lens/assistants/docs/chat'])
})

test('a successful retry cannot navigate after leaving for the workbench', async () => {
  let finishRetry
  let attempts = 0
  const page = await dashboard(async () => {
    if (++attempts === 1) {
      throw {
        response: { status: 502, headers: { 'x-request-id': 'invalid id' } }
      }
    }
    return new Promise((resolve) => {
      finishRetry = resolve
    })
  })
  await page.start()

  assert.equal(page.run('serviceError.value.status'), 502)
  assert.equal(page.run('serviceError.value.requestId'), '')
  const retry = page.run('redirectToChat()')
  await page.run('openWorkspace()')
  page.unmount()
  finishRetry([{ slug: 'docs', status: 'active' }])
  await retry

  assert.equal(page.routes.length, 1)
  assert.equal(page.routes[0].name, 'LensSmartChat')
})
