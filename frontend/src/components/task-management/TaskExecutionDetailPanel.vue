<template>
  <BaseDrawer
    :show="show"
    :title="task?.task_name || t('taskManagement.list.details')"
    :subtitle="task?.task_id || ''"
    panel-class="platform-summary-drawer task-execution-detail-panel"
    @close="$emit('close')"
  >
    <template #tabs>
      <div
        v-if="task"
        class="task-detail-tabs"
        role="tablist"
        :aria-label="t('taskManagement.list.details')"
      >
        <button
          v-for="tab in tabs"
          :id="`${tabId}-tab-${tab.key}`"
          :key="tab.key"
          type="button"
          role="tab"
          :aria-selected="activeDetailTab === tab.key"
          :aria-controls="`${tabId}-panel-${tab.key}`"
          :tabindex="activeDetailTab === tab.key ? 0 : -1"
          @click="selectDetailTab(tab.key)"
          @keydown="handleTabKeydown($event, tab.key)"
        >
          {{ t(tab.label) }}
        </button>
      </div>
    </template>

    <template v-if="task">
      <div
        v-show="activeDetailTab === 'basic'"
        :id="`${tabId}-panel-basic`"
        role="tabpanel"
        :aria-labelledby="`${tabId}-tab-basic`"
        tabindex="0"
        class="task-detail-content"
      >
        <div v-if="failureMessage" class="task-detail-error">
          <TriangleAlert aria-hidden="true" />
          <p>
            <strong>{{ t('taskManagement.list.error') }}:</strong>
            {{ failureMessage }}
          </p>
        </div>
        <section>
          <h3 class="task-detail-section-title">
            {{ t('taskManagement.list.basicInfo') }}
          </h3>
          <dl class="task-detail-fields">
            <div v-for="row in overviewRows" :key="row.key">
              <dt>{{ t(`taskManagement.list.${row.key}`) }}</dt>
              <dd :class="{ 'task-detail-mono': row.mono }">
                <TaskExecutionStatus
                  v-if="row.key === 'status'"
                  :status="task.status"
                />
                <template v-else>{{ row.value }}</template>
              </dd>
            </div>
          </dl>
        </section>
        <section v-if="isDatasourceTask && datasourceDetailRows.length">
          <h3 class="task-detail-section-title">
            {{ t('taskManagement.list.datasourceInfo') }}
          </h3>
          <dl class="task-detail-fields">
            <div v-for="item in datasourceDetailRows" :key="item.label">
              <dt>{{ item.label }}</dt>
              <dd :class="{ 'task-detail-mono': item.mono }">
                {{ item.value }}
              </dd>
            </div>
          </dl>
        </section>
        <section v-if="uploadNotice || resultNotices.length">
          <h3 class="task-detail-section-title">
            {{ t('taskManagement.list.result') }}
          </h3>
          <p v-if="uploadNotice" class="text-sm text-theme-primary">
            {{ uploadNotice }}
            <span v-if="metadata.filename" class="font-medium">
              {{ metadata.filename }}
            </span>
          </p>
          <ul
            v-if="resultNotices.length"
            class="list-disc space-y-1 pl-4 text-sm text-amber-700 dark:text-amber-300"
          >
            <li v-for="notice in resultNotices" :key="notice">{{ notice }}</li>
          </ul>
        </section>
        <section
          v-if="
            !failureMessage &&
            task.status === 'SUCCESS' &&
            !hasStructuredDatasourceResult &&
            genericResult.output != null
          "
        >
          <h3 class="task-detail-section-title">
            {{ t('taskManagement.list.result') }}
          </h3>
          <pre class="task-detail-code">{{
            JSON.stringify(genericResult.output, null, 2)
          }}</pre>
        </section>
      </div>
      <div
        v-show="activeDetailTab === 'details'"
        :id="`${tabId}-panel-details`"
        ref="detailsPanel"
        role="tabpanel"
        :aria-labelledby="`${tabId}-tab-details`"
        :aria-busy="detailsLoading"
        tabindex="0"
        class="task-detail-content"
      >
        <div v-if="detailsError" class="task-detail-error">
          <TriangleAlert aria-hidden="true" />
          <p role="alert">{{ detailsError }}</p>
          <BaseButton
            ref="retryButton"
            variant="outline"
            size="sm"
            :aria-disabled="detailsLoading"
            @click="requestDetails"
          >
            {{ t(detailsLoading ? 'common.loading' : 'common.tryAgain') }}
          </BaseButton>
        </div>
        <BaseLoading v-else-if="detailsLoading" role="status" />
        <TaskDetailsContent v-else :task="task" />
      </div>
    </template>

    <template #footer>
      <BaseButton variant="outline" @click="$emit('close')">
        {{ t('common.close') }}
      </BaseButton>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed, nextTick, ref, useId, watch } from 'vue'
import { TriangleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { datasourceTaskTriggerLabel } from '@/pages/lens/datasourceHelpers'
import { usePreferencesStore } from '@/store/preferences'
import { formatDuration } from '@/utils/formatting'
import { formatZonedTimestamp } from '@/utils/timezone'
import {
  datasourceConversionNotices,
  datasourceConversionSummary,
  datasourceSyncNotices,
  datasourceTaskFailureMessage,
  datasourceTaskKind,
  taskFailureMessage,
  taskMetricNumber,
  taskResultPresentation
} from '@/utils/taskFailureMessages'
import TaskDetailsContent from './TaskDetailsContent.vue'
import TaskExecutionStatus from './TaskExecutionStatus.vue'

const props = defineProps({
  show: { type: Boolean, default: false },
  task: { type: Object, default: null },
  detailsLoading: { type: Boolean, default: false },
  detailsError: { type: String, default: '' }
})
const emit = defineEmits(['close', 'load-details'])

const { n, t } = useI18n()
const failureMessage = computed(() =>
  datasourceTaskKind(props.task)
    ? datasourceTaskFailureMessage(props.task, t)
    : taskFailureMessage(props.task?.error || props.task?.metadata?.error, t)
)
const preferencesStore = usePreferencesStore()
const tabId = useId()
const tabs = [
  { key: 'basic', label: 'taskManagement.list.basicInfo' },
  { key: 'details', label: 'taskManagement.list.taskDetails' }
]
const activeDetailTab = ref('basic')
const detailsPanel = ref(null)
const retryButton = ref(null)

watch([() => props.show, () => props.task?.id], () => {
  activeDetailTab.value = 'basic'
})

watch(
  () => props.detailsError,
  async (message) => {
    if (message || document.activeElement !== retryButton.value?.$el) return
    await nextTick()
    if (props.show && activeDetailTab.value === 'details') {
      detailsPanel.value?.focus({ preventScroll: true })
    }
  }
)

function requestDetails() {
  if (!props.detailsLoading) emit('load-details')
}

function selectDetailTab(key) {
  if (activeDetailTab.value === key) return
  activeDetailTab.value = key
  const drawerBody = detailsPanel.value?.parentElement
  if (drawerBody) drawerBody.scrollTop = 0
  if (key === 'details') requestDetails()
}

function handleTabKeydown(event, current) {
  let key
  if (event.key === 'Home') key = 'basic'
  else if (event.key === 'End') key = 'details'
  else if (['ArrowLeft', 'ArrowRight'].includes(event.key)) {
    key = current === 'basic' ? 'details' : 'basic'
  } else return
  event.preventDefault()
  selectDetailTab(key)
  document.getElementById(`${tabId}-tab-${key}`)?.focus()
}

const overviewRows = computed(() => {
  const task = props.task
  return [
    { key: 'status' },
    { key: 'module', value: task.module || '-' },
    { key: 'duration', value: formatDuration(task.duration) },
    { key: 'taskName', value: task.task_name || '-' },
    { key: 'taskId', value: task.task_id || '-', mono: true },
    { key: 'createdAt', value: formatDate(task.created_at) },
    { key: 'startedAt', value: formatDate(task.started_at) },
    { key: 'finishedAt', value: formatDate(task.finished_at) },
    { key: 'createdBy', value: task.created_by_username || '-' }
  ]
})

const metadata = computed(() => props.task?.metadata || {})

const taskKind = computed(() => datasourceTaskKind(props.task))
const isDatasourceTask = computed(() => taskKind.value === 'sync')

const hasStructuredDatasourceResult = computed(() => {
  if (['conversion', 'upload'].includes(taskKind.value)) return true
  const result = props.task?.result
  return (
    isDatasourceTask.value &&
    Boolean(
      metadata.value.sync_summary ||
        metadata.value.warnings?.length ||
        result?.partial_success !== undefined ||
        Array.isArray(result?.failed_repositories) ||
        Array.isArray(result?.repository_summaries) ||
        Array.isArray(result?.warnings)
    )
  )
})
const genericResult = computed(() =>
  taskResultPresentation(props.task?.result, t)
)

const uploadNotice = computed(() => {
  if (taskKind.value !== 'upload' || props.task?.status !== 'SUCCESS') return ''
  const duplicate =
    metadata.value.progress_message_code === 'datasource_upload_duplicate' ||
    metadata.value.duplicate === true ||
    props.task.result?.duplicate === true
  return t(
    duplicate
      ? 'lensAdmin.taskProgress.datasource_upload_duplicate'
      : 'lensAdmin.taskProgress.datasource_upload_completed'
  )
})

const resultNotices = computed(() => {
  if (props.task?.status !== 'SUCCESS') return []
  if (['conversion', 'upload'].includes(taskKind.value)) {
    return datasourceConversionNotices(
      datasourceConversionSummary(props.task),
      t
    )
  }
  if (!hasStructuredDatasourceResult.value) return genericResult.value.notices
  return [
    ...new Set([
      ...datasourceSyncNotices(props.task?.result, t),
      ...datasourceSyncNotices(metadata.value, t),
      ...datasourceSyncNotices(metadata.value.sync_summary, t)
    ])
  ]
})

const datasourceDetailRows = computed(() => {
  const meta = metadata.value
  const interval = taskMetricNumber(meta.sync_interval_seconds)
  const rows = [
    detailRow(t('taskManagement.list.datasourceName'), meta.datasource_name),
    detailRow(
      t('taskManagement.list.datasourceType'),
      formatSourceType(meta.source_type)
    ),
    detailRow(
      t('taskManagement.list.lensnode'),
      meta.lensnode_name || meta.lensnode_uuid
    ),
    detailRow(t('taskManagement.list.targetPath'), meta.target_path, true),
    detailRow(
      t('taskManagement.list.trigger'),
      meta.trigger ? datasourceTaskTriggerLabel(meta.trigger, t) : ''
    ),
    detailRow(
      t('taskManagement.list.syncInterval'),
      interval > 0
        ? t('lensAdmin.table.intervalSeconds', { seconds: n(interval) })
        : ''
    )
  ]
  if (meta.source_type === 'git') {
    rows.push(
      detailRow(t('taskManagement.list.repoUrl'), meta.repo_url, true),
      detailRow(t('taskManagement.list.branch'), meta.branch || 'main', true),
      detailRow(
        t('taskManagement.list.authScheme'),
        datasourceOptionLabel(meta.auth_scheme, {
          none: 'authNone',
          token: 'authToken'
        })
      ),
      detailRow(
        t('taskManagement.list.credential'),
        meta.credential_configured
          ? t('common.status.enabled')
          : t('common.status.disabled')
      )
    )
  } else if (meta.source_type === 'feishu') {
    rows.push(
      detailRow(
        t('taskManagement.list.syncScope'),
        datasourceOptionLabel(meta.sync_mode, {
          document_list: 'feishuScopeDocuments',
          drive_folder: 'feishuScopeDriveFolder'
        })
      ),
      detailRow(t('taskManagement.list.folderUrl'), meta.folder_url, true),
      detailRow(t('taskManagement.list.folderToken'), meta.folder_token, true),
      detailRow(t('taskManagement.list.documentUrl'), meta.document_url, true),
      detailRow(t('taskManagement.list.appToken'), meta.app_token, true),
      detailRow(
        t('taskManagement.list.docIds'),
        formatDocIds(meta.doc_ids),
        true
      ),
      detailRow(t('taskManagement.list.recursive'), formatBool(meta.recursive)),
      detailRow(t('taskManagement.list.maxDepth'), formatMetric(meta.max_depth))
    )
  }
  return rows.filter((row) => row.value !== '-')
})

function detailRow(label, value, mono = false) {
  return {
    label,
    value: Array.isArray(value) ? value.join(', ') || '-' : value || '-',
    mono
  }
}

function formatSourceType(sourceType) {
  if (['git', 'feishu', 'jira', 'managed_workspace'].includes(sourceType)) {
    return t(`lensAdmin.detail.datasourceTypes.${sourceType}`)
  }
  return datasourceOptionLabel(sourceType, { upload: 'fileUploadTitle' })
}

function datasourceOptionLabel(value, labels) {
  if (!value) return ''
  return typeof value === 'string' && Object.hasOwn(labels, value)
    ? t(`lensAdmin.datasourceWizard.${labels[value]}`)
    : t('common.status.unknown')
}

function formatMetric(value) {
  const number = taskMetricNumber(value)
  return number === null ? '' : n(number)
}

function formatDocIds(docIds) {
  if (Array.isArray(docIds)) return docIds.join(', ')
  return docIds || ''
}

function formatBool(value) {
  if (value === true) return t('common.yes')
  if (value === false) return t('common.no')
  return ''
}

const formatDate = (value) =>
  formatZonedTimestamp(value, preferencesStore.currentTimezone, {
    includeSeconds: true
  })
</script>

<style>
:root:has(.layout-admin) .task-execution-detail-panel[data-drawer-panel] {
  --task-detail-code-bg: #ebebee;
  --task-detail-danger: #d4503f;
  --task-detail-danger-bg: #fdeceb;
  --task-detail-mono: 'JetBrains Mono', ui-monospace, monospace;
  box-shadow:
    0 6px 20px rgb(23 24 28 / 10%),
    0 18px 48px rgb(23 24 28 / 8%);
  font-family: var(--admin-font-family);
}
:root[data-theme='dark']:has(.layout-admin)
  .task-execution-detail-panel[data-drawer-panel] {
  --task-detail-code-bg: #151619;
  --task-detail-danger: #f2806f;
  --task-detail-danger-bg: rgb(242 128 111 / 14%);
  box-shadow:
    0 8px 24px rgb(0 0 0 / 50%),
    0 20px 48px rgb(0 0 0 / 40%);
}
[role='dialog']:has(> .task-execution-detail-panel) > :first-child {
  background: rgb(23 24 28 / 38%);
}
:root[data-theme='dark']
  [role='dialog']:has(> .task-execution-detail-panel)
  > :first-child {
  background: rgb(0 0 0 / 55%);
}
.task-execution-detail-panel [data-drawer-header] p {
  font-family: var(--task-detail-mono);
}
.task-execution-detail-panel [data-drawer-header] > button {
  position: relative;
  margin: 0 0 0 10px;
  border-radius: 10px;
  color: var(--sl-text-muted);
}
.task-detail-tabs {
  display: flex;
  gap: 18px;
  padding-inline: 18px;
  box-shadow: inset 0 -1px var(--sl-border-default);
}
.task-detail-tabs button {
  position: relative;
  display: flex;
  align-items: center;
  height: 38px;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1;
  font-weight: 500;
}
.task-detail-tabs button[aria-selected='true'] {
  color: var(--sl-brand-strong);
  font-weight: 600;
  box-shadow: inset 0 -2px var(--sl-accent);
}
.task-detail-tabs button:focus-visible,
.task-detail-content:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.task-detail-content {
  overflow-wrap: anywhere;
}
.task-detail-content > * + * {
  margin-top: 16px;
}
.task-detail-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-subtle);
  font: 600 10px/1 var(--task-detail-mono);
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.task-detail-section-title::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
}
.task-detail-fields {
  display: grid;
  gap: 9px;
  margin-top: 24px;
}
.task-detail-fields > div {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 12px;
}
.task-detail-fields dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 18px;
}
.task-detail-fields dd {
  color: var(--sl-text-primary);
  font-size: 12.5px;
  line-height: 18.75px;
}
.task-detail-mono {
  font-family: var(--task-detail-mono);
}
.task-detail-error {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--task-detail-danger) 22%, transparent);
  border-radius: 8px;
  background: var(--task-detail-danger-bg);
  color: var(--task-detail-danger);
  font-size: 12.5px;
  line-height: 1.55;
}
.task-detail-error svg {
  width: 16px;
  height: 16px;
  flex: none;
  margin-top: 2px;
}
.task-detail-error p {
  flex: 1;
  min-width: 0;
  white-space: pre-wrap;
}
.task-detail-error strong {
  font-weight: 600;
}
.task-detail-code {
  padding: 11px 13px;
  border: 1px solid var(--sl-border-default);
  border-radius: 10px;
  background: var(--task-detail-code-bg);
  color: var(--sl-text-secondary);
  font: 400 12px/1.7 var(--task-detail-mono);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.task-execution-detail-panel [data-drawer-footer] {
  display: flex;
}
:root:has(.layout-admin)
  .task-execution-detail-panel
  [data-drawer-footer]
  > [data-ui-button]:not(:hover) {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
}
@media (max-width: 820px), (pointer: coarse) {
  .task-execution-detail-panel [data-drawer-header] > button {
    min-width: 30px;
    min-height: 30px;
    margin-block: 0;
  }
  .task-execution-detail-panel [data-drawer-header] > button::after,
  .task-detail-tabs button::after {
    content: '';
    position: absolute;
    inset: -7px;
  }
  .task-detail-tabs button::after {
    inset: -3px -6px;
  }
  .task-execution-detail-panel [data-drawer-footer] {
    padding-block: 7px;
  }
  :root:has(.layout-admin)
    .task-execution-detail-panel[data-drawer-panel]
    [data-drawer-footer]
    > [data-ui-button] {
    min-height: 44px;
    height: 44px;
  }
}
@media (max-width: 820px) {
  .task-detail-tabs {
    padding-inline: 12px;
  }
  .task-detail-fields > div {
    grid-template-columns: 88px minmax(0, 1fr);
  }
  .task-execution-detail-panel [data-drawer-footer] {
    padding-block: 5px;
  }
  .task-execution-detail-panel [data-drawer-footer] > button {
    flex: 1;
  }
}

:root[data-theme='dark'] .task-execution-detail-panel .bg-white,
:root[data-theme='dark'] .task-execution-detail-panel .bg-gray-50,
:root[data-theme='dark'] .task-execution-detail-panel .bg-gray-100 {
  background: var(--sl-bg-surface-raised, var(--sl-bg-surface));
}
:root[data-theme='dark'] .task-execution-detail-panel .text-gray-900,
:root[data-theme='dark'] .task-execution-detail-panel .text-gray-800 {
  color: var(--sl-text-primary);
}
:root[data-theme='dark'] .task-execution-detail-panel .text-gray-700,
:root[data-theme='dark'] .task-execution-detail-panel .text-gray-600,
:root[data-theme='dark'] .task-execution-detail-panel .text-gray-500 {
  color: var(--sl-text-muted);
}
:root[data-theme='dark'] .task-execution-detail-panel .border-gray-200 {
  border-color: var(--sl-border-default);
}
:root[data-theme='dark'] .task-execution-detail-panel .text-red-600,
:root[data-theme='dark'] .task-execution-detail-panel .text-red-700 {
  color: #f2806f;
}
:root[data-theme='dark'] .task-execution-detail-panel .bg-green-50 {
  background-color: rgba(73, 211, 154, 0.14);
}
:root[data-theme='dark'] .task-execution-detail-panel .bg-red-50 {
  background-color: rgba(242, 128, 111, 0.14);
}
:root[data-theme='dark'] .task-execution-detail-panel .bg-amber-50 {
  background-color: rgba(239, 176, 76, 0.14);
}
:root[data-theme='dark'] .task-execution-detail-panel .bg-blue-50 {
  background-color: rgba(132, 157, 247, 0.15);
}
:root[data-theme='dark'] .task-execution-detail-panel .text-blue-800 {
  color: #aebdfb;
}
:root[data-theme='dark']
  .task-execution-detail-panel
  :is(.text-green-800, .text-green-900) {
  color: #73d9aa;
}
:root[data-theme='dark']
  .task-execution-detail-panel
  :is(.text-red-800, .text-red-900) {
  color: #f2806f;
}
:root[data-theme='dark']
  .task-execution-detail-panel
  :is(.text-amber-800, .text-amber-900) {
  color: #efb04c;
}
</style>
