import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { computed, ref } from 'vue'

const page = await readFile(
  new URL('../src/pages/lens/Connections.vue', import.meta.url),
  'utf8'
)
const helpers = page.slice(
  page.indexOf('function pluginMetadata('),
  page.indexOf('let loadRequestId = 0')
)
const usageGroups = page.slice(
  page.indexOf('const connectionUsageGroups ='),
  page.indexOf('watch(')
)
const filters = page.slice(
  page.indexOf('const connectedServiceKeys ='),
  page.indexOf('const detailScopeValues =')
)

function connectionState(
  connections,
  { detailConnection = null, usage = null } = {}
) {
  const context = {
    computed,
    connections: ref(connections),
    detailConnection: ref(detailConnection),
    connectionUsage: ref(usage),
    connectionSearch: ref(''),
    connectionPluginFilter: ref('all'),
    connectionStatusFilter: ref('all'),
    pluginManifests: ref({
      github: { display_name: 'GitHub' },
      feishu: { display_name: 'Feishu' },
      typesafe: { display_name: 'TypeSafe' }
    }),
    plugins: ref([{ key: 'jira', display_name: 'Jira' }]),
    translatedPluginDisplayName: (plugin) =>
      plugin?.display_name || plugin?.key || '',
    t: (key, values) =>
      values
        ? `${key}:${values.count ?? Object.values(values).join(',')}`
        : key,
    te: () => false
  }
  return runInNewContext(
    `${helpers}\n${usageGroups}\n${filters}\n;({connectedServiceKeys, filteredConnections, connectionUsageGroups})`,
    context
  )
}

test('service filter lists only services with existing connections in display order', () => {
  const state = connectionState([
    {
      uuid: 'code',
      name: 'Code archive',
      plugin_key: 'github',
      status: 'active'
    },
    {
      uuid: 'code-2',
      name: 'Code mirror',
      plugin_key: 'github',
      status: 'disabled'
    },
    {
      uuid: 'docs',
      name: 'Company docs',
      plugin_key: 'feishu',
      status: 'active'
    },
    {
      uuid: 'decision',
      name: 'Decisions',
      plugin_key: 'typesafe',
      status: 'active'
    }
  ])
  assert.deepEqual(Array.from(state.connectedServiceKeys.value), [
    'feishu',
    'github',
    'typesafe'
  ])
})

test('keyword, service and status filters combine with clearable state', () => {
  const connections = ref([
    {
      uuid: 'docs',
      name: 'Company docs',
      plugin_key: 'feishu',
      status: 'active'
    },
    {
      uuid: 'issues',
      name: 'Company issues',
      plugin_key: 'jira',
      status: 'active'
    },
    {
      uuid: 'code',
      name: 'Code archive',
      plugin_key: 'github',
      status: 'disabled',
      endpoint: 'https://archive.example/repo'
    },
    {
      uuid: 'decision',
      name: 'Decisions',
      plugin_key: 'typesafe',
      status: 'active'
    }
  ])
  const context = {
    computed,
    connections,
    detailConnection: ref(null),
    connectionUsage: ref(null),
    connectionSearch: ref(''),
    connectionPluginFilter: ref('all'),
    connectionStatusFilter: ref('all'),
    pluginManifests: ref({}),
    plugins: ref([
      { key: 'feishu', display_name: 'Feishu' },
      { key: 'jira', display_name: 'Jira' },
      { key: 'github', display_name: 'GitHub' },
      { key: 'typesafe', display_name: 'TypeSafe' }
    ]),
    translatedPluginDisplayName: (plugin) =>
      plugin?.display_name || plugin?.key || '',
    t: (key) => key,
    te: () => false
  }
  const state = runInNewContext(
    `${helpers}\n${usageGroups}\n${filters}\n;({connectedServiceKeys, filteredConnections})`,
    context
  )
  const ids = () =>
    Array.from(state.filteredConnections.value, (row) => row.uuid)

  assert.deepEqual(ids(), ['docs', 'issues', 'code', 'decision'])
  context.connectionSearch.value = 'COMPANY'
  assert.deepEqual(ids(), ['docs', 'issues'])
  context.connectionSearch.value = 'archive.example'
  assert.deepEqual(ids(), ['code'])
  context.connectionSearch.value = ''
  context.connectionPluginFilter.value = 'github'
  context.connectionStatusFilter.value = 'active'
  assert.deepEqual(ids(), [])
  context.connectionStatusFilter.value = 'disabled'
  assert.deepEqual(ids(), ['code'])
  context.connectionPluginFilter.value = 'jira'
  context.connectionStatusFilter.value = 'all'
  assert.deepEqual(ids(), ['issues'])
})

test('detail usage groups keep stored totals and merge loaded items', () => {
  const detail = {
    uuid: 'docs',
    datasource_count: 2,
    assistant_count: 1
  }
  const state = connectionState([detail], {
    detailConnection: detail,
    usage: {
      datasources: {
        items: [{ uuid: 'ds-1', name: 'Docs' }]
      },
      assistants: {
        items: []
      }
    }
  })
  const groups = Object.fromEntries(
    Array.from(state.connectionUsageGroups.value, (group) => [group.key, group])
  )
  assert.equal(groups.datasources.total, 2)
  assert.deepEqual(
    Array.from(groups.datasources.items, (item) => item.name),
    ['Docs']
  )
  assert.equal(groups.assistants.total, 1)
  assert.equal(groups.assistants.items.length, 0)
})
