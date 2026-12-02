import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import {
  dataSourceTaskOutcome,
  dataSourceTaskSummary
} from '../src/pages/lens/datasourceTimeline.js'
const t = (key, args) =>
  args ? `${key.split('.').at(-1)}:${args.count}` : key.split('.').at(-1)

test('task outcomes distinguish partial conversion, retry and cancellation from success', () => {
  for (const [status, expected] of Object.entries({
    SUCCESS: 'completed',
    FAILURE: 'failed',
    STARTED: 'running',
    PENDING: 'pending',
    RETRY: 'retrying',
    REVOKED: 'cancelled',
    CANCELLING: 'cancelling'
  })) {
    assert.equal(dataSourceTaskOutcome({ status }), expected)
  }
  assert.equal(
    dataSourceTaskOutcome({
      status: 'SUCCESS',
      metadata: { sync_summary: { partial_success: true } }
    }),
    'partial'
  )
  assert.equal(
    dataSourceTaskOutcome({
      status: 'SUCCESS',
      metadata: { conversion_summary: { failed: 1 } }
    }),
    'partial'
  )
})

test('timeline shows supplied metrics including zero and never fabricates missing counters', () => {
  assert.equal(
    dataSourceTaskSummary(
      { metadata: { sync_summary: { changed: 12, deleted: 0, failed: 2 } } },
      t
    ),
    'changed:12 · deleted:0 · failedCount:2'
  )
  assert.equal(dataSourceTaskSummary({}, t), '')
  assert.equal(
    dataSourceTaskSummary(
      {
        metadata: {
          sync_summary: { changed: 'bad', skipped: -1 },
          progress_message: 'Waiting'
        }
      },
      t
    ),
    ''
  )
  assert.equal(
    dataSourceTaskSummary(
      { error: 'SOURCE_ACCESS_DENIED', metadata: { progress_message: 'Done' } },
      t
    ),
    'datasourceSyncFailed'
  )
  assert.equal(
    dataSourceTaskSummary(
      {
        module: 'lens_datasource_conversion',
        metadata: {
          conversion_summary: { converted: 5, skipped: 3, failed: 0 }
        }
      },
      t
    ),
    'converted:5 · skipped:3 · failedCount:0'
  )
})

test('history localizes known and unknown failures without revealing stored diagnostics', () => {
  const secret = 'PRIVATE_MCP_TOKEN=example-value /private/provider/config'
  for (const locale of ['zh-CN', 'en', 'es']) {
    const load = (path) =>
      JSON.parse(
        readFileSync(new URL(`../src/${path}/${locale}.json`, import.meta.url))
      )
    const common = load('locales')
    const admin = load('admin/locales')
    const t = (key, params = {}) => {
      const read = (catalog) =>
        key.split('.').reduce((value, part) => value?.[part], catalog)
      const message = read(admin) ?? read(common)
      assert.equal(typeof message, 'string', `Missing ${locale}: ${key}`)
      return message.replace(/\{(\w+)\}/g, (_, name) => params[name])
    }
    const cases = [
      [
        {
          status: 'FAILURE',
          module: 'lens_datasource_upload',
          error: `DATASOURCE_DISABLED: ${secret}`
        },
        [t('lensAdmin.messages.uploadPaused')]
      ],
      [
        {
          status: 'FAILURE',
          module: 'lens_datasource_conversion',
          metadata: {
            error: { code: 'VENDOR_UNKNOWN', message: secret },
            conversion_summary: { converted: 2, failed: 1 }
          }
        },
        [
          t('lensAdmin.datasourceDetail.timeline.failedCount', { count: 1 }),
          t('lensAdmin.datasourceDetail.timeline.converted', { count: 2 }),
          t('lensNodeErrors.datasourceConversionFailed')
        ]
      ],
      [
        {
          status: 'FAILURE',
          metadata: {
            progress_message: `LENS_SOURCE_CREDENTIAL_INVALID: ${secret}`
          }
        },
        [t('lensNodeErrors.datasourceCredentialInvalid')]
      ],
      [
        {
          status: 'SUCCESS',
          metadata: {
            sync_summary: {
              changed: 6,
              deleted: 0,
              warnings: [
                { code: 'MCP_ENVIRONMENT_REQUIRED', message: secret },
                secret
              ]
            }
          }
        },
        [
          t('lensAdmin.datasourceDetail.timeline.changed', { count: 6 }),
          t('lensAdmin.datasourceDetail.timeline.deleted', { count: 0 }),
          t('lensNodeErrors.mcpEnvironmentRequired'),
          t('taskManagement.list.syncNotices.unknown')
        ]
      ],
      [
        {
          status: 'STARTED',
          metadata: {
            progress_message_code: 'VENDOR_UNKNOWN',
            progress_message: secret
          }
        },
        [t('common.status.processing')]
      ],
      [
        {
          status: 'SUCCESS',
          metadata: {
            progress_message_code: 'datasource_upload_duplicate',
            progress_message: secret
          }
        },
        [t('lensAdmin.taskProgress.datasource_upload_duplicate')]
      ]
    ]
    for (const [task, messages] of cases) {
      const text = dataSourceTaskSummary(task, t)
      for (const message of messages) assert.ok(text.includes(message), text)
      assert.doesNotMatch(
        text,
        /PRIVATE_MCP_TOKEN|fixture-value|\/private|VENDOR_UNKNOWN|DATASOURCE_DISABLED/
      )
    }
  }
})
