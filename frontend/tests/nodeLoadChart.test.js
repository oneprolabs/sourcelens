import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'
import * as vue from 'vue'

import { buildNodeLoadChart } from '../src/pages/lens/nodeLoadChart.js'

test('load chart preserves gaps and uses the full 60-minute axis', () => {
  const samples = Array.from({ length: 60 }, () => ({ active_run_count: null }))
  samples[0].active_run_count = 0
  samples[1].active_run_count = 3
  samples[30].active_run_count = 6
  samples[59].active_run_count = 15
  const chart = buildNodeLoadChart(samples)
  assert.equal(chart.ceiling, 16)
  assert.deepEqual(
    chart.segments.map((segment) => segment.length),
    [2, 1, 1]
  )
  assert.equal(chart.segments[0][0].x, 40)
  assert.equal(chart.segments[2][0].x, 630)
  assert.equal(chart.segments[0][0].y, 116)
  assert.equal(
    chart.bucketWidth,
    chart.segments[0][1].x - chart.segments[0][0].x
  )
  assert.equal(chart.ticks[5].x, 40 + (50 / 59) * 590)
})

test('load chart treats missing and malformed values as gaps', () => {
  const chart = buildNodeLoadChart([
    { active_run_count: null },
    { active_run_count: -1 },
    { active_run_count: '3' },
    { active_run_count: 0 },
    {},
    { active_run_count: 2 }
  ])
  assert.deepEqual(
    chart.segments.map((segment) => segment[0].index),
    [3, 5]
  )
  assert.deepEqual(buildNodeLoadChart([]).segments, [])
})

async function loadPanel(getHistory) {
  const source = await readFile(
    new URL('../src/pages/lens/LensNodeLoadHistory.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .split('<script setup>')[1]
    .split('</script>')[0]
    .replace(/^import[^]*? from ['"][^'"]+['"]\n/gm, '')
  const props = vue.reactive({ node: { uuid: 'first' } })
  let unmount
  const context = vm.createContext({
    ...vue,
    defineProps: () => props,
    useI18n: () => ({ t: (key) => key, locale: vue.ref('zh-CN') }),
    getLensNodeLoadHistory: getHistory,
    buildNodeLoadChart,
    onUnmounted: (fn) => {
      unmount = fn
    }
  })
  vm.runInContext(script, context)
  return { props, unmount, run: (code) => vm.runInContext(code, context) }
}

test('load history clears failed results and retry restores samples', async () => {
  let fail = true
  const view = await loadPanel(async () => {
    if (fail) throw new Error('unavailable')
    return { samples: [{ active_run_count: 2 }] }
  })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(view.run('error.value'), true)
  assert.equal(view.run('samples.value.length'), 0)
  fail = false
  await view.run('load()')
  assert.equal(view.run('error.value'), false)
  assert.equal(view.run('samples.value[0].active_run_count'), 2)
})

test('late history results cannot overwrite a switched or closed node', async () => {
  const pending = []
  const view = await loadPanel(
    (uuid) => new Promise((resolve) => pending.push({ uuid, resolve }))
  )
  view.props.node = { uuid: 'second' }
  await vue.nextTick()
  pending[1].resolve({ samples: [{ active_run_count: 2 }] })
  await new Promise((resolve) => setImmediate(resolve))
  pending[0].resolve({ samples: [{ active_run_count: 1 }] })
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(view.run('samples.value[0].active_run_count'), 2)
  const closed = view.run('load()')
  view.unmount()
  pending[2].resolve({ samples: [{ active_run_count: 3 }] })
  await closed
  assert.equal(view.run('samples.value[0].active_run_count'), 2)
})
