<template>
  <div class="catalog-list-state" :role="error ? 'alert' : 'status'">
    <span class="catalog-list-state-icon" :class="{ 'is-error': error }">
      <AlertTriangle v-if="error" :size="22" aria-hidden="true" />
      <slot v-else name="empty-icon">
        <Search :size="22" aria-hidden="true" />
      </slot>
    </span>
    <strong>{{
      t(
        error ? 'catalog.sectionUnavailableTitle' : 'management.memberNoResults'
      )
    }}</strong>
    <p>
      {{
        error
          ? errorMessage || t('catalog.sectionUnavailable')
          : query.trim()
            ? t('alertManagement.events.noResultsSearch', {
                query: query.trim()
              })
            : t('alertManagement.events.noResults')
      }}
    </p>
    <template v-if="error">
      <slot name="retry-action">
        <BaseButton :loading="loading" @click="$emit('retry')">
          <slot name="retry-icon" />
          {{ t('common.tryAgain') }}
        </BaseButton>
      </slot>
    </template>
    <BaseButton v-else variant="outline" @click="$emit('clear')">
      {{ t('management.memberClearFilters') }}
    </BaseButton>
  </div>
</template>

<script setup>
import { AlertTriangle, Search } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'

defineProps({
  error: Boolean,
  loading: Boolean,
  errorMessage: { type: String, default: '' },
  query: { type: String, default: '' }
})
defineEmits(['retry', 'clear'])
const { t } = useI18n()
</script>

<style scoped>
.catalog-list-state {
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.catalog-list-state-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
}
.catalog-list-state-icon.is-error {
  background: #fdeceb;
  color: #d4503f;
}
:global(:root[data-theme='dark'] .catalog-list-state-icon.is-error) {
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
}
.catalog-list-state strong {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.catalog-list-state p {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.catalog-list-state > button {
  margin-top: 4px;
}
@media (min-width: 768px) {
  .catalog-list-state > button {
    padding-right: 18px;
    padding-left: 18px;
  }
}
</style>
