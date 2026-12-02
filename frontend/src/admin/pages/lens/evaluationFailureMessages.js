import { lensRequestErrorCode } from '../../../utils/lensNodeErrors.js'
import {
  failureCode,
  runFailureMessage
} from '../../../utils/runFailureMessages.js'

const EVALUATION_ERRORS = new Map([
  ['LENSNODE_EVALUATION_NODE_UNAVAILABLE', 'nodeUnavailable'],
  ['EVALUATION_NODE_UNAVAILABLE', 'nodeUnavailable'],
  ['EVALUATION_NODE_BUSY_TIMEOUT', 'nodeBusyTimeout'],
  ['EVALUATION_DATASET_EMPTY', 'datasetEmpty'],
  ['EVALUATION_CASES_INVALID', 'casesUnavailable'],
  ['EVALUATION_CASES_MISSING', 'casesUnavailable'],
  ['EVALUATION_DISPATCH_FAILED', 'dispatchFailed'],
  ['EVALUATION_CANCELLED', 'cancelled'],
  ['EVALUATION_TENANT_INACTIVE', 'tenantInactive'],
  ['EVALUATION_RUN_ACTIVE', 'runStateChanged'],
  ['EVALUATION_RUN_NOT_PAUSED', 'runStateChanged'],
  ['EVALUATION_RUN_NOT_PAUSABLE', 'runStateChanged']
])

const DATASET_STATUSES = new Set(['draft', 'active', 'archived'])
const RUN_STATUSES = new Set([
  'queued',
  'running',
  'paused',
  'cancelled',
  'failed',
  'completed'
])

export function publicEvaluationDatasetStatus(status) {
  return DATASET_STATUSES.has(status) ? status : 'unknown'
}

export function publicEvaluationRunStatus(status) {
  return RUN_STATUSES.has(status) ? status : 'unknown'
}

export function evaluationDatasetStatusLabel(status, t) {
  const key = publicEvaluationDatasetStatus(status)
  return key === 'unknown'
    ? t('common.status.unknown')
    : t(`evaluation.status.${key}`)
}

export function evaluationRunStatusLabel(status, t) {
  const key = publicEvaluationRunStatus(status)
  return key === 'unknown'
    ? t('common.status.unknown')
    : t(`evaluation.runStatus.${key}`)
}

export function evaluationFailureMessage(
  value,
  t,
  fallback = t('evaluation.errors.executionFailed')
) {
  const key = EVALUATION_ERRORS.get(failureCode(value))
  return key
    ? t(`evaluation.errors.${key}`)
    : runFailureMessage(value, t, fallback)
}

export function evaluationRequestFailureMessage(error, t) {
  return evaluationFailureMessage(
    lensRequestErrorCode(error),
    t,
    t('evaluation.errors.requestFailed')
  )
}

const REPORT_DIAGNOSTICS = new Set([
  'diagnostic',
  'diagnostics',
  'error',
  'error_code',
  'error_detail',
  'error_message',
  'errors',
  'exception',
  'failure_reason',
  'last_error',
  'traceback',
  'warning',
  'warnings'
])

const REPORT_NUMERIC_METRICS = new Set([
  'duration_seconds',
  'tool_calls',
  'total_tokens'
])

export function evaluationReportEvidence(value, t, te) {
  const label = (value) => {
    const code = failureCode(value).toLowerCase()
    if (/^[a-z_]+$/.test(code)) {
      const reason = `evaluation.report.evidenceReason.${code}`
      if (te(reason)) return t(reason)
      const termination = `lensRuns.termination.reason.${code}`
      if (te(termination)) return t(termination)
    }
    return evaluationFailureMessage(
      value,
      t,
      t('evaluation.report.evidenceReason.unknown')
    )
  }
  const walk = (entry) => {
    if (Array.isArray(entry)) return entry.map(walk)
    if (!entry || typeof entry !== 'object') return entry
    return Object.fromEntries(
      Object.entries(entry).flatMap(([key, content]) => {
        const field = key.toLowerCase()
        if (field === 'message') return []
        if (
          REPORT_NUMERIC_METRICS.has(field) &&
          content != null &&
          !Number.isFinite(content)
        ) {
          return [[key, null]]
        }
        if (field === 'reason' && content) {
          return [[key, label(content)]]
        }
        if (field === 'path' && entry.reason === 'invalid_path') return []
        if (REPORT_DIAGNOSTICS.has(field) && content) {
          const values = Array.isArray(content) ? content : [content]
          const labels = [
            ...new Set(values.filter(Boolean).map((item) => label(item)))
          ]
          return [[key, Array.isArray(content) ? labels : labels[0]]]
        }
        return [[key, walk(content)]]
      })
    )
  }
  return walk(value)
}

const JUDGE_NOTICE_STATUSES = new Set([
  'not_configured',
  'skipped',
  'judge_failed'
])
const CALIBRATION_VERDICTS = new Set(['pass', 'fail', 'inconclusive'])

export function calibrationVerdictLabel(verdict, t) {
  const key = CALIBRATION_VERDICTS.has(verdict) ? verdict : 'unknown'
  return t(`evaluation.calibration.verdict.${key}`)
}

export function evaluationJudgePresentation(evidence, t) {
  if (!evidence) return null
  if (evidence.status !== 'ok') {
    const key = JUDGE_NOTICE_STATUSES.has(evidence.status)
      ? evidence.status
      : 'unknown'
    return {
      notice: t(`evaluation.report.judgeStatus.${key}`),
      model: '',
      dimensions: []
    }
  }
  return {
    notice: '',
    model: evidence.model?.model_ref || '',
    dimensions: ['answer', 'evidence']
      .filter((name) => evidence[name])
      .map((name) => {
        const { verdict, rationale } = evidence[name]
        return {
          name,
          verdict: calibrationVerdictLabel(verdict, t),
          rationale: CALIBRATION_VERDICTS.has(verdict) ? rationale : ''
        }
      })
  }
}

const IMPORT_ERRORS = new Map([
  ['empty payload', 'importEmpty'],
  ['no rows found', 'importEmpty'],
  ['file must be UTF-8', 'importEncoding'],
  ['filename must end in .csv or .jsonl', 'importFileType'],
  ['row must be an object', 'importObjectRequired'],
  ['input is required', 'importInputRequired'],
  ['config: expected a JSON object', 'importConfigObjectRequired']
])

export function evaluationImportErrorMessage(value, t) {
  if (typeof value === 'string') {
    const limit = /^超过 (\d{1,6}) 行上限$/.exec(value)
    if (limit)
      return t('evaluation.errors.importRowLimit', { limit: Number(limit[1]) })
    const key = IMPORT_ERRORS.get(value)
    if (key) return t(`evaluation.errors.${key}`)
    if (value.startsWith('invalid JSON ('))
      return t('evaluation.errors.importInvalidJson')
    if (value.startsWith('config: invalid JSON ('))
      return t('evaluation.errors.importConfigInvalidJson')
  }
  return t('evaluation.errors.importInvalidRow')
}
