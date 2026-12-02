import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { renderToString } from '@vue/server-renderer'
import { createServer } from 'vite'
import { createSSRApp } from 'vue'
import { createI18n } from 'vue-i18n'

import { buildDataSourceFileTree } from '../src/pages/lens/dataSourceFileTree.js'

const source = (path) =>
  readFile(new URL(`../src/${path}`, import.meta.url), 'utf8')

test('datasource files are grouped into sorted directory nodes', () => {
  const files = [
    {
      path: 'team/backend/api.py',
      extension: 'py',
      sync_status: 'synced'
    },
    {
      path: 'README.md',
      extension: 'md',
      sync_status: 'synced'
    },
    {
      path: 'team/frontend/App.vue',
      extension: 'vue',
      sync_status: 'synced'
    }
  ]

  assert.deepEqual(buildDataSourceFileTree(files), [
    {
      type: 'directory',
      name: 'team',
      path: 'team',
      loaded: true,
      children: [
        {
          type: 'directory',
          name: 'backend',
          path: 'team/backend',
          loaded: true,
          children: [
            {
              type: 'file',
              name: 'api.py',
              path: 'team/backend/api.py',
              file: files[0]
            }
          ]
        },
        {
          type: 'directory',
          name: 'frontend',
          path: 'team/frontend',
          loaded: true,
          children: [
            {
              type: 'file',
              name: 'App.vue',
              path: 'team/frontend/App.vue',
              file: files[2]
            }
          ]
        }
      ]
    },
    {
      type: 'file',
      name: 'README.md',
      path: 'README.md',
      file: files[1]
    }
  ])
})

test('datasource file tree normalizes separators and ignores empty paths', () => {
  const file = { path: '\\docs\\guide.md', extension: 'md' }

  assert.deepEqual(buildDataSourceFileTree([file, { path: '' }, null]), [
    {
      type: 'directory',
      name: 'docs',
      path: 'docs',
      loaded: true,
      children: [
        {
          type: 'file',
          name: 'guide.md',
          path: 'docs/guide.md',
          file
        }
      ]
    }
  ])
})

test('datasource file tree keeps one node for each normalized path', () => {
  const previous = { path: 'docs/guide.md', sync_status: 'missing' }
  const current = { path: 'docs\\guide.md', sync_status: 'synced' }

  const tree = buildDataSourceFileTree([previous, current])

  assert.equal(tree[0].children.length, 1)
  assert.equal(tree[0].children[0].file, current)
})

test('datasource detail renders the paginated file rows as a tree', async () => {
  const drawer = await source('pages/lens/DataSourceDetailDrawer.vue')
  const tree = await source('pages/lens/components/DataSourceFileTree.vue')
  const node = await source('pages/lens/components/DataSourceFileTreeNode.vue')

  assert.match(drawer, /<DataSourceFileTree[\s\S]*:nodes="fileNodes"/)
  assert.match(drawer, /buildDataSourceFileTree/)
  assert.match(tree, /role="tree"/)
  assert.match(tree, /v-for="node in nodes"/)
  assert.match(tree, /:on-toggle="onToggle"/)
  assert.match(node, /aria-expanded/)
  assert.match(node, /role="group"/)
  assert.match(node, /sm:hidden/)
  assert.match(node, /class="hidden text-xs[^"]*sm:block"/)
})

test('a failed file displays a localized recovery hint without raw diagnostics', async (t) => {
  const server = await createServer({
    root: fileURLToPath(new URL('../', import.meta.url)),
    logLevel: 'silent',
    server: { middlewareMode: true, hmr: false }
  })
  t.after(() => server.close())
  const { default: FileNode } = await server.ssrLoadModule(
    '/src/pages/lens/components/DataSourceFileTreeNode.vue'
  )
  const [base, admin] = await Promise.all(
    ['locales/en.json', 'admin/locales/en.json'].map(async (path) =>
      JSON.parse(await source(path))
    )
  )
  const internal = 'NODE_TOKEN=fixture-value at /private/tool/config'
  const [node] = buildDataSourceFileTree([
    {
      path: 'locked.pdf',
      sync_status: internal,
      conversion_status: 'failed',
      conversion_error: `PASSWORD_PROTECTED: ${internal}`
    }
  ])
  const app = createSSRApp(FileNode, { node })
  app.use(
    createI18n({
      legacy: false,
      locale: 'en',
      messages: { en: { ...base, lensAdmin: admin.lensAdmin } }
    })
  )
  const html = await renderToString(app)

  assert.match(html, />Unknown</)
  assert.match(html, /Conversion failed/)
  assert.match(html, /title="Remove the file password and try again\."/)
  assert.doesNotMatch(
    html,
    /NODE_TOKEN|fixture-value|PASSWORD_PROTECTED|\/private\//
  )
})
