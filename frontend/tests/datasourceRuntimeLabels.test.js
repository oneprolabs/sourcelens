import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import * as labels from '../src/pages/lens/datasourceHelpers.js'

const diagnostic = 'PRIVATE_NODE_TOKEN=fixture-value /srv/private/config'

for (const locale of ['zh-CN', 'en', 'es']) {
  const messages = (path) =>
    JSON.parse(readFileSync(new URL(`${path}/${locale}.json`, import.meta.url)))
  const catalog = {
    ...messages('../src/locales'),
    ...messages('../src/admin/locales')
  }
  const t = (key) => {
    const label = key.split('.').reduce((value, part) => value?.[part], catalog)
    assert.equal(typeof label, 'string', `${locale}: missing ${key}`)
    return label
  }

  test(`${locale}: datasource operation and progress never echo diagnostic text`, () => {
    const { datasourceOperationLabel, datasourceOperationProgress } = labels
    assert.equal(
      datasourceOperationLabel('upload', t),
      t('lensAdmin.datasourceDetail.details.taskTypeUpload')
    )
    assert.equal(
      datasourceOperationLabel(diagnostic, t),
      t('lensAdmin.detail.datasourceOperation')
    )
    assert.equal(
      datasourceOperationProgress({ phase: 'receiving' }, t),
      t('lensAdmin.detail.datasourceReceiving')
    )
    assert.equal(
      datasourceOperationProgress({ phase: diagnostic }, t),
      t('lensAdmin.detail.notReported')
    )
    assert.equal(
      datasourceOperationProgress(
        {
          phase: diagnostic,
          last_progress: { progress_percent: 26.5 }
        },
        t
      ),
      '27%'
    )
    assert.equal(
      datasourceOperationProgress(
        {
          last_progress: { progress_current: 1, progress_total: 5 }
        },
        t
      ),
      '1/5'
    )
  })

  test(`${locale}: datasource history localizes task triggers and hides unrecognized values`, () => {
    const { datasourceTaskTriggerLabel } = labels
    assert.equal(
      datasourceTaskTriggerLabel(diagnostic, t),
      t('common.status.unknown')
    )
    assert.equal(
      datasourceTaskTriggerLabel('periodic', t),
      t('lensAdmin.datasourceDetail.details.triggerScheduled')
    )
    assert.equal(
      datasourceTaskTriggerLabel(undefined, t),
      t('lensAdmin.datasourceDetail.details.triggerSystem')
    )
    assert.equal(
      datasourceTaskTriggerLabel('initial', t),
      t('lensAdmin.datasourceDetail.details.triggerSystem')
    )
    assert.equal(
      datasourceTaskTriggerLabel('retry', t),
      t('lensAdmin.datasourceDetail.details.triggerRetry')
    )
  })
}
