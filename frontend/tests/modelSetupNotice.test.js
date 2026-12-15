import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import * as vue from 'vue'
import {
  canManageTenantModels,
  modelSetupErrorKey
} from '../src/utils/modelSetup.js'

async function notice({
  role = 'member',
  configured = false,
  delegation = null,
  error = null
} = {}) {
  const source = await readFile(
    new URL('../src/components/lens/ModelSetupNotice.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const script = descriptor.scriptSetup.content.replace(
    /^import[^]*? from ['"][^'"]+['"]\n/gm,
    ''
  )
  let mounted
  const context = vm.createContext({
    ...vue,
    onMounted: (callback) => {
      mounted = callback
    },
    useI18n: () => ({ t: (key) => key }),
    useUserStore: () => ({ userInfo: { tenant_role: role }, delegation }),
    canManageTenantModels,
    getModelAvailability: async () => {
      if (error) throw error
      return { model_configured: configured }
    }
  })
  vm.runInContext(script, context)
  await mounted()
  const names = Object.keys(
    compileScript(descriptor, { id: 'notice' }).bindings
  )
  const state = vm.runInContext(
    `({${names.map((name) => `${name}: typeof ${name} === 'undefined' ? undefined : ${name}`).join(',')}})`,
    context
  )
  const app = vue.createSSRApp({
    setup: () => state,
    template: descriptor.template.content
  })
  app.component('RouterLink', {
    props: ['to'],
    template: '<a :href="to"><slot /></a>'
  })
  return renderToString(app)
}

test('tenant administrators receive a model configuration link', async () => {
  const html = await notice({ role: 'tenant_admin' })
  assert.match(html, /lens\.modelSetup\.admin/)
  assert.match(html, /href="\/management\/llm\/config"/)
})

test('members and read-only delegates are directed to a tenant administrator', async () => {
  for (const options of [
    {},
    { role: 'tenant_admin', delegation: { mode: 'readonly' } }
  ]) {
    const html = await notice(options)
    assert.match(html, /lens\.modelSetup\.member/)
    assert.doesNotMatch(html, /management\/llm\/config/)
  }
})

test('configured, unknown, and failed status lookups do not claim a missing model', async () => {
  for (const options of [
    { configured: true },
    { configured: null },
    { error: new Error('offline') }
  ]) {
    const html = await notice(options)
    assert.doesNotMatch(html, /lens\.modelSetup\./)
  }
})

test('smart session and assistant configuration failures use role-specific guidance', () => {
  const admin = { tenant_role: 'tenant_admin' }
  const member = { tenant_role: 'member' }
  assert.equal(
    modelSetupErrorKey('SMART_COLLABORATION_MODEL_NOT_CONFIGURED', admin),
    'lens.modelSetup.admin'
  )
  assert.equal(
    modelSetupErrorKey('SMART_COLLABORATION_MODEL_NOT_CONFIGURED', member),
    'lens.modelSetup.member'
  )
  assert.equal(
    modelSetupErrorKey('agent_model_ref is required for Deep Agents', admin),
    'lens.modelSetup.assistantAdmin'
  )
  assert.equal(
    modelSetupErrorKey('ACP_MODEL_REQUIRED', member),
    'lens.modelSetup.assistantMember'
  )
  assert.equal(modelSetupErrorKey('MODEL_TIMEOUT', admin), '')
})

test('model guidance is available in every supported language', async () => {
  for (const locale of ['zh-CN', 'en', 'es']) {
    const catalog = JSON.parse(
      await readFile(
        new URL(`../src/locales/${locale}.json`, import.meta.url),
        'utf8'
      )
    )
    for (const key of [
      'admin',
      'member',
      'configure',
      'configureAssistant',
      'assistantAdmin',
      'assistantMember'
    ]) {
      assert.ok(catalog.lens.modelSetup[key], `${locale}: ${key}`)
    }
  }
})
