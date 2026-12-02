import assert from 'node:assert/strict'
import test from 'node:test'
import {
  eligibleFallbacks,
  moveFallback,
  readFallbackOrder
} from '../src/admin/pages/LLM/modelFallbackOrder.js'

function model(uuid, config = {}, overrides = {}) {
  return { uuid, model_type: 'llm', is_active: true, config, ...overrides }
}

test('fallback candidates exclude the primary, unavailable models and cyclic chains', () => {
  const primary = model('primary', { vision: true })
  const models = [
    primary,
    model('inactive', {}, { is_active: false }),
    model('embedding', {}, { model_type: 'embedding' }),
    model('text', { vision: false }),
    model('back-edge', { fallback_model_uuid: 'primary' }),
    model('cycle-a', { fallback_model_uuids: ['cycle-b'] }),
    model('cycle-b', { fallback_model_uuids: ['cycle-a'] }),
    model('vision', { vision: true }),
    model('unknown')
  ]
  assert.deepEqual(
    eligibleFallbacks(primary, models, () => false).map((item) => item.uuid),
    ['vision', 'unknown']
  )
})

test('moving attempts preserves the original order for conflict checks and cancel', () => {
  const saved = model('primary', { fallback_model_uuids: ['first', 'second'] })
  const initial = readFallbackOrder(saved)
  assert.deepEqual(moveFallback(initial, 1, -1), ['second', 'first'])
  assert.deepEqual(moveFallback(initial, 0, -1), ['first', 'second'])
  assert.deepEqual(saved.config.fallback_model_uuids, ['first', 'second'])
  assert.deepEqual(
    readFallbackOrder(model('legacy', { fallback_model_uuid: 'first' })),
    ['first']
  )
})
