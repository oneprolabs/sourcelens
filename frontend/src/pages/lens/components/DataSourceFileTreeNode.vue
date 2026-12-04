<template>
  <li
    role="treeitem"
    tabindex="-1"
    class="file-entry group/file-entry focus-visible:outline-none"
    :data-file-entry-path="node.path"
    :aria-expanded="isDirectory ? expanded : undefined"
  >
    <div
      class="file-entry-row grid min-h-11 grid-cols-[minmax(0,1fr)] items-center group-focus-visible/file-entry:bg-surface-sunken min-[821px]:min-h-[30px]"
      :class="{ 'px-2': !isDirectory }"
    >
      <button
        v-if="isDirectory"
        type="button"
        class="file-entry-directory file-entry-name col-span-full flex min-w-0 cursor-pointer items-center gap-[7px] rounded-[5px] px-2 text-left focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary-500"
        :aria-expanded="expanded"
        :title="node.path"
        @click="toggle"
      >
        <svg
          class="h-3.5 w-3.5 shrink-0 text-ink-400"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path
            d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"
          />
        </svg>
        <span class="min-w-0 [overflow-wrap:anywhere]">{{ node.name }}</span>
        <ChevronRight
          class="h-3.5 w-3.5 shrink-0 text-ink-400 transition-transform motion-reduce:transition-none"
          :class="expanded ? 'rotate-90' : ''"
          aria-hidden="true"
        />
      </button>
      <div v-else class="min-w-0 py-1.5 min-[821px]:py-0">
        <div class="flex min-w-0 flex-wrap items-center gap-x-[7px] gap-y-1">
          <div class="flex min-w-0 flex-[1_1_100px] items-center gap-[7px]">
            <svg
              class="h-3.5 w-3.5 shrink-0 text-ink-400"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M6 3h8l5 5v13H6zM14 3v5h5" />
            </svg>
            <span
              class="file-entry-name file-entry-filename min-w-0 [overflow-wrap:anywhere]"
              :title="node.path"
            >
              {{ node.name }}
            </span>
          </div>
          <span v-if="fileSize" class="file-entry-size file-entry-compact">{{
            fileSize
          }}</span>
        </div>
        <div
          class="file-entry-compact mt-0.5 flex min-w-0 flex-wrap gap-x-2 gap-y-1 pl-[21px] text-[11px] text-ink-500"
        >
          <span>{{ node.file?.extension || emptyValue }}</span>
          <span>{{ syncLabel }}</span>
          <span class="truncate" :title="conversionHint">
            {{ conversionLabel }}
          </span>
        </div>
      </div>
      <template v-if="!isDirectory">
        <span class="file-entry-column text-xs text-ink-500">
          {{ node.file?.extension || emptyValue }}
        </span>
        <span class="file-entry-column text-xs text-ink-700">
          {{ syncLabel }}
        </span>
        <span
          class="file-entry-column text-xs text-ink-700"
          :title="conversionHint"
        >
          {{ conversionLabel }}
        </span>
        <span v-if="fileSize" class="file-entry-size file-entry-column">{{
          fileSize
        }}</span>
      </template>
    </div>
    <ul
      v-if="isDirectory && expanded"
      role="group"
      class="ml-[17px] border-l border-line"
    >
      <DataSourceFileTreeNode
        v-for="child in node.children || []"
        :key="`${child.type}:${child.path}`"
        :node="child"
        :on-toggle="onToggle"
        :on-load-more="onLoadMore"
      />
      <li
        v-if="node.loading && !node.loaded && !node.error"
        class="px-4 py-2 text-xs text-ink-500"
        role="status"
      >
        {{ t('common.loading') }}
      </li>
      <li v-else-if="node.count || node.error" role="none">
        <DataSourceFilePagination
          :loaded="(node.children || []).length"
          :total="node.count"
          :has-more="node.hasMore"
          :loading="node.loading"
          :error="node.error"
          @load="onLoadMore?.(node, $event)"
        />
      </li>
      <li
        v-else-if="node.loaded && !(node.children || []).length"
        class="px-4 py-2 text-xs text-ink-500"
      >
        {{ t('lensAdmin.datasourceDetail.files.empty') }}
      </li>
    </ul>
  </li>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ChevronRight } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { taskConversionReason } from '@/utils/taskFailureMessages'
import { EMPTY_VALUE as emptyValue } from '../adminHelpers'
import DataSourceFilePagination from './DataSourceFilePagination.vue'

const props = defineProps({
  node: { type: Object, required: true },
  onToggle: { type: Function, default: null },
  onLoadMore: { type: Function, default: null }
})

const { locale, t } = useI18n()

const expanded = ref(false)
const isDirectory = computed(() => props.node.type === 'directory')
const fileSize = computed(() => {
  let bytes = props.node.file?.byte_size
  if (!Number.isSafeInteger(bytes) || bytes < 0) return ''

  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let unit = 0
  while (bytes >= 1024 && unit < units.length - 1) {
    bytes /= 1024
    unit++
  }
  const digits = unit === 0 ? 0 : unit < 3 ? 1 : 2
  const value = new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  }).format(bytes)
  return `${value} ${units[unit]}`
})
const syncLabel = computed(() =>
  statusLabel(props.node.file?.sync_status, {
    synced: 'syncSynced',
    missing: 'syncMissing',
    failed: 'syncFailed'
  })
)
const conversionLabel = computed(() =>
  statusLabel(props.node.file?.conversion_status, {
    success: 'conversionSuccess',
    failed: 'conversionFailed',
    skipped: 'conversionSkipped',
    not_converted: 'notConverted'
  })
)
const conversionHint = computed(
  () =>
    (!isDirectory.value &&
      taskConversionReason(props.node.file?.conversion_error, t)) ||
    undefined
)

function statusLabel(value, keys) {
  if (!value) return emptyValue
  if (!Object.hasOwn(keys, value)) return t('common.status.unknown')
  return t(`lensAdmin.datasourceDetail.files.${keys[value]}`)
}

function toggle() {
  const next = !expanded.value
  expanded.value = next
  if (next && !props.node.loaded && !props.node.loading) {
    props.onToggle?.(props.node)
  }
}
</script>

<style scoped>
.file-entry {
  container: knowledge-file-entry / inline-size;
}

.file-entry-column {
  display: none;
}

@media (min-width: 640px) {
  @container knowledge-file-entry (min-width: 520px) {
    .file-entry-row {
      grid-template-columns: minmax(0, 1fr) 56px 105px 110px 74px;
      gap: 12px;
    }

    .file-entry-column {
      display: block;
    }

    .file-entry-compact {
      display: none;
    }
  }
}

.file-entry-row {
  border-radius: 5px;
}

@media (hover: hover) {
  .file-entry-row:hover {
    background: var(--sl-bg-hover);
  }
}

.file-entry-name {
  color: var(--sl-text-secondary);
  font: 400 12.5px/1 var(--admin-font-family, system-ui, sans-serif);
  letter-spacing: 0.07px;
}

.file-entry-filename {
  line-height: 1.2;
}

.file-entry-size {
  margin-inline-start: auto;
  color: var(--sl-text-subtle);
  font:
    400 10.5px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
  letter-spacing: 0.07px;
  white-space: nowrap;
}

.file-entry-directory {
  min-height: 30px;
  padding-block: 4px;
}

@media (max-width: 820px), (any-pointer: coarse) {
  .file-entry-directory {
    min-height: 44px;
  }
}
</style>
