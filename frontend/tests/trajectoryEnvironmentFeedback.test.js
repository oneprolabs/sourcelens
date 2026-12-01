import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  trajectoryDisplayPayload,
  trajectoryNoticePayload
} from '../src/admin/pages/lens/runTrajectory.js'

test('legacy tool output localizes standalone configuration errors without rewriting normal input or results', () => {
  const rawMcp = 'Missing MCP environment variable: PRIVATE_SETTING=value'
  const rawSkill = 'ENVIRONMENT_REFERENCE_MISSING: /private/host/config'
  const business = 'Documentation mentions ENVIRONMENT_REFERENCE_MISSING.'
  for (const locale of ['zh-CN', 'en', 'es']) {
    const messages = JSON.parse(
      readFileSync(new URL(`../src/locales/${locale}.json`, import.meta.url))
    )
    const t = (key) =>
      key.split('.').reduce((part, name) => part[name], messages)
    assert.equal(
      trajectoryDisplayPayload(rawMcp, t),
      messages.lensNodeErrors.mcpEnvironmentRequired
    )
    const event = {
      event_type: 'tool.completed',
      payload: {
        arguments: { query: rawMcp },
        result: { status: 'success', content: [rawSkill, business] }
      }
    }
    assert.deepEqual(trajectoryNoticePayload(event, t), {
      arguments: { query: rawMcp },
      result: {
        status: 'success',
        content: [messages.lensNodeErrors.skillEnvironmentRequired, business]
      }
    })
  }
})
