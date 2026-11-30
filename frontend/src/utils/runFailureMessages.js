import { lensNodeErrorMessage, lensRequestErrorCode } from './lensNodeErrors.js'
import { modelErrorMessage } from './modelErrors.js'

const RUN_ERROR_KEYS = new Map([
  ['LENS_RUN_TIMEOUT', 'errorModelTimeout'],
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
    lensNodeErrorMessage(code, t) ||
    modelErrorMessage(code, t) ||
    fallback
  )
}

export function runRequestFailureMessage(error, t, fallback) {
  return runFailureMessage(lensRequestErrorCode(error), t, fallback)
}

export function trajectoryFailureMessage(payload, output, t, fallback) {
  const content = output?.content ?? output
  let toolMessage = content
  if (typeof content === 'string' && content.trimStart().startsWith('{')) {
    try {
      toolMessage = JSON.parse(content)
    } catch {
      toolMessage = null
    }
  }
  for (const value of [
    payload?.error,
    payload?.error_code,
    payload?.code,
    output?.error,
    output?.code,
    toolMessage?.error,
    toolMessage?.code,
    toolMessage
  ]) {
    const label = runFailureMessage(value, t, '')
    if (label) return label
  }
  return fallback ?? t('lens.chat.errorRunFailed')
}
