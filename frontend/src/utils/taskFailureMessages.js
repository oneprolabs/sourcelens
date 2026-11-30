import { failureCode, runFailureMessage } from './runFailureMessages.js'

const PROGRESS_MESSAGE_CODES = new Set([
  'datasource_upload_completed',
  'datasource_upload_duplicate'
])

const CONVERSION_REASON_KEYS = new Map([
  ['UNCHANGED', 'unchanged'],
  ['UNSUPPORTED_TYPE', 'unsupported'],
  ['VISION_NOT_CONFIGURED', 'visionRequired'],
  ['NO_EXTRACTABLE_TEXT', 'noText'],
  ['PASSWORD_PROTECTED', 'passwordProtected'],
  ['DOCUMENT_CONVERSION_TIMEOUT', 'timedOut'],
  ['VISUAL_UPSTREAM_TIMEOUT', 'timedOut'],
  ['FILE_TOO_LARGE', 'sizeLimit'],
  ['VISUAL_PAYLOAD_TOO_LARGE', 'sizeLimit'],
  ['PAGE_LIMIT_EXCEEDED', 'pageLimit'],
  ['CONVERSION_MAX_IMAGES_EXCEEDED', 'imageLimit'],
  ['SPREADSHEET_RANGE_TRUNCATED', 'spreadsheetLimit'],
  ['SPREADSHEET_XML_BUDGET_EXCEEDED', 'spreadsheetLimit']
])

export function taskConversionReason(value, t) {
  if (!value) return ''
  const key = CONVERSION_REASON_KEYS.get(failureCode(value)) || 'incomplete'
  return t(`taskManagement.list.conversionReasons.${key}`)
}

const STATUS_KEYS = new Map([
  ['PENDING', 'pending'],
  ['RECEIVED', 'pending'],
  ['STARTED', 'processing'],
  ['RETRY', 'processing'],
  ['CANCELLING', 'processing'],
  ['SUCCESS', 'completed'],
  ['FAILURE', 'failed'],
  ['REVOKED', 'cancelled']
])

export function taskFailureMessage(error, t) {
  return error ? runFailureMessage(error, t, t('common.status.failed')) : ''
}

export function taskProgressMessage(task, t, fallback = '') {
  const progress = task?.metadata ?? task
  const code = progress?.progress_message_code
  if (PROGRESS_MESSAGE_CODES.has(code)) {
    return t(`lensAdmin.taskProgress.${code}`)
  }

  const error = task?.error || progress?.error
  if (error) return taskFailureMessage(error, t)
  if (fallback) return fallback

  if (!progress?.progress_step && !progress?.progress_message) return ''
  const status = STATUS_KEYS.get(task?.status)
  return status ? t(`common.status.${status}`) : ''
}
