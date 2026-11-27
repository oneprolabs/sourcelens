import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

async function publicQaDetail(getPublicQa) {
  const source = await readFile(
    new URL('../src/pages/lens/PublicQa.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  let mounted
  let unmount
  const context = vm.createContext({
    ...vue,
    defineProps: () => ({ token: 'first' }),
    useI18n: () => ({ t: (key) => key, locale: vue.ref('en') }),
    useRoute: () => ({ fullPath: '/lens/qa/first' }),
    useRouter: () => ({ push() {} }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    useUserStore: () => ({ isAuthenticated: false }),
    useSessionActivity: () => ({}),
    getPublicQa,
    document: { title: 'SourceLens', activeElement: null, body: {} },
    onMounted: (callback) => {
      mounted = callback
    },
    onBeforeUnmount: (callback) => {
      unmount = callback
    },
    watch: () => {}
  })
  vm.runInContext(script, context)
  return {
    mount: () => mounted(),
    unmount: () => unmount(),
    run: (code) => vm.runInContext(code, context)
  }
}

function deferred() {
  let resolve
  let reject
  const promise = new Promise((accept, fail) => {
    resolve = accept
    reject = fail
  })
  return { promise, resolve, reject }
}

test('shared Q&A distinguishes temporary failure from access errors and can retry', async () => {
  let failing = true
  const page = await publicQaDetail(async () => {
    if (failing) throw new Error('offline')
    return { title: 'Recovered' }
  })
  await page.mount()
  assert.equal(page.run('accessState.value'), 'load-error')
  assert.equal(page.run('document.title'), 'lens.qa.loadFailedTitle')
  assert.equal(
    page.run('accessStateFromError({response:{status:401}})'),
    'login-required'
  )
  assert.equal(
    page.run(
      "accessStateFromError({response:{status:403,data:{code:'AUTHENTICATION_REQUIRED'}}})"
    ),
    'login-required'
  )
  assert.equal(
    page.run(
      "accessStateFromError({response:{status:403,data:{code:'ASSISTANT_ACCESS_DENIED'}}})"
    ),
    'forbidden'
  )
  assert.equal(
    page.run('accessStateFromError({response:{status:404}})'),
    'not-found'
  )
  failing = false
  await page.run('load()')
  assert.equal(page.run('accessState.value'), null)
  assert.equal(page.run('qa.value.title'), 'Recovered')
  assert.equal(page.run('document.title'), 'Recovered')
})

test('an older failed request cannot replace the current Q&A', async () => {
  const previous = deferred()
  const page = await publicQaDetail((token) =>
    token === 'first' ? previous.promise : Promise.resolve({ title: 'Second' })
  )
  const initial = page.mount()
  page.run("props.token = 'second'")
  await page.run('load()')
  previous.reject(new Error('old request failed'))
  await initial
  assert.equal(page.run('qa.value.title'), 'Second')
  assert.equal(page.run('accessState.value'), null)
  assert.equal(page.run('document.title'), 'Second')
  assert.equal(page.run('loading.value'), false)
})

test('an unmounted detail ignores a late response', async () => {
  const pending = deferred()
  const page = await publicQaDetail(() => pending.promise)
  const request = page.mount()
  page.unmount()
  pending.resolve({ title: 'Late' })
  await request
  assert.equal(page.run('qa.value'), null)
  assert.equal(page.run('document.title'), 'SourceLens')
})

test('restores the previous page title when leaving a shared Q&A', async () => {
  const page = await publicQaDetail(async () => ({ title: 'Shared answer' }))
  await page.mount()
  assert.equal(page.run('document.title'), 'Shared answer')
  page.unmount()
  assert.equal(page.run('document.title'), 'SourceLens')
})

test('does not replace a title set by a newer page', async () => {
  const page = await publicQaDetail(async () => ({ title: 'Shared answer' }))
  await page.mount()
  page.run("document.title = 'New page'")
  page.unmount()
  assert.equal(page.run('document.title'), 'New page')
})

test('retry returns focus to the error or result without overriding a user move', async () => {
  let pending = null
  const page = await publicQaDetail(() => pending.promise)
  page.run(`
    document.activeElement = { inError: true };
    accessContainer.value = {
      contains: (element) => element?.inError,
      querySelector: () => ({ focus: () => { document.focusResult = 'retry' } })
    };
    qaHeading.value = { focus: () => { document.focusResult = 'result' } };
  `)
  pending = deferred()
  const retry = page.run('retryLoad()')
  page.run('document.activeElement = document.body')
  pending.reject(new Error('still offline'))
  await retry
  assert.equal(page.run('document.focusResult'), 'retry')

  pending = deferred()
  page.run('document.activeElement = { inError: true }')
  const success = page.run('retryLoad()')
  page.run('document.activeElement = document.body')
  pending.resolve({ title: 'Recovered' })
  await success
  assert.equal(page.run('document.focusResult'), 'result')

  pending = deferred()
  page.run(
    'document.focusResult = null; document.activeElement = { inError: true }'
  )
  const moved = page.run('retryLoad()')
  page.run('document.activeElement = { userMoved: true }')
  pending.resolve({ title: 'Recovered again' })
  await moved
  assert.equal(page.run('document.focusResult'), null)
})
