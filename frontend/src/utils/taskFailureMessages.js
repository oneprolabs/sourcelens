import { failureCode, runFailureMessage } from './runFailureMessages.js'

export function taskMetricNumber(value) {
  if (
    typeof value !== 'number' &&
    (typeof value !== 'string' || !value.trim())
  ) {
    return null
  }
  const number = Number(value)
  return Number.isFinite(number) && number >= 0 ? number : null
}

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

export function taskSyncItemReason(value, t) {
  if (!value) return ''
  return CONVERSION_REASON_KEYS.has(failureCode(value))
    ? taskConversionReason(value, t)
    : runFailureMessage(
        value,
        t,
        t('taskManagement.list.syncNotices.itemUnavailable')
      )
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

export function datasourceTaskFailureMessage(task, t) {
  const progress = task?.metadata ?? task
  const failed = task?.status === 'FAILURE'
  const error = task?.error || progress?.error
  if (!error && !failed) return ''

  const kind = datasourceTaskKind(task)
  const fallback =
    {
      upload: 'datasourceUploadFailed',
      conversion: 'datasourceConversionFailed'
    }[kind] || 'datasourceSyncFailed'
  for (const diagnostic of [
    error,
    failed ? progress?.progress_message_code : null,
    failed ? progress?.progress_message : null
  ]) {
    if (
      kind === 'upload' &&
      failureCode(diagnostic) === 'DATASOURCE_DISABLED'
    ) {
      return t('lensAdmin.messages.uploadPaused')
    }
    const label = runFailureMessage(diagnostic, t, '')
    if (label) return label
  }
  return t(`lensNodeErrors.${fallback}`)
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

export function taskResultPresentation(result, t) {
  const notices = new Set()
  const fallback = t('taskManagement.list.resultWarning')
  const addNotice = (value) =>
    notices.add(runFailureMessage(value, t, fallback))

  const inspect = (value) => {
    if (typeof value === 'string' && /^(?:\{|\[)/.test(value.trimStart())) {
      let parsed
      try {
        parsed = JSON.parse(value)
      } catch {
        return
      }
      inspect(parsed)
    } else if (Array.isArray(value)) {
      value.forEach(inspect)
    } else if (value && typeof value === 'object') {
      const {
        diagnostic,
        diagnostics,
        error,
        errorCode,
        error_code,
        errorMessage,
        error_message,
        errorDetail,
        error_detail,
        failureReason,
        failure_reason,
        lastError,
        last_error,
        exception,
        traceback,
        errors,
        warning,
        warnings,
        ...data
      } = value
      const failure =
        error_code ||
        errorCode ||
        error ||
        failure_reason ||
        failureReason ||
        error_message ||
        errorMessage ||
        error_detail ||
        errorDetail ||
        last_error ||
        lastError ||
        exception ||
        traceback
      if (failure) addNotice(failure)
      for (const entry of [
        errors,
        warning,
        warnings,
        diagnostic,
        diagnostics
      ]) {
        if (Array.isArray(entry)) entry.filter(Boolean).forEach(addNotice)
        else if (entry) addNotice(entry)
      }
      const status = String(value.status || '').toLowerCase()
      const detail = value.reason || value.message || value.detail
      if (
        !failure &&
        (value.ok === false ||
          value.success === false ||
          ['error', 'failed', 'failure', 'timed_out'].includes(status) ||
          ((value.skipped === true || status === 'skipped') && detail))
      ) {
        addNotice(detail)
      }
      Object.values(data).forEach(inspect)
    }
  }
  inspect(result)
  if (!notices.size && typeof result === 'string' && result.trim()) {
    addNotice(result)
  }
  return {
    output: notices.size ? null : result,
    notices: [...notices]
  }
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
  if (datasourceTaskKind(task)) {
    const failure = datasourceTaskFailureMessage(task, t)
    if (failure) return failure
  }
  const progress = task?.metadata ?? task
  const code = progress?.progress_message_code
  if (PROGRESS_MESSAGE_CODES.has(code)) {
    return t(`lensAdmin.taskProgress.${code}`)
  }

  const error = task?.error || progress?.error
  if (error) return taskFailureMessage(error, t)
  if (fallback) return fallback

  if (!code && !progress?.progress_step && !progress?.progress_message)
    return ''
  const status = STATUS_KEYS.get(task?.status)
  return status ? t(`common.status.${status}`) : ''
}
