<template>
  <AdminLayout>
    <div class="records-page">
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('notificationManagement.records.title') }}
            <span
              v-if="counts?.total"
              class="admin-heading-count"
              :class="{ invisible: hideCounts }"
              :aria-hidden="hideCounts || undefined"
              >{{ counts.total }}</span
            >
          </h1>
          <p>{{ t('notificationManagement.records.subtitle') }}</p>
        </div>
        <BaseButton
          variant="ghost"
          size="sm"
          :loading="loading"
          :aria-label="t('common.refresh')"
          :title="t('common.refresh')"
          @click="fetchRecords"
          ><RefreshCw :size="15" aria-hidden="true"
        /></BaseButton>
      </header>
      <section
        ref="listPanelRef"
        :class="
          listError && !hasLoaded ? 'records-load-error' : 'admin-list-panel'
        "
        :aria-busy="loading"
      >
        <div v-if="showFilters" class="admin-list-toolbar">
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('notificationManagement.records.status')"
          >
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              :aria-pressed="filters.status === tab.value"
              @click="setStatus(tab.value)"
            >
              <span>{{ tab.label }}</span>
              <small
                v-if="counts"
                :class="{ invisible: hideCounts }"
                :aria-hidden="hideCounts || undefined"
                >{{ counts[tab.count] }}</small
              >
            </button>
          </div>
          <div class="admin-toolbar-search">
            <Search :size="14" aria-hidden="true" /><input
              ref="searchInputRef"
              v-model="filters.search"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('notificationManagement.records.searchTitle')"
              @input="onFiltersChanged"
            /><button
              v-if="filters.search"
              type="button"
              class="platform-list-search-clear"
              :aria-label="t('lensAdmin.datasourceSearch.clear')"
              @click.prevent="clearSearch"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
          <BaseSelect
            v-model="filters.provider_type"
            class="admin-filter-chip"
            :class="{ 'is-set': filters.provider_type }"
            :full-width="false"
            filter-menu
            :aria-label="t('notificationManagement.records.provider')"
            @change="onFiltersChanged"
          >
            <template #selected="{ option }">
              <Plus
                v-if="!filters.provider_type"
                :size="12"
                aria-hidden="true"
              />
              <span class="truncate">{{
                filters.provider_type
                  ? t('alertManagement.events.filterSelection', {
                      label: t('notificationManagement.records.provider'),
                      value: option?.label
                    })
                  : t('notificationManagement.records.provider')
              }}</span>
            </template>
            <option value="">
              {{ t('notificationManagement.records.allProviders') }}
            </option>
            <option v-for="type in providerOptions" :key="type" :value="type">
              {{ notificationTargetLabel(type, t) }}
            </option></BaseSelect
          >
          <BaseSelect
            v-model="filters.source_app"
            class="admin-filter-chip record-source-filter"
            :class="{ 'is-set': filters.source_app }"
            :full-width="false"
            filter-menu
            :aria-label="sourceAppLabel"
            :title="sourceAppLabel"
            @change="onFiltersChanged"
          >
            <template #selected>
              <Layers
                class="record-source-icon"
                :size="15"
                aria-hidden="true"
              />
              <Plus
                v-if="!filters.source_app"
                class="record-source-plus"
                :size="12"
                aria-hidden="true"
              />
              <span class="record-source-label truncate">{{
                sourceAppLabel
              }}</span>
            </template>
            <template #option="{ option }">
              <span class="break-words">{{ option.label }}</span>
            </template>
            <option value="">{{ t('common.all') }}</option>
            <option v-for="app in sourceAppOptions" :key="app" :value="app">
              {{ notificationSourceAppLabel(app, t) }}
            </option>
          </BaseSelect>
          <div class="record-toolbar-actions">
            <button
              type="button"
              class="record-toolbar-button record-advanced-toggle"
              aria-controls="record-advanced-filters"
              :aria-expanded="showAdvancedFilters"
              :aria-label="t('alertManagement.unified.advancedOptions')"
              :aria-description="advancedFilterSummary || undefined"
              :title="advancedFilterTitle"
              @click="showAdvancedFilters = !showAdvancedFilters"
            >
              <SlidersHorizontal :size="15" aria-hidden="true" />
              <span
                v-if="advancedFilterSummary"
                class="record-filter-dot"
                aria-hidden="true"
              />
            </button>
            <button
              v-if="hasActiveFilters"
              type="button"
              class="record-toolbar-button record-clear-filters"
              :aria-label="t('notificationManagement.records.clearAll')"
              :title="t('notificationManagement.records.clearAll')"
              @click="clearAllFilters"
            >
              <FilterX :size="15" aria-hidden="true" />
            </button>
          </div>
        </div>
        <div
          v-if="showFilters && showAdvancedFilters"
          id="record-advanced-filters"
          class="record-advanced-filters"
        >
          <input
            v-model="filters.source_type"
            class="record-filter"
            :aria-label="t('notificationManagement.records.sourceType')"
            :placeholder="t('notificationManagement.records.sourceType')"
            @input="onFiltersChanged"
          />
          <BaseDateInput
            v-model="filters.start_date"
            class="record-date-filter"
            :aria-label="t('notificationManagement.stats.startDate')"
            compact
            :max="filters.end_date || undefined"
            :mobile-touch="false"
            @change="onDateFilterChanged"
          />
          <span aria-hidden="true">–</span>
          <BaseDateInput
            v-model="filters.end_date"
            class="record-date-filter"
            :aria-label="t('notificationManagement.stats.endDate')"
            compact
            :min="filters.start_date || undefined"
            :mobile-touch="false"
            @change="onDateFilterChanged"
          />
          <BaseButton variant="outline" size="sm" @click="resetFilters">
            {{ t('notificationManagement.records.resetFilters') }}
          </BaseButton>
        </div>
        <ListResultState
          v-if="listError"
          class="records-list-error"
          error
          :loading="loading"
          :error-message="t(listError)"
          @retry="retryRecords"
        />
        <div
          v-else-if="loading || !hasLoaded"
          class="records-loading"
          role="status"
        >
          <span class="sr-only">{{ t('common.loading') }}</span>
          <div
            v-for="index in 7"
            :key="index"
            class="records-skeleton-row"
            aria-hidden="true"
          >
            <div class="records-skeleton records-skeleton-icon" />
            <div>
              <div class="records-skeleton records-skeleton-title" />
              <div class="records-skeleton records-skeleton-subtitle" />
            </div>
            <div class="records-skeleton records-skeleton-meta" />
            <div class="records-skeleton records-skeleton-meta" />
          </div>
        </div>
        <div
          v-else-if="records.length"
          class="records-table-wrap"
          role="region"
          :aria-label="t('notificationManagement.records.title')"
          tabindex="0"
        >
          <table class="records-table" role="table">
            <thead role="rowgroup">
              <tr role="row">
                <th scope="col" role="columnheader">
                  {{ t('notificationManagement.records.recordTitle') }}
                </th>
                <th scope="col" role="columnheader" class="record-provider">
                  {{ t('notificationManagement.records.provider') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('notificationManagement.records.status') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('notificationManagement.records.createdAt') }}
                </th>
                <th scope="col" role="columnheader">
                  <span class="sr-only">{{ t('common.actions') }}</span>
                </th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              <tr
                v-for="r in records"
                :key="r.uuid"
                role="row"
                @click="openDetailFromRow($event, r.uuid)"
              >
                <td role="cell">
                  <button
                    type="button"
                    class="record-title"
                    :data-record-uuid="r.uuid"
                    :title="recordTitle(r)"
                    @click="openDetail(r.uuid)"
                  >
                    <span>{{ recordTitle(r) }}</span>
                  </button>
                  <p
                    v-if="r.has_delivery_error"
                    class="record-secondary record-delivery-error"
                  >
                    {{ t('notificationManagement.records.deliveryFailed') }}
                  </p>
                  <p v-else class="record-secondary" :title="recordSource(r)">
                    {{ recordSource(r) }}
                  </p>
                </td>
                <td role="cell" class="record-provider">
                  {{ notificationTargetLabel(r.provider_type, t) }}
                </td>
                <td role="cell" class="record-mobile-field">
                  <span class="record-mobile-label" aria-hidden="true">
                    {{ t('notificationManagement.records.status') }}
                  </span>
                  <span
                    class="record-status"
                    :class="'is-' + publicStatus(r.status)"
                    >{{ statusLabel(r.status) }}</span
                  >
                </td>
                <td role="cell" class="record-mobile-field">
                  <span class="record-mobile-label" aria-hidden="true">
                    {{ t('notificationManagement.records.createdAt') }}
                  </span>
                  <time
                    :datetime="r.created_at"
                    :title="formatDate(r.created_at)"
                    >{{ formatRelativeTime(r.created_at, locale) }}</time
                  >
                </td>
                <td role="cell" class="record-actions">
                  <RowActionMenu
                    :actions="detailActions"
                    mobile-sheet
                    prototype-desktop
                    :label="
                      t('common.moreActions') + ' — ' + (r.title || r.uuid)
                    "
                    @select="(_, trigger) => openDetail(r.uuid, trigger)"
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <ListResultState
          v-if="
            !listError &&
            hasLoaded &&
            !loading &&
            !records.length &&
            hasActiveFilters
          "
          class="records-no-results"
          :query="filters.search"
          @clear="clearAllFilters"
        >
          <template #empty-icon>
            <svg
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-3.5-3.5" />
            </svg>
          </template>
        </ListResultState>
        <div
          v-if="
            !listError &&
            hasLoaded &&
            !loading &&
            !records.length &&
            !hasActiveFilters
          "
          class="records-empty"
          role="status"
        >
          <span class="records-empty-icon">
            <svg
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M5 12 20 4l-4 16-4-7z" />
            </svg>
          </span>
          <h2 ref="emptyHeadingRef" tabindex="-1">
            {{ t('notificationManagement.records.noRecords') }}
          </h2>
          <p>{{ t('notificationManagement.records.emptyDescription') }}</p>
        </div>
        <PaginationBar
          v-if="!listError && total"
          class="records-pagination"
          prototype
          numbered
          :page-size="pageSize"
          :current-page="page"
          :total="total"
          @update:page-size="changePageSize"
          @update:current-page="goToPage"
        />
      </section>

      <BaseDrawer
        :show="detailVisible"
        :title="t('notificationManagement.records.detailTitle')"
        :subtitle="selectedRecordUuid || ''"
        width="5xl"
        panel-class="notification-record-detail-drawer"
        @close="closeDetail"
      >
        <div class="records-detail-body">
          <div v-if="detailErrorKey" role="alert" class="records-detail-error">
            <p>{{ t(detailErrorKey) }}</p>
            <BaseButton
              variant="outline"
              size="sm"
              class="mt-3"
              :loading="detailLoading"
              @click="fetchDetail"
            >
              {{ t('notificationManagement.stats.retry') }}
            </BaseButton>
          </div>
          <BaseLoading v-else-if="detailLoading" />
          <template v-else-if="detailRecord">
            <section
              v-if="
                detailRecord.title ||
                typeof detailRecord.payload?.body === 'string'
              "
            >
              <h3 class="records-detail-heading">
                {{ t('notificationManagement.records.content') }}
              </h3>
              <div class="records-detail-content">
                <h4 v-if="detailRecord.title">{{ detailRecord.title }}</h4>
                <p v-if="typeof detailRecord.payload?.body === 'string'">
                  {{ detailRecord.payload.body }}
                </p>
              </div>
            </section>
            <section>
              <h3 class="records-detail-heading">
                {{ t('notificationManagement.records.deliveryResult') }}
              </h3>
              <div class="records-delivery-result">
                <span
                  class="record-status"
                  :class="'is-' + publicStatus(detailRecord.status)"
                  >{{ statusLabel(detailRecord.status) }}</span
                >
                <strong class="records-detail-value">
                  {{ notificationTargetLabel(detailRecord.provider_type, t) }}
                </strong>
                <span v-if="detailRecord.sent_at">
                  {{ t('notificationManagement.records.sentAt') }}
                  <time :datetime="detailRecord.sent_at">
                    {{ formatDate(detailRecord.sent_at) }}
                  </time>
                </span>
              </div>
              <div
                v-if="
                  detailRecord.status === 'failed' ||
                  detailRecord.has_delivery_error
                "
                class="records-detail-error record-delivery-error"
              >
                {{ t('notificationManagement.records.deliveryFailed') }}
              </div>
            </section>
            <div>
              <h3 class="records-detail-heading">
                {{ t('notificationManagement.records.basicInfo') }}
              </h3>
              <dl class="records-detail-meta">
                <div>
                  <dt class="records-detail-label">
                    {{ t('notificationManagement.records.sourceApp') }}
                  </dt>
                  <dd class="records-detail-value">
                    {{ notificationSourceAppLabel(detailRecord.source_app, t) }}
                  </dd>
                </div>
                <div>
                  <dt class="records-detail-label">
                    {{ t('notificationManagement.records.sourceType') }}
                  </dt>
                  <dd class="records-detail-value">
                    {{
                      notificationSourceTypeLabel(detailRecord.source_type, t)
                    }}
                  </dd>
                </div>
                <div>
                  <dt class="records-detail-label">
                    {{ t('notificationManagement.records.sourceId') }}
                  </dt>
                  <dd class="records-detail-value">
                    {{ notificationSourceId(detailRecord.source_id) || '–' }}
                  </dd>
                </div>
                <div>
                  <dt class="records-detail-label">
                    {{ t('notificationManagement.records.user') }}
                  </dt>
                  <dd class="records-detail-value">
                    {{
                      detailRecord.user_display ?? detailRecord.user_id ?? '-'
                    }}
                  </dd>
                </div>
                <div>
                  <dt class="records-detail-label">
                    {{ t('notificationManagement.records.createdAt') }}
                  </dt>
                  <dd class="records-detail-value">
                    {{ formatDate(detailRecord.created_at) }}
                  </dd>
                </div>
              </dl>
            </div>
          </template>
          <p v-else class="records-detail-not-found">
            {{ t('notificationManagement.records.detailNotFound') }}
          </p>
        </div>
        <template #footer>
          <div class="records-detail-footer">
            <BaseButton variant="outline" @click="closeDetail">
              {{ t('common.close') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  Eye,
  FilterX,
  Layers,
  Plus,
  Search,
  RefreshCw,
  SlidersHorizontal,
  X
} from '@lucide/vue'
import { formatRelativeTime } from '@/utils/timezone'
import { formatInTimeZone } from 'date-fns-tz'
import { notificationTargetLabel } from '@/admin/utils/notificationTargets'
import {
  notificationSourceAppLabel,
  notificationSourceId,
  notificationSourceTypeLabel,
  publicNotificationSourceApp
} from '@/admin/utils/notificationSources'
import { ref, computed, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { format, parseISO, subDays } from 'date-fns'
import { useDebounce } from '@/composables/useDebounce'
import { usePreferencesStore } from '@/store/preferences'
import { notificationsAdminApi } from '@/admin/api'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseDateInput from '@/components/ui/BaseDateInput.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'

const { t, locale } = useI18n()
const preferencesStore = usePreferencesStore()

const loading = ref(false)
const listError = ref('')
const hasLoaded = ref(false)
const records = ref([])
const sourceApps = ref([])
const providerTypes = ref([])
const total = ref(0)
const counts = ref(null)
const hideCounts = computed(() => loading.value || Boolean(listError.value))
let listRequestId = 0,
  detailRequestId = 0
let disposed = false
const page = ref(1)
const pageSize = ref(20)
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailErrorKey = ref('')
const detailRecord = ref(null)
const selectedRecordUuid = ref(null)
let detailTrigger = null
const showAdvancedFilters = ref(false)
const listPanelRef = ref(null)
const searchInputRef = ref(null)
const emptyHeadingRef = ref(null)
let paginationRetry = null
const detailActions = computed(() => [
  { key: 'details', label: t('common.viewDetails'), icon: Eye }
])

function getDefaultDetailDateRange() {
  const now = new Date()
  const timezone = preferencesStore.currentTimezone || 'UTC'
  const endStr = formatInTimeZone(now, timezone, 'yyyy-MM-dd')
  const start = subDays(parseISO(endStr), 3)
  return { start_date: format(start, 'yyyy-MM-dd'), end_date: endStr }
}

const defaultDateRange = getDefaultDetailDateRange()
const initialQuery = useRoute().query
const initialWindow = ref(null)
if (
  typeof initialQuery.start_date === 'string' &&
  typeof initialQuery.end_date === 'string' &&
  Number.isFinite(Date.parse(initialQuery.start_date)) &&
  Number.isFinite(Date.parse(initialQuery.end_date)) &&
  Date.parse(initialQuery.start_date) <= Date.parse(initialQuery.end_date)
) {
  initialWindow.value = {
    start_date: initialQuery.start_date,
    end_date: initialQuery.end_date
  }
}
const filters = ref({
  source_app: '',
  source_type: '',
  search: '',
  provider_type: '',
  status: ['success', 'failed', 'merged', 'silenced', 'pending'].includes(
    initialQuery.status
  )
    ? initialQuery.status
    : '',
  start_date:
    initialWindow.value?.start_date.slice(0, 10) || defaultDateRange.start_date,
  end_date:
    initialWindow.value?.end_date.slice(0, 10) || defaultDateRange.end_date
})
const dateFilterTitle = computed(() => {
  const start = initialWindow.value?.start_date || filters.value.start_date
  const end = initialWindow.value?.end_date || filters.value.end_date
  return start || end ? `${start || '–'} – ${end || '–'}` : ''
})
const advancedFilterSummary = computed(() =>
  [dateFilterTitle.value, filters.value.source_type].filter(Boolean).join(' · ')
)
const advancedFilterTitle = computed(() =>
  [t('alertManagement.unified.advancedOptions'), advancedFilterSummary.value]
    .filter(Boolean)
    .join(' · ')
)
const providerOptions = computed(() => [
  ...new Set(
    [
      'email',
      'webhook',
      'feishu',
      'wecom',
      'dingtalk',
      ...providerTypes.value,
      filters.value.provider_type
    ].filter(Boolean)
  )
])
const sourceAppLabel = computed(() => {
  const label = t('notificationManagement.records.sourceApp')
  return filters.value.source_app
    ? t('alertManagement.events.filterSelection', {
        label,
        value: notificationSourceAppLabel(filters.value.source_app, t)
      })
    : label
})
const sourceAppOptions = computed(() => [
  ...new Set(
    [...sourceApps.value, filters.value.source_app]
      .map(publicNotificationSourceApp)
      .filter(Boolean)
  )
])

function recordTitle(record) {
  if (record.title) return record.title
  return record.source_type
    ? notificationSourceTypeLabel(record.source_type, t)
    : notificationSourceAppLabel(record.source_app, t)
}

function recordSource(record) {
  const label = notificationSourceAppLabel(record.source_app, t)
  const id = notificationSourceId(record.source_id)
  return id ? `${label} · ${id}` : label
}

const totalPages = computed(() =>
  total.value > 0 ? Math.ceil(total.value / pageSize.value) : 1
)
const hasActiveFilters = computed(() =>
  Boolean(
    filters.value.source_app ||
      filters.value.source_type ||
      filters.value.search?.trim() ||
      filters.value.provider_type ||
      filters.value.status ||
      initialWindow.value ||
      filters.value.start_date ||
      filters.value.end_date
  )
)
const showFilters = computed(
  () =>
    hasLoaded.value &&
    (loading.value ||
      listError.value ||
      records.value.length ||
      hasActiveFilters.value)
)

function formatDate(val) {
  if (!val) return '-'
  try {
    return formatInTimeZone(
      new Date(val),
      preferencesStore.currentTimezone || 'UTC',
      'yyyy-MM-dd HH:mm'
    )
  } catch {
    return '–'
  }
}

const recordStatuses = [
  ['success', 'total_sent', 'statusSuccess'],
  ['failed', 'total_failed', 'statusFailed'],
  ['merged', 'total_merged', 'statusMerged'],
  ['silenced', 'total_silenced', 'statusSilenced'],
  ['pending', 'total_pending', 'statusPending']
]
const statusTabs = computed(() => [
  { value: '', count: 'total', label: t('common.all') },
  ...recordStatuses.map(([value, count, key]) => ({
    value,
    count,
    label: t(`notificationManagement.records.${key}`)
  }))
])
function publicStatus(status) {
  return recordStatuses.some(([value]) => value === status) ? status : 'unknown'
}

function statusLabel(status) {
  const key = recordStatuses.find(([value]) => value === status)?.[2]
  return key
    ? t(`notificationManagement.records.${key}`)
    : t('common.status.unknown')
}
function setStatus(value) {
  filters.value.status = value
  page.value = 1
  fetchRecords()
}
function onFiltersChanged() {
  listRequestId++
  page.value = 1
  loading.value = true
  debouncedFetch()
}

function clearSearch() {
  filters.value.search = ''
  onFiltersChanged()
  nextTick(() => searchInputRef.value?.focus())
}

const { debouncedFn: debouncedFetch, cancel: cancelDebouncedFetch } =
  useDebounce(fetchRecords, 300)

function onDateFilterChanged() {
  initialWindow.value = null
  onFiltersChanged()
}

function resetFilters() {
  initialWindow.value = null
  const range = getDefaultDetailDateRange()
  filters.value = {
    source_app: '',
    source_type: '',
    search: '',
    provider_type: '',
    status: '',
    start_date: range.start_date,
    end_date: range.end_date
  }
  page.value = 1
  fetchRecords()
}

function clearAllFilters() {
  initialWindow.value = null
  filters.value = {
    source_app: '',
    source_type: '',
    search: '',
    provider_type: '',
    status: '',
    start_date: '',
    end_date: ''
  }
  page.value = 1
  fetchRecords()
  nextTick(() => searchInputRef.value?.focus())
}

function openDetailFromRow(event, uuid) {
  if (
    event.button !== 0 ||
    event.defaultPrevented ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    event.altKey ||
    event.target.closest?.(
      'button, a, input, select, textarea, [role="button"], [role="link"], [contenteditable]:not([contenteditable="false"])'
    ) ||
    window.getSelection()?.isCollapsed === false
  ) {
    return
  }
  openDetail(uuid)
}

function openDetail(uuid, trigger = null) {
  detailTrigger = trigger
  selectedRecordUuid.value = uuid
  detailVisible.value = true
  detailLoading.value = false
  detailErrorKey.value = ''
  detailRecord.value = null
  return fetchDetail()
}

function closeDetail() {
  const uuid = selectedRecordUuid.value
  const trigger = detailTrigger
  detailTrigger = null
  detailVisible.value = false
  selectedRecordUuid.value = null
  detailErrorKey.value = ''
  detailRecord.value = null
  detailRequestId++
  nextTick(() =>
    nextTick(() => {
      const target = trigger?.isConnected
        ? trigger
        : [
            ...document.querySelectorAll('.record-title[data-record-uuid]')
          ].find((button) => button.dataset.recordUuid === uuid)
      target?.focus()
    })
  )
}

function changePageSize(size) {
  if (size === pageSize.value) return
  pageSize.value = size
  page.value = 1
  return fetchPage('[role="combobox"]')
}

function goToPage(nextPage) {
  if (
    loading.value ||
    nextPage < 1 ||
    nextPage > totalPages.value ||
    nextPage === page.value
  ) {
    return
  }
  page.value = nextPage
  return fetchPage('[aria-current="page"]')
}

function retryRecords() {
  return paginationRetry?.requestId === listRequestId
    ? fetchPage(paginationRetry.control)
    : fetchRecords()
}

async function fetchPage(control) {
  const trigger = document.activeElement
  const restoreFocus = trigger?.closest(
    '.records-pagination, .records-list-error'
  )
  const request = fetchRecords()
  const requestId = listRequestId
  await request
  await nextTick()
  if (disposed || requestId !== listRequestId) return

  paginationRetry = listError.value ? { requestId, control } : null
  if (
    !restoreFocus ||
    (document.activeElement !== trigger &&
      document.activeElement !== document.body)
  ) {
    return
  }
  const selector = listError.value
    ? '.records-list-error button'
    : `.records-pagination ${control}`
  const target =
    listPanelRef.value?.querySelector(selector) || searchInputRef.value
  target?.focus()
}

async function fetchDetail({ refresh = false } = {}) {
  if (!selectedRecordUuid.value || (detailLoading.value && !refresh)) return
  const requestId = ++detailRequestId
  detailLoading.value = true
  try {
    const data = await notificationsAdminApi.getRecord(selectedRecordUuid.value)
    if (requestId !== detailRequestId) return
    detailRecord.value = data
    detailErrorKey.value = ''
  } catch (error) {
    if (requestId === detailRequestId)
      detailErrorKey.value =
        error?.response?.status === 404
          ? 'notificationManagement.records.detailNotFound'
          : 'notificationManagement.loadFailed'
  } finally {
    if (requestId === detailRequestId) detailLoading.value = false
  }
}

async function fetchRecords() {
  cancelDebouncedFetch()
  const requestId = ++listRequestId
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value }
    if (filters.value.source_app) params.source_app = filters.value.source_app
    if (filters.value.source_type)
      params.source_type = filters.value.source_type
    if (filters.value.status) params.status = filters.value.status
    if (filters.value.search?.trim())
      params.search = filters.value.search.trim()
    if (filters.value.provider_type)
      params.provider_type = filters.value.provider_type
    if (filters.value.start_date)
      params.start_date =
        initialWindow.value?.start_date || filters.value.start_date
    if (filters.value.end_date)
      params.end_date = initialWindow.value?.end_date || filters.value.end_date
    params.timezone = preferencesStore.currentTimezone || 'UTC'
    const data = await notificationsAdminApi.getRecords(params)
    if (requestId !== listRequestId) return
    counts.value = data?.status_counts ?? null
    sourceApps.value = Array.isArray(data?.source_apps) ? data.source_apps : []
    providerTypes.value = data?.provider_types ?? []
    records.value = data?.results ?? []
    total.value = data?.total ?? 0
    hasLoaded.value = true
    listError.value = ''
  } catch {
    if (requestId !== listRequestId) return
    listError.value = 'notificationManagement.loadFailed'
  } finally {
    if (requestId === listRequestId) loading.value = false
  }
}

onMounted(() => {
  fetchRecords()
})
onBeforeUnmount(() => {
  disposed = true
  cancelDebouncedFetch()
  listRequestId++
  detailRequestId++
})

watch(showFilters, async (visible) => {
  if (visible || !searchInputRef.value?.matches(':focus')) return
  await nextTick()
  if (document.activeElement === document.body) emptyHeadingRef.value?.focus()
})

watch(locale, () => {
  fetchRecords()
  if (detailVisible.value) fetchDetail({ refresh: true })
})

watch(
  () => preferencesStore.currentTimezone,
  () => {
    if (!disposed) fetchRecords()
  }
)
</script>

<style scoped>
:global(.admin-main:has(.records-page .admin-list-toolbar)) {
  scrollbar-gutter: stable;
}
.records-load-error {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.records-list-error {
  min-height: 313px;
  justify-content: center;
}
.records-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
}
.records-skeleton {
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
  animation: records-shimmer 1.3s infinite linear;
}
.records-skeleton-icon {
  height: 30px;
  border-radius: 6px;
}
.records-skeleton-title {
  width: 60%;
  height: 12px;
  margin-bottom: 6px;
}
.records-skeleton-subtitle {
  width: 35%;
  height: 9px;
}
.records-skeleton-meta {
  height: 14px;
}
@keyframes records-shimmer {
  to {
    background-position: -200% 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .records-skeleton {
    animation: none;
  }
}
.admin-list-toolbar :deep(.admin-filter-chip) {
  max-width: min(100%, 146px);
  min-width: 0;
}
.admin-list-toolbar .admin-toolbar-search {
  flex-basis: 110px;
  height: var(--sl-dropdown-height);
}
.admin-list-toolbar .admin-status-tabs {
  flex-wrap: wrap;
  max-width: 100%;
  overflow: visible;
}
:global(:root[data-theme='dark'] .records-page .admin-status-tabs) {
  background: var(--sl-bg-selected);
}
:global(
  :root[data-theme='dark']
    .records-page
    .admin-status-tabs
    [aria-pressed='true']
) {
  background: var(--sl-bg-raised);
}
.admin-toolbar-search input::-webkit-search-cancel-button {
  display: none;
}
.admin-list-toolbar :deep(.admin-filter-chip button[role='combobox']) {
  gap: 6px;
  padding: 0 14px;
  font-size: 12px;
  line-height: 12px;
}
.admin-list-toolbar :deep(.admin-filter-chip button[role='combobox'] > span) {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.admin-list-toolbar
  :deep(.admin-filter-chip button[role='combobox'] > span > svg) {
  flex: none;
}
.admin-list-toolbar :deep(.admin-filter-chip button[role='combobox'] > svg) {
  position: static;
  width: 12px;
  height: 12px;
  flex: none;
  transform: none;
}
.admin-list-toolbar
  :deep(.admin-filter-chip button[aria-expanded='true'] > svg) {
  transform: rotate(180deg);
}
.record-toolbar-actions {
  display: flex;
  flex: none;
  gap: 4px;
}
.record-source-icon {
  display: none;
}
.record-toolbar-button {
  position: relative;
  display: grid;
  width: var(--sl-dropdown-height);
  height: var(--sl-dropdown-height);
  place-items: center;
  border: 1px solid transparent;
  border-radius: 8px;
  color: var(--sl-text-muted);
}
.record-toolbar-button:hover,
.record-toolbar-button[aria-expanded='true'] {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.record-filter-dot {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--sl-accent);
}
:global(
  :root:has(.layout-admin) [data-drawer-panel].notification-record-detail-drawer
) {
  width: 100%;
  max-width: 860px;
  border-inline-start: 1px solid var(--sl-border-default);
  border-radius: 0;
  font-family: var(--admin-font-family, sans-serif);
  letter-spacing: 0.07px;
}
:global(.notification-record-detail-drawer [data-drawer-header]) {
  align-items: flex-start;
  gap: 10px;
  padding: 14px 18px;
}
:global(.notification-record-detail-drawer [data-drawer-header] h2) {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.015em;
}
:global(.notification-record-detail-drawer [data-drawer-header] p) {
  margin-top: 4px;
  font: 400 11px/1.3 var(--sl-font-mono, monospace);
}
:global(.notification-record-detail-drawer [data-drawer-header] > button) {
  position: relative;
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  margin-inline-start: 0;
  padding: 0;
  border-radius: 10px;
  color: var(--sl-text-muted);
}
:global(.notification-record-detail-drawer [data-drawer-header] > button svg) {
  width: 16px;
  height: 16px;
}
:global(
  .notification-record-detail-drawer [data-drawer-header] > button:focus-visible
) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
:global(.notification-record-detail-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.notification-record-detail-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
.records-detail-body {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 16px;
  color: var(--sl-text-secondary);
  font-size: 13px;
  line-height: 1.5;
}
.records-detail-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: 0.09em;
}
.records-detail-heading::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.records-delivery-result {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  column-gap: 12px;
  row-gap: 4px;
  padding: 3px 0;
  overflow-wrap: anywhere;
}
.records-delivery-result + .records-detail-error {
  margin-top: 8px;
}
.records-detail-meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
}
.records-detail-label {
  margin-bottom: 5px;
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 600;
}
.records-detail-value {
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.records-detail-content {
  padding: 12px 14px;
  border-radius: 8px;
  background: rgb(var(--sl-bg-selected-rgb));
  font-size: 12.5px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.records-detail-content h4 {
  color: var(--sl-text-primary);
  font-size: inherit;
  font-weight: 600;
}
.records-detail-content p {
  margin: 0;
  color: var(--sl-text-secondary);
  font-size: inherit;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.records-detail-error {
  padding: 12px;
  border: 1px solid color-mix(in srgb, #d4503f 35%, var(--sl-border-default));
  border-radius: 8px;
  background: color-mix(in srgb, #d4503f 8%, var(--sl-bg-surface));
}
.records-detail-not-found {
  color: var(--sl-text-muted);
}
.records-detail-footer {
  display: flex;
  width: 100%;
}
:global(
  .notification-record-detail-drawer[data-drawer-panel]
    .records-detail-footer
    [data-ui-button]
) {
  position: relative;
  height: 34px;
  padding: 0 14px;
  border-radius: 8px;
  line-height: 1;
  letter-spacing: normal;
}
:global(
  .notification-record-detail-drawer[data-drawer-panel]
    .records-detail-footer
    [data-ui-button]:not(:hover)
) {
  border-color: var(--sl-border-strong);
}
@media (max-width: 820px), (any-pointer: coarse) {
  :global(
    .notification-record-detail-drawer [data-drawer-header] > button::after
  ),
  .records-detail-footer :deep(button::after) {
    position: absolute;
    content: '';
  }
  :global(
    .notification-record-detail-drawer [data-drawer-header] > button::after
  ) {
    inset: -7px;
  }
  .records-detail-footer :deep(button::after) {
    inset: -6px 0;
  }
}
.records-page {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.records-page .admin-page-heading {
  position: relative;
  min-height: 26px;
  padding-right: 48px;
}
.records-page .admin-page-heading > button {
  position: absolute;
  top: 50%;
  right: 0;
  width: 36px;
  padding: 0;
  transform: translateY(-50%);
}
.record-filter {
  width: 120px;
  height: var(--sl-dropdown-height);
  padding: 0 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 12px;
}
.record-advanced-toggle {
  border-color: var(--sl-border-strong);
  border-style: dashed;
}
.record-advanced-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 0 16px 12px;
}
.record-date-filter {
  height: var(--sl-dropdown-height);
}
.record-date-filter :deep(input) {
  height: 100%;
}
.records-table-wrap {
  container: notification-records / inline-size;
  overflow-x: auto;
}
.admin-list-panel .records-table {
  display: block;
  width: 100%;
  min-width: 0;
  border-collapse: collapse;
}
.records-table thead,
.records-table tbody {
  display: block;
}
.records-table tr {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 90px 100px 100px 44px;
  align-items: center;
  gap: 16px;
  padding: 0 16px;
}
.records-table thead tr {
  height: 40px;
  border-bottom: 1px solid var(--sl-border-default);
}
.records-table tbody tr {
  box-sizing: border-box;
  min-height: 56px;
  border-bottom: 1px solid var(--sl-border-soft);
  cursor: pointer;
}
.records-table tbody tr:last-child {
  border-bottom: 0;
}
.records-table th {
  height: auto;
  padding: 0;
  text-align: left;
  color: var(--sl-text-muted);
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
}
.records-table td {
  min-width: 0;
  height: auto;
  padding: 8px 0;
  border: 0;
  color: var(--sl-text-muted);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.records-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.record-title {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--sl-text-primary);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.3;
}
.record-title:hover {
  color: var(--sl-brand-strong);
  text-decoration: underline;
}
.record-title:focus-visible {
  overflow-wrap: anywhere;
  white-space: normal;
}
.record-secondary {
  margin-top: 3px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  line-height: 1.2;
}
.record-delivery-error {
  color: #b73c2c;
}
:global(
  :root[data-theme='dark']
    :is(.records-page, .notification-record-detail-drawer)
    .record-delivery-error
) {
  color: #f2806f;
}
.record-mobile-label {
  display: none;
}
.record-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}
.record-status::before {
  display: inline-block;
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: #999ca5;
  content: '';
}
.record-status.is-success::before {
  background: #1fa56f;
}
.record-status.is-failed::before {
  background: #d4503f;
}
.record-status.is-pending::before {
  background: #c27a0a;
}
.records-table td.record-actions {
  display: flex;
  justify-content: flex-end;
  padding-block: 0;
}
.record-actions :deep(.row-action-menu) {
  align-items: center;
  height: 28px;
  margin-inline-end: calc((28px - var(--sl-dropdown-height)) / 2);
}
.record-actions :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
  stroke-width: 1.7;
  transform: rotate(90deg);
}
.records-table time {
  font-size: 13px;
  line-height: 1.4;
}
.records-pagination.admin-pagination-numbered {
  padding-block: 9px;
}
.records-pagination :deep(.admin-page-button),
.records-pagination :deep(.admin-page-ellipsis) {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}
@media (any-pointer: coarse), (hover: none) {
  .records-pagination :deep(.admin-page-button) {
    min-width: 44px;
    height: 44px;
  }
}
@media (max-width: 820px) {
  .records-pagination.admin-pagination-numbered {
    padding-block: 2px;
  }
}
.records-empty {
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 11px;
  padding: 56px 20px;
  color: var(--sl-text-muted);
  text-align: center;
}
.records-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
}
.records-empty-icon,
.records-no-results :deep(.catalog-list-state-icon) {
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.records-empty h2 {
  margin: 0;
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.records-empty h2 + p {
  max-width: 46ch;
  margin: 0;
  font-size: 12.5px;
  line-height: 1.65;
}
.records-no-results :deep(p) {
  overflow-wrap: anywhere;
}
.records-no-results :deep(button) {
  position: relative;
  height: 36px;
  padding: 0 18px;
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
  font-weight: 600;
  letter-spacing: normal;
  line-height: 1;
}
.records-no-results :deep(button:hover) {
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .records-no-results :deep(button::after) {
    position: absolute;
    inset: -5px -1px;
    content: '';
  }
}
@media (width > 820px) {
  .record-title:not(:focus-visible) > span {
    display: -webkit-box;
    overflow: hidden;
    overflow-wrap: anywhere;
    white-space: normal;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
  }
  @container notification-records (max-width: 540px) {
    .records-table tr {
      grid-template-columns: minmax(0, 1fr) 72px 76px 84px 44px;
      column-gap: 12px;
    }
    .records-table th {
      overflow-wrap: anywhere;
      line-height: 1.2;
    }
  }
}
@media (max-width: 820px) {
  .admin-list-toolbar .admin-toolbar-search {
    flex-basis: 100%;
  }
  .admin-list-toolbar .admin-status-tabs {
    padding-block: 0;
  }
  .admin-list-toolbar .admin-status-tabs button {
    display: flex;
    flex: 1 0 auto;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding-inline: 5px;
  }
  .admin-list-toolbar .admin-status-tabs small {
    margin-left: 0;
  }
  .admin-list-panel .records-table {
    min-width: 0;
  }
  .records-table .record-provider {
    display: none;
  }
  .records-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .records-table,
  .records-table tbody,
  .records-table tr,
  .records-table td {
    display: block;
  }
  .records-table tbody tr {
    padding: 15px 14px 12px;
    border-bottom-color: var(--sl-border-default);
  }
  .records-table td {
    height: auto;
    padding: 3px 0;
    border: 0;
  }
  .records-table td:first-child {
    padding: 0 0 6px;
  }
  .record-title {
    font-size: 13px;
  }
  .record-secondary {
    margin-top: 2px;
    font-size: 10.5px;
  }
  .record-secondary:not(.record-delivery-error) {
    color: var(--sl-text-muted);
  }
  .records-table td.record-mobile-field {
    display: grid;
    grid-template-columns: 76px minmax(0, 1fr);
    align-items: baseline;
    gap: 10px;
  }
  .record-mobile-label {
    display: block;
    color: var(--sl-text-muted);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
  }
  .records-table .record-status,
  .records-table time {
    font-size: 12px;
  }
  .records-table td.record-actions {
    padding-block: 6px 3px;
  }
  :global(
    :root:has(.layout-admin)
      [data-drawer-panel].notification-record-detail-drawer
  ) {
    border-inline-start: 0;
  }
  :global(.notification-record-detail-drawer [data-drawer-header]) {
    padding: 12px;
  }
  :global(.notification-record-detail-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.notification-record-detail-drawer [data-drawer-footer]) {
    padding: 10px 12px;
  }
  .records-detail-footer :deep(button) {
    flex: 1;
  }
  .records-detail-meta {
    grid-template-columns: minmax(0, 1fr);
  }
  .records-detail-meta > div {
    display: grid;
    grid-template-columns: 88px minmax(0, 1fr);
    gap: 8px;
  }
}
@media (max-width: 560px) {
  .admin-list-toolbar {
    row-gap: 6px;
  }
  .admin-list-toolbar .admin-status-tabs {
    flex-basis: 100%;
  }
}
@media (max-width: 380px) {
  .admin-list-toolbar {
    column-gap: 6px;
  }
  .admin-list-toolbar :deep(.admin-filter-chip:not(.record-source-filter)) {
    max-width: calc(100% - 3 * var(--sl-dropdown-height) - 16px);
  }
  .admin-list-toolbar :deep(.record-source-filter button[role='combobox']) {
    width: var(--sl-dropdown-height);
    justify-content: center;
    padding: 0;
  }
  .admin-list-toolbar
    :deep(.record-source-filter button[role='combobox'] > svg),
  .record-source-plus,
  .record-source-label {
    display: none;
  }
  .record-source-icon {
    display: block;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .records-page .admin-page-heading > button {
    width: var(--sl-dropdown-height);
    height: var(--sl-dropdown-height);
  }
  .admin-list-toolbar .admin-status-tabs button {
    min-height: var(--sl-dropdown-height);
  }
  .admin-list-toolbar .platform-list-search-clear {
    width: var(--sl-dropdown-height);
    height: var(--sl-dropdown-height);
    flex-basis: var(--sl-dropdown-height);
  }
  .record-advanced-filters :deep([data-ui-button]) {
    min-height: var(--sl-dropdown-height);
  }
}
@media (width > 820px) and (pointer: fine) {
  .admin-list-toolbar .admin-toolbar-search {
    /* Leave room for two 146px filters, two actions, and their gaps. */
    flex-basis: clamp(110px, calc(100% - 388px), 176px);
  }
  .admin-list-toolbar .admin-status-tabs {
    column-gap: 2px;
  }
  .admin-list-toolbar .admin-status-tabs button {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 12px;
    line-height: 1;
  }
  .admin-list-toolbar .admin-status-tabs button[aria-pressed='false'] {
    color: color-mix(in srgb, var(--sl-text-muted) 90%, var(--sl-text-primary));
  }
  .admin-list-toolbar .admin-status-tabs small {
    margin-inline-start: 0;
    font:
      500 10px/1 'JetBrains Mono',
      ui-monospace,
      monospace;
  }
  .admin-list-toolbar .admin-status-tabs button[aria-pressed='false'] small {
    color: inherit;
  }
}
@media (max-width: 820px) and (pointer: fine) {
  .admin-list-toolbar {
    row-gap: 8px;
    padding-block-end: 2px;
  }
  .admin-list-toolbar .admin-toolbar-search {
    height: 36px;
  }
  .admin-list-toolbar .platform-list-search-clear {
    height: 34px;
  }
  .admin-list-toolbar .admin-status-tabs {
    padding-block: 3px;
  }
  .admin-list-toolbar .admin-status-tabs button {
    height: 28px;
    min-height: 0;
    line-height: 1;
  }
}
@media (560px < width < 684px) and (pointer: fine) {
  .admin-list-toolbar {
    padding-block-end: 4px;
  }
  .admin-list-toolbar .admin-status-tabs {
    flex-basis: 100%;
  }
}
@media (684px <= width <= 820px) and (pointer: fine) {
  .admin-list-toolbar .admin-status-tabs {
    flex-grow: 1;
    max-width: 406px;
    align-self: flex-start;
    margin-block-start: 1px;
  }
}
@media (max-width: 820px) and (pointer: coarse) {
  .admin-list-toolbar {
    row-gap: 4px;
    padding-block-end: 6px;
  }
}
</style>
