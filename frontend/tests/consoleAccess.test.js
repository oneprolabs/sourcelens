import assert from 'node:assert/strict'
import test from 'node:test'
import { createMemoryHistory, createRouter } from 'vue-router'
import { getTenantMenuSearchItems } from '../src/admin/layout/adminSidebarState.js'
import { adminRoutes } from '../src/admin/routes.js'
import { consoleScopeHeaders } from '../src/utils/consoleScope.js'

import {
  canManageTenantAutomations,
  getProtectedRouteRedirect,
  getManagementEntry,
  hasFeature,
  hasPermission
} from '../src/utils/platformAccess.js'

const platform = { platform_role: 'super_admin' }
const admin = { tenant_role: 'tenant_admin' }

test('evaluation routes admit tenant administrators without legacy staff permissions', () => {
  assert.equal(hasPermission(admin, 'lens.run_evaluations'), true)
  assert.equal(hasPermission(platform, 'lens.run_evaluations'), true)
  assert.equal(
    hasPermission({ tenant_role: 'member' }, 'lens.run_evaluations'),
    false
  )
  assert.equal(hasPermission(admin, 'lens.other_permission'), false)
})

test('built-in admin roles can open their console without legacy staff', () => {
  assert.equal(hasFeature(platform, 'admin_console'), true)
  assert.equal(hasFeature(admin, 'admin_console'), true)
  assert.equal(getManagementEntry(platform), '/management/platform/overview')
  assert.equal(getManagementEntry(admin), '/management/overview')
})

test('tenant staff and regular members reach the forbidden page when denied', () => {
  assert.equal(
    getProtectedRouteRedirect(
      { ...admin, is_staff: true },
      { console: 'platform' }
    ),
    '/403'
  )
  assert.equal(
    getProtectedRouteRedirect({ tenant_role: 'member' }, { console: 'tenant' }),
    '/403'
  )
  assert.equal(
    getProtectedRouteRedirect(platform, { console: 'platform' }),
    null
  )
})

test('platform users need active delegation to enter tenant content', () => {
  assert.equal(
    getProtectedRouteRedirect(platform, { console: 'tenant' }),
    '/management/platform/tenants'
  )
  const active = {
    delegation_id: 'support',
    expires_at: '2099-01-01T00:00:00Z'
  }
  assert.equal(
    getProtectedRouteRedirect(platform, { console: 'tenant' }, active),
    null
  )
  assert.equal(
    getProtectedRouteRedirect(
      platform,
      { console: 'tenant', tenantIdentityOnly: true },
      active
    ),
    '/management/lens/assistants'
  )
  assert.equal(
    getProtectedRouteRedirect(
      platform,
      { console: 'tenant' },
      { ...active, expires_at: '2000-01-01T00:00:00Z' }
    ),
    '/management/platform/tenants'
  )
})

test('route feature and permission gates deny independently of the console role', () => {
  const meta = {
    console: 'tenant',
    requiredFeature: 'run_evaluations',
    requiredPermission: 'lens.read_project',
    requiredAnyPermission: ['lens.edit_project', 'lens.manage_projects']
  }
  const allowed = {
    tenant_role: 'member',
    access_profile: { visible_features: ['admin_console', 'run_evaluations'] },
    permissions: ['lens.read_project', 'lens.manage_projects']
  }
  assert.equal(getProtectedRouteRedirect(allowed, meta), null)
  for (const user of [
    { ...allowed, access_profile: { visible_features: ['admin_console'] } },
    { ...allowed, permissions: ['lens.manage_projects'] },
    { ...allowed, permissions: ['lens.read_project'] }
  ]) {
    assert.equal(getProtectedRouteRedirect(user, meta), '/403')
  }
})

test('legacy task URLs redirect to guarded platform pages and retain filters', async () => {
  for (const section of ['list', 'stats', 'settings']) {
    for (const user of [platform, { ...admin, is_staff: true }]) {
      const router = createRouter({
        history: createMemoryHistory(),
        routes: [
          { path: '/403', component: {} },
          ...adminRoutes.map((route) => ({ ...route, component: {} }))
        ]
      })
      router.beforeEach(
        (to) => getProtectedRouteRedirect(user, to.meta) || true
      )
      await router.push(
        `/management/task-management/${section}?execution_id=42#details`
      )
      const current = router.currentRoute.value
      if (user === platform) {
        assert.equal(current.path, `/management/platform/tasks/${section}`)
        assert.equal(current.meta.console, 'platform')
        assert.equal(current.query.execution_id, '42')
        assert.equal(current.hash, '#details')
      } else {
        assert.equal(current.fullPath, '/403')
      }
    }
  }
})

test('a dual-role platform admin can open their own tenant without delegation', () => {
  const own = {
    ...platform,
    tenant_admin_access: true
  }
  assert.equal(
    getProtectedRouteRedirect(own, {
      console: 'tenant',
      tenantIdentityOnly: true
    }),
    null
  )
  assert.equal(
    getProtectedRouteRedirect(
      own,
      { console: 'tenant', tenantIdentityOnly: true },
      { delegation_id: 'support', expires_at: '2099-01-01T00:00:00Z' }
    ),
    '/management/lens/assistants'
  )
})

test('automation appears and opens for administrators in their own tenant or active delegation', () => {
  const path = '/management/lens/automations'
  const { meta } = adminRoutes.find((route) => route.path === path)
  const tenantAdmin = { ...admin, tenant_admin_access: true }
  const dualRole = { ...tenantAdmin, ...platform }
  const active = {
    delegation_id: 'support',
    expires_at: '2099-01-01T00:00:00Z'
  }
  const expired = { ...active, expires_at: '2000-01-01T00:00:00Z' }

  for (const [user, delegation, allowed] of [
    [tenantAdmin, null, true],
    [dualRole, null, true],
    [platform, active, true],
    [platform, null, false],
    [dualRole, expired, false],
    [{ tenant_role: 'member' }, null, false]
  ]) {
    const items = getTenantMenuSearchItems({
      adminConsole: hasFeature(user, 'admin_console'),
      automations: canManageTenantAutomations(user, delegation)
    })
    assert.equal(
      items.some((item) => item.path === path),
      allowed
    )
    assert.equal(
      getProtectedRouteRedirect(user, meta, delegation) === null,
      allowed
    )
  }
})

test('requests distinguish platform, own tenant, and delegated tenant consoles', () => {
  assert.deepEqual(consoleScopeHeaders('/management/platform/overview'), {})
  assert.deepEqual(consoleScopeHeaders('/management/overview'), {
    'X-Console-Scope': 'tenant'
  })
  assert.deepEqual(
    consoleScopeHeaders('/management/overview', {
      getItem: () => '{"delegation_id":"support"}'
    }),
    { 'X-Delegation-ID': 'support' }
  )
})

test('platform requests ignore a retained tenant delegation without clearing it', () => {
  const storage = new Map([
    ['tenant_delegation', '{"delegation_id":"support"}']
  ])
  const session = {
    getItem: (key) => storage.get(key),
    removeItem: (key) => storage.delete(key)
  }
  for (const path of [
    '/management/platform/overview',
    '/management/platform/tenants'
  ]) {
    assert.deepEqual(consoleScopeHeaders(path, session), {})
  }
  assert.deepEqual(consoleScopeHeaders('/management/overview', session), {
    'X-Delegation-ID': 'support'
  })
})
