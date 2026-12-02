<template>
  <div class="space-y-4" :class="{ 'auth-forgot-page': pageLayout }">
    <div v-if="!sent || !pageLayout">
      <component
        :is="pageLayout ? 'h1' : 'h2'"
        ref="pageHeading"
        :tabindex="pageLayout ? -1 : undefined"
        class="auth-forgot-title text-lg font-semibold text-ink-900"
      >
        {{
          t(
            pageLayout
              ? 'passwordManagement.forgot.pageTitle'
              : 'passwordManagement.forgot.title'
          )
        }}
      </component>
      <p class="auth-forgot-description mt-1 text-sm text-ink-500">
        {{
          t(
            pageLayout
              ? 'passwordManagement.forgot.pageDescription'
              : 'passwordManagement.forgot.description'
          )
        }}
      </p>
    </div>

    <div v-if="sent && pageLayout" class="auth-forgot-sent" role="status">
      <span class="auth-forgot-sent-icon">
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <rect x="3" y="5" width="18" height="14" rx="2" />
          <path d="m3 7 9 6 9-6" />
        </svg>
      </span>
      <h1 ref="pageHeading" tabindex="-1">
        {{ t('passwordManagement.forgot.pageSuccessTitle') }}
      </h1>
      <p>{{ t('passwordManagement.forgot.pageSuccessDescription') }}</p>
    </div>
    <div
      v-else-if="sent"
      class="rounded-lg border border-green-200 bg-green-50 p-4 text-sm text-green-700"
      role="status"
    >
      {{ t('passwordManagement.forgot.success') }}
    </div>

    <form v-else class="space-y-4" novalidate @submit.prevent="handleSubmit">
      <BaseInput
        v-model="email"
        :label="
          t(
            pageLayout
              ? 'passwordManagement.forgot.pageEmail'
              : 'passwordManagement.forgot.email'
          )
        "
        type="email"
        autocomplete="email"
        :placeholder="
          pageLayout
            ? 'you@company.com'
            : t('passwordManagement.forgot.emailPlaceholder')
        "
        :error="emailError"
        :disabled="loading"
        required
      />

      <div
        v-if="requestError"
        class="rounded-lg border border-danger-100 bg-danger-50 p-4"
        role="alert"
      >
        <p class="text-sm text-danger-700">{{ requestError }}</p>
      </div>

      <BaseButton
        type="submit"
        variant="primary"
        class="w-full"
        :loading="loading"
        :disabled="loading"
      >
        {{
          loading
            ? t('passwordManagement.forgot.sending')
            : t(
                pageLayout
                  ? 'passwordManagement.forgot.pageSubmit'
                  : 'passwordManagement.forgot.submit'
              )
        }}
      </BaseButton>
    </form>

    <button
      type="button"
      class="auth-forgot-back block w-full text-center text-sm text-ink-500 hover:underline"
      :class="{ 'auth-forgot-sent-back': sent && pageLayout }"
      @click="$emit('back')"
    >
      {{
        backLabel ||
        t(
          pageLayout
            ? 'passwordManagement.forgot.pageBack'
            : 'passwordManagement.forgot.back'
        )
      }}
    </button>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { authApi } from '@/api/auth'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import { passwordManagementMessages } from '@/locales/passwordManagement'

const props = defineProps({
  initialEmail: {
    type: String,
    default: ''
  },
  backLabel: {
    type: String,
    default: ''
  },
  pageLayout: {
    type: Boolean,
    default: false
  }
})
defineEmits(['back'])

const { t } = useI18n({
  useScope: 'local',
  messages: passwordManagementMessages
})
const email = ref(props.initialEmail)
const emailErrorKey = ref('')
const requestFailed = ref(false)
const loading = ref(false)
const sent = ref(false)
const pageHeading = ref(null)
const focusHeading = () => {
  if (props.pageLayout) pageHeading.value?.focus()
}
onMounted(focusHeading)
const emailError = computed(() =>
  emailErrorKey.value ? t(emailErrorKey.value) : ''
)
const requestError = computed(() =>
  requestFailed.value ? t('passwordManagement.forgot.error') : ''
)

const validateEmail = () => {
  emailErrorKey.value = ''
  const value = email.value.trim()
  if (!value) {
    emailErrorKey.value = 'passwordManagement.forgot.required'
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
    emailErrorKey.value = 'passwordManagement.forgot.invalid'
  }
  return !emailErrorKey.value
}

const handleSubmit = async () => {
  if (!validateEmail()) return

  loading.value = true
  requestFailed.value = false
  try {
    await authApi.resetPassword(email.value.trim())
    sent.value = true
    await nextTick()
    focusHeading()
  } catch (_error) {
    requestFailed.value = true
  } finally {
    loading.value = false
  }
}
</script>
