import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

test('preview moves focus inside, traps Tab, and restores its opener', async () => {
  const source = await readFile(
    new URL('../src/components/lens/FilePreviewModal.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const document = {
    activeElement: null,
    addEventListener() {},
    removeEventListener() {}
  }
  const button = () =>
    vue.markRaw({
      isConnected: true,
      getClientRects: () => [{}],
      focus() {
        document.activeElement = this
      }
    })
  const opener = button()
  const first = button()
  const last = button()
  const close = button()
  document.activeElement = opener
  const context = vm.createContext({
    ...vue,
    document,
    defineProps: () => ({ file: null }),
    defineEmits: () => () => {},
    useId: () => 'preview',
    useI18n: () => ({ t: (key) => key }),
    watch() {},
    onUnmounted() {},
    acquireBodyScrollLock() {},
    releaseBodyScrollLock() {},
    registerDialog() {},
    unregisterDialog() {},
    isTopDialog: () => true
  })
  vm.runInContext(script, context)
  context.panel = {
    querySelectorAll: () => [first, last],
    contains: (element) => [close, first, last].includes(element),
    focus() {}
  }
  context.close = close
  vm.runInContext(
    'previewPanel.value = panel; closeButton.value = close; activateDialog()',
    context
  )
  await vue.nextTick()
  assert.equal(document.activeElement, close)

  let prevented = false
  document.activeElement = last
  context.event = {
    key: 'Tab',
    shiftKey: false,
    preventDefault() {
      prevented = true
    }
  }
  vm.runInContext('onKeydown(event)', context)
  assert.equal(document.activeElement, first)
  assert.equal(prevented, true)

  document.activeElement = first
  context.event = { key: 'Tab', shiftKey: true, preventDefault() {} }
  vm.runInContext('onKeydown(event)', context)
  assert.equal(document.activeElement, last)

  document.activeElement = opener
  vm.runInContext('onKeydown(event)', context)
  assert.equal(document.activeElement, last)
  vm.runInContext('deactivateDialog()', context)
  await vue.nextTick()
  assert.equal(document.activeElement, opener)
})

test('workbook arrow and edge keys select and focus the corresponding sheet', async () => {
  const source = await readFile(
    new URL('../src/components/lens/FilePreviewModal.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const focused = []
  const tabs = ['Summary', 'Details', 'Totals'].map((name) => ({
    focus: () => focused.push(name)
  }))
  const context = vm.createContext({
    ...vue,
    defineProps: () => ({ file: null }),
    defineEmits: () => () => {},
    useId: () => 'preview',
    useI18n: () => ({ t: (key) => key }),
    watch() {},
    onUnmounted() {}
  })
  vm.runInContext(script, context)
  vm.runInContext(
    "sheetNames.value = ['Summary', 'Details', 'Totals']; selectedSheet.value = 'Summary'",
    context
  )
  for (const [key, selected] of [
    ['ArrowLeft', 'Totals'],
    ['ArrowRight', 'Summary'],
    ['End', 'Totals'],
    ['Home', 'Summary']
  ]) {
    let prevented = false
    context.event = {
      key,
      currentTarget: { querySelectorAll: () => tabs },
      preventDefault: () => {
        prevented = true
      }
    }
    vm.runInContext('onSheetKeydown(event)', context)
    await vue.nextTick()
    assert.equal(prevented, true)
    assert.equal(vm.runInContext('selectedSheet.value', context), selected)
    assert.equal(focused.at(-1), selected)
  }
})
