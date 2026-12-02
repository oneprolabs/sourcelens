<template>
  <div class="reset-page">
    <div
      class="reset-card"
      :class="{
        'reset-card-result': !formVisible
      }"
    >
      <div class="reset-header">
        <BrandLogo variant="wordmark" wrapper-class="reset-logo" />
        <h1 v-if="formVisible">
          {{ t(invitation ? 'invitation.title' : 'password.reset.title') }}
        </h1>
        <p v-if="formVisible">
          {{
            invitation
              ? t('invitation.subtitle', { tenant: invitationTenantName })
              : t('password.reset.subtitle')
          }}
        </p>
      </div>

      <div v-if="resetLinkChecking" class="reset-check" role="status">
        <LoaderCircle
          :size="18"
          aria-hidden="true"
          class="motion-safe:animate-spin"
        />
        {{ t('common.loading') }}
      </div>

      <div v-if="resetComplete" class="reset-success" role="status">
        <div class="reset-success-icon">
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
            <circle cx="12" cy="12" r="9" />
            <path d="m8 12 3 3 5-6" />
          </svg>
        </div>
        <h1 ref="successTitle" tabindex="-1">
          {{
            t(
              invitation
                ? 'invitation.successTitle'
                : 'password.reset.successTitle'
            )
          }}
        </h1>
        <p>
          {{
            t(
              invitation
                ? 'invitation.successMessage'
                : 'password.reset.successMessage'
            )
          }}
        </p>
      </div>

      <template v-if="resetLinkInvalid">
        <section class="reset-expired" aria-labelledby="reset-expired-title">
          <div class="reset-expired-icon">
            <Clock3 :size="20" aria-hidden="true" />
          </div>
          <h1 id="reset-expired-title" ref="expiredTitle" tabindex="-1">
            {{
              t(
                invitation
                  ? 'invitation.unavailableTitle'
                  : 'password.reset.expiredTitle'
              )
            }}
          </h1>
          <p>
            {{
              t(
                invitation ? invitationFailure : 'password.reset.expiredMessage'
              )
            }}
          </p>
        </section>
        <div class="reset-expired-actions">
          <RouterLink
            v-if="!invitation"
            class="reset-recover"
            :to="{ path: '/login', query: { recover: '1' } }"
            replace
          >
            {{ t('password.reset.requestNewLink') }}
          </RouterLink>
          <RouterLink class="reset-login" to="/login" replace>
            {{ t('password.reset.backToLogin') }}
          </RouterLink>
        </div>
      </template>

      <div
        v-if="errorMessage"
        class="mb-4 rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        role="alert"
      >
        {{ errorMessage }}
      </div>

      <form
        v-if="formVisible"
        class="reset-form"
        novalidate
        @submit.prevent="handleSubmit"
      >
        <div>
          <BaseInput
            v-model="form.newPassword1"
            class="reset-password-field"
            :label="t('password.reset.newPassword')"
            :type="passwordVisible ? 'text' : 'password'"
            autocomplete="new-password"
            :placeholder="t('password.reset.newPasswordPlaceholder')"
            :error="fieldErrors.newPassword1"
            :disabled="submitting"
            required
            @update:model-value="clearPasswordErrors"
          >
            <template #rightIcon>
              <button
                type="button"
                class="reset-password-toggle"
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
          <div class="reset-policy" :data-state="policyState">
            <div class="reset-policy-meter" aria-hidden="true">
              <span v-for="index in 4" :key="index" />
            </div>
            <p class="reset-policy-hint" role="status">
              <span v-if="policyState === 'valid'" aria-hidden="true">✓</span>
              {{ t(policyHint) }}
            </p>
          </div>
        </div>

        <BaseInput
          v-model="form.newPassword2"
          :label="t('password.reset.confirmPassword')"
          type="password"
          autocomplete="new-password"
          :placeholder="t('password.reset.confirmPasswordPlaceholder')"
          :error="confirmationError"
          :disabled="submitting"
          required
          @update:model-value="fieldErrors.newPassword2 = ''"
        />

        <BaseButton
          type="submit"
          variant="primary"
          class="w-full"
          :loading="submitting"
          :disabled="submitting"
        >
          {{
            submitting
              ? t('common.loading')
              : t(invitation ? 'invitation.submit' : 'password.reset.submit')
          }}
        </BaseButton>
      </form>

      <BaseButton
        v-else-if="resetComplete"
        variant="primary"
        class="reset-success-action w-full"
        @click="router.push('/login')"
      >
        {{ t('password.reset.backToLogin') }}
      </BaseButton>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Clock3, Eye, EyeOff, LoaderCircle } from '@lucide/vue'
import { authApi } from '@/api/auth'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BrandLogo from '@/components/layout/BrandLogo.vue'
import {
  getApiErrorData,
  getFirstApiError,
  getPasswordPolicyError
} from '@/utils/password'

const props = defineProps({ invitation: Boolean })
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const invitationToken = computed(
  () => new URLSearchParams((route.hash || '').slice(1)).get('token') || ''
)

const form = reactive({
  newPassword1: '',
  newPassword2: ''
})

const fieldErrors = reactive({
  newPassword1: '',
  newPassword2: ''
})

const submitting = ref(false)
const errorMessage = ref('')
const resetComplete = ref(false)
const resetLinkChecking = ref(false)
const resetLinkInvalid = ref(false)
const invitationTenantName = ref(null)
const invitationFailure = ref('invitation.invalid')
const formVisible = computed(
  () =>
    !resetComplete.value &&
    !resetLinkChecking.value &&
    !resetLinkInvalid.value &&
    (!props.invitation || invitationTenantName.value !== null)
)
const expiredTitle = ref(null)
const successTitle = ref(null)
const passwordVisible = ref(false)
const policyKeys = {
  tooShort: 'password.reset.passwordTooShort',
  tooLong: 'password.reset.passwordTooLong',
  requirements: 'password.reset.passwordRequirements'
}
const policyError = computed(() => getPasswordPolicyError(form.newPassword1))
const policyState = computed(() =>
  !form.newPassword1 ? 'empty' : policyError.value ? 'weak' : 'valid'
)
const policyHint = computed(() => {
  if (policyState.value === 'empty') return 'password.reset.policySummary'
  return policyKeys[policyError.value] || 'password.reset.policyValid'
})
const confirmationError = computed(() => {
  if (fieldErrors.newPassword2) return fieldErrors.newPassword2
  return form.newPassword2 && form.newPassword1 !== form.newPassword2
    ? t('password.reset.passwordMismatch')
    : ''
})
const clearPasswordErrors = () => {
  fieldErrors.newPassword1 = ''
  fieldErrors.newPassword2 = ''
}

const validateForm = () => {
  fieldErrors.newPassword1 = ''
  fieldErrors.newPassword2 = ''
  errorMessage.value = ''

  if (!form.newPassword1) {
    fieldErrors.newPassword1 = t('password.reset.newPasswordRequired')
  }

  if (!form.newPassword2) {
    fieldErrors.newPassword2 = t('password.reset.confirmPasswordRequired')
  }

  if (fieldErrors.newPassword1 || fieldErrors.newPassword2) {
    return false
  }

  if (form.newPassword1 !== form.newPassword2) {
    fieldErrors.newPassword2 = t('password.reset.passwordMismatch')
    return false
  }

  if (policyError.value) {
    fieldErrors.newPassword1 = t(policyKeys[policyError.value])
    return false
  }

  return true
}

const clearPasswordValues = () => {
  form.newPassword1 = ''
  form.newPassword2 = ''
  passwordVisible.value = false
}

const showInvalidLink = async () => {
  clearPasswordValues()
  invitationTenantName.value = null
  resetLinkChecking.value = false
  resetLinkInvalid.value = true
  await nextTick()
  expiredTitle.value?.focus()
}

watch(
  [
    () => props.invitation,
    invitationToken,
    () => route.params.uid,
    () => route.params.token
  ],
  async ([invitation, credential, uid, token], _previous, onCleanup) => {
    let current = true
    onCleanup(() => {
      current = false
    })
    // Keep the success view when we remove the consumed credential from the URL.
    if (invitation && !credential && resetComplete.value) return
    resetLinkChecking.value = invitation
      ? Boolean(credential)
      : Boolean(uid && token)
    if (!invitation && !resetLinkChecking.value) return

    invitationTenantName.value = null
    invitationFailure.value = 'invitation.invalid'
    resetLinkInvalid.value = false
    resetComplete.value = false
    errorMessage.value = ''
    clearPasswordErrors()
    clearPasswordValues()
    if (invitation && !credential) {
      await showInvalidLink()
      return
    }
    try {
      if (invitation) {
        const response = await authApi.validateTenantInvitation({
          token: credential
        })
        if (!current) return
        const name = (response.data.data || response.data).tenant_name
        if (typeof name === 'string') {
          invitationTenantName.value = name
        } else {
          invitationFailure.value = 'invitation.checkFailed'
          await showInvalidLink()
        }
      } else {
        await authApi.validatePasswordResetLink({ uid, token })
      }
    } catch (error) {
      if (!current) return
      if (invitation) {
        if (error?.response?.status !== 400) {
          invitationFailure.value = 'invitation.checkFailed'
        }
        await showInvalidLink()
      } else if (
        error?.response?.status === 400 &&
        getApiErrorData(error).error_code === 'RESET_LINK_INVALID'
      ) {
        await showInvalidLink()
      }
      // Password reset confirmation can still check its token if preflight fails.
    } finally {
      if (current) resetLinkChecking.value = false
    }
  },
  { immediate: true }
)

const handleSubmit = async () => {
  if (submitting.value || !formVisible.value || !validateForm()) {
    return
  }
  const credential = invitationToken.value
  submitting.value = true
  errorMessage.value = ''

  try {
    const data = {
      newPassword1: form.newPassword1,
      newPassword2: form.newPassword2
    }
    props.invitation
      ? await authApi.acceptTenantInvitation({
          ...data,
          token: credential
        })
      : await authApi.confirmPasswordReset({
          ...data,
          uid: route.params.uid,
          token: route.params.token
        })

    if (props.invitation && credential !== invitationToken.value) return
    resetComplete.value = true
    invitationTenantName.value = null
    clearPasswordValues()
    if (props.invitation) router.replace({ path: route.path, hash: '' })
    await nextTick()
    successTitle.value?.focus()
  } catch (error) {
    if (props.invitation && credential !== invitationToken.value) return
    const message = getFirstApiError(error)
    const errors = getApiErrorData(error).errors
    if (
      props.invitation
        ? message === 'INVITATION_INVALID_OR_EXPIRED'
        : error?.response?.status === 400 && errors?.token
    ) {
      await showInvalidLink()
      return
    }
    errorMessage.value = t('password.reset.unknownError')
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.reset-page {
  --reset-canvas: #f3f3f5;
  --reset-surface: #fff;
  --reset-border: #e8e8ec;
  --reset-input-border: #dcdce1;
  --reset-text: #17181c;
  --reset-label: #43454c;
  --reset-muted: #6b6e77;
  --reset-accent: #6384f4;
  --reset-error: #d4503f;
  --reset-positive: #1fa56f;
  display: flex;
  min-height: 100vh;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--reset-canvas);
  color: var(--reset-text);
}
.reset-page:has(.reset-expired) {
  /* Preserve the card width when the page needs a classic scrollbar. */
  padding-inline-end: clamp(0px, calc(24px + 100% - 100vw), 24px);
}
:global([data-theme='dark'] .reset-page) {
  --reset-canvas: #1b1c20;
  --reset-surface: #222328;
  --reset-border: #2e3036;
  --reset-input-border: #3a3c44;
  --reset-text: #ececef;
  --reset-label: #c6c8cf;
  --reset-muted: #9c9fa9;
  --reset-accent: #849df7;
  --reset-error: #f2806f;
  --reset-positive: #49d39a;
}
.reset-card {
  width: 100%;
  max-width: 380px;
  padding: 28px;
  border: 1px solid var(--reset-border);
  border-radius: 16px;
  background: var(--reset-surface);
}
.reset-card:not(.reset-card-result) {
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    BlinkMacSystemFont,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    system-ui,
    sans-serif;
}
.reset-card-result {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.reset-card-result .reset-header {
  margin-bottom: 4px;
}
.reset-card-result .reset-logo {
  margin-bottom: 0;
}
.reset-check {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  color: var(--reset-muted);
}
.reset-expired,
.reset-success {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 6px 0;
  text-align: center;
}
.reset-expired-icon,
.reset-success-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
}
.reset-expired-icon {
  background: #fff4de;
  color: #c27a0a;
}
.reset-success-icon {
  background: #e6f7ef;
  color: #1fa56f;
}
.reset-expired h1,
.reset-success h1 {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.reset-expired p,
.reset-success p {
  max-width: 46ch;
  color: #6b6e77;
  font-size: 12.5px;
  line-height: 1.65;
}
.reset-expired-actions {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.reset-expired-actions a {
  display: grid;
  place-items: center;
  border-radius: 999px;
  padding: 4px 12px;
  font-size: 13px;
  font-weight: 600;
  text-align: center;
}
.reset-expired-actions a:focus-visible {
  outline: 2px solid #6384f4;
  outline-offset: 2px;
}
.reset-recover {
  min-height: 46px;
  background: linear-gradient(#7c99f8, #6384f4);
  color: #fff;
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
.reset-login {
  position: relative;
  min-height: 36px;
  color: #4a68d8;
}
.reset-login:hover {
  text-decoration: underline;
}
:global([data-theme='dark'] .reset-expired-icon) {
  background: rgb(239 176 76 / 14%);
  color: #efb04c;
}
:global([data-theme='dark'] .reset-success-icon) {
  background: rgb(73 211 154 / 14%);
  color: #49d39a;
}
:global([data-theme='dark'] .reset-expired p),
:global([data-theme='dark'] .reset-success p) {
  color: #9c9fa9;
}
:global([data-theme='dark'] .reset-recover) {
  background: #849df7;
  color: #0f1530;
  box-shadow: none;
}
:global([data-theme='dark'] .reset-login) {
  color: #aebdfb;
}
@media (max-width: 820px) {
  .reset-card-result {
    box-shadow:
      0 1px 2px rgb(23 24 28 / 3%),
      0 4px 16px rgb(23 24 28 / 4%);
  }
  :global([data-theme='dark'] .reset-card-result) {
    box-shadow:
      0 1px 2px rgb(0 0 0 / 30%),
      0 4px 16px rgb(0 0 0 / 18%);
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .reset-login::after {
    position: absolute;
    inset: -4px 0;
    content: '';
  }
}
.reset-header {
  margin-bottom: 16px;
}
.reset-logo {
  margin-bottom: 20px;
}
.reset-header :deep(.reset-logo img) {
  width: auto;
  height: 20px;
}
.reset-header h1 {
  font-size: 24px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.028em;
}
.reset-header p {
  margin-top: 8px;
  color: var(--reset-muted);
  font-size: 13px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.reset-form {
  display: grid;
  gap: 16px;
}
.reset-form :deep(label) {
  color: var(--reset-label);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.reset-form :deep(label span) {
  display: none;
}
.reset-form :deep(label + .relative) {
  margin-top: 6px;
}
.reset-form :deep(input) {
  --sl-form-bg: var(--reset-surface);
  --sl-form-text: var(--reset-text);
  height: 34px;
  padding: 0 10px;
  border-color: var(--reset-input-border);
  border-radius: 12px;
  font-size: 13px;
  line-height: 1;
  box-shadow: none;
}
.reset-form :deep(input:focus-visible) {
  border-color: var(--reset-accent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--reset-accent) 16%, transparent);
}
.reset-form :deep(input[aria-invalid='true']) {
  border-color: var(--reset-error);
}
.reset-form :deep(input[aria-invalid='true']:focus) {
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--reset-error) 16%, transparent);
}
.reset-form :deep(p.text-danger-700) {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 6px;
  color: var(--reset-error);
  font-size: 11.5px;
  line-height: 1.4;
}
.reset-form :deep(p.text-danger-700)::before {
  width: 12px;
  height: 12px;
  flex: none;
  margin-top: 2px;
  background: currentColor;
  content: '';
  mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12 3 2 21h20L12 3Z'/%3E%3Cpath d='M12 9v4m0 4h.01'/%3E%3C/svg%3E")
    center / contain no-repeat;
}
.reset-form .reset-password-field :deep(input) {
  padding-inline-end: 36px;
}
.reset-password-toggle {
  display: grid;
  position: absolute;
  inset-inline-end: 4px;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 5px;
  color: var(--reset-muted);
  pointer-events: auto;
}
.reset-password-toggle:focus-visible {
  outline: 2px solid var(--reset-accent);
  outline-offset: -2px;
}
.reset-policy {
  margin-top: 14px;
}
.reset-policy-meter {
  display: flex;
  gap: 4px;
}
.reset-policy-meter span {
  height: 4px;
  flex: 1;
  border-radius: 2px;
  background: var(--reset-input-border);
}
.reset-policy[data-state='weak'] .reset-policy-meter span:first-child {
  background: var(--reset-error);
}
.reset-policy[data-state='valid'] .reset-policy-meter span {
  background: var(--reset-positive);
}
.reset-policy-hint {
  margin-top: 6px;
  color: var(--reset-muted);
  font-size: 11.5px;
  line-height: 1.5;
}
.reset-card :deep([data-ui-button][data-variant='primary']) {
  min-height: 46px;
  border: 0;
  border-radius: 999px;
  background: linear-gradient(#7c99f8, #6384f4);
}
.reset-form :deep([data-ui-button][data-variant='primary']) {
  padding-inline: 22px;
  border: 1px solid transparent;
  font-weight: 600;
  line-height: 1;
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
.reset-card .reset-success-action[data-ui-button] {
  padding: 0 22px;
  font-weight: 600;
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
}
:global(
  [data-theme='dark'] .reset-form [data-ui-button][data-variant='primary']
),
:global([data-theme='dark'] .reset-card .reset-success-action[data-ui-button]) {
  background: #849df7;
  color: #0f1530;
  box-shadow: none;
}
@media (max-width: 820px), (pointer: coarse) {
  .reset-form :deep(input) {
    height: 44px;
    font-size: 15px;
  }
  .reset-password-toggle {
    inset-inline-end: 0;
    width: 44px;
    height: 44px;
  }
  .reset-form .reset-password-field :deep(input) {
    padding-inline-end: 50px;
  }
}
@media (max-width: 820px) {
  .reset-header p {
    font-size: 12.5px;
  }
  .reset-policy {
    margin-top: 10px;
  }
}
@media (max-width: 820px) and (max-height: 400px) {
  .reset-page:has(.reset-form) {
    padding: 8px 16px;
  }
  .reset-card:not(.reset-card-result) {
    padding: 12px 16px;
  }
  .reset-card:not(.reset-card-result) .reset-header {
    margin-bottom: 8px;
  }
  .reset-card:not(.reset-card-result) .reset-logo {
    margin-bottom: 8px;
  }
  .reset-header p {
    margin-top: 4px;
  }
  .reset-form {
    gap: 8px;
  }
  .reset-policy {
    margin-top: 8px;
  }
}
</style>
