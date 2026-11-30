export function parseStatisticsCount(value) {
  const count =
    typeof value === 'string' && /^[0-9]+$/.test(value.trim())
      ? Number(value)
      : value
  return Number.isSafeInteger(count) && count >= 0 ? count : null
}

export function hasStatisticsData(total) {
  const value = Number(total)
  return Number.isFinite(value) && value > 0
}
