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

const reportPalette = [
  '#2563eb',
  '#0f766e',
  '#475569',
  '#b45309',
  '#7c3aed',
  '#be185d',
  '#4d7c0f',
  '#0369a1',
  '#b91c1c',
  '#4338ca'
]

export function reportTaskColors(tasks) {
  const colors = new Map()
  const used = new Set()
  const ids = tasks.map(({ uuid }) => uuid).sort()
  for (const [index, id] of ids.entries()) {
    const hash = [...id].reduce(
      (value, char) => (Math.imul(value, 31) + char.charCodeAt(0)) >>> 0,
      0
    )
    let color = `hsl(${(index * 137.508) % 360} 65% 38%)`
    for (let offset = 0; offset < reportPalette.length; offset++) {
      const candidate = reportPalette[(hash + offset) % reportPalette.length]
      if (used.has(candidate)) continue
      color = candidate
      break
    }
    colors.set(id, color)
    used.add(color)
  }
  return colors
}
