<template>
  <!-- Overlay -->
  <Transition
    enter-active-class="transition-opacity duration-200"
    enter-from-class="opacity-0"
    enter-to-class="opacity-100"
    leave-active-class="transition-opacity duration-150"
    leave-from-class="opacity-100"
    leave-to-class="opacity-0"
  >
    <div
      v-if="show"
      @click="handleClose"
      class="fixed inset-0 bg-gray-900 bg-opacity-50 z-40"
    />
  </Transition>

  <!-- Right Panel -->
  <Transition
    enter-active-class="transition-transform duration-300 ease-out"
    enter-from-class="translate-x-full"
    enter-to-class="translate-x-0"
    leave-active-class="transition-transform duration-250 ease-in"
    leave-from-class="translate-x-0"
    leave-to-class="translate-x-full"
  >
    <div
      v-if="show"
      ref="panelRef"
      role="dialog"
      aria-modal="true"
      :aria-label="t('taskManagement.list.details')"
      tabindex="-1"
      class="task-execution-detail-panel fixed inset-y-0 right-0 z-50 flex w-full flex-col bg-white shadow-xl"
      @click.stop
    >
      <!-- Header -->
      <div
        class="task-detail-header flex flex-shrink-0 items-center justify-between border-b border-gray-200"
      >
        <div class="task-detail-heading">
          <h2>{{ task?.task_name || t('taskManagement.list.details') }}</h2>
          <p v-if="task?.task_id">{{ task.task_id }}</p>
        </div>
        <button
          ref="closeButtonRef"
          type="button"
          @click="handleClose"
          :aria-label="t('common.close')"
          class="p-1.5 rounded-md text-gray-400 hover:text-gray-600 hover:bg-gray-100 transition-colors"
        >
          <svg
            class="w-5 h-5"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M6 18L18 6M6 6l12 12"
            />
          </svg>
        </button>
      </div>

      <!-- Content - Scrollable -->
      <div class="flex-1 overflow-y-auto">
        <div v-if="task">
          <div
            class="task-detail-tabs sticky top-0 z-10 flex gap-5 border-b border-gray-200 bg-white"
          >
            <button
              type="button"
              class="detail-tab"
              :class="activeDetailTab === 'basic' ? 'detail-tab-active' : ''"
              @click="selectDetailTab('basic')"
            >
              {{ t('taskManagement.list.basicInfo') }}
            </button>
            <button
              type="button"
              class="detail-tab"
              :class="activeDetailTab === 'details' ? 'detail-tab-active' : ''"
              @click="selectDetailTab('details')"
            >
              {{ t('taskManagement.list.taskDetails') }}
            </button>
          </div>

          <div class="task-detail-content space-y-6">
            <!-- Basic Information -->
            <div v-show="activeDetailTab === 'basic'">
              <h3 class="task-detail-section-title">
                {{ t('taskManagement.list.basicInfo') }}
              </h3>
              <dl class="task-detail-fields">
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.taskName') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900">
                    {{ task.task_name || '-' }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.module') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900">
                    {{ task.module || '-' }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.status') }}
                  </dt>
                  <dd>
                    <TaskExecutionStatus :status="task.status" />
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.taskId') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900 font-mono">
                    {{ task.task_id || '-' }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.createdAt') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900">
                    {{ formatDate(task.created_at) }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.startedAt') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900">
                    {{ formatDate(task.started_at) }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.finishedAt') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900">
                    {{ formatDate(task.finished_at) }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.duration') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900">
                    {{ formatDuration(task.duration) }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.createdBy') }}
                  </dt>
                  <dd class="text-sm font-medium text-gray-900">
                    {{ task.created_by_username || '-' }}
                  </dd>
                </div>
                <div v-if="task.error" class="task-detail-block">
                  <dt
                    class="text-xs font-semibold text-red-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.error') }}
                  </dt>
                  <dd class="text-sm text-red-600 whitespace-pre-wrap">
                    {{ task.error }}
                  </dd>
                </div>
                <div
                  v-if="task.result !== undefined && task.result !== null"
                  class="task-detail-block"
                >
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ t('taskManagement.list.result') }}
                  </dt>
                  <dd class="text-sm text-gray-600">
                    <pre
                      class="bg-gray-50 p-3 rounded text-xs overflow-auto max-h-64"
                      >{{ JSON.stringify(task.result, null, 2) }}</pre
                    >
                  </dd>
                </div>
              </dl>
            </div>

            <!-- Datasource task context -->
            <div
              v-if="isDatasourceTask"
              v-show="activeDetailTab === 'basic'"
              class="task-detail-datasource border-t border-gray-200"
            >
              <h3 class="task-detail-section-title">
                {{ t('taskManagement.list.datasourceInfo') }}
              </h3>
              <dl class="task-detail-fields">
                <div v-for="item in datasourceDetailRows" :key="item.label">
                  <dt
                    class="text-xs font-semibold text-gray-700 mb-2 uppercase tracking-wider"
                  >
                    {{ item.label }}
                  </dt>
                  <dd
                    class="break-words text-sm font-medium text-gray-900"
                    :class="item.mono ? 'font-mono text-xs' : ''"
                  >
                    {{ item.value }}
                  </dd>
                </div>
              </dl>
            </div>

            <!-- Detailed steps / execution logs / traceback -->
            <div
              v-show="activeDetailTab === 'details'"
              class="!mt-0 border-gray-200"
            >
              <BaseLoading v-if="detailsLoading" />
              <TaskDetailsContent v-else :task="task" />
            </div>
          </div>
        </div>
      </div>
      <div class="task-detail-footer">
        <button type="button" @click="handleClose">
          {{ t('common.close') }}
        </button>
      </div>
    </div>
  </Transition>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatDuration } from '@/utils/formatting'
import { formatZonedTimestamp } from '@/utils/timezone'
import { usePreferencesStore } from '@/store/preferences'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import TaskExecutionStatus from './TaskExecutionStatus.vue'
import {
  acquireBodyScrollLock,
  isTopDialog,
  registerDialog,
  releaseBodyScrollLock,
  unregisterDialog
} from '@/components/ui/dialogScrollLock'
import TaskDetailsContent from './TaskDetailsContent.vue'

const props = defineProps({
  show: {
    type: Boolean,
    default: false
  },
  task: {
    type: Object,
    default: null
  },
  detailsLoading: {
    type: Boolean,
    default: false
  }
})

const emit = defineEmits(['close', 'load-details'])

const { t } = useI18n()
const preferencesStore = usePreferencesStore()
const activeDetailTab = ref('basic')
const panelRef = ref(null)
const closeButtonRef = ref(null)
let previousFocus = null
const dialogToken = Symbol('task-detail-panel')

const focusableSelector = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])'
].join(',')

function focusableElements() {
  return [
    ...(panelRef.value?.querySelectorAll(focusableSelector) || [])
  ].filter((element) => element.getClientRects().length > 0)
}

function handleKeydown(event) {
  if (!props.show || !isTopDialog(dialogToken)) return
  if (event.key === 'Escape') {
    event.preventDefault()
    handleClose()
    return
  }
  if (event.key !== 'Tab') return
  const focusable = focusableElements()
  if (!focusable.length) {
    event.preventDefault()
    panelRef.value?.focus()
    return
  }
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

function activateFocusManagement() {
  previousFocus = document.activeElement
  acquireBodyScrollLock()
  registerDialog(dialogToken)
  window.addEventListener('keydown', handleKeydown)
  nextTick(() => closeButtonRef.value?.focus())
}

function deactivateFocusManagement() {
  window.removeEventListener('keydown', handleKeydown)
  unregisterDialog(dialogToken)
  releaseBodyScrollLock()
  const focusTarget = previousFocus
  previousFocus = null
  nextTick(() => {
    if (focusTarget?.isConnected) focusTarget.focus()
  })
}

watch(
  () => props.show,
  (visible) => {
    if (visible) {
      activeDetailTab.value = 'basic'
      activateFocusManagement()
    } else {
      deactivateFocusManagement()
    }
  }
)

watch(
  () => props.task?.id,
  (id, oldId) => {
    if (id !== oldId) {
      activeDetailTab.value = 'basic'
    }
  }
)

const metadata = computed(() => props.task?.metadata || {})

const isDatasourceTask = computed(() => {
  const meta = metadata.value
  return props.task?.module === 'lens_datasource' || meta.type === 'datasource'
})

const datasourceDetailRows = computed(() => {
  const meta = metadata.value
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
    detailRow(t('taskManagement.list.trigger'), meta.trigger),
    detailRow(
      t('taskManagement.list.syncInterval'),
      meta.sync_interval_seconds ? `${meta.sync_interval_seconds}s` : ''
    )
  ]
  if (meta.source_type === 'git') {
    rows.push(
      detailRow(t('taskManagement.list.repoUrl'), meta.repo_url, true),
      detailRow(t('taskManagement.list.branch'), meta.branch || 'main', true),
      detailRow(t('taskManagement.list.authScheme'), meta.auth_scheme),
      detailRow(
        t('taskManagement.list.credential'),
        meta.credential_configured
          ? t('common.status.enabled')
          : t('common.status.disabled')
      )
    )
  } else if (meta.source_type === 'feishu') {
    rows.push(
      detailRow(t('taskManagement.list.syncScope'), meta.sync_mode),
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
      detailRow(t('taskManagement.list.maxDepth'), meta.max_depth)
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
  if (sourceType === 'git') return 'Git'
  if (sourceType === 'feishu') return 'Feishu'
  return sourceType || '-'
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

const handleClose = () => {
  emit('close')
}

onBeforeUnmount(() => {
  if (props.show) deactivateFocusManagement()
})

function selectDetailTab(tab) {
  activeDetailTab.value = tab
  if (tab === 'details') {
    emit('load-details')
  }
}
</script>

<style>
.task-execution-detail-panel {
  max-width: 860px;
  border-left: 1px solid var(--sl-border-default);
}
.task-execution-detail-panel .task-detail-header {
  min-height: 68px;
  gap: 12px;
  padding: 14px 18px;
  background: var(--sl-bg-surface);
}
.task-detail-heading {
  min-width: 0;
}
.task-detail-heading h2,
.task-detail-heading p {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-detail-heading h2 {
  color: var(--sl-text-primary);
  font-size: 16px;
  font-weight: 700;
  line-height: 20.8px;
}
.task-detail-heading p {
  margin-top: 2px;
  color: var(--sl-text-muted);
  font-size: 11px;
  line-height: 15.4px;
}
.task-execution-detail-panel .task-detail-tabs {
  padding: 0 18px;
}
.task-execution-detail-panel .task-detail-content {
  padding: 16px 18px;
}
.task-execution-detail-panel .task-detail-section-title {
  margin-bottom: 12px;
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 700;
  line-height: 15.4px;
}
.task-detail-fields {
  display: grid;
  gap: 9px;
}
.task-detail-fields > div {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 12px;
  min-width: 0;
}
.task-detail-fields dt {
  margin: 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 400;
  line-height: 18px;
  letter-spacing: normal;
  text-transform: none;
}
.task-detail-fields dd {
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 12.5px;
  font-weight: 400;
  line-height: 18.75px;
}
.task-detail-fields .task-detail-block {
  display: block;
}
.task-detail-block dt {
  margin-bottom: 8px;
}
.task-detail-datasource {
  padding-top: 16px;
}
.task-detail-footer {
  display: flex;
  flex-shrink: 0;
  justify-content: flex-end;
  padding: 12px 18px;
  border-top: 1px solid var(--sl-border-default);
}
.task-detail-footer button {
  min-height: 34px;
  padding: 0 13px;
  border-radius: 8px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 600;
}
.task-detail-footer button:hover {
  background: var(--sl-bg-hover);
}
.task-execution-detail-panel .detail-tab {
  padding: 10px 0 9px;
  border-bottom: 2px solid transparent;
  color: #6b7280;
  font-size: 12px;
  font-weight: 500;
  transition:
    color 150ms ease,
    border-color 150ms ease;
}

.task-execution-detail-panel .detail-tab:hover {
  color: #374151;
}

.task-execution-detail-panel .detail-tab-active {
  border-color: #3b82f6;
  color: #2563eb;
}

:root[data-theme='dark'] .task-execution-detail-panel {
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
}
:root[data-theme='dark'] .task-execution-detail-panel .bg-white,
:root[data-theme='dark'] .task-execution-detail-panel .bg-gray-50,
:root[data-theme='dark'] .task-execution-detail-panel .bg-gray-100 {
  background: var(--sl-bg-surface-raised, var(--sl-bg-surface));
}
:root[data-theme='dark'] .task-execution-detail-panel > .border-b {
  background: var(--sl-bg-surface);
  background-image: none;
}
:root[data-theme='dark'] .task-execution-detail-panel .detail-tab {
  color: var(--sl-text-muted);
}
:root[data-theme='dark'] .task-execution-detail-panel .detail-tab-active {
  border-color: #aebdfb;
  color: #aebdfb;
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
