<template>
  <div class="space-y-4" :class="{ 'auth-page-form': props.pageLayout }">
    <div
      v-if="props.pageLayout && mode === 'password' && errorMessage"
      class="auth-login-error"
      role="alert"
    >
      <LockKeyhole
        v-if="errorCode === 'PASSWORD_LOGIN_LOCKED'"
        :size="16"
        aria-hidden="true"
      />
      <TriangleAlert v-else :size="16" aria-hidden="true" />
      <span>{{ errorMessage }}</span>
      <button
        v-if="errorCode === 'PASSWORD_LOGIN_LOCKED'"
        type="button"
        @click="setMode('code')"
      >
        {{ t('auth.pageTabs.code') }}
      </button>
      <button
        v-else-if="errorCode === 'PASSWORD_LOGIN_INVALID'"
        type="button"
        @click="setMode('forgot')"
      >
        {{ passwordText.forgot.link }}
      </button>
    </div>
    <div
      v-if="props.pageLayout && emailMode && codeError"
      class="auth-login-error"
      role="alert"
    >
      <TriangleAlert :size="16" aria-hidden="true" />
      <span>{{ codeError }}</span>
    </div>
    <div
      v-if="props.pageLayout && mode !== 'forgot' && mode !== 'register'"
      class="auth-mode-tabs"
      role="group"
      :aria-label="t('auth.pageTabs.label')"
    >
      <button
        type="button"
        :aria-pressed="mode === 'password'"
        :class="{ active: mode === 'password' }"
        @click="setMode('password')"
      >
        {{ t('auth.pageTabs.password') }}
      </button>
      <button
        type="button"
        :aria-pressed="mode === 'code'"
        :class="{ active: mode === 'code' }"
        @click="setMode('code')"
      >
        {{ t('auth.pageTabs.code') }}
      </button>
    </div>
    <p v-if="mode === 'register'" class="text-sm text-theme-muted">
      {{
        t(
          registrationMode === 'join_tenant'
            ? 'auth.registration.joinDescription'
            : 'auth.registration.description'
        )
      }}
    </p>
    <EmailCodeLogin
      v-if="emailMode"
      :key="mode"
      :registration="mode === 'register'"
      v-model:email="formData.email"
      :page-layout="props.pageLayout"
      @error="codeError = $event"
      @success="$emit('success')"
    />

    <form
      v-else-if="mode === 'password'"
      class="space-y-4"
      :class="{ 'auth-password-form': props.pageLayout }"
      @submit.prevent="handleLogin"
    >
      <BaseInput
        v-model="formData.email"
        :label="t('auth.email')"
        type="email"
        name="email"
        autocomplete="email"
        :placeholder="t('auth.emailPlaceholder')"
        required
        :error="errors.email"
        :disabled="loading"
      />

      <div
        class="auth-password-field"
        :class="{
          'auth-credential-error': props.pageLayout && credentialError
        }"
      >
        <BaseInput
          v-model="formData.password"
          :label="t('auth.password')"
          :type="passwordVisible ? 'text' : 'password'"
          name="password"
          autocomplete="current-password"
          :invalid="props.pageLayout && credentialError"
          :placeholder="t('auth.password')"
          required
          :error="errors.password"
          :disabled="loading"
        >
          <template v-if="props.pageLayout" #rightIcon>
            <button
              type="button"
              class="auth-password-toggle"
              :aria-label="
                passwordVisible
                  ? t('common.hidePassword')
                  : t('common.showPassword')
              "
              @click="passwordVisible = !passwordVisible"
            >
              <EyeOff v-if="passwordVisible" :size="16" aria-hidden="true" />
              <Eye v-else :size="16" aria-hidden="true" />
            </button>
          </template>
        </BaseInput>
      </div>

      <div v-if="!props.pageLayout" class="auth-forgot text-right">
        <button
          type="button"
          class="text-sm text-primary-600 hover:underline"
          @click="mode = 'forgot'"
        >
          {{ passwordText.forgot.link }}
        </button>
      </div>

      <TurnstileWidget
        ref="pwTurnstileRef"
        @verified="onPwVerified"
        @expired="pwTurnstileToken = null"
        @error="pwTurnstileToken = null"
      />

      <div
        v-if="errorMessage && !props.pageLayout"
        class="rounded-lg border border-danger-100 bg-danger-50 p-4"
      >
        <p class="text-sm text-danger-700">{{ errorMessage }}</p>
      </div>

      <BaseButton
        type="submit"
        variant="primary"
        class="w-full"
        :loading="loading"
        :disabled="passwordSubmitDisabled"
      >
        {{ loading ? t('auth.signingIn') : t('auth.signIn') }}
      </BaseButton>
      <div v-if="props.pageLayout" class="auth-page-footer">
        <button type="button" @click="setMode('forgot')">
          {{ passwordText.forgot.link }}
        </button>
        <button v-if="publicSignup" type="button" @click="setMode('register')">
          {{ t('auth.registration.title') }}
        </button>
        <span
          v-else-if="registrationMode === 'invite_only'"
          class="text-theme-muted"
        >
          {{ t('auth.registration.inviteOnly') }}
        </span>
      </div>
    </form>

    <ForgotPasswordForm
      v-else
      :initial-email="formData.email"
      :page-layout="props.pageLayout"
      @back="setMode('password')"
    />

    <div v-if="props.pageLayout && emailMode" class="auth-page-footer">
      <button
        v-if="mode === 'register'"
        type="button"
        @click="setMode('password')"
      >
        {{ t('auth.registration.back') }}
      </button>
      <button
        v-else-if="publicSignup"
        type="button"
        @click="setMode('register')"
      >
        {{ t('auth.registration.title') }}
      </button>
      <span
        v-else-if="registrationMode === 'invite_only'"
        class="text-theme-muted"
      >
        {{ t('auth.registration.inviteOnly') }}
      </span>
    </div>

    <button
      v-if="!props.pageLayout && mode !== 'forgot'"
      type="button"
      class="block w-full text-center text-sm text-ink-500 hover:underline"
      @click="toggleMode"
    >
      {{
        mode === 'code'
          ? t('auth.codeLogin.switchToPassword')
          : t('auth.codeLogin.switchToCode')
      }}
    </button>
  </div>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useUserStore } from '@/store/user'
import { Eye, EyeOff, LockKeyhole, TriangleAlert } from '@lucide/vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import EmailCodeLogin from '@/components/auth/EmailCodeLogin.vue'
import ForgotPasswordForm from '@/components/auth/ForgotPasswordForm.vue'
import TurnstileWidget from '@/components/TurnstileWidget.vue'
import { getPasswordManagementText } from '@/locales/passwordManagement'
import { getVerificationErrorMessage } from '@/utils/verificationError'

const emit = defineEmits(['success', 'mode-change'])
const props = defineProps({
  pageLayout: { type: Boolean, default: false },
  registrationMode: { type: String, default: null }
})

const { t, locale } = useI18n()
const userStore = useUserStore()
const passwordText = computed(() => getPasswordManagementText(locale.value))

const publicSignup = computed(() =>
  ['create_tenant', 'join_tenant'].includes(props.registrationMode)
)

const mode = ref('password')
const emailMode = computed(() => ['code', 'register'].includes(mode.value))
const passwordVisible = ref(false)
const loading = ref(false)
const errorMessage = ref('')
const errorCode = ref('')
const codeError = ref('')
const credentialError = computed(() =>
  ['PASSWORD_LOGIN_INVALID', 'PASSWORD_LOGIN_LOCKED'].includes(errorCode.value)
)
const formData = reactive({ email: '', password: '' })
const errors = reactive({ email: '', password: '' })

const pwTurnstileToken = ref(null)
const pwTurnstileRef = ref(null)
const passwordSubmitDisabled = computed(
  () => loading.value || pwTurnstileToken.value === null
)

const onPwVerified = (token) => {
  pwTurnstileToken.value = token
}

const toggleMode = () => {
  setMode(mode.value === 'code' ? 'password' : 'code')
}

const setMode = (value) => {
  if (mode.value !== value) pwTurnstileToken.value = null
  mode.value = value
  passwordVisible.value = false
  errorMessage.value = ''
  errorCode.value = ''
  codeError.value = ''
  emit('mode-change', value)
}

const validateLogin = () => {
  errors.email = ''
  errors.password = ''
  if (!formData.email.trim()) {
    errors.email = t('auth.required.email')
    return false
  }
  if (!formData.password) {
    errors.password = t('auth.required.password')
    return false
  }
  return true
}

const handleLogin = async () => {
  if (passwordSubmitDisabled.value || !validateLogin()) {
    return
  }
  loading.value = true
  errorMessage.value = ''
  errorCode.value = ''
  try {
    await userStore.login({
      email: formData.email,
      password: formData.password,
      turnstile_token: pwTurnstileToken.value
    })
    emit('success')
  } catch (error) {
    console.error('Login error:', error)
    const response = error?.response?.data || {}
    errorCode.value = response?.data?.error_code || response?.error_code || ''
    errorMessage.value = getVerificationErrorMessage(
      error,
      t,
      'auth.loginError'
    )
    pwTurnstileToken.value = null
    pwTurnstileRef.value?.reset?.()
    loading.value = false
  }
}
</script>
