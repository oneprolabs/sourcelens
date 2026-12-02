<template>
  <div class="api-key-bulk-toolbar" :class="{ 'is-platform': platform }">
    <span class="api-key-selection-count">
      <button
        type="button"
        class="api-key-clear-selection"
        :aria-label="t('management.apiKeyBulk.clearSelection')"
        :disabled="disabled"
        @click="$emit('clear')"
      >
        <X :size="15" aria-hidden="true" />
      </button>
      {{ t('management.apiKeyBulk.selectionCount', { count }) }}
    </span>
    <span class="api-key-selection-divider" aria-hidden="true" />
    <div class="api-key-bulk-actions">
      <button
        v-for="action in platform ? platformActions : tenantActions"
        :key="action"
        type="button"
        class="api-key-bulk-action"
        :class="{ 'is-danger': action === 'revoke' }"
        :data-action="action"
        :disabled="disabled"
        @click="$emit('action', action)"
      >
        <component :is="icons[action]" :size="13" aria-hidden="true" />
        {{
          t(
            platform && action === 'revoke'
              ? 'management.apiKeyForceRevoke'
              : `management.apiKeyBulk.${action}`
          )
        }}
      </button>
    </div>
  </div>
</template>

<script setup>
import { Clock, Pause, Play, Trash2, X } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

defineProps({
  count: { type: Number, required: true },
  disabled: Boolean,
  platform: Boolean
})
defineEmits(['action', 'clear'])

const { t } = useI18n()
const icons = { enable: Play, disable: Pause, extend: Clock, revoke: Trash2 }
const tenantActions = ['enable', 'disable', 'extend', 'revoke']
const platformActions = ['disable', 'revoke']
</script>

<style scoped>
.api-key-bulk-toolbar {
  --key-bulk-danger: #d4503f;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--sl-border-default);
  background: var(--sl-brand-soft);
}
:global(:root[data-theme='dark'] .api-key-bulk-toolbar) {
  --key-bulk-danger: #f2806f;
}
.api-key-selection-count,
.api-key-bulk-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.api-key-selection-count {
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.api-key-selection-divider {
  width: 1px;
  height: 18px;
  flex: none;
  background: var(--sl-accent);
  opacity: 0.25;
}
.api-key-bulk-actions {
  flex-wrap: wrap;
  gap: 10px;
}
.api-key-clear-selection,
.api-key-bulk-action {
  display: inline-flex;
  height: 28px;
  align-items: center;
  justify-content: center;
  border: 1px solid transparent;
}
.api-key-clear-selection {
  width: 28px;
  flex: none;
  border-radius: 5px;
  color: var(--sl-text-muted);
}
.api-key-bulk-action {
  gap: 6px;
  padding: 0 10px;
  border-color: var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.api-key-bulk-action.is-danger {
  border-color: var(--key-bulk-danger);
  color: var(--key-bulk-danger);
}
.api-key-bulk-action svg {
  opacity: 0.75;
}
.api-key-clear-selection:hover:not(:disabled),
.api-key-bulk-action:hover:not(:disabled) {
  background: var(--sl-bg-hover);
}
.api-key-clear-selection:disabled,
.api-key-bulk-action:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
.api-key-bulk-toolbar:not(.is-platform) .api-key-bulk-actions {
  display: contents;
}
@media (max-width: 820px) {
  .api-key-bulk-toolbar {
    padding: 8px 14px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .api-key-clear-selection,
  .api-key-bulk-action {
    min-height: 44px;
    min-width: 44px;
  }
}
</style>
