import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { rowActionMenuPosition } from '../src/components/ui/rowActionMenuPosition.js'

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
    /@media \(max-width: 820px\), \(any-pointer: coarse\), \(hover: none\)\s*\{\s*:root\s*\{\s*--sl-dropdown-height: 44px/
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

test('row menus open above the trigger when there is more room', () => {
  for (const [width, triggerHeight, opensUpward] of [
    [767, 44, true],
    [820, 44, true],
    [821, 34, false],
    [1440, 44, true]
  ]) {
    const style = rowActionMenuPosition(
      {
        left: 150,
        right: 150 + triggerHeight,
        top: 355 - triggerHeight,
        bottom: 355,
        height: triggerHeight
      },
      { placement: 'left', actions: [{}, {}, {}] },
      { width, height: 490 }
    )
    assert.equal(style.width, '204px')
    assert.equal(style.bottom !== undefined, opensUpward, `${width}px`)
    assert.ok(parseInt(style.maxHeight, 10) >= 3 * triggerHeight + 10)
  }
})

test('row mobile menu sits at the viewport bottom; desktop remains anchored', () => {
  for (const width of [320, 390, 820, 821]) {
    const itemHeight = width <= 820 ? 44 : 34
    const style = rowActionMenuPosition(
      {
        left: 150,
        right: 150 + itemHeight,
        top: 355 - itemHeight,
        bottom: 355,
        height: itemHeight
      },
      { actions: [{}], mobileSheet: true, placement: 'left' },
      { width, height: 490 }
    )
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

test('desktop menu keeps the prototype offset and flips at the viewport edge', () => {
  for (const [width, top, expectedTop, expectedBottom] of [
    [821, 321, '363px', undefined],
    [1024, 446, undefined, '52px'],
    [1440, 321, '363px', undefined]
  ]) {
    const style = rowActionMenuPosition(
      {
        left: width - 64,
        right: width - 30,
        top,
        bottom: top + 34,
        height: 34
      },
      { prototypeDesktop: true, placement: 'left', actions: [{}] },
      { width, height: 490 }
    )
    assert.equal(style.width, '204px')
    assert.equal(style.left, `${width - 242}px`)
    assert.equal(style.top, expectedTop)
    assert.equal(style.bottom, expectedBottom)
  }
})

test('row menus use the visible bounds after a pan or a keyboard occlusion', () => {
  const visualViewport = {
    width: 195,
    height: 108,
    offsetLeft: 168,
    offsetTop: 290,
    scale: 2
  }
  const trigger = { left: 310, right: 354, top: 316, bottom: 360, height: 44 }
  const props = { placement: 'left', actions: [{}, {}, {}] }
  const expected = { left: '176px', width: '179px', maxHeight: '92px' }
  assert.deepEqual(
    rowActionMenuPosition(
      trigger,
      { ...props, mobileSheet: true },
      { width: 390, height: 700, visualViewport }
    ),
    { ...expected, bottom: '310px' }
  )
  assert.deepEqual(
    rowActionMenuPosition(trigger, props, {
      width: 1440,
      height: 900,
      visualViewport
    }),
    { ...expected, top: '298px', bottom: undefined }
  )
})
