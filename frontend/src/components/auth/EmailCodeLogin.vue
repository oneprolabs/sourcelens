<template>
  <form
    :class="pageLayout ? 'auth-code-page' : 'space-y-4'"
    @submit.prevent="codeSent ? handleVerifyCode() : handleSendCode()"
  >
    <BaseInput
      :model-value="email"
      @update:model-value="emit('update:email', $event)"
      :label="t('auth.codeLogin.emailLabel')"
      type="email"
      name="email"
      autocomplete="email"
      :placeholder="t('auth.codeLogin.emailPlaceholder')"
      required
      :disabled="loading || codeSent"
    />

    <TurnstileWidget
      v-if="!codeSent"
      ref="turnstileRef"
      @verified="onTurnstileVerified"
      @expired="turnstileToken = ''"
      @error="turnstileToken = ''"
    />

    <div
      v-if="codeSent"
      ref="codeFields"
      :class="pageLayout ? 'auth-code-fields' : 'space-y-2'"
    >
      <BaseInput
        v-model="codeForm.code"
        :label="t('auth.codeLogin.codeLabel')"
        type="text"
        name="one-time-code"
        inputmode="numeric"
        autocomplete="one-time-code"
        :placeholder="t('auth.codeLogin.codePlaceholder')"
        :invalid="codeInvalid"
        required
        :disabled="loading"
      />
      <button
        type="button"
        :class="
          pageLayout
            ? 'auth-code-resend'
            : 'text-sm text-primary-600 hover:underline disabled:opacity-50'
        "
        :disabled="cooldown > 0 || loading"
        @click="handleResend"
      >
        {{
          resendChallenge
            ? t('common.cancel')
            : cooldown > 0
              ? t('auth.codeLogin.resendIn', { seconds: cooldown })
              : t('auth.codeLogin.resend')
        }}
      </button>
      <p
        v-if="pageLayout && infoMessage && !errorMessage && !resendChallenge"
        class="auth-code-hint"
        role="status"
      >
        {{ t(infoMessage) }}
      </p>
    </div>

    <div
      v-if="resendChallenge"
      ref="challengeArea"
      class="auth-code-recheck space-y-2"
      tabindex="-1"
      role="group"
      :aria-label="t('auth.codeLogin.resend')"
    >
      <p v-if="!errorMessage" class="auth-code-hint">
        {{ t('auth.codeLogin.turnstileRequired') }}
      </p>
      <TurnstileWidget
        ref="turnstileRef"
        @verified="onTurnstileVerified"
        @expired="turnstileToken = ''"
        @error="turnstileToken = ''"
      />
      <button
        type="button"
        :class="
          pageLayout
            ? 'auth-code-resend'
            : 'text-sm text-primary-600 hover:underline disabled:opacity-50'
        "
        :disabled="loading"
        @click="handleSendCode"
      >
        {{
          pendingAction === 'send'
            ? t('auth.codeLogin.sending')
            : t('auth.codeLogin.resend')
        }}
      </button>
    </div>

    <div
      v-if="errorMessage && !pageLayout"
      class="rounded-lg border border-danger-100 bg-danger-50 p-4"
      role="alert"
    >
      <p class="text-sm text-danger-700">{{ errorMessage }}</p>
    </div>
    <div
      v-if="infoMessage && !pageLayout && !resendChallenge && !errorMessage"
      class="rounded-lg border border-primary-100 bg-primary-50 p-4"
    >
      <p class="text-sm text-primary-700">{{ t(infoMessage) }}</p>
    </div>

    <BaseButton
      type="submit"
      variant="primary"
      class="w-full"
      :loading="pendingAction === (codeSent ? 'verify' : 'send')"
      :disabled="loading"
    >
      <template v-if="codeSent">
        {{
          pendingAction === 'verify'
            ? t('auth.codeLogin.verifying')
            : t(
                registration
                  ? 'auth.registration.verify'
                  : 'auth.codeLogin.verifyLogin'
              )
        }}
      </template>
      <template v-else>
        {{
          loading ? t('auth.codeLogin.sending') : t('auth.codeLogin.sendCode')
        }}
      </template>
    </BaseButton>
  </form>
</template>

<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  reactive,
  ref,
  shallowRef,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'
import { useUserStore } from '@/store/user'
import { authApi } from '@/api/auth'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import TurnstileWidget from '@/components/TurnstileWidget.vue'
import {
  getVerificationErrorCode,
  getVerificationErrorMessage
} from '@/utils/verificationError'

const props = defineProps({
  registration: { type: Boolean, default: false },
  email: { type: String, default: '' },
  pageLayout: { type: Boolean, default: false }
})
const emit = defineEmits(['success', 'update:email', 'error'])

const { t, locale } = useI18n()
const userStore = useUserStore()

const pendingAction = ref('')
const loading = computed(() => Boolean(pendingAction.value))
const requestError = shallowRef(null)
const errorMessage = computed(() => {
  if (!requestError.value) return ''
  const { error, fallbackKey } = requestError.value
  return getVerificationErrorMessage(error, t, fallbackKey)
})
const codeInvalid = ref(false)
const infoMessage = ref('')
watch(errorMessage, (value) => emit('error', value))

const codeForm = reactive({ code: '' })
const codeSent = ref(false)
const codeFields = ref(null)
const challengeArea = ref(null)
const resendChallenge = ref(false)
const turnstileToken = ref('')
const turnstileRef = ref(null)
const cooldown = ref(0)
let lastSendUsedChallenge = false
let cooldownTimer = null
let disposed = false

const isValidEmail = (value) => /\S+@\S+\.\S+/.test(value)

const onTurnstileVerified = (token) => {
  turnstileToken.value = token || ''
  if (!token && resendChallenge.value) void handleSendCode()
}

const startCooldown = (seconds) => {
  cooldown.value = seconds
  if (cooldownTimer) {
    clearInterval(cooldownTimer)
  }
  cooldownTimer = setInterval(() => {
    cooldown.value -= 1
    if (cooldown.value <= 0) {
      clearInterval(cooldownTimer)
      cooldownTimer = null
    }
  }, 1000)
}

const focusCodeInput = async () => {
  await nextTick()
  codeFields.value?.querySelector('input')?.focus()
}

const openResendChallenge = async () => {
  resendChallenge.value = true
  await nextTick()
  challengeArea.value?.focus()
}

const handleResend = async () => {
  if (loading.value || cooldown.value > 0) return
  if (resendChallenge.value) {
    resendChallenge.value = false
    turnstileToken.value = ''
    requestError.value = null
  } else if (lastSendUsedChallenge) {
    requestError.value = null
    await openResendChallenge()
  } else {
    await handleSendCode()
  }
}

const handleSendCode = async () => {
  if (loading.value || cooldown.value > 0) return
  requestError.value = null

  if (!isValidEmail(props.email)) {
    requestError.value = { fallbackKey: 'auth.codeLogin.invalidEmail' }
    return
  }
  const usedChallenge = Boolean(turnstileToken.value)
  pendingAction.value = 'send'
  try {
    await authApi.sendLoginCode({
      email: props.email,
      turnstile_token: turnstileToken.value,
      language: locale.value
    })
    if (disposed) return
    lastSendUsedChallenge = usedChallenge
    turnstileToken.value = ''
    resendChallenge.value = false
    codeForm.code = ''
    codeInvalid.value = false
    codeSent.value = true
    infoMessage.value = 'auth.codeLogin.codeSent'
    startCooldown(60)
  } catch (error) {
    if (disposed) return
    requestError.value = { error, fallbackKey: 'auth.codeLogin.sendFailed' }
    turnstileToken.value = ''
    turnstileRef.value?.reset?.()
    if (
      codeSent.value &&
      !resendChallenge.value &&
      getVerificationErrorCode(error) === 'TURNSTILE_FAILED'
    ) {
      await openResendChallenge()
    }
  } finally {
    pendingAction.value = ''
  }
  if (props.pageLayout && !requestError.value) {
    await focusCodeInput()
  }
}

const handleVerifyCode = async () => {
  if (loading.value) return
  requestError.value = null
  codeInvalid.value = false
  if (!codeForm.code.trim()) {
    return
  }

  pendingAction.value = 'verify'
  try {
    await userStore.loginWithCode({
      email: props.email,
      code: codeForm.code.trim(),
      language: locale.value
    })
    if (!disposed) emit('success')
  } catch (error) {
    if (disposed) return
    requestError.value = { error }
    const errorCode = getVerificationErrorCode(error)
    codeInvalid.value = ['INVALID', 'EXPIRED'].includes(errorCode)
  } finally {
    pendingAction.value = ''
  }
  if (props.pageLayout && codeInvalid.value) {
    await focusCodeInput()
  }
}

onBeforeUnmount(() => {
  disposed = true
  if (cooldownTimer) {
    clearInterval(cooldownTimer)
  }
})
</script>
