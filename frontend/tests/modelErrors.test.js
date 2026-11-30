import assert from 'node:assert/strict'
import test from 'node:test'
import { modelErrorMessage } from '../src/utils/modelErrors.js'

test('model failures explain the concrete cause', () => {
  const reasons = {
    EMPTY_AGENT_RESPONSE: 'errorModelEmptyResponse',
    MODEL_EMPTY_RESPONSE: 'errorModelEmptyResponse',
    MODEL_TOOL_PROTOCOL_ERROR: 'errorModelProtocol',
    CONTEXT_COMPACTION_FAILED: 'errorModelCompactionFailed',
    MODEL_TIMEOUT: 'errorModelTimeout',
    MODEL_QUOTA_EXCEEDED: 'errorModelQuotaExceeded',
    MODEL_AUTHENTICATION_ERROR: 'errorModelAuthentication',
    MODEL_PERMISSION_DENIED: 'errorModelPermissionDenied',
    MODEL_RATE_LIMITED: 'errorModelRateLimited',
    MODEL_INVALID_REQUEST: 'errorModelInvalidRequest',
    MODEL_NOT_FOUND: 'errorModelNotFound',
    MODEL_UNAVAILABLE: 'errorModelUnavailable',
    MODEL_STREAM_ERROR: 'errorModelStream'
  }
  for (const [code, key] of Object.entries(reasons)) {
    assert.equal(
      modelErrorMessage(code, (key) => key),
      `lens.chat.${key}`
    )
  }
})

test('unrelated errors keep their existing handling', () => {
  assert.equal(
    modelErrorMessage('RUN_TIMEOUT', (key) => key),
    ''
  )
  assert.equal(
    modelErrorMessage('VISION_PROVIDER_QUOTA_EXCEEDED', (key) => key),
    ''
  )
  assert.equal(
    modelErrorMessage('', (key) => key),
    ''
  )
})

test('a known model failure can carry a private diagnostic suffix', () => {
  const t = (key) => key
  const diagnostic = 'PRIVATE_MODEL_KEY=fake-value at /private/provider'
  assert.equal(
    modelErrorMessage(`MODEL_AUTHENTICATION_ERROR: ${diagnostic}`, t),
    'lens.chat.errorModelAuthentication'
  )
  assert.equal(
    modelErrorMessage(
      `Provider said MODEL_AUTHENTICATION_ERROR: ${diagnostic}`,
      t
    ),
    ''
  )
})
