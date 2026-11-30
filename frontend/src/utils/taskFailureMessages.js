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

export function datasourceTaskKind(task) {
  switch (task?.module) {
    case 'lens_datasource':
      return 'sync'
    case 'lens_datasource_conversion':
      return 'conversion'
    case 'lens_datasource_upload':
      return 'upload'
  }
  switch (task?.metadata?.type) {
    case 'datasource':
      return 'sync'
    case 'datasource_conversion':
      return 'conversion'
    case 'datasource_upload':
      return 'upload'
  }
  return ''
}

export function datasourceConversionSummary(task) {
  return (
    task?.metadata?.conversion_summary ||
    task?.metadata?.markdown_summary ||
    task?.result?.conversion_summary
  )
}

export function datasourceConversionNotices(summary, t) {
  const notices = new Set()
  if (Number(summary?.failed) > 0) {
    notices.add(t('taskManagement.list.syncNotices.conversion'))
  }
  if (Array.isArray(summary?.warnings)) {
    for (const warning of summary.warnings) {
      if (warning) notices.add(taskConversionReason(warning, t))
    }
  }
  return [...notices]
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

const SYNC_NOTICE_KEYS = new Map([
  ['DATASOURCE_SYNC_PARTIAL_SUCCESS', 'partial'],
  ['CONVERSION_PARTIAL_FAILED', 'conversion']
])

export function datasourceSyncNotices(result, t) {
  const translate = (key) => t(`taskManagement.list.syncNotices.${key}`)
  const notices = new Set()
  if (result?.partial_success === true) notices.add(translate('partial'))
  if (Array.isArray(result?.warnings)) {
    for (const warning of result.warnings) {
      if (!warning) continue
      const key = SYNC_NOTICE_KEYS.get(failureCode(warning))
      notices.add(
        key
          ? translate(key)
          : runFailureMessage(warning, t, translate('unknown'))
      )
    }
  }
  if (Array.isArray(result?.failed_repositories)) {
    for (const repository of result.failed_repositories) {
      notices.add(
        runFailureMessage(repository?.error, t, translate('repository'))
      )
    }
  }
  return [...notices]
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
