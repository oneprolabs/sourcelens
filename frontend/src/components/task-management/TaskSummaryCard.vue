<template>
  <div
    class="rounded-md border border-line bg-surface p-4 shadow-sm"
    data-testid="task-summary-card"
  >
    <div class="mb-3 flex flex-wrap items-center gap-3">
      <StatusBadge v-if="showStatus" :status="statusKey" />
      <div v-if="hasProgress" class="flex items-center gap-2">
        <div class="h-1.5 w-32 overflow-hidden rounded-full bg-surface-sunken">
          <div
            class="h-full rounded-full bg-primary-500 transition-all"
            :style="{ width: progressWidth }"
          />
        </div>
        <span class="font-mono text-xs text-ink-600">{{ progressValue }}%</span>
      </div>
      <span v-if="progressText" class="text-xs text-ink-600">
        {{ progressText }}
      </span>
    </div>

    <div
      v-if="showStats && syncStats.length"
      class="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4"
    >
      <div
        v-for="item in syncStats"
        :key="item.label"
        class="rounded border border-line bg-surface-sunken px-3 py-2"
      >
        <div
          class="text-[10px] font-medium uppercase tracking-wider text-ink-500"
        >
          {{ item.label }}
        </div>
        <div class="mt-0.5 text-base font-semibold text-ink-900">
          {{ item.value }}
        </div>
      </div>
    </div>

    <div
      v-if="errorText"
      class="rounded border border-red-200 bg-red-50 p-2 text-xs text-red-700"
    >
      <span class="font-semibold">{{ t('taskManagement.list.error') }}:</span>
      <span class="ml-1 break-words">{{ errorText }}</span>
    </div>

    <div class="mt-3 flex justify-end">
      <a
        v-if="taskId && isPlatformAdmin(userStore.user)"
        :href="`/management/platform/tasks/list?execution_id=${taskId}`"
        target="_blank"
        rel="noopener"
        class="text-xs font-medium text-primary-600 hover:text-primary-700 hover:underline"
      >
        {{ t('lensAdmin.datasourceDetail.details.openInTaskManager') }} →
      </a>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useUserStore } from '@/store/user'
import { isPlatformAdmin } from '@/utils/platformAccess'
import { useI18n } from 'vue-i18n'
import {
  taskFailureMessage,
  taskProgressMessage
} from '@/utils/taskFailureMessages'
import StatusBadge from '@/components/ui/StatusBadge.vue'

const props = defineProps({
  task: { type: Object, default: null },
  showStatus: { type: Boolean, default: true },
  showStats: { type: Boolean, default: true }
})

const { t } = useI18n()
const userStore = useUserStore()

const STATUS_MAP = {
  PENDING: 'pending',
  STARTED: 'processing',
  SUCCESS: 'success',
  FAILURE: 'failed',
  RETRY: 'processing',
  REVOKED: 'cancelled'
}

function readField(obj, path) {
  if (!obj) return undefined
  return path.split('.').reduce((acc, k) => (acc == null ? acc : acc[k]), obj)
}

const taskId = computed(() => props.task?.id ?? null)
const statusKey = computed(() => {
  const s = props.task?.status
  if (!s) return 'pending'
  return Object.hasOwn(STATUS_MAP, s) ? STATUS_MAP[s] : 'unknown'
})
const progressValue = computed(() => {
  const v = readField(props.task, 'metadata.progress_percent')
  if (v == null) return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
})
const hasProgress = computed(() => progressValue.value != null)
const progressWidth = computed(() => {
  const n = progressValue.value
  if (n == null) return '0%'
  return `${Math.max(0, Math.min(100, n))}%`
})
const errorText = computed(() =>
  taskFailureMessage(props.task?.error || props.task?.metadata?.error, t)
)
const progressText = computed(() =>
  errorText.value ? '' : taskProgressMessage(props.task, t)
)
const itemResults = computed(() => {
  const steps = readField(props.task, 'metadata.steps')
  const logs = readField(props.task, 'metadata.logs')
  const list =
    Array.isArray(steps) && steps.length > 0
      ? steps
      : Array.isArray(logs)
        ? logs
        : []
  return list.filter((entry) =>
    ['item_done', 'item_failed'].includes(entry.name || entry.step)
  )
})

const syncStats = computed(() => {
  const m = readField(props.task, 'metadata') || {}
  if (!m.sync_summary && !m.type && !itemResults.value.length) return []
  const summary = m.sync_summary || {}
  const done = itemResults.value.filter((it) => it.status === 'done').length
  const failed = itemResults.value.filter((it) => it.status === 'failed').length
  return [
    {
      label: t('lensAdmin.datasourceDetail.details.statSuccess'),
      value: summary.documents ?? done
    },
    {
      label: t('lensAdmin.datasourceDetail.details.statFailed'),
      value: summary.failed ?? failed
    },
    {
      label: t('lensAdmin.datasourceDetail.details.statFolders'),
      value: summary.folders ?? 0
    },
    {
      label: t('lensAdmin.datasourceDetail.details.statFiles'),
      value: summary.files ?? done
    }
  ]
})
</script>
