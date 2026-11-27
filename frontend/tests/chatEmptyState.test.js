import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileStyle, parse } from '@vue/compiler-sfc'
import { computed, ref } from 'vue'

const chat = await readFile(
  new URL('../src/pages/lens/Chat.vue', import.meta.url),
  'utf8'
)

test('smart chat shows the empty state only when assistants and history are both empty', () => {
  const emptyExpression = chat.match(
    /const noAvailableAssistant = computed\([\s\S]*?\n\)/
  )?.[0]
  assert.ok(emptyExpression)
  const context = vm.createContext({
    computed,
    isSmartCollaborationRoute: ref(true),
    assistants: ref([]),
    sessions: ref([]),
    sessionsError: ref(false),
    selectedSessionUuid: ref('')
  })
  vm.runInContext(emptyExpression, context)
  const value = () => vm.runInContext('noAvailableAssistant.value', context)
  assert.equal(value(), true)
  context.assistants.value = [
    { uuid: 'one', status: 'active', is_enabled: true }
  ]
  assert.equal(value(), false)
  context.assistants.value = [
    { uuid: 'one', status: 'active', is_enabled: false }
  ]
  assert.equal(value(), true)
  context.assistants.value = []
  context.sessions.value = [{ uuid: 'history' }]
  assert.equal(value(), false)
  context.sessions.value = []
  context.sessionsError.value = true
  assert.equal(value(), false)
  context.sessionsError.value = false
  context.selectedSessionUuid.value = 'history'
  assert.equal(value(), false)
  context.selectedSessionUuid.value = ''
  context.isSmartCollaborationRoute.value = false
  assert.equal(value(), false)
})

test('chat empty dark theme styles target the component instead of the document root', async () => {
  const source = await readFile(
    new URL('../src/components/lens/ChatEmptyState.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const css = compileStyle({
    source: descriptor.styles[0].content,
    id: 'data-v-chat-empty',
    scoped: true
  }).code
  assert.match(css, /:root\[data-theme='dark'\] \.chat-empty-icon\s*\{/)
  assert.match(css, /:root\[data-theme='dark'\] \.chat-empty-guide\s*\{/)
  assert.doesNotMatch(css, /:root\[data-theme='dark'\]\s*\{/)
})
