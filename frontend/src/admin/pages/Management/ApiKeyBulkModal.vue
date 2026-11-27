<template>
  <BaseModal
    :show="true"
    :title="
      platform
        ? result
          ? t(`${prefix}.platformResultTitle`)
          : t(`${prefix}.platform${action}Title`, { count: keys.length })
        : t(`${prefix}.${action}`)
    "
    :icon="
      platform && !result ? (action === 'revoke' ? Trash2 : Pause) : undefined
    "
    :confirmation="platform"
    :description-id="
      platform && !result ? 'platform-key-bulk-description' : undefined
    "
    :close-on-backdrop="!busy"
    @close="close"
  >
    <div v-if="!result" :class="{ 'space-y-4': !platform }">
      <p
        :id="platform ? 'platform-key-bulk-description' : undefined"
        :class="platform ? 'confirmation-description' : 'text-sm text-ink-600'"
      >
        {{
          t(
            `${prefix}.${platform ? `platform${action}Hint` : `${action}Hint`}`,
            { count: keys.length }
          )
        }}
      </p>
      <label v-if="action === 'extend'" class="block">
        <span class="mb-1 block text-sm font-medium text-ink-700">
          {{ t(`${prefix}.duration`) }}
        </span>
        <BaseSelect v-model="days" :disabled="busy || stale" class="form-input">
          <option :value="30">{{ t('management.apiKeyDays30') }}</option>
          <option :value="90">{{ t('management.apiKeyDays90') }}</option>
          <option :value="365">{{ t('management.apiKeyDays365') }}</option>
        </BaseSelect>
      </label>
      <ul
        :class="
          platform
            ? 'platform-key-bulk-list'
            : 'max-h-48 space-y-1 overflow-auto text-sm text-ink-700'
        "
      >
        <li v-for="key in keys" :key="key.uuid">
          {{ keyLabel(key) }}
        </li>
      </ul>
    </div>
    <div v-else class="space-y-3" role="status">
      <p
        :class="platform ? 'confirmation-description' : 'text-sm text-ink-700'"
      >
        {{ t(`${prefix}.result`, result) }}
      </p>
      <ul
        v-if="result.skipped_items?.length"
        :class="
          platform
            ? 'platform-key-bulk-list'
            : 'max-h-64 space-y-2 overflow-auto text-sm'
        "
      >
        <li
          v-for="item in result.skipped_items"
          :key="item.uuid"
          :class="{ 'rounded-md border border-line p-3': !platform }"
        >
          <strong>{{ keyName(item.uuid) }}</strong>
          <p
            :class="platform ? 'platform-key-bulk-reason' : 'mt-1 text-ink-600'"
          >
            {{ t(`${prefix}.${item.reason}`) }}
          </p>
        </li>
      </ul>
    </div>
    <p
      v-if="error"
      :class="
        platform ? 'platform-key-bulk-error' : 'mt-3 text-sm text-danger-700'
      "
      role="alert"
    >
      {{ error }}
    </p>
    <template #footer>
      <BaseButton
        v-if="platform"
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
        :variant="platform || action === 'revoke' ? 'danger' : 'primary'"
        :class="{ 'platform-key-bulk-confirm': platform }"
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
      <BaseButton
        v-if="!platform"
        variant="outline"
        :disabled="busy"
        @click="close"
      >
        {{ t(result || stale ? 'common.close' : 'common.cancel') }}
      </BaseButton>
    </template>
  </BaseModal>
</template>

<script setup>
import { Pause, Trash2 } from '@lucide/vue'
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { bulkUpdateTenantApiKeys } from '@/api/tenant'
import { platformBulkApiKeyAction } from '@/api/platform'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'

const props = defineProps({
  action: { type: String, required: true },
  keys: { type: Array, required: true },
  platform: { type: Boolean, default: false }
})
const emit = defineEmits(['close', 'updated'])
const { t } = useI18n()
const prefix = 'management.apiKeyBulk'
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
  if (props.platform) {
    await nextTick()
    const target = result.value || stale.value ? closeButton : confirmButton
    target.value?.$el?.focus()
  }
}
</script>

<style scoped>
.platform-key-bulk-list {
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
.platform-key-bulk-list li + li {
  margin-top: 4px;
}
.platform-key-bulk-reason {
  color: var(--sl-text-muted);
}
.platform-key-bulk-error {
  margin-top: 10px;
  color: #ac382b;
  font-size: 13px;
}
.platform-key-bulk-confirm {
  line-height: 1;
}
:global(:root[data-theme='dark'] .platform-key-bulk-error) {
  color: #f2806f;
}
:global(
  :root[data-theme='dark'] .platform-key-bulk-confirm[data-variant='danger']
) {
  border-color: transparent;
  background: #f2806f;
  color: #17181c;
}
:global(
  :root[data-theme='dark'] .platform-key-bulk-confirm:hover:not(:disabled)
) {
  filter: brightness(1.08);
}
</style>
