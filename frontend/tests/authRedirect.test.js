import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { expiredLoginUrl, safeLoginTarget } from '../src/utils/authRedirect.js'

test('login return targets stay on the site and avoid authentication loops', () => {
  assert.equal(
    safeLoginTarget('/management/platform/audit?q=test#row'),
    '/management/platform/audit?q=test#row'
  )
  for (const target of [
    '',
    '//example.com',
    '/\\example.com',
    'https://example.com',
    '/login',
    '/login?next=/login',
    '/login#x',
    '/LOGIN',
    '/reset-password/a/b',
    '/RESET-PASSWORD/a/b',
    '/ACCEPT-INVITATION',
    '/\nexample.com'
  ]) {
    assert.equal(safeLoginTarget(target), null, target)
  }
})

test('expired login saves a safe path and does not return to the login page', () => {
  assert.equal(
    expiredLoginUrl('/management/platform/audit?q=test#row'),
    '/login?expired=1&next=%2Fmanagement%2Fplatform%2Faudit%3Fq%3Dtest%23row'
  )
  assert.equal(expiredLoginUrl('/login?next=%2Fdashboard'), '/login?expired=1')
})

async function responseInterceptor(location, refreshToken, options = {}) {
  const source = await readFile(
    new URL('../src/api/index.js', import.meta.url),
    'utf8'
  )
  let handler
  let refreshCount = 0
  const api = (config) => {
    if (options.retry401) {
      return handler({
        response: { status: 401 },
        config: { ...config, headers: config.headers || {} }
      })
    }
    return Promise.resolve({ data: { ok: true }, config })
  }
  api.interceptors = {
    request: { use() {} },
    response: {
      use(_success, failure) {
        handler = failure
      }
    }
  }
  let firstInstance = true
  const axios = {
    create: () => {
      if (firstInstance) {
        firstInstance = false
        return api
      }
      return {
        post: async () => {
          refreshCount++
          if (refreshCount > 1) throw new Error('unexpected second refresh')
          if (options.refreshFailure) throw options.refreshFailure
          return { data: { access: 'new-access' } }
        }
      }
    }
  }
  const values = new Map([
    ['access_token', 'old'],
    ['refresh_token', refreshToken]
  ])
  const localStorage = {
    getItem: (key) => values.get(key),
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key)
  }
  const removed = []
  const sessionStorage = { removeItem: (key) => removed.push(key) }
  const script = source
    .replace(/^import .*$/gm, '')
    .replace('export default api', '')
  new Function(
    'axios',
    'apiConfig',
    'expiredLoginUrl',
    'window',
    'localStorage',
    'sessionStorage',
    'document',
    'console',
    script
  )(
    axios,
    { apiBaseUrl: '/', timeout: 1000 },
    expiredLoginUrl,
    { location },
    localStorage,
    sessionStorage,
    { cookie: '' },
    { warn() {} }
  )
  return { handler, values, removed, refreshCount: () => refreshCount }
}

test('unauthorized requests without a refresh token preserve the current location', async () => {
  const location = {
    pathname: '/management/platform/audit',
    search: '?q=node',
    hash: '#row',
    href: ''
  }
  const { handler, values, removed } = await responseInterceptor(location, null)
  const error = {
    response: { status: 401 },
    config: { url: '/v1/private', headers: {} }
  }
  await assert.rejects(handler(error), (value) => value === error)
  assert.equal(
    location.href,
    '/login?expired=1&next=%2Fmanagement%2Fplatform%2Faudit%3Fq%3Dnode%23row'
  )
  assert.equal(values.has('access_token'), false)
  assert.deepEqual(removed, ['tenant_delegation'])
})

test('unauthorized login responses do not redirect or erase the return target', async () => {
  const location = {
    pathname: '/login',
    search: '?next=%2Fdashboard',
    hash: '',
    href: ''
  }
  const { handler } = await responseInterceptor(location, null)
  const error = {
    response: { status: 401 },
    config: { url: '/v1/auth/login', headers: {} }
  }
  await assert.rejects(handler(error), (value) => value === error)
  assert.equal(location.href, '')
})

test('concurrent requests that fail after refresh reject instead of starting a refresh loop', async () => {
  const location = {
    pathname: '/management/platform/audit',
    search: '',
    hash: '',
    href: ''
  }
  const { handler, refreshCount } = await responseInterceptor(
    location,
    'refresh-token',
    {
      retry401: true
    }
  )
  const first = {
    response: { status: 401 },
    config: { url: '/v1/first', headers: {} }
  }
  const second = {
    response: { status: 401 },
    config: { url: '/v1/second', headers: {} }
  }
  const requests = await Promise.allSettled([handler(first), handler(second)])
  assert.deepEqual(
    requests.map((result) => result.status),
    ['rejected', 'rejected']
  )
  assert.equal(refreshCount(), 1)
})

test('concurrent requests retry with the same fresh token', async () => {
  const location = {
    pathname: '/management/platform/audit',
    search: '',
    hash: '',
    href: ''
  }
  const { handler, refreshCount, values } = await responseInterceptor(
    location,
    'refresh-token'
  )
  const requests = await Promise.all(
    ['/v1/first', '/v1/second'].map((url) =>
      handler({ response: { status: 401 }, config: { url, headers: {} } })
    )
  )
  assert.equal(refreshCount(), 1)
  assert.equal(values.get('access_token'), 'new-access')
  assert.deepEqual(
    requests.map((response) => response.config.headers.Authorization),
    ['Bearer new-access', 'Bearer new-access']
  )
  assert.equal(location.href, '')
})

test('a failed refresh rejects every waiting request and preserves the return path once', async () => {
  const location = {
    pathname: '/management/platform/audit',
    search: '?q=node',
    hash: '#row',
    href: ''
  }
  const failure = new Error('refresh rejected')
  const { handler, refreshCount, values } = await responseInterceptor(
    location,
    'refresh-token',
    {
      refreshFailure: failure
    }
  )
  const requests = await Promise.allSettled(
    ['/v1/first', '/v1/second'].map((url) =>
      handler({ response: { status: 401 }, config: { url, headers: {} } })
    )
  )
  assert.equal(refreshCount(), 1)
  assert.ok(
    requests.every(
      (result) => result.status === 'rejected' && result.reason === failure
    )
  )
  assert.equal(values.has('access_token'), false)
  assert.equal(values.has('refresh_token'), false)
  assert.equal(
    location.href,
    '/login?expired=1&next=%2Fmanagement%2Fplatform%2Faudit%3Fq%3Dnode%23row'
  )
})
