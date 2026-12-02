import {
  alertEventTypeLabel,
  isKnownAlertEventType
} from '../pages/Alerts/alertOptions.js'

const appKeys = new Map([
  ['lens', 'lens'],
  ['task', 'task'],
  ['validation', 'validation']
])

const typeKeys = new Map([
  ['alert', 'alert'],
  ['channel_validate', 'validation'],
  ['run', 'run'],
  ['task_failure', 'taskFailure']
])

export function publicNotificationSourceApp(app) {
  return appKeys.has(app) ? app : ''
}

export function publicNotificationSourceType(type) {
  return typeKeys.has(type) || isKnownAlertEventType(type) ? type : ''
}

export function notificationSourceAppLabel(app, t) {
  const key = appKeys.get(app)
  return key
    ? t(`notificationManagement.sources.${key}`)
    : app
      ? t('common.status.unknown')
      : '–'
}

export function notificationSourceTypeLabel(type, t) {
  if (!type) return '–'
  const key = typeKeys.get(type)
  return key
    ? t(`notificationManagement.sources.${key}`)
    : alertEventTypeLabel(type, t, 'common.status.unknown')
}

export function notificationSourceId(id) {
  return typeof id === 'string' &&
    /^(?:\d+|[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12})$/i.test(id)
    ? id
    : ''
}
