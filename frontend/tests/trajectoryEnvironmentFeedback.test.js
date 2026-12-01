import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  trajectoryDisplayPayload,
  trajectoryNoticePayload
} from '../src/admin/pages/lens/runTrajectory.js'
import { trajectoryFailureMessage } from '../src/utils/runFailureMessages.js'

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

test('skill traces omit runtime environment names and translate structured diagnostics', () => {
  const internal = 'PRIVATE_SETTING=fixture-value'
  for (const locale of ['zh-CN', 'en', 'es']) {
    const common = JSON.parse(
      readFileSync(new URL(`../src/locales/${locale}.json`, import.meta.url))
    )
    const admin = JSON.parse(
      readFileSync(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url)
      )
    )
    const t = (key) =>
      key.split('.').reduce((part, name) => part[name], { ...common, ...admin })

    assert.deepEqual(
      trajectoryNoticePayload(
        {
          event_type: 'step.event',
          payload: {
            agent_event: 'tool.run_skill_transform.start',
            environment_names: ['PRIVATE_SETTING'],
            message: internal,
            skill: 'sample',
            input_bytes: 42
          }
        },
        t
      ),
      {
        agent_event: 'tool.run_skill_transform.start',
        skill: 'sample',
        input_bytes: 42
      }
    )
    const output = {
      ok: true,
      items: [
        {
          status: 'FAILED',
          code: 'ENVIRONMENT_NOT_BOUND',
          message: internal
        },
        {
          warning: { error_code: 'MCP_ENVIRONMENT_REQUIRED', detail: internal }
        },
        { status: 'success', message: 'Business output', count: 2 }
      ]
    }
    assert.deepEqual(trajectoryDisplayPayload(output, t), {
      ok: true,
      items: [
        {
          status: 'FAILED',
          error: t('lensNodeErrors.skillEnvironmentRequired')
        },
        { warning: t('lensNodeErrors.mcpEnvironmentRequired') },
        { status: 'success', message: 'Business output', count: 2 }
      ]
    })
  }
})

test('script diagnostics in successful output keep business data without exposing process output', () => {
  const internal = 'PRIVATE_SETTING=fixture-value'
  const output = {
    ok: true,
    stdout: 'Report completed',
    stderr: `Missing MCP environment variable: ${internal}`,
    stderr_bytes: 42,
    stderr_ref: '/private/runtime.log',
    stderr_synopsis: { keys: [internal] },
    items: [
      {
        success: false,
        error: 'ENVIRONMENT_NOT_BOUND',
        stdout: internal,
        stdout_synopsis: { keys: [internal] },
        stderr: internal
      },
      { ok: true, stderr: internal, stderr_truncated: true },
      { status: 'success', message: 'Processed 4 documents' }
    ]
  }
  for (const locale of ['zh-CN', 'en', 'es']) {
    const messages = JSON.parse(
      readFileSync(new URL(`../src/locales/${locale}.json`, import.meta.url))
    )
    const admin = JSON.parse(
      readFileSync(
        new URL(`../src/admin/locales/${locale}.json`, import.meta.url)
      )
    )
    const t = (key) =>
      key
        .split('.')
        .reduce((part, name) => part[name], { ...messages, ...admin })
    assert.deepEqual(trajectoryDisplayPayload(output, t), {
      ok: true,
      stdout: 'Report completed',
      stderr: t('lensNodeErrors.mcpEnvironmentRequired'),
      stderr_bytes: 42,
      items: [
        {
          success: false,
          error: t('lensNodeErrors.skillEnvironmentRequired')
        },
        {
          ok: true,
          stderr: t('lensRuns.trajectoryNoticeReason.unknown'),
          stderr_truncated: true
        },
        { status: 'success', message: 'Processed 4 documents' }
      ]
    })
    assert.equal(
      trajectoryFailureMessage(
        {},
        { content: JSON.stringify({ ok: false, stderr: output.stderr }) },
        t
      ),
      t('lensNodeErrors.mcpEnvironmentRequired')
    )
  }
})
