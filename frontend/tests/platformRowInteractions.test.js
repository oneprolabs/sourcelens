import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import * as vue from 'vue'
import { renderToString } from '@vue/server-renderer'
import { publicTenantStatus } from '../src/admin/utils/tenantStatus.js'
import { publicApiKeyStatus } from '../src/admin/utils/apiKeyStatus.js'
import { Ban, Eye, Mail, Pause, Play, Shield, Trash2 } from '@lucide/vue'

function nodes(node) {
  if (!node || typeof node !== 'object') return []
  return [
    node,
    ...(Array.isArray(node.children) ? node.children.flatMap(nodes) : [])
  ]
}

async function renderRow(file, loop, state, directory = 'Platform') {
  const source = await readFile(
    new URL(`../src/admin/pages/${directory}/${file}.vue`, import.meta.url),
    'utf8'
  )
  const marker = source.indexOf(`v-for="${loop}"`)
  const start = source.lastIndexOf('<tr', marker)
  const end = source.indexOf('</tr>', marker) + '</tr>'.length
  assert.ok(marker >= 0 && start >= 0 && end > marker)
  const render = vue.compile(
    `<table><tbody>${source.slice(start, end)}</tbody></table>`
  )
  let tree
  const menu = { render: () => null }
  const app = vue.createSSRApp({
    setup() {
      return () => {
        tree = render({ publicTenantStatus, publicApiKeyStatus, ...state }, [])
        return tree
      }
    }
  })
  app.component('RowActionMenu', menu)
  app.component('KeyRound', { render: () => null })
  app.component('Layers', { render: () => null })
  await renderToString(app)
  return { tree, menu }
}

function click(node, parent, currentTarget) {
  let stopped = false
  node.props.onClick?.({
    currentTarget,
    stopPropagation: () => {
      stopped = true
    }
  })
  if (!stopped && parent !== node) parent.props.onClick?.({})
}

test('tenant row and keyboard-accessible name open its summary while the menu stays separate', async () => {
  const calls = []
  const tenant = {
    uuid: 't1',
    name: 'Example',
    status: 'active',
    slug: 'example',
    run_count_7d: 3412
  }
  const { tree, menu } = await renderRow(
    'PlatformTenants',
    'tenant in visibleTenants',
    {
      visibleTenants: [tenant],
      selectedIds: [],
      startingTenantId: null,
      Eye,
      Mail,
      Ban,
      Play,
      Shield,
      t: (key) => key,
      n: new Intl.NumberFormat('en').format,
      tenantInitial: () => 'E',
      tenantAdminEmails: () => '',
      tenantStatusLabel: () => 'Active',
      formatRelativeTime: () => '',
      locale: 'en',
      handleAction: (action, item) => calls.push([action, item.uuid])
    }
  )
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  assert.equal(
    all.find(
      (node) => node.props?.['data-label'] === 'management.platformRuns7d'
    ).children,
    '3,412'
  )
  const name = all.find((node) => node.type === 'button')
  const actionCell = all.find(
    (node) => node.type === 'td' && node.props?.class === 'tenant-actions'
  )
  const checkCell = all.find(
    (node) => node.type === 'td' && node.props?.class === 'tenant-check'
  )
  click(row, row)
  click(name, row)
  click(actionCell, row)
  click(checkCell, row)
  assert.deepEqual(calls, [
    ['summary', 't1'],
    ['summary', 't1']
  ])
  all.find((node) => node.type === menu).props.onSelect('enter')
  assert.deepEqual(calls.at(-1), ['enter', 't1'])
})

test('member row and name open ownership without the action menu triggering it', async () => {
  const opened = []
  const entered = []
  const rowData = {
    id: 1,
    name: 'Example',
    email: 'example@example.invalid',
    tenant: { uuid: 't1', name: 'Tenant' },
    role: 'tenant_admin',
    status: 'active',
    api_key_count: 0
  }
  const { tree, menu } = await renderRow('PlatformMembers', 'row in rows', {
    rows: [rowData],
    t: (key) => key,
    initial: () => 'E',
    roleLabel: () => 'Admin',
    statusLabel: () => 'Active',
    dateTimeLabel: () => '',
    apiKeyLastUsedLabel: () => '',
    openOwnership: (row) => opened.push(row.id),
    memberActions: () => [
      { key: 'enter' },
      { key: 'ownership' },
      { key: 'api-keys' }
    ],
    handleMemberAction: (action, row) =>
      entered.push([action, row.tenant.uuid]),
    loading: false,
    startingTenantId: null
  })
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  const name = all.find((node) => node.type === 'button')
  const actionCell = all.find(
    (node) =>
      node.type === 'td' && node.props?.class === 'platform-members-actions'
  )
  click(row, row)
  click(name, row)
  click(actionCell, row)
  assert.deepEqual(opened, [1, 1])
  all.find((node) => node.type === menu).props.onSelect('enter')
  assert.deepEqual(entered, [['enter', 't1']])
})

test('tenant statistics row opens the summary without menu actions bubbling', async () => {
  const calls = []
  const rowData = {
    uuid: 't1',
    name: 'Tenant',
    status: 'active',
    active_member_count: 1,
    member_count: 2,
    assistant_count: 1,
    datasource_count: 1,
    run_count: 0,
    tokens: 0,
    costs: [],
    like_rate: null,
    running_count: 0
  }
  const { tree, menu } = await renderRow(
    'PlatformTenantStats',
    'row in visibleRows',
    {
      visibleRows: [rowData],
      t: (key) => key,
      tenantInitial: () => 'T',
      tenantStatusLabel: () => 'Active',
      formatNumber: (value) => value,
      formatRatio: (part, total) => `${part} / ${total}`,
      formatPercent: () => '—',
      formatCosts: () => '—',
      failureClass: () => '',
      formatFailureRate: () => '—',
      formatDuration: () => '—',
      startingTenantId: null,
      handleAction: (action, row) => calls.push([action, row.uuid])
    }
  )
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  const name = all.find((node) => node.type === 'button')
  const actionCell = all.find(
    (node) =>
      node.type === 'td' && node.props?.class?.includes('tenant-stats-action')
  )
  click(row, row)
  click(name, row)
  click(actionCell, row)
  assert.deepEqual(calls, [
    ['summary', 't1'],
    ['summary', 't1']
  ])
  all.find((node) => node.type === menu).props.onSelect('enter')
  assert.deepEqual(calls.at(-1), ['enter', 't1'])
})

test('tenant statistics exposes secondary metrics without opening the tenant summary', async () => {
  const calls = []
  const rowData = {
    uuid: 't1',
    name: 'Tenant',
    status: 'active',
    active_member_count: 3,
    member_count: 8,
    assistant_count: 2,
    datasource_count: 4,
    run_count: 12,
    tokens: 1234,
    costs: { USD: 2.5 },
    p95_duration_ms: 3500,
    like_rate: 75,
    running_count: 1
  }
  const { tree } = await renderRow(
    'PlatformTenantStats',
    'row in visibleRows',
    {
      visibleRows: [rowData],
      t: (key) => key,
      tenantInitial: () => 'T',
      tenantStatusLabel: () => 'Active',
      formatNumber: String,
      formatRatio: (part, total) => `${part} / ${total}`,
      formatPercent: (value) => `${value}%`,
      formatCosts: () => 'USD 2.50',
      failureClass: () => '',
      formatFailureRate: () => '5%',
      formatDuration: () => '3.5 s',
      startingTenantId: null,
      handleAction: (action) => calls.push(action)
    }
  )
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  const detailCell = all.find(
    (node) =>
      node.type === 'td' && node.props?.class === 'tenant-stats-mobile-details'
  )
  const detail = nodes(detailCell)
  assert.ok(detail.some((node) => node.type === 'summary'))
  assert.deepEqual(
    detail.filter((node) => node.type === 'dd').map((node) => node.children),
    ['3 / 8', '2 / 4', '1234', 'USD 2.50', '3.5 s', '75%', '1']
  )
  click(detailCell, row)
  assert.deepEqual(calls, [])
})

test('tenant key row opens details while selection and actions remain independent', async () => {
  const opened = []
  const key = {
    uuid: 'key-1',
    name: 'Example',
    status: 'active',
    scope: 'all',
    key_prefix: 'slk_',
    created_by: 'Owner'
  }
  const { tree } = await renderRow(
    'TenantApiKeys',
    'key in keys',
    {
      keys: [key],
      selectedKeys: ['key-1'],
      loading: false,
      mutating: false,
      bulkAction: '',
      t: (text) => text,
      openDetail: (item) => opened.push(item.uuid),
      rowActions: () => [],
      dateTimeLabel: () => '',
      expiryLabel: () => '',
      lastUsedLabel: () => '',
      statusLabel: () => 'Active'
    },
    'Management'
  )
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  const checkCell = all.find(
    (node) => node.type === 'td' && node.props?.class === 'px-4 py-3'
  )
  const actionCell = all.find(
    (node) =>
      node.type === 'td' &&
      node.props?.class?.includes('tenant-api-key-actions')
  )
  const name = all.find((node) => node.type === 'button')
  assert.match(row.props.class, /is-selected/)
  click(row, row)
  click(name, row)
  click(checkCell, row)
  click(actionCell, row)
  assert.deepEqual(opened, ['key-1', 'key-1'])
})

test('tenant key mobile card opens details without selection or menu clicks bubbling', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Management/TenantApiKeys.vue', import.meta.url),
    'utf8'
  )
  const marker = source.indexOf('class="admin-key-mobile-list"')
  const start = source.indexOf('<article', marker)
  const end = source.indexOf('</article>', start) + '</article>'.length
  assert.ok(marker >= 0 && start > marker && end > start)
  const render = vue.compile(`<div>${source.slice(start, end)}</div>`)
  const opened = []
  const key = { uuid: 'key-1', name: 'Example', status: 'active' }
  let tree
  const app = vue.createSSRApp({
    setup: () => () => {
      tree = render(
        {
          keys: [key],
          selectedKeys: ['key-1'],
          loading: false,
          mutating: false,
          bulkAction: '',
          t: (text) => text,
          openDetail: (item) => opened.push(item.uuid),
          rowActions: () => [],
          dateTimeLabel: () => '',
          expiryLabel: () => '',
          lastUsedLabel: () => '',
          statusLabel: () => 'Active'
        },
        []
      )
      return tree
    }
  })
  app.component('KeyRound', { render: () => null })
  app.component('RowActionMenu', { render: () => null })
  await renderToString(app)
  const all = nodes(tree)
  const card = all.find((node) => node.type === 'article')
  const selection = all.find(
    (node) => node.props?.class === 'tenant-api-key-card-selection'
  )
  assert.ok(nodes(selection).some((node) => node.type === 'input'))
  const name = all.find((node) => node.type === 'button')
  const actions = all.find(
    (node) => node.props?.class === 'admin-group-card-actions'
  )
  assert.match(card.props.class, /is-selected/)
  click(card, card)
  click(name, card)
  click(selection, card)
  click(actions, card)
  assert.deepEqual(opened, ['key-1', 'key-1'])
})

test('group row opens members from the row or name without selection or menu bubbling', async () => {
  const opened = []
  const group = { uuid: 'group-1', name: 'Engineering', member_count: 2 }
  const { tree } = await renderRow(
    'TenantGroups',
    'group in pagedGroups',
    {
      pagedGroups: [group],
      selectedGroups: [group],
      loading: false,
      t: (text) => text,
      formatGroupDate: () => '',
      dateTimeLabel: () => '',
      openDetail: (item, mode, trigger) =>
        opened.push([item.uuid, mode, trigger]),
      groupActions: [],
      toggleGroup() {}
    },
    'Management'
  )
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  const name = all.find((node) => node.type === 'button')
  const checkCell = all.find(
    (node) => node.type === 'td' && node.props?.class === 'px-4 py-3'
  )
  const actions = all.find(
    (node) =>
      node.type === 'td' && node.props?.class?.includes('tenant-group-actions')
  )
  assert.match(row.props.class, /is-selected/)
  const nameControl = {}
  click(row, row, { querySelector: () => nameControl })
  click(name, row, nameControl)
  click(checkCell, row)
  click(actions, row)
  assert.deepEqual(opened, [
    ['group-1', 'members', nameControl],
    ['group-1', 'members', nameControl]
  ])
})

test('group mobile card keeps its checkbox and actions separate from the detail entry', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Management/TenantGroups.vue', import.meta.url),
    'utf8'
  )
  const marker = source.indexOf('class="admin-group-mobile-list"')
  const start = source.indexOf('<article', marker)
  const end = source.indexOf('</article>', start) + '</article>'.length
  const render = vue.compile(`<div>${source.slice(start, end)}</div>`)
  const opened = []
  const group = { uuid: 'group-1', name: 'Engineering' }
  let tree
  const app = vue.createSSRApp({
    setup: () => () => {
      tree = render(
        {
          pagedGroups: [group],
          selectedGroups: [group],
          loading: false,
          t: (text) => text,
          formatGroupDate: () => '',
          dateTimeLabel: () => '',
          openDetail: (item, mode, trigger) =>
            opened.push([item.uuid, mode, trigger]),
          groupActions: [],
          toggleGroup() {}
        },
        []
      )
      return tree
    }
  })
  app.component('Layers', { render: () => null })
  app.component('RowActionMenu', { render: () => null })
  await renderToString(app)
  const all = nodes(tree)
  const card = all.find((node) => node.type === 'article')
  const check = all.find((node) => node.type === 'input')
  const name = all.find((node) => node.type === 'button')
  const actions = all.find(
    (node) => node.props?.class === 'admin-group-card-actions'
  )
  assert.match(card.props.class, /is-selected/)
  const nameControl = {}
  click(card, card, { querySelector: () => nameControl })
  click(name, card, nameControl)
  click(check, card)
  click(actions, card)
  assert.deepEqual(opened, [
    ['group-1', 'members', nameControl],
    ['group-1', 'members', nameControl]
  ])
})

test('audit row and action button open details while the menu stays separate', async () => {
  const opened = []
  const rowData = {
    uuid: 'audit-1',
    action: 'tenant.update',
    created_at: '2026-01-01T00:00:00Z',
    result: 'success',
    tenant: { name: 'Tenant' }
  }
  const { tree, menu } = await renderRow('PlatformAudit', 'row in rows', {
    rows: [rowData],
    Eye,
    t: (key) => key,
    formatDate: () => 'Date',
    formatAuditTableDate: () => 'Date',
    auditType: () => 'tenant',
    auditTypeLabel: () => 'Tenant',
    actionLabel: () => 'Update',
    resourceLabel: () => '',
    resultClass: () => 'is-success',
    resultLabel: () => 'Success',
    openDetail: (row) => opened.push(row.uuid)
  })
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  const name = all.find((node) => node.type === 'button')
  const actionCell = all.find(
    (node) => node.type === 'td' && node.props?.class === 'audit-actions'
  )
  click(row, row)
  click(name, row)
  click(actionCell, row)
  assert.deepEqual(opened, ['audit-1', 'audit-1'])
  all.find((node) => node.type === menu).props.onSelect('detail')
  assert.deepEqual(opened, ['audit-1', 'audit-1', 'audit-1'])
})

test('platform key selection and menu do not open details; row and name do', async () => {
  const opened = []
  const actions = []
  const rowData = {
    uuid: 'k1',
    name: 'Example',
    token: 'unused',
    tenant: { name: 'Tenant' },
    status: 'active',
    raw_status: 'active',
    assistant_uuids: []
  }
  const { tree, menu } = await renderRow('PlatformApiKeys', 'row in rows', {
    rows: [rowData],
    Eye,
    Pause,
    Trash2,
    selectedKeys: [],
    loading: false,
    mutating: false,
    bulkAction: '',
    t: (key) => key,
    maskedKey: () => 'masked',
    dateTimeLabel: () => '',
    expiryLabel: () => '',
    lastUsedLabel: () => '',
    countLabel: () => '0',
    statusLabel: () => 'Active',
    openDetail: (row) => opened.push(row.uuid),
    forceAction: (row, action) => actions.push([row.uuid, action])
  })
  const all = nodes(tree)
  const row = all.find((node) => node.type === 'tr')
  const name = all.find((node) => node.type === 'button')
  const checkboxCell = all.find(
    (node) =>
      node.type === 'td' && node.props?.class === 'platform-api-keys-check'
  )
  const actionCell = all.find(
    (node) =>
      node.type === 'td' && node.props?.class === 'platform-api-keys-actions'
  )
  click(row, row)
  click(name, row)
  click(checkboxCell, row)
  click(actionCell, row)
  assert.deepEqual(opened, ['k1', 'k1'])
  all.find((node) => node.type === menu).props.onSelect('disable')
  assert.deepEqual(actions, [['k1', 'disable']])
})
