<template>
  <section class="mt-5 space-y-3 border-t border-line pt-4">
    <h3 class="text-sm font-semibold text-theme">
      {{ t('settings.accountClosure.title') }}
    </h3>
    <p class="text-xs text-theme-muted">
      {{ t('settings.accountClosure.description') }}
    </p>
    <form class="space-y-3" @submit.prevent="confirmClosure">
      <label v-if="codeSent" class="block text-xs font-medium text-theme">
        {{ t('settings.accountClosure.codeLabel', { email }) }}
        <input
          ref="codeInput"
          v-model.trim="code"
          class="form-input mt-1 w-full"
          type="text"
          inputmode="numeric"
          autocomplete="one-time-code"
          pattern="[0-9]{6}"
          maxlength="6"
          required
          :disabled="busy"
        />
      </label>
      <div class="flex flex-wrap items-center gap-2">
        <BaseButton
          v-if="!codeSent"
          type="button"
          variant="danger"
          :disabled="busy"
          @click="sendCode"
        >
          {{ t('settings.accountClosure.send') }}
        </BaseButton>
        <template v-else>
          <BaseButton type="submit" variant="danger" :disabled="busy">
            {{ t('settings.accountClosure.confirm') }}
          </BaseButton>
          <BaseButton
            type="button"
            variant="secondary"
            :disabled="busy"
            @click="sendCode"
          >
            {{ t('auth.codeLogin.resend') }}
          </BaseButton>
          <BaseButton
            type="button"
            variant="secondary"
            :disabled="busy"
            @click="cancel"
          >
            {{ t('common.cancel') }}
          </BaseButton>
        </template>
      </div>
      <p v-if="error" class="text-xs text-danger-700" role="alert">
        {{ error }}
      </p>
    </form>
  </section>
</template>

<script setup>
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { authApi } from '@/api/auth'
import BaseButton from '@/components/ui/BaseButton.vue'
import { useUiStore } from '@/store/ui'
import { useUserStore } from '@/store/user'
import { getVerificationErrorMessage } from '@/utils/verificationError'

defineProps({ email: { type: String, required: true } })

const { t } = useI18n()
const router = useRouter()
const userStore = useUserStore()
const uiStore = useUiStore()
const code = ref('')
const codeInput = ref(null)
const busy = ref(false)
const codeSent = ref(false)
const error = ref('')

function cancel() {
  codeSent.value = false
  code.value = ''
  error.value = ''
}

function showError(cause) {
  const payload = cause?.response?.data
  const detail = payload?.data?.detail || payload?.detail
  error.value =
    detail === 'LAST_TENANT_ADMIN_REQUIRED'
      ? t('settings.accountClosure.lastAdmin')
      : getVerificationErrorMessage(cause, t, 'settings.accountClosure.failed')
}

async function sendCode() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await authApi.sendAccountClosureCode()
    code.value = ''
    codeSent.value = true
  } catch (cause) {
    showError(cause)
  } finally {
    busy.value = false
  }
  if (codeSent.value) {
    await nextTick()
    codeInput.value?.focus()
  }
}

async function confirmClosure() {
  if (!codeSent.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    await authApi.closeAccount(code.value)
    userStore.clearAuthState()
    uiStore.closeSettings()
    await router.replace('/login')
  } catch (cause) {
    showError(cause)
  } finally {
    busy.value = false
  }
}
</script>
