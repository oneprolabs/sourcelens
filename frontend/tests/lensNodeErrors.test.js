import assert from 'node:assert/strict'
import test from 'node:test'

import { lensNodeErrorMessage } from '../src/utils/lensNodeErrors.js'

test('maps an unavailable LensNode to the offline retry message', () => {
  const seen = []
  const message = lensNodeErrorMessage('LENSNODE_UNAVAILABLE', (key) => {
    seen.push(key)
    return key
  })

  assert.equal(message, 'lensNodeErrors.offline')
  assert.deepEqual(seen, ['lensNodeErrors.offline'])
})

test('explains a bound datasource failure without showing the diagnostic suffix', () => {
  const seen = []
  const message = lensNodeErrorMessage(
    'DATASOURCE_UNAVAILABLE:PRIVATE_MCP_TOKEN=fixture-only at /private/workspace',
    (key, params) => {
      seen.push([key, params])
      return key
    }
  )

  assert.equal(message, 'lensNodeErrors.datasourceUnavailable')
  assert.deepEqual(seen, [['lensNodeErrors.datasourceUnavailable', undefined]])
})

test('falls back for a raw LensNode datasource target failure', () => {
  const message = lensNodeErrorMessage(
    'DATASOURCE_TARGET_UNAVAILABLE:64fd100d-968f-47e9-9695-2ef65bc1f683',
    (key) => key
  )

  assert.equal(message, 'lensNodeErrors.datasourceUploadRequired')
})

test('falls back when the empty datasource has no resolvable name', () => {
  const message = lensNodeErrorMessage('DATASOURCE_UNAVAILABLE:', (key) => key)

  assert.equal(message, 'lensNodeErrors.datasourceUploadRequired')
})

test('maps a conversion guard to a translated message', () => {
  const message = lensNodeErrorMessage(
    'DATASOURCE_CONVERSION_TYPE_REQUIRED',
    (key) => key
  )

  assert.equal(message, 'lensNodeErrors.datasourceConversionTypeRequired')
})

test('maps datasource upload failures to translated messages', () => {
  const cases = {
    DATASOURCE_UPLOAD_LINK_INVALID: 'datasourceUploadLinkInvalid',
    DATASOURCE_UPLOAD_ORPHANED: 'datasourceUploadOrphaned',
    DATASOURCE_UPLOAD_TIMEOUT: 'datasourceUploadTimeout',
    DATASOURCE_UPLOAD_TOO_LARGE: 'datasourceUploadTooLarge',
    DATASOURCE_QUEUE_TIMEOUT: 'datasourceQueueTimeout'
  }
  Object.entries(cases).forEach(([code, key]) => {
    assert.equal(
      lensNodeErrorMessage(code, (name) => name),
      `lensNodeErrors.${key}`
    )
  })
})

test('returns no message for an unmapped error code', () => {
  assert.equal(
    lensNodeErrorMessage('SOME_UNKNOWN_CODE', (key) => key),
    ''
  )
})

test('explains why a queued question cannot run after disabling its assistant', () => {
  assert.equal(
    lensNodeErrorMessage('ASSISTANT_DISABLED', (key) => key),
    'lensNodeErrors.assistantDisabled'
  )
})

test('recognizes runtime environment failures without interpolating names or values', () => {
  const t = (key, params) => {
    assert.equal(params, undefined)
    return key
  }
  assert.equal(
    lensNodeErrorMessage(
      'Missing MCP environment variable: PRIVATE_MCP_TOKEN',
      t
    ),
    'lensNodeErrors.mcpEnvironmentRequired'
  )
  assert.equal(
    lensNodeErrorMessage('SKILL_ENVIRONMENT_REQUIRED:PRIVATE_SKILL_TOKEN', t),
    'lensNodeErrors.skillEnvironmentRequired'
  )
})
