export function dateTimeLabel(value, locale) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? String(value)
    : date.toLocaleString(locale)
}

export function apiKeyExpiryLabel(row, t, now = Date.now()) {
  if (!row.expires_at) return t('management.apiKeyNever')
  const timestamp = new Date(row.expires_at).getTime()
  if (Number.isNaN(timestamp)) return String(row.expires_at)
  const difference = timestamp - now
  if (Math.abs(difference) < 86400000) {
    return t(
      difference > 0
        ? 'management.platformApiKeyExpiresSoon'
        : 'management.platformApiKeyExpiredRecently'
    )
  }
  const days =
    difference > 0
      ? Math.ceil(difference / 86400000)
      : Math.floor(-difference / 86400000)
  return t(
    difference > 0
      ? 'management.platformApiKeyExpiresIn'
      : 'management.platformApiKeyExpiredAgo',
    days
  )
}

export function apiKeyLastUsedLabel(value, t, now = Date.now(), locale) {
  if (!value) return t('management.memberNever')
  const date = new Date(value)
  const elapsed = now - date.getTime()
  if (Number.isNaN(elapsed)) return String(value)
  if (elapsed < 0) return dateTimeLabel(value, locale)
  const minutes = Math.floor(elapsed / 60000)
  if (minutes < 1) return t('time.justNow')
  if (minutes < 60) return t('time.minutesAgo', { count: minutes })
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return t('time.hoursAgo', { count: hours })
  const days = Math.floor(hours / 24)
  if (days < 7) return t('time.daysAgo', { count: days })
  return date.toLocaleDateString(locale)
}
