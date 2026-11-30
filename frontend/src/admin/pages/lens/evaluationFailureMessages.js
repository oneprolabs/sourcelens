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
