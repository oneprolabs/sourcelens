import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { compileScript, parse } from '@vue/compiler-sfc'
import { renderToString } from '@vue/server-renderer'
import * as vue from 'vue'
import {
  getManagementEntry,
  isPlatformAdmin
} from '../src/utils/platformAccess.js'

async function dock({
  user,
  delegation = null,
  endDelegation = async () => {}
}) {
  const source = await readFile(
    new URL('../src/components/lens/UserDock.vue', import.meta.url),
    'utf8'
  )
  const { descriptor } = parse(source)
  const script = descriptor.scriptSetup.content.replace(
    /^import[^]*? from ['"][^'"]+['"]\n/gm,
    ''
  )
  const paths = []
  const errors = []
  const userStore = vue.reactive({
    isAuthenticated: true,
    userInfo: user,
    delegation,
    userHasFeature: () =>
      Boolean(
        user.platform_role === 'super_admin' ||
          user.tenant_role === 'tenant_admin'
      ),
    clearDelegation() {
      this.delegation = null
    }
  })
  const props = { collapsed: false, isMobile: false, demoRole: '' }
  const context = vm.createContext({
    ...vue,
    useId: () => 'dock',
    defineProps: () => props,
    defineEmits: () => () => {},
    useI18n: () => ({ t: (key) => key }),
    useRouter: () => ({
      currentRoute: { value: { fullPath: '/lens/chat' } },
      push: async (path) =>
        paths.push({ path, delegation: userStore.delegation })
    }),
    useUserStore: () => userStore,
    useUiStore: () => ({}),
    usePreferencesStore: () => ({}),
    useToast: () => ({ showError: (message) => errors.push(message) }),
    onClickOutside() {},
    useElementSize: () => ({ height: vue.ref(0) }),
    saveAdminReturnPath() {},
    getManagementEntry,
    isPlatformAdmin,
    endTenantDelegation: endDelegation,
    Ellipsis: { render: () => null },
    LogIn: { render: () => null },
    Building2: { render: () => null },
    Globe: { render: () => null },
    CircleHelp: { render: () => null },
    BaseButton: { render: () => null },
    BaseModal: { render: () => null }
  })
  vm.runInContext(script, context)
  vm.runInContext('dockMenuOpen.value = true', context)
  const names = Object.keys(compileScript(descriptor, { id: 'dock' }).bindings)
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
  app.component('RouterLink', {
    props: ['to'],
    template: '<a :href="to"><slot /></a>'
  })
  app.component('i18n-t', {
    template: '<span><slot name="mention" /><slot name="thinking" /></span>'
  })
  for (const name of [
    'Ellipsis',
    'LogIn',
    'Building2',
    'Globe',
    'CircleHelp',
    'BaseButton',
    'BaseModal'
  ])
    app.component(name, { render: () => null })
  return { html: await renderToString(app), context, paths, errors, userStore }
}

test('dual-role users see separate platform and own-tenant entries', async () => {
  const result = await dock({
    user: {
      platform_role: 'super_admin',
      tenant_role: 'tenant_admin',
      tenant_admin_access: true
    }
  })
  assert.match(result.html, /management\.platformConsole/)
  assert.match(result.html, /management\.tenantConsole/)
  assert.match(result.html, /href="\/management\/platform\/overview"/)
  assert.match(
    result.html,
    /<button[^>]*>[\s\S]*?management\.tenantConsole<\/span><\/button>/
  )
  await vm.runInContext('openMyTenant()', result.context)
  assert.equal(result.paths[0].path, '/management/overview')
  assert.equal(result.paths[0].delegation, null)
})

test('single-role users do not get an unauthorized extra entry', async () => {
  const platform = await dock({
    user: { platform_role: 'super_admin', tenant_admin_access: false }
  })
  assert.match(platform.html, /management\.platformConsole/)
  assert.doesNotMatch(platform.html, /management\.tenantConsole/)
  const tenant = await dock({
    user: { tenant_role: 'tenant_admin', tenant_admin_access: true }
  })
  assert.match(tenant.html, /management\.tenantConsole/)
  assert.doesNotMatch(tenant.html, /management\.platformConsole/)
  const member = await dock({ user: { tenant_role: 'member' } })
  assert.doesNotMatch(
    member.html,
    /management\.tenantConsole|management\.platformConsole/
  )
})

test('opening own tenant ends an active delegation first and keeps it on failure', async () => {
  const user = {
    id: 1,
    platform_role: 'super_admin',
    tenant_role: 'tenant_admin',
    tenant_admin_access: true
  }
  const delegation = { delegation_id: 'other-tenant' }
  const calls = []
  const success = await dock({
    user,
    delegation,
    endDelegation: async (id) => calls.push(id)
  })
  await vm.runInContext('openMyTenant()', success.context)
  assert.deepEqual(calls, ['other-tenant'])
  assert.equal(success.paths[0].delegation, null)
  const failure = await dock({
    user,
    delegation,
    endDelegation: async () => {
      throw new Error('offline')
    }
  })
  await vm.runInContext('openMyTenant()', failure.context)
  assert.equal(failure.userStore.delegation.delegation_id, 'other-tenant')
  assert.equal(failure.paths.length, 0)
  assert.equal(failure.errors.length, 1)
})

test('a changed delegation or user is not overwritten while ending delegation', async () => {
  for (const change of [
    (store) => {
      store.delegation = { delegation_id: 'new-delegation' }
    },
    (store) => {
      store.userInfo = {
        id: 2,
        platform_role: 'super_admin',
        tenant_admin_access: true
      }
    }
  ]) {
    let finish
    const pending = new Promise((resolve) => {
      finish = resolve
    })
    const result = await dock({
      user: { id: 1, platform_role: 'super_admin', tenant_admin_access: true },
      delegation: { delegation_id: 'old-delegation' },
      endDelegation: () => pending
    })
    const action = vm.runInContext('openMyTenant()', result.context)
    change(result.userStore)
    finish()
    await action
    assert.notEqual(result.userStore.delegation, null)
    assert.equal(result.paths.length, 0)
  }
})
