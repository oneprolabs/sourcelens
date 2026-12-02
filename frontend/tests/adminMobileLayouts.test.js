import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

const source = (path) =>
  readFile(new URL(`../src/${path}`, import.meta.url), 'utf8')

test('compact controls keep mobile touch targets at least 44 pixels', async () => {
  const [button, rowAction, pagination, header, sidebar, styles, dropdown] =
    await Promise.all([
      source('components/ui/BaseButton.vue'),
      source('components/ui/RowActionMenu.vue'),
      source('components/ui/PaginationBar.vue'),
      source('admin/layout/AdminHeader.vue'),
      source('admin/layout/AdminSidebar.vue'),
      source('assets/css/admin-prototype.css'),
      source('assets/css/dropdown.css')
    ])

  assert.match(button, /sm: '[^']*h-11[^']*md:h-8/)
  assert.match(button, /md: '[^']*h-11[^']*md:h-9/)
  assert.match(button, /min-w-11[^']*md:min-w-0/)
  assert.match(rowAction, /sl-dropdown-trigger sl-dropdown-icon-trigger/)
  assert.match(rowAction, /sl-dropdown-item sl-dropdown-list-item/)
  assert.match(
    dropdown,
    /@media \(max-width: 820px\), \(pointer: coarse\)\s*\{\s*:root\s*\{\s*--sl-dropdown-height: 44px/
  )
  assert.match(pagination, /min-h-11[^"\n]*md:min-h-0/)
  assert.match(pagination, /grid-cols-\[2\.75rem_1fr_2\.75rem\]/)
  assert.match(header, /admin-navigation-toggle/)
  assert.match(
    styles,
    /\.admin-navigation-toggle\s*\{\s*width: 44px;\s*height: 44px;/
  )
  assert.match(
    styles,
    /\.admin-workbench-link\s*\{\s*min-height: 44px;\s*min-width: 44px;/
  )
  assert.match(sidebar, /h-11 w-11[^"\n]*text-ink-400/)
  assert.match(sidebar, /admin-nav-item\s*\{[\s\S]{0,80}min-height: 44px/)
})

test('row action menus open above the trigger when mobile items would overflow', async () => {
  const contents = await source('components/ui/RowActionMenu.vue')
  const start = contents.indexOf('function openMenu(')
  const end = contents.indexOf('\nfunction toggleMenu()', start)
  assert.ok(start >= 0 && end > start)

  for (const [width, triggerHeight, compact, opensUpward] of [
    [767, 44, false, true],
    [820, 44, true, true],
    [821, 34, true, false],
    [1440, 44, true, true]
  ]) {
    const context = vm.createContext({
      triggerRef: {
        value: {
          getBoundingClientRect: () => ({
            left: 150,
            right: 150 + triggerHeight,
            top: 355 - triggerHeight,
            bottom: 355,
            height: triggerHeight
          })
        }
      },
      menuStyle: { value: null },
      open: { value: false },
      props: { compact, placement: 'left', actions: [{}, {}, {}] },
      window: { innerWidth: width, innerHeight: 490, addEventListener() {} },
      closeMenu() {},
      focusAction() {}
    })
    vm.runInContext(`${contents.slice(start, end)}\nopenMenu()`, context)
    assert.equal(context.open.value, true)
    assert.equal(context.menuStyle.value.width, '204px')
    assert.equal(
      context.menuStyle.value.bottom !== undefined,
      opensUpward,
      `${width}px compact=${compact}`
    )
    const maxHeight = parseInt(context.menuStyle.value.maxHeight, 10)
    assert.ok(maxHeight >= 3 * triggerHeight + 10)
  }
})

test('task mobile menu sits inside the viewport bottom while desktop remains anchored', async () => {
  const contents = await source('components/ui/RowActionMenu.vue')
  const start = contents.indexOf('function openMenu(')
  const end = contents.indexOf('\nfunction toggleMenu()', start)
  for (const width of [320, 390, 820, 821]) {
    const context = vm.createContext({
      triggerRef: {
        value: {
          getBoundingClientRect: () => ({
            left: 150,
            right: width <= 820 ? 194 : 184,
            top: width <= 820 ? 311 : 321,
            bottom: 355,
            height: width <= 820 ? 44 : 34
          })
        }
      },
      menuStyle: { value: null },
      open: { value: false },
      props: {
        compact: true,
        mobileSheet: true,
        placement: 'left',
        actions: [{}]
      },
      window: { innerWidth: width, innerHeight: 490, addEventListener() {} },
      closeMenu() {},
      focusAction() {}
    })
    vm.runInContext(`${contents.slice(start, end)}\nopenMenu()`, context)
    const style = context.menuStyle.value
    if (width <= 820) {
      assert.equal(style.left, '8px')
      assert.equal(style.right, '8px')
      assert.equal(style.bottom, '8px')
      assert.equal(style.width, 'auto')
    } else {
      assert.equal(style.width, '204px')
      assert.equal(style.top, '359px')
      assert.equal(style.right, undefined)
    }
  }
})

test('task desktop menu uses prototype offset without leaving the viewport', async () => {
  const contents = await source('components/ui/RowActionMenu.vue')
  const start = contents.indexOf('function openMenu(')
  const end = contents.indexOf('\nfunction toggleMenu()', start)
  for (const [width, top, expectedTop, expectedBottom] of [
    [821, 321, '363px', undefined],
    [1024, 446, undefined, '52px'],
    [1440, 321, '363px', undefined]
  ]) {
    const context = vm.createContext({
      triggerRef: {
        value: {
          getBoundingClientRect: () => ({
            left: width - 64,
            right: width - 30,
            top,
            bottom: top + 34,
            height: 34
          })
        }
      },
      menuStyle: { value: null },
      open: { value: false },
      props: {
        compact: true,
        prototypeDesktop: true,
        placement: 'left',
        actions: [{}]
      },
      window: { innerWidth: width, innerHeight: 490, addEventListener() {} },
      closeMenu() {},
      focusAction() {}
    })
    vm.runInContext(`${contents.slice(start, end)}\nopenMenu()`, context)
    const style = context.menuStyle.value
    assert.equal(style.width, '204px')
    assert.equal(style.left, `${width - 242}px`)
    assert.equal(style.top, expectedTop)
    assert.equal(style.bottom, expectedBottom)
  }
})
