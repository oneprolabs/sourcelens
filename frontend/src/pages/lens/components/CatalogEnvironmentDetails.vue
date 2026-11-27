<template>
  <div class="catalog-environment-notice">
    <LockKeyhole :size="16" aria-hidden="true" />
    <span>{{ helpText }}</span>
  </div>
  <ul v-if="declarations.length" class="catalog-environment-list">
    <li v-for="item in declarations" :key="item.name">
      <div class="catalog-environment-name">
        {{ item.name
        }}<span v-if="item.required" class="text-danger-600"> *</span>
      </div>
      <p v-if="item.description">{{ item.description }}</p>
    </li>
  </ul>
  <p v-else class="text-sm text-ink-500">{{ emptyText }}</p>
  <BaseButton
    v-if="editable"
    class="catalog-environment-edit"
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
  declarations: { type: Array, default: () => [] },
  helpText: { type: String, required: true },
  emptyText: { type: String, required: true },
  editable: { type: Boolean, default: false }
})
defineEmits(['edit'])
const { t } = useI18n()
</script>

<style scoped>
.catalog-environment-notice {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 16px;
  padding: 10px 14px;
  border: 1px solid rgb(59 120 216 / 22%);
  border-radius: 8px;
  background: #e8f0fd;
  color: #3b78d8;
  font-size: 12.5px;
  line-height: 1.55;
}
.catalog-environment-notice svg {
  flex: none;
  margin-top: 2px;
}
:global(:root[data-theme='dark'] .catalog-environment-notice) {
  border-color: rgb(127 176 245 / 22%);
  background: rgb(127 176 245 / 14%);
  color: #7fb0f5;
}
.catalog-environment-list {
  display: grid;
  gap: 8px;
}
.catalog-environment-list li {
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.catalog-environment-name {
  color: var(--sl-text-primary);
  font-family: monospace;
  font-size: 12.5px;
}
.catalog-environment-list p {
  margin-top: 4px;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
}
.catalog-environment-edit {
  margin-top: 24px;
}
</style>
