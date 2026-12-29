import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import {
  getVerificationErrorCode,
  getVerificationErrorMessage
} from '../src/utils/verificationError.js'

async function loginComponent(responseData, onLogin = () => {}) {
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
    `${script}\nreturn {
      handleLogin, formData, errorMessage, errorCode, loading, mode, setMode,
      passwordVisible, onPwVerified, pwTurnstileRef, passwordSubmitDisabled
    };`
  )
  const component = run(
    (get) => ({
      get value() {
        return get()
      }
    }),
    (value) => value,
    (value) => ({ value }),
    () => ({ t: (key) => key, locale: { value: 'en' } }),
    () => ({
      login: async (credentials) => {
        onLogin(credentials)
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
  component.onPwVerified('')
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
  component.onPwVerified('')
  await component.handleLogin()
  assert.equal(component.errorCode.value, 'PASSWORD_LOGIN_LOCKED')
  component.setMode('code')
  assert.equal(component.errorCode.value, '')
  assert.equal(component.errorMessage.value, '')
})

test('password submission waits for verification and requires a fresh token after a failure', async () => {
  const tokens = []
  const component = await loginComponent({}, ({ turnstile_token }) =>
    tokens.push(turnstile_token)
  )
  component.formData.email = 'test@example.com'
  component.formData.password = 'test-password'
  assert.equal(component.passwordSubmitDisabled.value, true)
  await component.handleLogin()
  assert.deepEqual(tokens, [])

  component.onPwVerified('first-token')
  assert.equal(component.passwordSubmitDisabled.value, false)
  await Promise.all([component.handleLogin(), component.handleLogin()])
  assert.deepEqual(tokens, ['first-token'])
  assert.equal(component.passwordSubmitDisabled.value, true)
  await component.handleLogin()
  assert.deepEqual(tokens, ['first-token'])

  component.onPwVerified('second-token')
  assert.equal(component.passwordSubmitDisabled.value, false)
  component.setMode('code')
  component.setMode('password')
  assert.equal(component.passwordSubmitDisabled.value, true)
})

test('password submission stays available after failure when verification is not required', async () => {
  const tokens = []
  const component = await loginComponent({}, ({ turnstile_token }) =>
    tokens.push(turnstile_token)
  )
  component.formData.email = 'test@example.com'
  component.formData.password = 'test-password'
  component.pwTurnstileRef.value = { reset: () => component.onPwVerified('') }
  component.onPwVerified('')

  assert.equal(component.passwordSubmitDisabled.value, false)
  await component.handleLogin()
  assert.equal(component.passwordSubmitDisabled.value, false)
  await component.handleLogin()
  assert.deepEqual(tokens, ['', ''])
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

async function mountCodeForm({ sendLoginCode, loginWithCode }) {
  const vue = await readFile(
    new URL('../src/components/auth/EmailCodeLogin.vue', import.meta.url),
    'utf8'
  )
  const script = vue
    .match(/<script setup>([\s\S]*?)<\/script>/)[1]
    .replace(/^import\b[\s\S]*? from '.+'$/gm, '')
  const cell = (value) => ({ value })
  const locale = cell('en')
  let tick
  const replacements = {
    computed: (get) => ({
      get value() {
        return get()
      }
    }),
    nextTick: async () => {},
    onBeforeUnmount: () => {},
    reactive: (value) => value,
    ref: cell,
    shallowRef: cell,
    watch: () => {},
    useI18n: () => ({ locale, t: (key) => `${locale.value}:${key}` }),
    useUserStore: () => ({ loginWithCode }),
    authApi: { sendLoginCode },
    defineProps: () => ({ email: 'fixture@example.test', pageLayout: true }),
    defineEmits: () => () => {},
    getVerificationErrorCode,
    getVerificationErrorMessage,
    setInterval: (callback) => {
      tick = callback
      return 1
    },
    clearInterval: () => {}
  }
  const mount = new Function(
    ...Object.keys(replacements),
    script +
      '\nreturn { handleSendCode, handleResend, handleVerifyCode, onTurnstileVerified, resendChallenge, codeForm, codeFields, codeInvalid, errorMessage }'
  )
  return {
    ...mount(...Object.values(replacements)),
    locale,
    finishCooldown() {
      for (let seconds = 0; seconds < 60; seconds += 1) tick()
    }
  }
}

test('incorrect or expired verification codes mark and refocus the page input', async () => {
  for (const [errorCode, invalid] of [
    ['INVALID', true],
    ['EXPIRED', true],
    ['TOO_MANY_ATTEMPTS', false],
    ['', false]
  ]) {
    let focusCount = 0
    const component = await mountCodeForm({
      async loginWithCode() {
        throw { response: { data: { error_code: errorCode } } }
      }
    })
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

test('resending after a challenge requires a fresh token and retains the code on failure', async () => {
  const submissions = []
  const form = await mountCodeForm({
    async sendLoginCode({ turnstile_token }) {
      submissions.push(turnstile_token)
      if (!turnstile_token) {
        throw { response: { data: { error_code: 'TURNSTILE_FAILED' } } }
      }
    }
  })
  form.onTurnstileVerified('first-token')
  await form.handleSendCode()
  form.codeForm.code = '001234'

  await form.handleResend()
  assert.equal(form.resendChallenge.value, false)
  form.finishCooldown()
  await form.handleResend()
  assert.equal(form.resendChallenge.value, true)
  assert.deepEqual(submissions, ['first-token'])

  await form.handleSendCode()
  assert.deepEqual(submissions, ['first-token', ''])
  assert.equal(form.codeForm.code, '001234')
  form.locale.value = 'es'
  assert.equal(form.errorMessage.value, 'es:auth.codeLogin.turnstileRequired')

  form.onTurnstileVerified('fresh-token')
  await form.handleSendCode()
  assert.deepEqual(submissions, ['first-token', '', 'fresh-token'])
  assert.equal(form.resendChallenge.value, false)
  assert.equal(form.codeForm.code, '')
})

test('server still decides whether to require a challenge on a resend', async () => {
  let required = false
  let deliveries = 0
  const form = await mountCodeForm({
    async sendLoginCode({ turnstile_token }) {
      if (required && !turnstile_token) {
        throw {
          response: { data: { data: { error_code: 'TURNSTILE_FAILED' } } }
        }
      }
      deliveries += 1
    }
  })
  await form.handleSendCode()
  form.finishCooldown()
  await form.handleResend()
  assert.equal(deliveries, 2)
  assert.equal(form.resendChallenge.value, false)

  form.finishCooldown()
  required = true
  form.codeForm.code = '001234'
  await form.handleResend()
  assert.equal(deliveries, 2)
  assert.equal(form.resendChallenge.value, true)
  assert.equal(form.codeForm.code, '001234')
  await form.handleResend()
  assert.equal(form.resendChallenge.value, false)
  assert.equal(form.codeForm.code, '001234')
})

test('a resend continues when the server no longer requires the challenge', async () => {
  const submissions = []
  const form = await mountCodeForm({
    async sendLoginCode({ turnstile_token }) {
      submissions.push(turnstile_token)
    }
  })
  form.onTurnstileVerified('first-token')
  await form.handleSendCode()
  form.finishCooldown()
  await form.handleResend()
  assert.equal(form.resendChallenge.value, true)

  form.onTurnstileVerified('')
  await Promise.resolve()
  assert.deepEqual(submissions, ['first-token', ''])
  assert.equal(form.resendChallenge.value, false)
})
