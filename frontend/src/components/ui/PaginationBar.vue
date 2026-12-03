<template>
  <div
    v-if="prototype && total > 0"
    class="admin-prototype-pagination"
    :class="{ 'admin-pagination-numbered': numbered }"
  >
    <span>
      <i18n-t v-if="numbered" keypath="common.pagination.total" scope="global">
        <template #total>
          <strong>{{ n(total) }}</strong>
        </template>
      </i18n-t>
      <template v-else>{{ t('common.pagination.total', { total }) }}</template>
      <slot name="summary" />
    </span>
    <nav
      v-if="numbered && normalizedTotalPages > 1"
      class="admin-page-nav"
      :class="{ 'admin-page-nav-wide': normalizedTotalPages > 4 }"
      :aria-label="t('common.pagination.navigation')"
    >
      <button
        type="button"
        class="admin-page-button"
        :disabled="currentPage <= 1"
        :aria-label="t('common.pagination.previous')"
        @click="stepNumberedPage($event, currentPage - 1)"
      >
        <ChevronLeft :size="14" aria-hidden="true" />
      </button>
      <template v-for="page in numberedPages" :key="page">
        <button
          v-if="typeof page === 'number'"
          type="button"
          class="admin-page-button"
          :class="{ 'admin-page-distant': Math.abs(page - currentPage) > 1 }"
          :aria-current="page === currentPage ? 'page' : undefined"
          :aria-label="t('common.pagination.goToPage', { page })"
          @click="$emit('update:currentPage', page)"
        >
          {{ n(page) }}
        </button>
        <span v-else class="admin-page-ellipsis" aria-hidden="true">…</span>
      </template>
      <button
        type="button"
        class="admin-page-button"
        :disabled="currentPage >= normalizedTotalPages"
        :aria-label="t('common.pagination.next')"
        @click="stepNumberedPage($event, currentPage + 1)"
      >
        <ChevronRight :size="14" aria-hidden="true" />
      </button>
    </nav>
    <div class="admin-pagination-controls">
      <template v-if="!numbered && normalizedTotalPages > 1">
        <BaseButton
          variant="ghost"
          size="sm"
          :disabled="currentPage <= 1"
          :aria-label="t('common.pagination.previous')"
          @click="$emit('prev')"
          ><ChevronLeft :size="14" aria-hidden="true"
        /></BaseButton>
        <span>{{ currentPage }} / {{ normalizedTotalPages }}</span>
        <BaseButton
          variant="ghost"
          size="sm"
          :disabled="currentPage >= normalizedTotalPages"
          :aria-label="t('common.pagination.next')"
          @click="$emit('next')"
          ><ChevronRight :size="14" aria-hidden="true"
        /></BaseButton>
      </template>
      <BaseSelect
        :model-value="pageSize"
        :aria-label="
          numbered ? numberedSizeLabel : t('common.pagination.itemsPerPage')
        "
        :title="numbered ? numberedSizeLabel : undefined"
        :menu-min-width="144"
        :full-width="false"
        size="sm"
        @update:model-value="updatePageSize"
      >
        <template v-if="numbered" #selected="{ option }">
          <span class="admin-page-size-full">{{ option?.label }}</span>
          <span class="admin-page-size-compact">{{ n(pageSize) }}</span>
        </template>
        <option v-for="size in pageSizeOptions" :key="size" :value="size">
          {{ t('common.pagination.size', { size }) }}
        </option>
      </BaseSelect>
    </div>
  </div>
  <div
    v-else-if="total > 0"
    class="mt-4 flex flex-shrink-0 flex-col items-start justify-between gap-4 border-t border-line pt-4 md:flex-row md:items-center"
  >
    <div class="text-sm font-medium text-theme-secondary">
      {{ t('common.pagination.showing', showing) }}
    </div>
    <div
      class="flex w-full flex-col gap-3 md:w-auto md:flex-row md:items-center"
    >
      <div class="flex items-center gap-3">
        <label class="text-sm text-theme-secondary">
          {{ t('common.pagination.itemsPerPage') }}:
        </label>
        <BaseSelect
          :model-value="pageSize"
          class="min-w-[4.5rem]"
          :full-width="false"
          size="sm"
          @update:model-value="updatePageSize"
        >
          <option v-for="size in pageSizeOptions" :key="size" :value="size">
            {{ size }}
          </option>
        </BaseSelect>
      </div>
      <div
        class="grid w-full grid-cols-[2.75rem_1fr_2.75rem] items-center gap-2 md:flex md:w-auto md:gap-3"
      >
        <BaseButton
          variant="outline"
          size="sm"
          :disabled="currentPage <= 1"
          :title="t('common.pagination.previous')"
          @click="$emit('prev')"
        >
          <svg
            class="h-4 w-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M15 19l-7-7 7-7"
            />
          </svg>
          <span class="sr-only">{{ t('common.pagination.previous') }}</span>
        </BaseButton>
        <span
          class="inline-flex min-h-11 items-center justify-center rounded-md border border-line bg-surface-sunken px-3 py-1.5 text-sm font-semibold text-theme-secondary md:min-h-0"
        >
          {{
            t('common.pagination.page', {
              current: currentPage,
              total: normalizedTotalPages
            })
          }}
        </span>
        <BaseButton
          variant="outline"
          size="sm"
          :disabled="currentPage >= normalizedTotalPages"
          :title="t('common.pagination.next')"
          @click="$emit('next')"
        >
          <svg
            class="h-4 w-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M9 5l7 7-7 7"
            />
          </svg>
          <span class="sr-only">{{ t('common.pagination.next') }}</span>
        </BaseButton>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import BaseButton from './BaseButton.vue'
import BaseSelect from './BaseSelect.vue'

const props = defineProps({
  prototype: { type: Boolean, default: false },
  numbered: { type: Boolean, default: false },
  currentPage: { type: Number, required: true },
  pageSize: { type: Number, required: true },
  total: { type: Number, required: true },
  pageSizeOptions: {
    type: Array,
    default: () => [10, 20, 50, 100]
  }
})

const emit = defineEmits([
  'update:pageSize',
  'update:currentPage',
  'prev',
  'next',
  'page-size-change'
])
const { t, n } = useI18n()
const numberedSizeLabel = computed(
  () => `${t('common.pagination.itemsPerPage')}: ${n(props.pageSize)}`
)

const normalizedTotalPages = computed(() =>
  Math.max(1, Math.ceil(props.total / props.pageSize))
)

const numberedPages = computed(() => {
  const last = normalizedTotalPages.value
  if (last <= 7) return Array.from({ length: last }, (_, index) => index + 1)

  const firstNeighbor = Math.max(2, props.currentPage - 1)
  const lastNeighbor = Math.min(last - 1, props.currentPage + 1)
  const pages = [1]
  if (firstNeighbor > 2) pages.push('leading-gap')
  for (let page = firstNeighbor; page <= lastNeighbor; page++) pages.push(page)
  if (lastNeighbor < last - 1) pages.push('trailing-gap')
  pages.push(last)
  return pages
})

const showing = computed(() => ({
  from: props.total === 0 ? 0 : (props.currentPage - 1) * props.pageSize + 1,
  to: Math.min(props.currentPage * props.pageSize, props.total),
  total: props.total
}))

async function stepNumberedPage(event, page) {
  const button = event.currentTarget
  const wasFocused = document.activeElement === button
  emit('update:currentPage', page)

  if (!wasFocused) return
  await nextTick()
  if (
    button.disabled &&
    button.isConnected &&
    [button, document.body].includes(document.activeElement)
  ) {
    button.closest('nav')?.querySelector('[aria-current="page"]')?.focus()
  }
}

function updatePageSize(value) {
  emit('update:pageSize', Number(value))
  emit('page-size-change')
}
</script>

<style scoped>
.admin-pagination-numbered {
  line-height: 1;
}
.admin-pagination-numbered strong {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.admin-page-nav {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.admin-page-button,
.admin-page-ellipsis {
  display: inline-flex;
  justify-content: center;
  align-items: center;
  min-width: 28px;
  height: 28px;
  padding-inline: 6px;
  border: 1px solid transparent;
  border-radius: 5px;
  color: var(--sl-text-muted);
  font:
    500 12px/1 ui-monospace,
    monospace;
}
.admin-page-button:not(:disabled):hover {
  background: var(--sl-bg-hover);
}
.admin-page-button[aria-current='page'] {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
  font-weight: 600;
}
.admin-pagination-touch-layout .admin-page-button,
.admin-pagination-touch-layout .admin-page-ellipsis {
  color: inherit;
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}
:global(:root[data-theme='dark'] .admin-pagination-touch-layout) {
  --pagination-active-background: rgb(132 157 247 / 15%);
  --pagination-active-color: #aebdfb;
}
.admin-pagination-touch-layout .admin-page-button[aria-current='page'] {
  background: var(--pagination-active-background, #eff3ff);
  color: var(--pagination-active-color, #4a68d8);
}
.admin-page-button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 1px;
}
.admin-page-button:disabled,
.admin-page-ellipsis {
  opacity: 0.35;
}
.admin-pagination-numbered
  :deep(.admin-pagination-controls button[role='combobox']) {
  border-radius: 8px;
}
.admin-page-size-compact {
  display: none;
}
@media (min-width: 821px) {
  .admin-pagination-numbered {
    padding-block: 12px;
    font-size: 13px;
  }
  .admin-pagination-numbered.admin-pagination-touch-layout {
    padding-block: 9px;
  }
}
@media (any-pointer: coarse) {
  .admin-pagination-touch-layout {
    column-gap: 8px;
  }
  .admin-pagination-touch-layout .admin-page-button {
    min-width: 44px;
    height: 44px;
  }
}
@media (max-width: 820px) {
  .admin-pagination-touch-layout :deep([role='combobox']) {
    min-width: 44px;
  }
}
@media (max-width: 820px) and (any-pointer: coarse) {
  .admin-page-button {
    min-width: 44px;
    height: 44px;
  }
}
@media (max-width: 360px) {
  .admin-page-nav-wide .admin-page-distant,
  .admin-page-nav-wide .admin-page-ellipsis {
    display: none;
  }
}
@media (max-width: 560px) {
  .admin-pagination-numbered {
    column-gap: 4px;
  }
  .admin-page-size-full {
    display: none;
  }
  .admin-page-size-compact {
    display: inline;
  }
  .admin-pagination-numbered
    :deep(.admin-pagination-controls button[role='combobox']) {
    padding-inline: 5px 16px;
  }
  .admin-pagination-numbered
    :deep(.admin-pagination-controls button[role='combobox'] > svg) {
    right: 3px;
    width: 12px;
    height: 12px;
  }
}
@media (max-width: 560px) and (any-pointer: coarse) {
  .admin-page-distant,
  .admin-page-ellipsis {
    display: none;
  }
  .admin-pagination-numbered
    :deep(.admin-pagination-controls button[role='combobox']) {
    min-width: 44px;
  }
}
</style>
