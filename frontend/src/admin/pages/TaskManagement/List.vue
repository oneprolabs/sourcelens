<template>
  <AdminLayout>
    <div class="task-list-page flex h-auto min-h-0 flex-col min-[821px]:h-full">
      <header class="admin-page-heading task-list-heading mb-4">
        <div class="admin-heading-copy">
          <h1>
            {{ t('taskManagement.list.title') }}
            <span
              v-if="totalCount && !loading && !loadError"
              class="admin-heading-count"
              >{{ totalCount }}</span
            >
          </h1>
          <p>{{ t('taskManagement.list.subtitle') }}</p>
        </div>
        <BaseButton
          ref="refreshButtonRef"
          variant="outline"
          size="sm"
          :loading="loading"
          @click="refreshTasks"
        >
          <RefreshCw :size="14" aria-hidden="true" /> {{ t('common.refresh') }}
        </BaseButton>
      </header>
      <div ref="taskListPanelRef" class="task-list-panel">
        <div
          v-if="
            (hasLoaded || !loading) &&
            (loading || loadError || tasks.length || hasActiveFilters)
          "
          ref="filterToolbarRef"
          class="task-list-toolbar"
          :data-extra-compact="extraFiltersCompact && !mobileToolbar"
        >
          <div v-if="!mobileToolbar" class="task-list-status-row">
            <div
              class="admin-status-tabs"
              role="group"
              :aria-label="t('taskManagement.list.status')"
            >
              <button
                v-for="tab in statusTabs"
                :key="tab.value"
                type="button"
                :aria-pressed="filterStatus === tab.value"
                @click="selectStatus(tab.value)"
                @focus="revealStatusTab"
              >
                {{ tab.label }}
                <small v-if="tab.count != null">{{ tab.count }}</small>
              </button>
            </div>
          </div>
          <div class="task-list-primary-search">
            <div class="admin-toolbar-search">
              <Search :size="14" aria-hidden="true" />
              <input
                ref="searchInputRef"
                v-model="searchQuery"
                type="search"
                :aria-label="t('common.search')"
                :placeholder="t('taskManagement.list.searchPlaceholder')"
                @input="onSearchInput"
              />
              <button
                v-if="searchQuery"
                type="button"
                class="platform-list-search-clear"
                :aria-label="t('lensAdmin.datasourceSearch.clear')"
                @click.prevent="clearSearch"
              >
                <X :size="14" aria-hidden="true" />
              </button>
            </div>
            <BaseButton
              v-if="compactFilters"
              class="task-list-more-filters"
              variant="outline"
              size="sm"
              :aria-expanded="secondaryFiltersOpen"
              aria-controls="task-list-secondary-selects task-list-secondary-dates"
              :aria-describedby="
                !secondaryFiltersOpen && secondaryFilterSummary.length
                  ? 'task-list-filter-summary'
                  : undefined
              "
              @click="secondaryFiltersOpen = !secondaryFiltersOpen"
            >
              {{ t('lensRuns.moreFilters') }}
              <ChevronDown :size="14" aria-hidden="true" />
            </BaseButton>
          </div>
          <div v-if="mobileToolbar" class="task-list-status-row">
            <div
              class="admin-status-tabs"
              role="group"
              :aria-label="t('taskManagement.list.status')"
            >
              <button
                v-for="tab in statusTabs"
                :key="tab.value"
                type="button"
                :aria-pressed="filterStatus === tab.value"
                @click="selectStatus(tab.value)"
                @focus="revealStatusTab"
              >
                {{ tab.label }}
                <small v-if="tab.count != null">{{ tab.count }}</small>
              </button>
            </div>
          </div>
          <BaseButton
            v-if="compactFilters && hasActiveFilters"
            class="task-list-clear-filters task-list-clear-filters-compact"
            variant="ghost"
            size="sm"
            @click="clearFilters"
          >
            {{ t('catalog.clearAll') }}
          </BaseButton>
          <div
            id="task-list-secondary-selects"
            class="task-list-secondary-selects"
            :data-open="secondaryFiltersOpen"
            @focusin="compactFilters && (secondaryFiltersOpen = true)"
          >
            <div class="task-list-primary-selects">
              <BaseSelect
                v-model="filterModule"
                :aria-label="t('taskManagement.list.module')"
                class="admin-filter-chip"
                :full-width="false"
                :menu-min-width="240"
                filter-menu
                :disabled="!moduleOptions.length && !filterModule"
                @change="onFilterChange"
              >
                <option value="">
                  {{ t('taskManagement.list.allModules') }}
                </option>
                <option
                  v-if="filterModule && !moduleOptions.includes(filterModule)"
                  :value="filterModule"
                >
                  {{ filterModule }}
                </option>
                <option
                  v-for="module in moduleOptions"
                  :key="module"
                  :value="module"
                >
                  {{ module }}
                </option>
                <template #selected="{ option }">
                  {{
                    mobileToolbar && option?.value === ''
                      ? t('taskManagement.list.module')
                      : option?.label
                  }}
                </template>
                <template #option="{ option }">
                  <span class="task-list-option">{{ option.label }}</span>
                </template>
              </BaseSelect>
              <BaseSelect
                v-model="filterTaskName"
                :aria-label="t('taskManagement.list.taskTypeFilter')"
                class="admin-filter-chip"
                :full-width="false"
                :menu-min-width="240"
                filter-menu
                :disabled="!taskNameOptions.length && !filterTaskName"
                @change="onFilterChange"
              >
                <option value="">
                  {{ t('taskManagement.list.allTaskTypes') }}
                </option>
                <option
                  v-if="
                    filterTaskName && !taskNameOptions.includes(filterTaskName)
                  "
                  :value="filterTaskName"
                >
                  {{ filterTaskName }}
                </option>
                <option
                  v-for="name in taskNameOptions"
                  :key="name"
                  :value="name"
                >
                  {{ name }}
                </option>
                <template #selected="{ option }">
                  {{
                    mobileToolbar && option?.value === ''
                      ? t('taskManagement.list.taskTypeFilter')
                      : option?.label
                  }}
                </template>
                <template #option="{ option }">
                  <span class="task-list-option">{{ option.label }}</span>
                </template>
              </BaseSelect>
              <BaseButton
                v-if="extraFiltersCompact"
                class="task-list-extra-toggle"
                variant="outline"
                size="sm"
                :aria-expanded="secondaryFiltersOpen"
                aria-controls="task-list-owner-filter task-list-secondary-dates"
                :aria-describedby="
                  (!secondaryFiltersOpen || mobileToolbar) &&
                  toolbarFilterSummary.length
                    ? 'task-list-filter-summary'
                    : undefined
                "
                :title="
                  mobileToolbar
                    ? t('lensRuns.moreFilters')
                    : !secondaryFiltersOpen
                      ? extraFilterTitle
                      : undefined
                "
                @click="secondaryFiltersOpen = !secondaryFiltersOpen"
              >
                <span :class="{ 'sr-only': mobileToolbar }">
                  {{ t('lensRuns.moreFilters') }}
                </span>
                <ListFilter
                  v-if="mobileToolbar"
                  :size="16"
                  aria-hidden="true"
                />
                <ChevronDown v-else :size="14" aria-hidden="true" />
              </BaseButton>
              <BaseButton
                v-if="mobileToolbar && hasActiveFilters"
                class="task-list-clear-filters task-list-clear-filters-mobile"
                variant="ghost"
                size="sm"
                :aria-label="t('catalog.clearAll')"
                :title="t('catalog.clearAll')"
                @click="clearFilters"
              >
                <X :size="16" aria-hidden="true" />
              </BaseButton>
            </div>
            <BaseSelect
              v-show="!extraFiltersCompact || secondaryFiltersOpen"
              id="task-list-owner-filter"
              v-model="filterUserId"
              :aria-label="t('taskManagement.list.userFilter')"
              class="admin-filter-chip"
              :full-width="false"
              :menu-min-width="240"
              filter-menu
              @change="onFilterChange"
            >
              <option value="">
                {{ t('taskManagement.list.userFilterAll') }}
              </option>
              <option
                v-if="
                  filterUserId &&
                  !userOptions.some(
                    (user) => String(user.id) === String(filterUserId)
                  )
                "
                :value="filterUserId"
              >
                {{ filterUserId }}
              </option>
              <option v-for="u in userOptions" :key="u.id" :value="u.id">
                {{ u.label }}
              </option>
              <template #option="{ option }">
                <span class="task-list-option">{{ option.label }}</span>
              </template>
            </BaseSelect>
          </div>
          <div class="task-list-date-actions" :data-open="secondaryFiltersOpen">
            <div
              v-show="!extraFiltersCompact || secondaryFiltersOpen"
              id="task-list-secondary-dates"
              class="task-list-dates"
              role="group"
              :aria-label="t('taskManagement.list.dateRange')"
              @focusin="secondaryFiltersOpen = true"
            >
              <BaseDateInput
                v-model="filterStartDate"
                :aria-label="t('lensRuns.startDate')"
                :placeholder="t('lensRuns.startDate')"
                :max="filterEndDate || undefined"
                @change="onFilterChange"
              />
              <span aria-hidden="true">–</span>
              <BaseDateInput
                v-model="filterEndDate"
                :aria-label="t('lensRuns.endDate')"
                :placeholder="t('lensRuns.endDate')"
                :min="filterStartDate || undefined"
                @change="onFilterChange"
              />
            </div>
            <dl
              v-if="toolbarFilterSummary.length"
              id="task-list-filter-summary"
              class="task-list-filter-summary"
              :class="{
                'task-list-filter-summary-full': summaryNeedsFullRow,
                'sr-only': extraFiltersCompact && !extraFiltersCustomized
              }"
            >
              <div
                v-for="{ key, label, value } in toolbarFilterSummary"
                :key="key"
              >
                <dt>{{ label }}:</dt>
                <dd>{{ value }}</dd>
              </div>
            </dl>
            <BaseButton
              v-if="!compactFilters && !mobileToolbar && hasActiveFilters"
              class="task-list-clear-filters task-list-clear-filters-wide"
              variant="ghost"
              size="sm"
              :aria-label="t('catalog.clearAll')"
              :title="t('catalog.clearAll')"
              @click="clearFilters"
            >
              <X :size="16" aria-hidden="true" />
            </BaseButton>
          </div>
        </div>
        <div v-if="loadError" ref="loadErrorRef" class="task-list-load-error">
          <ListResultState
            error
            :loading="loading"
            :error-message="loadError"
            @retry="retryTasks"
          />
        </div>
        <div v-else-if="loading" class="task-list-loading" role="status">
          <span class="sr-only">{{ t('common.loading') }}</span>
          <div
            v-for="index in 7"
            :key="index"
            class="task-list-skeleton-row"
            aria-hidden="true"
          >
            <div class="task-list-skeleton task-list-skeleton-icon" />
            <div>
              <div class="task-list-skeleton task-list-skeleton-title" />
              <div class="task-list-skeleton task-list-skeleton-subtitle" />
            </div>
            <div class="task-list-skeleton task-list-skeleton-meta" />
            <div class="task-list-skeleton task-list-skeleton-meta" />
          </div>
        </div>
        <ListResultState
          v-else-if="!tasks.length && hasActiveFilters"
          :query="searchQuery"
          @clear="clearFilters"
        />
        <div v-else-if="!tasks.length" class="task-list-empty" role="status">
          <span class="task-list-empty-icon"
            ><List :size="22" aria-hidden="true"
          /></span>
          <strong>{{ t('taskManagement.list.noTasks') }}</strong>
          <p>{{ t('taskManagement.list.emptyDescription') }}</p>
        </div>
        <template v-else>
          <div class="task-list-mobile" data-testid="mobile-task-list">
            <div
              v-for="task in tasks"
              :key="task.id"
              class="task-list-card-row"
            >
              <button
                type="button"
                class="task-list-card"
                @click="handlePreview(task)"
              >
                <div class="task-card-heading">
                  <strong>{{ task.task_name || '–' }}</strong>
                </div>
                <small>{{ task.task_id || '–' }}</small>
                <dl>
                  <div>
                    <dt>{{ t('taskManagement.list.status') }}</dt>
                    <dd><TaskExecutionStatus :status="task.status" /></dd>
                  </div>
                  <div>
                    <dt>{{ t('taskManagement.list.startedAt') }}</dt>
                    <dd>{{ formatDate(task.started_at) }}</dd>
                  </div>
                  <div>
                    <dt>{{ t('taskManagement.list.duration') }}</dt>
                    <dd class="task-card-duration">
                      {{ formatDuration(task.duration) }}
                    </dd>
                  </div>
                </dl>
              </button>
              <RowActionMenu
                class="task-list-card-actions"
                :actions="detailActions"
                :label="`${t('common.moreActions')} — ${task.task_name || task.task_id}`"
                mobile-sheet
                @select="handlePreview(task)"
              />
            </div>
          </div>
          <div
            class="task-list-table-wrap"
            role="region"
            :aria-label="t('taskManagement.list.title')"
            tabindex="0"
          >
            <table class="task-list-table">
              <thead>
                <tr>
                  <th>{{ t('taskManagement.list.taskName') }}</th>
                  <th class="task-list-module">
                    {{ t('taskManagement.list.module') }}
                  </th>
                  <th>{{ t('taskManagement.list.status') }}</th>
                  <th>{{ t('taskManagement.list.duration') }}</th>
                  <th>{{ t('taskManagement.list.startedAt') }}</th>
                  <th class="task-list-owner">
                    {{ t('taskManagement.list.createdBy') }}
                  </th>
                  <th class="task-list-actions-header">
                    <span class="sr-only">{{ t('common.moreActions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="task in tasks"
                  :key="task.id"
                  @click="openRowPreview($event, task)"
                >
                  <td>
                    <button
                      type="button"
                      class="task-name"
                      @click.stop="handlePreview(task)"
                    >
                      {{ task.task_name || '–' }}</button
                    ><small :title="task.task_id">{{
                      task.task_id || '–'
                    }}</small>
                  </td>
                  <td class="task-mono task-list-module">
                    <span :title="task.module">{{ task.module || '–' }}</span>
                  </td>
                  <td><TaskExecutionStatus :status="task.status" /></td>
                  <td class="task-mono">{{ formatDuration(task.duration) }}</td>
                  <td class="task-mono">{{ formatDate(task.started_at) }}</td>
                  <td class="task-list-owner">
                    <span
                      class="task-owner"
                      :title="task.created_by_username"
                      >{{ task.created_by_username || '–' }}</span
                    >
                  </td>
                  <td class="task-list-actions-cell" @click.stop>
                    <RowActionMenu
                      :actions="detailActions"
                      :label="`${t('common.moreActions')} — ${task.task_name || task.task_id}`"
                      prototype-desktop
                      @select="handlePreview(task)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <PaginationBar
            v-model:page-size="pageSize"
            :current-page="currentPage"
            :total="totalCount"
            prototype
            numbered
            @page-size-change="handlePageSizeChange"
            @update:current-page="goToPage"
          />
        </template>
      </div>
      <TaskExecutionDetailPanel
        :show="showPreviewModal"
        :task="selectedTask"
        :details-loading="selectedTaskDetailsLoading"
        :details-error="selectedTaskDetailsError"
        @load-details="loadSelectedTaskDetails"
        @close="closePreview"
      />
    </div>
  </AdminLayout>
</template>

<script setup>
import { ref, computed, nextTick, onBeforeUnmount, onMounted, watch } from 'vue'
import {
  ChevronDown,
  Eye,
  List,
  ListFilter,
  RefreshCw,
  Search,
  X
} from '@lucide/vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { formatZonedTimestamp } from '@/utils/timezone'
import { useDebounce } from '@/composables/useDebounce'
import { useIsMobile } from '@/composables/useIsMobile'
import { useToast } from '@/composables/useToast'
import { extractResponseData } from '@/utils/api'
import { formatDuration } from '@/utils/formatting'
import { taskManagementApi } from '@/admin/api'
import { defaultUsageDateRange } from '@/admin/utils/llmUsageDates'
import { usePreferencesStore } from '@/store/preferences'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDateInput from '@/components/ui/BaseDateInput.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import TaskExecutionStatus from '@/components/task-management/TaskExecutionStatus.vue'
import TaskExecutionDetailPanel from '@/components/task-management/TaskExecutionDetailPanel.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'

const { t } = useI18n()
const detailActions = computed(() => [
  { key: 'details', label: t('common.viewDetails'), icon: Eye }
])
const { showError } = useToast()
const route = useRoute()
const preferencesStore = usePreferencesStore()

function getDefaultDetailDateRange() {
  return defaultUsageDateRange(preferencesStore.currentTimezone || 'UTC')
}

const defaultDateRange = getDefaultDetailDateRange()
const loading = ref(false)
const hasLoaded = ref(false)
const tasks = ref([])
const statusCounts = ref(null)
const searchQuery = ref('')
const searchInputRef = ref(null)
const taskListPanelRef = ref(null)
const taskListPanelWidth = ref(0)
const filterToolbarRef = ref(null)
const { isMobile: mobileToolbar } = useIsMobile(821)
const { isMobile: narrowToolbar } = useIsMobile(941)
const compactFilters = computed(
  () => !mobileToolbar.value && narrowToolbar.value
)
// Keep the prototype's single row until the full product toolbar fits.
const extraFiltersCompact = computed(
  () =>
    mobileToolbar.value ||
    (!compactFilters.value &&
      taskListPanelWidth.value >= 813 &&
      taskListPanelWidth.value < 1092)
)
const refreshButtonRef = ref(null)
const loadErrorRef = ref(null)
const filterModule = ref('')
const filterTaskName = ref('')
const filterStatus = ref('')
const loadError = ref('')
let listRequestId = 0
let previewRequestId = 0
let mounted = true
const filterUserId = ref('')
const filterStartDate = ref(defaultDateRange.startDate)
const filterEndDate = ref(defaultDateRange.endDate)
const hasActiveFilters = computed(
  () =>
    !!(
      searchQuery.value ||
      filterStatus.value ||
      filterModule.value ||
      filterTaskName.value ||
      filterUserId.value ||
      filterStartDate.value ||
      filterEndDate.value
    )
)
const userOptions = ref([])
const secondaryFiltersOpen = ref(false)
const secondaryFilterSummary = computed(() => {
  const owner = filterUserId.value
  const start = filterStartDate.value
  const end = filterEndDate.value
  return [
    {
      key: 'module',
      label: t('taskManagement.list.module'),
      value: filterModule.value
    },
    {
      key: 'type',
      label: t('taskManagement.list.taskTypeFilter'),
      value: filterTaskName.value
    },
    {
      key: 'owner',
      label: t('taskManagement.list.userFilter'),
      value: owner
        ? userOptions.value.find((user) => String(user.id) === String(owner))
            ?.label || owner
        : ''
    },
    {
      key: 'dates',
      label: t(
        start && end
          ? 'taskManagement.list.dateRange'
          : start
            ? 'lensRuns.startDate'
            : 'lensRuns.endDate'
      ),
      value: start && end ? `${start} – ${end}` : start || end
    }
  ].filter(({ value }) => value)
})
const summaryNeedsFullRow = computed(() =>
  secondaryFilterSummary.value.some(({ key }) => key !== 'dates')
)
const toolbarFilterSummary = computed(() =>
  extraFiltersCompact.value && !mobileToolbar.value
    ? secondaryFilterSummary.value.filter(
        ({ key }) => key === 'owner' || key === 'dates'
      )
    : secondaryFilterSummary.value
)
const extraFilterTitle = computed(() =>
  toolbarFilterSummary.value
    .map(({ label, value }) => `${label}: ${value}`)
    .join(' · ')
)
const extraFiltersCustomized = computed(
  () =>
    !!filterUserId.value ||
    (mobileToolbar.value && !!(filterModule.value || filterTaskName.value)) ||
    filterStartDate.value !== defaultDateRange.startDate ||
    filterEndDate.value !== defaultDateRange.endDate
)
const moduleOptions = ref([])
const taskNameOptions = ref([])
let optionsRequestId = 0
const showPreviewModal = ref(false)
const selectedTask = ref(null)
const selectedTaskDetailsLoading = ref(false)
const selectedTaskDetailsError = ref('')
const selectedTaskDetailsLoadedId = ref(null)
let selectedTaskDetailsRequestId = null
const currentPage = ref(1)
const totalCount = ref(0)
const pageSize = ref(20)
const processingRefreshTimer = ref(null)
const processingRefreshInFlight = ref(false)

const PROCESSING_STATUSES = new Set(['PENDING', 'STARTED', 'RETRY'])
const BASIC_METADATA_FIELDS = [
  'type',
  'trigger',
  'datasource_uuid',
  'datasource_name',
  'source_type',
  'repo_url',
  'branch',
  'auth_scheme',
  'document_url',
  'app_token',
  'doc_ids',
  'sync_mode',
  'folder_url',
  'folder_token',
  'recursive',
  'max_depth',
  'credential_configured',
  'lensnode_uuid',
  'lensnode_name',
  'target_path',
  'conversion',
  'conversion_enabled',
  'sync_policy',
  'sync_interval_seconds',
  'phase',
  'overall_progress_percent',
  'phase_progress',
  'progress_counts',
  'last_substantive_progress_at'
].join(',')

function isProcessingStatus(status) {
  return PROCESSING_STATUSES.has(String(status || '').toUpperCase())
}

function formatDate(val) {
  return formatZonedTimestamp(val, preferencesStore.currentTimezone)
}

async function loadTasks() {
  const requestId = ++listRequestId
  const requestedPage = currentPage.value
  loading.value = true
  try {
    const params = {
      page: requestedPage,
      page_size: pageSize.value,
      include_metadata: false,
      include_status_counts: true,
      my_tasks: 'false',
      timezone: preferencesStore.currentTimezone || 'UTC'
    }
    if (filterStatus.value) params.status = filterStatus.value
    if (filterModule.value) {
      params.module = filterModule.value
    }
    if (filterTaskName.value) params.task_name = filterTaskName.value
    if (filterUserId.value) {
      params.created_by = filterUserId.value
    }
    if (filterStartDate.value) {
      params.start_date = filterStartDate.value
    }
    if (filterEndDate.value) {
      params.end_date = filterEndDate.value
    }
    if (searchQuery.value.trim()) {
      params.keyword = searchQuery.value.trim()
    }
    const res = await taskManagementApi.getExecutions(params)
    if (requestId !== listRequestId) return
    const data = extractResponseData(res)
    const list =
      data?.results ?? data?.list ?? (Array.isArray(data) ? data : [])
    const serverTotal = data?.count ?? data?.pagination?.total
    const hasServerPagination =
      serverTotal != null && Number.isFinite(Number(serverTotal))
    const total = hasServerPagination ? Number(serverTotal) : list.length
    const offset = (requestedPage - 1) * pageSize.value
    const pageTasks = hasServerPagination
      ? list
      : list.slice(offset, offset + pageSize.value)
    if (requestedPage > 1 && (!pageTasks.length || offset >= total)) {
      currentPage.value = 1
      return await loadTasks()
    }
    tasks.value = pageTasks
    statusCounts.value = data?.status_counts ?? null
    totalCount.value = total
    hasLoaded.value = true
    loadError.value = ''
  } catch (e) {
    if (requestId !== listRequestId) return
    if (requestedPage > 1 && e?.response?.status === 404) {
      currentPage.value = 1
      return await loadTasks()
    }
    const response = e?.response
    const fields = response?.data?.data ?? response?.data
    loadError.value =
      response?.status === 400 && fields?.keyword
        ? t('taskManagement.list.invalidSearch')
        : t('management.platformOverviewRetryHint')
    tasks.value = []
    statusCounts.value = null
    totalCount.value = 0
  } finally {
    if (requestId === listRequestId) loading.value = false
  }
}

async function retryTasks() {
  const restoreFocus = loadErrorRef.value?.contains(document.activeElement)
  await loadTasks()
  await nextTick()
  if (restoreFocus && document.activeElement === document.body) {
    const target = loadError.value
      ? loadErrorRef.value?.querySelector('button')
      : searchInputRef.value || refreshButtonRef.value?.$el
    target?.focus()
  }
}

async function refreshProcessingTasks() {
  if (processingRefreshInFlight.value || loading.value || loadError.value) {
    return
  }

  const processingTasks = tasks.value.filter((task) =>
    isProcessingStatus(task.status)
  )
  if (!processingTasks.length) {
    return
  }

  processingRefreshInFlight.value = true
  const requestId = listRequestId
  try {
    const results = await Promise.allSettled(
      processingTasks.map((task) =>
        taskManagementApi.getExecution(task.id, {
          include_metadata: false
        })
      )
    )
    if (!mounted || requestId !== listRequestId) return
    const refreshedById = new Map()
    let missingTask = false
    results.forEach((result) => {
      if (result.status === 'rejected') {
        missingTask ||= result.reason?.response?.status === 404
        return
      }
      const row = extractResponseData(result.value)
      if (row?.id == null) {
        return
      }
      refreshedById.set(String(row.id), row)
    })
    const needsReload =
      missingTask ||
      processingTasks.some((task) => {
        const status = refreshedById.get(String(task.id))?.status
        return status && status !== task.status
      })
    if (!needsReload && refreshedById.size) {
      tasks.value = tasks.value.map((task) =>
        refreshedById.has(String(task.id))
          ? { ...task, ...refreshedById.get(String(task.id)) }
          : task
      )
    }
    if (
      showPreviewModal.value &&
      selectedTask.value &&
      refreshedById.has(String(selectedTask.value.id))
    ) {
      const refreshed = refreshedById.get(String(selectedTask.value.id))
      selectedTask.value = {
        ...selectedTask.value,
        ...refreshed,
        metadata: selectedTask.value.metadata
      }
      if (selectedTaskDetailsLoadedId.value === String(selectedTask.value.id)) {
        void loadSelectedTaskDetails({ force: true, silent: true })
      }
    }
    if (needsReload && mounted && requestId === listRequestId) {
      await loadTasks()
    }
  } finally {
    processingRefreshInFlight.value = false
  }
}

function startProcessingRefresh() {
  stopProcessingRefresh()
  processingRefreshTimer.value = window.setInterval(
    refreshProcessingTasks,
    3000
  )
}

function stopProcessingRefresh() {
  if (!processingRefreshTimer.value) {
    return
  }
  window.clearInterval(processingRefreshTimer.value)
  processingRefreshTimer.value = null
}

function onFilterChange() {
  cancelDebounce()
  currentPage.value = 1
  loadTasks()
}

function clearSearch() {
  searchQuery.value = ''
  onFilterChange()
  nextTick(() => searchInputRef.value?.focus())
}

function clearFilters() {
  searchQuery.value = ''
  filterStatus.value = ''
  filterModule.value = ''
  filterTaskName.value = ''
  filterUserId.value = ''
  filterStartDate.value = ''
  filterEndDate.value = ''
  onFilterChange()
  nextTick(() => searchInputRef.value?.focus())
}

function handlePageSizeChange() {
  currentPage.value = 1
  return loadTaskPage('[role="combobox"]')
}

function goToPage(page) {
  if (loading.value || page === currentPage.value) return
  currentPage.value = page
  return loadTaskPage('[aria-current="page"]')
}

async function loadTaskPage(focusSelector) {
  const footerSelector = '.admin-prototype-pagination'
  const restoreFocus = taskListPanelRef.value
    ?.querySelector(footerSelector)
    ?.contains(document.activeElement)
  await loadTasks()
  await nextTick()
  if (
    !restoreFocus ||
    loading.value ||
    document.activeElement !== document.body
  ) {
    return
  }
  const target =
    loadErrorRef.value?.querySelector('button') ??
    taskListPanelRef.value?.querySelector(
      `${footerSelector} ${focusSelector}`
    ) ??
    searchInputRef.value
  target?.focus()
}

async function fetchFilterOptions() {
  const requestId = ++optionsRequestId
  try {
    const { modules, task_names, owners } =
      await taskManagementApi.getFilterOptions()
    if (!mounted || requestId !== optionsRequestId) return
    moduleOptions.value = modules
    taskNameOptions.value = task_names
    if (owners !== undefined) userOptions.value = owners
  } catch {
    if (mounted && requestId === optionsRequestId) showError(t('common.error'))
  }
}

function refreshTasks() {
  fetchFilterOptions()
  loadTasks()
}

const statusTabs = computed(() =>
  [
    { value: '', label: t('common.all') },
    { value: 'SUCCESS', label: t('taskManagement.stats.success') },
    { value: 'FAILURE', label: t('taskManagement.stats.failure') },
    { value: 'STARTED', label: t('taskManagement.stats.started') },
    { value: 'PENDING', label: t('taskManagement.stats.pending') }
  ].map((tab) => ({
    ...tab,
    count: statusCounts.value?.[tab.value.toLowerCase() || 'all']
  }))
)
function revealStatusTab(event) {
  const button = event.currentTarget
  const strip = button.parentElement
  if (strip.scrollWidth > strip.clientWidth) {
    button.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
}
function selectStatus(value) {
  filterStatus.value = value
  onFilterChange()
}
const { debouncedFn: debouncedLoad, cancel: cancelDebounce } = useDebounce(
  () => {
    currentPage.value = 1
    loadTasks()
  },
  300
)
function onSearchInput() {
  listRequestId += 1
  loading.value = true
  debouncedLoad()
}

function openRowPreview(event, task) {
  event.currentTarget
    .querySelector('.task-name')
    ?.focus({ preventScroll: true })
  void handlePreview(task)
}

async function handlePreview(task) {
  const requestId = ++previewRequestId
  try {
    selectedTaskDetailsLoading.value = false
    selectedTaskDetailsError.value = ''
    selectedTaskDetailsLoadedId.value = null
    const res = await taskManagementApi.getExecution(task.id, {
      include_metadata: true,
      metadata_fields: BASIC_METADATA_FIELDS
    })
    if (!mounted || requestId !== previewRequestId) return
    selectedTask.value = extractResponseData(res)
    showPreviewModal.value = true
  } catch (e) {
    if (!mounted || requestId !== previewRequestId) return
    showError(t('common.error'))
  }
}

function closePreview() {
  previewRequestId += 1
  showPreviewModal.value = false
}

async function loadSelectedTaskDetails(options = {}) {
  const taskId = selectedTask.value?.id
  const requestId = previewRequestId
  if (
    !taskId ||
    selectedTaskDetailsRequestId === requestId ||
    (!options.force && selectedTaskDetailsLoadedId.value === String(taskId))
  ) {
    return
  }
  selectedTaskDetailsRequestId = requestId
  if (!options.silent) {
    selectedTaskDetailsLoading.value = true
  }
  try {
    const res = await taskManagementApi.getExecution(taskId, {
      include_metadata: true
    })
    const detail = extractResponseData(res)
    if (
      !mounted ||
      requestId !== previewRequestId ||
      String(selectedTask.value?.id) !== String(taskId)
    ) {
      return
    }
    selectedTask.value = {
      ...selectedTask.value,
      ...detail
    }
    selectedTaskDetailsLoadedId.value = String(taskId)
    selectedTaskDetailsError.value = ''
  } catch (e) {
    if (!options.silent && mounted && requestId === previewRequestId) {
      selectedTaskDetailsError.value = t('common.loadFailed')
    }
  } finally {
    if (selectedTaskDetailsRequestId === requestId) {
      selectedTaskDetailsRequestId = null
    }
    if (
      !options.silent &&
      mounted &&
      requestId === previewRequestId &&
      String(selectedTask.value?.id) === String(taskId)
    ) {
      selectedTaskDetailsLoading.value = false
    }
  }
}

async function openInitialExecution() {
  const executionId = route.query.execution_id
  if (!executionId) return
  await handlePreview({ id: executionId })
}

watch(
  taskListPanelRef,
  (panel, _previous, onCleanup) => {
    if (!panel) return
    taskListPanelWidth.value = panel.clientWidth
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => {
      taskListPanelWidth.value = entry.contentRect.width
    })
    observer.observe(panel)
    onCleanup(() => observer.disconnect())
  },
  { flush: 'post' }
)

watch(extraFiltersCompact, (isCompact) => {
  const toolbar = filterToolbarRef.value
  const doc = toolbar?.ownerDocument
  const focused = doc?.activeElement
  if (!focused || !toolbar.contains(focused)) return

  if (
    isCompact &&
    focused.matches('#task-list-owner-filter, .task-list-dates input')
  ) {
    secondaryFiltersOpen.value = true
  }
  if (isCompact || !focused.matches('.task-list-extra-toggle')) return

  nextTick(() => {
    if (filterToolbarRef.value !== toolbar || extraFiltersCompact.value) return
    if (doc.activeElement !== focused && doc.activeElement !== doc.body) return
    const target = toolbar.querySelector(
      compactFilters.value
        ? '.task-list-more-filters'
        : '#task-list-owner-filter'
    )
    ;(target ?? searchInputRef.value)?.focus()
  })
})

watch(mobileToolbar, (isMobile) => {
  const toolbar = filterToolbarRef.value
  const doc = toolbar?.ownerDocument
  const focused = doc?.activeElement
  if (
    !focused?.matches('.admin-status-tabs button') ||
    !toolbar.contains(focused)
  )
    return

  const index = Array.from(focused.parentElement.children).indexOf(focused)
  nextTick(() => {
    if (filterToolbarRef.value !== toolbar || mobileToolbar.value !== isMobile)
      return
    if (doc.activeElement !== focused && doc.activeElement !== doc.body) return
    toolbar.querySelectorAll('.admin-status-tabs button')[index]?.focus()
  })
})

// Read focus before Vue replaces the breakpoint-specific buttons.
watch([compactFilters, mobileToolbar], ([isCompact, isMobile]) => {
  const toolbar = filterToolbarRef.value
  const doc = toolbar?.ownerDocument
  const focused = doc?.activeElement
  if (!focused || !toolbar.contains(focused)) return

  if (
    isCompact &&
    focused.matches(
      '.task-list-secondary-selects button[role="combobox"], .task-list-dates input'
    )
  ) {
    secondaryFiltersOpen.value = true
  }

  const leavingDisclosure =
    !isCompact && focused.matches('.task-list-more-filters')
  const clearSelector = isCompact
    ? '.task-list-clear-filters-compact'
    : isMobile
      ? '.task-list-clear-filters-mobile'
      : '.task-list-clear-filters-wide'
  const leavingClear =
    focused.matches('.task-list-clear-filters') &&
    !focused.matches(clearSelector)
  if (!leavingDisclosure && !leavingClear) return

  nextTick(() => {
    if (
      filterToolbarRef.value !== toolbar ||
      compactFilters.value !== isCompact ||
      mobileToolbar.value !== isMobile
    )
      return
    if (doc.activeElement !== focused && doc.activeElement !== doc.body) return

    const target = leavingDisclosure
      ? (toolbar.querySelector('.task-list-extra-toggle') ??
        toolbar.querySelector(
          '.task-list-secondary-selects button[role="combobox"]:enabled'
        ) ??
        toolbar.querySelector('.task-list-dates input:enabled'))
      : toolbar.querySelector('.task-list-clear-filters')
    const fallback = target ?? searchInputRef.value
    fallback?.focus()
  })
})

watch(
  () => preferencesStore.currentTimezone,
  () => {
    currentPage.value = 1
    loadTasks()
  }
)

onMounted(async () => {
  fetchFilterOptions()
  await loadTasks()
  if (!mounted) return
  await openInitialExecution()
  if (!mounted) return
  startProcessingRefresh()
})

onBeforeUnmount(() => {
  mounted = false
  optionsRequestId += 1
  previewRequestId += 1
  stopProcessingRefresh()
  cancelDebounce()
  listRequestId += 1
})
</script>

<style scoped>
.task-list-page {
  width: 100%;
}
.task-list-heading {
  margin-bottom: 12px;
}
.task-list-heading > button {
  border: 1px solid var(--sl-border-default);
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  box-shadow: none;
}
.task-list-panel {
  display: flex;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.task-list-toolbar {
  --task-list-filter-height: 34px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--sl-border-default);
}
.task-list-status-row,
.task-list-primary-search,
.task-list-secondary-selects,
.task-list-primary-selects {
  display: contents;
}
.task-list-filter-summary {
  display: none;
}
.task-list-toolbar .admin-status-tabs {
  order: 0;
  max-width: 100%;
  overflow-x: auto;
  padding: 2px;
}
.task-list-toolbar .admin-status-tabs button {
  flex-shrink: 0;
  min-width: var(--task-list-filter-height);
  height: calc(var(--task-list-filter-height) - 4px);
  padding-inline: 7px;
}
.task-list-toolbar .admin-status-tabs button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.task-list-toolbar .admin-toolbar-search {
  order: 0;
  flex: 1 1 128px;
  min-width: 112px;
  max-width: 220px;
  height: var(--task-list-filter-height);
  padding-inline: 8px;
}
.task-list-toolbar .admin-toolbar-search input::-webkit-search-cancel-button {
  display: none;
}
.task-list-toolbar .admin-filter-chip {
  flex: 0 1 110px;
  min-width: 0;
}
.task-list-toolbar .admin-filter-chip :deep(button[role='combobox']) {
  min-height: var(--task-list-filter-height);
  height: var(--task-list-filter-height);
  padding-inline: 8px 24px;
}
.task-list-toolbar .admin-filter-chip :deep(button > svg) {
  right: 6px;
}
.task-list-option {
  display: grid;
  min-width: 0;
  align-content: center;
  overflow-wrap: anywhere;
}
.task-list-date-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  max-width: 100%;
  gap: 6px;
}
.task-list-dates {
  display: grid;
  width: 250px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  column-gap: 6px;
  color: var(--sl-text-muted);
  font-size: 12px;
}
.task-list-dates :deep(label),
.task-list-dates :deep(input) {
  min-width: 0;
  width: 100%;
  height: var(--task-list-filter-height);
}
.task-list-dates :deep(input) {
  padding-inline: 6px 24px;
  font-size: 12.5px;
}
.task-list-dates :deep(label > span) {
  left: 6px;
  right: 24px;
  font-size: 12.5px;
}
.task-list-dates :deep(svg) {
  right: 6px;
}
.task-list-clear-filters {
  height: var(--task-list-filter-height);
  padding-inline: 8px;
  white-space: nowrap;
}
.task-list-clear-filters-wide {
  width: var(--task-list-filter-height);
  min-width: var(--task-list-filter-height);
  padding: 0;
}
.task-list-table-wrap {
  min-height: 0;
  overflow: auto;
  container: task-list-table / inline-size;
}
.task-list-table {
  width: 100%;
  min-width: 648px;
  border-collapse: collapse;
  table-layout: fixed;
}
.task-list-table th {
  height: 40px;
  padding: 0 16px;
  border-bottom: 1px solid var(--sl-border-default);
  color: var(--sl-text-muted);
  text-align: left;
  font-size: 13px;
  font-weight: 500;
}
.task-list-table th:first-child {
  width: 39%;
}
.task-list-table th:nth-child(2) {
  width: 14%;
}
.task-list-table th:nth-child(3) {
  width: 11%;
}
.task-list-table th:nth-child(4) {
  width: 10%;
}
.task-list-table th:nth-child(5) {
  width: 16%;
}
.task-list-table th:nth-child(6) {
  width: 10%;
}
.task-list-table th.task-list-actions-header {
  width: 44px;
  padding: 0;
}
.task-list-table td.task-list-actions-cell {
  padding: 0;
  text-align: center;
}
.task-list-actions-cell :deep(.row-action-trigger svg) {
  transform: rotate(90deg);
}
.task-list-table td {
  height: 56px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
  color: var(--sl-text-primary);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.task-list-table tbody tr {
  cursor: pointer;
}
.task-list-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.task-list-table tr:last-child td {
  border-bottom: 0;
}
.task-name {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  text-align: left;
  white-space: nowrap;
  font-family: ui-monospace, monospace;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.3;
}
.task-list-table small,
.task-list-card small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin-top: 3px;
  color: var(--sl-text-subtle);
  font:
    12px/1.2 ui-monospace,
    monospace;
}
.task-owner {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-mono {
  color: var(--sl-text-muted) !important;
  font:
    12px/1.4 ui-monospace,
    monospace !important;
}
.task-list-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 11px;
  padding: 56px 20px;
  color: var(--sl-text-muted);
  text-align: center;
}
.task-list-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.task-list-empty strong {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
}
.task-list-empty p {
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.task-list-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
.task-list-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.task-list-skeleton {
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
  animation: task-list-shimmer 1.3s infinite linear;
}
.task-list-skeleton-icon {
  height: 30px;
  border-radius: 6px;
}
.task-list-skeleton-title {
  width: 60%;
  height: 12px;
  margin-bottom: 6px;
}
.task-list-skeleton-subtitle {
  width: 35%;
  height: 9px;
}
.task-list-skeleton-meta {
  height: 14px;
}
@keyframes task-list-shimmer {
  to {
    background-position: -200% 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .task-list-skeleton {
    animation: none;
  }
}
.task-list-mobile {
  display: none;
}
.task-list-panel :deep(.admin-prototype-pagination) {
  padding-block: 9px;
}
@media (821px <= width <= 1170px) {
  .task-list-table th,
  .task-list-table td {
    padding-inline: 12px;
  }
  .task-list-table th:first-child {
    width: 31%;
  }
  .task-list-table th:nth-child(5) {
    width: 22%;
  }
  .task-list-table th:nth-child(6) {
    width: 12%;
  }
}
@container task-list-table (width < 648px) {
  .task-list-table {
    min-width: 0;
  }
  .task-list-table :is(th, td):not(:last-child) {
    padding-inline: 8px;
  }
  .task-list-table :is(th, td):first-child {
    padding-inline-start: 16px;
  }
  .task-list-table th:first-child {
    width: auto;
  }
  .task-list-table th:nth-child(2) {
    width: 104px;
  }
  .task-list-table th:nth-child(3) {
    width: 106px;
  }
  .task-list-table th:nth-child(4) {
    width: 66px;
  }
  .task-list-table th:nth-child(5) {
    width: 94px;
  }
  .task-list-module span {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .task-list-owner {
    display: none;
  }
}
@container task-list-table (width < 580px) {
  .task-list-module {
    display: none;
  }
}
@media (min-width: 821px) {
  .task-list-toolbar {
    row-gap: 8px;
    padding-block: 12px;
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  .task-list-page .task-list-heading > [data-ui-button] {
    min-height: 44px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .task-list-toolbar {
    --task-list-filter-height: 44px;
  }
  .task-list-toolbar .admin-status-tabs button {
    height: var(--task-list-filter-height);
  }
  .task-list-toolbar .admin-toolbar-search {
    height: calc(var(--task-list-filter-height) + 2px);
  }
  .task-list-toolbar .platform-list-search-clear {
    flex-basis: 44px;
    width: 44px;
    height: 44px;
  }
  .task-list-option {
    min-height: 28px;
  }
}
@media (max-width: 820px) {
  .task-list-panel :deep(.admin-prototype-pagination) {
    row-gap: 4px;
    padding-block: 2px;
  }
  .task-list-toolbar {
    row-gap: 4px;
    padding-block: 6px 4px;
  }
  .task-list-toolbar .admin-toolbar-search {
    flex: 0 0 100%;
    max-width: none;
    padding-inline: 14px;
  }
  .task-list-toolbar .admin-toolbar-search > svg {
    flex-shrink: 0;
  }
  .task-list-toolbar .admin-toolbar-search input {
    padding-inline-start: 7px;
  }
  .task-list-toolbar .admin-status-tabs {
    padding-block: 0;
  }
  @media (pointer: fine) {
    .task-list-toolbar .admin-status-tabs {
      gap: 2px;
      padding: 3px;
    }
    .task-list-toolbar .admin-status-tabs button {
      height: 28px;
    }
  }
  .task-list-primary-selects {
    display: flex;
    flex: 1 1 258px;
    min-width: 0;
    max-width: 326px;
    gap: 8px;
  }
  .task-list-primary-selects .admin-filter-chip {
    flex: 1 1 0;
  }
  .task-list-primary-selects .admin-filter-chip:nth-child(2) {
    flex-grow: 1.25;
  }
  .task-list-primary-selects [data-ui-button] {
    flex: 0 0 var(--task-list-filter-height);
    min-width: var(--task-list-filter-height);
    height: var(--task-list-filter-height);
    padding: 0;
  }
  .task-list-date-actions {
    flex: 1 0 100%;
  }
  .task-list-date-actions[data-open='false'] {
    display: contents;
  }
  .task-list-dates {
    flex: 0 1 250px;
  }
  .task-list-filter-summary {
    display: block;
    flex: 1 0 100%;
    min-width: 0;
    margin: 0;
    color: var(--sl-text-muted);
    font-size: 12px;
    line-height: 16px;
    overflow-wrap: anywhere;
  }
  .task-list-filter-summary dt,
  .task-list-filter-summary dd {
    display: inline;
  }
  .task-list-filter-summary dd {
    margin-inline-start: 4px;
    color: var(--sl-text-primary);
  }
  .task-list-heading {
    flex-wrap: wrap;
    gap: 10px;
  }
  .task-list-heading > [data-ui-button] {
    position: relative;
  }
  .task-list-heading > [data-ui-button]::after {
    position: absolute;
    inset: -3px -1px;
    border-radius: inherit;
    content: '';
  }
  .task-list-table-wrap {
    display: none;
  }
  .task-list-mobile {
    display: block;
  }
  .task-list-card-row {
    position: relative;
    border-bottom: 1px solid var(--sl-border-default);
  }
  .task-list-card-row:last-child {
    border-bottom: 0;
  }
  .task-list-card {
    display: block;
    width: 100%;
    padding: 12px 14px 26px;
    color: var(--sl-text-primary);
    text-align: left;
  }
  .task-list-card:focus-visible {
    outline: 2px solid var(--sl-accent);
    outline-offset: -2px;
  }
  @media (hover: hover) {
    .task-list-card-row:hover {
      background: var(--sl-bg-hover);
    }
  }
  .task-list-card-actions {
    position: absolute;
    right: 6px;
    bottom: 7px;
  }
  .task-list-card-actions :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }
  .task-list-card-actions :deep(.row-action-trigger svg) {
    width: 15px;
    height: 15px;
    transform: rotate(90deg);
  }
  .task-card-heading strong {
    display: block;
    overflow-wrap: anywhere;
    font:
      600 12.5px/1.3 'JetBrains Mono',
      ui-monospace,
      monospace;
  }
  .task-card-heading {
    padding-top: 3px;
  }
  .task-list-card small {
    margin-top: 2px;
    font-family: 'JetBrains Mono', ui-monospace, monospace;
    font-size: 10.5px;
  }
  .task-list-card dl {
    margin-top: 6px;
    padding-right: 44px;
  }
  .task-list-card dl > div {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding: 3px 0;
  }
  .task-list-card dt {
    flex: 0 0 76px;
    color: var(--sl-text-subtle);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
  }
  .task-list-card .task-card-duration {
    font-family: 'JetBrains Mono', ui-monospace, monospace;
  }
  .task-list-card dd {
    min-width: 0;
    overflow-wrap: anywhere;
    color: var(--sl-text-muted);
    font-size: 12px;
    line-height: 1.4;
  }
}
@media (621px <= width <= 820px) {
  .task-list-toolbar .admin-status-tabs {
    /* Leave room for the primary filters on the second row. */
    max-width: calc(100% - 266px);
  }
}
@media (821px <= width <= 940px) {
  .task-list-primary-search {
    display: flex;
    flex: 1 1 214px;
    min-width: 208px;
    align-items: center;
    gap: 8px;
  }
  .task-list-toolbar .task-list-primary-search .admin-toolbar-search {
    flex: 1 1 auto;
  }
}
@media (821px <= width <= 940px) {
  .task-list-status-row {
    display: flex;
    flex: 1 1 200px;
    min-width: 0;
  }
  .task-list-toolbar .admin-toolbar-search {
    flex-basis: 120px;
    min-width: 120px;
    max-width: none;
  }
  .task-list-toolbar .task-list-more-filters {
    display: inline-flex;
    flex-shrink: 0;
    gap: 4px;
    min-width: 44px;
    min-height: var(--task-list-filter-height);
    height: auto;
    padding-inline: 8px;
  }
  .task-list-more-filters[aria-expanded='true'] svg {
    transform: rotate(180deg);
  }
  .task-list-secondary-selects[data-open='false'],
  .task-list-date-actions[data-open='false'] .task-list-dates {
    display: none;
  }
  .task-list-toolbar .admin-filter-chip {
    flex: 1 1 calc((100% - 16px) / 3);
  }
  .task-list-date-actions {
    flex: 1 1 100%;
  }
  .task-list-date-actions[data-open='false'] {
    display: contents;
  }
  .task-list-dates {
    flex: 1 1 216px;
  }
  .task-list-date-actions[data-open='false'] .task-list-filter-summary {
    display: block;
    flex: 1 1 150px;
    min-width: 0;
    margin: 0;
    color: var(--sl-text-muted);
    font-size: 12px;
    line-height: 16px;
    overflow-wrap: anywhere;
  }
  .task-list-date-actions[data-open='false'] .task-list-filter-summary-full {
    flex-basis: 100%;
  }
  .task-list-filter-summary dt,
  .task-list-filter-summary dd {
    display: inline;
  }
  .task-list-filter-summary dd {
    margin-inline-start: 4px;
    color: var(--sl-text-primary);
  }
}
@media (821px <= width <= 940px) {
  .task-list-status-row {
    flex-basis: 100%;
  }
}
@media (max-width: 360px) {
  .task-list-toolbar .admin-status-tabs button {
    padding-inline: 6px;
  }
}
@media (min-width: 1240px) {
  .task-list-toolbar {
    column-gap: 6px;
  }
  .task-list-toolbar .admin-status-tabs button {
    padding-inline: 5px;
  }
  .task-list-toolbar .admin-toolbar-search {
    flex-basis: 96px;
    min-width: 96px;
  }
  .task-list-toolbar .admin-filter-chip {
    flex-basis: clamp(84px, calc(10vw - 40px), 100px);
  }
  .task-list-dates {
    width: clamp(216px, calc(20vw - 40px), 240px);
  }
  .task-list-toolbar[data-extra-compact='false'] .admin-status-tabs {
    max-width: max(320px, calc(100% - 684px - var(--task-list-filter-height)));
  }
}
.task-list-toolbar[data-extra-compact='true'] {
  column-gap: 6px;
}
.task-list-toolbar[data-extra-compact='true'] .admin-status-tabs {
  /* Reserve the minimum widths of search, filters, disclosure, and clear. */
  max-width: calc(100% - 441px - var(--task-list-filter-height));
}
.task-list-toolbar[data-extra-compact='true'] .admin-status-tabs button {
  padding-inline: 5px;
}
.task-list-toolbar[data-extra-compact='true'] .admin-toolbar-search {
  flex-basis: 100px;
  min-width: 100px;
  max-width: 280px;
}
.task-list-toolbar[data-extra-compact='true'] .admin-filter-chip {
  flex: 0 1 90px;
}
.task-list-toolbar[data-extra-compact='true']
  .task-list-primary-selects
  .admin-filter-chip:nth-child(2) {
  flex-basis: 114px;
}
.task-list-toolbar[data-extra-compact='true'] .task-list-extra-toggle {
  flex-shrink: 0;
  gap: 4px;
  min-height: var(--task-list-filter-height);
  height: var(--task-list-filter-height);
  padding-inline: 8px;
}
.task-list-toolbar[data-extra-compact='true']
  .task-list-extra-toggle[aria-expanded='true']
  svg {
  transform: rotate(180deg);
}
.task-list-toolbar[data-extra-compact='true']
  .task-list-date-actions[data-open='false'] {
  display: contents;
}
.task-list-toolbar[data-extra-compact='true']
  .task-list-date-actions[data-open='false']
  .task-list-filter-summary {
  display: block;
  order: 1;
  flex: 1 0 100%;
  min-width: 0;
  margin: 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 16px;
  overflow-wrap: anywhere;
}
.task-list-toolbar[data-extra-compact='true'] .task-list-filter-summary dt,
.task-list-toolbar[data-extra-compact='true'] .task-list-filter-summary dd {
  display: inline;
}
.task-list-toolbar[data-extra-compact='true'] .task-list-filter-summary dd {
  margin-inline-start: 4px;
  color: var(--sl-text-primary);
}
</style>
