import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import { computed, nextTick, ref } from 'vue'
import { getTenantSetupProgress } from '../src/admin/utils/tenantSetupProgress.js'

async function setup(file, extras = {}) {
  const source = await readFile(
    file instanceof URL
      ? file
      : new URL(`../src/admin/pages/Management/${file}`, import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[\s\S]*?from ['"][^'"]+['"]\n/gm, '')
  const context = vm.createContext({
    computed,
    ref,
    nextTick,
    getTenantSetupProgress,
    Intl,
    Date,
    onMounted() {},
    onBeforeUnmount() {},
    watch() {},
    defineAsyncComponent() {},
    document: { getElementById: () => null },
    useI18n: () => ({ t: (key) => key, locale: ref('en') }),
    useUserStore: () => ({ delegation: null }),
    ...extras
  })
  vm.runInContext(script, context)
  return (code) => vm.runInContext(code, context)
}

test('setup requires a knowledge source for knowledge assistants and skips it for general chat', async () => {
  const run = await setup('TenantSetup.vue')
  run(
    'overview.value = { setup: { model_configured: true, assistant_configured: true, knowledge_required: false }, member_count: 1 }'
  )
  assert.equal(
    run("stages.value.find(row => row.key === 'datasource').state"),
    'skipped'
  )
  assert.equal(run('completedRequired.value'), 2)
  assert.equal(run('nextStage.value'), '')
  run('overview.value.setup.knowledge_required = true')
  assert.equal(run('requiredCount.value'), 3)
  assert.equal(
    run("stages.value.find(row => row.key === 'datasource').state"),
    'pending'
  )
  assert.equal(run('nextStage.value'), 'datasource')
})

test('overview and setup report the same progress for the current required steps', async () => {
  let data
  const getTenantOverview = async () => data
  const summary = await setup('TenantOverview.vue', {
    getTenantOverview,
    useI18n: () => ({
      t: (key, values) =>
        key === 'tenantOverview.setupProgress' ? values : key,
      locale: ref('en')
    })
  })
  const guide = await setup('TenantSetup.vue', { getTenantOverview })

  for (const [required, done, total, steps] of [
    [false, 1, 2, 'tenantSetup.model → tenantSetup.assistant'],
    [
      true,
      2,
      3,
      'tenantSetup.model → tenantSetup.datasource → tenantSetup.assistant'
    ]
  ]) {
    data = {
      setup: {
        model_configured: true,
        knowledge_required: required,
        datasource_configured: true
      }
    }
    await Promise.all([summary('load()'), guide('load()')])
    assert.deepEqual(
      { ...summary('setupProgressLabel.value') },
      {
        done: String(done),
        total: String(total),
        steps
      }
    )
    assert.equal(guide('completedRequired.value'), done)
    assert.equal(guide('requiredCount.value'), total)
  }
})

test('setup identifies the next stage without presenting untouched knowledge as skipped', async () => {
  const run = await setup('TenantSetup.vue')
  run(
    'overview.value = { setup: { knowledge_required: false }, member_count: 1 }'
  )
  assert.equal(run('stageDisplayState(stages.value[0])'), 'next')
  assert.equal(run('stageDisplayState(stages.value[1])'), 'pending')
  assert.equal(run('stageDisplayState(stages.value[2])'), 'pending')
  run('overview.value.setup.model_configured = true')
  assert.equal(run('stageDisplayState(stages.value[2])'), 'next')
  run('overview.value.setup.assistant_configured = true')
  assert.equal(run('stageDisplayState(stages.value[1])'), 'skipped')
  run("activeStage.value = 'model'; editor.value = 'model'; closeEditor()")
  assert.equal(run('activeStage.value'), '')
})

test('setup node summary ignores stale responses and reports failed refreshes', async () => {
  const requests = []
  const run = await setup('TenantSetup.vue', {
    listLensNodes: () =>
      new Promise((resolve, reject) => requests.push({ resolve, reject }))
  })
  const first = run('loadNodes()')
  const second = run('loadNodes()')
  requests[1].resolve([{ uuid: 'new', name: 'Current node', status: 'online' }])
  await second
  requests[0].resolve([{ uuid: 'old', name: 'Stale node', status: 'offline' }])
  await first
  assert.equal(run('nodes.value[0].name'), 'Current node')
  const failed = run('loadNodes()')
  requests[2].reject(new Error('Unavailable'))
  await failed
  assert.equal(run('nodesError.value'), true)
  assert.equal(run('nodes.value.length'), 0)
  const retry = run('loadNodes()')
  requests[3].resolve([])
  await retry
  assert.equal(run('nodesError.value'), false)
  assert.equal(run('nodesLoading.value'), false)
  assert.equal(
    run("nodeStatusLabel({ status: 'online', token_revoked: true })"),
    'tenantSetup.nodeRevoked'
  )
})

test('setup displays only recognized knowledge source health states', async () => {
  const run = await setup('TenantSetup.vue')
  for (const state of ['synced', 'running', 'failed', 'waiting', 'disabled']) {
    assert.equal(
      run(`sourceStatusLabel({ health_state: '${state}' })`),
      `tenantOverview.sourceStates.${state}`
    )
  }
  assert.equal(run("sourceStatusLabel({ health_state: 'unknown' })"), '')
  assert.equal(run('sourceStatusLabel({})'), '')
})

test('overview preserves waiting and disabled sources without treating them as healthy', async () => {
  const run = await setup('TenantOverview.vue', {
    CircleCheck: 'check',
    CirclePause: 'pause',
    Clock3: 'clock',
    TriangleAlert: 'warning',
    RefreshCw: 'refresh'
  })
  run(
    'overview.value = { datasource_health: { synced: 3, running: 1, failed: 2, waiting: 4, disabled: 5 } }'
  )
  assert.deepEqual(
    JSON.parse(
      run(
        'JSON.stringify(sourceHealthRows.value.map(row => [row.state, row.count]))'
      )
    ),
    [
      ['synced', 3],
      ['running', 1],
      ['failed', 2],
      ['waiting', 4],
      ['disabled', 5]
    ]
  )
  run(
    'overview.value.datasource_health = { synced: 0, running: 0, failed: 0, waiting: 0, disabled: 0 }'
  )
  assert.equal(run('sourceHealthRows.value.length'), 3)
})

test('overview chart fits integer counts without losing quiet days', async () => {
  const series = [0, 1, 0, 4, 3, 0, 2].map((count, i) => ({
    date: `2026-11-${20 + i}`,
    count
  }))
  const run = await setup(
    new URL('../src/components/ui/QuestionTrendChart.vue', import.meta.url),
    {
      defineProps: () => ({ series, scaleFromPeak: true })
    }
  )
  const ticks = JSON.parse(run('JSON.stringify(ticks.value)'))
  const bars = JSON.parse(run('JSON.stringify(bars.value)'))
  assert.deepEqual(
    bars.map(({ date, count }) => ({ date, count })),
    series
  )
  assert.deepEqual(
    ticks.map(({ value }) => value),
    [4, 3, 2, 1, 0]
  )
  assert.equal(bars[0].y, 166)
  assert.equal(bars[3].y, 10)
  assert.ok(bars.every(({ x }) => x > 40 && x < 630))
  assert.equal(run('labelInterval.value'), 1)
  assert.equal(run('barWidth.value'), 28)
})

test('tenant trend uses the rounded peak and keeps all tick labels integral', async () => {
  const props = ref({ series: [], scaleFromPeak: true })
  const run = await setup(
    new URL('../src/components/ui/QuestionTrendChart.vue', import.meta.url),
    { defineProps: () => props.value }
  )
  for (const [peak, expected] of [
    [530, [1000, 750, 500, 250, 0]],
    [5, [5, 4, 3, 2, 1, 0]],
    [49, [50, 40, 30, 20, 10, 0]],
    [2_650_000, [5_000_000, 3_750_000, 2_500_000, 1_250_000, 0]]
  ]) {
    props.value.series = [{ date: '2026-11-24', count: peak }]
    const ticks = JSON.parse(run('JSON.stringify(ticks.value)'))
    assert.deepEqual(
      ticks.map(({ value }) => value),
      expected
    )
    assert.equal(ticks[0].y, 10)
    assert.equal(ticks.at(-1).y, 166)
    assert.equal(run('bars.value[0].y'), 166 - (156 * peak) / expected[0])
  }
})

test('a selected trend day reads the current count after refresh', async () => {
  const props = ref({ series: [{ date: '2026-11-24', count: 0 }] })
  const run = await setup(
    new URL('../src/components/ui/QuestionTrendChart.vue', import.meta.url),
    { defineProps: () => props.value }
  )
  run("showHover({ pointerType: 'mouse' }, bars.value[0])")
  assert.equal(run('selected.value.count'), 0)
  props.value.series = [{ date: '2026-11-24', count: 1 }]
  assert.equal(run('selected.value.count'), 1)
  props.value.series = [{ date: '2026-11-25', count: 4 }]
  assert.equal(run('selected.value'), undefined)
})

test('platform trend fits all thirty dates while spacing the visible labels', async () => {
  const series = Array.from({ length: 30 }, (_, i) => ({
    date: `2026-11-${String(i + 1).padStart(2, '0')}`,
    count: i === 15 ? 19 : 0
  }))
  const run = await setup(
    new URL('../src/components/ui/QuestionTrendChart.vue', import.meta.url),
    { defineProps: () => ({ series }) }
  )
  const bars = JSON.parse(run('JSON.stringify(bars.value)'))
  const tickValues = JSON.parse(
    run('JSON.stringify(ticks.value.map(tick => tick.value))')
  )
  assert.deepEqual(
    bars.map(({ date, count }) => ({ date, count })),
    series
  )
  assert.equal(run('labelInterval.value'), 3)
  assert.ok(bars[15].y > 10 && bars[15].y < 166)
  assert.deepEqual(tickValues, [20, 15, 10, 5, 0])
  assert.ok(run('barWidth.value < slotWidth.value'))
})

test('readonly delegation cannot open billable or mutating setup editors', async () => {
  const run = await setup('TenantSetup.vue', {
    useUserStore: () => ({ delegation: { mode: 'readonly' } })
  })
  run("openEditor('model')")
  assert.equal(run('editor.value'), '')
  assert.equal(run('readonly.value'), true)
})

test('failed setup refresh keeps existing progress available and shows a retryable error', async () => {
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: async () => {
      throw new Error('Temporarily unavailable')
    }
  })
  run('overview.value = { member_count: 12 }')
  await run('load()')
  assert.equal(run('overview.value.member_count'), 12)
  assert.equal(run('error.value'), 'tenantOverview.loadFailed')
  assert.equal(run('loading.value'), false)
})

test('successful in-page save refreshes authoritative setup progress', async () => {
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: async () => ({
      setup: { model_configured: true, complete: false },
      member_count: 1
    })
  })
  run("editor.value = 'model'")
  await run('saved()')
  assert.equal(run('overview.value.setup.model_configured'), true)
  assert.equal(run('editor.value'), '')
  run('closeEditor()')
  assert.equal(run('editor.value'), '')
})

test('setup invites members in place and refreshes only after confirmed delivery', async () => {
  let refreshes = 0
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: async () => {
      refreshes++
      return { setup: {}, member_count: 2 }
    }
  })
  run("openEditor('members')")
  assert.equal(run('editor.value'), 'members')
  assert.equal(refreshes, 0)
  await run('saved({ keepOpen: true })')
  assert.equal(refreshes, 1)
  assert.equal(run('editor.value'), 'members')
  assert.equal(run('overview.value.member_count'), 2)
  run('closeEditor()')
  assert.equal(run('editor.value'), '')
})

test('operational delegation cannot open the setup invitation drawer', async () => {
  const run = await setup('TenantSetup.vue', {
    useUserStore: () => ({ delegation: { mode: 'operational' } })
  })
  run("openEditor('members')")
  assert.equal(run('editor.value'), '')
})

test('save and continue waits for real progress before opening the next editor', async () => {
  let resolveOverview
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: () =>
      new Promise((resolve) => {
        resolveOverview = resolve
      })
  })
  run("openEditor('model')")
  const saving = run('saved({ advance: true })')
  run('closeEditor()')
  assert.equal(run('editor.value'), 'model')
  assert.equal(run('finishing.value'), true)
  run("openEditor('assistant')")
  assert.equal(run('editor.value'), 'model')
  resolveOverview({ setup: { model_configured: true } })
  await saving
  assert.equal(run('editor.value'), 'datasource')
  assert.equal(run('overview.value.setup.model_configured'), true)
  assert.equal(run('finishing.value'), false)
})

test('failed progress refresh does not advance or fabricate completion', async () => {
  let retriesFocused = 0
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: async () => {
      throw {
        response: { data: { detail: 'Could not load INTERNAL_SERVICE_TOKEN' } }
      }
    },
    retryTarget: { focus: () => retriesFocused++ }
  })
  run(
    "editor.value = 'datasource'; overview.value = { setup: { datasource_configured: false } }; summaryRetry.value = retryTarget"
  )
  await run('saved({ advance: true })')
  assert.equal(run('editor.value'), '')
  assert.equal(run('overview.value.setup.datasource_configured'), false)
  assert.equal(run('error.value'), 'tenantOverview.loadFailed')
  assert.equal(retriesFocused, 1)
})

test('save focuses the updated stage and continuation anchors the next drawer', async () => {
  for (const advance of [false, true]) {
    const focused = []
    const run = await setup('TenantSetup.vue', {
      getTenantOverview: async () => ({
        setup: { datasource_configured: true }
      }),
      document: {
        getElementById: (id) => ({
          scrollIntoView() {},
          querySelector: (selector) =>
            selector === 'h2' ? { focus: () => focused.push(id) } : null
        })
      }
    })
    run("openEditor('datasource')")
    await run(`saved({ advance: ${advance} })`)
    assert.deepEqual(focused, [
      advance ? 'setup-stage-assistant' : 'setup-stage-datasource'
    ])
    assert.equal(run('editor.value'), advance ? 'assistant' : '')
  }
})

test('successful summary retry restores focus only if the retry button was removed while focused', async () => {
  for (const moveFocus of [false, true]) {
    const retry = Object.freeze({})
    const document = { activeElement: retry, body: {} }
    let focused = 0
    const run = await setup('TenantSetup.vue', {
      document,
      getTenantOverview: async () => {
        document.activeElement = moveFocus ? {} : document.body
        return { setup: { datasource_configured: true } }
      },
      retry,
      heading: { focus: () => focused++ }
    })
    run('summaryRetry.value = retry; summaryHeading.value = heading')
    await run('retrySummary()')
    assert.equal(run('overview.value.setup.datasource_configured'), true)
    assert.equal(focused, moveFocus ? 0 : 1)
  }
})

test('knowledge can be skipped only when existing assistants do not require it', async () => {
  const run = await setup('TenantSetup.vue')
  run('skipDatasource()')
  assert.equal(run('editor.value'), '')
  run('overview.value = { setup: { knowledge_required: true } }')
  run('skipDatasource()')
  assert.equal(run('editor.value'), '')
  run('overview.value.setup.knowledge_required = false')
  run('skipDatasource()')
  assert.equal(run('editor.value'), 'assistant')
})

test('readonly delegation and pending progress refresh cannot skip the knowledge stage', async () => {
  const readonly = await setup('TenantSetup.vue', {
    useUserStore: () => ({ delegation: { mode: 'readonly' } })
  })
  readonly(
    'overview.value = { setup: { knowledge_required: false } }; skipDatasource()'
  )
  assert.equal(readonly('editor.value'), '')
  const run = await setup('TenantSetup.vue')
  run(
    "overview.value = { setup: { knowledge_required: false } }; editor.value = 'datasource'; finishing.value = true; skipDatasource()"
  )
  assert.equal(run('editor.value'), 'datasource')
})

test('saving the assistant opens the optional invitation drawer', async () => {
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: async () => ({ setup: { complete: true } })
  })
  run("editor.value = 'assistant'")
  await run('saved({ advance: true })')
  assert.equal(run('editor.value'), 'members')
  assert.equal(run('activeStage.value'), 'members')
})

test('connection save and continue refreshes the summary and opens the knowledge editor', async () => {
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: async () => ({
      setup: {
        connection_count: 1,
        connections: [{ uuid: 'new', name: 'Connection' }]
      }
    })
  })
  run("openConnection('new')")
  assert.equal(run('editor.value'), 'connection')
  assert.equal(run('activeStage.value'), 'datasource')
  assert.equal(run('selectedConnectionUuid.value'), 'new')
  await run('saved({ advance: true })')
  assert.equal(run('editor.value'), 'datasource')
  assert.equal(run('overview.value.setup.connection_count'), 1)
})

test('readonly delegation cannot open connection editors', async () => {
  const run = await setup('TenantSetup.vue', {
    useUserStore: () => ({ delegation: { mode: 'readonly' } })
  })
  run("openConnection('existing')")
  assert.equal(run('editor.value'), '')
  assert.equal(run('selectedConnectionUuid.value'), '')
})

test('setup completion waits for pending tenant activation before claiming readiness', async () => {
  const run = await setup('TenantSetup.vue')
  run(
    "overview.value = { tenant: { status: 'pending' }, setup: { complete: true } }"
  )
  assert.equal(run('setupHeading.value'), 'tenantSetup.configuredPending')
  run("overview.value.tenant.status = 'active'")
  assert.equal(run('setupHeading.value'), 'tenantSetup.configured')
  run('overview.value.setup.complete = false')
  assert.equal(run('setupHeading.value'), 'tenantSetup.getStarted')
})

test('setup progress points to the next unfinished stage without requiring knowledge for general chat', async () => {
  const run = await setup('TenantSetup.vue')
  run(
    'overview.value = { setup: { complete: false, model_configured: false } }'
  )
  assert.equal(run('setupHeading.value'), 'tenantSetup.getStarted')
  assert.equal(run('nextPendingStage.value.title'), 'tenantSetup.model')
  run('overview.value.setup.model_configured = true')
  assert.equal(run('setupHeading.value'), 'tenantSetup.inProgress')
  assert.equal(run('nextPendingStage.value.title'), 'tenantSetup.assistant')
  run('overview.value.setup.knowledge_required = true')
  assert.equal(run('nextPendingStage.value.title'), 'tenantSetup.datasource')
})

test('setup shows real resource issues separately from required configuration', async () => {
  const config = {
    model_configured: true,
    knowledge_required: true,
    datasource_configured: true,
    assistant_configured: true,
    complete: true
  }
  let response = {
    setup: config,
    attention: { failed_datasource_count: 2, pending_share_count: 5 }
  }
  const run = await setup('TenantSetup.vue', {
    getTenantOverview: async () => response
  })
  await run('load()')
  assert.equal(run('setupHeading.value'), 'tenantSetup.attention.title')
  assert.equal(run('attentionStages.value.length'), 1)
  assert.equal(run('attentionStages.value[0].key'), 'datasource')
  assert.equal(run('stageDisplayState(attentionStages.value[0])'), 'attention')
  assert.equal(run('completedRequired.value'), 3)

  response = {
    setup: { ...config, complete: false, assistant_configured: false },
    attention: { assistant_attention_count: 1, pending_share_count: 5 }
  }
  await run('load()')
  assert.equal(run('attentionStages.value[0].key'), 'assistant')
  assert.equal(run('completedRequired.value'), 2)

  response = { setup: config, attention: { pending_share_count: 5 } }
  await run('load()')
  assert.equal(run('attentionStages.value.length'), 0)
  assert.equal(run('setupHeading.value'), 'tenantSetup.configured')
})
