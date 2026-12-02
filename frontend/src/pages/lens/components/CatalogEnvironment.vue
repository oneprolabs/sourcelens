<template>
  <div v-if="names.length" class="catalog-environment-list">
    <span v-for="name in names" :key="name" class="catalog-environment-name">
      {{ name }}
    </span>
  </div>
  <span v-else class="catalog-environment-empty">{{
    t('catalog.noConfiguration')
  }}</span>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({ declarations: { type: Array, default: () => [] } })
const { t } = useI18n()
const names = computed(() =>
  props.declarations
    .map((item) => (typeof item?.name === 'string' ? item.name.trim() : ''))
    .filter(Boolean)
)
</script>

<style scoped>
.catalog-environment-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.catalog-environment-name {
  display: inline-flex;
  align-items: center;
  min-height: 26px;
  max-width: 100%;
  padding: 0 10px;
  border-radius: 6px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
  font-family: monospace;
  font-size: 11.5px;
  overflow-wrap: anywhere;
}

.catalog-environment-empty {
  color: var(--sl-text-muted);
}
</style>
