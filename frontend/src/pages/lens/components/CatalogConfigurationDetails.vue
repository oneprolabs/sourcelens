<template>
  <div class="catalog-configuration-notice">
    <LockKeyhole :size="16" aria-hidden="true" />
    <span>{{ helpText }}</span>
  </div>
  <ul v-if="fields.length" class="catalog-configuration-fields">
    <li v-for="field in fields" :key="field.name">
      <div class="catalog-configuration-name">
        {{ field.label || field.name
        }}<template v-if="field.required">
          <span class="text-danger-600" aria-hidden="true"> *</span>
          <span class="sr-only"> ({{ t('common.required') }})</span>
        </template>
      </div>
      <p v-if="field.description">{{ field.description }}</p>
    </li>
  </ul>
  <p v-else class="catalog-configuration-empty">{{ emptyText }}</p>
  <BaseButton
    v-if="editable"
    class="catalog-configuration-edit"
    variant="outline"
    size="sm"
    @click="$emit('edit')"
  >
    <Pencil :size="14" aria-hidden="true" />
    {{ t('catalog.editEnvironmentVariables') }}
  </BaseButton>
</template>

<script setup>
import { LockKeyhole, Pencil } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'

defineProps({
  fields: { type: Array, required: true },
  helpText: { type: String, required: true },
  emptyText: { type: String, required: true },
  editable: { type: Boolean, default: false }
})
defineEmits(['edit'])
const { t } = useI18n()
</script>

<style scoped>
.catalog-configuration-notice {
  --configuration-info: #3b78d8;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 16px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--configuration-info) 22%, transparent);
  border-radius: 8px;
  background: #e8f0fd;
  color: var(--configuration-info);
  font-size: 12.5px;
  line-height: 1.55;
}
.catalog-configuration-notice svg {
  flex: none;
  margin-top: 2px;
}
.catalog-configuration-notice span {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
:global(:root[data-theme='dark'] .catalog-configuration-notice) {
  --configuration-info: #7fb0f5;
  background: rgb(127 176 245 / 14%);
}
.catalog-configuration-fields {
  display: grid;
  gap: 16px;
}
.catalog-configuration-fields li {
  min-width: 0;
  padding: 13px 0;
  border-bottom: 1px solid var(--sl-border-soft);
  color: var(--sl-text-primary);
  overflow-wrap: anywhere;
}
.catalog-configuration-name {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}
.catalog-configuration-fields p {
  font-size: 11.6667px;
  line-height: 19.6px;
  white-space: pre-wrap;
}
.catalog-configuration-empty {
  color: var(--sl-text-muted);
  font-size: 13px;
  line-height: 1.4;
}
.catalog-configuration-edit[data-ui-button] {
  height: 28px;
  min-height: 28px;
  margin-top: 26px;
  padding: 0 10px;
  border-color: var(--sl-border-strong);
  border-radius: 8px;
  font-size: 12.5px;
  line-height: 1;
}
@media (max-width: 820px), (pointer: coarse) {
  .catalog-configuration-edit[data-ui-button] {
    height: 44px;
    min-height: 44px;
  }
}
@media (max-width: 820px) {
  .catalog-configuration-empty {
    font-size: 12px;
  }
}
</style>
