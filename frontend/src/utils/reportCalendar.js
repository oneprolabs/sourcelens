const isoDate = (date) => date.toISOString().slice(0, 10)

export function dateInZone(instant, timeZone) {
  const values = Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit'
    })
      .formatToParts(new Date(instant))
      .map(({ type, value }) => [type, value])
  )
  return `${values.year}-${values.month}-${values.day}`
}

export function shiftMonth(month, delta) {
  const first = new Date(`${month}-01T00:00:00Z`)
  first.setUTCMonth(first.getUTCMonth() + delta)
  return isoDate(first).slice(0, 7)
}

export function calendarDays(month) {
  if (!month) return []
  const first = new Date(`${month}-01T00:00:00Z`)
  const next = shiftMonth(month, 1)
  first.setUTCDate(first.getUTCDate() - ((first.getUTCDay() + 6) % 7))
  const days = []
  do {
    const date = isoDate(first)
    days.push({
      date,
      day: first.getUTCDate(),
      inMonth: date.startsWith(month)
    })
    first.setUTCDate(first.getUTCDate() + 1)
  } while (isoDate(first) < `${next}-01` || days.length % 7)
  return days
}

export function reportColor(id) {
  const palette = [
    '#3264ad',
    '#147a69',
    '#8e5489',
    '#a75526',
    '#6059ab',
    '#426d38',
    '#956719',
    '#28788b'
  ]
  const hash = [...id].reduce(
    (value, char) => (Math.imul(value, 31) + char.charCodeAt(0)) >>> 0,
    0
  )
  return palette[hash % palette.length]
}
