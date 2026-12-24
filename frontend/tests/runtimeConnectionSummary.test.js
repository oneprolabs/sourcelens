import assert from 'node:assert/strict'
import test from 'node:test'

import {
  runtimeConnectionFlowSummary,
  runtimeModelSummary
} from '../src/pages/lens/runtimeConnectionSummary.js'

const t = (key) => key
const models = [
  {
    uuid: 'default-model',
    provider: 'openai_compatible',
    model: 'default-model-name',
    is_default: true
  },
  {
    uuid: 'other-model',
    provider: 'openai_compatible',
    model: 'other-model-name',
    is_default: false
  }
]

test('built-in platform connections show the effective tenant default model', () => {
  const summary = runtimeModelSummary(
    { model_source: 'platform_managed', default_model_ref: null },
    models,
    t
  )
  assert.equal(
    summary.label,
    'openai_compatible · default-model-name'
  )
  assert.equal(
    summary.scope,
    'lensAdmin.runtimeConnections.tenantDefaultModel'
  )
  assert.equal(summary.source, 'lensAdmin.runtimeConnections.platformSource')
  assert.equal(summary.warning, '')
})

test('connection defaults and subscription models keep readable names', () => {
  const connectionDefault = runtimeModelSummary(
    { model_source: 'platform_managed', default_model_ref: 'other-model' },
    models,
    t
  )
  assert.equal(
    connectionDefault.label,
    'openai_compatible · other-model-name'
  )
  assert.equal(
    connectionDefault.scope,
    'lensAdmin.runtimeConnections.connectionDefaultModel'
  )

  const subscription = runtimeModelSummary(
    {
      model_source: 'instance_managed',
      subscription_model_id: 'codex-model',
      subscription_models: [{ id: 'codex-model', name: 'Codex model' }],
      subscription_status: 'not_ready'
    },
    models,
    t
  )
  assert.equal(subscription.label, 'Codex model')
  assert.equal(
    subscription.scope,
    'lensAdmin.runtimeConnections.subscriptionModelChosen'
  )
  assert.equal(
    subscription.warning,
    'lensAdmin.assistantRuntime.subscriptionStatus.not_ready'
  )
})

test('missing platform models and connection summaries stay explicit', () => {
  const missing = runtimeModelSummary(
    { model_source: 'platform_managed', default_model_ref: null },
    [],
    t
  )
  assert.equal(missing.label, 'lensAdmin.runtimeConnections.noGatewayModel')

  const flow = runtimeConnectionFlowSummary(
    [
      { enabled: true, built_in: true, assistant_count: 2 },
      { enabled: false, built_in: false, assistant_count: 3 },
      { enabled: true, built_in: false }
    ],
    models
  )
  assert.deepEqual(flow, {
    connectionCount: 3,
    enabledConnectionCount: 2,
    builtInCount: 1,
    assistantCount: 5,
    modelCount: 2,
    defaultModelLabel: 'openai_compatible · default-model-name'
  })
})
