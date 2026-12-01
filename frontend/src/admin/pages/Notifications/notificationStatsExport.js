import {
  parseStatisticsBucket,
  parseStatisticsCount,
  statisticsRows
} from '../../utils/statisticsState.js'
import {
  publicNotificationSourceApp,
  publicNotificationSourceType
} from '../../utils/notificationSources.js'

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
      parseStatisticsCount(value)
    ]),
    ...statisticsRows(data.by_provider).map((row) => [
      'channel',
      row.provider_type,
      '',
      parseStatisticsCount(row.count)
    ]),
    ...statisticsRows(data.by_source).map((row) => [
      'source',
      publicNotificationSourceApp(row.source_app),
      publicNotificationSourceType(row.source_type),
      parseStatisticsCount(row.count)
    ]),
    ...statisticsRows(data.series).map((row) => [
      'series',
      parseStatisticsBucket(row.bucket, filters.granularity),
      '',
      parseStatisticsCount(row.count),
      parseStatisticsCount(row.success),
      parseStatisticsCount(row.failed)
    ])
  ]
  return '\ufeff' + rows.map((row) => row.map(cell).join(',')).join('\r\n')
}
