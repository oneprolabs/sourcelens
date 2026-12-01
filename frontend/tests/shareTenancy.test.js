import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

import { useTableSelection } from '../src/composables/useTableSelection.js'
import { applyShareReviewBatch } from '../src/admin/pages/lens/shareReviewBatch.js'
import {
  assistantVisibility,
  assistantVisibilityLabel
} from '../src/pages/lens/assistantDetails.js'

async function setup(file, overrides = {}) {
  const source = await readFile(
    new URL(`../src/${file}`, import.meta.url),
    'utf8'
  )
  const props = vue.reactive({
    open: true,
    runUuid: 'run',
    question: 'Question'
  })
  const events = []
  const route = vue.reactive({ query: overrides.initialQuery ?? {} })
  const context = vm.createContext({
    ...vue,
    onMounted() {},
    defineProps: () => props,
    defineEmits:
      () =>
      (...args) =>
        events.push(args),
    useI18n: () => ({ t: (key) => key }),
    useRoute: () => route,
    useRouter: () => ({
      async replace({ query }) {
        route.query = Object.fromEntries(
          Object.entries(query).filter(([, value]) => value !== undefined)
        )
      }
    }),
    useUserStore: () => ({ delegation: null }),
    useToast: () => ({ showSuccess() {}, showError() {} }),
    useTableSelection,
    applyShareReviewBatch,
    getSharePolicy: async () => ({
      policy: 'inherit',
      effective_policy: 'login',
      requires_choice: true
    }),
    ...overrides
  })
  const script = source
    .match(/<script setup>([^]*?)<\/script>/)[1]
    .replace(/^import [^]*? from ['"][^'"]+['"]\n/gm, '')
  vm.runInContext(script, context)
  return { run: (code) => vm.runInContext(code, context), props, events }
}

const modal = 'components/lens/QaShareModal.vue'
const review = 'admin/pages/lens/ShareReview.vue'

test('new shares default to the server effective policy without an explicit public override', async () => {
  const payloads = []
  const { run } = await setup(modal, {
    shareRun: async (uuid, payload) => {
      payloads.push(payload)
      return { uuid: 'share' }
    }
  })
  await run('loadAccessPolicy()')
  assert.equal(run('accessChoice.value'), 'login')
  assert.equal(run('showsAccessChoice.value'), true)
  await run('create()')
  assert.equal(Object.hasOwn(payloads[0], 'require_login'), false)
  run("onAccessChoiceChange('public')")
  await run('create()')
  assert.equal(payloads[1].require_login, false)
})

test('tenant and selected-member shares follow visibility and offer no public override', async () => {
  const { run } = await setup(modal, {
    getSharePolicy: async () => ({
      policy: 'login',
      effective_policy: 'login',
      source: 'visibility',
      requires_choice: false
    })
  })
  await run('loadAccessPolicy()')
  assert.equal(run('showsAccessChoice.value'), false)
  assert.equal(
    run('accessPolicyHint.value'),
    'lens.qa.shareAccessFollowsAssistant'
  )
})

test('policy load failure and out-of-order responses preserve the restrictive choice', async () => {
  const pending = []
  const { run } = await setup(modal, {
    getSharePolicy: () =>
      new Promise((resolve, reject) => pending.push({ resolve, reject }))
  })
  const first = run('loadAccessPolicy()')
  const second = run('loadAccessPolicy()')
  pending[1].reject(new Error('Unavailable'))
  await second
  pending[0].resolve({
    policy: 'public',
    effective_policy: 'public',
    requires_choice: true
  })
  await first
  assert.equal(run('accessChoice.value'), 'login')
  assert.equal(run('showsAccessChoice.value'), false)
})

test('share creation blocks repeated submissions and closing until the result arrives', async () => {
  let finish
  let calls = 0
  const { run, events } = await setup(modal, {
    shareRun: () => {
      calls++
      return new Promise((resolve) => {
        finish = resolve
      })
    }
  })
  const saving = run('create()')
  await run('create()')
  run('emitClose()')
  assert.equal(calls, 1)
  assert.equal(events.length, 0)
  finish({ uuid: 'share' })
  await saving
  assert.equal(events[0][0], 'shared')
})

test('readonly delegation blocks moderation before issuing a write', async () => {
  let calls = 0
  const { run } = await setup(review, {
    useUserStore: () => ({ delegation: { mode: 'readonly' } }),
    updateAdminShare: async () => {
      calls++
    }
  })
  await run("apply({ uuid: 'share' }, { is_listed: true })")
  run("handleAction({ uuid: 'share', status: 'published' }, 'hide')")
  assert.equal(run('hideTarget.value'), null)
  assert.equal(calls, 0)
})

test('single share takedown waits for confirmation and sends one versioned write', async () => {
  let finish
  let focused = false
  const calls = []
  const { run } = await setup(review, {
    share: { uuid: 'share', status: 'published', updated_at: 'version' },
    trigger: { focus: () => (focused = true) },
    listAdminShares: async () => ({ results: [], count: 0 }),
    updateAdminShare: (uuid, payload) => {
      calls.push([uuid, { ...payload }])
      return new Promise((resolve) => (finish = resolve))
    }
  })

  run("handleAction(share, 'hide', trigger)")
  assert.equal(focused, true)
  assert.equal(run('hideTarget.value.uuid'), 'share')
  run('closeHideConfirmation()')
  await run('confirmHide()')
  assert.deepEqual(calls, [])

  run('requestHide(share)')
  const saving = run('confirmHide()')
  await run('confirmHide()')
  assert.deepEqual(calls, [
    ['share', { status: 'hidden', expected_updated_at: 'version' }]
  ])
  assert.equal(run('hideTarget.value'), null)
  finish()
  await saving
})

test('switching delegation closes a pending takedown without writing', async () => {
  let calls = 0
  const user = vue.reactive({ delegation: { mode: 'full', uuid: 'old' } })
  const { run } = await setup(review, {
    useUserStore: () => user,
    updateAdminShare: async () => calls++
  })
  run("requestHide({ uuid: 'share', status: 'published' })")
  user.delegation = { mode: 'full', uuid: 'new' }
  await vue.nextTick()
  await run('confirmHide()')
  assert.equal(run('hideTarget.value'), null)
  assert.equal(calls, 0)
})

test('review refresh failure keeps rows and exposes a retryable error', async () => {
  const { run } = await setup(review, {
    listAdminShares: async () => {
      throw new Error('Unavailable')
    }
  })
  run("rows.value = [{ uuid: 'kept' }]; totalCount.value = 1")
  await run('load()')
  assert.equal(run('loadError.value'), true)
  assert.equal(run('rows.value[0].uuid'), 'kept')
  assert.equal(run('totalCount.value'), 1)
})

test('the review empty state distinguishes an empty tenant from a filtered result', async () => {
  const { run } = await setup(review, {
    listAdminShares: async () => ({
      results: [],
      count: 0,
      status_counts: { all: 0, pending: 0, listed: 0, hidden: 0 },
      assistants: []
    })
  })
  await run('load()')
  assert.equal(run('hasNoShares.value'), true)
  run("searchQuery.value = 'missing'")
  assert.equal(run('hasNoShares.value'), false)
  run("searchQuery.value = ''; route.query.tab = 'listed'")
  assert.equal(run('hasNoShares.value'), false)
  run("route.query.tab = 'all'; loadError.value = true")
  assert.equal(run('hasNoShares.value'), false)
})

test('review search clearing keeps other filters and reset clears them', async () => {
  const requests = []
  const { run } = await setup(review, {
    initialQuery: { tab: 'listed' },
    listAdminShares: async (params) => {
      requests.push(params)
      return {
        results: [],
        count: 0,
        status_counts: { all: 3, pending: 1, listed: 1, hidden: 1 }
      }
    }
  })
  run("assistantFilter.value = 'assistant'; searchQuery.value = 'missing'")
  await run('load()')
  assert.equal(run('statusCounts.value.all'), 3)
  assert.equal(run('hasNoShares.value'), false)
  run('clearSearch()')
  assert.equal(requests.at(-1).search, '')
  assert.equal(requests.at(-1).assistant, 'assistant')
  assert.equal(requests.at(-1).listed, 'true')
  await run('resetFilters()')
  assert.equal(requests.at(-1).assistant, '')
  assert.equal(requests.at(-1).search, '')
  assert.equal(requests.at(-1).listed, undefined)
})

test('the pending review link filters the first request and follows tab changes', async () => {
  const requests = []
  const { run } = await setup(review, {
    initialQuery: { tab: 'pending' },
    listAdminShares: async (params) => {
      requests.push([params.status, params.listed, params.page])
      return { results: [], count: 0 }
    }
  })
  await run('load()')
  assert.deepEqual(requests, [['published', 'false', 1]])
  assert.equal(run('activeTab.value'), 'pending')

  run('currentPage.value = 2')
  await run("setTab('listed')")
  assert.equal(run('route.query.tab'), 'listed')
  assert.deepEqual(requests.at(-1), ['published', 'true', 1])

  run("route.query.tab = ['pending', 'listed']")
  await vue.nextTick()
  assert.equal(run('activeTab.value'), 'all')
  assert.deepEqual(requests.at(-1), [undefined, undefined, 1])
})

test('review ignores list and detail responses superseded by a different tab or selection', async () => {
  const lists = []
  const details = []
  const { run } = await setup(review, {
    listAdminShares: () => new Promise((resolve) => lists.push(resolve)),
    getAdminShare: () => new Promise((resolve) => details.push(resolve))
  })
  const firstList = run('load()')
  await run("setTab('hidden')")
  lists[1]({ results: [{ uuid: 'hidden' }], count: 1 })
  await vue.nextTick()
  lists[0]({ results: [{ uuid: 'pending' }], count: 1 })
  await firstList
  assert.equal(run('rows.value[0].uuid'), 'hidden')
  const firstDetail = run("openDetail({ uuid: 'old' })")
  const secondDetail = run("openDetail({ uuid: 'new' })")
  details[1]({ uuid: 'new' })
  await secondDetail
  details[0]({ uuid: 'old' })
  await firstDetail
  assert.equal(run('detail.value.uuid'), 'new')
})

test('assistant detail labels tenant visibility without presenting it as public', async () => {
  const source = await readFile(
    new URL('../src/pages/lens/AssistantDetailView.vue', import.meta.url),
    'utf8'
  )
  const context = vm.createContext({
    computed: vue.computed,
    props: { assistant: vue.reactive({ visibility: 'tenant' }) },
    assistantVisibility,
    assistantVisibilityLabel,
    t: (key) => key
  })
  const expression = source.match(
    /const visibility = computed\([^]*?const visibilityLabel = computed\([^]*?\n\)/
  )[0]
  vm.runInContext(expression, context)
  assert.equal(
    vm.runInContext('visibilityLabel.value', context),
    'lensAdmin.visibility.tenant'
  )
  vm.runInContext(
    "props.assistant.visibility = 'PRIVATE_CONFIG_TOKEN'",
    context
  )
  assert.equal(
    vm.runInContext('visibilityLabel.value', context),
    'common.status.unknown'
  )
})

test('failed moderation detail can be retried without losing the selected share', async () => {
  let calls = 0
  const { run } = await setup(review, {
    getAdminShare: async () => {
      if (++calls === 1) throw new Error('Unavailable')
      return { uuid: 'share', answer: 'Complete answer' }
    }
  })
  await run("openDetail({ uuid: 'share' })")
  assert.equal(run('detailError.value'), true)
  assert.equal(run('selectedUuid.value'), 'share')
  await run('loadDetail()')
  assert.equal(run('detailError.value'), false)
  assert.equal(run('detail.value.answer'), 'Complete answer')
})

test('review menu restores its trigger before opening the detail drawer', async () => {
  let focused = false
  const { run } = await setup(review, {
    trigger: { focus: () => (focused = true) },
    getAdminShare: async () => ({ uuid: 'share' })
  })
  await run("handleAction({ uuid: 'share' }, 'detail', trigger)")
  assert.equal(focused, true)
  assert.equal(run('drawerOpen.value'), true)
})
