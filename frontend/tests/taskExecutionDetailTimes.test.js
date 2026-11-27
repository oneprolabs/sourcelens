import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import test from 'node:test'

const component = new URL(
  '../src/components/task-management/TaskExecutionDetailPanel.vue',
  import.meta.url
)
const timezoneModule = new URL('../src/utils/timezone.js', import.meta.url)

test('task detail renders the same instant using the current user preference', () => {
  const result = execFileSync(
    process.execPath,
    [
      '--input-type=module',
      '--eval',
      `
        import { readFileSync } from 'node:fs'
        import vm from 'node:vm'
        import { formatZonedTimestamp } from ${JSON.stringify(timezoneModule.href)}
        const source = readFileSync(new URL(${JSON.stringify(component.href)}), 'utf8')
        const preferencesStore = { currentTimezone: 'UTC' }
        const context = { formatZonedTimestamp, preferencesStore }
        const formatter = source.slice(
          source.indexOf('const formatDate = '),
          source.indexOf('const handleClose = ')
        )
        const display = vm.runInNewContext(formatter + '\\nformatDate', context)
        const instant = '2026-11-22T16:05:06Z'
        const utc = display(instant)
        preferencesStore.currentTimezone = 'America/New_York'
        console.log(JSON.stringify([utc, display(instant), display(null), display('unknown')]))
      `
    ],
    {
      env: { ...process.env, TZ: 'Asia/Shanghai' },
      encoding: 'utf8'
    }
  )
  assert.deepEqual(JSON.parse(result), [
    '2026-11-22 16:05:06',
    '2026-11-22 11:05:06',
    '-',
    'unknown'
  ])
})
