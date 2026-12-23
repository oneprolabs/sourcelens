import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import * as vue from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import * as access from '../src/pages/lens/assistantAccessSelectors.js'
import * as environment from '../src/pages/lens/assistantEnvironment.js'
import * as skills from '../src/pages/lens/assistantSkills.js'
import { toggleBinding } from '../src/pages/lens/assistantDatasources.js'
import { datasourceAvailabilityStatus } from '../src/pages/lens/datasourceHelpers.js'
import { formatLLMConfigLabel } from '../src/pages/lens/adminHelpers.js'
import { splitList } from '../src/pages/lens/adminHelpers.js'
import { buildWorkspaceGuidePayload } from '../src/pages/lens/assistantWorkspaceGuide.js'

const DEFAULT_RUNTIME_CONNECTION_REF = '00000000-0000-4000-8000-000000000001'
const CODEX_RUNTIME_CONNECTION_REF = '00000000-0000-4000-8000-000000000002'

async function drawer(
  overrides = {},
  {
    delegation = null,
    loadAccess = false,
    listAssistantAccessSubjects = async () => ({})
  } = {}
) {
  const source = await readFile(
    new URL(
      '../src/pages/lens/AssistantFormDrawerDirectEnvironment.vue',
      import.meta.url
    ),
    'utf8'
  )
  const script = source
    .match(/<script setup>([^]*?)<\/script>/)[1]
    .replace(/^import [^]*? from ['"][^'"]+['"]\n/gm, '')
  const props = vue.reactive({
    show: false,
    mode: 'create',
    embedded: false,
    saving: false,
    formResourcesLoading: false,
    continueLabel: '',
    formError: '',
    form: {
      name: '',
      slug: '',
      capability: '',
      mode: 'direct',
      agent_model_ref: '',
      runtime_connection_ref: DEFAULT_RUNTIME_CONNECTION_REF,
      runtime_model_mode: 'platform_managed',
      datasource_bindings: [],
      skill_uuids: [],
      mcp_uuids: [],
      plugin_bindings: [],
      collaboration_member_uuids: [],
      decision_gates: {},
      decision_analyses: {},
      skill_environment_drafts: {},
      skill_environment_set_uuids: {},
      mcp_environment_drafts: {},
      mcp_environment_set_uuids: {}
    },
    assistants: [{ uuid: 'member', status: 'active', mode: 'direct' }],
    skills: [{ uuid: 'skill', enabled: true, definition: {} }],
    environmentVariableSets: [],
    mcps: [],
    pluginConnections: [],
    runtimeConnections: [],
    runtimeConnectionsError: false,
    pluginManifests: {},
    llmConfigOptions: [{ uuid: 'model', is_active: true, model_type: 'llm' }],
    datasourceOptions: [{ uuid: 'source', status: 'active' }],
    decisionCatalog: { decisions: [] },
    ...overrides
  })
  const events = []
  const userStore = vue.reactive({ delegation, userHasFeature: () => true })
  const pageSource = await readFile(
    new URL('../src/pages/lens/Assistants.vue', import.meta.url),
    'utf8'
  )
  const payloadContext = vm.createContext({
    form: { value: props.form },
    mode: { value: props.mode },
    skills: { value: props.skills },
    mcps: { value: props.mcps },
    splitList,
    buildWorkspaceGuidePayload,
    userStore,
    ...environment
  })
  for (const name of [
    'buildPayload',
    'buildAccessGrants',
    'buildAssistantSettings',
    'executionBudgetValue'
  ]) {
    vm.runInContext(
      pageSource.match(new RegExp(`function ${name}\\([^]*?\\n}`))[0],
      payloadContext
    )
  }
  const context = vm.createContext({
    ...vue,
    Database: { render: () => vue.h('svg') },
    Cpu: { render: () => vue.h('svg') },
    MessageSquare: { render: () => vue.h('svg') },
    UsersIcon: { render: () => vue.h('svg') },
    ...access,
    ...environment,
    ...skills,
    toggleBinding,
    datasourceAvailabilityStatus,
    formatLLMConfigLabel,
    onBeforeUnmount() {},
    defineProps: () => props,
    defineEmits:
      () =>
      (...args) =>
        events.push(args),
    useI18n: () => ({ t: (key) => key, te: () => true }),
    useUserStore: () => userStore,
    EMPTY_VALUE: '',
    document: {
      addEventListener() {},
      removeEventListener() {},
      querySelectorAll: () => []
    },
    generateUUID: () => 'generated-id',
    listAssistantAccessSubjects,
    setTimeout,
    clearTimeout,
    AbortController
  })
  vm.runInContext(script, context)
  const run = (code) => vm.runInContext(code, context)
  // Keep this test independent of access-selector HTTP requests.
  if (!loadAccess) run('initializeAccessSelectors = () => {}')
  props.show = true
  await vue.nextTick()
  const { descriptor: actions } = parse(
    await readFile(
      new URL('../src/components/ui/AdminFormActions.vue', import.meta.url),
      'utf8'
    )
  )
  const AdminFormActions = { render: vue.compile(actions.template.content) }
  const render = async () => {
    const { descriptor } = parse(source)
    const { bindings } = compileScript(descriptor, { id: 'assistant' })
    const names = Object.keys(bindings)
    const state = run(
      `({${names.map((name) => `${name}: typeof ${name} === 'undefined' ? undefined : ${name}`).join(',')}})`
    )
    state.AdminFormActions = AdminFormActions
    for (const name of names.filter(
      (name) => /^[A-Z]/.test(name) && !state[name]
    )) {
      state[name] = { render: () => vue.h('span') }
    }
    const app = vue.createSSRApp({
      setup: () => ({
        ...props,
        ...Object.fromEntries(
          Object.entries(state).filter(([, value]) => value !== undefined)
        )
      }),
      template: descriptor.template.content
    })
    const slotComponent = (tag) => ({
      render() {
        return vue.h(tag, [this.$slots.default?.(), this.$slots.footer?.()])
      }
    })
    app.component('BaseDrawer', slotComponent('main'))
    app.component('BaseButton', slotComponent('button'))
    app.component('BaseSelect', slotComponent('select'))
    const router = createRouter({
      history: createMemoryHistory(),
      routes: ['/', '/management/llm/config'].map((path) => ({
        path,
        component: slotComponent('div')
      }))
    })
    app.use(router)
    await router.push('/')
    for (const name of names.filter((name) => /^[A-Z]/.test(name))) {
      if (!['BaseDrawer', 'BaseButton', 'BaseSelect'].includes(name)) {
        app.component(name, state[name] || slotComponent('span'))
      }
    }
    return renderToString(app)
  }
  const payload = () =>
    JSON.parse(
      JSON.stringify(vm.runInContext('buildPayload()', payloadContext))
    )
  return { props, events, run, render, payload, userStore }
}

test('model setup links open separately so the assistant draft remains in place', async () => {
  const { props, run, render } = await drawer()
  Object.assign(props.form, {
    name: 'Assistant draft',
    description: 'Keep this while configuring models',
    capability: 'general_chat'
  })
  run('typePickerOpen.value = false')
  const html = await render()
  for (const label of ['configureVisionModel', 'configureDecisionModel']) {
    const link = html.match(
      new RegExp(`<a[^>]+>lensAdmin\\.wizard\\.${label}</a>`)
    )?.[0]
    assert.ok(link, `Expected a model setup link for ${label}`)
    assert.match(link, /href="\/management\/llm\/config"/)
    assert.match(link, /target="_blank"/)
  }
})

test('delegated editing omits member assignments from the saved configuration', async () => {
  const { props, run, render, payload } = await drawer(
    { mode: 'edit' },
    { delegation: { mode: 'operational' } }
  )
  Object.assign(props.form, {
    capability: 'general_chat',
    visibility: 'private',
    access_user_ids: [7],
    access_group_ids: [3],
    access_grant_options: [
      {
        type: 'user',
        id: 7,
        username: 'Hidden member',
        email: 'hidden@example.invalid'
      }
    ]
  })
  run('wizardStep.value = wizardStepCount.value')
  const html = await render()
  assert.doesNotMatch(
    html,
    /authorized-groups-selector|authorized-users-selector|hidden@example.invalid/
  )
  assert.match(html, /lensAdmin.access.delegatedHint/)
  assert.equal(payload().visibility, 'private')
  assert.equal(Object.hasOwn(payload(), 'access_grants'), false)
})

test('delegated drawer does not request member or group selectors', async () => {
  const calls = []
  const { run } = await drawer(
    {},
    {
      delegation: { mode: 'operational' },
      loadAccess: true,
      listAssistantAccessSubjects: async () => {
        calls.push('subjects')
        return {}
      }
    }
  )
  await run('loadGroups(1)')
  await run('loadUsers(1)')
  assert.deepEqual(calls, [])
})

test('entering delegation discards pending member and group search responses', async () => {
  const pending = []
  const { run, userStore } = await drawer(
    {},
    {
      loadAccess: true,
      listAssistantAccessSubjects: () =>
        new Promise((resolve) => pending.push(resolve))
    }
  )
  assert.equal(pending.length, 2)
  userStore.delegation = { mode: 'operational' }
  await vue.nextTick()
  for (const resolve of pending)
    resolve({
      users: { results: [{ id: 7, name: 'Hidden stale identity' }] },
      groups: { results: [{ id: 8, name: 'Hidden stale group' }] }
    })
  await vue.nextTick()
  await vue.nextTick()
  assert.equal(run('groupResults.value.length'), 0)
  assert.equal(run('userResults.value.length'), 0)
  assert.equal(run('groupOptions.value.size + userOptions.value.size'), 0)
})

test('tenant access selectors preserve paged searches and separate user and group results', async () => {
  const calls = []
  const { run, props, render } = await drawer(
    { mode: 'edit' },
    {
      loadAccess: true,
      listAssistantAccessSubjects: async (params, config) => {
        calls.push({ params, signal: config.signal })
        return {
          users: {
            count: 21,
            results: [{ id: params.page, name: `Member ${params.page}` }]
          },
          groups: {
            count: 21,
            results: [{ id: 100 + params.page, name: `Group ${params.page}` }]
          }
        }
      }
    }
  )
  await vue.nextTick()
  await vue.nextTick()
  assert.equal(run('userResults.value[0].name'), 'Member 1')
  assert.equal(run('groupResults.value[0].name'), 'Group 1')
  await run('loadGroups(2)')
  await run('loadUsers(2)')
  assert.deepEqual(
    Array.from(run('groupResults.value.map(row => row.id)')),
    [101, 102]
  )
  assert.deepEqual(
    Array.from(run('userResults.value.map(row => row.id)')),
    [1, 2]
  )
  assert.equal(run('userTotal.value'), 21)
  assert.equal(run('groupTotal.value'), 21)
  assert.equal(calls[2].params.page, 2)
  assert.equal(calls[2].params.page_size, 20)
  assert.equal(calls[2].signal instanceof AbortSignal, true)
  assert.equal(Object.hasOwn(calls[2].params, 'compact'), false)
  run("groupSearch.value = ' team '")
  await vue.nextTick()
  await run('loadGroups(1)')
  assert.equal(calls.at(-1).params.search, 'team')
  assert.deepEqual(Array.from(run('groupResults.value.map(row => row.id)')), [
    101
  ])
  props.form.capability = 'general_chat'
  props.form.visibility = 'private'
  props.form.access_user_ids = []
  props.form.access_group_ids = []
  await vue.nextTick()
  run('wizardStep.value = wizardStepCount.value')
  assert.match(await render(), /Member 1/)
  run('resetPendingAccessRequests()')
})

test('new assistants start with a type picker and use only the steps required by that type', async () => {
  const { run } = await drawer()
  assert.equal(run('typePickerOpen.value'), true)
  for (const [type, expected] of [
    ['knowledge_qa', ['basic', 'execution', 'tools', 'access']],
    ['code_analysis', ['basic', 'execution', 'tools', 'access']],
    ['general_chat', ['basic', 'tools', 'access']],
    ['smart', ['basic', 'execution', 'access']]
  ]) {
    run(`selectAssistantType('${type}')`)
    await vue.nextTick()
    assert.deepEqual(
      Array.from(run('wizardStepsMeta.value.map(step => step.key)')),
      expected
    )
    assert.equal(run('typePickerOpen.value'), false)
  }
})

test('quick creation waits for resources and can save without choosing a model', async () => {
  const { props, events, run } = await drawer({ llmConfigOptions: [], formResourcesLoading: true })
  run("selectAssistantType('general_chat', true)")
  props.form.name = 'Quick draft'
  props.form.skill_uuids = ['skill']
  assert.equal(run('canSaveAssistant.value'), false)
  props.formResourcesLoading = false
  await vue.nextTick()
  assert.equal(props.form.agent_model_ref, '')
  assert.equal(props.form.slug, 'assistant-generated-id')
  assert.equal(props.form.visibility, 'private')
  assert.equal(run('canSaveAssistant.value'), true)
  run('submitAssistant(true)')
  assert.deepEqual(events, [['save', true]])
  props.saving = true
  run('submitAssistant(true); nextWizardStep(); selectAssistantType("smart")')
  assert.equal(events.length, 1)
  assert.equal(props.form.mode, 'direct')
})

test('quick skills exclude disabled resources, credentials, workspace guides and plugin dependencies', async () => {
  const { props, run } = await drawer({
    skills: [
      { uuid: 'ok', enabled: true, definition: {} },
      { uuid: 'disabled', enabled: false, definition: {} },
      { uuid: 'guide', kind: 'workspace_guide', definition: {} },
      {
        uuid: 'env',
        definition: { environment: [{ name: 'TOKEN', required: true }] }
      },
      {
        uuid: 'plugin',
        definition: { required_plugins: [{ plugin: 'github' }] }
      }
    ]
  })
  run("selectAssistantType('general_chat', true)")
  props.form.name = 'Draft'
  assert.deepEqual(
    Array.from(run('quickSkillOptions.value.map(skill => skill.uuid)')),
    ['ok']
  )
  props.form.skill_uuids = ['env']
  assert.equal(run('canSaveAssistant.value'), false)
  props.form.skill_uuids = ['ok']
  assert.equal(run('canSaveAssistant.value'), true)
})

test('final save validates skipped earlier steps and rejects stale knowledge or member selections', async () => {
  const { props, events, run } = await drawer()
  run("selectAssistantType('knowledge_qa')")
  run('wizardStep.value = wizardStepsMeta.value.length; submitAssistant()')
  assert.equal(events.length, 0)
  props.form.name = 'Knowledge'
  props.form.slug = 'knowledge'
  props.form.agent_model_ref = 'model'
  run('quickCreate.value = true')
  props.form.datasource_bindings = [{ datasource_uuid: 'missing' }]
  assert.equal(run('canSaveAssistant.value'), false)
  props.form.datasource_bindings = [{ datasource_uuid: 'source' }]
  assert.equal(run('canSaveAssistant.value'), true)
  run("selectAssistantType('smart', true)")
  await vue.nextTick()
  assert.equal(props.form.datasource_bindings.length, 0)
  props.form.collaboration_member_uuids = ['missing']
  assert.equal(run('canSaveAssistant.value'), false)
  props.form.collaboration_member_uuids = ['member']
  assert.equal(run('canSaveAssistant.value'), true)
})

test('switching quick creation to steps retains the draft and edit opens the stored type directly', async () => {
  const { props, run } = await drawer()
  run("selectAssistantType('code_analysis', true)")
  props.form.name = 'Keep me'
  props.form.datasource_bindings = [{ datasource_uuid: 'source' }]
  run('useStepByStep()')
  assert.equal(run('quickCreate.value'), false)
  assert.equal(props.form.name, 'Keep me')
  assert.equal(props.form.datasource_bindings.length, 1)
  props.show = false
  await vue.nextTick()
  props.mode = 'edit'
  props.form.mode = 'smart'
  props.form.capability = 'general_chat'
  props.show = true
  await vue.nextTick()
  assert.equal(run('typePickerOpen.value'), false)
  assert.equal(run('wizardStepsMeta.value.length'), 3)
})

test('quick creation submits a connection and only uses a model when explicitly overridden', async () => {
  const { props, run, render, payload } = await drawer({
    runtimeConnections: [
      {
        ref: CODEX_RUNTIME_CONNECTION_REF,
        name: 'Codex ACP',
        default_model_ref: 'connection-model',
        model_source: 'platform_managed',
        subscription_status: 'authorized',
        subscription_models: [{ id: 'codex-model', name: 'Codex model' }]
      },
      { ref: DEFAULT_RUNTIME_CONNECTION_REF, name: 'Deep Agents' }
    ]
  })
  run("selectAssistantType('general_chat', true)")
  props.form.name = 'Connection only'
  props.form.skill_uuids = ['skill']
  run(`selectConnection('${CODEX_RUNTIME_CONNECTION_REF}')`)
  assert.equal(run('canSaveAssistant.value'), true)
  assert.equal(payload().runtime_connection_ref, CODEX_RUNTIME_CONNECTION_REF)
  assert.equal(payload().agent_model_ref, null)
  assert.equal(run('gatewayDefaultLabel.value'), 'defaultConnectionModel')
  assert.match(
    await render(),
    /<details[^>]*><summary[^>]*>lensAdmin\.assistantRuntime\.advancedSettings/
  )

  props.form.agent_model_ref = 'model'
  props.form.visibility = 'tenant'
  props.form.skill_uuids = []
  props.runtimeConnections.push({
    ref: 'tenant-subscription',
    name: 'Tenant subscription',
    model_source: 'instance_managed',
    subscription_status: 'authorized',
    subscription_models: [{ id: 'codex-model', name: 'Codex model' }]
  })
  run("selectConnection('tenant-subscription')")
  assert.equal(run('canSaveAssistant.value'), true)
  assert.equal(payload().runtime_connection_ref, 'tenant-subscription')
  props.form.subscription_model_id = 'codex-model'
  assert.equal(payload().subscription_model_id, 'codex-model')
  assert.equal('agent_model_ref' in payload(), false)
  run(`selectConnection('${DEFAULT_RUNTIME_CONNECTION_REF}')`)
  assert.equal(props.form.runtime_model_mode, 'platform_managed')
  assert.equal(payload().runtime_connection_ref, DEFAULT_RUNTIME_CONNECTION_REF)
  assert.equal(payload().agent_model_ref, 'model')
  assert.equal('subscription_model_id' in payload(), false)
  assert.equal(props.form.subscription_model_id, 'codex-model')
  props.form.agent_model_ref = ''
  assert.equal(payload().agent_model_ref, null)
})

test('the full drawer renders the picker, each type-specific step and quick required resources', async () => {
  const { props, run, render } = await drawer()
  const picker = await render()
  assert.equal((picker.match(/lensAdmin.creation.stepByStep/g) || []).length, 4)
  assert.equal(
    (picker.match(/lensAdmin.creation.quickCreate/g) || []).length,
    4
  )
  assert.doesNotMatch(picker, /common\.save\b/)
  for (const type of [
    'knowledge_qa',
    'code_analysis',
    'general_chat',
    'smart'
  ]) {
    run(`selectAssistantType('${type}')`)
    await vue.nextTick()
    const count = run('wizardStepCount.value')
    for (let step = 1; step <= count; step++) {
      run(`wizardStep.value = ${step}`)
      const html = await render()
      assert.doesNotMatch(html, /assistant-type-picker|assistant-quick-create/)
      assert.equal(
        html.includes('lensAdmin.datasourceSelection.knowledgeRequired'),
        ['knowledge_qa', 'code_analysis'].includes(type) && step === 2
      )
      assert.equal(
        html.includes('lensAdmin.fields.enableCitations'),
        ['knowledge_qa', 'code_analysis'].includes(type) && step === 2
      )
      if (type === 'smart')
        assert.doesNotMatch(html, /lensAdmin.wizard.skillsSection/)
      if (step === count) assert.match(html, /common\.save\b/)
    }
    run(`selectAssistantType('${type}', true)`)
    await vue.nextTick()
    const quick = await render()
    assert.match(quick, /data-testid="assistant-quick-create"/)
    assert.doesNotMatch(quick, /assistant-wizard-sidebar/)
    if (type === 'general_chat')
      assert.doesNotMatch(quick, /lensAdmin.datasourceSelection.title/)
  }
  props.mode = 'edit'
  run('typePickerOpen.value = true')
  assert.doesNotMatch(await render(), /lensAdmin.creation.quickCreate/)
})

test('quick knowledge selections produce valid root bindings and toggling off removes them', async () => {
  const { props, run } = await drawer()
  run("selectAssistantType('knowledge_qa', true)")
  props.form.name = 'Knowledge'
  run('toggleQuickDatasource(props.datasourceOptions[0], true)')
  assert.equal(run('canSaveAssistant.value'), true)
  assert.deepEqual(JSON.parse(JSON.stringify(props.form.datasource_bindings)), [
    {
      datasource_uuid: 'source',
      item_uuid: null,
      mount_name: 'ds_source',
      required: true
    }
  ])
  run('toggleQuickDatasource(props.datasourceOptions[0], false)')
  assert.equal(run('canSaveAssistant.value'), false)
})

test('quick creation submits the advertised defaults through the real payload builder for all types', async () => {
  for (const type of [
    'knowledge_qa',
    'code_analysis',
    'general_chat',
    'smart'
  ]) {
    const { props, run, payload } = await drawer()
    run(`selectAssistantType('${type}', true)`)
    await vue.nextTick()
    props.form.name = `Quick ${type}`
    if (type === 'general_chat') props.form.skill_uuids = ['skill']
    else if (type === 'smart')
      props.form.collaboration_member_uuids = ['member']
    else run('toggleQuickDatasource(props.datasourceOptions[0], true)')
    assert.equal(run('canSaveAssistant.value'), true)
    const data = payload()
    assert.equal(data.agent_model_ref, null)
    assert.equal(data.runtime_connection_ref, DEFAULT_RUNTIME_CONNECTION_REF)
    assert.equal(data.visibility, 'private')
    assert.deepEqual(data.access_grants, [])
    assert.deepEqual(data.settings.execution_budget, {
      max_tokens: 0,
      max_agent_turns: 0
    })
    assert.deepEqual(data.settings.retrieval_policy, {
      exclude_extensions: [],
      exclude_dirs: []
    })
    assert.deepEqual(data.mcp_bindings, [])
    assert.deepEqual(data.plugin_bindings, [])
    assert.equal(data.mode, type === 'smart' ? 'smart' : 'direct')
    assert.equal(data.skill_bindings.length, type === 'general_chat' ? 1 : 0)
    assert.equal(
      data.datasource_bindings.length,
      ['code_analysis', 'knowledge_qa'].includes(type) ? 1 : 0
    )
    if (type === 'smart')
      assert.deepEqual(data.collaboration_member_uuids, ['member'])
  }
})

test('narrowing a quick knowledge selection binds only the remaining active resources', async () => {
  const { run, payload } = await drawer({
    datasourceOptions: [
      {
        uuid: 'source',
        status: 'active',
        items: [
          { uuid: 'docs', status: 'active' },
          { uuid: 'examples', status: 'active' },
          { uuid: 'archive', status: 'disabled' }
        ]
      }
    ]
  })
  run("selectAssistantType('knowledge_qa', true)")
  run('toggleQuickDatasource(props.datasourceOptions[0], true)')
  run('useStepByStep(); wizardStep.value = 2')
  run(
    'selectSource(props.datasourceOptions[0], props.datasourceOptions[0].items[0], false)'
  )
  assert.deepEqual(
    payload().datasource_bindings.map((row) => row.item_uuid),
    ['examples']
  )
  assert.equal(run('canProceedWizard.value'), true)

  run('selectSource(props.datasourceOptions[0], null, true)')
  assert.deepEqual(
    payload()
      .datasource_bindings.map((row) => row.item_uuid)
      .sort(),
    ['docs', 'examples']
  )
  run('selectSource(props.datasourceOptions[0], null, false)')
  assert.equal(run('canProceedWizard.value'), false)
})

test('citation display is enabled on quick create and configurable on knowledge assistants', async () => {
  const { props, run, payload } = await drawer()
  run("selectAssistantType('knowledge_qa', true)")
  assert.equal(payload().settings.features.citations, true)

  props.form.settings = { features: { retained_feature: true } }
  run('useStepByStep(); wizardStep.value = 2')
  props.form.enable_citations = false
  assert.equal(payload().settings.features.citations, false)
  assert.equal(payload().settings.features.retained_feature, true)

  run("selectAssistantType('knowledge_qa', true)")
  assert.equal(payload().settings.features.citations, true)

  run("selectAssistantType('general_chat', true)")
  assert.equal('citations' in payload().settings.features, false)
})

test('step-by-step final save retains Skill environment and plugin dependency validation', async () => {
  const { props, run } = await drawer({
    skills: [
      {
        uuid: 'skill',
        definition: { environment: [{ name: 'TOKEN', required: true }] }
      }
    ]
  })
  run("selectAssistantType('general_chat')")
  props.form.name = 'Configured'
  props.form.slug = 'configured'
  props.form.agent_model_ref = 'model'
  props.form.skill_uuids = ['skill']
  run('wizardStep.value = 3')
  assert.equal(run('canSaveAssistant.value'), false)
  props.form.skill_environment_drafts.skill = {
    values: { TOKEN: 'input-only' }
  }
  assert.equal(run('canSaveAssistant.value'), true)
  props.skills[0].definition.required_plugins = [
    { plugin: 'github', capabilities: ['issues.read'] }
  ]
  assert.equal(run('canSaveAssistant.value'), false)
  props.skills[0].definition.required_plugins = []
  assert.equal(run('canSaveAssistant.value'), true)
})

test('tool disclosures keep selected bindings when they are closed independently', async () => {
  const { props, run, payload } = await drawer({
    mcps: [{ uuid: 'mcp', enabled: true }]
  })
  assert.equal(run("toolCatalogOpen('skills')"), false)
  run("toggleToolCatalog('skills')")
  props.form.skill_uuids = ['skill']
  props.form.mcp_uuids = ['mcp']
  assert.equal(run("toolCatalogOpen('mcp')"), true)

  run("toggleToolCatalog('skills')")
  assert.equal(run("toolCatalogOpen('skills')"), false)
  assert.equal(run("toolCatalogOpen('mcp')"), true)
  assert.equal(payload().skill_bindings[0].skill_uuid, 'skill')
  assert.equal(payload().mcp_bindings[0].mcp_uuid, 'mcp')
})

test('share visibility is locked for a tenant assistant and editable for a public assistant', async () => {
  const { props, run, render, payload } = await drawer()
  run("selectAssistantType('knowledge_qa', false); wizardStep.value = 4")
  props.form.visibility = 'tenant'
  props.form.public_share_policy = 'public'
  const tenant = await render()
  const shareInputs = (html) =>
    html.match(/<input[^>]+name="assistant-share-policy"[^>]*>/g)
  assert.equal(shareInputs(tenant).length, 2)
  assert.ok(shareInputs(tenant).every((input) => input.includes('disabled')))
  assert.match(shareInputs(tenant)[1], /checked/)

  props.form.visibility = 'public'
  const shared = await render()
  assert.equal(shareInputs(shared).length, 3)
  assert.ok(shareInputs(shared).every((input) => !input.includes('disabled')))
  assert.match(shareInputs(shared)[0], /checked/)
  assert.equal(payload().settings.public_share.policy, 'public')
})

test('authorization offers tenant visibility and preserves it in the saved payload', async () => {
  const { props, run, render, payload } = await drawer()
  run("selectAssistantType('general_chat'); wizardStep.value = 3")
  props.form.visibility = 'tenant'
  props.form.name = 'Tenant helper'
  const html = await render()
  assert.match(html, /value="tenant"/)
  assert.match(html, /lensAdmin.visibility.tenant/)
  assert.equal(payload().visibility, 'tenant')
  assert.deepEqual(payload().access_grants, [])
})

test('created Skills preserve the draft, bind only the returned eligible ID and open Tools when setup is needed', async () => {
  const { props, run } = await drawer({
    skills: [
      { uuid: 'existing', enabled: true, definition: {} },
      { uuid: 'unrelated', enabled: true, definition: {} },
      { uuid: 'disabled', enabled: false, definition: {} },
      {
        uuid: 'created',
        enabled: true,
        definition: { environment: [{ name: 'TOKEN', required: true }] }
      }
    ]
  })
  run("selectAssistantType('general_chat', true)")
  props.form.name = 'Keep this draft'
  props.form.agent_model_ref = 'model'
  props.form.skill_uuids = ['existing']
  props.resourceHandoff = {
    kind: 'skills',
    ids: ['disabled', 'created', 'created']
  }
  await vue.nextTick()
  assert.equal(props.form.name, 'Keep this draft')
  assert.equal(props.form.agent_model_ref, 'model')
  assert.deepEqual(Array.from(props.form.skill_uuids), ['existing', 'created'])
  assert.equal(run('activeStepKey.value'), 'tools')
  assert.equal(run('quickCreate.value'), false)
  assert.equal(run("toolCatalogOpen('skills')"), true)
})

test('knowledge handoff respects eligibility and binds only active child items in the full wizard', async () => {
  const { props, run } = await drawer({
    datasourceOptions: [
      { uuid: 'unrelated', status: 'active' },
      { uuid: 'disabled', status: 'disabled' },
      {
        uuid: 'created',
        status: 'active',
        source_type: 'gitlab',
        items: [
          { uuid: 'active', status: 'active' },
          { uuid: 'inactive', status: 'disabled' }
        ]
      }
    ]
  })
  run("selectAssistantType('knowledge_qa', false); wizardStep.value = 2")
  props.resourceHandoff = { kind: 'knowledge', ids: ['created', 'disabled'] }
  await vue.nextTick()
  assert.equal(run('activeStepKey.value'), 'execution')
  assert.deepEqual(JSON.parse(JSON.stringify(props.form.datasource_bindings)), [
    {
      datasource_uuid: 'created',
      item_uuid: 'active',
      mount_name: 'ds_created_active',
      required: true
    }
  ])
})

test('a failed catalog refresh is retryable and a late response cannot select resources in a new draft', async () => {
  const page = await readFile(
    new URL('../src/pages/lens/Assistants.vue', import.meta.url),
    'utf8'
  )
  const draft = { capability: 'knowledge_qa', datasource_bindings: [] }
  let finishRefresh
  const requests = []
  const state = {
    form: vue.ref(draft),
    pendingResources: vue.shallowRef({
      knowledge: {
        draft: null,
        capability: 'knowledge_qa',
        ids: ['created']
      }
    }),
    resourceCatalogs: vue.ref({ knowledge: { status: 'ready' } }),
    resourceHandoff: vue.shallowRef(null),
    showDrawer: vue.ref(true),
    canCreateResources: vue.ref(true),
    refreshResourceCatalog: async (kind, ids) => {
      requests.push([kind, Array.from(ids)])
      if (requests.length === 1) return false
      if (requests.length === 3) {
        await new Promise((resolve) => {
          finishRefresh = resolve
        })
      }
      return true
    }
  }
  const pending = state.pendingResources.value.knowledge
  pending.draft = state.form.value
  const context = vm.createContext(state)
  vm.runInContext(
    page.match(/async function retryResourceCatalog\([^]*?\n}/)[0],
    context
  )
  const retry = () =>
    vm.runInContext("retryResourceCatalog('knowledge')", context)
  await retry()
  assert.equal(state.pendingResources.value.knowledge, pending)
  assert.equal(state.resourceHandoff.value, null)

  await retry()
  assert.deepEqual(requests, [
    ['knowledge', ['created']],
    ['knowledge', ['created']]
  ])
  assert.deepEqual(Array.from(state.resourceHandoff.value.ids), ['created'])
  assert.equal(state.pendingResources.value.knowledge, undefined)

  state.resourceHandoff.value = null
  state.pendingResources.value = { knowledge: pending }
  const outstanding = retry()
  state.form.value = { capability: 'knowledge_qa' }
  finishRefresh()
  await outstanding
  assert.equal(state.resourceHandoff.value, null)
})
