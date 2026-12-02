<template>
  <div role="status">
    <span class="sr-only">{{ t('common.loading') }}</span>
    <div
      v-for="index in 7"
      :key="index"
      class="catalog-skeleton-row"
      aria-hidden="true"
    >
      <span class="catalog-skeleton-block size-[30px]" />
      <span class="grid gap-1.5">
        <span class="catalog-skeleton-block h-3 w-3/5" />
        <span class="catalog-skeleton-block h-[9px] w-[35%]" />
      </span>
      <span class="catalog-skeleton-block h-3.5" />
      <span class="catalog-skeleton-block h-3.5" />
    </div>
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>

<style scoped>
.catalog-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
}
.catalog-skeleton-block {
  border-radius: 4px;
  background: linear-gradient(
      90deg,
      rgb(var(--sl-bg-selected-rgb)) 25%,
      var(--sl-bg-hover) 50%,
      rgb(var(--sl-bg-selected-rgb)) 75%
    )
    0 0 / 200% 100%;
}
.catalog-skeleton-row > .catalog-skeleton-block:first-child {
  border-radius: 6px;
}
@media (prefers-reduced-motion: no-preference) {
  .catalog-skeleton-block {
    animation: catalog-skeleton-shimmer 1.3s linear infinite;
  }
  @keyframes catalog-skeleton-shimmer {
    to {
      background-position: -200% 0;
    }
  }
}
</style>
