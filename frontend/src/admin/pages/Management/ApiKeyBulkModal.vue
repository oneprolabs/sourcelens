<template>
  <ApiKeyExtensionDrawer
    v-if="!platform && action === 'extend'"
    v-model:days="days"
    :keys="keys"
    :busy="busy"
    :stale="stale"
    :error="error"
    :result="result"
    @close="close"
    @submit="save"
  />
  <BaseModal
    v-else
    :show="true"
    :title="
      result
        ? t(`${prefix}.resultTitle`)
        : t(
            `${prefix}.${platform && action === 'revoke' ? 'platformRevokeTitle' : `${action}Title`}`,
            { count: keys.length }
          )
    "
    :icon="result ? undefined : icons[action]"
    :icon-type="action === 'enable' ? 'success' : 'error'"
    :description-id="result ? undefined : 'api-key-bulk-description'"
    confirmation
    :close-on-backdrop="!busy"
    @close="close"
  >
    <template v-if="!result">
      <p id="api-key-bulk-description" class="confirmation-description">
        {{
          t(
            `${prefix}.${platform ? `platform${action}Hint` : `${action}Hint`}`,
            { count: keys.length }
          )
        }}
      </p>
      <p v-if="error" class="api-key-bulk-error" role="alert">{{ error }}</p>
      <ul class="api-key-bulk-list">
        <li v-for="key in keys" :key="key.uuid">
          {{ keyLabel(key) }}
        </li>
      </ul>
    </template>
    <div v-else role="status">
      <p class="confirmation-description">
        {{ t(`${prefix}.result`, result) }}
      </p>
      <ul v-if="result.skipped_items?.length" class="api-key-bulk-list">
        <li v-for="item in result.skipped_items" :key="item.uuid">
          <strong>{{ keyName(item.uuid) }}</strong>
          <p class="api-key-bulk-reason">
            {{ operationSkipMessage(item.reason, prefix, t) }}
          </p>
        </li>
      </ul>
    </div>
    <template #footer>
      <BaseButton
        ref="closeButton"
        variant="outline"
        :disabled="busy"
        @click="close"
      >
        {{ t(result || stale ? 'common.close' : 'common.cancel') }}
      </BaseButton>
      <BaseButton
        v-if="!result"
        ref="confirmButton"
        :variant="action === 'enable' ? 'primary' : 'danger'"
        class="api-key-bulk-confirm"
        :loading="busy"
        :disabled="busy || stale"
        @click="save"
      >
        {{
          t(
            platform && action === 'revoke'
              ? 'management.apiKeyForceRevoke'
              : `${prefix}.${action}`
          )
        }}
      </BaseButton>
    </template>
  </BaseModal>
</template>

<script setup>
import { Pause, Play, Trash2 } from '@lucide/vue'
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { bulkUpdateTenantApiKeys } from '@/api/tenant'
import { platformBulkApiKeyAction } from '@/api/platform'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import { operationSkipMessage } from '@/utils/operationSkipMessages'
import ApiKeyExtensionDrawer from './ApiKeyExtensionDrawer.vue'

const props = defineProps({
  action: { type: String, required: true },
  keys: { type: Array, required: true },
  platform: { type: Boolean, default: false }
})
const emit = defineEmits(['close', 'updated'])
const { t } = useI18n()
const prefix = 'management.apiKeyBulk'
const icons = { enable: Play, disable: Pause, revoke: Trash2 }
const days = ref(90)
const busy = ref(false)
const error = ref('')
const stale = ref(false)
const result = ref(null)
const confirmButton = ref(null)
const closeButton = ref(null)

function keyLabel(key) {
  return props.platform && key.tenant?.name
    ? `${key.tenant.name} · ${key.name}`
    : key.name
}

function keyName(uuid) {
  const key = props.keys.find((key) => key.uuid === uuid)
  return key ? keyLabel(key) : uuid
}

function close() {
  if (!busy.value) emit('close', stale.value)
}

async function save() {
  if (
    busy.value ||
    stale.value ||
    result.value ||
    !props.keys.length ||
    (props.platform && !['disable', 'revoke'].includes(props.action))
  )
    return
  busy.value = true
  error.value = ''
  try {
    const saveKeys = props.platform
      ? platformBulkApiKeyAction
      : bulkUpdateTenantApiKeys
    result.value = await saveKeys({
      action: props.action,
      keys: props.keys.map(({ uuid, updated_at }) => ({ uuid, updated_at })),
      ...(props.action === 'extend' ? { days: Number(days.value) } : {})
    })
    emit('updated', result.value)
  } catch (failure) {
    stale.value = [404, 409].includes(failure?.response?.status)
    error.value = t(
      stale.value ? `${prefix}.stale` : 'management.apiKeySaveFailed'
    )
  } finally {
    busy.value = false
  }
  if (props.action !== 'extend') {
    await nextTick()
    const target = result.value || stale.value ? closeButton : confirmButton
    target.value?.$el?.focus()
  }
}
</script>

<style scoped>
.api-key-bulk-list {
  max-height: 120px;
  margin-top: 13px;
  padding: 9px 11px;
  overflow: auto;
  overflow-wrap: anywhere;
  border-radius: 8px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-secondary);
  font-size: 12px;
  line-height: 1.8;
}
.api-key-bulk-list li + li {
  margin-top: 4px;
}
.api-key-bulk-reason {
  color: var(--sl-text-muted);
}
.api-key-bulk-error {
  margin-top: 10px;
  color: #ac382b;
  font-size: 13px;
}
.api-key-bulk-confirm {
  line-height: 1;
}
:global(:root[data-theme='dark'] .api-key-bulk-error) {
  color: #f2806f;
}
:global(:root[data-theme='dark'] .api-key-bulk-confirm[data-variant='danger']) {
  border-color: transparent;
  background: #f2806f;
  color: #17181c;
}
:global(:root[data-theme='dark'] .api-key-bulk-confirm:hover:not(:disabled)) {
  filter: brightness(1.08);
}
</style>
