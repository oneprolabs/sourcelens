import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import * as vue from 'vue'
import { renderToString } from '@vue/server-renderer'
import {
  Ban,
  Check,
  Eye,
  KeyRound,
  Pencil,
  Shield,
  Trash2,
  XCircle
} from '@lucide/vue'

const source = () =>
  readFile(new URL('../src/pages/lens/LensNodes.vue', import.meta.url), 'utf8')

function renderCell(contents, key) {
  const label = contents.indexOf(`:data-label="t('${key}')"`)
  assert.notEqual(label, -1, `Expected table cell for ${key}`)
  const start = contents.lastIndexOf('<td', label)
  const end = contents.indexOf('</td>', label) + '</td>'.length
  return vue.compile(
    `<table><tbody><tr>${contents.slice(start, end)}</tr></tbody></table>`
  )
}

test('LensNode page exposes node workload and health data', async () => {
  const contents = await source()

  assert.match(contents, /active_run_count/)
  assert.match(contents, /queued_run_count/)
  assert.match(contents, /awaiting_resume_count/)
  assert.match(contents, /active_assistant_count/)
  assert.match(contents, /lensAdmin.pages.lensnodes.inUse/)
})

test('node workload only shows non-zero resume counts and marks missing metrics', async () => {
  const contents = await source()
  const render = renderCell(contents, 'lensAdmin.columns.workload')
  const { formatOperationMetric, hasOperationMetric } = await import(
    '../src/admin/utils/operationsSummary.js'
  )
  const output = async (row) =>
    renderToString(
      vue.createSSRApp({
        render: () =>
          render(
            {
              row,
              formatOperationMetric,
              hasOperationMetric,
              t: (key, args) =>
                key === 'lensAdmin.fleet.awaitingResumeCount'
                  ? `${args.count} waiting`
                  : key
            },
            []
          )
      })
    )

  const zero = await output({
    active_run_count: 1,
    queued_run_count: 0,
    awaiting_resume_count: 0
  })
  assert.match(zero, /1 \/\s*0/)
  assert.doesNotMatch(zero, /waiting|workloadUnavailable/)
  const pending = await output({
    active_run_count: 1,
    queued_run_count: 0,
    awaiting_resume_count: 2
  })
  assert.match(pending, /2 waiting/)
  const oldPayload = await output({ active_run_count: 1, queued_run_count: 0 })
  assert.doesNotMatch(oldPayload, /waiting|workloadUnavailable/)
  const unavailable = await output({})
  assert.match(unavailable, /workloadUnavailable/)
  const partial = await output({ awaiting_resume_count: 2 })
  assert.match(partial, /2 waiting/)
  assert.match(partial, /workloadUnavailable/)
})

test('node concurrency distinguishes unlimited, a configured limit and missing data', async () => {
  const contents = await source()
  const render = renderCell(contents, 'lensAdmin.columns.tenantConcurrency')
  const output = (row) =>
    renderToString(
      vue.createSSRApp({
        render: () =>
          render(
            {
              row,
              EMPTY_VALUE: '—',
              t: (key, args) => `${key}${args?.count ?? ''}`
            },
            []
          )
      })
    )
  assert.match(await output({ tenant_concurrency_limit: null }), /unlimited/)
  assert.match(await output({ tenant_concurrency_limit: 6 }), /atMost6/)
  assert.match(await output({}), /—/)
  for (const value of [0, -1, 1.5, '6', false]) {
    assert.match(await output({ tenant_concurrency_limit: value }), /—/)
  }
})

test('node visibility shows policy intent and counts excluded tenants', async () => {
  const contents = await source()
  const start = contents.indexOf(
    '<td :data-label="t(\'lensAdmin.pages.lensnodes.visibility\')">'
  )
  const end = contents.indexOf('</td>', start) + '</td>'.length
  const render = vue.compile(
    `<table><tbody><tr>${contents.slice(start, end)}</tr></tbody></table>`
  )
  const output = async (visibility) =>
    renderToString(
      vue.createSSRApp({
        render: () =>
          render(
            {
              row: { visibility },
              EMPTY_VALUE: '—',
              t: (key, args) => `${key}${args?.count ?? ''}`
            },
            []
          )
      })
    )
  const whitelist = await output({
    kind: 'shared',
    policy_mode: 'whitelist',
    tenant_count: 2,
    listed_tenant_count: 2
  })
  assert.match(whitelist, /visibilityWhitelist/)
  assert.match(whitelist, /visibilityTenantCount2/)
  const blacklist = await output({
    kind: 'shared',
    policy_mode: 'blacklist',
    tenant_count: 20,
    listed_tenant_count: 1
  })
  assert.match(blacklist, /visibilityBlacklist/)
  assert.match(blacklist, /visibilityTenantCount1/)
  const unrestricted = await output({
    kind: 'shared',
    policy_mode: 'blacklist',
    tenant_count: 21,
    listed_tenant_count: 0
  })
  assert.match(unrestricted, /visibilityAllShared/)
  assert.doesNotMatch(unrestricted, /visibilityTenantCount/)
  const legacy = await output({ kind: 'shared', tenant_count: 3 })
  assert.match(legacy, /grantedTenants3/)
})

test('LensNode list exposes readable versions and drawer capabilities', async () => {
  const [contents, drawer] = await Promise.all([
    source(),
    readFile(
      new URL('../src/pages/lens/LensNodeDetailDrawer.vue', import.meta.url),
      'utf8'
    )
  ])

  assert.match(contents, /whitespace-nowrap.*text-ink-600/)
  assert.match(contents, /runtimeVersion/)
  assert.match(contents, /protocolVersion/)
  assert.match(drawer, /data-testid="lensnode-capabilities"/)
  assert.match(drawer, /last_heartbeat_at/)
  assert.match(drawer, /supportedTasks/)
  assert.match(drawer, /taskLabel\(/)
})

test('node row opens details while its action menu remains separate', async () => {
  const contents = await source()
  const marker = contents.indexOf('v-for="row in lensnodes"')
  const start = contents.lastIndexOf('<tr', marker)
  const end = contents.indexOf('</tr>', marker) + '</tr>'.length
  const render = vue.compile(
    `<table><tbody>${contents.slice(start, end)}</tbody></table>`
  )
  const node = {
    uuid: 'node-1',
    name: 'Node',
    status: 'online',
    enrollment_status: 'pending',
    visibility: { kind: 'pending' }
  }
  const opened = []
  const actions = []
  let tree
  const menu = { render: () => null }
  const app = vue.createSSRApp({
    setup: () => () => {
      tree = render(
        {
          lensnodes: [node],
          t: (key) => key,
          statusClass: () => '',
          nodeStatusLabel: (status) => status,
          capabilitiesLabel: () => '',
          formatOperationMetric: () => '—',
          hasOperationMetric: () => false,
          formatDateTime: () => '—',
          EMPTY_VALUE: '—',
          Ban,
          Check,
          Eye,
          KeyRound,
          Pencil,
          Shield,
          Trash2,
          XCircle,
          openDetail: (row) => opened.push(row.uuid),
          handleRowAction: (row, action) => actions.push([row.uuid, action])
        },
        []
      )
      return tree
    }
  })
  app.component('Server', { render: () => null })
  app.component('RowActionMenu', menu)
  const rendered = await renderToString(app)
  assert.match(rendered, /online/)
  assert.match(rendered, /tenantSetup\.nodeSelection\.pending/)
  assert.match(rendered, /lensAdmin\.detail\.visibilityDenied/)
  const nodes = (item) =>
    item && typeof item === 'object'
      ? [
          item,
          ...(Array.isArray(item.children) ? item.children.flatMap(nodes) : [])
        ]
      : []
  const all = nodes(tree)
  const row = all.find((item) => item.type === 'tr')
  const name = all.find((item) => item.type === 'button')
  const actionCell = all.find(
    (item) => item.type === 'td' && item.props?.class === 'lensnode-actions'
  )
  const click = (item) => {
    let stopped = false
    item.props.onClick({
      stopPropagation: () => {
        stopped = true
      }
    })
    if (!stopped && item !== row) row.props.onClick({})
  }
  click(row)
  click(name)
  click(actionCell)
  assert.deepEqual(opened, ['node-1', 'node-1'])
  all.find((item) => item.type === menu).props.onSelect('edit')
  assert.deepEqual(actions, [['node-1', 'edit']])
})
