import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { compile } from '@vue/compiler-dom'
import { parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import * as vue from 'vue'

test('row menus display actions with a divider and skip divider-only entries', async () => {
  const source = await readFile(
    new URL('../src/components/ui/RowActionMenu.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const { code } = compile(descriptor.template.content, {
    prefixIdentifiers: true
  })
  const render = new Function('Vue', code)(vue)
  const app = vue.createSSRApp({
    components: { MoreVertical: { render: () => null } },
    data: () => ({
      actions: [
        { key: 'view', label: 'View' },
        { key: 'separator', divider: true },
        { key: 'edit', label: 'Edit' },
        { key: 'delete', divider: true, label: 'Delete', variant: 'danger' }
      ],
      open: true,
      compact: true,
      mobileSheet: false,
      prototypeDesktop: false,
      menuStyle: {},
      label: 'More actions'
    }),
    methods: {
      actionAriaLabel: (action) => action.label,
      toggleMenu() {},
      handleMenuKeydown() {}
    },
    render
  })
  const context = {}
  await renderToString(app, context)

  const menu = context.teleports.body
  assert.deepEqual(
    [...menu.matchAll(/role="menuitem"[^>]*aria-label="([^"]+)"/g)].map(
      ([, label]) => label
    ),
    ['View', 'Edit', 'Delete']
  )
  assert.equal([...menu.matchAll(/role="separator"/g)].length, 2)
})
