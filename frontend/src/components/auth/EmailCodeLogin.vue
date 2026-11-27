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
      @expired="turnstilePassed = false"
      @error="turnstilePassed = false"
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
        @click="handleSendCode"
      >
        {{
          cooldown > 0
            ? t('auth.codeLogin.resendIn', { seconds: cooldown })
            : t('auth.codeLogin.resend')
        }}
      </button>
      <p
        v-if="pageLayout && infoMessage && !errorMessage"
        class="auth-code-hint"
        role="status"
      >
        {{ t(infoMessage) }}
      </p>
    </div>

    <div
      v-if="errorMessage && !pageLayout"
      class="rounded-lg border border-danger-100 bg-danger-50 p-4"
      role="alert"
    >
      <p class="text-sm text-danger-700">{{ errorMessage }}</p>
    </div>
    <div
      v-if="infoMessage && !pageLayout"
      class="rounded-lg border border-primary-100 bg-primary-50 p-4"
    >
      <p class="text-sm text-primary-700">{{ t(infoMessage) }}</p>
    </div>

    <BaseButton
      type="submit"
      variant="primary"
      class="w-full"
      :loading="loading"
      :disabled="loading"
    >
      <template v-if="codeSent">
        {{
          loading
            ? t('auth.codeLogin.verifying')
            : t('auth.codeLogin.verifyLogin')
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
import { nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useUserStore } from '@/store/user'
import { authApi } from '@/api/auth'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import TurnstileWidget from '@/components/TurnstileWidget.vue'
import { getVerificationErrorMessage } from '@/utils/verificationError'

const props = defineProps({
  email: { type: String, default: '' },
  pageLayout: { type: Boolean, default: false }
})
const emit = defineEmits(['success', 'update:email', 'error'])

const { t, locale } = useI18n()
const userStore = useUserStore()

const loading = ref(false)
const errorMessage = ref('')
const codeInvalid = ref(false)
const infoMessage = ref('')
watch(errorMessage, (value) => emit('error', value))

const codeForm = reactive({ code: '' })
const codeSent = ref(false)
const codeFields = ref(null)
const turnstilePassed = ref(false)
const turnstileToken = ref('')
const turnstileRef = ref(null)
const cooldown = ref(0)
let cooldownTimer = null
let disposed = false

const isValidEmail = (value) => /\S+@\S+\.\S+/.test(value)

const onTurnstileVerified = (token) => {
  turnstileToken.value = token || ''
  turnstilePassed.value = true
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

const handleSendCode = async () => {
  errorMessage.value = ''
  codeInvalid.value = false
  infoMessage.value = ''

  if (!isValidEmail(props.email)) {
    errorMessage.value = t('auth.codeLogin.invalidEmail')
    return
  }
  loading.value = true
  try {
    await authApi.sendLoginCode({
      email: props.email,
      turnstile_token: turnstileToken.value,
      language: locale.value
    })
    if (disposed) return
    codeSent.value = true
    infoMessage.value = 'auth.codeLogin.codeSent'
    startCooldown(60)
  } catch (error) {
    const response = error.response?.data || {}
    const details = response.data || response
    errorMessage.value =
      details.error_code === 'DELIVERY_FAILED'
        ? t('auth.codeLogin.sendFailed')
        : details.message || response.message || t('auth.codeLogin.sendFailed')
    turnstilePassed.value = false
    turnstileRef.value?.reset?.()
  } finally {
    loading.value = false
  }
  if (props.pageLayout && infoMessage.value) {
    await focusCodeInput()
  }
}

const handleVerifyCode = async () => {
  errorMessage.value = ''
  codeInvalid.value = false
  if (!codeForm.code.trim()) {
    return
  }

  loading.value = true
  try {
    await userStore.loginWithCode({
      email: props.email,
      code: codeForm.code.trim(),
      language: locale.value
    })
    emit('success')
  } catch (error) {
    errorMessage.value = getVerificationErrorMessage(error, t)
    const response = error?.response?.data || {}
    const errorCode = response?.data?.error_code || response?.error_code
    codeInvalid.value = ['INVALID', 'EXPIRED'].includes(errorCode)
  } finally {
    loading.value = false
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
