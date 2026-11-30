import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import {
  datasourceAccessMessage,
  verifiedRepositoryPreviews
} from '../src/pages/lens/datasourceHelpers.js'

const diagnostic = 'PRIVATE_NODE_TOKEN=fixture-value at /srv/private/config'
const locales = ['zh-CN', 'en', 'es']

for (const locale of locales) {
  const { lensAdmin } = JSON.parse(
    readFileSync(
      new URL(`../src/admin/locales/${locale}.json`, import.meta.url)
    )
  )
  const t = (key, params = {}) => {
    let value = { lensAdmin }
    for (const part of key.split('.')) value = value?.[part]
    assert.equal(
      typeof value,
      'string',
      `Missing ${locale} translation: ${key}`
    )
    return value.replace(/\{(\w+)\}/g, (_, name) => params[name])
  }

  test(`${locale}: repository failures show known reasons without echoing provider fields`, () => {
    const data = {
      detail: diagnostic,
      resources: [
        { accessible: true, repository: 'example/available' },
        {
          accessible: false,
          repository: diagnostic,
          error: 'GITLAB_RATE_LIMITED'
        },
        { accessible: false, repository: diagnostic, error: 'constructor' },
        { accessible: false, repository: diagnostic, error: diagnostic }
      ]
    }
    const labels = lensAdmin.datasourceWizard.githubErrors
    assert.equal(
      datasourceAccessMessage(data, 'gitlab', t),
      [
        labels.rateLimited.replace('{provider}', 'GitLab'),
        lensAdmin.connections.validationFailed
      ].join('\n')
    )
    assert.equal(
      datasourceAccessMessage(
        { detail: 'GITHUB_ACCESS_DENIED: ' + diagnostic },
        'github',
        t
      ),
      labels.accessDenied
    )
    assert.equal(
      datasourceAccessMessage(
        { detail: 'SECRET_VERSION_DISABLED: ' + diagnostic },
        'github',
        t
      ),
      lensAdmin.connections.validationCredentialUnavailable
    )
  })

  test(`${locale}: Feishu access failures preserve the recovery hint, never the resource URL`, () => {
    assert.equal(
      datasourceAccessMessage(
        {
          resources: [
            {
              accessible: false,
              url: diagnostic,
              error: 'FEISHU_RESOURCE_ACCESS_DENIED'
            }
          ],
          detail: diagnostic
        },
        'feishu',
        t
      ),
      lensAdmin.datasourceWizard.feishuResourcesInaccessible
    )
    assert.equal(
      datasourceAccessMessage({ error: diagnostic }, 'feishu', t),
      lensAdmin.connections.validationFailed
    )
  })
}

test('repository previews include only explicitly verified repositories', () => {
  const publicRepo = {
    accessible: true,
    repository: 'example/public',
    default_branch: 'main',
    private: false
  }
  assert.deepEqual(
    verifiedRepositoryPreviews({
      resources: [
        publicRepo,
        { accessible: false, repository: diagnostic },
        { repository: diagnostic },
        null
      ]
    }),
    [publicRepo]
  )
  assert.deepEqual(verifiedRepositoryPreviews({ resources: {} }), [])
})
