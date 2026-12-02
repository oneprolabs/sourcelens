import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'
import { renderToString } from '@vue/server-renderer'
import { dateTimeLabel } from '../src/admin/utils/apiKeyTime.js'
import { formatRelativeDate } from '../src/utils/timezone.js'

async function component(name, overrides = {}) {
  const source = await readFile(
    new URL(`../src/admin/pages/Management/${name}.vue`, import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const props = vue.reactive({ targets: [] })
  const events = []
  const context = vm.createContext({
    ...vue,
    onMounted() {},
    onBeforeUnmount() {},
    clearTimeout,
    setTimeout,
    defineProps: () => props,
    defineEmits:
      () =>
      (...args) =>
        events.push(args),
    useI18n: () => ({ t: (key) => key }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    getTenantGroups: async () => ({ results: [] }),
    getTenantMembers: async () => ({ results: [] }),
    dateTimeLabel,
    formatRelativeDate,
    ...overrides
  })
  vm.runInContext(script, context)
  return { props, events, run: (code) => vm.runInContext(code, context) }
}
const flush = () => new Promise((resolve) => setImmediate(resolve))
const plain = (value) => JSON.parse(JSON.stringify(value))

test('group delete submits the frozen signed review once and blocks dismissal in flight', async () => {
  let release
  const calls = []
  const s = await component('GroupDeleteDialog', {
    deleteTenantGroups: async (payload) => {
      calls.push(plain(payload))
      if (payload.preview)
        return {
          groups: [{ uuid: 'one', skip_reason: '' }],
          confirmation: 'signed'
        }
      return new Promise((resolve) => {
        release = resolve
      })
    }
  })
  s.props.targets = [{ uuid: 'one', version: 'v1' }]
  await vue.nextTick()
  await flush()
  s.props.targets[0].version = 'mutated'
  const pending = s.run('submit()')
  await s.run('submit()')
  s.run('close()')
  assert.equal(s.events.length, 0)
  assert.deepEqual(calls[1], {
    groups: [{ uuid: 'one', version: 'v1' }],
    preview: false,
    confirmation: 'signed'
  })
  release({ deleted: 1, deleted_uuids: ['one'], skipped_items: [] })
  await pending
  assert.equal(s.events[0][0], 'applied')
})

test('conflicting group deletion requires rereview of the same IDs and fresh versions', async () => {
  const calls = []
  const s = await component('GroupDeleteDialog', {
    getTenantGroups: async () => ({
      results: [
        { uuid: 'one', version: 'v2' },
        { uuid: 'two', version: 'other' }
      ]
    }),
    deleteTenantGroups: async (payload) => {
      calls.push(plain(payload))
      if (!payload.preview) throw { response: { status: 409 } }
      return {
        groups: [{ uuid: 'one', skip_reason: '' }],
        confirmation: 'signed'
      }
    }
  })
  s.props.targets = [{ uuid: 'one', version: 'v1' }]
  await vue.nextTick()
  await flush()
  await s.run('submit()')
  assert.equal(s.run('canDelete.value'), false)
  await s.run('submit()')
  assert.equal(calls.length, 2)
  await s.run('load(true)')
  assert.deepEqual(calls[2].groups, [{ uuid: 'one', version: 'v2' }])
  assert.equal(s.run('canDelete.value'), true)
})

test('late group previews cannot populate a new selection and foreign-only selections cannot commit', async () => {
  const releases = []
  const s = await component('GroupDeleteDialog', {
    deleteTenantGroups: () => new Promise((resolve) => releases.push(resolve))
  })
  s.props.targets = [{ uuid: 'old', version: 'v1' }]
  await vue.nextTick()
  s.props.targets = [{ uuid: 'new', version: 'v2' }]
  await vue.nextTick()
  releases[0]({
    groups: [{ uuid: 'old', skip_reason: '' }],
    confirmation: 'old'
  })
  await flush()
  assert.equal(s.run('review.value'), null)
  releases[1]({
    groups: [{ uuid: 'new', skip_reason: 'foreign_associations' }],
    confirmation: 'new'
  })
  await flush()
  assert.equal(s.run('canDelete.value'), false)
})

test('late detail failures cannot overwrite another group and member mutations retain their target', async () => {
  let rejectOld, releaseMutation
  const calls = []
  const s = await component('TenantGroups', {
    getTenantGroup: (uuid) =>
      uuid === 'old'
        ? new Promise((_, reject) => {
            rejectOld = reject
          })
        : Promise.resolve({ uuid, members: [] }),
    addTenantGroupMember: (uuid, id) => {
      calls.push([uuid, id])
      return new Promise((resolve) => {
        releaseMutation = resolve
      })
    }
  })
  const old = s.run("openDetail({ uuid: 'old', name: 'Old' })")
  await s.run("openDetail({ uuid: 'new', name: 'New' })")
  rejectOld({ response: { data: { detail: 'late failure' } } })
  await old
  assert.equal(s.run('detailError.value'), '')
  s.run("memberToAdd.value = '7'")
  const pending = s.run('addMember()')
  await s.run('addMember()')
  await s.run("openDetail({ uuid: 'other', name: 'Other' })")
  s.run('closeDetail()')
  assert.equal(s.run('detailGroup.value.uuid'), 'new')
  assert.deepEqual(calls, [['new', 7]])
  releaseMutation({})
  await pending
  assert.equal(s.run('detailSaving.value'), false)
})

test('group pagination selects only the visible page and clears selection when the page changes', async () => {
  const s = await component('TenantGroups')
  s.run(
    'groups.value = Array.from({length:45}, (_,i) => ({uuid:String(i)})); toggleAll()'
  )
  assert.equal(s.run('selectedGroups.value.length'), 20)
  s.run('currentPage.value = 3')
  await vue.nextTick()
  assert.equal(s.run('selectedGroups.value.length'), 0)
  s.run('toggleAll()')
  assert.deepEqual(plain(s.run('selectedGroups.value.map(row => row.uuid)')), [
    '40',
    '41',
    '42',
    '43',
    '44'
  ])
})

test('group detail pages members and returns to the last populated page after removal', async () => {
  let members = Array.from({ length: 9 }, (_, i) => ({ id: i + 1 }))
  const s = await component('TenantGroups', {
    getTenantGroup: async (uuid) => ({ uuid, members: [...members] }),
    removeTenantGroupMember: async (_, id) => {
      members = members.filter((member) => member.id !== id)
    }
  })
  await s.run("openDetail({ uuid: 'group', name: 'Group' })")
  assert.deepEqual(
    plain(s.run('pagedDetailMembers.value.map(member => member.id)')),
    [1, 2, 3, 4, 5, 6, 7, 8]
  )
  assert.equal(s.run('detailMemberPages.value'), 2)
  s.run('detailMemberPage.value = 2')
  assert.deepEqual(
    plain(s.run('pagedDetailMembers.value.map(member => member.id)')),
    [9]
  )
  await s.run('removeMember({ id: 9 })')
  assert.equal(s.run('detailMemberPage.value'), 1)
  assert.equal(s.run('pagedDetailMembers.value.length'), 8)
  s.run(
    "tenantMembers.value = [{ id: 8, status: 'active' }, { id: 10, status: 'active' }]"
  )
  await vue.nextTick()
  assert.deepEqual(
    plain(s.run('availableMembers.value.map(member => member.id)')),
    [10]
  )
  await s.run("openDetail({ uuid: 'second', name: 'Second' })")
  assert.equal(s.run('detailMemberPage.value'), 1)
})

test('member search uses server pagination and ignores an older result after a new query', async () => {
  const calls = []
  const pending = []
  const s = await component('TenantGroups', {
    getTenantGroup: async (uuid) => ({ uuid, members: [{ id: 2 }] }),
    getTenantMembers: (params) => {
      calls.push(plain(params))
      return new Promise((resolve, reject) => pending.push({ resolve, reject }))
    }
  })
  await s.run("openDetail({ uuid: 'group', name: 'Group' })")
  s.run("memberSearch.value = 'old'")
  const old = s.run('fetchTenantMembers()')
  s.run("memberSearch.value = 'new'; memberPage.value = 2")
  const latest = s.run('fetchTenantMembers()')
  pending[1].resolve({
    count: 25,
    results: [
      { id: 2, status: 'active' },
      { id: 3, status: 'active', display_name: 'New' }
    ]
  })
  await latest
  await vue.nextTick()
  pending[0].reject(new Error('late failure'))
  await old
  assert.deepEqual(calls, [
    { search: 'old', status: 'active', page: 1, page_size: 20 },
    { search: 'new', status: 'active', page: 2, page_size: 20 }
  ])
  assert.deepEqual(
    plain(s.run('availableMembers.value.map(member => member.id)')),
    [3]
  )
  assert.equal(s.run('tenantMembersCount.value'), 25)
  assert.equal(s.run('tenantMembersError.value'), '')
})

test('closing or changing the member search invalidates pending results and a chosen member is added once', async () => {
  let release
  const calls = []
  const s = await component('TenantGroups', {
    getTenantGroup: async (uuid) => ({ uuid, members: [] }),
    getTenantMembers: () =>
      new Promise((resolve) => {
        release = resolve
      }),
    addTenantGroupMember: async (uuid, id) => calls.push([uuid, id])
  })
  await s.run("openDetail({ uuid: 'group', name: 'Group' })")
  s.run("memberSearch.value = 'Alice'")
  const pending = s.run('fetchTenantMembers()')
  s.run('closeDetail()')
  release({ count: 1, results: [{ id: 7, status: 'active' }] })
  await pending
  assert.deepEqual(plain(s.run('tenantMembers.value')), [])
  await s.run("openDetail({ uuid: 'new', name: 'New' })")
  await s.run('selectMember({ id: 7 })')
  assert.deepEqual(calls, [['new', 7]])
})

test('group details must load before member changes and can be retried after failure', async () => {
  let attempts = 0
  const calls = []
  const s = await component('TenantGroups', {
    getTenantGroup: async (uuid) => {
      if (++attempts === 1) throw new Error('unavailable')
      return { uuid, members: [] }
    },
    addTenantGroupMember: async (uuid, id) => calls.push([uuid, id])
  })
  await s.run("openDetail({ uuid: 'group', name: 'Group' })")
  assert.equal(s.run('detailLoaded.value'), false)
  await s.run('selectMember({ id: 7 })')
  assert.deepEqual(calls, [])
  await s.run("loadDetail('group')")
  assert.equal(s.run('detailLoaded.value'), true)
  await s.run('selectMember({ id: 7 })')
  assert.deepEqual(calls, [['group', 7]])
})

test('group searches invalidate older requests and keep the applied query with its results', async () => {
  const pending = []
  const s = await component('TenantGroups', {
    getTenantGroups: (params) =>
      new Promise((resolve) => pending.push({ params, resolve }))
  })
  const first = s.run('fetchGroups()')
  s.run("searchInput.value = 'engineering'; queueSearch()")
  pending[0].resolve({ results: [{ uuid: 'old' }] })
  await first
  assert.equal(s.run('groups.value.length'), 0)
  const second = s.run('fetchGroups()')
  assert.equal(pending[1].params.search, 'engineering')
  pending[1].resolve({ results: [] })
  await second
  assert.equal(s.run('appliedSearch.value'), 'engineering')
  s.run('resetSearch()')
  pending[2].resolve({ results: [{ uuid: 'one' }] })
  await flush()
  assert.equal(s.run('appliedSearch.value'), '')
  assert.equal(s.run('groups.value[0].uuid'), 'one')
})

test('group member sorting matches the prototype and resets pagination and selection', async () => {
  const s = await component('TenantGroups')
  s.run(
    "groups.value = [{uuid: 'small', member_count: 2}, {uuid: 'large', member_count: 12}]; selectedGroups.value = [{uuid: 'small'}]; currentPage.value = 2"
  )
  s.run('toggleMemberSort()')
  assert.equal(s.run('sortDirection.value'), 'asc')
  assert.deepEqual(plain(s.run('pagedGroups.value.map((row) => row.uuid)')), [
    'small',
    'large'
  ])
  assert.equal(s.run('currentPage.value'), 1)
  assert.equal(s.run('selectedGroups.value.length'), 0)
  s.run('toggleMemberSort()')
  assert.deepEqual(plain(s.run('pagedGroups.value.map((row) => row.uuid)')), [
    'large',
    'small'
  ])
})

test('group creation dates show recent relative time while retaining future or invalid values', async () => {
  const s = await component('TenantGroups')
  const recent = new Date(Date.now() - 120000).toISOString()
  assert.equal(s.run(`formatGroupDate('${recent}')`), 'time.minutesAgo')
  assert.equal(s.run("formatGroupDate('')"), '—')
  assert.equal(s.run("formatGroupDate('invalid')"), 'invalid')
  const future = new Date(Date.now() + 86400000).toISOString()
  assert.equal(s.run(`formatGroupDate('${future}')`), dateTimeLabel(future))
})

test('group list distinguishes an empty directory from search and loading errors', async () => {
  const source = await readFile(
    new URL('../src/admin/pages/Management/TenantGroups.vue', import.meta.url),
    'utf8'
  )
  const start = source.indexOf('<BaseLoading v-if="loading && !groups.length"')
  const end = source.indexOf('<div v-else class="admin-list-table', start)
  assert.ok(start >= 0 && end > start)
  const template = `<div>${source.slice(start, end)}</div>`
  const render = vue.compile(template)
  async function renderState(state) {
    const app = vue.createSSRApp({
      setup: () => ({
        loading: false,
        groups: [],
        error: '',
        appliedSearch: '',
        t: (key) => key,
        openCreate() {},
        resetSearch() {},
        fetchGroups() {},
        ...state
      }),
      render
    })
    for (const name of [
      'BaseLoading',
      'Layers',
      'Search',
      'AlertTriangle',
      'Plus'
    ]) {
      app.component(name, { render: () => vue.h('span') })
    }
    app.component('BaseButton', {
      render() {
        return vue.h('button', this.$slots.default?.())
      }
    })
    return renderToString(app)
  }
  const empty = await renderState({})
  assert.match(empty, /management\.groupNoGroups/)
  assert.match(empty, /management\.newTenantGroup/)
  const search = await renderState({ appliedSearch: 'engineering' })
  assert.match(search, /management\.groupNoResultsSearch/)
  assert.match(search, /management\.memberClearFilters/)
  assert.doesNotMatch(search, /management\.groupNoGroups/)
  const error = await renderState({ error: 'Offline' })
  assert.match(error, /Offline/)
  assert.match(error, /management\.memberRetry/)
})
