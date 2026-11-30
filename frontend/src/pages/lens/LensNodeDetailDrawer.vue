<template>
  <BaseDrawer
    :show="show"
    :title="node?.name || t('lensAdmin.detail.title')"
    :subtitle="nodeSubtitle"
    panel-class="lensnode-drawer lensnode-detail-drawer"
    @close="$emit('close')"
  >
    <template #tabs>
      <div
        class="node-detail-tabs"
        role="tablist"
        :aria-label="t('lensAdmin.detail.title')"
      >
        <button
          v-for="tab in detailTabs"
          :id="`node-detail-tab-${tab.value}`"
          :key="tab.value"
          type="button"
          role="tab"
          :aria-selected="activeTab === tab.value"
          :aria-controls="`node-detail-panel-${tab.value}`"
          :tabindex="activeTab === tab.value ? 0 : -1"
          @click="activeTab = tab.value"
          @keydown.left.prevent="switchTab(-1)"
          @keydown.right.prevent="switchTab(1)"
          @keydown.home.prevent="focusTab(0)"
          @keydown.end.prevent="focusTab(detailTabs.length - 1)"
        >
          {{ tab.label }}
          <span v-if="tab.count != null" class="node-detail-tab-count">{{
            tab.count
          }}</span>
        </button>
      </div>
    </template>
    <div
      v-if="node && activeTab === 'overview'"
      id="node-detail-panel-overview"
      role="tabpanel"
      aria-labelledby="node-detail-tab-overview"
      class="space-y-6"
    >
      <section class="node-overview" data-testid="lensnode-overview">
        <h3>{{ t('lensAdmin.columns.status') }}</h3>
        <dl>
          <dt>{{ t('lensAdmin.columns.runtimeStatus') }}</dt>
          <dd>
            <StatusBadge
              class="node-overview-status"
              :data-status="runtimeStatus"
              :status="runtimeStatus"
            />
          </dd>
          <template
            v-if="['pending', 'rejected'].includes(node.enrollment_status)"
          >
            <dt>{{ t('lensAdmin.columns.enrollment') }}</dt>
            <dd>
              {{ t(`tenantSetup.nodeSelection.${node.enrollment_status}`) }}
            </dd>
          </template>
          <dt>{{ t('lensAdmin.pages.lensnodes.visibility') }}</dt>
          <dd v-if="node.visibility?.kind === 'shared'">
            {{
              t('lensAdmin.pages.lensnodes.grantedTenants', {
                count: node.visibility.tenant_count
              })
            }}
          </dd>
          <dd v-else-if="node.visibility?.kind === 'private'">
            {{
              t('lensAdmin.pages.lensnodes.privateTenant', {
                name: node.visibility.tenant_name
              })
            }}
          </dd>
          <dd v-else-if="node.visibility?.kind === 'pending'">
            {{ t('lensAdmin.detail.visibilityDenied') }}
          </dd>
          <dd v-else>{{ t('lensAdmin.detail.notReported') }}</dd>
          <dt>{{ t('lensAdmin.pages.lensnodes.runtimeVersionLabel') }}</dt>
          <dd class="node-overview-mono">
            {{ node.agent_version || t('lensAdmin.detail.notReported') }}
          </dd>
          <dt>{{ t('lensAdmin.columns.workload') }}</dt>
          <dd class="node-overview-mono">
            {{ formatOperationMetric(node.active_run_count) }} /
            {{ formatOperationMetric(node.queued_run_count) }}
          </dd>
          <dt>{{ t('lensAdmin.columns.heartbeat') }}</dt>
          <dd>
            <time
              :datetime="node.last_heartbeat_at || undefined"
              :title="formatDateTime(node.last_heartbeat_at)"
              >{{ heartbeat }}</time
            >
          </dd>
        </dl>
      </section>

      <LensNodeLoadHistory class="load-history-section" :node="node" />

      <section class="space-y-3" data-testid="lensnode-resources">
        <h3 class="text-sm font-semibold text-ink-900">
          {{ t('lensAdmin.detail.resources') }}
        </h3>
        <div class="grid grid-cols-3 gap-2">
          <div
            v-for="item in resourceCards"
            :key="item.key"
            class="rounded-lg border border-line bg-surface-sunken px-2 py-3 text-center"
          >
            <component :is="item.icon" class="mx-auto h-4 w-4 text-brand-600" />
            <div class="mt-1 truncate text-sm font-semibold text-ink-900">
              {{ item.value }}
            </div>
            <div class="mt-0.5 text-[11px] text-ink-500">{{ item.label }}</div>
          </div>
        </div>
      </section>

      <section
        v-if="supportedTasks.length"
        class="space-y-3"
        data-testid="lensnode-capabilities"
      >
        <h3 class="text-sm font-semibold text-ink-900">
          {{ t('lensAdmin.detail.supportedTasks') }}
        </h3>
        <div class="flex flex-wrap gap-1.5">
          <span
            v-for="task in supportedTasks"
            :key="task"
            class="rounded border border-primary-200 bg-primary-50 px-2 py-1 text-xs text-primary-700"
          >
            {{ taskLabel(task) }}
          </span>
        </div>
      </section>

      <section
        v-if="activeDatasourceOperations.length"
        class="space-y-3"
        data-testid="lensnode-datasources"
      >
        <h3 class="text-sm font-semibold text-ink-900">
          {{ t('lensAdmin.detail.datasourceTasks') }}
        </h3>
        <ul class="detail-list">
          <li
            v-for="operation in activeDatasourceOperations"
            :key="operation.task_id"
            class="space-y-1.5 px-3 py-2.5"
          >
            <div class="flex items-center justify-between gap-3">
              <span class="min-w-0 truncate text-sm text-ink-700">
                {{
                  operation.datasource_name ||
                  operation.datasource_uuid ||
                  t('lensAdmin.detail.nodeEmpty')
                }}
              </span>
              <StatusBadge status="running" />
            </div>
            <div
              class="flex items-center justify-between gap-3 text-[11px] text-ink-500"
            >
              <span>{{
                operation.operation || t('lensAdmin.detail.datasourceOperation')
              }}</span>
              <span>{{ operationProgress(operation) }}</span>
            </div>
          </li>
        </ul>
      </section>

      <details open class="group rounded-lg border border-line bg-surface">
        <summary
          class="cursor-pointer list-none px-4 py-3 text-sm font-semibold text-ink-900"
        >
          {{ t('lensAdmin.detail.runtimeStats') }}
          <span class="float-right text-xs text-ink-400 group-open:rotate-180"
            >⌄</span
          >
        </summary>
        <section class="space-y-3 border-t border-line px-4 py-3">
          <div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div
              v-for="item in nodeMetricCards"
              :key="item.label"
              class="rounded-lg border border-line bg-surface-sunken px-3 py-2.5"
            >
              <div class="text-xs text-ink-500">{{ item.label }}</div>
              <div class="mt-1 text-lg font-semibold tabular-nums text-ink-900">
                {{ item.value }}
              </div>
            </div>
          </div>
          <div class="space-y-3">
            <div class="rounded-lg border border-line bg-surface px-4 py-3">
              <div class="flex items-center justify-between gap-3">
                <span class="text-xs font-medium text-ink-500">
                  {{ nodeInfoRows[0].label }}
                </span>
                <span class="text-[11px] text-ink-400">
                  {{ t('lensAdmin.detail.runtimeLocation') }}
                </span>
              </div>
              <div class="mt-2 break-all font-mono text-sm text-ink-900">
                {{ nodeInfoRows[0].value }}
              </div>
            </div>
            <div class="grid grid-cols-2 gap-3">
              <div
                v-for="item in nodeInfoRows.slice(1)"
                :key="item.label"
                class="rounded-lg border border-line bg-surface px-3 py-3"
              >
                <div class="text-xs text-ink-500">{{ item.label }}</div>
                <div
                  class="mt-1.5 break-words text-sm font-medium text-ink-800"
                >
                  {{ item.value }}
                </div>
              </div>
            </div>
          </div>
        </section>
      </details>

      <details
        class="group rounded-lg border border-line bg-surface"
        data-testid="lensnode-existing-datasources"
      >
        <summary
          class="cursor-pointer list-none px-4 py-3 text-sm font-semibold text-ink-900"
        >
          {{ t('lensAdmin.detail.existingDatasources') }}
          <span
            class="float-right text-xs text-ink-400 transition-transform group-open:rotate-180"
            >⌄</span
          >
        </summary>
        <section class="space-y-3 border-t border-line px-4 py-3">
          <div
            v-if="node.datasources?.length"
            class="grid gap-2 sm:grid-cols-2"
          >
            <input
              v-model="datasourceSearch"
              type="search"
              :placeholder="t('lensAdmin.detail.searchDatasources')"
              :aria-label="t('lensAdmin.detail.searchDatasources')"
              class="min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink-900"
            />
            <BaseSelect
              v-model="datasourceType"
              :aria-label="t('lensAdmin.detail.datasourceType')"
            >
              <option value="">
                {{ t('lensAdmin.detail.allDatasourceTypes') }}
              </option>
              <option v-for="type in datasourceTypes" :key="type" :value="type">
                {{ datasourceTypeLabel(type) }}
              </option>
            </BaseSelect>
          </div>
          <ul v-if="visibleDatasources.length" class="detail-list">
            <li
              v-for="datasource in visibleDatasources"
              :key="datasource.uuid"
              class="px-3 py-2.5"
            >
              <div class="flex items-center justify-between gap-3">
                <span
                  class="min-w-0 truncate text-sm font-medium text-ink-800"
                  >{{ datasource.name }}</span
                >
                <StatusBadge :status="datasource.status" />
              </div>
              <div class="mt-1 text-xs text-ink-500">
                {{ datasourceTypeLabel(datasource.source_type) }}
              </div>
              <div
                v-if="datasource.storage_usage?.status === 'complete'"
                class="mt-1 text-xs text-ink-500"
              >
                {{ t('lensAdmin.detail.rawStorage') }}
                {{ formatBytes(datasource.storage_usage.raw_bytes) }} ·
                {{ t('lensAdmin.detail.derivedStorage') }}
                {{ formatBytes(datasource.storage_usage.derived_bytes) }} ·
                {{ t('lensAdmin.detail.totalStorage') }}
                {{ formatBytes(datasource.storage_usage.total_bytes) }}
              </div>
              <p v-else class="mt-1 text-xs text-ink-500">
                {{ t('lensAdmin.detail.storageNotMeasured') }}
              </p>
            </li>
          </ul>
          <p v-else class="detail-empty">
            {{
              t(
                node.datasources?.length
                  ? 'lensAdmin.detail.noMatchingDatasources'
                  : 'lensAdmin.detail.noDatasources'
              )
            }}
          </p>
          <button
            v-if="filteredDatasources.length > 5"
            type="button"
            class="text-sm font-medium text-primary-700 hover:underline"
            :aria-expanded="showAllDatasources"
            @click="showAllDatasources = !showAllDatasources"
          >
            {{
              showAllDatasources
                ? t('lensAdmin.detail.showFewerDatasources')
                : t('lensAdmin.detail.showAllDatasources', {
                    count: filteredDatasources.length
                  })
            }}
          </button>
        </section>
      </details>
    </div>
    <div
      v-else-if="node && activeTab === 'visibility'"
      id="node-detail-panel-visibility"
      role="tabpanel"
      aria-labelledby="node-detail-tab-visibility"
    >
      <LensNodeVisibilityPanel
        :node="node"
        :refresh-version="policyRefreshVersion"
        @save-started="$emit('save-started', $event)"
      />
    </div>
    <div
      v-else-if="node && activeTab === 'usage'"
      id="node-detail-panel-usage"
      role="tabpanel"
      aria-labelledby="node-detail-tab-usage"
    >
      <LensNodeTenantUsagePanel :node="node" @count="setUsageCount" />
    </div>
    <template #footer>
      <BaseButton variant="outline" @click="$emit('close')">
        {{ t('common.close') }}
      </BaseButton>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { Cpu, HardDrive, MemoryStick } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { formatOperationMetric } from '@/admin/utils/operationsSummary'
import { getLensNodeUsage } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { formatRelativeTime } from '@/utils/timezone'

import LensNodeVisibilityPanel from './LensNodeVisibilityPanel.vue'
import LensNodeTenantUsagePanel from './LensNodeTenantUsagePanel.vue'
import LensNodeLoadHistory from './LensNodeLoadHistory.vue'
import { useShortDateTime } from './useShortDateTime'

const props = defineProps({
  show: Boolean,
  initialTab: { type: String, default: 'overview' },
  policyRefreshVersion: { type: Number, default: 0 },
  node: {
    type: Object,
    default: null
  }
})

defineEmits(['close', 'save-started'])

const { t, locale } = useI18n()
const nodeSubtitle = computed(() => {
  const node = props.node
  if (!node) return t('lensAdmin.detail.title')
  if (node.visibility?.kind === 'private' || node.owner_tenant_id) {
    const owner = node.owner_tenant_name || node.visibility?.tenant_name
    return owner
      ? `${owner} · ${t('lensAdmin.detail.privateNode')}`
      : t('lensAdmin.detail.privateNode')
  }
  if (node.visibility?.kind === 'shared' || node.owner_tenant_id === null) {
    return t('lensAdmin.detail.sharedNode')
  }
  return t('lensAdmin.detail.title')
})
const activeTab = ref('overview')
const usageCount = ref(null)
let usageCountRequestVersion = 0
const detailTabs = computed(() => [
  { value: 'overview', label: t('lensAdmin.detail.overviewTab') },
  { value: 'visibility', label: t('lensAdmin.pages.lensnodes.visibility') },
  {
    value: 'usage',
    label: t('lensAdmin.detail.tenantUsageTab'),
    count: usageCount.value
  }
])

async function focusTab(index) {
  const tab = detailTabs.value[index]
  activeTab.value = tab.value
  await nextTick()
  document.getElementById(`node-detail-tab-${tab.value}`)?.focus()
}

function switchTab(direction) {
  const index = detailTabs.value.findIndex(
    (tab) => tab.value === activeTab.value
  )
  focusTab(
    (index + direction + detailTabs.value.length) % detailTabs.value.length
  )
}

const formatDateTime = useShortDateTime()
const heartbeat = computed(() =>
  props.node?.last_heartbeat_at
    ? formatRelativeTime(props.node.last_heartbeat_at, locale.value) ||
      formatDateTime(props.node.last_heartbeat_at)
    : t('lensAdmin.detail.notReported')
)
const runtimeStatus = computed(() => {
  const status = props.node?.status
  return ['online', 'offline', 'unresponsive', 'draining'].includes(status)
    ? status
    : 'unknown'
})

const datasourceSearch = ref('')
const datasourceType = ref('')
const showAllDatasources = ref(false)
const datasourceTypes = computed(() => [
  ...new Set(
    (props.node?.datasources || []).map((source) =>
      publicDatasourceType(source.source_type)
    )
  )
])
const filteredDatasources = computed(() => {
  const query = datasourceSearch.value.trim().toLocaleLowerCase()
  return (props.node?.datasources || []).filter(
    (source) =>
      (!datasourceType.value ||
        publicDatasourceType(source.source_type) === datasourceType.value) &&
      source.name.toLocaleLowerCase().includes(query)
  )
})
const visibleDatasources = computed(() =>
  showAllDatasources.value
    ? filteredDatasources.value
    : filteredDatasources.value.slice(0, 5)
)

watch(
  [() => props.show, () => props.node?.uuid],
  () => {
    activeTab.value =
      props.show && props.initialTab === 'visibility'
        ? 'visibility'
        : 'overview'
    usageCount.value = null
    datasourceSearch.value = ''
    datasourceType.value = ''
    showAllDatasources.value = false
    const version = ++usageCountRequestVersion
    if (props.show && props.node?.uuid) {
      loadUsageCount(props.node.uuid, version)
    }
  },
  { immediate: true }
)
watch([datasourceSearch, datasourceType], () => {
  showAllDatasources.value = false
})

async function loadUsageCount(nodeUuid, version) {
  try {
    const payload = await getLensNodeUsage(nodeUuid, 1)
    if (
      version !== usageCountRequestVersion ||
      !props.show ||
      props.node?.uuid !== nodeUuid
    )
      return
    const count = payload?.count
    usageCount.value = Number.isInteger(count) && count >= 0 ? count : null
  } catch {
    if (version === usageCountRequestVersion) usageCount.value = null
  }
}

function setUsageCount(count) {
  usageCountRequestVersion += 1
  usageCount.value = count
}

onUnmounted(() => {
  usageCountRequestVersion += 1
})

function publicDatasourceType(type) {
  return ['git', 'feishu', 'jira', 'managed_workspace', 'upload'].includes(type)
    ? type
    : 'unknown'
}

function datasourceTypeLabel(type) {
  const knownType = publicDatasourceType(type)
  if (knownType === 'upload')
    return t('lensAdmin.datasourceWizard.fileUploadTitle')
  return knownType === 'unknown'
    ? t('common.status.unknown')
    : t(`lensAdmin.detail.datasourceTypes.${knownType}`)
}

const metricValue = (keys) => {
  const metrics = props.node?.last_metrics || {}
  const value = keys
    .map((key) => metrics[key])
    .find((item) => Number.isFinite(item) && item >= 0 && item <= 100)
  return value === undefined
    ? t('lensAdmin.detail.notReported')
    : `${Math.round(value)}%`
}
const resourceCards = computed(() => [
  {
    key: 'cpu',
    label: t('lensAdmin.detail.cpu'),
    value: metricValue(['cpu_percent', 'cpu_usage']),
    icon: Cpu
  },
  {
    key: 'memory',
    label: t('lensAdmin.detail.memory'),
    value: metricValue(['memory_percent', 'memory_usage']),
    icon: MemoryStick
  },
  {
    key: 'disk',
    label: t('lensAdmin.detail.disk'),
    value: metricValue(['disk_percent', 'disk_usage']),
    icon: HardDrive
  }
])
const supportedTasks = computed(() => {
  const tasks = Array.isArray(props.node?.tasks) ? props.node.tasks : []
  return [
    ...new Set(
      tasks
        .map((task) =>
          typeof task === 'string' ? task : task?.name || task?.title
        )
        .filter(Boolean)
        .map((task) => (Object.hasOwn(TASK_LABELS, task) ? task : 'unknown'))
    )
  ]
})

const TASK_LABELS = {
  knowledge_qa: 'knowledgeQa',
  code_analysis: 'codeAnalysis',
  general_chat: 'generalChat'
}

function taskLabel(task) {
  return Object.hasOwn(TASK_LABELS, task)
    ? t(`lensAdmin.assistantTypes.${TASK_LABELS[task]}`)
    : t('common.status.unknown')
}

function formatBytes(value) {
  if (value === null || value === undefined) {
    return t('lensAdmin.detail.storageNotMeasured')
  }
  const bytes = Number(value)
  if (!Number.isFinite(bytes) || bytes < 0)
    return t('lensAdmin.detail.notReported')
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let size = bytes
  let unit = 'B'
  for (const candidate of units) {
    size /= 1024
    unit = candidate
    if (size < 1024 || candidate === 'TB') break
  }
  return `${size.toFixed(size >= 10 ? 0 : 1)} ${unit}`
}
const activeDatasourceOperations = computed(() => {
  const operations = props.node?.active_datasource_operations
  return Array.isArray(operations)
    ? operations.filter(
        (operation) => operation && typeof operation === 'object'
      )
    : []
})

function operationProgress(operation) {
  const progress = operation.last_progress || {}
  if (typeof progress.progress_percent === 'number') {
    return `${Math.round(progress.progress_percent)}%`
  }
  if (
    typeof progress.progress_current === 'number' &&
    typeof progress.progress_total === 'number' &&
    progress.progress_total > 0
  ) {
    return `${progress.progress_current}/${progress.progress_total}`
  }
  return operation.phase || t('lensAdmin.detail.notReported')
}

const nodeMetricCards = computed(() => {
  const node = props.node || {}
  return [
    {
      label: t('lensAdmin.detail.totalRuns'),
      value: formatOperationMetric(node.total_run_count)
    },
    {
      label: t('lensAdmin.detail.succeededRuns'),
      value: formatOperationMetric(node.succeeded_run_count)
    },
    {
      label: t('lensAdmin.detail.failedRuns'),
      value: formatOperationMetric(node.failed_run_count)
    },
    {
      label: t('lensAdmin.detail.totalTokens'),
      value: formatOperationMetric(node.total_tokens)
    },
    {
      label: t('lensAdmin.detail.activeRuns'),
      value: formatOperationMetric(node.active_run_count)
    },
    {
      label: t('lensAdmin.detail.queuedRuns'),
      value: formatOperationMetric(node.queued_run_count)
    }
  ]
})

const nodeInfoRows = computed(() => {
  const node = props.node || {}
  return [
    {
      label: t('lensAdmin.detail.workspace'),
      value: node.workspace_path || t('lensAdmin.detail.notReported')
    },
    {
      label: t('lensAdmin.detail.agentVersion'),
      value: node.agent_version || t('lensAdmin.detail.notReported')
    },
    {
      label: t('lensAdmin.detail.protocolVersion'),
      value: node.protocol_version || t('lensAdmin.detail.notReported')
    },
    {
      label: t('lensAdmin.detail.lastHeartbeat'),
      value: formatDateTime(node.last_heartbeat_at)
    },
    {
      label: t('lensAdmin.detail.lastRun'),
      value: formatDateTime(node.last_run_at)
    }
  ]
})
</script>

<style scoped>
.node-detail-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  padding: 0 18px;
  box-shadow: inset 0 -1px var(--sl-border-default);
}
.node-detail-tabs button {
  position: relative;
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
  height: 38px;
  border-bottom: 2px solid transparent;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1;
}
.node-detail-tabs button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.node-detail-tab-count {
  min-width: 16px;
  padding: 2px 5px;
  border-radius: 8px;
  background: #ececf0;
  color: var(--sl-text-subtle);
  font-size: 10px;
  font-weight: 400;
  line-height: 1;
  text-align: center;
}
:global(:root[data-theme='dark'] .node-detail-tab-count) {
  background: #2c2e35;
}
.node-detail-tabs button[aria-selected='true'] {
  border-bottom-color: var(--sl-accent);
  color: var(--sl-brand-strong);
  font-weight: 600;
}
.node-overview {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.node-overview h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 1;
  text-transform: uppercase;
}
.node-overview h3::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.node-overview dl {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 9px 12px;
  margin: 14px 0;
}
.node-overview dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
}
.node-overview dd {
  min-width: 0;
  color: var(--sl-text-primary);
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.node-overview-status {
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  gap: 6px;
  line-height: 1;
}
.node-overview-status :deep(span) {
  width: 7px;
  height: 7px;
}
.node-overview-status[data-status='online'] :deep(span) {
  background: var(--node-status-online, #1fa56f);
}
.node-overview-status:is([data-status='offline'], [data-status='unresponsive'])
  :deep(span) {
  background: var(--node-status-offline, #d4503f);
}
:global(:root[data-theme='dark'] .node-overview-status) {
  --node-status-online: #49d39a;
  --node-status-offline: #f2806f;
}
.node-overview-mono {
  font-family: monospace;
}
.space-y-6 > .load-history-section {
  margin-top: 16px;
}
.detail-list {
  @apply divide-y divide-line overflow-hidden rounded-lg border border-line;
}
@media (max-width: 820px), (pointer: coarse) {
  .node-detail-tabs button::after {
    position: absolute;
    inset-block: -3px -5px;
    left: 50%;
    width: max(44px, 100% + 16px);
    transform: translateX(-50%);
    content: '';
  }
}
@media (max-width: 820px) {
  :global(.lensnode-detail-drawer [data-drawer-footer] button) {
    width: 100%;
  }
  .node-overview dl {
    grid-template-columns: 88px minmax(0, 1fr);
  }
  .node-overview-status {
    font-size: 12px;
  }
}
</style>
