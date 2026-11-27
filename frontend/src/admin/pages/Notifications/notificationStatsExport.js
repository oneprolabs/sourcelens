function cell(value) {
  let text = String(value ?? '')
  if (/^[\s]*[=+\-@\t\r]/.test(text)) text = `'${text}`
  return `"${text.replaceAll('"', '""')}"`
}

export function notificationStatsCsv(data, filters) {
  const rows = [
    ['section', 'name', 'type', 'count', 'success', 'failed'],
    ['filter', 'start_date', filters.startDate],
    ['filter', 'end_date', filters.endDate],
    ['filter', 'granularity', filters.granularity],
    ['filter', 'timezone', filters.timezone],
    ['filter', 'user_id', filters.userId],
    ...Object.entries(data.summary || {}).map(([key, value]) => [
      'summary',
      key,
      '',
      value
    ]),
    ...(data.by_provider || []).map((row) => [
      'channel',
      row.provider_type,
      '',
      row.count
    ]),
    ...(data.by_source || []).map((row) => [
      'source',
      row.source_app,
      row.source_type,
      row.count
    ]),
    ...(data.series || []).map((row) => [
      'series',
      row.bucket,
      '',
      row.count,
      row.success,
      row.failed
    ])
  ]
  return '\ufeff' + rows.map((row) => row.map(cell).join(',')).join('\r\n')
}
