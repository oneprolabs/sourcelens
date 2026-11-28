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

export function formatUsageOffset(value, locale, timeZone) {
  if (!value) return ''
  return (
    new Intl.DateTimeFormat(locale, { timeZone, timeZoneName: 'shortOffset' })
      .formatToParts(new Date(value))
      .find((part) => part.type === 'timeZoneName')?.value || ''
  )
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

export function readUsageBucketFilter(query) {
  const { bucket, bucket_granularity: granularity, timezone, user_id } = query
  if (
    typeof bucket !== 'string' ||
    typeof granularity !== 'string' ||
    typeof timezone !== 'string' ||
    !/^[A-Za-z_][\w+\-/]*$/.test(timezone) ||
    (user_id !== undefined &&
      (typeof user_id !== 'string' || !/^[1-9]\d*$/.test(user_id)))
  ) {
    return null
  }
  try {
    new Intl.DateTimeFormat('en', { timeZone: timezone })
  } catch {
    return null
  }

  const pattern = {
    day: /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):00:00$/,
    month: /^\d{4}-\d{2}-\d{2}$/,
    year: /^\d{4}-\d{2}-01T00:00:00$/
  }
  if (
    !Object.hasOwn(pattern, granularity) ||
    !pattern[granularity].test(bucket)
  )
    return null

  const startDate = bucket.slice(0, 10)
  const day = new Date(`${startDate}T00:00:00Z`)
  if (
    startDate.startsWith('0000') ||
    Number.isNaN(day.getTime()) ||
    day.toISOString().slice(0, 10) !== startDate
  ) {
    return null
  }
  if (granularity === 'year') day.setUTCMonth(day.getUTCMonth() + 1, 0)
  return {
    bucket,
    granularity,
    timezone,
    userId: user_id || '',
    startDate,
    endDate: day.toISOString().slice(0, 10)
  }
}
