export function parseStatisticsCount(value) {
  const count =
    typeof value === 'string' && /^[0-9]+$/.test(value.trim())
      ? Number(value)
      : value
  return Number.isSafeInteger(count) && count >= 0 ? count : null
}

export function hasStatisticsData(total) {
  return (parseStatisticsCount(total) ?? 0) > 0
}

export function statisticsRows(value) {
  return Array.isArray(value)
    ? value.filter(
        (row) => row && typeof row === 'object' && !Array.isArray(row)
      )
    : []
}

const STATISTICS_BUCKET_PATTERNS = new Map([
  ['day', /^(?:[01][0-9]|2[0-3]):00$/],
  ['month', /^[0-9]{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])$/],
  ['year', /^[0-9]{4}-(?:0[1-9]|1[0-2])$/]
])

export function parseStatisticsBucket(value, granularity) {
  return typeof value === 'string' &&
    STATISTICS_BUCKET_PATTERNS.get(granularity)?.test(value)
    ? value
    : null
}
