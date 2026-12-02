import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import {
  notificationSourceAppLabel,
  notificationSourceId,
  notificationSourceTypeLabel,
  publicNotificationSourceApp
} from '../src/admin/utils/notificationSources.js'

const diagnostic = 'PROVIDER_LOCAL_TOKEN=fixture at /private/provider'

for (const [locale, channelTest] of [
  ['zh-CN', '渠道测试'],
  ['en', 'Channel test'],
  ['es', 'Prueba de canal']
]) {
  test(`notification sources use public labels and safe fallbacks in ${locale}`, async () => {
    const load = async (path) =>
      JSON.parse(await readFile(new URL(path, import.meta.url), 'utf8'))
    const [base, admin] = await Promise.all([
      load(`../src/locales/${locale}.json`),
      load(`../src/admin/locales/${locale}.json`)
    ])
    const t = (path) =>
      path
        .split('.')
        .reduce((value, key) => value?.[key], { ...base, ...admin })
    const unknown = t('common.status.unknown')
    assert.equal(typeof unknown, 'string')
    assert.equal(notificationSourceAppLabel('lens', t), 'SourceLens')
    assert.equal(
      notificationSourceTypeLabel('channel_validate', t),
      channelTest
    )
    assert.equal(
      notificationSourceTypeLabel('run_failed', t),
      admin.alertManagement.unified.events.run_failed
    )
    assert.equal(notificationSourceAppLabel(diagnostic, t), unknown)
    assert.equal(notificationSourceTypeLabel(diagnostic, t), unknown)
    assert.equal(notificationSourceTypeLabel('constructor', t), unknown)
    assert.equal(notificationSourceAppLabel('', t), '–')
    assert.equal(publicNotificationSourceApp(diagnostic), '')
    assert.equal(publicNotificationSourceApp('lens'), 'lens')
  })
}

test('notification history keeps identifiers and does not display legacy diagnostics as identifiers', () => {
  const uuid = '89b1c545-9240-4bab-b969-010fdee6ef23'
  assert.equal(notificationSourceId(uuid), uuid)
  assert.equal(notificationSourceId('42'), '42')
  assert.equal(notificationSourceId(diagnostic), '')
})
