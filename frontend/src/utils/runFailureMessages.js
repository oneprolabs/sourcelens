import { lensNodeErrorMessage, lensRequestErrorCode } from './lensNodeErrors.js'
import { modelErrorMessage } from './modelErrors.js'

const RUN_ERROR_KEYS = new Map([
  ['LENS_RUN_TIMEOUT', 'errorRunTimeout'],
  ['RUN_TIMEOUT', 'errorRunTimeout'],
  ['NO_ACTIVITY_TIMEOUT', 'errorRunTimeout'],
  ['LENSNODE_QUEUE_TIMEOUT', 'errorNodeQueueTimeout'],
  ['LENSNODE_BUSY', 'errorNodeBusy'],
  ['LENSNODE_DISCONNECTED', 'errorNodeLost'],
  ['LENSNODE_RESUME_UNSUPPORTED', 'errorNodeLost'],
  ['LENSNODE_RESUME_EXPIRED', 'errorNodeLost'],
  ['IMAGE_ATTACHMENT_UNREADABLE', 'errorImagePreprocessing'],
  ['IMAGE_PREPROCESSING_FAILED', 'errorImagePreprocessing'],
  ['VISION_MODEL_CONFIGURATION_INVALID', 'errorVisionModelConfiguration'],
  ['MODEL_CONFIGURATION_INVALID', 'errorVisionModelConfiguration'],
  ['MODEL_NOT_VISION_CAPABLE', 'errorModelNotVisionCapable'],
  ['VISION_MODEL_NOT_CONFIGURED', 'errorVisionModelNotConfigured'],
  ['VISION_PROVIDER_QUOTA_EXCEEDED', 'errorVisionProviderQuotaExceeded'],
  ['PROVIDER_QUOTA_EXCEEDED', 'errorVisionProviderQuotaExceeded'],
  ['VISION_PROVIDER_UNAVAILABLE', 'errorVisionProviderUnavailable'],
  ['PROVIDER_UNAVAILABLE', 'errorVisionProviderUnavailable']
])

export function failureCode(value) {
  const raw = typeof value === 'string' ? value : value?.code
  if (typeof raw !== 'string') return ''
  const code = raw.split(':', 1)[0].trim().toUpperCase()
  return code === 'MISSING MCP ENVIRONMENT VARIABLE'
    ? 'MCP_ENVIRONMENT_REQUIRED'
    : code
}

export function runFailureMessage(
  value,
  t,
  fallback = t('lens.chat.errorRunFailed')
) {
  const code = failureCode(value)
  const key = RUN_ERROR_KEYS.get(code)
  return (
    (key && t(`lens.chat.${key}`)) ||
    lensNodeErrorMessage(typeof value === 'string' ? value : value?.code, t) ||
    lensNodeErrorMessage(code, t) ||
    modelErrorMessage(code, t) ||
    fallback
  )
}

export function runRequestFailureMessage(error, t, fallback) {
  return runFailureMessage(lensRequestErrorCode(error), t, fallback)
}

export function chatSubmitFailureMessage(error, t) {
  const status = error?.response?.status
  let fallback = 'submitFailed'
  if (status === 429) {
    fallback = 'errorSubmitBusy'
  } else if (status >= 500) {
    fallback = 'errorSubmitService'
  } else if (
    !status &&
    (error?.isAxiosError || error?.code === 'ERR_NETWORK')
  ) {
    fallback = 'errorSubmitConnection'
  }
  return runRequestFailureMessage(error, t, t(`lens.chat.${fallback}`))
}

export function trajectoryToolMessage(value) {
  if (typeof value === 'string' && value.trimStart().startsWith('{')) {
    try {
      return JSON.parse(value)
    } catch {
      return null
    }
  }
  return value
}

export function trajectoryFailureMessage(payload, output, t, fallback) {
  const toolMessage = trajectoryToolMessage(output?.content ?? output)
  for (const value of [
    payload?.error,
    payload?.error_code,
    payload?.code,
    payload?.failure_reason,
    output?.error,
    output?.error_code,
    output?.code,
    toolMessage?.error,
    toolMessage?.error_code,
    toolMessage?.code,
    payload?.reason,
    payload?.message,
    output?.stderr,
    toolMessage?.stderr,
    toolMessage
  ]) {
    const label = runFailureMessage(value, t, '')
    if (label) return label
  }
  return fallback ?? t('lens.chat.errorRunFailed')
}
