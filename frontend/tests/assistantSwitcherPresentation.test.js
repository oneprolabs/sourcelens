import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import * as vue from 'vue'

async function switcher({ items = null, selectedId = '', detail = '' } = {}) {
  const source = await readFile(
    new URL('../src/components/lens/AssistantSwitcher.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const script = descriptor.scriptSetup.content.replace(
    /^import[^]*? from ['"][^'"]+['"]\n/gm,
    ''
  )
  const assistants = [
    {
      uuid: '1',
      slug: 'internal-first-slug',
      name: 'First assistant',
      visibility: 'tenant',
      description: 'Helpful assistant'
    },
    {
      uuid: '2',
      slug: 'internal-second-slug',
      name: 'Second assistant',
      visibility: 'public'
    },
    {
      uuid: '3',
      slug: 'internal-unnamed-slug',
      name: '',
      visibility: 'private'
    }
  ]
  const props = vue.reactive({
    mode: 'header',
    compact: false,
    items,
    selectedId,
    detail,
    selectionLabel: '',
    searchLabel: '',
    noResultsLabel: '',
    emptyLabel: ''
  })
  const routes = []
  const events = []
  const context = vm.createContext({
    ...vue,
    defineProps: () => props,
    defineEmits:
      () =>
      (...args) =>
        events.push(args),
    defineExpose() {},
    onMounted() {},
    onUnmounted() {},
    useI18n: () => ({ t: (key) => key }),
    useRoute: () => ({
      name: 'LensAssistantChat',
      params: { slug: 'internal-first-slug' }
    }),
    useRouter: () => ({ push: async (path) => routes.push(path) }),
    useLensStore: () => ({
      assistants,
      activeAssistants: assistants,
      loading: false
    }),
    window: { setTimeout, clearTimeout },
    Check: { render: () => null },
    Search: { render: () => null }
  })
  vm.runInContext(script, context)
  vm.runInContext('open.value = true', context)
  const names = Object.keys(
    compileScript(descriptor, { id: 'switcher' }).bindings
  )
  const state = vm.runInContext(
    `({${names.map((name) => `${name}: typeof ${name} === 'undefined' ? undefined : ${name}`).join(',')}})`,
    context
  )
  const app = vue.createSSRApp({
    setup: () => ({
      ...props,
      ...Object.fromEntries(
        Object.entries(state).filter(([, value]) => value !== undefined)
      )
    }),
    template: descriptor.template.content
  })
  app.component('Check', context.Check)
  app.component('Search', context.Search)
  return { html: await renderToString(app), context, routes, events }
}

test('workspace assistant picker shows names and descriptions without visibility or slugs', async () => {
  const result = await switcher()
  assert.match(result.html, /First assistant/)
  assert.match(result.html, /Second assistant/)
  assert.match(result.html, /Helpful assistant/)
  assert.doesNotMatch(
    result.html,
    /internal-(first|second|unnamed)-slug|assistantList\.visibility/
  )
  assert.match(result.html, /settings\.modal\.assistantFallback/)
  vm.runInContext("query.value = 'Second'", result.context)
  assert.equal(
    vm.runInContext('filteredAssistants.value.length', result.context),
    1
  )
  await vm.runInContext(
    "selectAssistant('internal-second-slug')",
    result.context
  )
  assert.deepEqual(result.routes, [
    '/lens/assistants/internal-second-slug/chat'
  ])
})
