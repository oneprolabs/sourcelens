<template>
  <AdminLayout>
    <div
      class="llm-usage-page admin-stats-page flex h-auto min-h-0 flex-col min-[821px]:h-full"
    >
      <header class="admin-page-heading usage-heading flex-shrink-0">
        <div class="admin-heading-copy">
          <h1 ref="usageHeading" tabindex="-1">
            {{ t('llm.usage.title') }}
            <span
              v-if="!loading && !error && total"
              class="admin-heading-count"
              >{{ total }}</span
            >
          </h1>
          <p>{{ t('llm.usage.subtitle') }}</p>
        </div>
        <BaseButton
          variant="outline"
          size="sm"
          :loading="exporting"
          :disabled="loading || !!error"
          :title="t('llm.usage.exportCsv')"
          @click="exportCsv"
        >
          <Download :size="14" aria-hidden="true" />
          {{ t('llm.usage.exportCsv') }}
        </BaseButton>
      </header>

      <div class="flex min-h-0 flex-col min-[821px]:overflow-hidden">
        <div ref="usagePanel" class="usage-panel flex min-h-0 flex-col">
          <div
            class="usage-toolbar flex shrink-0 flex-wrap items-center gap-2"
            :data-compact-filters="compactFilters"
            :data-filters-expanded="moreFiltersOpen"
          >
            <div class="usage-search">
              <label class="admin-toolbar-search">
                <Search :size="14" aria-hidden="true" />
                <input
                  ref="searchInput"
                  v-model="filters.search"
                  type="search"
                  :aria-label="t('common.search')"
                  :placeholder="t('llm.usage.searchPlaceholder')"
                  @input="onSearchInput"
                />
              </label>
              <BaseButton
                id="llm-usage-refresh"
                variant="outline"
                size="sm"
                :loading="loading"
                :title="t('common.refresh')"
                :aria-label="t('common.refresh')"
                class="usage-refresh"
                @click="refreshUsage"
              >
                <svg
                  v-if="!loading"
                  class="h-4 w-4"
                  aria-hidden="true"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
                  />
                </svg>
              </BaseButton>
              <BaseButton
                v-if="compactFilters"
                ref="moreFiltersButton"
                class="usage-more"
                variant="outline"
                size="sm"
                :aria-expanded="moreFiltersOpen"
                :aria-controls="
                  bucketFilter
                    ? 'llm-usage-user-filter'
                    : 'llm-usage-user-filter llm-usage-filter-dates'
                "
                :title="t('lensAdmin.assistantList.filters')"
                @click="moreFiltersOpen = !moreFiltersOpen"
              >
                <ListFilter :size="14" aria-hidden="true" />
                <span class="max-[400px]:sr-only min-[821px]:sr-only">
                  {{ t('lensAdmin.assistantList.filters') }}
                </span>
                <span
                  v-if="extraFilterCount"
                  class="usage-filter-count"
                  aria-hidden="true"
                >
                  {{ extraFilterCount }}
                </span>
                <span v-if="extraFilterCount" class="sr-only">
                  {{
                    t('lensAdmin.datasourceSearch.filterCount', {
                      count: extraFilterCount
                    })
                  }}
                </span>
              </BaseButton>
            </div>
            <div
              class="admin-status-tabs"
              role="group"
              :aria-label="t('llm.usage.result')"
            >
              <button
                v-for="tab in resultTabs"
                :key="tab.value"
                type="button"
                :aria-pressed="filters.result === tab.value"
                @click="selectResult(tab.value)"
              >
                {{ tab.label }}
                <small v-if="tab.value === '' && !filters.result && total">{{
                  total
                }}</small>
              </button>
            </div>
            <div class="usage-selects">
              <BaseSelect
                id="llm-usage-model-filter"
                v-model="filters.model"
                :aria-label="t('llm.usage.filterModel')"
                :title="filters.model || t('llm.usage.filterModel')"
                class="admin-filter-chip usage-model-filter"
                :class="{ 'is-set': filters.model }"
                :menu-min-width="260"
                :disabled="!modelOptions.length && !filters.model"
                @change="onFiltersChanged"
              >
                <option value="">{{ t('llm.usage.all') }}</option>
                <option
                  v-if="filters.model && !modelOptions.includes(filters.model)"
                  :value="filters.model"
                >
                  {{ filters.model }}
                </option>
                <option
                  v-for="model in modelOptions"
                  :key="model"
                  :value="model"
                >
                  {{ model }}
                </option>
                <template #option="{ option }">
                  <span class="break-all">{{ option.label }}</span>
                </template>
                <template #selected>
                  <Plus
                    v-if="!filters.model"
                    :size="12"
                    aria-hidden="true"
                    class="mr-1 inline-block align-text-bottom"
                  />
                  {{ filters.model || t('llm.usage.filterModel') }}
                </template>
              </BaseSelect>
              <BaseSelect
                v-show="!compactFilters || moreFiltersOpen"
                id="llm-usage-user-filter"
                v-model="selectedUserId"
                :aria-label="t('llm.usage.filterByUser')"
                :title="
                  selectedUserId
                    ? selectedUserFilterLabel
                    : t('llm.usage.allUsers')
                "
                class="admin-filter-chip usage-user-filter"
                :class="{ 'is-set': selectedUserId }"
                :menu-min-width="260"
                @focus="moreFiltersOpen = true"
                @change="onUserFilterChanged"
              >
                <option value="">{{ t('llm.usage.allUsers') }}</option>
                <option
                  v-if="selectedUserId && !selectedUserLabel"
                  :value="selectedUserId"
                >
                  {{ selectedUserFilterLabel }}
                </option>
                <option v-for="u in userOptions" :key="u.id" :value="u.id">
                  {{ u.label }}
                </option>
                <template #option="{ option }">
                  <span class="break-words">{{ option.label }}</span>
                </template>
              </BaseSelect>
            </div>
            <div
              v-if="!bucketFilter"
              v-show="!compactFilters || moreFiltersOpen"
              id="llm-usage-filter-dates"
              class="usage-dates"
              role="group"
              :aria-label="t('llm.usage.dateRange')"
              data-testid="usage-date-range"
              @focusin="moreFiltersOpen = true"
            >
              <BaseDateInput
                v-model="filters.startDate"
                :aria-label="t('lensRuns.startDate')"
                :placeholder="t('lensRuns.startDate')"
                @change="onFiltersChanged"
              />
              <span
                class="hidden text-gray-400 min-[821px]:inline"
                aria-hidden="true"
                >–</span
              >
              <BaseDateInput
                v-model="filters.endDate"
                :aria-label="t('lensRuns.endDate')"
                :placeholder="t('lensRuns.endDate')"
                @change="onFiltersChanged"
              />
            </div>
            <div
              v-if="modelOptionsError"
              class="usage-options-error flex w-full flex-wrap items-center gap-2 text-sm"
            >
              <span role="status" class="text-danger-700">
                {{ t('llm.usage.filterModel') }}: {{ t('common.loadFailed') }}
              </span>
              <BaseButton
                size="sm"
                variant="outline"
                :loading="modelOptionsLoading"
                class="usage-retry"
                @click="retryModelOptions"
              >
                {{ t('common.tryAgain') }}
              </BaseButton>
            </div>
          </div>

          <div v-if="bucketFilter" class="usage-bucket-filter">
            <p role="status">
              {{ t('llm.usage.peakBucket', { time: bucketLabel }) }}
              <span v-if="selectedUserId">
                · {{ selectedUserFilterLabel }}</span
              >
            </p>
            <BaseButton size="sm" variant="outline" @click="clearUsageBucket">
              {{ t('llm.usage.clearPeakBucket') }}
            </BaseButton>
          </div>

          <BaseLoading v-if="loading" />

          <div v-else-if="error" role="alert" class="usage-empty">
            <p class="text-sm font-medium text-red-700">{{ error }}</p>
            <BaseButton class="mt-4" size="sm" @click="refreshUsage">
              {{ t('common.tryAgain') }}
            </BaseButton>
          </div>

          <div v-else-if="!items.length" role="status" class="usage-empty">
            <div class="usage-empty-icon" aria-hidden="true">
              <svg
                width="20"
                height="20"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
              >
                <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />
              </svg>
            </div>
            <h2 class="usage-empty-title">{{ t('llm.usage.emptyTitle') }}</h2>
            <p class="usage-empty-description">
              {{ t('llm.usage.emptyDescription') }}
            </p>
          </div>

          <div v-else class="flex flex-col min-[821px]:min-h-0">
            <div data-testid="mobile-llm-usage-list" class="usage-mobile-list">
              <button
                v-for="u in items"
                :key="u.id"
                type="button"
                class="usage-mobile-row"
                @click="openDetail(u, $event)"
              >
                <span class="sr-only">{{ t('common.viewDetails') }}: </span>
                <span class="usage-user">
                  {{ u.username || u.user_id || '–' }}
                </span>
                <span class="usage-mobile-field">
                  <span>{{ t('llm.usage.model') }}</span>
                  <strong
                    class="usage-mobile-model"
                    :title="u.model || undefined"
                    >{{ u.model || '–' }}</strong
                  >
                </span>
                <span class="usage-mobile-field">
                  <span>{{ t('llm.usage.costUsd') }}</span>
                  <span>{{ formatCost(u.cost, u.cost_currency) }}</span>
                </span>
                <span class="usage-mobile-field">
                  <span>{{ t('llm.usage.result') }}</span>
                  <span class="usage-result" :class="usageResult(u)">
                    {{ t(`llm.usage.${usageResult(u)}`) }}
                  </span>
                </span>
                <span class="usage-mobile-field">
                  <span>{{ t('llm.usage.time') }}</span>
                  <UsageTimestamp
                    class="usage-time"
                    :value="u.created_at"
                    :time-zone="usageTimezone"
                    :show-offset="bucketFilter?.granularity === 'day'"
                  />
                </span>
              </button>
            </div>

            <div
              data-testid="desktop-llm-usage-table"
              class="usage-table-wrap"
              role="region"
              :aria-label="t('llm.usage.title')"
              tabindex="0"
            >
              <table
                class="usage-table"
                :style="{ '--usage-cost-chars': costColumnChars }"
              >
                <colgroup>
                  <col class="usage-col-user" />
                  <col />
                  <col class="usage-col-io" />
                  <col class="usage-col-cost" />
                  <col class="usage-col-latency" />
                  <col class="usage-col-result" />
                  <col class="usage-col-time" />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">{{ t('llm.usage.user') }}</th>
                    <th scope="col">{{ t('llm.usage.model') }}</th>
                    <th scope="col">{{ t('llm.usage.inputOutput') }}</th>
                    <th scope="col">{{ t('llm.usage.costUsd') }}</th>
                    <th scope="col">{{ t('llm.usage.e2eLatency') }}</th>
                    <th scope="col">{{ t('llm.usage.result') }}</th>
                    <th scope="col">{{ t('llm.usage.time') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="u in items"
                    :key="u.id"
                    @click="openDetail(u, $event)"
                  >
                    <td>
                      <button
                        type="button"
                        class="usage-user"
                        :title="u.username || u.user_id || '–'"
                        @click.stop="openDetail(u, $event)"
                      >
                        {{ u.username || u.user_id || '–' }}
                      </button>
                    </td>
                    <td>
                      <strong class="usage-model" :title="u.model || '–'">{{
                        u.model || '–'
                      }}</strong>
                    </td>
                    <td class="usage-numeric">
                      {{ formatNum(u.prompt_tokens) }} /
                      {{ formatNum(u.completion_tokens) }}
                    </td>
                    <td class="usage-numeric usage-cost-cell">
                      {{ formatCost(u.cost, u.cost_currency) }}
                    </td>
                    <td class="usage-numeric usage-latency-cell">
                      {{ formatE2eLatency(u.e2e_latency_sec) }}
                    </td>
                    <td>
                      <span class="usage-result" :class="usageResult(u)">{{
                        t(`llm.usage.${usageResult(u)}`)
                      }}</span>
                    </td>
                    <td class="usage-time">
                      <UsageTimestamp
                        :value="u.created_at"
                        :time-zone="usageTimezone"
                        :show-offset="bucketFilter?.granularity === 'day'"
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <PaginationBar
              v-model:page-size="pageSize"
              :current-page="page"
              :total="total"
              prototype
              @page-size-change="handlePageSizeChange"
              @prev="goPrevPage"
              @next="goNextPage"
            />
          </div>
        </div>
      </div>

      <!-- Detail drawer (right slide-out, same style as Records detail panel) -->
      <Transition
        enter-active-class="transition-opacity duration-200"
        enter-from-class="opacity-0"
        enter-to-class="opacity-100"
        leave-active-class="transition-opacity duration-150"
        leave-from-class="opacity-100"
        leave-to-class="opacity-0"
      >
        <div
          v-if="detailVisible"
          class="llm-usage-detail-backdrop fixed inset-0 bg-gray-900 bg-opacity-50 z-40"
          aria-hidden="true"
          @click="closeDetail"
        />
      </Transition>
      <Transition
        enter-active-class="transition-transform duration-300 ease-out"
        enter-from-class="translate-x-full"
        enter-to-class="translate-x-0"
        leave-active-class="transition-transform duration-250 ease-in"
        leave-from-class="translate-x-0"
        leave-to-class="translate-x-full"
      >
        <div
          v-if="detailVisible"
          class="llm-usage-detail fixed inset-y-0 right-0 w-full shadow-xl z-50 flex flex-col"
          role="dialog"
          aria-modal="true"
          :aria-label="t('llm.usage.detailTitle')"
        >
          <div class="usage-detail-header">
            <div class="min-w-0">
              <h2>{{ t('llm.usage.detailTitle') }}</h2>
              <p v-if="selectedDetail?.id" class="usage-detail-id">
                {{ selectedDetail.id }}
              </p>
            </div>
            <button
              ref="detailCloseButton"
              type="button"
              class="usage-detail-close"
              :aria-label="t('common.close')"
              @click="closeDetail"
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
          <div
            v-if="selectedDetail"
            ref="detailBody"
            class="usage-detail-body space-y-4"
            tabindex="0"
          >
            <UsageAttemptHistory
              v-if="selectedDetail.has_fallback"
              :key="selectedDetail.id"
              :record="selectedDetail"
              :format-latency="formatE2eLatency"
            />
            <section v-for="group in detailGroups" :key="group">
              <h3 class="usage-detail-section-title">
                {{ t(`llm.usage.${group}`) }}
              </h3>
              <dl v-if="group === 'basicInfo'" class="usage-detail-values">
                <dt>{{ t('llm.usage.time') }}</dt>
                <dd>
                  <UsageTimestamp
                    :value="selectedDetail.created_at"
                    :time-zone="usageTimezone"
                    show-offset
                  />
                </dd>
                <dt>{{ t('llm.usage.startedAt') }}</dt>
                <dd>
                  <UsageTimestamp
                    :value="selectedDetail.started_at"
                    :time-zone="usageTimezone"
                    show-offset
                  />
                </dd>
                <dt>{{ t('llm.usage.user') }}</dt>
                <dd>
                  {{ selectedDetail.username || selectedDetail.user_id || '–' }}
                </dd>
                <dt>{{ t('llm.usage.configModel') }}</dt>
                <dd class="usage-detail-model">
                  {{ selectedDetail.model || '–' }}
                </dd>
                <dt>{{ t('llm.usage.responseModel') }}</dt>
                <dd class="usage-detail-model">
                  {{ selectedDetail.metadata?.response_model || '–' }}
                </dd>
                <dt>{{ t('llm.usage.result') }}</dt>
                <dd>{{ t(`llm.usage.${usageResult(selectedDetail)}`) }}</dd>
              </dl>
              <dl v-else class="usage-detail-values">
                <template
                  v-for="[metric, value] in detailMetrics"
                  :key="metric"
                >
                  <dt>{{ t(metric) }}</dt>
                  <dd>{{ value }}</dd>
                </template>
              </dl>
            </section>
            <div
              v-if="selectedDetail.error"
              class="border-t border-gray-200 pt-6"
            >
              <h3 class="text-sm font-semibold text-gray-900 mb-4">
                {{ t('llm.usage.error') }}
              </h3>
              <div
                class="rounded-lg border border-red-200 bg-red-50 p-4 shadow-sm"
              >
                <pre
                  class="text-xs font-mono text-red-800 whitespace-pre-wrap break-words"
                  >{{
                    runFailureMessage(
                      selectedDetail.error,
                      t,
                      t('llm.usage.failed')
                    )
                  }}</pre
                >
              </div>
            </div>
            <div
              v-if="
                selectedDetail.success &&
                !selectedDetail.error &&
                selectedDetail.metadata &&
                Object.keys(selectedDetail.metadata).length
              "
              class="border-t border-gray-200 pt-6"
            >
              <h3 class="text-sm font-semibold text-gray-900 mb-4">
                {{ t('llm.usage.metadata') }}
              </h3>
              <div
                class="rounded-lg border border-gray-200 bg-gray-50 p-4 shadow-sm"
              >
                <pre
                  class="text-xs font-mono text-gray-800 whitespace-pre-wrap break-words"
                  >{{ JSON.stringify(selectedDetail.metadata, null, 2) }}</pre
                >
              </div>
            </div>
          </div>
          <footer class="usage-detail-footer">
            <BaseButton
              ref="detailFooterButton"
              size="sm"
              variant="outline"
              @click="closeDetail"
            >
              {{ t('common.close') }}
            </BaseButton>
          </footer>
        </div>
      </Transition>
    </div>
  </AdminLayout>
</template>

<script setup>
import { Download, ListFilter, Plus, Search } from '@lucide/vue'
import { useElementSize } from '@vueuse/core'
import {
  ref,
  reactive,
  onMounted,
  onUnmounted,
  computed,
  nextTick,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useDebounce } from '@/composables/useDebounce'
import { useIsMobile } from '@/composables/useIsMobile'
import { useToast } from '@/composables/useToast'
import { runFailureMessage } from '@/utils/runFailureMessages'
import { formatNumLocale, formatCostLocale } from '@/utils/formatting'
import { llmAdminApi } from '@/admin/api'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import UsageAttemptHistory from './UsageAttemptHistory.vue'
import UsageTimestamp from './UsageTimestamp.vue'
import {
  defaultUsageDateRange,
  formatUsageBucket,
  readUsageBucketFilter,
  usageCalendarDate
} from '@/admin/utils/llmUsageDates'
import { usePreferencesStore } from '@/store/preferences'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDateInput from '@/components/ui/BaseDateInput.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const { showError } = useToast()
const preferencesStore = usePreferencesStore()
const isUsageRoute = computed(
  () => route.name === 'LLMUsage' || route.name === 'PlatformLLMUsage'
)
const bucketFilter = computed(() =>
  isUsageRoute.value ? readUsageBucketFilter(route.query) : null
)
const usageTimezone = computed(
  () =>
    bucketFilter.value?.timezone || preferencesStore.currentTimezone || 'UTC'
)
const bucketLabel = computed(() => {
  const { startDate, granularity, bucket, timezone } = bucketFilter.value
  const calendar =
    granularity === 'year'
      ? formatUsageBucket(bucket, granularity, locale.value)
      : new Date(`${startDate}T00:00:00Z`).toLocaleDateString(locale.value, {
          timeZone: 'UTC',
          year: 'numeric',
          month: 'short',
          day: 'numeric'
        })
  const hour =
    granularity === 'day'
      ? formatUsageBucket(bucket, granularity, locale.value)
      : ''
  return [calendar, hour, timezone].filter(Boolean).join(' · ')
})
const { isMobile } = useIsMobile(821)
const usagePanel = ref(null)
const { width: usagePanelWidth } = useElementSize(usagePanel)
const compactFilters = computed(
  () =>
    isMobile.value ||
    (usagePanelWidth.value > 0 && usagePanelWidth.value < 1056)
)
const usageHeading = ref(null)
const searchInput = ref(null)
const moreFiltersButton = ref(null)
const moreFiltersOpen = ref(false)

function formatNum(value) {
  return formatNumLocale(value, locale.value)
}

function formatCost(value, currency = 'USD') {
  return formatCostLocale(value, currency, locale.value)
}

function formatE2eLatency(sec) {
  if (sec == null || typeof sec !== 'number') return '–'
  if (sec < 1) return `${(sec * 1000).toFixed(0)} ms`
  return `${sec.toFixed(2)} s`
}

function formatTtft(sec) {
  if (sec == null || typeof sec !== 'number') return '–'
  if (sec < 1) return `${(sec * 1000).toFixed(0)} ms`
  return `${sec.toFixed(2)} s`
}

function formatOutputTps(tps) {
  if (tps == null || typeof tps !== 'number') return '–'
  return `${tps.toFixed(2)} tok/s`
}

const items = ref([])
const costColumnChars = computed(() =>
  items.value.reduce(
    (longest, item) =>
      Math.max(longest, formatCost(item.cost, item.cost_currency).length),
    0
  )
)
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
let listRequestId = 0
let exportRequestId = 0
const filters = reactive({
  search: '',
  model: '',
  result: '',
  startDate: '',
  endDate: ''
})
const userOptions = ref([])
const selectedUserId = ref('')
const initialDates = ref(null)
const extraFilterCount = computed(() => {
  const dates = initialDates.value
  const customDates =
    !bucketFilter.value &&
    dates &&
    (filters.startDate !== dates.startDate || filters.endDate !== dates.endDate)
  return Number(!!selectedUserId.value) + Number(!!customDates)
})
const selectedUserLabel = computed(
  () =>
    userOptions.value.find((user) => user.id === selectedUserId.value)?.label
)
const selectedUserFilterLabel = computed(
  () =>
    selectedUserLabel.value ||
    t('llm.usage.selectedUser', { id: selectedUserId.value })
)
const modelOptions = ref([])
const modelOptionsLoading = ref(false)
const modelOptionsError = ref(false)
let modelOptionsRequestId = 0
const detailVisible = ref(false)
const selectedDetail = ref(null)
const lastDetailTrigger = ref(null)
const detailCloseButton = ref(null)
const detailBody = ref(null)
const detailFooterButton = ref(null)
const detailGroups = computed(() =>
  selectedDetail.value?.has_fallback
    ? ['usageMetrics', 'basicInfo']
    : ['basicInfo', 'usageMetrics']
)
const detailMetrics = computed(() => {
  const row = selectedDetail.value
  if (!row) return []
  return [
    ['llm.usage.promptTokens', formatNum(row.prompt_tokens)],
    ['llm.usage.completionTokens', formatNum(row.completion_tokens)],
    ['llm.usage.totalTokens', formatNum(row.total_tokens)],
    ...(row.cached_tokens == null
      ? []
      : [['llm.stats.cachedTokens', formatNum(row.cached_tokens)]]),
    ['llm.usage.costUsd', formatCost(row.cost, row.cost_currency)],
    ['llm.usage.e2eLatency', formatE2eLatency(row.e2e_latency_sec)],
    ...(row.ttft_sec == null
      ? []
      : [['llm.usage.ttftSec', formatTtft(row.ttft_sec)]]),
    ['llm.usage.outputTps', formatOutputTps(row.output_tps)]
  ]
})

function openDetail(record, event) {
  const trigger = event.currentTarget
  lastDetailTrigger.value = trigger.matches('button')
    ? trigger
    : trigger.querySelector('.usage-user')
  selectedDetail.value = record
  detailVisible.value = true
  nextTick(() => detailCloseButton.value?.focus())
}

function closeDetail() {
  detailVisible.value = false
  selectedDetail.value = null
  lastDetailTrigger.value?.focus?.()
  lastDetailTrigger.value = null
}

function onDetailKeydown(event) {
  if (event.key === 'Escape' && detailVisible.value) closeDetail()
  if (event.key !== 'Tab' || !detailVisible.value) return
  const stops = [
    detailCloseButton.value,
    detailBody.value,
    detailFooterButton.value?.$el
  ].filter(Boolean)
  if (!stops.length) return
  const from = stops.indexOf(document.activeElement)
  const next =
    from < 0
      ? 0
      : (from + (event.shiftKey ? -1 : 1) + stops.length) % stops.length
  event.preventDefault()
  stops[next].focus()
}

function toUserLabel(u) {
  const parts = []
  if (u.username) parts.push(u.username)
  if (u.email) parts.push(u.email)
  if (u.nickname) parts.push(u.nickname)
  if (parts.length === 0 && u.id) parts.push(String(u.id))
  return parts.join(' · ')
}

async function fetchUserOptions() {
  try {
    const data = await llmAdminApi.getUsers({ page_size: 200 })
    const list = Array.isArray(data)
      ? data
      : Array.isArray(data?.results)
        ? data.results
        : []
    userOptions.value = list.map((u) => ({
      id: String(u.id),
      label: toUserLabel(u)
    }))
  } catch {
    userOptions.value = []
  }
}

async function fetchModelOptions() {
  const requestId = ++modelOptionsRequestId
  modelOptionsLoading.value = true
  try {
    const models = await llmAdminApi.getUsageModels()
    if (requestId !== modelOptionsRequestId) return
    if (
      !Array.isArray(models) ||
      models.some((model) => typeof model !== 'string' || !model)
    ) {
      modelOptionsError.value = true
      return
    }
    modelOptions.value = models
    modelOptionsError.value = false
    return true
  } catch {
    if (requestId === modelOptionsRequestId) modelOptionsError.value = true
  } finally {
    if (requestId === modelOptionsRequestId) modelOptionsLoading.value = false
  }
}

async function retryModelOptions(event) {
  const trigger = event.currentTarget
  const wasFocused = document.activeElement === trigger
  const recovered = await fetchModelOptions()
  await nextTick()
  if (
    !wasFocused ||
    (document.activeElement !== document.body &&
      document.activeElement !== trigger)
  ) {
    return
  }
  if (!recovered) {
    if (trigger.isConnected && !trigger.disabled) trigger.focus()
    return
  }
  const filter = document.getElementById('llm-usage-model-filter')
  const target =
    filter && !filter.disabled
      ? filter
      : document.getElementById('llm-usage-refresh')
  target?.focus()
}

const resultTabs = computed(() => [
  { value: '', label: t('llm.usage.all') },
  { value: 'succeeded', label: t('llm.usage.succeeded') },
  { value: 'transferred', label: t('llm.usage.transferred') },
  { value: 'failed', label: t('llm.usage.failed') }
])

function usageResult(record) {
  if (!record.success) return 'failed'
  return record.result === 'transferred' ? 'transferred' : 'succeeded'
}

function selectResult(value) {
  filters.result = value
  onFiltersChanged()
}

function onFiltersChanged() {
  cancelDebounce()
  page.value = 1
  fetchList()
}

function onUserFilterChanged() {
  if (!bucketFilter.value) {
    onFiltersChanged()
    return
  }
  const query = { ...route.query }
  if (selectedUserId.value) query.user_id = selectedUserId.value
  else delete query.user_id
  router.replace({ query })
}

function applyUsageBucket(bucket) {
  filters.startDate = bucket.startDate
  filters.endDate = bucket.endDate
  selectedUserId.value = bucket.userId
}

async function clearUsageBucket() {
  const query = { ...route.query }
  for (const key of ['bucket', 'bucket_granularity', 'timezone', 'user_id']) {
    delete query[key]
  }
  await router.replace({ query })
  if (!bucketFilter.value) searchInput.value?.focus()
}

function applyModelFilter() {
  page.value = 1
  fetchList()
}

const { debouncedFn: onModelInput, cancel: cancelDebounce } = useDebounce(
  applyModelFilter,
  300
)

function onSearchInput() {
  listRequestId += 1
  loading.value = true
  error.value = ''
  onModelInput()
}

const totalPages = computed(() =>
  Math.max(1, Math.ceil(total.value / pageSize.value))
)

function goPrevPage() {
  if (page.value <= 1) return
  page.value -= 1
  fetchList()
}

function goNextPage() {
  if (page.value >= totalPages.value) return
  page.value += 1
  fetchList()
}

function handlePageSizeChange() {
  page.value = 1
  fetchList()
}

function usageRequestFilters() {
  const params = { timezone: usageTimezone.value }
  if (bucketFilter.value) {
    params.bucket = bucketFilter.value.bucket
    params.bucket_granularity = bucketFilter.value.granularity
  }
  if (selectedUserId.value) params.user_id = selectedUserId.value
  if (filters.search) params.search = filters.search
  if (filters.model) params.model_exact = filters.model
  if (filters.result) params.result = filters.result
  if (filters.startDate) params.start_date = filters.startDate
  if (filters.endDate) params.end_date = filters.endDate
  return params
}

async function exportCsv() {
  if (exporting.value || loading.value || error.value) return
  const requestId = ++exportRequestId
  exporting.value = true
  try {
    const params = usageRequestFilters()
    const date = usageCalendarDate(params.timezone)
    const blob = await llmAdminApi.exportLLMUsage(params)
    if (requestId !== exportRequestId) return
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `llm-usage-${date}.csv`
    link.click()
    URL.revokeObjectURL(url)
  } catch {
    if (requestId === exportRequestId) showError(t('llm.usage.exportFailed'))
  } finally {
    exporting.value = false
  }
}

async function fetchList() {
  const requestId = ++listRequestId
  loading.value = true
  error.value = ''
  try {
    const params = {
      page: page.value,
      page_size: pageSize.value,
      ...usageRequestFilters()
    }
    const data = await llmAdminApi.getLLMUsage(params)
    if (requestId !== listRequestId) return
    items.value = data?.results ?? []
    total.value = data?.total ?? 0
  } catch (err) {
    if (requestId !== listRequestId) return
    error.value = t('llm.usage.loadFailed')
    items.value = []
    total.value = 0
  } finally {
    if (requestId === listRequestId) loading.value = false
  }
}

function refreshUsage() {
  fetchModelOptions()
  fetchList()
}

onMounted(() => {
  document.addEventListener('keydown', onDetailKeydown)
  initialDates.value = defaultUsageDateRange(usageTimezone.value)
  Object.assign(filters, initialDates.value)
  if (bucketFilter.value) {
    applyUsageBucket(bucketFilter.value)
    usageHeading.value?.focus()
  }
  fetchUserOptions()
  refreshUsage()
})

watch([bucketFilter, usageTimezone], ([bucket]) => {
  if (!isUsageRoute.value) return
  if (bucket) applyUsageBucket(bucket)
  onFiltersChanged()
})
watch(compactFilters, async (compact) => {
  if (!compact && document.activeElement === moreFiltersButton.value?.$el) {
    await nextTick()
    if (document.activeElement === document.body) searchInput.value?.focus()
  }
})

onUnmounted(() => {
  document.removeEventListener('keydown', onDetailKeydown)
  cancelDebounce()
  listRequestId += 1
  exportRequestId += 1
  modelOptionsRequestId += 1
})
</script>

<style scoped>
.llm-usage-page {
  padding: 0;
}

.llm-usage-detail {
  max-width: 860px;
  border-inline-start: 1px solid var(--sl-border-default);
  background: var(--sl-bg-surface);
}

.usage-detail-header {
  display: flex;
  flex: none;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--sl-border-default);
}

.usage-detail-header h2 {
  color: var(--sl-text-primary);
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.015em;
}

.usage-detail-id {
  margin-top: 4px;
  color: var(--sl-text-muted);
  overflow-wrap: anywhere;
  font:
    11px/1.3 ui-monospace,
    monospace;
}

.usage-detail-close {
  display: grid;
  flex: none;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 10px;
  color: var(--sl-text-muted);
}

.usage-detail-close:hover {
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}

.usage-detail-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px 18px;
}

.usage-detail-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-muted);
  font:
    600 10px/1 ui-monospace,
    monospace;
  letter-spacing: 0.09em;
  text-transform: uppercase;
}

.usage-detail-section-title::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}

.usage-detail-values {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 9px 12px;
}

.usage-detail-values dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
}

.usage-detail-values dd {
  color: var(--sl-text-primary);
  overflow-wrap: anywhere;
  font-size: 12.5px;
  line-height: 1.5;
}

.usage-detail-footer {
  display: flex;
  flex: none;
  padding: 12px 18px;
  border-top: 1px solid var(--sl-border-default);
}

.usage-detail-footer button {
  border-radius: 8px;
}

.usage-detail-close:focus-visible,
.usage-detail-body:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -2px;
}

@media (max-width: 820px) {
  .llm-usage-detail {
    border-inline-start: none;
  }

  .usage-detail-header {
    padding: 12px;
  }

  .usage-detail-close {
    width: 44px;
    height: 44px;
  }

  .usage-detail-body {
    padding: 14px 12px;
  }

  .usage-detail-values {
    grid-template-columns: 88px minmax(0, 1fr);
  }

  .usage-detail-footer {
    padding: 10px 12px;
  }

  .usage-detail-footer button {
    flex: 1;
    min-height: 44px;
  }
}

.usage-bucket-filter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--admin-border, #e5e7eb);
  font-size: 13px;
}

.usage-bucket-filter p {
  margin: 0;
  overflow-wrap: anywhere;
}

@media (max-width: 820px) {
  .usage-bucket-filter button {
    min-height: 44px;
  }
}
.usage-table .usage-col-user {
  width: var(--usage-user-width);
}
.usage-table .usage-col-io {
  width: var(--usage-io-width);
}
.usage-table .usage-col-cost {
  width: var(--usage-cost-width);
}
.usage-table .usage-col-latency {
  width: var(--usage-latency-width);
}
.usage-table .usage-col-result {
  width: var(--usage-result-width);
}
.usage-table .usage-col-time {
  width: var(--usage-time-width);
}
.usage-table .usage-model,
.usage-mobile-model {
  display: block;
  overflow: hidden;
  font:
    12px/1.4 ui-monospace,
    monospace;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.usage-heading {
  margin-bottom: 12px;
}
.usage-heading > button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  box-shadow: none;
}
.usage-panel {
  container-type: inline-size;
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
}
.usage-toolbar {
  min-height: 59px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--sl-border-default);
}
.usage-search,
.usage-selects,
.usage-dates {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.usage-search {
  flex: 1 1 10rem;
  max-width: 322px;
}
.usage-search .admin-toolbar-search {
  flex: 1 1 0;
  min-width: 0;
}
.usage-refresh {
  flex: 0 0 34px;
  width: 34px;
  height: 34px;
  padding: 0;
}
.usage-toolbar .admin-status-tabs {
  max-width: 100%;
}
.usage-more {
  flex: none;
  min-width: 34px;
  height: 34px;
  padding-inline: 7px;
}
.usage-filter-count {
  min-width: 17px;
  padding-inline: 3px;
  border-radius: 999px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
  text-align: center;
}
.usage-selects {
  flex: 0 1 15rem;
}
.usage-dates {
  flex: 0 1 17rem;
}
.usage-selects > .admin-filter-chip,
.usage-dates :deep(label) {
  flex: 1 1 0;
  min-width: 0;
}
.usage-dates :deep(label),
.usage-dates :deep(.base-date-input) {
  height: 34px;
}
.usage-dates :deep(.base-date-input) {
  padding-right: 2rem;
}
.usage-dates :deep(label > span) {
  right: 2rem;
  line-height: 1.15;
  white-space: normal;
}
.usage-table-wrap {
  container-type: inline-size;
  overflow: auto;
}
.usage-table {
  --usage-cell-padding: 16px;
  --usage-number-end-padding: 0px;
  --usage-user-width: 106px;
  --usage-model-min: 96px;
  --usage-io-width: 136px;
  --usage-latency-width: 96px;
  --usage-result-width: 126px;
  --usage-time-width: 142px;
  --usage-cost-min: 96px;
  --usage-cost-width: max(
    var(--usage-cost-min),
    calc(
      var(--usage-cost-chars) * 7.5px + var(--usage-cell-padding) +
        var(--usage-number-end-padding)
    )
  );
  width: 100%;
  min-width: calc(
    var(--usage-user-width) + var(--usage-model-min) + var(--usage-io-width) +
      var(--usage-cost-width) + var(--usage-latency-width) +
      var(--usage-result-width) + var(--usage-time-width)
  );
  table-layout: fixed;
  border-spacing: 0;
  border-collapse: separate;
}
.usage-table th {
  height: 40px;
  padding: 0 var(--usage-cell-padding);
  border-bottom: 1px solid var(--sl-border-default);
  color: var(--sl-text-muted);
  font-size: 13px;
  font-weight: 500;
  text-align: left;
}
.usage-table td {
  height: 56px;
  padding: 8px var(--usage-cell-padding);
  border-bottom: 1px solid var(--sl-border-soft);
  color: var(--sl-text-primary);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.usage-table :is(.usage-cost-cell, .usage-latency-cell) {
  padding-inline-end: var(--usage-number-end-padding);
  text-align: right;
  white-space: nowrap;
}
.usage-table tbody tr {
  cursor: pointer;
}
.usage-table :is(th, td):first-child {
  position: sticky;
  z-index: 1;
  inset-inline-start: 0;
  background: var(--sl-bg-surface);
}
.usage-table tbody tr:is(:hover, :focus-within),
.usage-table tbody tr:is(:hover, :focus-within) > :first-child {
  background: var(--sl-bg-hover);
}
.usage-table tbody tr:last-child td {
  border-bottom: 0;
}
.usage-user {
  font-weight: 600;
  text-align: left;
}
.usage-table .usage-user {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.usage-numeric,
.usage-time {
  color: var(--sl-text-muted) !important;
  font:
    12px/1.4 ui-monospace,
    monospace !important;
}
.usage-table .usage-time {
  overflow-wrap: normal;
}
.usage-result {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.usage-result::before {
  content: '';
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #d0574c;
}
.usage-result.succeeded::before {
  background: #4ba67c;
}
.usage-result.transferred::before {
  background: #c27a0a;
}
.usage-mobile-list {
  display: none;
}
.usage-mobile-row {
  display: block;
  width: 100%;
  padding: 12px 14px;
  text-align: left;
  font-size: 13px;
  color: var(--sl-text-primary);
  overflow-wrap: anywhere;
}
.usage-mobile-row + .usage-mobile-row {
  border-top: 1px solid var(--sl-border-soft);
}
.usage-mobile-row:hover {
  background: var(--sl-bg-hover);
}
.usage-mobile-row:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.usage-mobile-row > .usage-user {
  display: block;
  padding-bottom: 6px;
}
.usage-mobile-field {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  align-items: baseline;
  gap: 10px;
  padding: 3px 0;
}
.usage-mobile-field > :first-child {
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 500;
}
.usage-detail-model {
  overflow-wrap: anywhere;
}
@media (max-width: 820px) {
  .usage-table-wrap {
    display: none;
  }
  .usage-mobile-list {
    display: block;
  }
  .usage-toolbar {
    row-gap: 4px;
    padding: 6px 12px 2px;
  }
  .usage-search,
  .usage-dates {
    flex: 1 0 100%;
    max-width: none;
  }
  .usage-selects {
    display: contents;
  }
  .usage-selects > .usage-model-filter {
    flex: 0 0 90px;
  }
  .usage-model-filter :deep(.sl-dropdown-trigger) {
    padding-inline-start: 8px;
  }
  .usage-model-filter :deep(.sl-dropdown-trigger > span > svg) {
    margin-inline-end: 2px;
  }
  .usage-selects > .usage-user-filter {
    flex: 1 1 136px;
  }
  .usage-search .admin-toolbar-search {
    max-width: none;
    height: 44px;
  }
  .usage-refresh {
    flex-basis: 44px;
    width: 44px;
    height: 44px;
  }
  .usage-toolbar .admin-status-tabs {
    flex: 0 0 auto;
    min-width: min(233px, 100%);
    order: 0;
    padding: 0 2px;
  }
  .usage-toolbar .admin-status-tabs button {
    flex: 1 0 auto;
    min-width: 44px;
    min-height: 44px;
    padding-inline: 8px;
  }
  .usage-more {
    min-width: 44px;
    height: 44px;
    gap: 4px;
  }
  .usage-retry {
    min-height: 44px;
  }
  .usage-dates :deep(label),
  .usage-dates :deep(.base-date-input) {
    height: 44px;
  }
  .usage-heading {
    align-items: flex-start;
    flex-wrap: wrap;
    row-gap: 6px;
  }
  .usage-heading > button {
    width: 100%;
    min-height: 44px;
    justify-content: center;
  }
}
@media (max-width: 388px) {
  .usage-toolbar {
    row-gap: 3px;
    padding-block: 3px 1px;
  }
}
@media (max-width: 360px) {
  .usage-toolbar .admin-status-tabs button {
    padding-inline: 4px;
  }
}
@media (min-width: 821px) and (max-width: 980px) {
  .llm-usage-page .usage-heading,
  .usage-heading .admin-heading-copy {
    column-gap: 6px;
  }
  .usage-heading > button {
    padding-inline: 8px;
  }
}
@media (min-width: 821px) {
  .llm-usage-page {
    width: auto;
    margin-inline-end: 8px;
  }

  .usage-heading {
    display: flex;
    align-items: baseline;
    gap: 14px;
  }

  .usage-heading p {
    margin-top: 0;
  }

  .usage-toolbar {
    padding-inline: 16px;
    reading-flow: flex-visual;
  }
  .usage-toolbar .admin-status-tabs {
    order: -1;
  }

  @container (width >= 590px) {
    .usage-search {
      flex-basis: 128px;
    }
    .usage-toolbar[data-compact-filters='true'][data-filters-expanded='false']
      .usage-search {
      flex-basis: 120px;
      max-width: 280px;
    }
    .usage-toolbar[data-compact-filters='true'][data-filters-expanded='false']
      .usage-selects {
      flex-basis: 90px;
    }
  }

  @container (width < 750px) {
    .usage-dates :deep(.base-date-input) {
      padding-right: 1.25rem;
    }
    .usage-dates :deep(label > svg) {
      right: 4px;
    }
    .usage-dates :deep(label > span) {
      right: 1.25rem;
    }
  }

  @container (width < 590px) {
    .usage-toolbar {
      padding-block: 12px;
    }
    .usage-toolbar .admin-status-tabs {
      overflow-x: auto;
    }
    .usage-search {
      flex-basis: 200px;
      max-width: 280px;
    }
    .usage-toolbar[data-filters-expanded='false'] .usage-selects {
      flex: 0 0 90px;
    }
    .usage-dates,
    .usage-toolbar[data-filters-expanded='true'] .usage-selects {
      flex-basis: 100%;
    }
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  .usage-toolbar .admin-toolbar-search,
  .usage-toolbar .admin-status-tabs button,
  .usage-more,
  .usage-dates :deep(label),
  .usage-dates :deep(.base-date-input) {
    height: 44px;
  }
  .usage-toolbar .admin-status-tabs {
    padding-block: 0;
  }
  .usage-toolbar .admin-status-tabs button,
  .usage-more {
    min-width: 44px;
  }
  .usage-refresh {
    flex-basis: 44px;
    width: 44px;
    height: 44px;
  }
  @container (width >= 590px) {
    .usage-toolbar[data-compact-filters='true'][data-filters-expanded='false']
      .usage-search {
      flex-basis: 148px;
    }
  }
}
@container (width < 860px) {
  .usage-table {
    --usage-cell-padding: 8px;
    --usage-number-end-padding: var(--usage-cell-padding);
    --usage-user-width: 90px;
    --usage-io-width: 104px;
    --usage-latency-width: 68px;
    --usage-result-width: 104px;
    --usage-time-width: 104px;
    --usage-cost-min: 80px;
  }
}

.usage-empty {
  min-height: 220px;
  padding: 56px 24px;
  text-align: center;
}

.usage-empty-icon {
  display: flex;
  width: 44px;
  height: 44px;
  margin: 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
}

.usage-empty-title {
  margin-top: 12px;
  color: var(--sl-text-primary);
  font-size: 14px;
  font-weight: 600;
}

.usage-empty-description {
  margin-top: 12px;
  color: var(--sl-text-muted);
  font-size: 13px;
}
</style>

<style>
:root[data-theme='dark']
  .llm-usage-page
  :is(.bg-white, .bg-gray-50, .bg-gray-100) {
  background-color: var(--sl-bg-surface);
}

:root[data-theme='dark']
  .llm-usage-page
  :is(.border-gray-100, .border-gray-200, .border-gray-300) {
  border-color: var(--sl-border-default);
}

:root[data-theme='dark']
  .llm-usage-page
  :is(.divide-gray-100, .divide-gray-200)
  > :not([hidden])
  ~ :not([hidden]) {
  border-color: var(--sl-border-default);
}

:root[data-theme='dark'] .llm-usage-page :is(.bg-green-50, .bg-green-100) {
  background-color: rgb(73 211 154 / 0.14);
}

:root[data-theme='dark'] .llm-usage-page :is(.text-green-700, .text-green-800) {
  color: #49d39a;
}

:root[data-theme='dark'] .llm-usage-page :is(.bg-red-50, .bg-red-100) {
  background-color: rgb(242 128 111 / 0.14);
}

:root[data-theme='dark'] .llm-usage-page :is(.text-red-700, .text-red-800) {
  color: #f2806f;
}

:root[data-theme='dark']
  .llm-usage-page
  :is(.text-gray-900, .text-gray-800, .text-gray-700, .text-gray-600) {
  color: var(--sl-text-primary);
}

:root[data-theme='dark']
  .llm-usage-page
  :is(.text-gray-500, .text-gray-400, .text-gray-300) {
  color: var(--sl-text-muted);
}

:root[data-theme='dark']
  .llm-usage-page
  :is(.hover\:bg-gray-50:hover, .hover\:bg-gray-100:hover) {
  background-color: var(--sl-bg-hover);
}

:root[data-theme='dark'] .llm-usage-detail-backdrop {
  background-color: rgb(0 0 0 / 0.68);
}
</style>
