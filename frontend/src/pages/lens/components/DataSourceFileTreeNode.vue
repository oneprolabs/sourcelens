<template>
  <li
    role="treeitem"
    tabindex="-1"
    class="group/file-entry focus-visible:outline-none"
    :data-file-entry-path="node.path"
    :aria-expanded="isDirectory ? expanded : undefined"
  >
    <div
      class="grid min-h-11 grid-cols-[minmax(0,1fr)] items-center px-2 group-focus-visible/file-entry:bg-surface-sunken min-[821px]:min-h-[30px] sm:grid-cols-[minmax(0,1fr)_56px_105px_110px] sm:gap-3"
    >
      <button
        v-if="isDirectory"
        type="button"
        class="flex min-h-11 min-w-0 items-center gap-1.5 rounded text-left text-xs font-medium text-ink-800 hover:text-primary-700 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary-500 min-[821px]:min-h-[30px]"
        :aria-expanded="expanded"
        :title="node.path"
        @click="toggle"
      >
        <ChevronRight
          class="h-3.5 w-3.5 shrink-0 text-ink-400 transition-transform"
          :class="expanded ? 'rotate-90' : ''"
          aria-hidden="true"
        />
        <FolderOpen
          v-if="expanded"
          class="h-4 w-4 shrink-0 text-warning-600"
          aria-hidden="true"
        />
        <Folder
          v-else
          class="h-4 w-4 shrink-0 text-warning-600"
          aria-hidden="true"
        />
        <span class="truncate">{{ node.name }}</span>
      </button>
      <div v-else class="min-w-0 py-1.5 pl-5 min-[821px]:py-0">
        <div class="flex min-w-0 items-center gap-2">
          <FileText class="h-4 w-4 shrink-0 text-ink-400" aria-hidden="true" />
          <span
            class="text-xs text-ink-800 [overflow-wrap:anywhere]"
            :title="node.path"
          >
            {{ node.name }}
          </span>
        </div>
        <div
          class="mt-0.5 flex min-w-0 flex-wrap gap-x-2 gap-y-1 pl-6 text-[11px] text-ink-500 sm:hidden"
        >
          <span>{{ node.file?.extension || emptyValue }}</span>
          <span>{{ syncLabel }}</span>
          <span class="truncate" :title="conversionHint">
            {{ conversionLabel }}
          </span>
        </div>
      </div>
      <span class="hidden text-xs text-ink-500 sm:block">
        {{ isDirectory ? emptyValue : node.file?.extension || emptyValue }}
      </span>
      <span class="hidden text-xs text-ink-700 sm:block">
        {{ syncLabel }}
      </span>
      <span
        class="hidden text-xs text-ink-700 sm:block"
        :title="conversionHint"
      >
        {{ conversionLabel }}
      </span>
    </div>
    <ul
      v-if="isDirectory && expanded"
      role="group"
      class="ml-4 border-l border-line"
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
import { ChevronRight, FileText, Folder, FolderOpen } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { taskConversionReason } from '@/utils/taskFailureMessages'
import { EMPTY_VALUE as emptyValue } from '../adminHelpers'
import DataSourceFilePagination from './DataSourceFilePagination.vue'

const props = defineProps({
  node: { type: Object, required: true },
  onToggle: { type: Function, default: null },
  onLoadMore: { type: Function, default: null }
})

const { t } = useI18n()

const expanded = ref(false)
const isDirectory = computed(() => props.node.type === 'directory')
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
