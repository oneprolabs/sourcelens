import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

const source = await readFile(
  new URL('../src/pages/lens/Chat.vue', import.meta.url),
  'utf8'
)

test('reserves space below messages for the current composer height', () => {
  const start = source.indexOf('function updateComposerClearance(')
  assert.notEqual(start, -1)
  const end = source.indexOf('\n}', start) + 2
  const values = new Map()
  const scroll = {
    getBoundingClientRect: () => ({ bottom: 900 }),
    style: {
      setProperty: (key, value) => values.set(key, value),
      removeProperty: (key) => values.delete(key)
    }
  }
  const composer = { getBoundingClientRect: () => ({ top: 570.5 }) }
  const context = vm.createContext({})
  vm.runInContext(source.slice(start, end), context)
  context.updateComposerClearance(scroll, composer)
  assert.equal(values.get('--composer-clearance'), '354px')
  composer.getBoundingClientRect = () => ({ top: 723 })
  context.updateComposerClearance(scroll, composer)
  assert.equal(values.get('--composer-clearance'), '201px')
  context.updateComposerClearance(scroll, null)
  assert.equal(values.has('--composer-clearance'), false)
})

test('crossing the chat breakpoint preserves an actionable focus without stealing user focus', async () => {
  const start = source.indexOf('async function handleChatViewportChange(')
  assert.notEqual(start, -1)
  const end = source.indexOf('\n}', start) + 2
  for (const scenario of ['to-mobile', 'to-desktop', 'user-moved']) {
    const focused = {}
    const other = {}
    const document = { body: {}, documentElement: {}, activeElement: focused }
    const mobileToggle = {
      focus() {
        document.activeElement = this
      }
    }
    const desktopToggle = {
      focus() {
        document.activeElement = this
      }
    }
    const context = vm.createContext({
      document,
      sidebarOpen: { value: true },
      sidebarElement: { value: { contains: (element) => element === focused } },
      mobileTopbar: { value: { contains: () => false } },
      desktopHeader: { value: { contains: () => false } },
      mobileSidebarToggle: { value: mobileToggle },
      desktopSidebarToggle: { value: desktopToggle },
      nextTick: async () => {
        document.activeElement =
          scenario === 'user-moved' ? other : document.body
      }
    })
    vm.runInContext(source.slice(start, end), context)
    await context.handleChatViewportChange(scenario !== 'to-desktop')
    assert.equal(context.sidebarOpen.value, false)
    assert.equal(
      document.activeElement,
      scenario === 'user-moved'
        ? other
        : scenario === 'to-mobile'
          ? mobileToggle
          : desktopToggle
    )
  }
})
