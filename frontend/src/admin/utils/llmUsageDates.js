import { calendarDateInTimeZone } from '../../utils/timezone.js'

export function usageCalendarDate(timeZone, now = new Date()) {
  return calendarDateInTimeZone(now, timeZone)
}

export function defaultUsageDateRange(timeZone, now = new Date()) {
  const endDate = usageCalendarDate(timeZone, now)
  const start = new Date(`${endDate}T00:00:00Z`)
  start.setUTCDate(start.getUTCDate() - 3)
  return { startDate: start.toISOString().slice(0, 10), endDate }
}

export function formatUsageTimestamp(value, locale, timeZone) {
  return value ? new Date(value).toLocaleString(locale, { timeZone }) : '-'
}

export function formatUsageBucket(bucket, granularity, locale) {
  if (!bucket) return ''

  // Local bucket keys are calendar labels, including hours with no matching instant.
  const date = new Date(
    bucket.includes('T') && !/(?:Z|[+-]\d{2}:\d{2})$/.test(bucket)
      ? `${bucket}Z`
      : bucket
  )
  if (Number.isNaN(date.getTime())) return bucket

  const timeZone = 'UTC'
  if (granularity === 'day') {
    return date.toLocaleTimeString(locale, {
      timeZone,
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23'
    })
  }
  if (granularity === 'month') {
    return date.toLocaleDateString(locale, {
      timeZone,
      month: '2-digit',
      day: '2-digit'
    })
  }
  if (granularity === 'year') {
    return date.toLocaleDateString(locale, {
      timeZone,
      year: 'numeric',
      month: '2-digit'
    })
  }
  return bucket
}
