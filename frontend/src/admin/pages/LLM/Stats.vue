<template>
  <AdminLayout>
    <div class="admin-stats-page llm-stats-page">
      <header class="admin-page-heading stats-heading">
        <div class="admin-heading-copy">
          <h1>{{ t('llm.stats.title') }}</h1>
          <p>
            {{
              t(
                isPlatform ? 'llm.stats.platformSubtitle' : 'llm.stats.subtitle'
              )
            }}
          </p>
        </div>
      </header>

      <section
        class="admin-filter-toolbar stats-toolbar"
        :aria-label="t('llm.stats.title')"
      >
        <div class="stats-period flex rounded-lg bg-gray-100 p-1">
          <button
            v-for="opt in granularityOptions"
            :key="opt.value"
            type="button"
            :aria-pressed="granularity === opt.value"
            :class="[
              'stats-granularity-btn text-xs font-semibold rounded-md transition-colors',
              granularity === opt.value
                ? 'bg-white text-primary-600 shadow-sm'
                : 'text-gray-500 hover:text-gray-700'
            ]"
            @click="selectGranularity(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>
        <div class="stats-date-filter">
          <BaseDateInput
            v-if="granularity === 'day'"
            v-model="selectedDate"
            class="stats-date-input"
            :aria-label="t('llm.stats.selectDay')"
            :mobile-touch="false"
            input-class="stats-filter-control rounded-lg border-gray-200 focus:ring-2 focus:ring-primary-600 focus:border-primary-600"
            @change="fetchStats"
          />
          <input
            v-else-if="granularity === 'month'"
            v-model="selectedMonth"
            type="month"
            :aria-label="t('llm.stats.selectYearMonth')"
            :lang="toDocumentLang(locale)"
            class="stats-filter-control w-full rounded-lg border border-gray-200 px-3 text-sm focus:outline-none focus:ring-2 focus:ring-primary-600 focus:border-primary-600 hover:border-gray-300 transition-colors"
            @change="fetchStats"
          />
          <BaseSelect
            v-else
            v-model.number="selectedYear"
            :aria-label="t('llm.stats.selectYear')"
            size="sm"
            @change="fetchStats"
          >
            <option v-for="y in yearOptions" :key="y" :value="y">
              {{ y }}
            </option>
          </BaseSelect>
        </div>
        <BaseSelect
          v-if="!isPlatform"
          v-model="selectedUserId"
          :aria-label="t('llm.stats.filterByUser')"
          class="stats-user-select"
          size="sm"
          @change="fetchStats"
        >
          <option value="">{{ t('llm.stats.allUsers') }}</option>
          <option v-for="u in userOptions" :key="u.id" :value="u.id">
            {{ u.label }}
          </option>
        </BaseSelect>
        <BaseButton
          variant="outline"
          size="sm"
          class="stats-refresh-btn"
          @click="fetchStats"
        >
          <svg
            class="w-4 h-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
            />
          </svg>
          {{ t('llm.stats.refreshData') }}
        </BaseButton>
      </section>

      <div class="w-full">
        <BaseLoading v-if="loading" />

        <div v-else-if="error" role="alert" class="stats-empty-state">
          <p class="text-sm font-medium text-red-700">{{ error }}</p>
          <BaseButton class="mt-4" size="sm" @click="fetchStats">
            {{ t('common.tryAgain') }}
          </BaseButton>
        </div>

        <div v-else-if="!hasUsageData" role="status" class="stats-empty-state">
          <div class="stats-empty-icon" aria-hidden="true">
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
            >
              <path d="M5 20V10M12 20V4M19 20v-7" />
            </svg>
          </div>
          <h2 class="stats-empty-title">{{ t('llm.stats.emptyTitle') }}</h2>
          <p v-if="!isPlatform" class="stats-empty-description">
            {{ t('llm.stats.emptyDescription') }}
          </p>
          <BaseButton
            v-if="!isPlatform"
            class="mt-4"
            size="sm"
            @click="router.push(modelConfigPath)"
          >
            {{ t('llm.stats.emptyAction') }}
          </BaseButton>
        </div>

        <template v-else>
          <section
            v-if="tokenPeak"
            class="stats-peak-banner"
            :class="{ 'stats-peak-banner--dark': isDarkTheme }"
            aria-labelledby="stats-peak-title"
          >
            <Zap :size="16" aria-hidden="true" />
            <p>
              <strong id="stats-peak-title">{{
                t('llm.stats.tokenPeak', {
                  time: formatBucketLabel(tokenPeak.bucket)
                })
              }}</strong>
              {{ t('llm.stats.tokenPeakRatio', { ratio: peakRatio }) }}
              <span v-if="tokenPeak.top_user">
                {{
                  t('llm.stats.tokenPeakTopUser', {
                    user: tokenPeak.top_user.username,
                    share: peakUserShare
                  })
                }}
              </span>
              <span v-if="tokenPeak.top_model">
                {{
                  t('llm.stats.tokenPeakTopModel', {
                    model: tokenPeak.top_model
                  })
                }}
              </span>
            </p>
            <RouterLink
              v-if="peakDestination"
              :to="peakDestination"
              class="stats-peak-link"
            >
              {{ t('llm.stats.tokenPeakView') }}
            </RouterLink>
          </section>

          <section
            class="stats-summary-grid"
            :aria-label="t('llm.stats.title')"
          >
            <div class="stats-summary-card">
              <div class="stats-card-label">
                {{ t('llm.stats.totalTokens') }}
              </div>
              <div class="stats-summary-value">
                {{ formatNum(statsData.summary?.total_tokens) }}
              </div>
            </div>
            <div class="stats-summary-card">
              <div class="stats-card-label">
                {{ t('llm.stats.totalCalls') }}
              </div>
              <div class="stats-summary-value">
                {{ formatNum(statsData.summary?.total_calls) }}
              </div>
            </div>
            <div class="stats-summary-card">
              <div class="stats-card-label">
                {{ t('llm.stats.totalCostUsd') }}
              </div>
              <div class="stats-summary-value">
                {{ costDisplayText(statsData.summary) }}
              </div>
              <div
                v-if="costCoverageNote(statsData.summary)"
                class="stats-cost-note"
              >
                {{ costCoverageNote(statsData.summary) }}
              </div>
            </div>
          </section>

          <section
            class="stats-token-grid"
            :aria-label="t('llm.stats.totalTokens')"
          >
            <div class="stats-token-card">
              <div class="stats-card-label">
                {{ t('llm.stats.promptTokens') }}
              </div>
              <div class="stats-token-value">
                {{ formatNum(statsData.summary?.total_prompt_tokens) }}
              </div>
            </div>
            <div class="stats-token-card">
              <div class="stats-card-label">
                {{ t('llm.stats.completionTokens') }}
              </div>
              <div class="stats-token-value">
                {{ formatNum(statsData.summary?.total_completion_tokens) }}
              </div>
            </div>
            <div class="stats-token-card">
              <div class="stats-card-label">
                {{ t('llm.stats.cachedTokens') }}
              </div>
              <div class="stats-token-value">
                {{ formatNum(statsData.summary?.total_cached_tokens) }}
              </div>
            </div>
            <div class="stats-token-card">
              <div class="stats-card-label">
                {{ t('llm.stats.reasoningTokens') }}
              </div>
              <div class="stats-token-value">
                {{ formatNum(statsData.summary?.total_reasoning_tokens) }}
              </div>
            </div>
          </section>

          <div v-if="trendCharts.length" class="stats-trend-grid">
            <template v-for="chart in trendCharts" :key="chart.key">
              <StatsPerformanceSummary
                v-if="chart.key === 'performance-summary'"
                v-model="performanceMetric"
                class="stats-trend-card stats-performance-card"
                :rows="performanceSummary"
                :has-trends="performanceCharts.length > 0"
                :show-trends="showPerformanceTrends"
                @toggle-trends="showPerformanceTrends = !showPerformanceTrends"
              />
              <section
                v-else
                class="stats-trend-card"
                :class="{ 'stats-trend-card--wide': trendCharts.length === 1 }"
              >
                <div class="stats-trend-heading">
                  <div>
                    <h2>{{ chart.title }}</h2>
                    <p v-if="chart.subtitle">{{ chart.subtitle }}</p>
                  </div>
                  <BaseSelect
                    v-if="
                      chart.key === 'model-cost' &&
                      modelCostTrend.currencies.length > 1
                    "
                    :model-value="modelCostTrend.currency"
                    :aria-label="t('llm.stats.costCurrency')"
                    :full-width="false"
                    class="stats-cost-currency"
                    size="sm"
                    @update:model-value="selectedCostCurrency = $event"
                  >
                    <option
                      v-for="currency in modelCostTrend.currencies"
                      :key="currency"
                      :value="currency"
                    >
                      {{ currency }}
                    </option>
                  </BaseSelect>
                </div>
                <div
                  v-if="chart.key !== 'total-tokens'"
                  class="stats-chart-legend sl-scrollbar"
                  :class="{
                    'stats-chart-legend--cost': chart.key === 'model-cost'
                  }"
                >
                  <button
                    v-for="series in chart.data.datasets"
                    :key="series.label"
                    type="button"
                    :aria-pressed="!series.hidden"
                    @click="toggleSeries(chart.key, series.label)"
                  >
                    <span
                      class="stats-legend-dot"
                      :style="{ backgroundColor: series.borderColor }"
                      aria-hidden="true"
                    />
                    <span class="stats-legend-label">{{ series.label }}</span>
                  </button>
                </div>
                <div class="stats-trend-chart">
                  <Bar
                    v-if="chart.key === 'model-tokens'"
                    :data="chart.data"
                    :options="barChartOptions"
                    :aria-label="chart.title"
                  />
                  <Line
                    v-else
                    :data="chart.data"
                    :options="
                      chart.key === 'model-cost'
                        ? costChartOptions
                        : lineChartOptions
                    "
                    :aria-label="chart.title"
                  />
                </div>
              </section>
            </template>
          </div>

          <section v-if="byModel.length" class="stats-model-panel">
            <h2 class="stats-model-heading">
              {{ t('llm.stats.byModel') }}
            </h2>
            <div
              class="stats-model-table sl-scrollbar"
              role="region"
              :aria-label="t('llm.stats.byModel')"
              tabindex="0"
            >
              <table class="min-w-full divide-y divide-gray-200" role="table">
                <thead class="bg-gray-50" role="rowgroup">
                  <tr role="row">
                    <th
                      scope="col"
                      role="columnheader"
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.model') }}
                    </th>
                    <th
                      scope="col"
                      role="columnheader"
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.totalTokens') }}
                    </th>
                    <th
                      scope="col"
                      role="columnheader"
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.promptTokens') }}
                    </th>
                    <th
                      scope="col"
                      role="columnheader"
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.completionTokens') }}
                    </th>
                    <th
                      scope="col"
                      role="columnheader"
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.totalCalls') }}
                    </th>
                    <th
                      scope="col"
                      role="columnheader"
                      class="stats-model-cost px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.totalCostUsd') }}
                    </th>
                  </tr>
                </thead>
                <tbody
                  class="bg-white divide-y divide-gray-100"
                  role="rowgroup"
                >
                  <tr
                    v-for="row in byModel"
                    role="row"
                    :key="row.model || row.name"
                    class="hover:bg-gray-50 transition-colors duration-150"
                  >
                    <td
                      role="cell"
                      class="stats-model-name px-4 py-3 whitespace-nowrap text-sm font-medium text-gray-900"
                    >
                      {{ row.model ?? row.name ?? '-' }}
                    </td>
                    <td
                      role="cell"
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.totalTokens')
                      }}</span>
                      {{ formatNum(row.total_tokens) }}
                    </td>
                    <td
                      role="cell"
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.promptTokens')
                      }}</span>
                      {{ formatNum(row.total_prompt_tokens) }}
                    </td>
                    <td
                      role="cell"
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.completionTokens')
                      }}</span>
                      {{ formatNum(row.total_completion_tokens) }}
                    </td>
                    <td
                      role="cell"
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.totalCalls')
                      }}</span>
                      {{ formatNum(row.total_calls ?? row.count) }}
                    </td>
                    <td
                      role="cell"
                      class="stats-model-cost px-4 py-3 whitespace-nowrap text-sm text-amber-600 font-medium"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.totalCostUsd')
                      }}</span>
                      <div class="stats-model-pricing">
                        <div>
                          <template
                            v-for="(amount, index) in costDisplayText(
                              row
                            ).split(' · ')"
                            :key="index"
                          >
                            {{ index ? ' ' : ''
                            }}<span
                              :class="{
                                'stats-cost-amount':
                                  resolveCostPresentation(row).showAmount
                              }"
                              >{{ index ? '· ' : '' }}{{ amount }}</span
                            >
                          </template>
                        </div>
                        <div
                          v-if="costCoverageNote(row)"
                          class="mt-0.5 text-xs font-normal text-amber-700"
                        >
                          {{ costCoverageNote(row) }}
                        </div>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        </template>
      </div>
    </div>
  </AdminLayout>
</template>

<script setup>
import { Zap } from '@lucide/vue'
import { ref, computed, onMounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { toDocumentLang } from '@/utils/documentLang'
import {
  Chart as ChartJS,
  BarElement,
  CategoryScale,
  LinearScale,
  LineElement,
  PointElement,
  Filler,
  Title,
  Tooltip
} from 'chart.js'
import { Bar, Line } from 'vue-chartjs'
import { formatNumLocale, formatCostLocale } from '@/utils/formatting'
import { llmAdminApi } from '@/admin/api'
import { usePreferencesStore } from '@/store/preferences'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import StatsPerformanceSummary from './StatsPerformanceSummary.vue'
import { resolveCostPresentation } from '@/admin/utils/llmCostPresentation'
import { buildModelCostTrend } from '@/admin/utils/llmModelCostTrend'
import {
  formatUsageBucket,
  usageCalendarDate
} from '@/admin/utils/llmUsageDates'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDateInput from '@/components/ui/BaseDateInput.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'

ChartJS.register(
  BarElement,
  CategoryScale,
  LinearScale,
  LineElement,
  PointElement,
  Filler,
  Title,
  Tooltip
)

const { t, locale } = useI18n()
const router = useRouter()
const route = useRoute()
const isPlatform = computed(() => route.meta.platformOnly === true)
const modelConfigPath = '/management/llm/config'
const preferencesStore = usePreferencesStore()
const usageTimezone = computed(() => preferencesStore.currentTimezone || 'UTC')

function formatNum(value) {
  const s = formatNumLocale(value, locale.value)
  return s === '-' ? '0' : s
}

function formatCost(value, currency = 'USD') {
  return formatCostLocale(value, currency, locale.value)
}

function costDisplayText(record) {
  const presentation = resolveCostPresentation(record)
  if (presentation.status === 'unavailable') {
    return t('llm.stats.costUnavailable')
  }
  if (!presentation.showAmount) {
    return t('llm.stats.costUnknown')
  }
  if (record?.cost_totals && Object.keys(record.cost_totals).length > 1) {
    return Object.entries(record.cost_totals)
      .map(([currency, value]) => formatCost(value, currency))
      .join(' · ')
  }
  return formatCost(
    record?.total_cost ?? record?.cost,
    record?.total_cost_currency
  )
}

function costCoverageNote(record) {
  const presentation = resolveCostPresentation(record)
  if (
    ['unavailable', 'partial'].includes(presentation.status) &&
    presentation.unpricedCalls !== null
  ) {
    return t('llm.stats.costUnpricedCalls', presentation.unpricedCalls)
  }
  if (presentation.status === 'unknown') {
    return t('llm.stats.costCoverageUnknown')
  }
  return ''
}

const statsData = ref(null)
const hasUsageData = computed(() => {
  const summary = statsData.value?.summary
  return Boolean(
    Number(summary?.total_calls) ||
      Number(summary?.total_tokens) ||
      Number(summary?.total_prompt_tokens) ||
      Number(summary?.total_completion_tokens) ||
      byModel.value.length
  )
})
const loading = ref(false)
const error = ref('')
let statsRequestId = 0
const isDarkTheme = computed(() => preferencesStore.resolvedTheme === 'dark')
const userOptions = ref([])
const selectedUserId = ref('')
const selectedCostCurrency = ref('')
const performanceMetric = ref('p50_e2e_latency_sec')
const showPerformanceTrends = ref(false)
const selectedDate = ref('')
const selectedMonth = ref('')
const selectedYear = ref(null)
const granularity = ref('day')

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
    userOptions.value = list.map((u) => ({ id: u.id, label: toUserLabel(u) }))
  } catch {
    userOptions.value = []
  }
}

function resetSelectedPeriod() {
  const today = usageCalendarDate(usageTimezone.value)
  selectedDate.value = today
  selectedMonth.value = today.slice(0, 7)
  selectedYear.value = Number(today.slice(0, 4))
}

function selectGranularity(g) {
  granularity.value = g
  resetSelectedPeriod()
  fetchStats()
}

function lastDayOfMonth(ym) {
  const [y, m] = ym.split('-').map(Number)
  const d = new Date(Date.UTC(y, m, 0)).getUTCDate()
  return `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

const yearOptions = computed(() => {
  const current = Number(usageCalendarDate(usageTimezone.value).slice(0, 4))
  return Array.from({ length: 10 }, (_, i) => current - i)
})

const granularityOptions = computed(() => [
  { value: 'day', label: t('llm.stats.granularityDay') },
  { value: 'month', label: t('llm.stats.granularityMonth') },
  { value: 'year', label: t('llm.stats.granularityYear') }
])

const byModel = computed(() => {
  const list = statsData.value?.by_model
  return Array.isArray(list) ? list : []
})

const seriesItems = computed(() => {
  const s = statsData.value?.series
  return Array.isArray(s?.items) ? s.items : []
})

const expectedBuckets = computed(() => {
  const buckets = statsData.value?.expected_buckets
  if (Array.isArray(buckets) && buckets.length > 0) return buckets
  return seriesItems.value.map((i) => i.bucket).filter(Boolean)
})

const seriesByModel = computed(() => {
  const list = statsData.value?.series_by_model
  return Array.isArray(list) ? list : []
})

const tokenPeak = computed(() => statsData.value?.token_peak)
const peakDestination = computed(() => {
  const series = statsData.value?.series
  if (isPlatform.value || !tokenPeak.value?.bucket || !series?.timezone)
    return null
  return {
    name: 'LLMUsage',
    query: {
      bucket: tokenPeak.value.bucket,
      bucket_granularity: series.granularity,
      timezone: series.timezone,
      ...(selectedUserId.value ? { user_id: String(selectedUserId.value) } : {})
    }
  }
})
const peakRatio = computed(() =>
  new Intl.NumberFormat(locale.value, { maximumFractionDigits: 1 }).format(
    tokenPeak.value.ratio
  )
)
const peakUserShare = computed(() =>
  new Intl.NumberFormat(locale.value, { style: 'percent' }).format(
    tokenPeak.value.top_user.share
  )
)

const chartSubtitle = computed(() => {
  const g = statsData.value?.series?.granularity || granularity.value
  if (g === 'day') return t('llm.stats.chartByHour')
  if (g === 'month') return t('llm.stats.chartByDay')
  if (g === 'year') return t('llm.stats.chartByMonth')
  return ''
})

function formatBucketLabel(bucket) {
  const period = statsData.value?.series?.granularity || granularity.value
  return formatUsageBucket(bucket, period, locale.value)
}

const MODEL_CHART_COLORS = computed(() => [
  isDarkTheme.value ? '#7893ff' : '#6384f4',
  '#19b5a0',
  '#f2a33a',
  '#e8639f',
  '#3aa0f0',
  isDarkTheme.value ? '#98a0ad' : '#8d9099'
])

function buildSeriesByModelChartData(valueKey, options = {}) {
  const { useNullForMissing = false, fill = true, bars = false } = options
  const keys = expectedBuckets.value
  if (keys.length === 0) return null
  const labels = keys.map((b) => formatBucketLabel(b))
  const list = seriesByModel.value
  const byModel = new Map()
  for (const r of list) {
    const m = r.model || '-'
    if (!byModel.has(m)) byModel.set(m, new Map())
    const val = r[valueKey]
    byModel
      .get(m)
      .set(
        r.bucket,
        val !== undefined && val !== null ? val : useNullForMissing ? null : 0
      )
  }
  const datasets = []
  const palette = MODEL_CHART_COLORS.value
  let idx = 0
  byModel.forEach((bucketValues, model) => {
    const data = keys.map((b) => {
      const v = bucketValues.get(b)
      return v !== undefined ? v : useNullForMissing ? null : 0
    })
    if (data.every((value) => value === null)) return
    const color = palette[idx % palette.length]
    datasets.push({
      label: model,
      data,
      borderColor: color,
      backgroundColor: bars ? color : `${color}1a`,
      ...(bars ? { borderRadius: 2, maxBarThickness: 28 } : {}),
      tension: 0.3,
      fill,
      spanGaps: false
    })
    idx += 1
  })
  return datasets.length ? { labels, datasets } : null
}

const totalTokensChartData = computed(() => {
  if (!seriesItems.value.length) return null
  const [color] = MODEL_CHART_COLORS.value
  const peakIndex = seriesItems.value.findIndex(
    (item) => item.bucket === tokenPeak.value?.bucket
  )
  const peakColor = isDarkTheme.value ? '#fc8979' : '#b93c2d'
  return {
    labels: seriesItems.value.map((item) => formatBucketLabel(item.bucket)),
    datasets: [
      {
        label: t('llm.stats.totalTokens'),
        data: seriesItems.value.map((item) => item.total_tokens ?? 0),
        borderColor: color,
        backgroundColor: `${color}1a`,
        tension: 0.3,
        fill: true,
        pointRadius:
          peakIndex < 0
            ? 0
            : ({ dataIndex }) => (dataIndex === peakIndex ? 5 : 0),
        pointBackgroundColor: ({ dataIndex }) =>
          dataIndex === peakIndex ? peakColor : color,
        pointBorderColor: ({ dataIndex }) =>
          dataIndex === peakIndex ? peakColor : color
      }
    ]
  }
})

const seriesByModelTokensChartData = computed(() =>
  buildSeriesByModelChartData('total_tokens', { bars: true })
)
const modelCostTrend = computed(() =>
  buildModelCostTrend(
    seriesByModel.value,
    expectedBuckets.value,
    selectedCostCurrency.value
  )
)
const seriesByModelCostChartData = computed(() => {
  const { series } = modelCostTrend.value
  if (!series.length) return null
  const models = [...new Set(seriesByModel.value.map(({ model }) => model))]
  const palette = MODEL_CHART_COLORS.value
  return {
    labels: expectedBuckets.value.map(formatBucketLabel),
    datasets: series.map(({ model, values }) => {
      const color = palette[models.indexOf(model) % palette.length]
      return {
        label: model || '-',
        data: values,
        borderColor: color,
        backgroundColor: color,
        pointRadius: 2,
        spanGaps: false,
        fill: false
      }
    })
  }
})
const seriesByModelE2eChartData = computed(() =>
  buildSeriesByModelChartData('avg_e2e_latency_sec', {
    fill: false,
    useNullForMissing: true
  })
)
const seriesByModelTtftChartData = computed(() =>
  buildSeriesByModelChartData('avg_ttft_sec', {
    fill: false,
    useNullForMissing: true
  })
)
const seriesByModelOutputTpsChartData = computed(() =>
  buildSeriesByModelChartData('avg_output_tps', {
    fill: false,
    useNullForMissing: true
  })
)

const lineChartOptions = computed(() => ({
  responsive: true,
  maintainAspectRatio: false,
  elements: { line: { borderWidth: 2 } },
  interaction: { mode: 'index', intersect: false },
  plugins: {
    legend: { display: false },
    tooltip: { mode: 'index', intersect: false }
  },
  scales: {
    x: {
      border: { display: false },
      grid: { display: false, drawTicks: false },
      ticks: {
        maxRotation: 0,
        maxTicksLimit: 8,
        padding: 3,
        font: { size: 10 },
        color: isDarkTheme.value ? '#9c9fa9' : '#6b6e77'
      }
    },
    y: {
      beginAtZero: true,
      border: { display: false, dash: [3, 4] },
      grid: {
        drawTicks: false,
        color: isDarkTheme.value ? '#2e3036' : '#ececef'
      },
      ticks: {
        maxTicksLimit: 5,
        padding: 3,
        font: { size: 10 },
        color: isDarkTheme.value ? '#9c9fa9' : '#6b6e77'
      }
    }
  }
}))

const barChartOptions = computed(() => ({
  ...lineChartOptions.value,
  scales: {
    x: { ...lineChartOptions.value.scales.x, stacked: true },
    y: { ...lineChartOptions.value.scales.y, stacked: true }
  }
}))

const costChartOptions = computed(() => {
  const { currency } = modelCostTrend.value
  const { scales, plugins } = lineChartOptions.value
  const costLabel = (value) => formatCost(value, currency)
  return {
    ...lineChartOptions.value,
    scales: {
      ...scales,
      y: {
        ...scales.y,
        ticks: { ...scales.y.ticks, callback: costLabel }
      }
    },
    plugins: {
      ...plugins,
      tooltip: {
        ...plugins.tooltip,
        callbacks: {
          label: ({ dataset, parsed }) =>
            `${dataset.label}: ${costLabel(parsed.y)}`
        }
      }
    }
  }
})

const hiddenSeries = ref(new Set())

function toggleSeries(chart, model) {
  const key = JSON.stringify([chart, model])
  if (!hiddenSeries.value.delete(key)) hiddenSeries.value.add(key)
}

const performanceSummary = computed(() =>
  Array.isArray(statsData.value?.performance_by_model)
    ? statsData.value.performance_by_model
    : null
)
const performanceCharts = computed(() =>
  [
    ['model-e2e', 'chartByModelE2e', seriesByModelE2eChartData.value],
    ['model-ttft', 'chartByModelTtft', seriesByModelTtftChartData.value],
    [
      'model-output-tps',
      'chartByModelOutputTps',
      seriesByModelOutputTpsChartData.value
    ]
  ]
    .map(([key, title, data]) => ({
      key,
      title: t(`llm.stats.${title}`),
      subtitle: chartSubtitle.value,
      data
    }))
    .filter((chart) => chart.data)
)

const trendCharts = computed(() =>
  [
    {
      key: 'total-tokens',
      title: t('llm.stats.chartTitle'),
      subtitle: chartSubtitle.value,
      data: totalTokensChartData.value
    },
    {
      key: 'model-tokens',
      title: t('llm.stats.chartByModelTokens'),
      data: seriesByModelTokensChartData.value
    },
    {
      key: 'model-cost',
      title: t('llm.stats.chartByModelCost'),
      subtitle: [
        modelCostTrend.value.currencies.length === 1
          ? modelCostTrend.value.currency
          : '',
        costCoverageNote(statsData.value?.summary)
      ]
        .filter(Boolean)
        .join(' · '),
      data: seriesByModelCostChartData.value
    },
    ...(performanceSummary.value ? [{ key: 'performance-summary' }] : []),
    ...(!performanceSummary.value || showPerformanceTrends.value
      ? performanceCharts.value
      : [])
  ]
    .filter((chart) => chart.data || chart.key === 'performance-summary')
    .map((chart) =>
      chart.data
        ? {
            ...chart,
            data: {
              ...chart.data,
              datasets: chart.data.datasets.map((series) => ({
                ...series,
                hidden: hiddenSeries.value.has(
                  JSON.stringify([chart.key, series.label])
                )
              }))
            }
          }
        : chart
    )
)

async function fetchStats() {
  const requestId = ++statsRequestId
  loading.value = true
  error.value = ''
  try {
    const params = {
      granularity: granularity.value,
      timezone: usageTimezone.value
    }
    let start = ''
    let end = ''
    if (granularity.value === 'day') {
      start = selectedDate.value
      end = selectedDate.value
    } else if (granularity.value === 'month') {
      start = selectedMonth.value ? `${selectedMonth.value}-01` : ''
      end = selectedMonth.value ? lastDayOfMonth(selectedMonth.value) : ''
    } else if (granularity.value === 'year') {
      start = selectedYear.value ? `${selectedYear.value}-01-01` : ''
      end = selectedYear.value ? `${selectedYear.value}-12-31` : ''
    }
    if (start) params.start_date = start
    if (end) params.end_date = end
    if (!isPlatform.value && selectedUserId.value)
      params.user_id = selectedUserId.value
    if (start && end) {
      params.use_series = 1
      params.include_performance_summary = 1
    }
    const data = isPlatform.value
      ? await llmAdminApi.getPlatformTokenStats(params)
      : await llmAdminApi.getTokenStats(params)
    if (requestId !== statsRequestId) return
    statsData.value = data ?? null
  } catch {
    if (requestId !== statsRequestId) return
    statsData.value = null
    error.value = t('llm.stats.loadFailed')
  } finally {
    if (requestId === statsRequestId) loading.value = false
  }
}

onMounted(() => {
  resetSelectedPeriod()
  if (!isPlatform.value) fetchUserOptions()
  fetchStats()
})

watch(usageTimezone, fetchStats)
</script>

<style scoped>
.llm-stats-page {
  min-width: 0;
  padding: 0;
  container-type: inline-size;
}

.stats-peak-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  padding: 10px 14px;
  border: 1px solid #eac1bc;
  border-radius: 14px;
  background: #fdeceb;
  color: #a1382c;
  font-size: 12.5px;
  line-height: 1.55;
}

.stats-peak-banner--dark {
  background: rgba(242, 128, 111, 0.14);
  border-color: #6a3c37;
  color: #f7a396;
}

.stats-peak-banner > svg {
  flex: none;
}

.stats-peak-banner p {
  flex: 1;
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

.stats-peak-banner strong {
  font-weight: 600;
}

.stats-peak-link {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  min-height: 30px;
  min-width: 74px;
  padding-inline: 12px;
  border: 1px solid #dcdce1;
  border-radius: 999px;
  background: white;
  color: #43454c;
  font-size: 11.5px;
  font-weight: 600;
}

.stats-peak-banner--dark .stats-peak-link {
  background: #24252b;
  border-color: #4a4b53;
  color: #f5f5f6;
}

.stats-peak-link:hover {
  text-decoration: underline;
}

.stats-peak-link:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: 2px;
}

@media (max-width: 820px) {
  .stats-peak-link {
    min-height: 44px;
  }
}

.stats-toolbar {
  --stats-refresh-height: 30px;
  --stats-user-width: 126px;
  width: auto;
  flex-flow: row wrap;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  margin: 0 1px 12px;
  padding: 11px 15px;
  border-radius: 16px;
}

.stats-toolbar:lang(es) {
  --stats-user-width: 147px;
}

.stats-period {
  flex: none;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
}

.stats-granularity-btn {
  min-width: 48px;
  height: calc(var(--sl-dropdown-height) - 6px);
  padding-inline: 8px;
  border-radius: 6px;
}

.stats-date-filter {
  flex: 0 0 116px;
  min-width: 0;
}

.stats-date-filter:has(input[type='month']) {
  flex-basis: 160px;
}

.stats-user-select {
  flex: 0 1 var(--stats-user-width);
  min-width: 0;
}

.stats-user-select :deep(.sl-dropdown-trigger) {
  padding-inline-end: 28px;
}

.stats-toolbar :deep(.stats-date-input) {
  width: 100%;
}

.stats-filter-control,
.stats-toolbar :deep(.stats-date-input),
.stats-toolbar :deep(.stats-filter-control) {
  height: var(--sl-dropdown-height);
  max-width: 100%;
  font-size: 12px;
}

.stats-toolbar :deep(.base-date-input) {
  padding-right: 28px;
}

.stats-toolbar::before {
  order: 1;
  flex: 1 1 0;
  content: '';
}

.stats-toolbar :deep(.stats-refresh-btn) {
  order: 2;
  height: var(--stats-refresh-height);
  flex: none;
  gap: 6px;
  font-size: 11.5px;
}

.stats-heading {
  margin-bottom: 12px;
}

.stats-trend-grid {
  display: grid;
  --stats-plot-inset: 16px;
  --stats-legend-top: 8px;
  --stats-chart-height: clamp(164px, calc(31.25cqw + 82px), 334px);
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  margin-bottom: 12px;
}

@container (min-width: 800px) {
  .stats-trend-grid {
    --stats-chart-height: calc(15.625cqw + 80px);
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.stats-trend-card,
.stats-model-panel {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}

.stats-trend-card {
  display: flex;
  flex-direction: column;
}

.stats-trend-card:not(.stats-performance-card) {
  height: var(--stats-chart-height);
}

.stats-trend-card:has(.stats-chart-legend) {
  height: auto;
  min-height: var(--stats-chart-height);
}

.stats-performance-card {
  height: 194px;
}

@container (min-width: 800px) {
  .stats-performance-card {
    height: var(--stats-chart-height);
  }
}

@media (max-width: 820px) {
  .stats-performance-card {
    height: 186px;
  }
}

.stats-trend-card--wide {
  grid-column: 1 / -1;
}

.stats-trend-heading,
.stats-model-heading {
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 600;
}

.stats-trend-heading p {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  font-weight: 400;
}

.stats-trend-heading {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-inline: var(--stats-plot-inset);
}

.stats-trend-heading h2 {
  line-height: 1.3;
}

.stats-cost-currency {
  width: 78px;
  flex: none;
}

@media (max-width: 820px), (pointer: coarse) {
  .stats-trend-heading:has(.stats-cost-currency) {
    padding-block: 7px;
  }
}

.stats-chart-legend {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-content: flex-start;
  gap: 2px 10px;
  max-height: 30px;
  margin: var(--stats-legend-top) var(--stats-plot-inset) 0;
  overflow-x: hidden;
  overflow-y: auto;
}

.stats-chart-legend--cost {
  margin-top: 4px;
}

.stats-chart-legend button {
  display: inline-flex;
  max-width: 100%;
  min-height: 24px;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
  padding-block: 3px;
  color: var(--sl-text-secondary);
  font-size: 11.5px;
  line-height: 1;
  text-align: start;
}

.stats-legend-label {
  min-width: 0;
  overflow-wrap: anywhere;
}

.stats-chart-legend button:focus-visible {
  outline: 1px solid currentColor;
  outline-offset: -1px;
}

.stats-chart-legend button[aria-pressed='false'] {
  color: var(--sl-text-muted);
  text-decoration: line-through;
}

.stats-chart-legend .stats-legend-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 2px;
}

.stats-trend-chart {
  position: relative;
  min-width: 0;
  min-height: 0;
  flex: 1;
  margin: var(--stats-plot-inset);
  overflow: hidden;
}

.stats-chart-legend + .stats-trend-chart {
  min-height: 74px;
  margin-top: 0;
}

.stats-chart-legend + .stats-trend-chart :deep(canvas) {
  position: absolute;
  inset: 0;
}

.stats-chart-legend--cost + .stats-trend-chart {
  margin-block: 0 8px;
}

@media (max-width: 480px) {
  .stats-chart-legend {
    max-height: 50px;
  }
}

.stats-model-panel {
  overflow: hidden;
}

.stats-model-table {
  overflow-x: auto;
}

.stats-model-table:focus-visible {
  outline: 2px solid var(--sl-text-muted);
  outline-offset: -2px;
}

.stats-mobile-label {
  display: none;
}

.stats-model-name {
  font:
    500 12px/1.45 ui-monospace,
    SFMono-Regular,
    Menlo,
    monospace;
  overflow-wrap: anywhere;
}

.stats-cost-amount {
  display: inline-block;
  max-width: 100%;
}

@media (min-width: 821px) {
  .stats-heading {
    min-height: 27px;
  }

  .stats-model-table table {
    width: 100%;
    min-width: 740px;
    table-layout: fixed;
  }

  .stats-model-table th,
  .stats-model-table td {
    padding-inline: 12px;
    overflow-wrap: anywhere;
    white-space: normal;
  }

  .stats-model-table th:first-child {
    width: 32%;
  }

  .stats-model-table .stats-model-cost {
    width: 26%;
  }

  .stats-model-table td {
    height: 56px;
    padding-block: 8px;
  }

  .stats-cost-amount {
    white-space: nowrap;
  }
}

@media (max-width: 820px) {
  .stats-trend-grid {
    --stats-plot-inset: 12px;
    --stats-legend-top: 4px;
    --stats-chart-height: clamp(164px, calc(31.25cqw + 77px), 334px);
    grid-template-columns: minmax(0, 1fr);
  }

  .stats-chart-legend + .stats-trend-chart {
    min-height: max(74px, calc(var(--stats-chart-height) - 94px));
  }

  .stats-model-table table,
  .stats-model-table tbody {
    display: block;
  }

  .stats-model-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  .stats-model-table tr {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 5px 12px;
    padding: 11px 14px;
  }

  .stats-model-table td {
    min-width: 0;
    padding: 0;
    white-space: normal;
    overflow-wrap: anywhere;
  }

  .stats-model-table :is(.stats-model-name, .stats-model-cost) {
    grid-column: 1 / -1;
  }

  .stats-model-table .stats-model-cost {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 8px;
  }

  .stats-model-cost .stats-mobile-label {
    margin-inline-end: 0;
  }

  .stats-model-pricing {
    min-width: 0;
  }

  .stats-mobile-label {
    display: inline;
    margin-inline-end: 5px;
    color: var(--sl-text-muted);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
  }
}

.stats-summary-grid,
.stats-token-grid {
  display: grid;
  gap: 12px;
  margin-bottom: 12px;
}

.stats-summary-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.stats-token-grid {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.stats-summary-card,
.stats-token-card {
  min-width: 0;
  padding: 18px 20px;
  border: 1px solid var(--sl-border-default);
  border-radius: 18px;
  background: var(--sl-bg-surface);
}

.stats-card-label {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
}

.stats-summary-value,
.stats-token-value {
  margin-top: 8px;
  overflow-wrap: anywhere;
  color: var(--sl-text-primary);
  font-size: clamp(18px, 3.8cqw, 26px);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.03em;
  line-height: 1;
}

.stats-cost-note {
  margin-top: 8px;
  color: var(--sl-text-muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.3;
}

@media (max-width: 820px) {
  .stats-summary-grid,
  .stats-token-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .stats-summary-card,
  .stats-token-card {
    padding: 12px;
  }

  .stats-summary-value,
  .stats-token-value {
    font-size: 21px;
  }
}

.stats-empty-state {
  min-height: 272px;
  padding: 56px 24px;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
  text-align: center;
}

.stats-empty-icon {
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

.stats-empty-title {
  margin-top: 12px;
  color: var(--sl-text-primary);
  font-size: 14px;
  font-weight: 600;
}

.stats-empty-description {
  margin-top: 12px;
  color: var(--sl-text-muted);
  font-size: 13px;
}

@media (max-width: 820px), (pointer: coarse) {
  .stats-toolbar {
    --stats-refresh-height: var(--sl-dropdown-height);
    row-gap: 6px;
    padding: 5px 11px;
  }

  .stats-period {
    padding-block: 0;
  }

  .stats-granularity-btn {
    height: var(--sl-dropdown-height);
    padding-inline: 7px;
  }
}

@media (max-width: 520px) {
  .stats-toolbar:has(input[type='date']) {
    row-gap: 4px;
    padding-block: 3px;
  }
}

@media (max-width: 340px) {
  .stats-toolbar {
    column-gap: 6px;
    padding-inline: 9px;
  }

  .stats-toolbar:not(:has(input[type='date'])) .stats-period {
    gap: 0;
    padding-inline: 0;
  }

  .stats-toolbar:not(:has(input[type='date'])) .stats-granularity-btn {
    min-width: 44px;
    padding-inline: 3px;
  }
}

@media (max-width: 335px) {
  .stats-toolbar:has(input[type='date']) {
    display: grid;
    grid-template-columns: minmax(0, 116px) var(--stats-user-width);
    gap: 3px 6px;
    padding: 2px 11px;
  }

  .stats-toolbar:has(input[type='date'])::before {
    display: none;
  }

  .stats-toolbar:has(input[type='date']) .stats-period,
  .stats-toolbar:has(input[type='date']) .stats-refresh-btn {
    grid-column: 1 / -1;
    justify-self: start;
  }

  .stats-toolbar :deep(.base-date-input) {
    padding-right: 24px;
  }
}
</style>

<style>
:root[data-theme='dark'] .llm-stats-page :is(.bg-white, .bg-gray-50) {
  background-color: var(--sl-bg-surface);
}

:root[data-theme='dark'] .llm-stats-page .bg-gray-100 {
  background-color: var(--sl-bg-raised);
}

:root[data-theme='dark'] .llm-stats-page .stats-granularity-btn.bg-white {
  background-color: var(--sl-bg-canvas);
}

:root[data-theme='dark']
  .llm-stats-page
  :is(.text-gray-900, .text-gray-800, .text-gray-700) {
  color: var(--sl-text-primary);
}

:root[data-theme='dark']
  .llm-stats-page
  :is(.text-gray-600, .text-gray-500, .text-gray-400) {
  color: var(--sl-text-muted);
}

:root[data-theme='dark']
  .llm-stats-page
  :is(.divide-gray-100, .divide-gray-200)
  > :not([hidden])
  ~ :not([hidden]) {
  border-color: var(--sl-border-default);
}

:root[data-theme='dark'] .llm-stats-page .hover\:bg-gray-50:hover {
  background-color: var(--sl-bg-hover);
}

:root[data-theme='dark']
  .llm-stats-page
  :is(
    .bg-indigo-100,
    .bg-green-100,
    .bg-amber-100,
    .bg-purple-100,
    .bg-orange-100
  ) {
  background-color: var(--sl-bg-raised);
}
</style>
