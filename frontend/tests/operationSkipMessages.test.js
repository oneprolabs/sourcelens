import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { operationSkipMessage } from '../src/utils/operationSkipMessages.js'

test('bulk operation notices translate known reasons and hide unknown diagnostics', () => {
  const failure = 'PRIVATE_MCP_TOKEN=fixture-secret at /private/provider/config'
  const cases = [
    ['lensAdmin.enablement', 'configuration'],
    ['lensAdmin.deletion', 'active_work'],
    ['management.memberDelete.reasons', 'self'],
    ['management.apiKeyBulk', 'revoked']
  ]
  const fallbackLabels = new Set()
  for (const locale of ['zh-CN', 'en', 'es']) {
    const load = (directory) =>
      JSON.parse(
        readFileSync(
          new URL(`../src/${directory}/locales/${locale}.json`, import.meta.url)
        )
      )
    const local = load('.')
    const admin = load('admin')
    const t = (key) => {
      const path = key.split('.')
      const lookup = (messages) =>
        path.reduce((value, part) => value?.[part], messages)
      const label = lookup(admin) ?? lookup(local)
      assert.equal(typeof label, 'string', `Missing ${locale}: ${key}`)
      return label
    }
    const fallback = t('common.operationSkipped')
    fallbackLabels.add(fallback)
    for (const [scope, known] of cases) {
      assert.equal(
        operationSkipMessage(known, scope, t),
        t(`${scope}.${known}`)
      )
      for (const value of [
        failure,
        'result',
        'toString',
        null,
        { code: known }
      ]) {
        assert.equal(operationSkipMessage(value, scope, t), fallback)
      }
    }
  }
  assert.equal(fallbackLabels.size, 3)
})
