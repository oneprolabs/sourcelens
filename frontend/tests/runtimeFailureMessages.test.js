import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  runFailureMessage,
  runRequestFailureMessage
} from '../src/utils/runFailureMessages.js'
import {
  evaluationFailureMessage,
  evaluationImportErrorMessage,
  evaluationRequestFailureMessage
} from '../src/admin/pages/lens/evaluationFailureMessages.js'

const internal = 'PRIVATE_MCP_TOKEN=fixture-value at /private/config/provider'
const locales = ['zh-CN', 'en', 'es']
const translate = (locale) => {
  const messages = JSON.parse(
    readFileSync(new URL(`../src/locales/${locale}.json`, import.meta.url))
  )
  return (key, params = {}) => {
    const template = key
      .split('.')
      .reduce((value, part) => value?.[part], messages)
    assert.equal(typeof template, 'string', `Missing ${locale}: ${key}`)
    return template.replace(/\{(\w+)\}/g, (_, name) => params[name])
  }
}

function requestError(payload) {
  return Object.assign(new Error(internal), { response: { data: payload } })
}

test('run failures localize known errors and never echo diagnostic suffixes', () => {
  const messages = locales.map((locale) => {
    const t = translate(locale)
    const fallback = t('lens.chat.errorRunFailed')
    const environment = runRequestFailureMessage(
      requestError({
        data: {
          detail: { code: 'MCP_ENVIRONMENT_REQUIRED', message: internal }
        }
      }),
      t
    )
    assert.equal(environment, t('lensNodeErrors.mcpEnvironmentRequired'))
    assert.equal(
      runFailureMessage(`Missing MCP environment variable: ${internal}`, t),
      environment
    )
    assert.equal(
      runFailureMessage(`DATASOURCE_UNAVAILABLE:${internal}`, t),
      t('lensNodeErrors.datasourceUploadRequired')
    )
    assert.equal(
      runFailureMessage(`MODEL_RATE_LIMITED: ${internal}`, t),
      t('lens.chat.errorModelRateLimited')
    )
    assert.equal(
      runFailureMessage(`Unknown provider error: ${internal}`, t),
      fallback
    )
    assert.equal(
      runRequestFailureMessage(requestError({ detail: internal }), t),
      fallback
    )
    return environment
  })
  assert.equal(new Set(messages).size, locales.length)
})

test('evaluation errors preserve recoverable causes without disclosing provider output', () => {
  const messages = locales.map((locale) => {
    const t = translate(locale)
    const missingNode = evaluationRequestFailureMessage(
      requestError({
        data: { detail: 'LENSNODE_EVALUATION_NODE_UNAVAILABLE' }
      }),
      t
    )
    assert.equal(missingNode, t('evaluation.errors.nodeUnavailable'))
    assert.equal(
      evaluationFailureMessage(`EVALUATION_DISPATCH_FAILED: ${internal}`, t),
      t('evaluation.errors.dispatchFailed')
    )
    assert.equal(
      evaluationFailureMessage(`SKILL_ENVIRONMENT_REQUIRED:${internal}`, t),
      t('lensNodeErrors.skillEnvironmentRequired')
    )
    assert.equal(
      evaluationRequestFailureMessage(requestError({ detail: internal }), t),
      t('evaluation.errors.requestFailed')
    )
    return missingNode
  })
  assert.equal(new Set(messages).size, locales.length)
})

test('evaluation import keeps actionable row errors without showing parser exceptions', () => {
  for (const locale of locales) {
    const t = translate(locale)
    assert.equal(
      evaluationImportErrorMessage(`invalid JSON (${internal})`, t),
      t('evaluation.errors.importInvalidJson')
    )
    assert.equal(
      evaluationImportErrorMessage('input is required', t),
      t('evaluation.errors.importInputRequired')
    )
    assert.equal(
      evaluationImportErrorMessage('超过 2000 行上限', t),
      t('evaluation.errors.importRowLimit', { limit: 2000 })
    )
    assert.equal(
      evaluationImportErrorMessage(internal, t),
      t('evaluation.errors.importInvalidRow')
    )
  }
})
