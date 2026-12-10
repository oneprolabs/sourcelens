import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import vm from 'node:vm'
import { compileScript, parse } from '@vue/compiler-sfc'
import * as vue from 'vue'
import { createI18n } from 'vue-i18n'
import { createServer } from 'vite'

const root = new URL('../', import.meta.url)
const source = (path) => readFile(new URL(path, root), 'utf8')
const page = 'src/pages/lens/DataSources.vue'
const settle = async () => {
  await new Promise(setImmediate)
  await vue.nextTick()
}

function mount(component, i18n) {
  const node = (type, text = '') => ({
    type,
    text,
    children: [],
    props: {},
    style: {},
    addEventListener() {}
  })
  const rootNode = node('root')
  function remove(child) {
    const siblings = child.parent?.children
    if (siblings?.includes(child)) siblings.splice(siblings.indexOf(child), 1)
  }
  const renderer = vue.createRenderer({
    createElement: (tag) => node(tag),
    createText: (text) => node('#text', text),
    createComment: () => node('#comment'),
    setText: (child, text) => {
      child.text = text
    },
    setElementText: (child, text) => {
      child.text = text
      child.children = []
    },
    parentNode: (child) => child.parent,
    nextSibling: (child) =>
      child.parent?.children[child.parent.children.indexOf(child) + 1],
    patchProp: (child, name, _old, value) => {
      child.props[name] = value
    },
    insert(child, parent, anchor) {
      remove(child)
      child.parent = parent
      const index = parent.children.indexOf(anchor)
      parent.children.splice(
        index < 0 ? parent.children.length : index,
        0,
        child
      )
    },
    remove
  })
  const app = renderer.createApp(component)
  app.use(i18n)
  app.component('RouterLink', { render: () => null })
  app.mount(rootNode)
  return { rootNode, unmount: () => app.unmount() }
}

const text = (node) =>
  node ? [node.text, ...node.children.map(text)].join(' ').trim() : ''
const find = (node, matches) =>
  matches(node)
    ? node
    : node.children.map((child) => find(child, matches)).find(Boolean)

test('knowledge aggregates recover without hiding rows or leaking counts across tenants', async (t) => {
  const [sfc, base, admin] = await Promise.all([
    source(page),
    source('src/locales/en.json'),
    source('src/admin/locales/en.json')
  ])
  const i18n = createI18n({
    legacy: false,
    locale: 'en',
    messages: {
      en: { ...JSON.parse(base), lensAdmin: JSON.parse(admin).lensAdmin }
    }
  })
  const vite = await createServer({
    root: fileURLToPath(root),
    logLevel: 'silent',
    server: { middlewareMode: true, hmr: false, watch: null }
  })
  t.after(() => vite.close())

  const user = vue.reactive({ userInfo: { id: 1, tenant: { uuid: 'A' } } })
  const row = {
    uuid: 'row-a',
    name: 'Tenant A library',
    source_type: 'git',
    plugin_key: 'github',
    status: 'active',
    current_sync: { task_id: 'running' }
  }
  let rows = [row]
  const statuses = [row]
  let answer = async () => {
    throw new Error('HTTP 503')
  }
  const github = {
    key: 'github',
    datasource: true,
    datasource_source_type: 'git'
  }
  const api = {
    getDataSourceSummary: (config) => answer(config),
    listDataSources: async () => ({ count: rows.length, results: rows }),
    listDataSourceSyncStatuses: async () => statuses,
    listPlugins: async () => [github],
    getPluginManifest: async () => github,
    listLensNodes: async () => [],
    listCredentials: async () => [],
    listConnections: async () => []
  }
  let scheduled
  const context = vm.createContext({
    AbortController,
    document: { addEventListener() {}, removeEventListener() {} },
    window: {
      setTimeout(callback) {
        scheduled = callback
        return 1
      },
      clearTimeout() {
        scheduled = undefined
      }
    }
  })
  const modules = {
    vue,
    'vue-i18n': await import('vue-i18n'),
    'vue-router': {
      useRoute: () => ({ name: 'LensDataSources', query: {} }),
      useRouter: () => ({})
    },
    '@/store/user': { useUserStore: () => user },
    '@/api/lens': api,
    '@/admin/api/llmAdmin': { llmAdminApi: { getLLMConfigAll: async () => [] } }
  }
  const compiled = compileScript(parse(sfc).descriptor, {
    id: 'knowledge-summary-test',
    inlineTemplate: true
  }).content
  const imports = /^import\s+(\{[^}]+\}|\w+)\s+from\s+['"]([^'"]+)['"];?$/gm
  for (const [, bindings, path] of compiled.matchAll(imports)) {
    const names = bindings.startsWith('{')
      ? bindings
          .slice(1, -1)
          .split(',')
          .map((name) => name.trim())
          .filter(Boolean)
      : [`default as ${bindings}`]
    const values =
      modules[path] ??
      (path.endsWith('.vue')
        ? { default: 'div' }
        : path === '@lucide/vue'
          ? Object.fromEntries(names.map((name) => [name.split(/\s+/)[0], 'i']))
          : await vite.ssrLoadModule(
              path.startsWith('@/')
                ? `/src/${path.slice(2)}`
                : new URL(path, new URL(page, root)).pathname
            ))
    for (const name of names) {
      const [exported, local = exported] = name.split(/\s+as\s+/)
      context[local] = values[exported]
    }
  }
  vm.runInContext(
    compiled
      .replace(imports, '')
      .replace('export default', 'globalThis.component ='),
    context
  )
  const { rootNode, unmount } = mount(context.component, i18n)
  t.after(unmount)

  const byClass = (name) =>
    find(rootNode, (node) => node.props.class?.split(' ').includes(name))
  const summaryText = () => text(byClass('catalog-capability-bar'))
  const mineTabCount = () => {
    const mineTab = byClass('catalog-type-tabs').children.find(
      (node) => node.type === 'button'
    )
    return text(find(mineTab, (node) => node.props.class === 'catalog-count'))
  }
  const refresh = async () => {
    const button = find(rootNode, (node) => node.props.title === 'Refresh')
    button.props.onClick()
    await settle()
  }
  const poll = async () => {
    assert.equal(typeof scheduled, 'function', 'the page must schedule a retry')
    const callback = scheduled
    scheduled = undefined
    await callback()
    await settle()
  }

  await settle()
  assert.match(summaryText(), /Could not load knowledge base counts/)
  assert.doesNotMatch(summaryText(), /\b0\b/)
  assert.equal(mineTabCount(), '')
  assert.match(text(rootNode), /Tenant A library/)
  answer = async () => ({ total: 8, failed: 2, by_plugin: { github: 8 } })
  await refresh()
  assert.match(summaryText(), /8 Data Sources/i)
  assert.match(text(rootNode), /Tenant A library/)

  answer = async () => {
    throw new Error('HTTP 503')
  }
  await poll()
  assert.match(summaryText(), /8 Data Sources/i)
  assert.equal(mineTabCount(), '8')
  answer = async () => ({ total: 9, failed: 0, by_plugin: { github: 9 } })
  await poll()
  assert.match(summaryText(), /9 Data Sources/i)

  answer = async () => {
    throw new Error('HTTP 503')
  }
  await refresh()
  assert.match(summaryText(), /9 Data Sources/i)
  let resolveOld
  let oldSignal
  answer = ({ signal }) =>
    new Promise((resolve) => {
      oldSignal = signal
      resolveOld = resolve
    })
  await refresh()
  assert.match(text(rootNode), /Tenant A library/)
  rows = []
  answer = async () => {
    throw new Error('HTTP 503')
  }
  user.userInfo.tenant.uuid = 'B'
  await settle()
  assert.equal(oldSignal.aborted, true)
  resolveOld({ total: 77, failed: 1, by_plugin: { github: 77 } })
  await settle()
  assert.doesNotMatch(text(rootNode), /Tenant A library|9 Data Sources|77/)
  assert.match(summaryText(), /Could not load knowledge base counts/)

  answer = async () => ({ total: 0, failed: 0, by_plugin: {} })
  await poll()
  assert.match(summaryText(), /0 Data Sources/i)
  assert.doesNotMatch(summaryText(), /Could not load knowledge base counts/)
})
