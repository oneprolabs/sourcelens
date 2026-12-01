<template>
  <p v-if="!canChangePassword" class="text-[13px] text-theme-muted">
    {{ t('passwordManagement.security.unavailable') }}
  </p>
  <form
    v-else
    ref="formRef"
    class="password-form grid gap-3.5"
    novalidate
    @submit.prevent="handleSubmit"
  >
    <BaseInput
      v-model="form.currentPassword"
      class="password-field"
      :label="t('passwordManagement.security.currentPassword')"
      :placeholder="t('passwordManagement.security.currentRequired')"
      type="password"
      autocomplete="current-password"
      :error="errors.currentPassword ? t(errors.currentPassword) : ''"
      :disabled="loading"
      required
    />
    <BaseInput
      v-model="form.newPassword"
      class="password-field"
      :label="t('passwordManagement.security.newPassword')"
      :help="t('passwordManagement.security.requirementsHint')"
      type="password"
      autocomplete="new-password"
      :error="errors.newPassword ? t(errors.newPassword) : ''"
      :disabled="loading"
      required
    />
    <BaseInput
      v-model="form.confirmPassword"
      class="password-field"
      :label="t('passwordManagement.security.confirmPassword')"
      type="password"
      autocomplete="new-password"
      :error="errors.confirmPassword ? t(errors.confirmPassword) : ''"
      :disabled="loading"
      required
    />

    <div
      v-if="statusKey"
      class="password-status rounded-lg border p-3 text-sm"
      :class="
        success
          ? 'border-green-200 bg-green-50 text-green-700'
          : 'border-danger-100 bg-danger-50 text-danger-700'
      "
      :role="success ? 'status' : 'alert'"
    >
      {{ t(statusKey) }}
    </div>

    <div class="password-submit-row">
      <BaseButton
        type="submit"
        variant="primary"
        size="sm"
        class="password-submit"
        :loading="loading"
        :disabled="loading"
      >
        {{
          loading
            ? t('passwordManagement.security.changing')
            : t('passwordManagement.security.submit')
        }}
      </BaseButton>
    </div>
  </form>
</template>

<script setup>
import { computed, nextTick, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { authApi } from '@/api/auth'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import { passwordManagementMessages } from '@/locales/passwordManagement'
import { useUserStore } from '@/store/user'
import { getApiErrorData, getPasswordPolicyError } from '@/utils/password'

const { t } = useI18n({
  useScope: 'local',
  messages: passwordManagementMessages
})
const userStore = useUserStore()
const formRef = ref(null)
const canChangePassword = computed(
  () => userStore.userInfo?.auth_info?.can_change_password === true
)
const form = reactive({
  currentPassword: '',
  newPassword: '',
  confirmPassword: ''
})
const errors = reactive({
  currentPassword: '',
  newPassword: '',
  confirmPassword: ''
})
const loading = ref(false)
const success = ref(false)
const statusKey = ref('')

const validateForm = () => {
  errors.currentPassword = ''
  errors.newPassword = ''
  errors.confirmPassword = ''
  statusKey.value = ''

  if (!form.currentPassword) {
    errors.currentPassword = 'passwordManagement.security.currentRequired'
  }
  if (!form.newPassword) {
    errors.newPassword = 'passwordManagement.security.newRequired'
  }
  if (!form.confirmPassword) {
    errors.confirmPassword = 'passwordManagement.security.confirmRequired'
  }
  if (errors.currentPassword || errors.newPassword || errors.confirmPassword) {
    return false
  }
  if (form.newPassword !== form.confirmPassword) {
    errors.confirmPassword = 'passwordManagement.security.mismatch'
    return false
  }

  const policyError = getPasswordPolicyError(form.newPassword)
  if (policyError) {
    errors.newPassword = `passwordManagement.policy.${policyError}`
    return false
  }
  return true
}

const focusInvalidField = async () => {
  await nextTick()
  const target = formRef.value
  if (
    target &&
    (target.contains(document.activeElement) ||
      document.activeElement === document.body)
  ) {
    target.querySelector('input[aria-invalid="true"]')?.focus()
  }
}

const handleSubmit = async () => {
  if (!validateForm()) {
    await focusInvalidField()
    return
  }

  loading.value = true
  success.value = false
  try {
    await authApi.changePassword({
      oldPassword: form.currentPassword,
      newPassword1: form.newPassword,
      newPassword2: form.confirmPassword
    })
    form.currentPassword = ''
    form.newPassword = ''
    form.confirmPassword = ''
    success.value = true
    statusKey.value = 'passwordManagement.security.success'
  } catch (error) {
    const data = getApiErrorData(error)
    const fieldErrors = data.errors || data
    const oldPasswordError =
      fieldErrors.oldPassword ||
      fieldErrors.old_password ||
      fieldErrors.old_password_error
    if (oldPasswordError) {
      errors.currentPassword = 'passwordManagement.security.wrongCurrent'
    } else {
      statusKey.value = 'passwordManagement.security.error'
    }
  } finally {
    loading.value = false
  }
  if (errors.currentPassword) await focusInvalidField()
}
</script>

<style scoped>
.password-form {
  --password-input-bg: #fff;
  --password-input-border: #dcdce1;
  --password-input-ink: #17181c;
  --sl-form-bg: var(--password-input-bg);
  --sl-form-text: var(--password-input-ink);
  --password-label: #43454c;
  --password-hint: #6b6e77;
  --password-submit-bg: linear-gradient(180deg, #7c99f8, #6384f4);
  --password-submit-hover: #526fdf;
  --password-submit-ink: #fff;
}

:global(:root[data-theme='dark'] .password-form) {
  --password-input-bg: #222328;
  --password-input-border: #3a3c44;
  --password-input-ink: #ececef;
  --password-label: #c6c8cf;
  --password-hint: #9c9fa9;
  --password-submit-bg: #849df7;
  --password-submit-hover: #a0b4ff;
  --password-submit-ink: #0f1530;
}

.password-field :deep(label) {
  display: flex;
  gap: 6px;
  color: var(--password-label);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}

.password-field :deep(label + div.relative) {
  margin-top: 6px;
}

.password-field :deep(input) {
  height: 44px;
  padding: 0 10px;
  border-radius: 8px;
  font-size: 16px;
  line-height: 1;
  box-shadow: none;
}

.password-field :deep(input:not([aria-invalid='true']):not(:focus)) {
  border-color: var(--password-input-border);
}

.password-field :deep(input:focus-visible) {
  box-shadow: 0 0 0 2px var(--settings-accent);
}

.password-field :deep(div.relative + p) {
  margin-top: 6px;
  font-size: 11.5px;
  line-height: 1.5;
}

.password-field :deep(div.relative:not(:has([aria-invalid='true'])) + p) {
  color: var(--password-hint);
}

.password-submit {
  min-height: 44px;
  padding: 0 14px;
  border-color: transparent;
  border-radius: 8px;
  background: var(--password-submit-bg);
  color: var(--password-submit-ink);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}

.password-submit:hover:not(:disabled) {
  border-color: transparent;
  background: var(--password-submit-hover);
}

@media (max-width: 820px) {
  /* Draw the fields at 42px while keeping the native inputs 44px tall. */
  .password-field :deep(label + .relative) {
    block-size: 42px;
  }

  .password-field :deep(label + .relative)::before {
    position: absolute;
    inset: 0;
    border: 1px solid var(--password-input-border);
    border-radius: 8px;
    background: var(--password-input-bg);
    content: '';
    pointer-events: none;
  }

  .password-field :deep(input) {
    --sl-form-bg: transparent;
    --password-input-border: transparent;
    position: absolute;
    inset: -1px 0 auto;
    border-color: transparent;
  }

  .password-field :deep(input:focus-visible) {
    box-shadow: none;
  }

  .password-field
    :deep(label + .relative:has(input[aria-invalid='true']))::before {
    @apply border-danger;
  }

  .password-field :deep(label + .relative:focus-within)::before {
    border-color: var(--settings-accent);
  }

  .password-field :deep(label + .relative:has(input:focus-visible))::before {
    outline: 2px solid var(--settings-accent);
  }

  .password-field :deep(label + .relative:has(input:disabled))::before {
    opacity: 0.5;
  }

  .password-submit-row {
    display: flex;
  }

  .password-submit,
  .password-submit:hover:not(:disabled) {
    position: relative;
    isolation: isolate;
    margin-block: -5px;
    background: transparent;
  }

  .password-submit::before {
    position: absolute;
    z-index: -1;
    inset: 4px -1px;
    border-radius: inherit;
    background: var(--password-submit-bg);
    content: '';
  }

  .password-submit:hover:not(:disabled)::before {
    background: var(--password-submit-hover);
  }

  @media (forced-colors: active) {
    .password-submit::before {
      border: 1px solid ButtonText;
    }

    .password-submit:focus-visible {
      outline: 2px solid Highlight;
    }
  }
}

:global(:root[data-theme='dark'] .password-status[role='alert']) {
  border-color: rgb(242 128 111 / 24%);
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
}

:global(:root[data-theme='dark'] .password-status[role='status']) {
  border-color: rgb(73 211 154 / 24%);
  background: rgb(73 211 154 / 14%);
  color: #49d39a;
}

@media (min-width: 821px) and (hover: hover) and (not (any-pointer: coarse)) {
  .password-field :deep(input) {
    height: 34px;
    font-size: 13px;
  }

  .password-submit {
    min-height: 34px;
  }
}
</style>
