import { runFailureMessage } from '../../../utils/runFailureMessages.js'

const runningEvents = new Set(['token_exceeded', 'rounds_exceeded', 'run_slow'])
const runEventOrder = [
  'run_failed',
  'run_timeout',
  'token_exceeded',
  'rounds_exceeded',
  'run_slow'
]

const alertEventTypes = new Set([
  ...runEventOrder,
  'run_partial',
  'run_token_limit',
  'run_round_limit',
  'sync_failed',
  'sync_partial',
  'sync_timeout',
  'processing_failed',
  'processing_partial',
  'processing_timeout',
  'message_published'
])

const alertStatuses = new Set([
  'diagnosing',
  'pending',
  'sending',
  'sent',
  'partial',
  'failed',
  'skipped',
  'suppressed',
  'dispatched'
])

const alertDiagnosisStatuses = new Set([
  'pending',
  'running',
  'completed',
  'failed',
  'timed_out'
])

const alertSubjects = new Set(['run', 'sync', 'processing', 'message'])
const alertEvaluationModes = new Set(['terminal', 'running'])
const alertDiagnosisModes = new Set([
  'direct',
  'diagnose_first',
  'notify_then_diagnose'
])
const notificationLanguages = new Map([
  ['zh-CN', '简体中文'],
  ['en-US', 'English'],
  ['es', 'Español']
])

export function normalizeAlertSubject(subject) {
  return alertSubjects.has(subject) ? subject : ''
}

export function alertSubjectLabel(subject, t) {
  return normalizeAlertSubject(subject)
    ? t(`alertManagement.unified.subjects.${subject}`)
    : t('common.status.unknown')
}

export function alertEvaluationModeLabel(mode, t) {
  const key = mode || 'terminal'
  return alertEvaluationModes.has(key)
    ? t(`alertManagement.unified.${key}`)
    : t('common.status.unknown')
}

export function alertDiagnosisModeLabel(mode, t) {
  const key = mode || 'direct'
  return alertDiagnosisModes.has(key)
    ? t(`alertManagement.diagnosis.modes.${key}`)
    : t('common.status.unknown')
}

export function alertNotificationLanguageLabel(language, t) {
  return notificationLanguages.get(language) || t('common.status.unknown')
}

export function alertMetricValue(value) {
  if (typeof value !== 'number' && !(typeof value === 'string' && value.trim()))
    return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

export function publicAlertStatus(status) {
  return alertStatuses.has(status) ? status : 'unknown'
}

export function alertStatusLabel(status, t, compact = false) {
  const key = publicAlertStatus(status)
  if (key === 'unknown') return t('alertManagement.unified.statuses.unknown')
  const group = compact ? 'events.compactStatuses' : 'unified.statuses'
  return t(`alertManagement.${group}.${key}`)
}

export function alertDiagnosisStatusLabel(status, t) {
  const key = alertDiagnosisStatuses.has(status) ? status : 'unknown'
  return t(`alertManagement.diagnosis.statuses.${key}`)
}

export function alertDiagnosisResult(diagnosis) {
  return diagnosis?.status === 'completed' ? diagnosis.result : null
}

export function alertEventTypeLabel(
  code,
  t,
  fallbackKey = 'alertManagement.events.eventType'
) {
  if (isKnownAlertEventType(code))
    return t(`alertManagement.unified.events.${code}`)
  return fallbackKey ? t(fallbackKey) : ''
}

export function isKnownAlertEventType(code) {
  return alertEventTypes.has(code)
}

export function alertEventTitle(event, t) {
  const detail = event.detail || {}
  const normalize = (value) =>
    typeof value === 'string' ? value.replace(/\s+/g, ' ').trim() : ''
  const title = normalize(
    event.subject === 'run'
      ? detail.question
      : event.subject === 'message'
        ? detail.title
        : ''
  )
  if (title) return title
  const eventLabel = alertEventTypeLabel(event.event_type, t)
  const resource = normalize(
    detail.assistant_name ||
      detail.datasource_name ||
      detail.topic ||
      event.rule_name
  )
  return resource ? `${resource} · ${eventLabel}` : eventLabel
}

export function alertEventSource(event, t) {
  const detail = event.detail || {}
  return (
    detail.user_display_name ||
    detail.username ||
    detail.publisher_name ||
    t(
      ['sync', 'processing'].includes(event.subject)
        ? 'alertManagement.events.systemSource'
        : 'alertManagement.events.unknownUser'
    )
  )
}

export function eventsForSubject(catalog, subject, mode) {
  const events = (catalog[subject] || []).filter(
    (event) => mode !== 'running' || runningEvents.has(event)
  )
  if (subject !== 'run') return events
  return events.sort((a, b) => {
    const position = (event) => {
      const index = runEventOrder.indexOf(event)
      return index < 0 ? runEventOrder.length : index
    }
    return position(a) - position(b)
  })
}

export function defaultEventsForSubject(subject, events) {
  return events.filter((event) =>
    subject === 'message'
      ? event === 'message_published'
      : /_(failed|partial|timeout)$/.test(event)
  )
}

export function createAlertDestination(locale = 'en-US') {
  return {
    name: '',
    enabled: true,
    language: locale.startsWith('zh')
      ? 'zh-CN'
      : locale.startsWith('es')
        ? 'es'
        : 'en-US',
    channel_uuid: '',
    email_recipients: '',
    users: [],
    groups: []
  }
}

export function toggleAlertChannel(rows, channelUuid, locale, cached = []) {
  if (rows.some((row) => row.channel_uuid === channelUuid)) {
    return rows.filter((row) => row.channel_uuid !== channelUuid)
  }
  if (cached.length) {
    const restored = [...rows]
    for (const { index, row } of cached)
      restored.splice(Math.min(index, restored.length), 0, row)
    return restored
  }
  const blank = rows.findIndex((row) => !row.channel_uuid)
  if (blank !== -1) {
    return rows.map((row, index) =>
      index === blank ? { ...row, channel_uuid: channelUuid } : row
    )
  }
  return [
    ...rows,
    { ...createAlertDestination(locale), channel_uuid: channelUuid }
  ]
}

export function createAlertRuleForm(value, locale = 'en-US') {
  const existing = JSON.parse(JSON.stringify(value || {}))
  return {
    name: '',
    subject: 'run',
    topic: '',
    events: ['run_failed', 'run_partial', 'run_timeout'],
    enabled: true,
    evaluation_mode: 'terminal',
    diagnosis_mode: 'direct',
    diagnosis_timeout_seconds: 60,
    diagnosis_max_tokens: 2048,
    assistants: [],
    datasources: [],
    lensnodes: [],
    cooldown_seconds: 0,
    personal_subscription_enabled: false,
    personal_channel_uuid: '',
    ...existing,
    subscriptions: (
      existing.subscriptions || (value ? [] : [createAlertDestination(locale)])
    ).map((item) => ({
      ...item,
      email_recipients: Array.isArray(item.email_recipients)
        ? item.email_recipients.join('\n')
        : item.email_recipients || ''
    }))
  }
}

export function alertRulePayload(form) {
  const events = [...form.events]
  const diagnosisAvailable =
    form.subject !== 'message' && form.evaluation_mode !== 'running'
  const diagnosisValue = (value, fallback, minimum, maximum) => {
    const amount = Number(value ?? fallback)
    return !diagnosisAvailable &&
      (!Number.isInteger(amount) || amount < minimum || amount > maximum)
      ? fallback
      : amount
  }
  const cooldown = Number(form.cooldown_seconds || 0)
  return {
    name: (form.name || '').trim(),
    subject: form.subject,
    topic: form.subject === 'message' ? (form.topic || '').trim() : '',
    enabled: form.enabled ?? true,
    events,
    evaluation_mode: form.evaluation_mode || 'terminal',
    diagnosis_mode:
      form.subject === 'message' || form.evaluation_mode === 'running'
        ? 'direct'
        : form.diagnosis_mode || 'direct',
    diagnosis_timeout_seconds: diagnosisValue(
      form.diagnosis_timeout_seconds,
      60,
      5,
      300
    ),
    diagnosis_max_tokens: diagnosisValue(
      form.diagnosis_max_tokens,
      2048,
      256,
      8192
    ),
    token_threshold: events.includes('token_exceeded')
      ? Number(form.token_threshold)
      : null,
    rounds_threshold: events.includes('rounds_exceeded')
      ? Number(form.rounds_threshold)
      : null,
    duration_threshold: events.includes('run_slow')
      ? Number(form.duration_threshold)
      : null,
    cooldown_seconds:
      !['sync', 'processing'].includes(form.subject) &&
      (!Number.isInteger(cooldown) || cooldown < 0)
        ? 0
        : cooldown,
    assistants: form.subject === 'run' ? form.assistants || [] : [],
    datasources: ['sync', 'processing'].includes(form.subject)
      ? form.datasources || []
      : [],
    lensnodes: form.subject === 'message' ? [] : form.lensnodes || [],
    personal_subscription_enabled:
      ['run', 'message'].includes(form.subject) &&
      !!form.personal_subscription_enabled,
    personal_channel_uuid: form.personal_channel_uuid || null,
    channel_uuid: null,
    email_recipients: [],
    subscriptions: (form.subscriptions || [])
      .filter((item) => item.uuid || item.channel_uuid)
      .map((item) => ({
        ...(item.uuid ? { uuid: item.uuid } : {}),
        name: item.name || '',
        language: item.language || 'en-US',
        enabled: item.enabled ?? true,
        channel_uuid: item.channel_uuid || null,
        email_recipients: [
          ...new Set(
            (Array.isArray(item.email_recipients)
              ? item.email_recipients
              : (item.email_recipients || '').split(/[\n,]/)
            )
              .map((value) => value.trim())
              .filter(Boolean)
          )
        ],
        users: item.users || [],
        groups: item.groups || []
      }))
  }
}

const alertRequestStatusKeys = {
  400: 'errors.validationError',
  401: 'errors.unauthorized',
  403: 'errors.forbidden',
  404: 'errors.notFound'
}

export function alertApiError(
  error,
  t,
  fallback = 'alertManagement.loadFailed'
) {
  return t(alertRequestStatusKeys[error?.response?.status] || fallback)
}

export function alertPublicationError(error, t) {
  return error?.response?.status === 409
    ? t('alertManagement.messages.publishConflict')
    : alertApiError(error, t, 'alertManagement.messages.publishFailed')
}

export function alertEventErrorMessage(error, t) {
  return runFailureMessage(
    error,
    t,
    t('alertManagement.events.errorUnavailable')
  )
}

export function alertDeliveryErrorMessage(delivery, t) {
  return t(
    delivery.status === 'suppressed' && delivery.destination?.deduplicated_by
      ? 'alertManagement.events.deliverySkippedDuplicate'
      : 'alertManagement.events.deliveryError'
  )
}

export function setAlertSelection(selected, values, checked) {
  const next = new Set(selected)
  for (const value of values) {
    if (checked) next.add(value)
    else next.delete(value)
  }
  return [...next]
}
