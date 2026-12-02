import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { nextTick } from 'vue'

const source = await readFile(
  new URL('../src/admin/pages/Notifications/Stats.vue', import.meta.url),
  'utf8'
)

test('returning from notification records restores focus after statistics load', async () => {
  for (const outcome of ['data', 'empty', 'error']) {
    const document = { body: {} }
    document.activeElement = document.body
    const target = (name) => ({
      disabled: false,
      focus() {
        document.activeElement = name
      }
    })
    const link = target('records')
    const retry = target('retry')
    const refresh = target('refresh')
    const state = vm.createContext({
      statsRequestId: 4,
      statsError: { value: outcome === 'error' },
      statsRecordsLink: { value: outcome === 'data' ? { $el: link } : null },
      statsErrorPanel: { value: { querySelector: () => retry } },
      statsRefresh: { value: { querySelector: () => refresh } },
      nextTick
    })
    const start = source.indexOf('async function restoreRecordsReturnFocus(')
    const end = source.indexOf('\nfunction goToRecords()', start)
    assert.ok(start >= 0 && end > start, 'return focus handler is present')
    vm.runInContext(source.slice(start, end), state)
    await state.restoreRecordsReturnFocus(document, Promise.resolve())
    assert.equal(
      document.activeElement,
      { data: 'records', empty: 'refresh', error: 'retry' }[outcome]
    )
  }
})

test('return focus does not override a new focus or a newer request', async () => {
  for (const superseded of [false, true]) {
    let finish
    const request = new Promise((resolve) => {
      finish = resolve
    })
    const document = { body: {} }
    document.activeElement = document.body
    const state = vm.createContext({
      statsRequestId: 1,
      statsError: { value: false },
      statsRecordsLink: {
        value: { $el: { focus: () => assert.fail('stale focus') } }
      },
      statsRefresh: { value: null },
      statsErrorPanel: { value: null },
      nextTick
    })
    const start = source.indexOf('async function restoreRecordsReturnFocus(')
    const end = source.indexOf('\nfunction goToRecords()', start)
    assert.ok(start >= 0 && end > start, 'return focus handler is present')
    vm.runInContext(source.slice(start, end), state)
    const pending = state.restoreRecordsReturnFocus(document, request)
    if (superseded) state.statsRequestId++
    else document.activeElement = { userSelected: true }
    finish()
    await pending
  }
})

test('return marker applies only to the matching history entry and is consumed', async () => {
  const { markRecordsVisit, consumeRecordsReturn } = await import(
    '../src/admin/pages/Notifications/statsReturnFocus.js'
  )
  markRecordsVisit()
  assert.equal(consumeRecordsReturn('/records', '/other'), false)
  assert.equal(consumeRecordsReturn('/records', '/records'), false)
  markRecordsVisit()
  assert.equal(consumeRecordsReturn('/records', '/records'), true)
  assert.equal(consumeRecordsReturn('/records', '/records'), false)
})
