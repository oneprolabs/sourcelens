import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { getVerificationErrorMessage } from '../src/utils/verificationError.js'

async function loginComponent(responseData) {
  const source = await readFile(
    new URL('../src/components/auth/LoginForm.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .match(/<script setup>([\s\S]*?)<\/script>/)[1]
    .replace(/^import .*$/gm, '')
  const run = new Function(
    'computed',
    'reactive',
    'ref',
    'useI18n',
    'useUserStore',
    'getPasswordManagementText',
    'defineEmits',
    'defineProps',
    'getVerificationErrorMessage',
    'console',
    `${script}\nreturn { handleLogin, formData, errorMessage, errorCode, loading, mode, setMode, passwordVisible };`
  )
  const component = run(
    () => ({}),
    (value) => value,
    (value) => ({ value }),
    () => ({ t: (key) => key, locale: { value: 'en' } }),
    () => ({
      login: async () => {
        const error = new Error('Login failed')
        error.response = { data: responseData }
        throw error
      }
    }),
    () => ({}),
    () => () => {},
    () => ({ pageLayout: false }),
    getVerificationErrorMessage,
    { error() {} }
  )
  return component
}

async function failedPasswordLogin(responseData) {
  const component = await loginComponent(responseData)
  component.formData.email = 'test@example.com'
  component.formData.password = 'test-password'
  await component.handleLogin()
  assert.equal(component.loading.value, false)
  return component.errorMessage.value
}

test('changing the sign-in method conceals the password and clears stale errors', async () => {
  const component = await loginComponent({})
  component.passwordVisible.value = true
  component.errorMessage.value = 'Previous error'
  component.errorCode.value = 'PASSWORD_LOGIN_LOCKED'
  component.setMode('code')
  assert.equal(component.mode.value, 'code')
  assert.equal(component.passwordVisible.value, false)
  assert.equal(component.errorMessage.value, '')
  assert.equal(component.errorCode.value, '')
})

test('password login retains the server error code for contextual recovery', async () => {
  const component = await loginComponent({
    data: { error_code: 'PASSWORD_LOGIN_LOCKED' }
  })
  component.formData.email = 'test@example.com'
  component.formData.password = 'test-password'
  await component.handleLogin()
  assert.equal(component.errorCode.value, 'PASSWORD_LOGIN_LOCKED')
  component.setMode('code')
  assert.equal(component.errorCode.value, '')
  assert.equal(component.errorMessage.value, '')
})

test('password login identifies human verification failures in both response formats', async () => {
  for (const response of [
    { error_code: 'TURNSTILE_FAILED' },
    {
      code: 400,
      message: 'Human verification failed.',
      data: { error_code: 'TURNSTILE_FAILED' }
    }
  ]) {
    assert.equal(
      await failedPasswordLogin(response),
      'auth.codeLogin.turnstileRequired'
    )
  }
})

test('password login retains the credential error for incorrect email or password', async () => {
  assert.equal(
    await failedPasswordLogin({
      code: 400,
      data: {
        non_field_errors: ['Unable to log in with provided credentials.']
      }
    }),
    'auth.loginError'
  )
})

test('password retry messages use server counts and local lock time with an email-code recovery', () => {
  const translate = (key, values) => ({ key, ...values })
  assert.deepEqual(
    getVerificationErrorMessage(
      {
        response: {
          data: {
            error_code: 'PASSWORD_LOGIN_INVALID',
            remaining_attempts: '2'
          }
        }
      },
      translate
    ),
    { key: 'auth.passwordLock.remaining', count: 2 }
  )
  const until = '2026-11-14T02:30:00Z'
  assert.deepEqual(
    getVerificationErrorMessage(
      {
        response: {
          data: {
            data: { error_code: 'PASSWORD_LOGIN_LOCKED', locked_until: until }
          }
        }
      },
      translate
    ),
    {
      key: 'auth.passwordLock.lockedUntil',
      time: new Date(until).toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit'
      })
    }
  )
  assert.deepEqual(
    getVerificationErrorMessage(
      { response: { data: { error_code: 'PASSWORD_LOGIN_LOCKED' } } },
      translate
    ),
    { key: 'auth.passwordLock.locked' }
  )
  assert.deepEqual(
    getVerificationErrorMessage(
      {
        response: {
          data: {
            error_code: 'PASSWORD_LOGIN_INVALID',
            remaining_attempts: 'invalid'
          }
        }
      },
      translate,
      'auth.loginError'
    ),
    { key: 'auth.loginError' }
  )
})

test('incorrect or expired verification codes mark and refocus the page input', async () => {
  const source = await readFile(
    new URL('../src/components/auth/EmailCodeLogin.vue', import.meta.url),
    'utf8'
  )
  const script = source
    .match(/<script setup>([\s\S]*?)<\/script>/)[1]
    .replace(/^import .*$/gm, '')
  for (const [errorCode, invalid] of [
    ['INVALID', true],
    ['EXPIRED', true],
    ['TOO_MANY_ATTEMPTS', false],
    ['', false]
  ]) {
    let focusCount = 0
    const component = new Function(
      'nextTick',
      'reactive',
      'ref',
      'watch',
      'onBeforeUnmount',
      'useI18n',
      'useUserStore',
      'defineProps',
      'defineEmits',
      'getVerificationErrorMessage',
      `${script}\nreturn { handleVerifyCode, codeForm, codeFields, codeInvalid, errorMessage };`
    )(
      async () => {},
      (value) => value,
      (value) => ({ value }),
      () => {},
      () => {},
      () => ({ t: (key) => key, locale: { value: 'en' } }),
      () => ({
        loginWithCode: async () => {
          throw { response: { data: { error_code: errorCode } } }
        }
      }),
      () => ({ email: 'test@example.com', pageLayout: true }),
      () => () => {},
      getVerificationErrorMessage
    )
    component.codeFields.value = {
      querySelector: () => ({ focus: () => focusCount++ })
    }
    component.codeForm.code = '123456'
    await component.handleVerifyCode()
    assert.equal(component.codeInvalid.value, invalid, errorCode)
    assert.equal(focusCount, invalid ? 1 : 0, errorCode)
    assert.ok(component.errorMessage.value)
  }
})
