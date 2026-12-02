<template>
  <AdminLayout>
    <div class="admin-stats-page task-stats-page">
      <header class="admin-page-heading mb-4">
        <div class="admin-heading-copy">
          <h1>{{ t('taskManagement.stats.title') }}</h1>
          <p>{{ t('taskManagement.stats.subtitle') }}</p>
        </div>
      </header>
      <section
        class="admin-filter-toolbar task-stats-toolbar"
        :aria-label="t('common.filter')"
      >
        <div class="task-stats-filters">
          <BaseSelect
            v-model="userScope"
            :aria-label="t('notificationManagement.stats.userScope')"
            class="task-user-scope"
            :menu-min-width="224"
            size="sm"
            @change="fetchStats"
          >
            <option value="">
              {{ t('notificationManagement.stats.allUsers') }}
            </option>
            <option
              v-if="
                userScope &&
                !userOptions.some((user) => String(user.id) === userScope)
              "
              :value="userScope"
            >
              {{ userScope }}
            </option>
            <option v-for="u in userOptions" :key="u.id" :value="String(u.id)">
              {{ u.label }}
            </option>
            <template #option="{ option }">
              <span class="task-stats-filter-option">{{ option.label }}</span>
            </template>
          </BaseSelect>
          <div
            class="task-granularity flex rounded-lg bg-gray-100"
            role="group"
            :aria-label="t('taskManagement.stats.granularity')"
          >
            <button
              v-for="opt in granularityOptions"
              :key="opt.value"
              type="button"
              :aria-pressed="granularity === opt.value"
              :class="[
                'text-xs font-semibold rounded-md',
                granularity === opt.value
                  ? 'bg-white text-primary-600 shadow-sm'
                  : 'text-gray-500'
              ]"
              @click="selectGranularity(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>
          <div class="task-stats-period">
            <BaseDateInput
              v-if="granularity === 'day'"
              v-model="selectedDay"
              :aria-label="t('taskManagement.stats.selectDay')"
              @change="onDayChange"
            />
            <div v-else-if="granularity === 'month'" class="task-stats-month">
              <BaseSelect
                v-model="selectedYear"
                :aria-label="t('taskManagement.stats.selectYear')"
                size="sm"
                @change="onMonthYearChange"
              >
                <option v-for="y in yearOptions" :key="y" :value="y">
                  {{ y }}
                </option>
              </BaseSelect>
              <BaseSelect
                v-model="selectedMonth"
                :aria-label="t('taskManagement.stats.selectYearMonth')"
                size="sm"
                @change="onMonthYearChange"
              >
                <option v-for="m in 12" :key="m" :value="m">
                  {{ String(m).padStart(2, '0') }}
                </option>
              </BaseSelect>
            </div>
            <BaseSelect
              v-else
              v-model="selectedYear"
              :aria-label="t('taskManagement.stats.selectYear')"
              size="sm"
              @change="onYearChange"
            >
              <option v-for="y in yearOptions" :key="y" :value="y">
                {{ y }}
              </option>
            </BaseSelect>
          </div>
        </div>
        <BaseButton
          ref="refreshButtonRef"
          class="task-stats-refresh"
          :title="t('notificationManagement.stats.refreshData')"
          variant="outline"
          size="sm"
          :loading="loading"
          @click="refreshStats"
        >
          <RefreshCw v-if="!loading" :size="13" aria-hidden="true" />
          <span class="task-stats-refresh-label">{{
            t('notificationManagement.stats.refreshData')
          }}</span>
        </BaseButton>
      </section>
      <div
        v-if="loading && !loadFailed"
        class="task-stats-loading"
        role="status"
      >
        <span class="sr-only">{{ t('common.loading') }}</span>
        <div class="task-loading-cards" aria-hidden="true">
          <div v-for="index in 4" :key="index" class="task-loading-card">
            <div class="task-skeleton task-skeleton-label" />
            <div class="task-skeleton task-skeleton-value" />
            <div class="task-skeleton task-skeleton-caption" />
          </div>
        </div>
        <div class="task-loading-chart" aria-hidden="true">
          <div class="task-skeleton task-skeleton-chart-label" />
          <div class="task-skeleton task-skeleton-chart" />
        </div>
      </div>
      <div v-else-if="loadFailed" ref="errorRef" class="task-stats-load-error">
        <ListResultState
          error
          :loading="loading"
          :error-message="t('management.platformOverviewRetryHint')"
          @retry="retryStats"
        />
      </div>
      <div
        v-else-if="!hasStatsData"
        class="stats-empty-state"
        data-testid="task-stats-empty"
        role="status"
      >
        <div class="stats-empty-icon" aria-hidden="true">
          <ListTodo :size="20" />
        </div>
        <h2 class="stats-empty-title">
          {{ t('taskManagement.stats.emptyTitle') }}
        </h2>
        <p class="stats-empty-description">
          {{ t('taskManagement.stats.emptyDescription') }}
        </p>
        <BaseButton class="mt-4" size="sm" @click="goToTaskList">{{
          t('taskManagement.stats.emptyAction')
        }}</BaseButton>
      </div>
      <template v-else-if="hasStatsData">
        <section class="task-metrics">
          <div
            v-for="card in metricCards"
            :key="card.key"
            class="task-metric rounded-2xl border border-gray-200 bg-white"
          >
            <span class="text-xs text-gray-500">{{ card.label }}</span>
            <strong class="mt-2 block text-2xl text-gray-900">{{
              formatNum(stats[card.key])
            }}</strong>
            <small
              v-if="card.key === 'failure' && failureRate !== null"
              class="task-failure-rate"
              :style="{ color: statusColors.failure }"
            >
              <span class="sr-only"
                >{{ t('notificationManagement.stats.failureRate') }}:
              </span>
              {{ formatPercent(failureRate) }}
            </small>
          </div>
        </section>
        <section class="task-chart-grid">
          <article class="stats-chart-card">
            <header>
              <h2>{{ t('taskManagement.stats.seriesTitle') }}</h2>
              <p>{{ t('taskManagement.stats.seriesSubtitle') }}</p>
            </header>
            <template v-if="seriesChartData">
              <div class="task-chart-legend">
                <span
                  v-for="dataset in seriesChartData.datasets"
                  :key="dataset.label"
                >
                  <i :style="{ background: dataset.backgroundColor }" />{{
                    dataset.label
                  }}
                </span>
              </div>
              <div class="task-series-canvas">
                <Bar
                  :data="seriesChartData"
                  :options="seriesChartOptions"
                  :aria-label="t('taskManagement.stats.seriesTitle')"
                />
              </div>
            </template>
            <p v-else class="stats-chart-empty">
              {{ t('taskManagement.stats.noData') }}
            </p>
          </article>
          <article class="stats-chart-card">
            <header>
              <h2>{{ t('taskManagement.stats.chartStatusDistribution') }}</h2>
            </header>
            <div v-if="statusChartData" class="task-distribution">
              <div class="task-distribution-ring">
                <Doughnut
                  ref="statusChart"
                  :data="statusChartData"
                  :options="statusChartOptions"
                  :aria-label="
                    t('taskManagement.stats.chartStatusDistribution')
                  "
                />
                <div class="task-distribution-total">
                  <strong :title="formatNum(stats.total)">{{
                    formatNum(stats.total)
                  }}</strong>
                  <small>{{ t('taskManagement.stats.total') }}</small>
                </div>
              </div>
              <div class="task-distribution-legend">
                <button
                  v-for="(item, index) in statusItems"
                  :key="item.key"
                  type="button"
                  :aria-pressed="!hiddenStatuses.includes(index)"
                  @click="toggleStatus(index)"
                >
                  <i
                    :style="{ backgroundColor: item.color }"
                    aria-hidden="true"
                  />
                  <span>{{ item.label }}</span>
                  <span class="task-chart-count">{{
                    formatNum(item.count)
                  }}</span>
                </button>
              </div>
            </div>
            <p v-else class="stats-chart-empty">
              {{ t('taskManagement.stats.noData') }}
            </p>
          </article>
          <article class="stats-chart-card">
            <header>
              <h2>{{ t('taskManagement.stats.chartByModule') }}</h2>
              <p>{{ t('taskManagement.stats.chartByModuleSubtitle') }}</p>
            </header>
            <div class="task-chart-ranks">
              <div v-for="key in byModuleKeys" :key="key">
                <div class="task-chart-rank-label">
                  <span class="truncate" :title="key">{{ key || '—' }}</span>
                  <span class="task-chart-count">{{
                    formatNum(stats.by_module[key]?.total)
                  }}</span>
                </div>
                <div class="stats-bar">
                  <i
                    :style="{
                      width: `${barPercent(stats.by_module[key]?.total, moduleMax)}%`
                    }"
                  />
                </div>
              </div>
              <p v-if="!byModuleKeys.length" class="stats-chart-empty">
                {{ t('taskManagement.stats.noData') }}
              </p>
            </div>
          </article>
          <article class="stats-chart-card">
            <header>
              <h2>{{ t('taskManagement.stats.chartByTaskName') }}</h2>
              <p>{{ t('taskManagement.stats.chartByTaskNameSubtitle') }}</p>
            </header>
            <div class="task-chart-ranks">
              <div v-for="key in topTaskKeys" :key="key">
                <div class="task-chart-rank-label">
                  <span class="truncate" :title="key">{{ key || '—' }}</span>
                  <span class="task-chart-count">{{
                    formatNum(stats.by_task_name[key]?.total)
                  }}</span>
                </div>
                <div class="stats-bar">
                  <i
                    :style="{
                      width: `${barPercent(stats.by_task_name[key]?.total, taskMax)}%`
                    }"
                  />
                </div>
              </div>
              <p v-if="!topTaskKeys.length" class="stats-chart-empty">
                {{ t('taskManagement.stats.noData') }}
              </p>
            </div>
          </article>
        </section>
        <section v-if="byModuleKeys.length" class="stats-table-card">
          <h2>{{ t('taskManagement.stats.byModule') }}</h2>
          <div class="overflow-x-auto">
            <table>
              <thead>
                <tr>
                  <th>{{ t('taskManagement.stats.moduleColumn') }}</th>
                  <th>{{ t('taskManagement.stats.total') }}</th>
                  <th>{{ t('taskManagement.stats.pending') }}</th>
                  <th>{{ t('taskManagement.stats.started') }}</th>
                  <th>{{ t('taskManagement.stats.success') }}</th>
                  <th>{{ t('taskManagement.stats.failure') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="key in byModuleKeys" :key="key">
                  <td>{{ key || '-' }}</td>
                  <td>{{ formatNum(stats.by_module[key]?.total) }}</td>
                  <td>{{ formatNum(stats.by_module[key]?.pending) }}</td>
                  <td>{{ formatNum(stats.by_module[key]?.started) }}</td>
                  <td>{{ formatNum(stats.by_module[key]?.success) }}</td>
                  <td>{{ formatNum(stats.by_module[key]?.failure) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <section v-if="byTaskNameKeys.length" class="stats-table-card">
          <h2>{{ t('taskManagement.stats.byTaskName') }}</h2>
          <div class="overflow-x-auto">
            <table>
              <thead>
                <tr>
                  <th>{{ t('taskManagement.stats.taskColumn') }}</th>
                  <th>{{ t('taskManagement.stats.total') }}</th>
                  <th>{{ t('taskManagement.stats.pending') }}</th>
                  <th>{{ t('taskManagement.stats.started') }}</th>
                  <th>{{ t('taskManagement.stats.success') }}</th>
                  <th>{{ t('taskManagement.stats.failure') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="key in byTaskNameKeys" :key="key">
                  <td>{{ key || '-' }}</td>
                  <td>{{ formatNum(stats.by_task_name[key]?.total) }}</td>
                  <td>{{ formatNum(stats.by_task_name[key]?.pending) }}</td>
                  <td>{{ formatNum(stats.by_task_name[key]?.started) }}</td>
                  <td>{{ formatNum(stats.by_task_name[key]?.success) }}</td>
                  <td>{{ formatNum(stats.by_task_name[key]?.failure) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>
  </AdminLayout>
</template>
<script setup>
import { ref, computed, nextTick, watch, onMounted, onBeforeUnmount } from 'vue'
import { ListTodo, RefreshCw } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useToast } from '@/composables/useToast'
import { usePreferencesStore } from '@/store/preferences'
import {
  hasStatisticsData,
  parseStatisticsCount
} from '@/admin/utils/statisticsState'
import { extractResponseData } from '@/utils/api'
import { taskManagementApi } from '@/admin/api'
import { Doughnut, Bar } from 'vue-chartjs'
import { calendarDateInTimeZone } from '@/utils/timezone'
import {
  Chart as ChartJS,
  ArcElement,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
} from 'chart.js'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDateInput from '@/components/ui/BaseDateInput.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'

ChartJS.register(
  ArcElement,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
)

const { t, n, locale } = useI18n()
const router = useRouter()
const { showError } = useToast()
const preferencesStore = usePreferencesStore()
const isDarkTheme = computed(() => preferencesStore.resolvedTheme === 'dark')
const statusChart = ref(null)
const hiddenStatuses = ref([])
const statusColors = computed(() => ({
  success: '#19b5a0',
  failure: isDarkTheme.value ? '#f2806f' : '#d4503f',
  retry: '#f2a33a',
  revoked: isDarkTheme.value ? '#7c7f89' : '#8d9099',
  pending: '#a68af9',
  started: '#6384f4'
}))

function formatNum(value) {
  const count = parseStatisticsCount(value)
  return count === null ? '—' : n(count)
}

const percentFormatter = computed(
  () =>
    new Intl.NumberFormat(locale.value, {
      style: 'percent',
      maximumFractionDigits: 1
    })
)
const formatPercent = (value) => percentFormatter.value.format(value)

const loading = ref(false)
const loadFailed = ref(false)
const errorRef = ref(null)
const refreshButtonRef = ref(null)
let requestId = 0
const stats = ref(null)
const hasStatsData = computed(() => hasStatisticsData(stats.value?.total))
const granularity = ref('day')
const userScope = ref('')
const userOptions = ref([])
let optionsRequestId = 0
const startDate = ref('')
const endDate = ref('')
const selectedDay = ref('')
const selectedYear = ref(new Date().getFullYear())
const selectedMonth = ref(new Date().getMonth() + 1)

const yearOptions = computed(() => {
  const currentYear = Number(todayInPreferenceTimezone().slice(0, 4))
  const arr = []
  for (
    let y = Math.max(currentYear, selectedYear.value);
    y >= currentYear - 10;
    y--
  )
    arr.push(y)
  return arr
})

const granularityOptions = computed(() => [
  { value: 'day', label: t('taskManagement.stats.granularityDay') },
  { value: 'month', label: t('taskManagement.stats.granularityMonth') },
  { value: 'year', label: t('taskManagement.stats.granularityYear') }
])

function formatDate(date) {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

function todayInPreferenceTimezone() {
  return calendarDateInTimeZone(
    new Date(),
    preferencesStore.currentTimezone || 'UTC'
  )
}

function setDefaultDates() {
  const today = todayInPreferenceTimezone()
  const [year, month] = today.split('-').map(Number)
  const g = granularity.value
  if (g === 'day') {
    selectedDay.value = today
    startDate.value = selectedDay.value
    endDate.value = selectedDay.value
  } else if (g === 'month') {
    selectedYear.value = year
    selectedMonth.value = month
    startDate.value = `${selectedYear.value}-${String(selectedMonth.value).padStart(2, '0')}-01`
    const last = new Date(selectedYear.value, selectedMonth.value, 0)
    endDate.value = formatDate(last)
  } else {
    selectedYear.value = year
    startDate.value = `${selectedYear.value}-01-01`
    endDate.value = `${selectedYear.value}-12-31`
  }
}

function onDayChange() {
  if (!selectedDay.value) return
  startDate.value = selectedDay.value
  endDate.value = selectedDay.value
  fetchStats()
}

function onMonthYearChange() {
  const y = selectedYear.value
  const m = selectedMonth.value
  if (!y || !m) return
  startDate.value = `${y}-${String(m).padStart(2, '0')}-01`
  const last = new Date(y, m, 0)
  endDate.value = formatDate(last)
  fetchStats()
}

function onYearChange() {
  const y = selectedYear.value
  if (!y) return
  startDate.value = `${y}-01-01`
  endDate.value = `${y}-12-31`
  fetchStats()
}

function selectGranularity(g) {
  granularity.value = g
  setDefaultDates()
  fetchStats()
}

const metricCards = computed(() =>
  ['total', 'pending', 'started', 'success', 'failure', 'retry'].map((key) => ({
    key,
    label: t(`taskManagement.stats.${key}`)
  }))
)

const failureRate = computed(() => {
  const total = parseStatisticsCount(stats.value?.total)
  const failed = parseStatisticsCount(stats.value?.failure)
  return total && failed !== null && failed <= total ? failed / total : null
})

const seriesItems = computed(() => {
  const list = stats.value?.series
  return Array.isArray(list)
    ? list.filter((item) => item && typeof item === 'object')
    : []
})

function bucketLabel(value) {
  const patterns = {
    day: /^(?:[01][0-9]|2[0-3]):00$/,
    month: /^[0-9]{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])$/,
    year: /^[0-9]{4}-(?:0[1-9]|1[0-2])$/
  }
  return typeof value === 'string' && patterns[granularity.value].test(value)
    ? value
    : '—'
}

const seriesChartData = computed(() => {
  const list = seriesItems.value
  if (list.length === 0) return null
  const hasStatusSeries = list.every(
    (item) => 'success' in item && 'failure' in item
  )
  if (!hasStatusSeries) {
    return {
      labels: list.map((item) => bucketLabel(item.bucket)),
      datasets: [
        {
          label: t('taskManagement.stats.total'),
          data: list.map((item) => parseStatisticsCount(item.count)),
          backgroundColor: 'rgba(99, 102, 241, 0.7)',
          borderColor: 'rgb(99, 102, 241)',
          borderWidth: 1
        }
      ]
    }
  }
  return {
    labels: list.map((r) => bucketLabel(r.bucket)),
    datasets: [
      {
        label: t('taskManagement.stats.success'),
        data: list.map((r) => parseStatisticsCount(r.success)),
        backgroundColor: statusColors.value.success,
        borderRadius: 2,
        stack: 'status'
      },
      {
        label: t('taskManagement.stats.failure'),
        data: list.map((r) => parseStatisticsCount(r.failure)),
        backgroundColor: statusColors.value.failure,
        borderRadius: 2,
        stack: 'status'
      }
    ]
  }
})

const seriesAxisMax = computed(() => {
  const datasets = seriesChartData.value?.datasets
  const totals = datasets?.[0].data.map((_, index) =>
    datasets.reduce((sum, series) => sum + (series.data[index] ?? 0), 0)
  )
  const peak = Math.max(0, ...(totals ?? []))
  if (peak <= 4) return undefined
  const magnitude = 10 ** Math.floor(Math.log10(peak))
  return [1, 2, 5, 10].find((step) => step * magnitude >= peak) * magnitude
})

const seriesChartOptions = computed(() => ({
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  categoryPercentage: 0.62,
  barPercentage: 1,
  maxBarThickness: 26,
  plugins: {
    legend: {
      display: false
    },
    tooltip: {
      callbacks: {
        label(ctx) {
          return `${ctx.dataset.label}: ${formatNum(ctx.raw)}`
        }
      }
    }
  },
  scales: {
    x: {
      stacked: true,
      grid: { display: false },
      ticks: {
        maxTicksLimit: 10,
        maxRotation: 0,
        minRotation: 0,
        color: isDarkTheme.value ? '#9c9fa9' : '#6b6e77',
        font: { size: 11 }
      }
    },
    y: {
      stacked: true,
      beginAtZero: true,
      suggestedMax: seriesAxisMax.value,
      border: { display: false, dash: [3, 4] },
      grid: {
        color: isDarkTheme.value ? '#2e3036' : '#e8e8ec',
        drawTicks: false
      },
      ticks: {
        maxTicksLimit: 5,
        padding: 4,
        precision: 0,
        color: isDarkTheme.value ? '#9c9fa9' : '#6b6e77',
        font: { size: 10 },
        callback: (value) => formatNum(value)
      }
    }
  }
}))

const byModuleKeys = computed(() => {
  if (!stats.value?.by_module) return []
  return Object.keys(stats.value.by_module)
})

const byTaskNameKeys = computed(() => {
  if (!stats.value?.by_task_name) return []
  return Object.keys(stats.value.by_task_name)
})

const statusItems = computed(() =>
  Object.entries(statusColors.value).map(([key, color]) => ({
    key,
    color,
    label: t('taskManagement.stats.' + key),
    count: parseStatisticsCount(stats.value?.[key])
  }))
)

const statusChartData = computed(() => {
  const items = statusItems.value
  if (!items.some((item) => item.count > 0)) return null
  return {
    labels: items.map((item) => item.label),
    datasets: [
      {
        data: items.map((item) => item.count),
        backgroundColor: items.map((item) => item.color),
        borderWidth: 0
      }
    ]
  }
})

const statusChartOptions = {
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  radius: '88.57%',
  cutout: '74.19%',
  plugins: {
    legend: { display: false },
    tooltip: {
      callbacks: {
        label(ctx) {
          const data = ctx.dataset.data
          const label = ctx.label + ': ' + formatNum(ctx.raw)
          if (data.includes(null)) return label
          const total = data.reduce(
            (sum, count, index) =>
              sum + (ctx.chart.getDataVisibility(index) ? count : 0),
            0
          )
          return total
            ? label + ' (' + formatPercent(ctx.raw / total) + ')'
            : label
        }
      }
    }
  }
}

function toggleStatus(index) {
  const chart = statusChart.value?.chart
  if (!chart) return
  chart.toggleDataVisibility(index)
  hiddenStatuses.value = chart.getDataVisibility(index)
    ? hiddenStatuses.value.filter((item) => item !== index)
    : [...hiddenStatuses.value, index]
  chart.update()
}

const topTaskKeys = computed(() =>
  [...byTaskNameKeys.value]
    .sort(
      (a, b) =>
        (parseStatisticsCount(stats.value.by_task_name[b]?.total) ?? 0) -
        (parseStatisticsCount(stats.value.by_task_name[a]?.total) ?? 0)
    )
    .slice(0, 12)
)
const moduleMax = computed(() =>
  Math.max(
    0,
    ...byModuleKeys.value.map(
      (key) => parseStatisticsCount(stats.value.by_module[key]?.total) ?? 0
    )
  )
)
const taskMax = computed(() =>
  Math.max(
    0,
    ...topTaskKeys.value.map(
      (key) => parseStatisticsCount(stats.value.by_task_name[key]?.total) ?? 0
    )
  )
)
function barPercent(value, max) {
  return max
    ? Math.min(100, ((parseStatisticsCount(value) ?? 0) / max) * 100)
    : 0
}

function goToTaskList() {
  router.push({ name: 'TaskManagementList' })
}

async function fetchStats() {
  if (!startDate.value || !endDate.value) {
    setDefaultDates()
  }
  const currentRequest = ++requestId
  loading.value = true
  try {
    const params = {
      granularity: granularity.value,
      my_tasks: 'false'
    }
    if (startDate.value) params.start_date = startDate.value
    if (endDate.value) params.end_date = endDate.value
    if (userScope.value) params.created_by = userScope.value
    params.timezone = preferencesStore.currentTimezone || 'UTC'
    const res = await taskManagementApi.getStats(params)
    if (currentRequest !== requestId) return
    const result = extractResponseData(res)
    loadFailed.value =
      result?.total != null && parseStatisticsCount(result.total) === null
    stats.value = loadFailed.value ? null : result
  } catch {
    if (currentRequest !== requestId) return
    loadFailed.value = true
    stats.value = null
  } finally {
    if (currentRequest === requestId) loading.value = false
  }
}

async function retryStats() {
  const restoreFocus = errorRef.value?.contains(document.activeElement)
  await fetchStats()
  await nextTick()
  if (restoreFocus && document.activeElement === document.body) {
    const target = loadFailed.value
      ? errorRef.value?.querySelector('button')
      : refreshButtonRef.value?.$el
    target?.focus()
  }
}

async function fetchUserOptions() {
  const currentRequest = ++optionsRequestId
  try {
    const { owners } = await taskManagementApi.getFilterOptions()
    if (currentRequest === optionsRequestId && owners !== undefined) {
      userOptions.value = owners
    }
  } catch {
    if (currentRequest === optionsRequestId) {
      showError(t('management.platformOverviewRetryHint'))
    }
  }
}

function refreshStats() {
  fetchUserOptions()
  fetchStats()
}

onBeforeUnmount(() => {
  requestId += 1
  optionsRequestId += 1
})

watch(() => preferencesStore.currentTimezone, fetchStats)
watch(statusChart, () => {
  hiddenStatuses.value = []
})

onMounted(() => {
  setDefaultDates()
  refreshStats()
})
</script>

<style scoped>
.task-stats-page .task-stats-toolbar {
  --task-stats-owner-column: 140px;
  display: grid;
  grid-template-columns:
    var(--task-stats-owner-column) max-content minmax(126px, 1fr)
    max-content;
  align-items: center;
  gap: 6px;
  margin-inline: 1px;
  margin-bottom: 13px;
  padding-block: 11px;
}
.task-stats-filters {
  display: contents;
}
.task-stats-page .task-stats-toolbar .task-user-scope,
.task-stats-period {
  min-width: 0;
}
.task-stats-period {
  width: min(100%, 160px);
}
.task-stats-month {
  display: grid;
  grid-template-columns: minmax(0, 6fr) minmax(0, 5fr);
  gap: 6px;
}
.task-stats-toolbar :deep(.task-user-scope button),
.task-stats-period :deep(button[role='combobox']),
.task-stats-period :deep(label),
.task-stats-period :deep(input) {
  min-width: 0;
  width: 100%;
}
.task-stats-period :deep(label),
.task-stats-period :deep(input) {
  min-height: var(--sl-dropdown-height);
  height: var(--sl-dropdown-height);
}
.task-stats-toolbar :deep(.task-user-scope button),
.task-stats-period :deep(button[role='combobox']),
.task-stats-period :deep(input) {
  padding-inline: 8px 22px;
  font-size: 12px;
}
.task-stats-toolbar :deep(.task-user-scope button > svg),
.task-stats-period :deep(svg) {
  right: 5px;
}
.task-stats-page .task-stats-toolbar .task-granularity {
  padding: 2px;
}
.task-stats-page .task-stats-toolbar .task-granularity button {
  min-width: var(--sl-dropdown-height);
  height: calc(var(--sl-dropdown-height) - 4px);
  padding-inline: 7px;
}
.task-stats-toolbar .task-granularity button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.task-stats-page .task-stats-toolbar > .task-stats-refresh {
  width: auto;
  min-width: var(--sl-dropdown-height);
  height: var(--sl-dropdown-height);
  justify-self: end;
  white-space: nowrap;
}
.task-stats-filter-option {
  overflow-wrap: anywhere;
}
@media (width > 820px) {
  .task-stats-page .admin-page-heading {
    margin-bottom: 13px;
  }
}
@media (821px <= width <= 1000px) {
  .task-stats-page .task-stats-toolbar {
    --task-stats-owner-column: minmax(88px, 112px);
    padding-inline: 12px;
  }
  .task-stats-page .task-stats-toolbar .task-granularity button {
    padding-inline: 5px;
  }
}
@media (max-width: 360px),
  (520px < width <= 620px),
  (821px <= width <= 1000px) {
  .task-stats-page .task-stats-toolbar > .task-stats-refresh {
    padding-inline: 0;
  }
  .task-stats-refresh-label {
    @apply sr-only;
  }
  .task-stats-refresh :deep(.animate-spin) {
    margin-inline: 0;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .task-stats-page .task-stats-toolbar .task-granularity {
    padding-block: 0;
  }
  .task-stats-page .task-stats-toolbar .task-granularity button {
    height: var(--sl-dropdown-height);
  }
}
@media (max-width: 820px) {
  .task-stats-page .task-stats-toolbar {
    --task-stats-owner-column: minmax(92px, 128px);
    padding: 5px 10px;
  }
}
@media (max-width: 520px) {
  .task-stats-page .task-stats-toolbar {
    grid-template-columns: minmax(0, 1fr) max-content;
    row-gap: 4px;
  }
  .task-stats-period,
  .task-stats-page .task-stats-toolbar > .task-stats-refresh {
    grid-area: 2 / 1 / 3 / -1;
  }
}
@media (max-width: 360px) {
  .task-stats-page .task-stats-toolbar .task-granularity button {
    padding-inline: 4px;
  }
}
.task-metrics,
.task-chart-grid {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.task-metrics {
  grid-template-columns: repeat(6, minmax(0, 1fr));
}
.task-metric {
  min-width: 0;
}
.task-failure-rate {
  display: block;
  margin-top: 8px;
  font: 500 11.5px/15px var(--sl-font-mono, monospace);
}
.task-chart-grid {
  grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
}
@media (max-width: 1100px) {
  .task-metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .task-chart-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .task-stats-page .task-metric {
    min-height: 88px;
    padding: 14px 16px;
  }
}
@media (821px <= width <= 1100px) {
  .task-stats-page .task-metric:has(.task-failure-rate) {
    min-height: 110.54px;
  }
}
@media (max-width: 820px) {
  .task-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .task-stats-page .task-metric {
    min-height: 0;
    padding: 12px;
  }
  .task-stats-page .task-metric strong {
    font-size: 21px;
    line-height: 1;
    overflow-wrap: anywhere;
  }
}
.task-stats-loading {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.task-loading-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}
.task-loading-card,
.task-loading-chart,
.task-stats-load-error {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.task-loading-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 18px 20px;
}
.task-loading-chart {
  padding: 16px;
}
.task-skeleton {
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
  animation: task-skeleton-shimmer 1.3s infinite linear;
}
.task-skeleton-label {
  width: 50%;
  height: 12px;
}
.task-skeleton-value {
  width: 70%;
  height: 26px;
}
.task-skeleton-caption {
  width: 40%;
  height: 10px;
}
.task-skeleton-chart-label {
  width: 30%;
  height: 12px;
  margin-bottom: 16px;
}
.task-skeleton-chart {
  height: 200px;
}
.task-stats-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
.task-series-canvas {
  position: relative;
  aspect-ratio: 3.2;
}
.task-series-canvas :deep(canvas) {
  position: absolute;
  inset: 0;
}
.task-chart-legend {
  display: flex;
  height: 11.5px;
  flex: none;
  align-items: center;
  gap: 14px;
  color: var(--sl-text-muted);
  font-size: 11.5px;
  font-weight: 500;
  line-height: 11.5px;
}
.task-chart-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.task-chart-legend i {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}
.task-distribution {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 20px;
}
.task-distribution-ring {
  position: relative;
  flex: none;
  width: 140px;
  height: 140px;
  border-radius: 50%;
  background: radial-gradient(
    circle,
    transparent 46px,
    var(--sl-bg-hover) 46px 62px,
    transparent 62px
  );
}
.task-distribution-total {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  pointer-events: none;
  font-variant-numeric: tabular-nums;
}
.task-distribution-total strong {
  max-width: 88px;
  overflow: hidden;
  font-size: 20px;
  line-height: 22px;
  text-overflow: ellipsis;
}
.task-distribution-total small {
  color: var(--sl-text-muted);
  font: 400 10px/12px var(--sl-font-mono, monospace);
}
.task-distribution-legend {
  flex: 1;
  min-width: 130px;
}
.task-distribution-legend button,
.task-chart-rank-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--sl-text-secondary);
  font-size: 12px;
  line-height: 15.5px;
  font-weight: 500;
}
.task-distribution-legend button {
  width: 100%;
  min-height: 24px;
  text-align: start;
}
.task-distribution-legend button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
  border-radius: 4px;
}
.task-distribution-legend button[aria-pressed='false'] {
  color: var(--sl-text-muted);
  text-decoration: line-through;
}
.task-distribution-legend i {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}
.task-distribution-legend span {
  min-width: 0;
  overflow-wrap: anywhere;
}
.task-distribution-legend .task-chart-count {
  flex-shrink: 1;
  text-align: end;
}
.task-chart-ranks {
  display: grid;
  gap: 11px;
}
.task-chart-ranks > div {
  min-width: 0;
}
.task-chart-count {
  flex: none;
  margin-inline-start: auto;
  color: var(--sl-text-muted);
  font-family: var(--sl-font-mono, monospace);
}
.task-chart-rank-label {
  margin-bottom: 5px;
}
@keyframes task-skeleton-shimmer {
  to {
    background-position: -200% 0;
  }
}
@media (max-width: 820px) {
  .task-loading-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .task-loading-card {
    padding: 12px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .task-skeleton {
    animation: none;
  }
}
</style>
