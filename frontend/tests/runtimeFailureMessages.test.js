import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  chatSubmitFailureMessage,
  runFailureMessage,
  runRequestFailureMessage,
  trajectoryFailureMessage
} from '../src/utils/runFailureMessages.js'
import {
  datasourceConversionNotices,
  datasourceSyncNotices,
  taskConversionReason,
  taskFailureMessage,
  taskMetricNumber,
  taskProgressMessage,
  taskResultPresentation,
  taskSyncItemReason
} from '../src/utils/taskFailureMessages.js'
import { getVerificationErrorMessage } from '../src/utils/verificationError.js'
import {
  calibrationVerdictLabel,
  evaluationFailureMessage,
  evaluationImportErrorMessage,
  evaluationJudgePresentation,
  evaluationReportEvidence,
  evaluationRequestFailureMessage
} from '../src/admin/pages/lens/evaluationFailureMessages.js'
import { trajectoryNoticePayload } from '../src/admin/pages/lens/runTrajectory.js'

const internal = 'PRIVATE_MCP_TOKEN=fixture-value at /private/config/provider'
const locales = ['zh-CN', 'en', 'es']
const translate = (locale, catalog = 'locales') => {
  const messages = JSON.parse(
    readFileSync(new URL(`../src/${catalog}/${locale}.json`, import.meta.url))
  )
  return (key, params = {}) => {
    const template = key
      .split('.')
      .reduce((value, part) => value?.[part], messages)
    assert.equal(typeof template, 'string', `Missing ${locale}: ${key}`)
    return template.replace(/\{(\w+)\}/g, (_, name) => params[name])
  }
}

test('runtime notices translate retry and recovery reasons and omit stored diagnostics', () => {
  for (const locale of locales) {
    const common = translate(locale)
    const admin = translate(locale, 'admin/locales')
    const t = (key) => (key.startsWith('lensRuns.') ? admin(key) : common(key))
    assert.deepEqual(
      trajectoryNoticePayload(
        {
          event_type: 'retry.started',
          payload: { reason: 'tool_protocol_error' }
        },
        t
      ),
      { reason: t('lensRuns.trajectoryNoticeReason.protocol') }
    )
    const payload = {
      agent_event: 'deepagents.capability.exhausted',
      reason: 'execution_failed',
      error_type: 'configuration',
      recovery: internal,
      warning: `MCP_ENVIRONMENT_REQUIRED: ${internal}`,
      exception: internal,
      message: internal,
      current: 29
    }
    const event = { event_type: 'step.event', payload }
    assert.deepEqual(trajectoryNoticePayload(event, t), {
      agent_event: 'deepagents.capability.exhausted',
      reason: t('lensRuns.termination.reason.execution_failed'),
      error_type: t('lensRuns.termination.errorType.configuration'),
      recovery: t('lens.chat.runtime.recovery.configuration'),
      warning: t('lensNodeErrors.mcpEnvironmentRequired'),
      exception: t('lensRuns.trajectoryNoticeReason.unknown'),
      current: 29
    })
    assert.equal(
      trajectoryNoticePayload(
        { ...event, payload: { ...payload, reason: internal } },
        t
      ).reason,
      t('lensRuns.trajectoryNoticeReason.unknown')
    )
    assert.equal(payload.recovery, internal)
    const output = { reason: 'Business reason', message: 'Business message' }
    assert.deepEqual(
      trajectoryNoticePayload(
        { event_type: 'tool.completed', payload: output },
        t
      ),
      output
    )
  }
})

function requestError(payload) {
  return Object.assign(new Error(internal), { response: { data: payload } })
}

test('successful tool traces localize diagnostics inside structured and serialized output', () => {
  for (const locale of locales) {
    const common = translate(locale)
    const admin = translate(locale, 'admin/locales')
    const t = (key) => (key.startsWith('lensRuns.') ? admin(key) : common(key))
    const output = {
      content: JSON.stringify({
        ok: true,
        message: 'Business message',
        warning: { code: 'MCP_ENVIRONMENT_REQUIRED', message: internal }
      }),
      metadata: { error_detail: internal, warnings: [internal, internal] },
      response: JSON.stringify([{ traceback: internal }])
    }
    const localized = trajectoryNoticePayload(
      { event_type: 'tool.completed', payload: { result: output } },
      t
    ).result
    assert.deepEqual(JSON.parse(localized.content), {
      ok: true,
      message: 'Business message',
      warning: t('lensNodeErrors.mcpEnvironmentRequired')
    })
    assert.equal(
      localized.metadata.error_detail,
      t('lensRuns.trajectoryNoticeReason.unknown')
    )
    assert.deepEqual(localized.metadata.warnings, [
      t('lensRuns.trajectoryNoticeReason.unknown')
    ])
    assert.deepEqual(JSON.parse(localized.response), [
      { traceback: t('lensRuns.trajectoryNoticeReason.unknown') }
    ])
    assert.doesNotMatch(
      JSON.stringify(localized),
      /PRIVATE_MCP_TOKEN|fixture-value/
    )
  }
})

test('nested trajectory records do not repeat diagnostic text in adjacent fields', () => {
  for (const locale of locales) {
    const common = translate(locale)
    const admin = translate(locale, 'admin/locales')
    const t = (key) => (key.startsWith('lensRuns.') ? admin(key) : common(key))
    const known = t('lensNodeErrors.mcpEnvironmentRequired')
    const unknown = t('lensRuns.trajectoryNoticeReason.unknown')
    const event = {
      event_type: 'tool.completed',
      payload: {
        result: {
          content: JSON.stringify({
            message: 'Business message',
            items: [
              {
                status: 'failed',
                code: 'MCP_ENVIRONMENT_REQUIRED',
                message: internal,
                detail: { provider: internal },
                summary: `Lookup failed: ${internal}`,
                count: 1
              },
              { ok: false, reason: internal, summary: internal },
              {
                warning: {
                  code: 'MCP_ENVIRONMENT_REQUIRED',
                  message: internal
                },
                detail: internal,
                summary: `Warning: ${internal}`,
                message: 'Partial business result',
                count: 2
              },
              { error_code: 'MCP_ENVIRONMENT_REQUIRED', message: internal },
              { errors: [], message: 'Successful business result' }
            ]
          })
        }
      }
    }
    const localized = JSON.parse(
      trajectoryNoticePayload(event, t).result.content
    )
    assert.deepEqual(localized, {
      message: 'Business message',
      items: [
        { status: 'failed', error: known, count: 1 },
        { ok: false, error: unknown },
        { warning: known, message: 'Partial business result', count: 2 },
        { error_code: known },
        { errors: [], message: 'Successful business result' }
      ]
    })
    assert.match(event.payload.result.content, /PRIVATE_MCP_TOKEN/)
  }
})

test('older successful task records display diagnostic notices without exposing their result payload', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const clean = { processed: 3, status: 'success' }
    assert.deepEqual(taskResultPresentation(clean, t), {
      output: clean,
      notices: []
    })
    const legacy = {
      processed: 3,
      steps: [
        { error: { code: 'MCP_ENVIRONMENT_REQUIRED', message: internal } },
        { status: 'failed', message: internal }
      ]
    }
    assert.deepEqual(taskResultPresentation(legacy, t), {
      output: null,
      notices: [
        t('lensNodeErrors.mcpEnvironmentRequired'),
        t('taskManagement.list.resultWarning')
      ]
    })
    assert.deepEqual(taskResultPresentation({ warnings: [internal] }, t), {
      output: null,
      notices: [t('taskManagement.list.resultWarning')]
    })
  }
})

test('legacy nested task diagnostics are localized even when the task status is successful', () => {
  for (const locale of locales) {
    const t = translate(locale)
    assert.deepEqual(
      taskResultPresentation(
        {
          status: 'success',
          results: [
            { failure_reason: 'MCP_ENVIRONMENT_REQUIRED: ' + internal },
            { error_detail: internal },
            { status: 'timed_out', detail: internal },
            { traceback: internal }
          ]
        },
        t
      ),
      {
        output: null,
        notices: [
          t('lensNodeErrors.mcpEnvironmentRequired'),
          t('taskManagement.list.resultWarning')
        ]
      }
    )
  }
})

test('task results recognize serialized diagnostics without hiding clean serialized output', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const failed = {
      responses: [
        JSON.stringify({
          errorCode: 'MCP_ENVIRONMENT_REQUIRED',
          errorMessage: internal
        }),
        JSON.stringify([{ ok: false, detail: internal }])
      ]
    }
    assert.deepEqual(taskResultPresentation(failed, t), {
      output: null,
      notices: [
        t('lensNodeErrors.mcpEnvironmentRequired'),
        t('taskManagement.list.resultWarning')
      ]
    })
    const clean = { responses: [JSON.stringify({ processed: 3 })] }
    assert.deepEqual(taskResultPresentation(clean, t), {
      output: clean,
      notices: []
    })
  }
})

test('paused upload progress takes precedence over a stored success message', () => {
  const upload = {
    module: 'lens_datasource_upload',
    status: 'FAILURE',
    error: `DATASOURCE_DISABLED: ${internal}`,
    metadata: { progress_message_code: 'datasource_upload_duplicate' }
  }
  for (const locale of locales) {
    const t = translate(locale, 'admin/locales')
    assert.equal(
      taskProgressMessage(upload, t),
      t('lensAdmin.messages.uploadPaused')
    )
    assert.equal(
      taskProgressMessage({ ...upload, status: 'SUCCESS', error: '' }, t),
      t('lensAdmin.taskProgress.datasource_upload_duplicate')
    )
  }
})

test('task result notices cover singular warnings, stored errors and coded failures', () => {
  for (const locale of locales) {
    const t = translate(locale)
    for (const detail of [
      { warning: { code: 'MCP_ENVIRONMENT_REQUIRED', message: internal } },
      { last_error: `MCP_ENVIRONMENT_REQUIRED: ${internal}` },
      { status: 'failed', reason: `MCP_ENVIRONMENT_REQUIRED: ${internal}` },
      { status: 'skipped', reason: `MCP_ENVIRONMENT_REQUIRED: ${internal}` },
      { skipped: true, detail: `MCP_ENVIRONMENT_REQUIRED: ${internal}` },
      { diagnostics: [{ code: 'MCP_ENVIRONMENT_REQUIRED', detail: internal }] }
    ]) {
      assert.deepEqual(taskResultPresentation({ steps: [detail] }, t), {
        output: null,
        notices: [t('lensNodeErrors.mcpEnvironmentRequired')]
      })
    }
    const result = { ok: true, reason: 'Business reason', warning: '' }
    assert.deepEqual(taskResultPresentation(result, t), {
      output: result,
      notices: []
    })
    const skipped = { status: 'skipped', processed: 0 }
    assert.deepEqual(taskResultPresentation(skipped, t), {
      output: skipped,
      notices: []
    })
  }
})

test('run failures localize known errors and never echo diagnostic suffixes', () => {
  const messages = locales.map((locale) => {
    const t = translate(locale)
    const fallback = t('lens.chat.errorRunFailed')
    const environment = runRequestFailureMessage(
      requestError({
        data: {
          detail: { code: 'MCP_ENVIRONMENT_REQUIRED', message: internal }
        }
      }),
      t
    )
    assert.equal(environment, t('lensNodeErrors.mcpEnvironmentRequired'))
    assert.equal(
      runFailureMessage(`Missing MCP environment variable: ${internal}`, t),
      environment
    )
    assert.equal(
      runFailureMessage(`DATASOURCE_UNAVAILABLE:${internal}`, t),
      t('lensNodeErrors.datasourceUnavailable')
    )
    assert.equal(
      runFailureMessage('DATASOURCE_UNAVAILABLE:   ', t),
      t('lensNodeErrors.datasourceUploadRequired')
    )
    assert.equal(
      runRequestFailureMessage(
        requestError({ detail: { code: 'DATASOURCE_UNAVAILABLE' } }),
        t
      ),
      t('lensNodeErrors.datasourceUploadRequired')
    )
    assert.equal(
      runFailureMessage(`MODEL_RATE_LIMITED: ${internal}`, t),
      t('lens.chat.errorModelRateLimited')
    )
    assert.equal(
      runFailureMessage(`Unknown provider error: ${internal}`, t),
      fallback
    )
    assert.equal(
      runFailureMessage(`PRIVATE_TIMEOUT_SETTING=${internal}`, t),
      fallback
    )
    assert.equal(
      runFailureMessage(`NO_ACTIVITY_TIMEOUT: ${internal}`, t),
      t('lens.chat.errorRunTimeout')
    )
    assert.equal(
      runFailureMessage(`LENSNODE_RESUME_EXPIRED: ${internal}`, t),
      t('lens.chat.errorNodeLost')
    )
    assert.equal(
      runRequestFailureMessage(requestError({ detail: internal }), t),
      fallback
    )
    return environment
  })
  assert.equal(new Set(messages).size, locales.length)
})

test('failed tool results recover a known reason from the stored tool message', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const result = {
      status: 'error',
      content: JSON.stringify({
        error: 'MCP_ENVIRONMENT_REQUIRED',
        message: internal
      })
    }
    assert.equal(
      trajectoryFailureMessage({ result }, result, t),
      t('lensNodeErrors.mcpEnvironmentRequired')
    )
    for (const code of [
      'ENVIRONMENT_NOT_BOUND',
      'ENVIRONMENT_REFERENCE_MISSING'
    ]) {
      const output = {
        status: 'success',
        content: JSON.stringify({ ok: false, error: `${code}: ${internal}` })
      }
      assert.equal(
        trajectoryFailureMessage({ result: output }, output, t),
        t('lensNodeErrors.skillEnvironmentRequired')
      )
    }
    assert.equal(
      trajectoryFailureMessage(
        { result },
        { content: internal },
        t,
        'Fallback'
      ),
      'Fallback'
    )
    assert.equal(
      trajectoryFailureMessage(
        { error: `MODEL_TIMEOUT: ${internal}` },
        { content: internal },
        t
      ),
      t('lens.chat.errorModelTimeout')
    )
  }
})

test('trajectory failures recognize legacy codes without echoing exception data', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const label = t('lensNodeErrors.mcpEnvironmentRequired')
    const code = `MCP_ENVIRONMENT_REQUIRED: ${internal}`
    for (const [payload, output] of [
      [{ failure_reason: code, message: internal }, {}],
      [{ error: internal }, { error_code: code, stderr: internal }],
      [
        {},
        {
          content: JSON.stringify({
            ok: false,
            error_code: code,
            message: internal
          })
        }
      ]
    ]) {
      assert.equal(trajectoryFailureMessage(payload, output, t), label)
    }
  }
})

test('partial datasource sync results show only localized warnings and reasons', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const key = 'taskManagement.list.syncNotices'
    assert.deepEqual(
      datasourceSyncNotices(
        {
          partial_success: true,
          warnings: ['CONVERSION_PARTIAL_FAILED', internal, internal],
          failed_repositories: [
            { error: `LENS_SOURCE_CREDENTIAL_INVALID: ${internal}` },
            { error: internal }
          ]
        },
        t
      ),
      [
        t(`${key}.partial`),
        t(`${key}.conversion`),
        t(`${key}.unknown`),
        t('lensNodeErrors.datasourceCredentialInvalid'),
        t(`${key}.repository`)
      ]
    )
    assert.deepEqual(datasourceSyncNotices({ files: 3 }, t), [])
  }
})

test('sync metric rows localize node errors separately from conversion reasons', () => {
  for (const locale of locales) {
    const t = translate(locale)
    assert.equal(
      taskSyncItemReason(`LENS_SOURCE_CREDENTIAL_INVALID: ${internal}`, t),
      t('lensNodeErrors.datasourceCredentialInvalid')
    )
    assert.equal(
      taskSyncItemReason('UNCHANGED', t),
      t('taskManagement.list.conversionReasons.unchanged')
    )
    assert.equal(
      taskSyncItemReason(internal, t),
      t('taskManagement.list.syncNotices.itemUnavailable')
    )
    assert.equal(taskSyncItemReason('', t), '')
  }
})

test('successful file processing reports partial failures and translates conversion warnings', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const notices = datasourceConversionNotices(
      {
        failed: 2,
        warnings: [`PASSWORD_PROTECTED: ${internal}`, internal, internal]
      },
      t
    )
    assert.deepEqual(notices, [
      t('taskManagement.list.syncNotices.conversion'),
      t('taskManagement.list.conversionReasons.passwordProtected'),
      t('taskManagement.list.conversionReasons.incomplete')
    ])
    assert.deepEqual(datasourceConversionNotices({ converted: 4 }, t), [])
  }
})

test('evaluation errors preserve recoverable causes without disclosing provider output', () => {
  const messages = locales.map((locale) => {
    const t = translate(locale)
    const missingNode = evaluationRequestFailureMessage(
      requestError({
        data: { detail: 'LENSNODE_EVALUATION_NODE_UNAVAILABLE' }
      }),
      t
    )
    assert.equal(missingNode, t('evaluation.errors.nodeUnavailable'))
    assert.equal(
      evaluationFailureMessage(`EVALUATION_DISPATCH_FAILED: ${internal}`, t),
      t('evaluation.errors.dispatchFailed')
    )
    assert.equal(
      evaluationFailureMessage(`SKILL_ENVIRONMENT_REQUIRED:${internal}`, t),
      t('lensNodeErrors.skillEnvironmentRequired')
    )
    assert.equal(
      evaluationRequestFailureMessage(requestError({ detail: internal }), t),
      t('evaluation.errors.requestFailed')
    )
    return missingNode
  })
  assert.equal(new Set(messages).size, locales.length)
})

test('evaluation report evidence translates nested diagnostics while keeping valid scores and metrics', () => {
  const stored = {
    execution_success: {
      score: 0,
      detail: {
        reason: `MCP_ENVIRONMENT_REQUIRED: ${internal}`,
        message: internal
      }
    },
    latency: {
      detail: { reason: 'duration_unavailable', budget_seconds: 600 }
    },
    citations: {
      detail: { invalid: [{ path: internal, reason: 'invalid_path' }] }
    },
    execution_metrics: {
      total_tokens: 23,
      tool_calls: internal,
      warnings: [internal]
    },
    metadata: {
      provenance: { scoring_version: '4', failure_reason: 'execution_failed' }
    }
  }
  for (const locale of locales) {
    const common = translate(locale)
    const admin = translate(locale, 'admin/locales')
    const t = (key) => (key.startsWith('lensRuns.') ? admin(key) : common(key))
    const knownReasons = new Set([
      'evaluation.report.evidenceReason.duration_unavailable',
      'evaluation.report.evidenceReason.invalid_path',
      'lensRuns.termination.reason.execution_failed'
    ])
    const te = (key) => knownReasons.has(key)
    const displayed = evaluationReportEvidence(stored, t, te)
    assert.deepEqual(displayed, {
      execution_success: {
        score: 0,
        detail: { reason: t('lensNodeErrors.mcpEnvironmentRequired') }
      },
      latency: {
        detail: {
          reason: t('evaluation.report.evidenceReason.duration_unavailable'),
          budget_seconds: 600
        }
      },
      citations: {
        detail: {
          invalid: [
            { reason: t('evaluation.report.evidenceReason.invalid_path') }
          ]
        }
      },
      execution_metrics: {
        total_tokens: 23,
        tool_calls: null,
        warnings: [t('evaluation.report.evidenceReason.unknown')]
      },
      metadata: {
        provenance: {
          scoring_version: '4',
          failure_reason: t('lensRuns.termination.reason.execution_failed')
        }
      }
    })
    assert.equal(stored.execution_success.detail.message, internal)
  }
})

test('evaluation import keeps actionable row errors without showing parser exceptions', () => {
  for (const locale of locales) {
    const t = translate(locale)
    assert.equal(
      evaluationImportErrorMessage(`invalid JSON (${internal})`, t),
      t('evaluation.errors.importInvalidJson')
    )
    assert.equal(
      evaluationImportErrorMessage('input is required', t),
      t('evaluation.errors.importInputRequired')
    )
    assert.equal(
      evaluationImportErrorMessage('超过 2000 行上限', t),
      t('evaluation.errors.importRowLimit', { limit: 2000 })
    )
    assert.equal(
      evaluationImportErrorMessage(internal, t),
      t('evaluation.errors.importInvalidRow')
    )
  }
})

test('evaluation judge and calibration use localized states and hide incomplete judge output', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const contaminated = {
      model: { model_ref: internal },
      answer: { verdict: 'pass', rationale: internal },
      raw_response: internal
    }
    for (const status of [
      internal,
      '',
      'constructor',
      'judge_failed',
      'skipped',
      'not_configured'
    ]) {
      const key = ['judge_failed', 'skipped', 'not_configured'].includes(status)
        ? status
        : 'unknown'
      assert.deepEqual(
        evaluationJudgePresentation({ ...contaminated, status }, t),
        {
          notice: t(`evaluation.report.judgeStatus.${key}`),
          model: '',
          dimensions: []
        }
      )
    }
    assert.deepEqual(
      evaluationJudgePresentation(
        {
          status: 'ok',
          model: { model_ref: 'Fixture judge' },
          answer: { verdict: 'pass', rationale: 'Checked the answer.' },
          evidence: { verdict: internal, rationale: internal }
        },
        t
      ),
      {
        notice: '',
        model: 'Fixture judge',
        dimensions: [
          {
            name: 'answer',
            verdict: t('evaluation.calibration.verdict.pass'),
            rationale: 'Checked the answer.'
          },
          {
            name: 'evidence',
            verdict: t('evaluation.calibration.verdict.unknown'),
            rationale: ''
          }
        ]
      }
    )
    assert.equal(
      calibrationVerdictLabel(internal, t),
      t('evaluation.calibration.verdict.unknown')
    )
  }
})

test('historical task metrics accept numeric strings and reject diagnostic values', () => {
  for (const [value, expected] of [
    ['1289', 1289],
    [0, 0],
    [7.5, 7.5],
    [internal, null],
    [{ error: internal }, null],
    [['12'], null],
    [true, null],
    ['   ', null],
    [null, null],
    [-1, null],
    [Infinity, null]
  ]) {
    assert.equal(taskMetricNumber(value), expected)
  }
})

test('saved task failures and progress do not restore internal text to the UI', () => {
  for (const locale of locales) {
    const t = translate(locale)
    assert.equal(
      taskFailureMessage(
        { code: 'MCP_ENVIRONMENT_REQUIRED', message: internal },
        t
      ),
      t('lensNodeErrors.mcpEnvironmentRequired')
    )
    assert.equal(taskFailureMessage(internal, t), t('common.status.failed'))
    assert.equal(
      taskConversionReason(`CONVERSION_MAX_IMAGES_EXCEEDED: ${internal}`, t),
      t('taskManagement.list.conversionReasons.imageLimit')
    )
    assert.equal(
      taskConversionReason(`PASSWORD_PROTECTED: ${internal}`, t),
      t('taskManagement.list.conversionReasons.passwordProtected')
    )
    for (const reason of [
      'DOCUMENT_CONVERSION_TIMEOUT',
      'VISUAL_UPSTREAM_TIMEOUT'
    ]) {
      assert.equal(
        taskConversionReason(reason, t),
        t('taskManagement.list.conversionReasons.timedOut')
      )
    }
    assert.equal(
      taskConversionReason(internal, t),
      t('taskManagement.list.conversionReasons.incomplete')
    )
    assert.equal(
      taskProgressMessage(
        {
          status: 'STARTED',
          progress_message_code: internal,
          progress_message: internal
        },
        t
      ),
      t('common.status.processing')
    )
    assert.equal(
      taskProgressMessage(
        { metadata: { error: internal, progress_step: internal } },
        t
      ),
      t('common.status.failed')
    )
  }
})

test('sending a code localizes throttling and hides provider failures', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const fallback = 'auth.codeLogin.sendFailed'
    for (const [error_code, key] of [
      ['RATE_LIMITED', 'auth.codeLogin.sendRateLimited'],
      ['DELIVERY_FAILED', fallback],
      ['UNKNOWN_CODE', fallback]
    ]) {
      assert.equal(
        getVerificationErrorMessage(
          requestError({ data: { error_code, message: internal } }),
          t,
          fallback
        ),
        t(key)
      )
    }
  }
})

test('chat submission keeps known failure reasons and falls back safely by HTTP status', () => {
  for (const locale of locales) {
    const t = translate(locale)
    const response = (status, detail) => ({
      response: { status, data: { detail } }
    })
    assert.equal(
      chatSubmitFailureMessage(response(503, 'LENSNODE_UNAVAILABLE'), t),
      t('lensNodeErrors.offline')
    )
    assert.equal(
      chatSubmitFailureMessage(
        response(503, { code: 'MODEL_UNAVAILABLE', message: internal }),
        t
      ),
      t('lens.chat.errorModelUnavailable')
    )
    assert.equal(
      chatSubmitFailureMessage(response(500, internal), t),
      t('lens.chat.errorSubmitService')
    )
    assert.equal(
      chatSubmitFailureMessage(response(429, internal), t),
      t('lens.chat.errorSubmitBusy')
    )
    assert.equal(
      chatSubmitFailureMessage(response(403, internal), t),
      t('lens.chat.submitFailed')
    )
    assert.equal(
      chatSubmitFailureMessage({ code: 'ERR_NETWORK', message: internal }, t),
      t('lens.chat.errorSubmitConnection')
    )
  }
})

test('queued and interrupted runs explain what users can do without exposing diagnostics', () => {
  for (const locale of locales) {
    const t = translate(locale)
    for (const [code, key] of [
      ['LENSNODE_BUSY', 'lens.chat.errorNodeBusy'],
      ['LENSNODE_QUEUE_TIMEOUT', 'lens.chat.errorNodeQueueTimeout'],
      ['LENSNODE_DISCONNECTED', 'lens.chat.errorNodeLost'],
      ['LENSNODE_RESUME_UNSUPPORTED', 'lens.chat.errorNodeLost']
    ]) {
      const result = runFailureMessage(`${code}: ${internal}`, t)
      assert.equal(result, t(key))
      assert.ok(!result.includes(internal))
    }
  }
})
