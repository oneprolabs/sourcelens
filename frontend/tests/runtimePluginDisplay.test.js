import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

import { Blocks, SquareTerminal, Workflow } from '@lucide/vue'

import {
  resolveRuntimeDescription,
  resolveRuntimeLabel
} from '../src/utils/runtimePluginDisplay.js'
import {
  resolveRuntimePluginIcon,
  runtimePluginIconName
} from '../src/components/ui/runtimePluginIcon.js'

const source = (relativePath) =>
  readFile(new URL(`../src/${relativePath}`, import.meta.url), 'utf8')

test('unknown runtime descriptors keep their label and description', () => {
  const runtime = {
    runtime_id: 'custom-agent',
    runtime_label: 'Custom Agent',
    runtime_description: 'Custom relay runtime'
  }
  const translate = (key, fallback) => {
    assert.equal(key, '')
    return fallback
  }

  assert.equal(resolveRuntimeLabel(runtime, translate), 'Custom Agent')
  assert.equal(resolveRuntimeDescription(runtime, translate), 'Custom relay runtime')
})

test('unknown runtime descriptors fall back to the runtime id without a label', () => {
  assert.equal(resolveRuntimeLabel({ runtime_id: 'custom-agent' }), 'custom-agent')
  assert.equal(resolveRuntimeDescription({ runtime_id: 'custom-agent' }), '')
})

test('known runtime descriptors translate declared locale keys', () => {
  const runtime = {
    runtime_id: 'codex',
    runtime_label_key: 'codexAcp',
    runtime_label: 'Codex ACP',
    runtime_description_key: 'codexAcpDescription',
    runtime_description: 'Codex through the Agent Client Protocol'
  }
  const translate = (key, fallback) =>
    key === 'codexAcp' ? 'Codex ACP (localized)' : key === 'codexAcpDescription' ? 'Localized description' : fallback

  assert.equal(resolveRuntimeLabel(runtime, translate), 'Codex ACP (localized)')
  assert.equal(resolveRuntimeDescription(runtime, translate), 'Localized description')
})

test('unknown runtime icons resolve to the Blocks fallback', () => {
  assert.equal(runtimePluginIconName('unknown-icon'), 'blocks')
  assert.equal(runtimePluginIconName(undefined), 'blocks')
  assert.equal(runtimePluginIconName('terminal-square'), 'terminal-square')
  assert.equal(runtimePluginIconName('workflow'), 'workflow')
  assert.equal(runtimePluginIconName('codex'), 'codex')
  assert.equal(resolveRuntimePluginIcon('unknown-icon'), Blocks)
  assert.equal(resolveRuntimePluginIcon('terminal-square'), SquareTerminal)
  assert.equal(resolveRuntimePluginIcon('workflow'), Workflow)
  assert.equal(resolveRuntimePluginIcon('codex').name, 'CodexIcon')
})

test('runtime plugin components delegate display and icon rules to shared helpers', async () => {
  const labels = await source('composables/useRuntimeLabels.js')
  const icon = await source('components/ui/RuntimePluginIcon.vue')

  assert.match(labels, /resolveRuntimeLabel/)
  assert.match(labels, /resolveRuntimeDescription/)
  assert.match(icon, /resolveRuntimePluginIcon/)
  assert.doesNotMatch(icon, /const icons =/)
})
