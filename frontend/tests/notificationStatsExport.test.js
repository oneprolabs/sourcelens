import assert from 'node:assert/strict'
import test from 'node:test'
import { notificationStatsCsv } from '../src/admin/pages/Notifications/notificationStatsExport.js'

test('statistics export preserves filters and aggregates while neutralizing spreadsheet formulas', () => {
  const csv = notificationStatsCsv(
    {
      summary: { total: 3, total_sent: 2 },
      by_provider: [{ provider_type: 'email', count: 3 }],
      by_source: [{ source_app: 'lens', source_type: 'run_failed', count: 3 }],
      series: [{ bucket: '00:00', success: 2, failed: 1 }]
    },
    {
      startDate: '2026-11-20',
      endDate: '2026-11-20',
      granularity: 'day',
      timezone: 'Asia/Shanghai',
      userId: '=unsafe'
    }
  )
  assert.match(csv, /"filter","start_date","2026-11-20"/)
  assert.match(csv, /"filter","timezone","Asia\/Shanghai"/)
  assert.match(csv, /"summary","total","","3"/)
  assert.match(csv, /"filter","user_id","'=unsafe"/)
  assert.match(csv, /"source","lens","run_failed","3"/)
  assert.match(csv, /"series","00:00","","","2","1"/)
})

test('statistics export leaves malformed counts and date buckets blank', () => {
  const diagnostic = 'FIXTURE_PROVIDER_TOKEN=fixture-value at /private/provider'
  const csv = notificationStatsCsv(
    {
      summary: { total: '3', total_failed: diagnostic },
      by_provider: [{ provider_type: 'email', count: diagnostic }],
      by_source: [
        { source_app: diagnostic, source_type: diagnostic, count: 2 },
        { source_app: 'task', source_type: 'task_failure', count: diagnostic }
      ],
      series: [null, { bucket: diagnostic, success: 2, failed: diagnostic }]
    },
    { granularity: 'day' }
  )
  assert.ok(!csv.includes(diagnostic))
  assert.match(csv, /"summary","total","","3"/)
  assert.match(csv, /"summary","total_failed","",""/)
  assert.match(csv, /"series","","","","2",""/)
  assert.match(csv, /"source","","","2"/)
  assert.match(csv, /"source","task","task_failure",""/)
})
