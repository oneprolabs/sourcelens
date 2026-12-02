<template>
  <div>
    <section v-if="summaryPanelVisible" class="mb-4">
      <h3 class="mb-4 text-sm font-semibold text-gray-900">
        {{
          t(
            isDatasourceTask
              ? 'taskManagement.list.syncOverview'
              : 'taskManagement.list.conversionSummary'
          )
        }}
      </h3>
      <div
        class="overflow-hidden rounded-lg border border-gray-200 bg-white shadow-sm"
      >
        <div class="border-b border-gray-200 bg-gray-50 px-4 py-3">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 class="text-sm font-semibold text-gray-900">
                {{ t('taskManagement.list.currentProgress') }}
              </h3>
              <p class="mt-1 text-xs text-gray-500">
                {{ progressDescription || '-' }}
              </p>
            </div>
            <span
              class="rounded-md border px-2.5 py-1 text-xs font-semibold"
              :class="progressStatusClass"
            >
              {{ progressStatusLabel }}
            </span>
          </div>
          <div class="mt-3">
            <div
              class="flex items-center justify-between text-xs text-gray-500"
            >
              <span>
                {{
                  progressLabel ||
                  (isScanningProgress
                    ? t('taskManagement.list.scanTotalUnknown')
                    : '—')
                }}
              </span>
              <span
                v-if="progressPercent !== null"
                class="rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 font-semibold text-blue-800"
              >
                {{ n(progressPercent) }}%
              </span>
            </div>
            <div class="mt-1.5 h-2 overflow-hidden rounded-full bg-gray-100">
              <div
                v-if="progressPercent !== null"
                class="h-full rounded-full bg-blue-600 transition-all"
                :style="{ width: `${progressPercent}%` }"
              />
              <div
                v-else-if="isScanningProgress"
                class="h-full w-2/3 rounded-full bg-blue-500 animate-pulse"
              />
            </div>
          </div>
          <div v-if="isDatasourceTask" class="mt-3 grid gap-2 sm:grid-cols-3">
            <div
              v-for="phase in datasourcePhases"
              :key="phase.key"
              class="rounded-md border px-3 py-2"
              :class="phase.class"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-semibold">{{ phase.label }}</span>
                <StatusBadge :status="phase.status" />
              </div>
              <div class="mt-1 text-xs opacity-80">
                {{ phase.description }}
              </div>
            </div>
          </div>
        </div>

        <div class="space-y-4 p-4">
          <section v-if="syncStats.length" class="space-y-3">
            <div class="flex items-center justify-between gap-3">
              <h3 class="text-sm font-semibold text-gray-900">
                {{ t('taskManagement.list.syncSummary') }}
              </h3>
              <span class="text-xs text-gray-500">
                {{ t('taskManagement.list.files') }}:
                {{
                  formatMetric(syncSummary.files ?? syncSummary.documents ?? 0)
                }}
              </span>
            </div>
            <div class="space-y-3 rounded-md border border-gray-200 p-3">
              <div>
                <div class="mb-2 text-xs font-semibold uppercase text-gray-500">
                  {{ t('taskManagement.list.coreMetrics') }}
                </div>
                <div class="grid gap-2 sm:grid-cols-3">
                  <div
                    v-for="item in syncPrimaryStats"
                    :key="item.label"
                    class="min-h-14 rounded-md border px-3 py-2"
                    :class="[statToneClass(item.tone), statDetailClass(item)]"
                    :title="statDetailsTitle(item.details)"
                    @click="selectMetricDetail('sync', item)"
                  >
                    <div class="text-xs font-medium leading-4 opacity-75">
                      {{ item.label }}
                    </div>
                    <div class="mt-1 text-base font-semibold leading-5">
                      {{ formatMetric(item.value) }}
                    </div>
                  </div>
                </div>
              </div>
              <div v-if="syncSecondaryStats.length">
                <div class="mb-2 text-xs font-semibold uppercase text-gray-500">
                  {{ t('taskManagement.list.otherMetrics') }}
                </div>
                <div class="grid gap-2 sm:grid-cols-3">
                  <div
                    v-for="item in syncSecondaryStats"
                    :key="item.label"
                    class="min-h-12 rounded-md border border-gray-200 bg-gray-50 px-3 py-2"
                    :class="statDetailClass(item)"
                    :title="statDetailsTitle(item.details)"
                    @click="selectMetricDetail('sync', item)"
                  >
                    <div class="text-xs leading-4 text-gray-500">
                      {{ item.label }}
                    </div>
                    <div class="mt-0.5 text-sm font-semibold text-gray-900">
                      {{ formatMetric(item.value) }}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <section v-if="conversionSectionVisible" class="space-y-3">
            <div class="flex items-center justify-between gap-3">
              <h3
                v-if="isDatasourceTask"
                class="text-sm font-semibold text-gray-900"
              >
                {{ t('taskManagement.list.conversionSummary') }}
              </h3>
              <span class="text-xs text-gray-500">
                {{ t('taskManagement.list.estimatedTokens') }}:
                {{ formatMetric(conversionTokenCount) }}
              </span>
            </div>
            <div
              v-if="conversionNotice"
              class="rounded-md border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-600"
            >
              {{ conversionNotice }}
            </div>
            <div v-else class="space-y-3 rounded-md border border-gray-200 p-3">
              <div>
                <div class="mb-2 text-xs font-semibold uppercase text-gray-500">
                  {{ t('taskManagement.list.coreMetrics') }}
                </div>
                <div class="grid gap-2 sm:grid-cols-3">
                  <div
                    v-for="item in conversionPrimaryStats"
                    :key="item.label"
                    class="min-h-14 rounded-md border px-3 py-2"
                    :class="[statToneClass(item.tone), statDetailClass(item)]"
                    :title="statDetailsTitle(item.details)"
                    @click="selectMetricDetail('conversion', item)"
                  >
                    <div class="text-xs font-medium leading-4 opacity-75">
                      {{ item.label }}
                    </div>
                    <div class="mt-1 text-base font-semibold leading-5">
                      {{ formatMetric(item.value) }}
                    </div>
                  </div>
                </div>
              </div>
              <div v-if="conversionSecondaryStats.length">
                <div class="mb-2 text-xs font-semibold uppercase text-gray-500">
                  {{ t('taskManagement.list.modelAndCost') }}
                </div>
                <div class="grid gap-2 sm:grid-cols-3">
                  <div
                    v-for="item in conversionSecondaryStats"
                    :key="item.label"
                    class="min-h-12 rounded-md border border-gray-200 bg-gray-50 px-3 py-2"
                    :class="statDetailClass(item)"
                    :title="statDetailsTitle(item.details)"
                    @click="selectMetricDetail('conversion', item)"
                  >
                    <div class="text-xs leading-4 text-gray-500">
                      {{ item.label }}
                    </div>
                    <div class="mt-0.5 text-sm font-semibold text-gray-900">
                      {{ formatMetric(item.value) }}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <section
            v-if="selectedMetricDetail"
            class="rounded-md border border-gray-200 bg-gray-50"
          >
            <div
              class="flex items-center justify-between gap-3 border-b border-gray-200 px-3 py-2"
            >
              <div>
                <h3 class="text-sm font-semibold text-gray-900">
                  {{ selectedMetricDetail.label }}
                </h3>
                <p class="mt-0.5 text-xs text-gray-500">
                  {{
                    t('taskManagement.list.metricDetailsCount', {
                      count: selectedMetricDetail.items.length
                    })
                  }}
                </p>
              </div>
              <button
                type="button"
                class="text-xs font-medium text-gray-500 hover:text-gray-900"
                @click="selectedMetric = null"
              >
                {{ t('common.close') }}
              </button>
            </div>
            <div class="max-h-64 overflow-auto">
              <table class="min-w-full divide-y divide-gray-200 text-xs">
                <thead class="sticky top-0 bg-gray-100 text-gray-600">
                  <tr>
                    <th class="px-3 py-2 text-left font-semibold">
                      {{ t('taskManagement.list.itemName') }}
                    </th>
                    <th class="px-3 py-2 text-left font-semibold">
                      {{ t('taskManagement.list.resultFile') }}
                    </th>
                    <th class="px-3 py-2 text-left font-semibold">
                      {{ t('taskManagement.list.status') }}
                    </th>
                    <th class="px-3 py-2 text-left font-semibold">
                      {{ t('taskManagement.list.reason') }}
                    </th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-gray-200 bg-white">
                  <tr
                    v-for="item in selectedMetricDetail.items"
                    :key="`${item.status}-${item.path}-${item.reason}`"
                  >
                    <td class="px-3 py-2 font-medium text-gray-900">
                      {{ item.name || '-' }}
                    </td>
                    <td class="px-3 py-2 font-mono text-gray-600">
                      {{ item.path || '-' }}
                    </td>
                    <td class="px-3 py-2 text-gray-600">
                      {{ stepStatusText(item) || '-' }}
                    </td>
                    <td class="px-3 py-2 text-gray-600">
                      {{ item.reason || detailStatsText(item.stats) || '-' }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </div>

        <div
          v-if="extensionStats.length || conversionWarnings.length"
          class="border-t border-gray-200 px-4 py-3"
        >
          <div v-if="extensionStats.length">
            <h3 class="mb-2 text-xs font-semibold uppercase text-gray-500">
              {{ t('taskManagement.list.fileTypeStats') }}
            </h3>
            <div class="flex flex-wrap gap-2">
              <span
                v-for="item in extensionStats"
                :key="item.label"
                class="inline-flex items-center gap-2 rounded border border-gray-200 bg-gray-50 px-2.5 py-1 text-sm text-gray-700"
              >
                <span class="font-mono text-xs uppercase text-gray-500">
                  {{ item.label }}
                </span>
                <span class="font-semibold text-gray-900">
                  {{ formatMetric(item.value) }}
                </span>
              </span>
            </div>
          </div>
          <div
            v-if="conversionWarnings.length"
            class="mt-3 flex flex-wrap gap-2"
          >
            <span
              v-for="warning in conversionWarnings"
              :key="warning"
              class="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-xs font-medium text-amber-800"
            >
              {{ warning }}
            </span>
          </div>
        </div>
      </div>
    </section>

    <div v-if="isDatasourceTask && itemResults.length" class="mb-4">
      <button
        type="button"
        class="mb-4 flex w-full items-center justify-between gap-3 text-left"
        @click="changedItemsExpanded = !changedItemsExpanded"
      >
        <span class="flex items-center gap-2">
          <ChevronDown
            v-if="changedItemsExpanded"
            class="h-4 w-4 text-gray-500"
          />
          <ChevronRight v-else class="h-4 w-4 text-gray-500" />
          <span class="text-sm font-semibold text-gray-900">
            {{ t('taskManagement.list.changedItemDetails') }}
          </span>
        </span>
        <span class="text-xs text-gray-500">
          {{ itemResults.length }} {{ t('taskManagement.list.itemsUnit') }}
        </span>
      </button>
      <div
        v-if="changedItemsExpanded"
        class="overflow-hidden rounded-lg border border-gray-200"
      >
        <div class="max-h-72 overflow-auto">
          <table class="min-w-full divide-y divide-gray-200 text-sm">
            <thead class="sticky top-0 z-10 bg-gray-50 shadow-sm">
              <tr>
                <th class="px-3 py-2 text-left font-semibold text-gray-600">
                  {{ t('taskManagement.list.itemName') }}
                </th>
                <th class="px-3 py-2 text-left font-semibold text-gray-600">
                  {{ t('taskManagement.list.status') }}
                </th>
                <th class="px-3 py-2 text-left font-semibold text-gray-600">
                  {{ t('taskManagement.list.resultFile') }}
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-gray-200 bg-white">
              <tr
                v-for="item in itemResults"
                :key="`${item.token}-${item.status}-${item.timestamp}`"
              >
                <td class="px-3 py-2">
                  <div class="font-medium text-gray-900">
                    {{ item.item_name || item.token || '-' }}
                  </div>
                  <div class="font-mono text-xs text-gray-500">
                    {{ item.item_type || item.kind || '-' }}
                  </div>
                </td>
                <td class="px-3 py-2">
                  <StatusBadge :status="mapStepStatus(item.status)" />
                  <div
                    v-if="item.error"
                    class="mt-1 max-w-xs truncate text-xs text-red-700"
                    :title="taskFailureMessage(item.error, t)"
                  >
                    {{ taskFailureMessage(item.error, t) }}
                  </div>
                </td>
                <td class="px-3 py-2 font-mono text-xs text-gray-600">
                  {{ item.file || '-' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <button
      type="button"
      class="mb-4 flex w-full items-center justify-between gap-3 text-left"
      @click="detailStepsExpanded = !detailStepsExpanded"
    >
      <span class="flex items-center gap-2">
        <ChevronDown v-if="detailStepsExpanded" class="h-4 w-4 text-gray-500" />
        <ChevronRight v-else class="h-4 w-4 text-gray-500" />
        <span class="text-sm font-semibold text-gray-900">
          {{ t('taskManagement.list.detailedSteps') }}
        </span>
      </span>
      <span class="text-xs text-gray-500">
        {{ detailSteps.length }} {{ t('taskManagement.list.itemsUnit') }}
      </span>
    </button>
    <div
      v-if="detailStepsExpanded && detailSteps.length > 0"
      class="rounded-lg border border-gray-200 bg-gray-50 shadow-sm overflow-hidden"
    >
      <div class="max-h-96 overflow-y-auto divide-y divide-gray-200">
        <div
          v-for="(item, index) in detailSteps"
          :key="index"
          class="p-4 bg-white hover:bg-gray-50/80 transition-colors"
          :class="
            item.level === 'ERROR'
              ? 'border-l-4 border-l-red-500'
              : item.level === 'WARNING'
                ? 'border-l-4 border-l-amber-500'
                : ''
          "
        >
          <div class="flex items-start gap-3">
            <span
              class="flex-shrink-0 w-6 h-6 rounded-full bg-gray-200 text-gray-600 flex items-center justify-center text-xs font-semibold"
            >
              {{ index + 1 }}
            </span>
            <div class="flex-1 min-w-0">
              <div class="flex flex-wrap items-center gap-2 mb-1">
                <span
                  v-if="item.level"
                  class="inline-flex px-2 py-0.5 text-xs font-medium rounded"
                  :class="logLevelClass(item.level)"
                >
                  {{ logLevelLabel(item.level) }}
                </span>
                <span
                  v-if="item.step || item.name"
                  class="text-xs font-semibold text-gray-700"
                >
                  {{ stepNameLabel(item.step || item.name) }}
                </span>
                <span v-if="item.timestamp" class="text-xs text-gray-500">
                  {{ formatStepTime(item.timestamp) }}
                </span>
              </div>
              <p
                v-if="item.status || item.error || item.level"
                class="text-sm text-gray-800"
              >
                {{ stepStatusText(item) }}
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
    <p
      v-else-if="detailStepsExpanded"
      class="py-8 text-center text-sm text-gray-500 rounded-lg border border-gray-200 bg-gray-50"
    >
      {{ t('taskManagement.list.noStepsOrLogs') }}
    </p>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { format } from 'date-fns'
import { ChevronDown, ChevronRight } from '@lucide/vue'

import {
  datasourceConversionSummary,
  datasourceTaskKind,
  taskConversionReason,
  taskFailureMessage,
  taskMetricNumber,
  taskProgressMessage,
  taskSyncItemReason
} from '@/utils/taskFailureMessages'
import StatusBadge from '@/components/ui/StatusBadge.vue'

const props = defineProps({
  task: { type: Object, default: null }
})

const { n, t } = useI18n()

const changedItemsExpanded = ref(false)
const detailStepsExpanded = ref(false)
const selectedMetric = ref(null)

const metadata = computed(() => props.task?.metadata || {})

const detailSteps = computed(() => {
  const meta = metadata.value
  if (Array.isArray(meta.steps) && meta.steps.length > 0) {
    return meta.steps.map((s) => ({
      step: s.step ?? s.name,
      name: s.name ?? s.step,
      status: s.status,
      timestamp: s.timestamp ?? s.time,
      category: s.category,
      kind: s.kind,
      token: s.token,
      item_type: s.item_type,
      item_name: s.item_name,
      file: s.file,
      file_extension: s.file_extension,
      error: s.error_code || s.error || s.failure_reason || s.error_detail,
      summary: s.summary
    }))
  }
  if (Array.isArray(meta.logs) && meta.logs.length > 0) {
    return meta.logs.map((log) => ({
      level: log.level,
      error: ['ERROR', 'CRITICAL'].includes(log.level)
        ? log.error_code || log.exception || log.message
        : '',
      timestamp: log.timestamp
    }))
  }
  return []
})

const latestStep = computed(() => {
  if (!detailSteps.value.length) return null
  return detailSteps.value[detailSteps.value.length - 1]
})

const currentProgressText = computed(() => taskProgressMessage(props.task, t))

const progressPercent = computed(() => {
  const percent = taskMetricNumber(metadata.value.progress_percent)
  return percent === null ? null : Math.min(100, percent)
})

const progressDescription = computed(() => {
  if (isScanningProgress.value && !props.task?.error && !metadata.value.error) {
    const summary = syncSummary.value
    return t(scanningDescriptionKey.value, {
      scanned: formatMetric(
        summary.scanned ?? metadata.value.progress_current ?? 0
      ),
      folders: formatMetric(summary.folders ?? 0),
      skipped: formatMetric(summary.skipped ?? 0)
    })
  }
  return currentProgressText.value || progressLabel.value
})

const progressLabel = computed(() => {
  const meta = metadata.value
  const current = taskMetricNumber(meta.progress_current)
  const total = taskMetricNumber(meta.progress_total)
  if (current == null || total == null) return ''
  return `${n(current)}/${n(total)} ${t('taskManagement.list.itemsUnit')}`
})

const progressStatusKey = computed(() => {
  const status = String(props.task?.status || '').toUpperCase()
  if (['SUCCESS'].includes(status)) return 'completed'
  if (['FAILURE'].includes(status)) return 'failed'
  if (['REVOKED'].includes(status)) return 'cancelled'
  if (isTaskActive.value) return 'processing'
  return 'pending'
})

const progressStatusLabel = computed(() => {
  return t(`common.status.${progressStatusKey.value}`)
})

const progressStatusClass = computed(() => {
  const map = {
    completed: 'border-green-200 bg-green-50 text-green-800',
    failed: 'border-red-200 bg-red-50 text-red-800',
    cancelled: 'border-gray-200 bg-gray-100 text-gray-700',
    processing: 'border-blue-200 bg-blue-50 text-blue-800',
    pending: 'border-amber-200 bg-amber-50 text-amber-800'
  }
  return map[progressStatusKey.value] || map.pending
})

const taskKind = computed(() => datasourceTaskKind(props.task))
const isDatasourceTask = computed(() => taskKind.value === 'sync')

const datasourceSourceType = computed(() => {
  const meta = metadata.value
  const result = props.task?.result || {}
  if (meta.source_type) return String(meta.source_type).toLowerCase()
  const byType = syncSummary.value.by_type || result.by_type || {}
  if (byType.git != null) return 'git'
  if (byType.feishu != null) return 'feishu'
  return ''
})

const scanningPhaseLabel = computed(() => {
  if (datasourceSourceType.value === 'git') {
    return t('taskManagement.list.gitScanningPhase')
  }
  if (datasourceSourceType.value === 'feishu') {
    return t('taskManagement.list.feishuScanningPhase')
  }
  return t('taskManagement.list.scanningPhase')
})

const syncingPhaseLabel = computed(() => {
  if (datasourceSourceType.value === 'git') {
    return t('taskManagement.list.gitSyncingPhase')
  }
  if (datasourceSourceType.value === 'feishu') {
    return t('taskManagement.list.feishuSyncingPhase')
  }
  return t('taskManagement.list.syncSummary')
})

const scanningDescriptionKey = computed(() => {
  if (datasourceSourceType.value === 'git') {
    return 'taskManagement.list.gitScanningDescription'
  }
  if (datasourceSourceType.value === 'feishu') {
    return 'taskManagement.list.feishuScanningDescription'
  }
  return 'taskManagement.list.scanningDescription'
})

const isTaskActive = computed(() => {
  const status = String(props.task?.status || '').toUpperCase()
  return ['PENDING', 'RECEIVED', 'STARTED', 'RETRY'].includes(status)
})

const isScanningProgress = computed(() => {
  if (!isDatasourceTask.value || !isTaskActive.value) return false
  if (
    progressPercent.value !== null ||
    taskMetricNumber(metadata.value.progress_total) !== null
  ) {
    return false
  }
  const stepName = latestStep.value?.name || latestStep.value?.step
  const summary = syncSummary.value
  return (
    ['scan_folder', 'scan_progress'].includes(stepName) ||
    taskMetricNumber(summary.scanned) !== null
  )
})

const summaryPanelVisible = computed(() => {
  return (
    syncStats.value.length > 0 ||
    conversionStats.value.length > 0 ||
    extensionStats.value.length > 0
  )
})

const phaseToneClass = (status) => {
  const map = {
    success: 'border-green-200 bg-green-50 text-green-800',
    failed: 'border-red-200 bg-red-50 text-red-800',
    processing: 'border-blue-200 bg-blue-50 text-blue-800',
    cancelled: 'border-gray-200 bg-gray-100 text-gray-700',
    disabled: 'border-gray-200 bg-gray-100 text-gray-600',
    pending: 'border-gray-200 bg-white text-gray-600'
  }
  return map[status] || map.pending
}

const datasourcePhases = computed(() => {
  const syncDone = Object.keys(syncSummary.value).length > 0
  const conversionDone = Object.keys(conversionSummary.value).length > 0
  const terminalStatus = ['failed', 'cancelled'].includes(
    progressStatusKey.value
  )
    ? progressStatusKey.value
    : ''
  const scanStatus =
    syncDone || isScanningProgress.value
      ? 'success'
      : terminalStatus || 'pending'
  const syncStatus = isTaskActive.value
    ? 'processing'
    : syncDone
      ? summaryStatus(syncSummary.value.failed)
      : terminalStatus || 'pending'
  const conversionStatus = conversionDone
    ? summaryStatus(conversionSummary.value.failed)
    : !conversionEnabled.value
      ? 'disabled'
      : isTaskActive.value
        ? 'processing'
        : terminalStatus || 'pending'

  return [
    {
      key: 'scan',
      label: scanningPhaseLabel.value,
      description: `${t('taskManagement.list.scannedItems')} ${formatMetric(
        syncSummary.value.scanned ?? metadata.value.progress_current ?? 0
      )}`,
      status: scanStatus,
      class: phaseToneClass(scanStatus)
    },
    {
      key: 'sync',
      label: syncingPhaseLabel.value,
      description: `${t('taskManagement.list.changedItems')} ${formatMetric(
        syncSummary.value.changed ?? syncSummary.value.synced ?? 0
      )} · ${t('taskManagement.list.skippedItems')} ${formatMetric(
        syncSummary.value.skipped ?? 0
      )}`,
      status: syncStatus,
      class: phaseToneClass(syncStatus)
    },
    {
      key: 'conversion',
      label: t('taskManagement.list.conversionSummary'),
      description: `${t('taskManagement.list.convertedItems')} ${formatMetric(
        conversionSummary.value.converted ?? 0
      )} · ${t('taskManagement.list.conversionFailedItems')} ${formatMetric(
        conversionSummary.value.failed ?? 0
      )}`,
      status: conversionStatus,
      class: phaseToneClass(conversionStatus)
    }
  ]
})

const itemResults = computed(() => {
  if (!isDatasourceTask.value) return []
  if (syncChangedItems.value.length) {
    return syncChangedItems.value
  }
  return detailSteps.value.filter((step) =>
    ['item_done', 'item_failed'].includes(step.name || step.step)
  )
})

const syncChangedItems = computed(() => {
  return syncChangedItemDetails.value.map((item) => ({
    status: item.status === 'synced' ? 'done' : item.status || 'done',
    item_name: item.name || item.path || '-',
    item_type: item.extension || item.source_type || '-',
    file: item.path || '',
    token: item.path || item.name || '',
    timestamp: item.timestamp || ''
  }))
})

const syncChangedItemDetails = computed(() => {
  return syncMetricDetails('changed', {
    legacyItems: syncSummary.value.changed_items
  })
})

const syncStats = computed(() => {
  if (!isDatasourceTask.value) return []
  const summary = syncSummary.value
  const done = itemResults.value.filter((item) => item.status === 'done').length
  const failed = itemResults.value.filter(
    (item) => item.status === 'failed'
  ).length
  const skipped = itemResults.value.filter(
    (item) => item.name === 'item_skipped' || item.step === 'item_skipped'
  ).length
  return [
    {
      key: 'scanned',
      label: t('taskManagement.list.scannedItems'),
      value: summary.scanned ?? totalItemEvents.value,
      details: syncMetricDetails('scanned')
    },
    {
      key: 'changed',
      label: t('taskManagement.list.changedItems'),
      value: summary.changed ?? summary.synced ?? done,
      details: syncChangedItemDetails.value
    },
    {
      key: 'skipped',
      label: t('taskManagement.list.skippedItems'),
      value: summary.skipped ?? skipped,
      details: syncMetricDetails('skipped')
    },
    {
      key: 'success',
      label: t('taskManagement.list.successItems'),
      value: successCount(summary, done),
      details: syncMetricDetails('success')
    },
    {
      key: 'failed',
      label: t('taskManagement.list.failedItems'),
      value: summary.failed ?? failed,
      details: syncMetricDetails('failed')
    },
    {
      key: 'deleted',
      label: t('taskManagement.list.deletedItems'),
      value: summary.deleted ?? 0,
      details: syncMetricDetails('deleted')
    },
    {
      key: 'folders',
      label: t('taskManagement.list.folders'),
      value: summary.folders ?? 0,
      details: syncMetricDetails('folders')
    },
    {
      key: 'documents',
      label: t('taskManagement.list.documents'),
      value: summary.documents ?? 0,
      details: syncMetricDetails('documents')
    },
    {
      key: 'files',
      label: t('taskManagement.list.files'),
      value: summary.files ?? done,
      details: syncMetricDetails('files')
    }
  ]
})

const syncPrimaryStats = computed(() => {
  return syncStats.value.slice(0, 6).map((item) => ({
    ...item,
    tone: statToneByLabel(item.label)
  }))
})

const syncSecondaryStats = computed(() => syncStats.value.slice(6))

const syncSummary = computed(() => {
  return (
    metadata.value.sync_summary ||
    latestStep.value?.summary ||
    props.task?.result ||
    {}
  )
})

const conversionSummary = computed(
  () => datasourceConversionSummary(props.task) || {}
)

const conversionItemDetails = computed(() => {
  return metricDetails(conversionSummary.value, 'candidates', {
    legacyItems: conversionSummary.value.items
  })
})

const conversionItemsByStatus = computed(() => {
  const groups = {
    converted: [],
    skipped: [],
    failed: []
  }
  conversionItemDetails.value.forEach((item) => {
    if (groups[item.status]) {
      groups[item.status].push(item)
    }
  })
  return groups
})

const conversionOptions = computed(() => {
  return (
    conversionSummary.value.options ||
    metadata.value.conversion ||
    metadata.value.sync_policy?.conversion ||
    props.task?.result?.conversion_summary?.options ||
    {}
  )
})

const conversionEnabled = computed(() => {
  if (typeof metadata.value.conversion_enabled === 'boolean') {
    return metadata.value.conversion_enabled
  }
  const options = conversionOptions.value
  return Boolean(
    options.document === true ||
      options.image === true ||
      options.embedded_image === true
  )
})

const conversionSectionVisible = computed(() => {
  return (
    isDatasourceTask.value ||
    (['conversion', 'upload'].includes(taskKind.value) &&
      Object.keys(conversionSummary.value).length > 0)
  )
})

const conversionNotice = computed(() => {
  if (isDatasourceTask.value && !conversionEnabled.value) {
    return t('taskManagement.list.conversionDisabledNotice')
  }
  return ''
})

const conversionStats = computed(() => {
  if (!conversionSectionVisible.value) return []
  const summary = conversionSummary.value
  const cost = summary.cost || {}
  return [
    {
      key: 'candidates',
      label: t('taskManagement.list.conversionCheckedItems'),
      value: summary.candidates ?? summary.total ?? summary.converted ?? 0,
      details: conversionItemDetails.value
    },
    {
      key: 'converted',
      label: t('taskManagement.list.convertedItems'),
      value: summary.converted ?? summary.total ?? 0,
      details: metricDetails(summary, 'converted', {
        legacyItems: conversionItemsByStatus.value.converted
      })
    },
    {
      key: 'success',
      label: t('taskManagement.list.conversionSuccessItems'),
      value: summary.success ?? summary.succeeded ?? summary.converted ?? 0,
      details: metricDetails(summary, 'success', {
        legacyItems: conversionItemsByStatus.value.converted
      })
    },
    {
      key: 'failed',
      label: t('taskManagement.list.conversionFailedItems'),
      value: summary.failed ?? summary.errors ?? 0,
      details: metricDetails(summary, 'failed', {
        legacyItems: conversionItemsByStatus.value.failed
      })
    },
    {
      key: 'markdown',
      label: t('taskManagement.list.markdownItems'),
      value: summary.markdown ?? summary.markdown_files ?? 0,
      details: metricDetails(summary, 'markdown', {
        legacyItems: conversionItemsByStatus.value.converted
      })
    },
    {
      key: 'skipped',
      label: t('taskManagement.list.conversionUnchangedSkippedItems'),
      value: summary.skipped ?? 0,
      details: metricDetails(summary, 'skipped', {
        legacyItems: conversionItemsByStatus.value.skipped
      })
    },
    {
      key: 'images_recognized',
      label: t('taskManagement.list.imagesRecognized'),
      value: summary.images_recognized ?? 0,
      details: metricDetails(summary, 'images_recognized')
    },
    {
      key: 'images_skipped',
      label: t('taskManagement.list.imagesSkipped'),
      value: summary.images_skipped ?? 0,
      details: metricDetails(summary, 'images_skipped')
    },
    {
      key: 'embedded_images_total',
      label: t('taskManagement.list.embeddedImagesTotal'),
      value: summary.embedded_images_total ?? 0,
      details: metricDetails(summary, 'embedded_images_total')
    },
    {
      key: 'embedded_images_recognized',
      label: t('taskManagement.list.embeddedImagesRecognized'),
      value: summary.embedded_images_recognized ?? 0,
      details: metricDetails(summary, 'embedded_images_recognized')
    },
    {
      key: 'embedded_images_skipped',
      label: t('taskManagement.list.embeddedImagesSkipped'),
      value: summary.embedded_images_skipped ?? 0,
      details: metricDetails(summary, 'embedded_images_skipped')
    },
    {
      key: 'images_compressed',
      label: t('taskManagement.list.imagesCompressed'),
      value: summary.images_compressed ?? 0,
      details: metricDetails(summary, 'images_compressed')
    },
    {
      key: 'pdf_pages',
      label: t('taskManagement.list.pdfPages'),
      value: summary.pdf_pages ?? 0,
      details: metricDetails(summary, 'pdf_pages')
    },
    {
      key: 'pdf_scanned_pages',
      label: t('taskManagement.list.pdfScannedPages'),
      value: summary.pdf_scanned_pages ?? 0,
      details: metricDetails(summary, 'pdf_scanned_pages')
    },
    {
      key: 'pdf_images_recognized',
      label: t('taskManagement.list.pdfImagesRecognized'),
      value: summary.pdf_images_recognized ?? 0,
      details: metricDetails(summary, 'pdf_images_recognized')
    },
    {
      key: 'pdf_images_skipped',
      label: t('taskManagement.list.pdfImagesSkipped'),
      value: summary.pdf_images_skipped ?? 0,
      details: metricDetails(summary, 'pdf_images_skipped')
    },
    {
      key: 'pdf_rendered_pages',
      label: t('taskManagement.list.pdfRenderedPages'),
      value: summary.pdf_rendered_pages ?? 0,
      details: metricDetails(summary, 'pdf_rendered_pages')
    },
    {
      key: 'xlsx',
      label: t('taskManagement.list.xlsxItems'),
      value: summary.xlsx_files ?? 0,
      details: metricDetails(summary, 'xlsx_files')
    },
    {
      key: 'sheets',
      label: t('taskManagement.list.sheetItems'),
      value: summary.sheets ?? 0,
      details: metricDetails(summary, 'sheets')
    },
    {
      key: 'rows',
      label: t('taskManagement.list.rowItems'),
      value: summary.rows ?? 0,
      details: metricDetails(summary, 'rows')
    },
    {
      key: 'model_calls',
      label: t('taskManagement.list.modelCalls'),
      value: cost.model_calls ?? 0,
      details: metricDetails(summary, 'model_calls')
    },
    {
      key: 'estimated_tokens',
      label: t('taskManagement.list.estimatedTokens'),
      value: summary.estimated_tokens ?? cost.estimated_tokens ?? 0,
      details: metricDetails(summary, 'estimated_tokens')
    },
    {
      key: 'total_tokens',
      label: t('taskManagement.list.totalTokens'),
      value: cost.total_tokens ?? 0,
      details: metricDetails(summary, 'total_tokens')
    }
  ]
})

const selectedMetricDetail = computed(() => {
  if (!selectedMetric.value) return null
  const stats =
    selectedMetric.value.group === 'sync'
      ? syncStats.value
      : conversionStats.value
  const item = stats.find((entry) => entry.key === selectedMetric.value.key)
  if (!item || !hasStatDetails(item)) return null
  return {
    label: item.label,
    items: item.details
  }
})

const conversionPrimaryStats = computed(() => {
  return conversionStats.value.slice(0, 6).map((item) => ({
    ...item,
    tone: statToneByLabel(item.label)
  }))
})

const conversionSecondaryStats = computed(() => conversionStats.value.slice(6))

const conversionWarnings = computed(() => {
  const warnings = conversionSummary.value.warnings
  return Array.isArray(warnings)
    ? [
        ...new Set(
          warnings
            .filter(Boolean)
            .map((warning) => taskConversionReason(warning, t))
        )
      ]
    : []
})

const conversionTokenCount = computed(() => {
  const summary = conversionSummary.value
  const cost = summary.cost || {}
  return summary.estimated_tokens ?? cost.estimated_tokens ?? 0
})

const totalItemEvents = computed(() => {
  return detailSteps.value.filter((step) =>
    ['item_done', 'item_failed', 'item_skipped', 'item_started'].includes(
      step.name || step.step
    )
  ).length
})

const extensionStats = computed(() => {
  if (!isDatasourceTask.value) return []
  const fromSummary = syncSummary.value.by_extension || {}
  const counts = { ...fromSummary }
  if (!Object.keys(counts).length) {
    itemResults.value.forEach((item) => {
      const extension = normalizeExtension(
        item.file_extension || extensionFromPath(item.file)
      )
      counts[extension] = Number(counts[extension] || 0) + 1
    })
  }
  return Object.entries(counts)
    .map(([label, value]) => ({
      label: normalizeExtension(label),
      value: Number(value) || 0
    }))
    .filter((item) => item.value > 0)
    .sort((a, b) => b.value - a.value || a.label.localeCompare(b.label))
})

function successCount(summary, fallbackDone) {
  if (summary.success != null) return summary.success
  if (
    summary.documents != null ||
    summary.files != null ||
    summary.skipped != null
  ) {
    const counts = [summary.documents, summary.files, summary.skipped].map(
      (value) => taskMetricNumber(value ?? 0)
    )
    return counts.includes(null) ? null : counts.reduce((a, b) => a + b)
  }
  if (summary.synced != null) return summary.synced
  return fallbackDone
}

function formatMetric(value) {
  const number = taskMetricNumber(value)
  return number === null ? '—' : n(number)
}

function summaryStatus(failed) {
  const count = taskMetricNumber(failed ?? 0)
  if (count === null) return 'unknown'
  return count > 0 ? 'failed' : 'success'
}

function extensionFromPath(path) {
  const match = String(path || '').match(/\.([^.\\/]+)$/)
  return match ? match[1] : ''
}

function normalizeExtension(value) {
  return String(value || 'unknown')
    .replace(/^\./, '')
    .toLowerCase()
}

function statToneByLabel(label) {
  const failedLabels = [
    t('taskManagement.list.failedItems'),
    t('taskManagement.list.conversionFailedItems')
  ]
  const successLabels = [
    t('taskManagement.list.successItems'),
    t('taskManagement.list.conversionSuccessItems'),
    t('taskManagement.list.convertedItems')
  ]
  const warningLabels = [
    t('taskManagement.list.skippedItems'),
    t('taskManagement.list.deletedItems')
  ]
  if (failedLabels.includes(label)) return 'danger'
  if (successLabels.includes(label)) return 'success'
  if (warningLabels.includes(label)) return 'warning'
  return 'default'
}

function statToneClass(tone) {
  const map = {
    success: 'border-green-200 bg-green-50 text-green-900',
    danger: 'border-red-200 bg-red-50 text-red-900',
    warning: 'border-amber-200 bg-amber-50 text-amber-900',
    default: 'border-gray-200 bg-white text-gray-900'
  }
  return map[tone] || map.default
}

function hasStatDetails(item) {
  return Array.isArray(item?.details) && item.details.length > 0
}

function statDetailClass(item) {
  if (!hasStatDetails(item)) return ''
  return 'cursor-pointer transition hover:border-blue-300 hover:ring-1 hover:ring-blue-100'
}

function selectMetricDetail(group, item) {
  if (!hasStatDetails(item)) return
  const next = { group, key: item.key }
  if (
    selectedMetric.value?.group === next.group &&
    selectedMetric.value?.key === next.key
  ) {
    selectedMetric.value = null
    return
  }
  selectedMetric.value = next
}

function syncMetricDetails(key, options = {}) {
  return metricDetails(syncSummary.value, key, {
    ...options,
    reasonLabel: taskSyncItemReason
  })
}

function metricDetails(
  summary,
  key,
  { legacyItems, reasonLabel = taskConversionReason } = {}
) {
  const grouped = summary?.details?.[key]
  const items =
    Array.isArray(grouped) && grouped.length > 0 ? grouped : legacyItems
  return detailItemsFromArray(items, reasonLabel)
}

function detailItemsFromArray(items, reasonLabel) {
  if (!Array.isArray(items)) return []
  return items
    .map((item) => ({
      status: item.status || '',
      path: item.path || item.file || '',
      name: item.name || item.path || item.file || '',
      reason: reasonLabel(item.reason, t),
      extension: item.extension || extensionFromPath(item.path || item.file),
      stats: item.stats || {}
    }))
    .filter((item) => item.path || item.name)
}

function statDetailsTitle(details) {
  if (!Array.isArray(details) || details.length === 0) return ''
  const lines = details.slice(0, 20).map((item) => {
    const reason = item.reason ? ` (${item.reason})` : ''
    return `${item.path || item.name}${reason}`
  })
  if (details.length > lines.length) {
    lines.push(
      t('taskManagement.list.moreMetricDetails', {
        count: n(details.length - lines.length)
      })
    )
  }
  return lines.join('\n')
}

function detailStatsText(stats) {
  if (!stats || typeof stats !== 'object') return ''
  return [
    ['rowItems', stats.rows],
    ['sheetItems', stats.sheets],
    ['characterCount', stats.chars],
    ['imagesRecognized', stats.images_recognized],
    ['modelCalls', stats.cost?.model_calls],
    ['totalTokens', stats.cost?.total_tokens]
  ]
    .map(([key, value]) => [key, taskMetricNumber(value)])
    .filter(([, value]) => value !== null)
    .map(([key, value]) => `${t(`taskManagement.list.${key}`)}: ${n(value)}`)
    .join(' · ')
}

const logLevels = new Map([
  ['ERROR', ['error', 'bg-red-100 text-red-800']],
  ['WARNING', ['warning', 'bg-amber-100 text-amber-800']],
  ['INFO', ['info', 'bg-blue-100 text-blue-800']],
  ['DEBUG', ['debug', 'bg-gray-100 text-gray-600']],
  ['CRITICAL', ['critical', 'bg-red-200 text-red-900']]
])
const stepNames = new Set(['prepare', 'admission', 'dispatch', 'resume'])

function logLevelClass(level) {
  return logLevels.get(level)?.[1] || 'bg-gray-100 text-gray-700'
}

function logLevelLabel(level) {
  const key = logLevels.get(level)?.[0]
  return key
    ? t(`taskManagement.list.logLevels.${key}`)
    : t('common.status.unknown')
}

function formatStepTime(value) {
  if (value == null) return ''
  try {
    const date =
      typeof value === 'number' ? new Date(value * 1000) : new Date(value)
    if (Number.isNaN(date.getTime())) return ''
    return format(date, 'yyyy-MM-dd HH:mm:ss')
  } catch {
    return ''
  }
}

function stepNameLabel(name) {
  return stepNames.has(name)
    ? t(`taskManagement.list.stepNames.${name}`)
    : t('taskManagement.list.stepLabel')
}

function stepStatusText(item) {
  if (item.error) return taskFailureMessage(item.error, t)
  if (item.status) {
    const status = mapStepStatus(item.status)
    if (
      ['processing', 'success', 'failed', 'cancelled', 'pending'].includes(
        status
      )
    ) {
      return t(`common.status.${status}`)
    }
  }
  return ''
}

function mapStepStatus(status) {
  const m = {
    queued: 'pending',
    running: 'processing',
    done: 'success',
    failed: 'failed',
    skipped: 'cancelled'
  }
  return m[status] || status || 'pending'
}
</script>
