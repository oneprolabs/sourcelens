<template>
  <AdminLayout>
    <div class="admin-stats-page llm-stats-page">
      <div class="stats-heading">
        <h1 class="admin-page-title">
          {{ t('llm.stats.title') }}
        </h1>
        <p class="admin-page-subtitle">
          {{ t('llm.stats.subtitle') }}
        </p>
      </div>

      <section class="admin-filter-toolbar stats-toolbar" aria-label="Filters">
        <div
          class="flex w-full flex-none flex-wrap items-end gap-2 sm:w-auto sm:min-w-0 sm:flex-1"
        >
          <div class="flex flex-col gap-1.5">
            <div class="flex rounded-lg bg-gray-100 p-1">
              <button
                v-for="opt in granularityOptions"
                :key="opt.value"
                type="button"
                :aria-pressed="granularity === opt.value"
                :class="[
                  'stats-granularity-btn px-3 py-1.5 text-xs font-semibold rounded-md transition-colors',
                  granularity === opt.value
                    ? 'bg-white text-primary-600 shadow-sm'
                    : 'text-gray-500 hover:text-gray-700'
                ]"
                @click="selectGranularity(opt.value)"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>
          <div class="flex flex-col gap-1.5">
            <template v-if="granularity === 'day'">
              <BaseDateInput
                v-model="selectedDate"
                :aria-label="t('llm.stats.selectDay')"
                :mobile-touch="false"
                input-class="stats-filter-control !h-11 w-40 rounded-lg border-gray-200 focus:ring-2 focus:ring-primary-600 focus:border-primary-600"
                @change="fetchStats"
              />
            </template>
            <template v-else-if="granularity === 'month'">
              <input
                v-model="selectedMonth"
                type="month"
                :aria-label="t('llm.stats.selectYearMonth')"
                :lang="toDocumentLang(locale)"
                class="stats-filter-control rounded-lg border border-gray-200 px-3 py-2 text-sm w-40 focus:outline-none focus:ring-2 focus:ring-primary-600 focus:border-primary-600 hover:border-gray-300 transition-colors"
                @change="fetchStats"
              />
            </template>
            <template v-else-if="granularity === 'year'">
              <BaseSelect
                v-model.number="selectedYear"
                :aria-label="t('llm.stats.selectYear')"
                class="stats-filter-control w-24"
                :full-width="false"
                mobile-touch
                size="sm"
                @change="fetchStats"
              >
                <option v-for="y in yearOptions" :key="y" :value="y">
                  {{ y }}
                </option>
              </BaseSelect>
            </template>
          </div>
          <div class="stats-user-filter flex flex-col gap-1.5">
            <BaseSelect
              v-model="selectedUserId"
              :aria-label="t('llm.stats.filterByUser')"
              class="stats-filter-control stats-user-select min-w-[140px]"
              :full-width="false"
              mobile-touch
              @change="fetchStats"
            >
              <option value="">{{ t('llm.stats.allUsers') }}</option>
              <option v-for="u in userOptions" :key="u.id" :value="u.id">
                {{ u.label }}
              </option>
            </BaseSelect>
          </div>
        </div>
        <div class="flex w-full shrink-0 items-end sm:w-auto">
          <BaseButton
            variant="outline"
            size="sm"
            class="stats-refresh-btn flex items-center gap-2 px-4 py-2 bg-gray-50 text-gray-600 hover:bg-gray-100 border border-gray-200 rounded-lg text-sm font-medium"
            @click="fetchStats"
          >
            <svg
              class="w-4 h-4"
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
            {{ t('llm.stats.refreshData') }}
          </BaseButton>
        </div>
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
          <p class="stats-empty-description">
            {{ t('llm.stats.emptyDescription') }}
          </p>
          <BaseButton
            class="mt-4"
            size="sm"
            @click="router.push(modelConfigPath)"
          >
            {{ t('llm.stats.emptyAction') }}
          </BaseButton>
        </div>

        <template v-else>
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
            <section
              v-for="chart in trendCharts"
              :key="chart.key"
              class="stats-trend-card"
              :class="{ 'stats-trend-card--wide': trendCharts.length === 1 }"
            >
              <div class="stats-trend-heading">
                <h2>{{ chart.title }}</h2>
                <p v-if="chart.subtitle">{{ chart.subtitle }}</p>
              </div>
              <div
                v-if="chart.key !== 'total-tokens'"
                class="stats-chart-legend"
              >
                <button
                  v-for="series in chart.data.datasets"
                  :key="series.label"
                  type="button"
                  :aria-pressed="!series.hidden"
                  @click="toggleSeries(chart.key, series.label)"
                >
                  <span
                    :style="{ backgroundColor: series.borderColor }"
                    aria-hidden="true"
                  />
                  {{ series.label }}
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
                  :options="lineChartOptions"
                  :aria-label="chart.title"
                />
              </div>
            </section>
          </div>

          <section v-if="byModel.length" class="stats-model-panel">
            <h2 class="stats-model-heading">
              {{ t('llm.stats.byModel') }}
            </h2>
            <div class="stats-model-table">
              <table class="min-w-full divide-y divide-gray-200">
                <thead class="bg-gray-50">
                  <tr>
                    <th
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.model') }}
                    </th>
                    <th
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.totalTokens') }}
                    </th>
                    <th
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.totalCostUsd') }}
                    </th>
                    <th
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.promptTokens') }}
                    </th>
                    <th
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.completionTokens') }}
                    </th>
                    <th
                      class="px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider"
                    >
                      {{ t('llm.stats.totalCalls') }}
                    </th>
                  </tr>
                </thead>
                <tbody class="bg-white divide-y divide-gray-100">
                  <tr
                    v-for="row in byModel"
                    :key="row.model || row.name"
                    class="hover:bg-gray-50 transition-colors duration-150"
                  >
                    <td
                      class="stats-model-name px-4 py-3 whitespace-nowrap text-sm font-medium text-gray-900"
                    >
                      {{ row.model ?? row.name ?? '-' }}
                    </td>
                    <td
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.totalTokens')
                      }}</span>
                      {{ formatNum(row.total_tokens) }}
                    </td>
                    <td
                      class="px-4 py-3 whitespace-nowrap text-sm text-amber-600 font-medium"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.totalCostUsd')
                      }}</span>
                      <div>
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
                    <td
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.promptTokens')
                      }}</span>
                      {{ formatNum(row.total_prompt_tokens) }}
                    </td>
                    <td
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.completionTokens')
                      }}</span>
                      {{ formatNum(row.total_completion_tokens) }}
                    </td>
                    <td
                      class="px-4 py-3 whitespace-nowrap text-sm text-gray-500"
                    >
                      <span class="stats-mobile-label" aria-hidden="true">{{
                        t('llm.stats.totalCalls')
                      }}</span>
                      {{ formatNum(row.total_calls ?? row.count) }}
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
import { resolveCostPresentation } from '@/admin/utils/llmCostPresentation'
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
const modelConfigPath = computed(() =>
  route.meta.platformOnly
    ? '/management/platform/llm/config'
    : '/management/llm/config'
)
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
const summaryCostPresentation = computed(() =>
  resolveCostPresentation(statsData.value?.summary)
)
const loading = ref(false)
const error = ref('')
let statsRequestId = 0
const isDarkTheme = computed(() => preferencesStore.resolvedTheme === 'dark')
const userOptions = ref([])
const selectedUserId = ref('')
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
        pointRadius: 0
      }
    ]
  }
})

const seriesByModelTokensChartData = computed(() =>
  buildSeriesByModelChartData('total_tokens', { bars: true })
)
const seriesByModelCostChartData = computed(() =>
  summaryCostPresentation.value.status === 'priced' &&
  statsData.value?.summary?.total_cost_currency !== 'MIXED'
    ? buildSeriesByModelChartData('total_cost')
    : null
)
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
  interaction: { mode: 'index', intersect: false },
  plugins: {
    legend: { display: false },
    tooltip: { mode: 'index', intersect: false }
  },
  scales: {
    x: {
      grid: { display: false },
      ticks: {
        maxRotation: 0,
        maxTicksLimit: 8,
        font: { size: 10 },
        color: isDarkTheme.value ? '#9c9fa9' : '#6b6e77'
      }
    },
    y: {
      beginAtZero: true,
      grid: {
        color: isDarkTheme.value
          ? 'rgba(198, 200, 207, 0.14)'
          : 'rgba(0,0,0,0.06)'
      },
      ticks: {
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

const hiddenSeries = ref(new Set())

function toggleSeries(chart, model) {
  const key = JSON.stringify([chart, model])
  if (!hiddenSeries.value.delete(key)) hiddenSeries.value.add(key)
}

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
      subtitle: statsData.value?.summary?.total_cost_currency,
      data: seriesByModelCostChartData.value
    },
    ...[
      ['model-e2e', 'chartByModelE2e', seriesByModelE2eChartData.value],
      ['model-ttft', 'chartByModelTtft', seriesByModelTtftChartData.value],
      [
        'model-output-tps',
        'chartByModelOutputTps',
        seriesByModelOutputTpsChartData.value
      ]
    ].map(([key, title, data]) => ({
      key,
      title: t(`llm.stats.${title}`),
      subtitle: chartSubtitle.value,
      data
    }))
  ]
    .filter((chart) => chart.data)
    .map((chart) => ({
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
    }))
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
    if (selectedUserId.value) params.user_id = selectedUserId.value
    if (start && end) params.use_series = 1
    const data = await llmAdminApi.getTokenStats(params)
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
  fetchUserOptions()
  fetchStats()
})

watch(usageTimezone, fetchStats)
</script>

<style scoped>
.stats-heading {
  margin-bottom: 12px;
}

.stats-trend-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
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
  height: 250px;
  flex-direction: column;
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
  margin-top: 1px;
  color: var(--sl-text-muted);
  font-size: 11.5px;
  font-weight: 400;
}

.stats-chart-legend {
  display: flex;
  gap: 10px;
  margin: 0 16px;
  overflow-x: auto;
  scrollbar-width: thin;
}

.stats-chart-legend button {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
  padding: 4px 2px;
  color: var(--sl-text-secondary);
  font-size: 11px;
}

.stats-chart-legend button:focus-visible {
  outline: 1px solid currentColor;
  outline-offset: -1px;
}

.stats-chart-legend button[aria-pressed='false'] {
  color: var(--sl-text-muted);
  text-decoration: line-through;
}

.stats-chart-legend button span {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.stats-trend-chart {
  position: relative;
  min-height: 0;
  flex: 1;
  margin: 8px 16px 12px;
}

.stats-model-panel {
  overflow: hidden;
}

.stats-model-table {
  overflow-x: auto;
}

.stats-mobile-label {
  display: none;
}

@media (min-width: 821px) {
  .llm-stats-page {
    margin-inline: -12px;
  }

  .stats-model-table table {
    width: 100%;
    min-width: 720px;
    table-layout: auto;
  }

  .stats-model-table th,
  .stats-model-table td {
    overflow-wrap: anywhere;
    white-space: normal;
  }

  .stats-model-table th:first-child {
    width: 25%;
  }

  .stats-model-table th:nth-child(3) {
    width: 20%;
  }

  .stats-cost-amount {
    display: inline-block;
    white-space: nowrap;
  }
}

@media (max-width: 820px) {
  .stats-trend-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .stats-trend-card {
    height: 188px;
  }

  .stats-model-table table,
  .stats-model-table tbody,
  .stats-model-table tr {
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
    padding: 12px 14px;
  }

  .stats-model-table td {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding: 3px 0;
    white-space: normal;
    overflow-wrap: anywhere;
  }

  .stats-model-table .stats-model-name {
    padding-bottom: 6px;
  }

  .stats-mobile-label {
    display: block;
    width: 76px;
    flex: none;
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
  font-size: 26px;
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

@media (min-width: 1025px) and (hover: hover) and (pointer: fine) {
  .stats-toolbar {
    padding: 12px 16px;
  }

  .stats-toolbar :deep(.stats-filter-control),
  .stats-toolbar :deep(.stats-user-select button) {
    height: 34px !important;
    min-height: 34px;
  }

  .stats-toolbar :deep(.stats-refresh-btn) {
    height: 30px;
  }
}

@media (min-width: 768px) {
  .stats-heading {
    display: flex;
    align-items: baseline;
    gap: 14px;
  }

  .stats-heading p {
    margin-top: 0;
  }
}

@media (max-width: 1024px), (hover: none), (pointer: coarse) {
  .stats-user-filter,
  .stats-user-select {
    width: 100%;
    min-width: 0;
    max-width: 100%;
  }

  :deep(.stats-user-select button) {
    height: 44px !important;
    min-height: 44px !important;
  }

  .stats-filter-control,
  :deep(.stats-filter-control),
  .stats-granularity-btn,
  :deep(.stats-refresh-btn) {
    min-height: 44px;
  }

  .stats-granularity-btn {
    min-width: 44px;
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
