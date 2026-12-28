import assert from 'node:assert/strict'
import test from 'node:test'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createRouteLoadRecovery } from '../src/router/routeLoadRecovery.js'

const loadErrors = [
  new TypeError('Failed to fetch dynamically imported module: /assets/old.js'),
  new TypeError('error loading dynamically imported module: /assets/old.js'),
  new TypeError('Importing a module script failed.'),
  new Error('Unable to preload CSS for /assets/old.css')
]

function setup(error) {
  const component = { render: () => null }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/current', component },
      { path: '/unavailable', component: () => Promise.reject(error) },
      { path: '/working', component }
    ]
  })
  const recovery = createRouteLoadRecovery()
  recovery.install(router)
  return { router, ...recovery }
}

for (const error of loadErrors) {
  test(`suggests a refresh for ${error.message}`, async (context) => {
    context.mock.method(console, 'error', () => {})
    const { router, showRefresh, dismiss } = setup(error)
    await router.push('/current')
    await assert.rejects(
      router.push('/unavailable'),
      (failure) => failure === error
    )
    assert.equal(router.currentRoute.value.path, '/current')
    assert.equal(showRefresh.value, true)

    await router.push('/current')
    assert.equal(showRefresh.value, true)
    dismiss()
    assert.equal(showRefresh.value, false)

    await assert.rejects(router.push('/unavailable'))
    assert.equal(showRefresh.value, true)
    await router.push('/working')
    assert.equal(showRefresh.value, false)
  })
}

test('unrelated route errors are still logged without a refresh notice', async (context) => {
  const logError = context.mock.method(console, 'error', () => {})
  const error = new TypeError('Failed to fetch')
  const { router, showRefresh } = setup(error)
  await router.push('/current')
  await assert.rejects(router.push('/unavailable'))
  assert.equal(showRefresh.value, false)
  assert.equal(logError.mock.calls[0].arguments.at(-1), error)
})
