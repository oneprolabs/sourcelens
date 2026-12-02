<template>
  <section
    class="space-y-3"
    :aria-label="t('settings.modal.agentIntegrationTokens')"
  >
    <div class="flex items-center justify-between gap-3">
      <h3 class="text-sm font-medium text-theme">
        {{ t('settings.modal.agentIntegrationTokens') }}
      </h3>
      <button
        type="button"
        class="agent-token-action text-xs text-theme-secondary hover:text-theme aria-disabled:opacity-60"
        :aria-disabled="refreshUnavailable()"
        @click="retryRefresh"
      >
        {{ t(loadError ? 'common.tryAgain' : 'common.refresh') }}
      </button>
    </div>
    <p v-if="loading" class="text-xs text-theme-muted" role="status">
      {{ t('common.loading') }}
    </p>
    <p v-else-if="loadError" class="text-xs text-danger-700" role="alert">
      {{ t('settings.modal.agentIntegrationTokensFailed') }}
    </p>
    <p v-else-if="!tokens.length" class="text-xs text-theme-muted">
      {{ t('settings.modal.agentIntegrationTokensEmpty') }}
    </p>
    <ul v-else class="divide-y divide-line rounded-xl border border-line px-3">
      <li
        v-for="token in tokens"
        :key="token.id"
        class="flex flex-col items-start justify-between gap-3 py-3 min-[480px]:flex-row"
      >
        <div class="w-full min-w-0 flex-1 space-y-1 min-[480px]:w-auto">
          <template v-if="editingId === token.id">
            <label :for="`agent-token-description-${token.id}`" class="sr-only">
              {{ t('settings.modal.agentIntegrationDescription') }}
            </label>
            <input
              :id="`agent-token-description-${token.id}`"
              v-model="editingDescription"
              type="text"
              maxlength="200"
              :readonly="savingId !== null"
              :placeholder="
                t('settings.modal.agentIntegrationDescriptionPlaceholder')
              "
              class="agent-token-action w-full rounded-[10px] border border-line bg-surface px-2.5 text-[13px] text-theme placeholder:text-theme-muted focus:outline-none focus:ring-2 focus:ring-primary-500/20"
              @keydown.enter.prevent="saveDescription(token.id)"
              @keydown.esc.prevent="cancelEditing"
            />
          </template>
          <p
            v-else-if="token.description"
            class="break-words text-sm font-medium text-theme"
          >
            {{ token.description }}
          </p>
          <p class="break-all font-mono text-xs text-theme">
            {{ token.token_hint }}
          </p>
          <p class="text-xs text-theme-muted">
            {{
              t('settings.modal.agentIntegrationTokenCreated', {
                date: formatDate(token.created_at)
              })
            }}
          </p>
          <p class="text-xs text-theme-muted">
            {{
              token.expires_at === null
                ? t('settings.modal.agentIntegrationNeverExpires')
                : t('settings.modal.agentIntegrationExpires', {
                    date: formatDate(token.expires_at)
                  })
            }}
          </p>
        </div>
        <div class="flex shrink-0 flex-wrap gap-2">
          <template v-if="editingId === token.id">
            <button
              type="button"
              :disabled="savingId !== null"
              class="agent-token-action rounded-[10px] border border-line px-3 text-xs text-theme-secondary hover:bg-surface-hover disabled:opacity-60"
              @click="cancelEditing"
            >
              {{ t('common.cancel') }}
            </button>
            <button
              type="button"
              :disabled="savingId !== null"
              class="agent-token-action rounded-[10px] border border-line px-3 text-xs text-theme-secondary hover:bg-surface-hover disabled:opacity-60"
              @click="saveDescription(token.id)"
            >
              {{ t('common.save') }}
            </button>
          </template>
          <template v-else>
            <button
              type="button"
              class="agent-token-action agent-token-edit rounded-[10px] border border-line px-3 text-xs text-theme-secondary hover:bg-surface-hover disabled:opacity-60"
              :disabled="editingId !== null || revokingId !== null"
              :aria-label="
                t('settings.modal.agentIntegrationEditDescriptionNamed', {
                  token: token.token_hint
                })
              "
              @click="startEditing(token, $event.currentTarget.closest('li'))"
            >
              {{ t('settings.modal.agentIntegrationEditDescription') }}
            </button>
            <button
              type="button"
              class="agent-token-action rounded-[10px] border border-line px-3 text-xs text-danger-700 hover:bg-surface-hover disabled:opacity-60"
              :disabled="editingId !== null || revokingId !== null"
              :aria-label="
                t('settings.modal.agentIntegrationRevokeNamed', {
                  token: token.token_hint
                })
              "
              @click="revoke(token.id)"
            >
              {{ t('settings.modal.agentIntegrationRevoke') }}
            </button>
          </template>
        </div>
      </li>
    </ul>
  </section>
</template>

<script setup>
import { nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  listAgentTokens,
  revokeAgentToken,
  updateAgentTokenDescription
} from '@/api/auth'
import { useToast } from '@/composables/useToast'
import { extractResponseData } from '@/utils/api'

const emit = defineEmits(['revoked'])
const { t, locale } = useI18n()
const { showError } = useToast()
const tokens = ref([])
const loading = ref(true)
const loadError = ref(false)
const revokingId = ref(null)
const editingId = ref(null)
const editingDescription = ref('')
const savingId = ref(null)
let editingRow = null
const refreshUnavailable = () =>
  loading.value || savingId.value !== null || revokingId.value !== null

function formatDate(value) {
  return new Date(value).toLocaleDateString(locale.value)
}

async function refresh() {
  loading.value = true
  loadError.value = false
  try {
    tokens.value = extractResponseData(await listAgentTokens()).tokens
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function retryRefresh() {
  if (!refreshUnavailable()) refresh()
}

function startEditing(token, row = null) {
  editingId.value = token.id
  editingDescription.value = token.description || ''
  editingRow = row
  if (row) nextTick(() => row.querySelector('input')?.focus())
}

function cancelEditing() {
  if (savingId.value !== null) return
  finishEditing()
}

function finishEditing() {
  const row = editingRow
  const restore =
    row &&
    (row.contains(document.activeElement) ||
      document.activeElement === document.body)
  editingRow = null
  editingId.value = null
  editingDescription.value = ''
  if (restore) {
    nextTick(() => {
      if (document.activeElement === document.body)
        row.querySelector('.agent-token-edit')?.focus()
    })
  }
}

async function saveDescription(id) {
  if (savingId.value !== null) return
  savingId.value = id
  try {
    const result = extractResponseData(
      await updateAgentTokenDescription(id, editingDescription.value.trim())
    )
    tokens.value = tokens.value.map((token) =>
      token.id === id ? { ...token, description: result.description } : token
    )
    finishEditing()
  } catch {
    showError(() => t('settings.modal.agentIntegrationDescriptionFailed'))
  } finally {
    savingId.value = null
  }
}

async function revoke(id) {
  revokingId.value = id
  try {
    await revokeAgentToken(id)
    tokens.value = tokens.value.filter((token) => token.id !== id)
    emit('revoked', id)
  } catch {
    showError(() => t('settings.modal.agentIntegrationRevokeFailed'))
  } finally {
    revokingId.value = null
  }
}

onMounted(refresh)
defineExpose({ refresh })
</script>

<style scoped>
.agent-token-action {
  min-height: 34px;
}

@media (max-width: 820px), (pointer: coarse) {
  .agent-token-action {
    min-height: 44px;
  }
}
</style>
