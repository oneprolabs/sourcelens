import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'

import {
  defaultUsageDateRange,
  formatUsageBucket,
  formatUsageOffset,
  formatUsageTimestamp,
  readUsageBucketFilter,
  usageCalendarDate
} from '../src/admin/utils/llmUsageDates.js'

test('LLM defaults follow the preferred calendar across midnight and New Year', () => {
  const now = new Date('2025-12-31T20:30:00Z')
  assert.equal(usageCalendarDate('Asia/Shanghai', now), '2026-01-01')
  assert.equal(usageCalendarDate('America/New_York', now), '2025-12-31')
  assert.deepEqual(defaultUsageDateRange('Asia/Shanghai', now), {
    startDate: '2025-12-29',
    endDate: '2026-01-01'
  })
})

test('a drilldown retains the original local time zone and bounds its month', () => {
  assert.deepEqual(
    readUsageBucketFilter({
      bucket: '2028-02-01T00:00:00',
      bucket_granularity: 'year',
      timezone: 'America/New_York',
      user_id: '41'
    }),
    {
      bucket: '2028-02-01T00:00:00',
      granularity: 'year',
      timezone: 'America/New_York',
      userId: '41',
      startDate: '2028-02-01',
      endDate: '2028-02-29'
    }
  )
})

test('a drilldown rejects invalid wall time instead of normalizing it', () => {
  const valid = {
    bucket: '2026-11-01T01:00:00',
    bucket_granularity: 'day',
    timezone: 'America/New_York'
  }
  assert.equal(readUsageBucketFilter(valid).startDate, '2026-11-01')
  for (const invalid of [
    { bucket: '2026-02-30T01:00:00' },
    { bucket: '2026-11-01T01:30:00' },
    { bucket: '2026-11-01T01:00:00-05:00' },
    { bucket: [valid.bucket] },
    { timezone: '+08:00' },
    { timezone: 'Not/AZone' },
    { user_id: 'invalid' }
  ]) {
    assert.equal(readUsageBucketFilter({ ...valid, ...invalid }), null)
  }
})

const usageDatesModule = new URL(
  '../src/admin/utils/llmUsageDates.js',
  import.meta.url
)
const timezoneModule = new URL('../src/utils/timezone.js', import.meta.url)

for (const systemTimezone of ['UTC', 'America/New_York', 'America/Nuuk']) {
  test(`preferred dates and times ignore system DST gaps in ${systemTimezone}`, () => {
    const output = execFileSync(
      process.execPath,
      [
        '--input-type=module',
        '--eval',
        `
          import { defaultUsageDateRange, usageCalendarDate } from ${JSON.stringify(usageDatesModule.href)}
          import { formatZonedTimestamp } from ${JSON.stringify(timezoneModule.href)}
          const now = new Date('2026-03-28T23:30:00Z')
          console.log(JSON.stringify({
            range: defaultUsageDateRange('UTC', now),
            shanghai: usageCalendarDate('Asia/Shanghai', now),
            newYorkGap: formatZonedTimestamp('2026-03-08T02:30:00Z', 'UTC'),
            nuukGap: formatZonedTimestamp('2026-03-29T07:30:00+08:00', 'UTC'),
            midnight: formatZonedTimestamp('2026-03-28T16:00:07Z', 'Asia/Shanghai', { includeSeconds: true })
          }))
        `
      ],
      { env: { ...process.env, TZ: systemTimezone }, encoding: 'utf8' }
    )
    assert.deepEqual(JSON.parse(output), {
      range: { startDate: '2026-03-25', endDate: '2026-03-28' },
      shanghai: '2026-03-29',
      newYorkGap: '2026-03-08 02:30',
      nuukGap: '2026-03-28 23:30',
      midnight: '2026-03-29 00:00:07'
    })
  })
}

test('chart labels preserve calendar bucket keys including an unobserved DST hour', () => {
  assert.equal(formatUsageBucket('2026-03-08T02:00:00', 'day', 'en'), '02:00')
  assert.equal(formatUsageBucket('2026-03-08T00:00:00', 'day', 'en'), '00:00')
  assert.equal(formatUsageBucket('2026-01-01', 'month', 'en'), '01/01')
  assert.equal(
    formatUsageBucket('2026-01-01T00:00:00', 'year', 'en'),
    '01/2026'
  )
  assert.equal(
    formatUsageBucket('2026-01-01T00:00:00+00:00', 'day', 'en'),
    '00:00'
  )
})

test('list and drawer timestamps display in the preferred time zone', () => {
  const value = '2026-11-22T16:00:00+00:00'
  assert.match(
    formatUsageTimestamp(value, 'en-US', 'Asia/Shanghai'),
    /11\/23\/2026/
  )
  assert.match(
    formatUsageTimestamp(value, 'en-US', 'America/New_York'),
    /11\/22\/2026/
  )
})

test('the offset disambiguates repeated wall time across the supported locales', () => {
  const zone = 'America/New_York'
  const early = '2026-11-01T05:30:00+00:00'
  const late = '2026-11-01T06:30:00+00:00'
  for (const locale of ['zh-CN', 'en', 'es']) {
    assert.equal(
      formatUsageTimestamp(early, locale, zone),
      formatUsageTimestamp(late, locale, zone)
    )
    assert.match(formatUsageOffset(early, locale, zone), /-4$/)
    assert.match(formatUsageOffset(late, locale, zone), /-5$/)
    assert.equal(formatUsageOffset(null, locale, zone), '')
  }
})
