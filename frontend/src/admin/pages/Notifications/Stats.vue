<template>
  <AdminLayout>
    <div class="notification-stats-page">
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('notificationManagement.stats.title') }}
          </h1>
          <p>
            {{ t('notificationManagement.stats.subtitle') }}
          </p>
        </div>
        <BaseButton
          variant="outline"
          size="sm"
          :disabled="!statsData || loading"
          @click="exportStats"
        >
          <Download :size="14" aria-hidden="true" />
          {{ t('notificationManagement.stats.exportData') }}
        </BaseButton>
      </header>

      <section
        class="admin-filter-toolbar stats-filter"
        :aria-label="t('common.filter')"
      >
        <div
          class="stats-granularity"
          role="group"
          :aria-label="t('notificationManagement.stats.granularity')"
        >
          <button
            v-for="opt in granularityOptions"
            :key="opt.value"
            type="button"
            :aria-pressed="granularity === opt.value"
            :class="[
              'rounded-md text-xs font-semibold transition-colors',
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
            v-model="selectedDay"
            class="stats-day-input"
            :aria-label="t('notificationManagement.stats.selectDay')"
            @change="onDayChange"
          >
            <template #icon>
              <svg
                class="stats-day-icon"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <rect x="4" y="5" width="16" height="15" rx="2" />
                <path d="M4 10h16M9 3v4M15 3v4" />
              </svg>
            </template>
          </BaseDateInput>
          <div v-else-if="granularity === 'month'" class="stats-month">
            <BaseSelect
              v-model="selectedYear"
              :aria-label="t('notificationManagement.stats.selectYear')"
              size="sm"
              @change="onMonthYearChange"
            >
              <option v-for="y in yearOptions" :key="y" :value="y">
                {{ y }}
              </option>
            </BaseSelect>
            <BaseSelect
              v-model="selectedMonth"
              :aria-label="t('notificationManagement.stats.selectYearMonth')"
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
            :aria-label="t('notificationManagement.stats.selectYear')"
            size="sm"
            @change="onYearChange"
          >
            <option v-for="y in yearOptions" :key="y" :value="y">
              {{ y }}
            </option>
          </BaseSelect>
        </div>
        <BaseSelect
          v-model="userScope"
          class="stats-user-filter"
          :aria-label="t('notificationManagement.stats.userScope')"
          :menu-min-width="224"
          size="sm"
          @change="fetchStats"
        >
          <option value="">
            {{ t('notificationManagement.stats.allUsers') }}
          </option>
          <option
            v-for="u in userOptions"
            :key="u.user_id"
            :value="String(u.user_id)"
          >
            {{ u.display }}
          </option>
          <template #option="{ option }">
            <span class="stats-user-option">{{ option.label }}</span>
          </template>
        </BaseSelect>
        <div ref="statsRefresh" class="stats-refresh">
          <BaseButton
            variant="outline"
            size="sm"
            class="stats-refresh-button"
            :title="t('notificationManagement.stats.refreshData')"
            :loading="loading"
            @click="refreshStats"
          >
            <svg
              v-if="!loading"
              aria-hidden="true"
              class="w-4 h-4"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                stroke-linecap="round"
                stroke-linejoin="round"
                stroke-width="1.8"
                d="M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5"
              />
            </svg>
            <span class="stats-refresh-label">{{
              t('notificationManagement.stats.refreshData')
            }}</span>
          </BaseButton>
        </div>
      </section>

      <div class="w-full">
        <div v-if="loading && !statsError" class="stats-loading" role="status">
          <span class="sr-only">{{ t('common.loading') }}</span>
          <div class="stats-loading-cards" aria-hidden="true">
            <div v-for="index in 4" :key="index" class="stats-loading-card">
              <div class="stats-skeleton stats-skeleton-label" />
              <div class="stats-skeleton stats-skeleton-value" />
              <div class="stats-skeleton stats-skeleton-caption" />
            </div>
          </div>
          <div class="stats-loading-chart" aria-hidden="true">
            <div class="stats-skeleton stats-skeleton-chart-label" />
            <div class="stats-skeleton stats-skeleton-chart" />
          </div>
        </div>

        <div
          v-else-if="statsError"
          ref="statsErrorPanel"
          data-testid="notification-stats-error"
          class="stats-load-error"
        >
          <ListResultState
            error
            :loading="loading"
            :error-message="t('management.platformOverviewRetryHint')"
            @retry="refreshStats"
          />
        </div>

        <div
          v-else-if="!loading && !statsData"
          class="py-16 text-center rounded-2xl border border-gray-200 bg-white shadow-sm"
        >
          <svg
            class="mx-auto h-12 w-12 text-gray-400 mb-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"
            />
          </svg>
          <p class="text-sm font-medium text-gray-600">
            {{ t('notificationManagement.stats.noData') }}
          </p>
        </div>

        <div
          v-else-if="!loading && statsData && !hasStatsData"
          data-testid="notification-stats-empty"
          role="status"
          class="stats-empty-state"
        >
          <div class="stats-empty-icon">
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
              <path d="M5 20V10M12 20V4M19 20v-7" />
            </svg>
          </div>
          <h2 class="stats-empty-title">
            {{ t('notificationManagement.stats.emptyTitle') }}
          </h2>
          <p class="stats-empty-description">
            {{ t('notificationManagement.stats.emptyDescription') }}
          </p>
          <BaseButton
            class="stats-empty-action"
            size="sm"
            @click="goToChannels"
          >
            {{ t('notificationManagement.stats.emptyAction') }}
          </BaseButton>
        </div>

        <template v-else-if="hasStatsData">
          <div class="stats-metrics">
            <div
              v-for="metric in metrics"
              :key="metric.key"
              class="stats-metric"
            >
              <p>{{ metric.label }}</p>
              <strong>{{ formatNum(statsData.summary?.[metric.key]) }}</strong>
              <small
                v-if="metric.rate !== null"
                :class="
                  metric.key === 'total_sent' ? 'rate-success' : 'rate-failed'
                "
                ><span aria-hidden="true">{{
                  metric.key === 'total_sent' ? '▲' : '▼'
                }}</span>
                {{
                  metric.key === 'total_sent'
                    ? t('notificationManagement.stats.successRate')
                    : t('notificationManagement.stats.failureRate')
                }}
                {{ formatRate(metric.rate) }}</small
              >
            </div>
          </div>
          <div class="stats-panels">
            <section class="stats-panel">
              <header>
                <h2>{{ t('notificationManagement.stats.seriesTitle') }}</h2>
                <p>{{ t('notificationManagement.stats.seriesSubtitle') }}</p>
              </header>
              <div class="stats-chart">
                <NotificationTrend
                  v-if="seriesChartData"
                  :labels="seriesChartData.labels"
                  :datasets="seriesChartData.datasets"
                  :format-number="formatNum"
                  :label="t('notificationManagement.stats.seriesTitle')"
                />
                <p v-else>{{ t('notificationManagement.stats.noData') }}</p>
                <ul v-if="seriesChartData" class="sr-only">
                  <li v-for="(row, index) in seriesItems" :key="index">
                    {{ bucketLabel(row.bucket) }}:
                    <template v-if="hasSuccessFailedSeries">
                      {{ t('notificationManagement.stats.totalSent') }}
                      {{ formatNum(row.success) }},
                      {{ t('notificationManagement.stats.totalFailed') }}
                      {{ formatNum(row.failed) }}
                    </template>
                    <template v-else>
                      {{ t('notificationManagement.stats.count') }}
                      {{ formatNum(row.count) }}
                    </template>
                  </li>
                </ul>
              </div>
            </section>
            <section class="stats-panel">
              <header class="channel-heading">
                <div>
                  <h2>{{ t('notificationManagement.stats.channelTitle') }}</h2>
                  <p>{{ t('notificationManagement.stats.channelSubtitle') }}</p>
                </div>
                <BaseButton
                  ref="statsRecordsLink"
                  variant="ghost"
                  size="sm"
                  class="stats-records-link"
                  @click="goToRecords"
                  >{{
                    t('notificationManagement.stats.viewReport')
                  }}</BaseButton
                >
              </header>
              <div class="channel-content">
                <div class="channel-chart">
                  <Doughnut
                    v-if="channelPieData"
                    :data="channelPieData"
                    :options="channelPieOptions"
                    :aria-label="t('notificationManagement.stats.channelTitle')"
                  />
                  <template v-if="channelPieData">
                    <svg
                      class="channel-center"
                      viewBox="0 0 140 140"
                      aria-hidden="true"
                    >
                      <text
                        class="channel-total"
                        x="70"
                        y="68"
                        text-anchor="middle"
                      >
                        {{ formatNum(channelTotal) }}
                      </text>
                      <text
                        class="channel-total-label"
                        x="70"
                        y="84"
                        text-anchor="middle"
                      >
                        {{ t('notificationManagement.stats.total') }}
                      </text>
                    </svg>
                    <span class="sr-only">
                      {{ t('notificationManagement.stats.total') }}:
                      {{ formatNum(channelTotal) }}
                    </span>
                  </template>
                </div>
                <ul role="list">
                  <li v-for="row in channelBarData" :key="row.provider_type">
                    <i
                      :style="{ backgroundColor: row.color }"
                      aria-hidden="true"
                    ></i
                    ><span>{{ row.label }}</span
                    ><b>{{ formatNum(row.count) }}</b>
                  </li>
                </ul>
              </div>
            </section>
          </div>
          <section class="stats-panel source-panel">
            <header>
              <h2 id="notification-stats-source-heading">
                {{ t('notificationManagement.stats.bySource') }}
              </h2>
            </header>
            <div class="source-table-wrap">
              <table aria-labelledby="notification-stats-source-heading">
                <thead>
                  <tr>
                    <th scope="col">
                      {{ t('notificationManagement.stats.sourceApp') }}
                    </th>
                    <th scope="col">
                      {{ t('notificationManagement.stats.sourceType') }}
                    </th>
                    <th scope="col">
                      {{ t('notificationManagement.stats.count') }}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="row in bySource"
                    :key="`${row.source_app}-${row.source_type}`"
                  >
                    <td>{{ notificationSourceAppLabel(row.source_app, t) }}</td>
                    <td>
                      <span class="source-mobile-label" aria-hidden="true">{{
                        t('notificationManagement.stats.sourceMobileType')
                      }}</span>
                      {{ notificationSourceTypeLabel(row.source_type, t) }}
                    </td>
                    <td>
                      <span class="source-mobile-label" aria-hidden="true">{{
                        t('notificationManagement.stats.count')
                      }}</span>
                      {{ formatNum(row.count) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-if="!bySource.length" class="stats-no-data">
              {{ t('notificationManagement.stats.noData') }}
            </p>
          </section>
        </template>
      </div>
    </div>
  </AdminLayout>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import { Download } from '@lucide/vue'
import { formatInTimeZone } from 'date-fns-tz'
import { usePreferencesStore } from '@/store/preferences'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { markRecordsVisit, consumeRecordsReturn } from './statsReturnFocus'
import { Doughnut } from 'vue-chartjs'
import { Chart as ChartJS, ArcElement, Tooltip } from 'chart.js'
import NotificationTrend from './NotificationTrend.vue'
import { notificationsAdminApi } from '@/admin/api'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  notificationSourceAppLabel,
  notificationSourceTypeLabel
} from '@/admin/utils/notificationSources'
import {
  notificationChannelStats,
  notificationTargetLabel
} from '@/admin/utils/notificationTargets'
import {
  hasStatisticsData,
  parseStatisticsBucket,
  parseStatisticsCount,
  statisticsRows
} from '@/admin/utils/statisticsState'
import { notificationStatsCsv } from './notificationStatsExport'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDateInput from '@/components/ui/BaseDateInput.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'

ChartJS.register(ArcElement, Tooltip)

const { t, locale } = useI18n()
const router = useRouter()
const preferencesStore = usePreferencesStore()
const isDarkTheme = computed(() => preferencesStore.resolvedTheme === 'dark')

const numberFormat = computed(() => new Intl.NumberFormat(locale.value))
const percentFormat = computed(
  () =>
    new Intl.NumberFormat(locale.value, {
      style: 'percent',
      minimumFractionDigits: 1,
      maximumFractionDigits: 1
    })
)

function formatNum(value) {
  const count = parseStatisticsCount(value)
  return count === null ? '—' : numberFormat.value.format(count)
}

function formatRate(value) {
  return percentFormat.value.format(value)
}

const statsData = ref(null)
const hasStatsData = computed(() =>
  hasStatisticsData(statsData.value?.summary?.total)
)
const loading = ref(false)
const statsError = ref(false)
const statsRefresh = ref(null)
const statsErrorPanel = ref(null)
const statsRecordsLink = ref(null)
let statsRequestId = 0
const granularity = ref('day')
const userScope = ref('')
const userOptions = ref([])
const startDate = ref('')
const endDate = ref('')

const selectedDay = ref('')
const selectedYear = ref(new Date().getFullYear())
const selectedMonth = ref(new Date().getMonth() + 1)

const yearOptions = computed(() => {
  const currentYear = Number(
    formatInTimeZone(
      new Date(),
      preferencesStore.currentTimezone || 'UTC',
      'yyyy'
    )
  )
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
  { value: 'day', label: t('notificationManagement.stats.granularityDay') },
  { value: 'month', label: t('notificationManagement.stats.granularityMonth') },
  { value: 'year', label: t('notificationManagement.stats.granularityYear') }
])

const bySource = computed(() => statisticsRows(statsData.value?.by_source))

function rateFor(key) {
  const summary = statsData.value?.summary
  const total = parseStatisticsCount(summary?.total)
  const count = parseStatisticsCount(summary?.[key])
  return total && count !== null && count <= total ? count / total : null
}

const seriesItems = computed(() => statisticsRows(statsData.value?.series))

const hasSuccessFailedSeries = computed(() =>
  seriesItems.value.some((item) => 'success' in item || 'failed' in item)
)

function bucketLabel(value) {
  return parseStatisticsBucket(value, granularity.value) ?? '—'
}

const seriesChartData = computed(() => {
  const list = seriesItems.value
  if (!list.length) return null
  const successColor = '#19b5a0'
  const fields = hasSuccessFailedSeries.value
    ? [
        ['success', 'totalSent', successColor],
        ['failed', 'totalFailed', isDarkTheme.value ? '#f2806f' : '#d4503f']
      ]
    : [['count', 'count', successColor]]
  return {
    labels: list.map((row) => bucketLabel(row.bucket)),
    datasets: fields.map(([field, label, color]) => ({
      label: t(`notificationManagement.stats.${label}`),
      data: list.map((row) => parseStatisticsCount(row[field])),
      color
    }))
  }
})

const channelBarData = computed(() => {
  const colors = [
    isDarkTheme.value ? '#7893ff' : '#6384f4',
    '#19b5a0',
    '#f2a33a',
    '#e8639f',
    '#3aa0f0',
    '#8d9099'
  ]
  return notificationChannelStats(statsData.value?.by_provider)
    .filter((row) => row.count === null || row.count > 0)
    .map((row, i) => ({
      ...row,
      label: notificationTargetLabel(row.provider_type, t),
      color: colors[i % colors.length]
    }))
})

const channelTotal = computed(() => {
  const rows = channelBarData.value
  return rows.some((row) => row.count === null)
    ? null
    : rows.reduce((total, row) => total + row.count, 0)
})
const channelPieData = computed(() =>
  channelBarData.value.some((row) => row.count > 0)
    ? {
        labels: channelBarData.value.map((row) => row.label),
        datasets: [
          {
            data: channelBarData.value.map((row) => row.count),
            backgroundColor: channelBarData.value.map((row) => row.color),
            borderWidth: 0
          }
        ]
      }
    : null
)
const channelPieOptions = computed(() => ({
  locale: locale.value,
  responsive: true,
  maintainAspectRatio: false,
  animation: false,
  cutout: '74.2%',
  layout: { padding: 8 },
  plugins: { legend: { display: false } }
}))
const metrics = computed(() => [
  {
    key: 'total',
    label: t('notificationManagement.stats.totalDesc'),
    rate: null
  },
  {
    key: 'total_sent',
    label: t('notificationManagement.stats.totalSent'),
    rate: rateFor('total_sent')
  },
  {
    key: 'total_failed',
    label: t('notificationManagement.stats.totalFailed'),
    rate: rateFor('total_failed')
  },
  {
    key: 'total_merged',
    label: t('notificationManagement.stats.totalMerged'),
    rate: null
  },
  {
    key: 'total_silenced',
    label: t('notificationManagement.stats.totalSilenced'),
    rate: null
  },
  {
    key: 'total_pending',
    label: t('notificationManagement.stats.totalPending'),
    rate: null
  }
])

function monthEnd(year, month) {
  const day = new Date(Date.UTC(year, month, 0)).getUTCDate()
  return `${year}-${String(month).padStart(2, '0')}-${day}`
}

async function fetchUserOptions() {
  try {
    const list = await notificationsAdminApi.getUsers()
    if (Array.isArray(list)) {
      userOptions.value = list.map((u) => ({
        user_id: u.user_id ?? u.id,
        display: (
          u.display ??
          u.username ??
          (u.user_id != null ? `#${u.user_id}` : u.id != null ? `#${u.id}` : '')
        ).toString()
      }))
    }
  } catch {
    userOptions.value = []
  }
}

function setDefaultDates() {
  const todayStr = formatInTimeZone(
    new Date(),
    preferencesStore.currentTimezone || 'UTC',
    'yyyy-MM-dd'
  )
  const [year, month] = todayStr.split('-').map(Number)
  const g = granularity.value
  if (g === 'day') {
    selectedDay.value = todayStr
    startDate.value = todayStr
    endDate.value = todayStr
  } else if (g === 'month') {
    selectedYear.value = year
    selectedMonth.value = month
    startDate.value = `${selectedYear.value}-${String(selectedMonth.value).padStart(2, '0')}-01`
    endDate.value = monthEnd(year, month)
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
  endDate.value = monthEnd(y, m)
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

async function fetchStats() {
  const requestId = ++statsRequestId
  if (!startDate.value || !endDate.value) {
    setDefaultDates()
  }
  loading.value = true
  statsData.value = null
  try {
    const params = {
      granularity: granularity.value,
      timezone: preferencesStore.currentTimezone || 'UTC'
    }
    if (startDate.value) params.start_date = startDate.value
    if (endDate.value) params.end_date = endDate.value
    if (userScope.value) params.user_id = userScope.value
    const data = await notificationsAdminApi.getStats(params)
    if (requestId !== statsRequestId) return
    if (
      data?.summary?.total != null &&
      parseStatisticsCount(data.summary.total) === null
    ) {
      statsError.value = true
      return
    }
    statsData.value = data ?? null
    statsError.value = false
  } catch {
    if (requestId !== statsRequestId) return
    statsData.value = null
    statsError.value = true
  } finally {
    if (requestId === statsRequestId) loading.value = false
  }
}

async function refreshStats(event) {
  const trigger =
    event?.currentTarget ?? statsErrorPanel.value?.querySelector('button')
  const ownerDocument = trigger?.ownerDocument
  const hadFocus = trigger && ownerDocument.activeElement === trigger
  const request = fetchStats()
  const requestId = statsRequestId
  await request
  if (!hadFocus) return
  await nextTick()
  if (
    requestId !== statsRequestId ||
    ownerDocument.activeElement !== ownerDocument.body
  )
    return
  const container = statsError.value
    ? statsErrorPanel.value
    : statsRefresh.value
  const button = container?.querySelector('button')
  if (button && !button.disabled) button.focus()
}

async function restoreRecordsReturnFocus(ownerDocument, request) {
  const requestId = statsRequestId
  await request
  await nextTick()
  if (
    requestId !== statsRequestId ||
    ownerDocument.activeElement !== ownerDocument.body
  )
    return
  const button = statsError.value
    ? statsErrorPanel.value?.querySelector('button')
    : (statsRecordsLink.value?.$el ??
      statsRefresh.value?.querySelector('button'))
  if (button && !button.disabled) button.focus()
}

function goToRecords() {
  markRecordsVisit()
  router.push({ name: 'PlatformNotificationsRecords' })
}

function exportStats() {
  if (!statsData.value || loading.value) return
  const csv = notificationStatsCsv(statsData.value, {
    startDate: startDate.value,
    endDate: endDate.value,
    granularity: granularity.value,
    userId: userScope.value,
    timezone: preferencesStore.currentTimezone || 'UTC'
  })
  const url = URL.createObjectURL(
    new Blob([csv], { type: 'text/csv;charset=utf-8' })
  )
  const link = document.createElement('a')
  link.href = url
  link.download = 'notification-stats.csv'
  link.click()
  URL.revokeObjectURL(url)
}

function goToChannels() {
  router.push({ name: 'PlatformNotificationsChannels' })
}

onMounted(() => {
  fetchUserOptions()
  setDefaultDates()
  const returningFromRecords = consumeRecordsReturn(
    window.history.state?.forward,
    router.resolve({ name: 'PlatformNotificationsRecords' }).fullPath
  )
  const request = fetchStats()
  if (returningFromRecords) restoreRecordsReturnFocus(document, request)
})

watch(() => preferencesStore.currentTimezone, fetchStats)

onBeforeUnmount(() => {
  statsRequestId++
})
</script>

<style scoped>
.stats-loading {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.stats-loading-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}
.stats-loading-card,
.stats-loading-chart,
.stats-load-error {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.stats-loading-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 18px 20px;
}
.stats-loading-chart {
  padding: 16px;
}
.stats-skeleton {
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
  animation: stats-skeleton-shimmer 1.3s infinite linear;
}
.stats-skeleton-label {
  width: 50%;
  height: 12px;
}
.stats-skeleton-value {
  width: 70%;
  height: 26px;
}
.stats-skeleton-caption {
  width: 40%;
  height: 10px;
}
.stats-skeleton-chart-label {
  width: 30%;
  height: 12px;
  margin-bottom: 16px;
}
.stats-skeleton-chart {
  height: 200px;
}
.stats-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
@keyframes stats-skeleton-shimmer {
  to {
    background-position: -200% 0;
  }
}
@media (max-width: 820px) {
  .stats-loading-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .stats-loading-card {
    padding: 12px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .stats-skeleton {
    animation: none;
  }
}
:global(.admin-page-content:has(> .notification-stats-page)) {
  height: auto;
}
.notification-stats-page {
  container: notification-stats / inline-size;
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.stats-filter {
  --stats-period-width: 140px;
  --stats-user-min-width: 140px;

  display: grid;
  grid-template-columns:
    max-content minmax(
      var(--stats-period-width),
      var(--stats-period-max, max-content)
    )
    minmax(var(--stats-user-min-width), 140px) minmax(max-content, 1fr);
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 12px 16px;
  border-radius: 16px;
  box-shadow: none;
}
.notification-stats-page .admin-page-heading > button {
  border: 1px solid var(--sl-border-default);
  background: transparent;
  box-shadow: none;
  color: var(--sl-text-secondary);
}
.stats-granularity {
  display: flex;
  justify-self: start;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
  background: rgb(var(--sl-bg-selected-rgb));
}
.stats-granularity button {
  min-width: var(--sl-dropdown-height);
  height: calc(var(--sl-dropdown-height) - 6px);
  padding-inline: 12px;
  letter-spacing: normal;
}
.stats-granularity button[aria-pressed='false'] {
  font-weight: 500;
}
.stats-granularity button[aria-pressed='true'] {
  background: var(--sl-bg-raised, var(--sl-bg-surface)) !important;
  color: var(--sl-text-primary) !important;
}
.stats-granularity button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.stats-date-filter,
.stats-user-filter {
  min-width: 0;
}
.stats-month {
  display: grid;
  grid-template-columns: minmax(0, 6fr) minmax(0, 5fr);
  gap: 6px;
}
.stats-day-input {
  --stats-day-start: 31px;
  --stats-day-end: 7px;
  --stats-day-icon-left: 15px;

  width: min(116px, 100%);
  height: var(--sl-dropdown-height);
}
.stats-day-input::before {
  position: absolute;
  inset: max(0px, calc((var(--sl-dropdown-height) - 36px) / 2)) 0;
  border: 1px solid var(--sl-accent);
  border-radius: 8px;
  background: var(--sl-brand-soft);
  pointer-events: none;
  content: '';
}
.stats-day-input :deep(input) {
  --sl-form-bg: transparent;
  --sl-form-text: var(--sl-brand-strong);

  width: 100%;
  height: 100%;
  border-color: transparent;
  padding-inline: var(--stats-day-start) var(--stats-day-end);
  font-size: 12px;
  font-weight: 600;
}
.stats-day-input :deep(input::-webkit-calendar-picker-indicator) {
  position: absolute;
  inset: 0 auto 0 0;
  width: var(--stats-day-start);
  height: 100%;
  margin: 0;
  padding: 0;
  cursor: pointer;
}
.stats-day-input :deep(.base-date-placeholder) {
  inset-inline: var(--stats-day-start) 2px;
  font-size: 11px;
  letter-spacing: normal;
}
.stats-day-icon {
  position: absolute;
  top: 50%;
  left: var(--stats-day-icon-left);
  width: 12px;
  height: 12px;
  transform: translateY(-50%);
  color: var(--sl-brand-strong);
  opacity: 0.65;
  pointer-events: none;
}
.stats-date-filter :deep([role='combobox']),
.stats-user-filter :deep([role='combobox']) {
  padding-inline: 8px 22px;
}
.stats-date-filter :deep([role='combobox'] svg),
.stats-user-filter :deep(svg) {
  right: 5px;
}
.stats-user-option {
  overflow-wrap: anywhere;
}
.stats-refresh {
  justify-self: end;
}
.stats-filter .stats-refresh-button {
  height: 30px;
  gap: 6px;
  padding: 0 13px;
  border-color: var(--sl-border-strong);
  border-radius: 999px;
  color: var(--sl-text-secondary);
  font-size: 11.5px;
  white-space: nowrap;
}
.stats-refresh-button svg {
  width: 14px;
  height: 14px;
}
@container notification-stats (width <= 660px) {
  .stats-filter {
    --stats-period-width: 124px;
    --stats-user-min-width: 86px;

    gap: 6px;
    padding-inline: 12px;
  }
  .stats-granularity button {
    padding-inline: 4px;
  }
  .stats-filter .stats-refresh-button {
    width: var(--sl-dropdown-height);
    min-width: var(--sl-dropdown-height);
    padding-inline: 0;
  }
  .stats-refresh-label {
    @apply sr-only;
  }
  .stats-refresh-button :deep(.animate-spin) {
    margin-inline: 0;
  }
}
@media (width > 820px) and (pointer: fine) {
  @container notification-stats (width <= 660px) {
    .stats-filter {
      gap: 8px;
      padding-inline: 16px;
    }
    .stats-granularity {
      min-width: 154px;
    }
    .stats-granularity button {
      flex-grow: 1;
      padding-inline: 1px;
    }
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .notification-stats-page .admin-page-heading > [data-ui-button],
  .stats-filter .stats-refresh > [data-ui-button] {
    min-height: 44px;
  }
  .stats-granularity {
    padding-block: 0;
  }
  .stats-granularity button {
    height: var(--sl-dropdown-height);
  }
}
@media (max-width: 820px) {
  .notification-stats-page {
    --stats-panel-shadow:
      0 1px 2px rgb(23 24 28 / 3%), 0 4px 16px rgb(23 24 28 / 4%);
  }
  [data-theme='dark'] .notification-stats-page {
    --stats-panel-shadow:
      0 1px 2px rgb(0 0 0 / 30%), 0 4px 16px rgb(0 0 0 / 18%);
  }
  .notification-stats-page .admin-page-heading {
    row-gap: 6px;
  }
  .stats-filter,
  .stats-metric,
  .stats-panel {
    box-shadow: var(--stats-panel-shadow);
  }
  .stats-filter {
    padding-block: 6px;
    border-radius: 18px;
  }
}
@media (446px <= width <= 820px) {
  .stats-filter {
    column-gap: 8px;
    padding-inline: 12px;
  }
  .stats-granularity {
    min-width: 154px;
  }
  .stats-granularity button {
    flex-grow: 1;
    padding-inline: 0;
  }
  @container notification-stats (540px <= width <= 660px) {
    .stats-filter .stats-refresh-button {
      width: auto;
      padding-inline: 13px;
    }
    .stats-refresh-label {
      @apply not-sr-only;
    }
  }
}
@media (446px <= width < 501px) {
  .stats-filter {
    --stats-period-width: 107px;
    --stats-period-max: 121px;
    --stats-user-min-width: 74px;

    column-gap: 3px;
  }
  .stats-date-filter {
    margin-inline-start: 5px;
  }
  .stats-month {
    gap: 4px;
  }
  .stats-date-filter :deep([role='combobox']),
  .stats-user-filter :deep([role='combobox']) {
    padding-inline: 5px 16px;
  }
  .stats-date-filter :deep([role='combobox'] svg),
  .stats-user-filter :deep(svg) {
    right: 3px;
    width: 12px;
    height: 12px;
  }
}
@media (446px <= width < 460px) {
  .stats-day-input {
    --stats-day-start: 24px;
    --stats-day-end: 2px;
    --stats-day-icon-left: 9px;
  }
}
@media (width < 446px) {
  .stats-filter {
    --stats-period-track: minmax(var(--stats-period-width), 1fr);

    grid-template-columns: var(--stats-period-track) minmax(0, 1fr) auto;
    row-gap: 2px;
    padding-block: 2px;
  }
  .stats-granularity {
    grid-column: 1 / -1;
  }
  .stats-granularity button {
    min-width: 48px;
  }
}
@media (width < 336px) {
  .stats-filter {
    padding-block: 4px;
  }
}
@media (336px <= width < 446px) {
  .stats-filter {
    grid-template-columns: max-content minmax(0, 1fr) auto;
    column-gap: 8px;
  }
  .stats-granularity {
    grid-column: 1;
  }
  .stats-date-filter {
    grid-column: 2 / -1;
  }
  .stats-user-filter {
    grid-column: 1 / 3;
  }
  .stats-filter .stats-refresh-button {
    width: auto;
    padding-inline: 12px;
  }
  .stats-refresh-label {
    @apply not-sr-only;
  }
}
@media (336px <= width < 366px) {
  .stats-granularity button {
    width: 48px;
    padding-inline: 3px;
  }
  .stats-date-filter :deep([role='combobox']) {
    padding-inline: 6px 16px;
  }
  .stats-date-filter :deep([role='combobox'] svg) {
    right: 3px;
    width: 12px;
    height: 12px;
  }
}
.stats-empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 11px;
  padding: 56px 20px;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
  text-align: center;
}
.stats-empty-icon {
  display: flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.stats-empty-title {
  margin: 0;
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.stats-empty-description {
  max-width: 46ch;
  margin: 0;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.stats-empty-action {
  position: relative;
  height: 36px;
  min-height: 36px;
  margin-top: 4px;
  padding: 0 18px;
  line-height: 1;
  letter-spacing: normal;
}
@media (max-width: 820px), (pointer: coarse), (any-pointer: coarse) {
  .stats-empty-action::after {
    position: absolute;
    inset: -5px 0;
    content: '';
  }
}
.stats-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(176px, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}
.stats-metric {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 18px 20px;
  border: 1px solid var(--sl-border-default);
  border-radius: 18px;
  background: var(--sl-bg-surface);
}
.stats-metric p {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
}
.stats-metric strong {
  display: block;
  color: var(--sl-text-primary);
  font-size: 26px;
  font-weight: 700;
  line-height: 1;
  letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums;
}
.stats-metric small {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.3;
}
.rate-success {
  color: #16855a;
}
.rate-failed {
  color: #b74230;
}
[data-theme='dark'] .rate-success {
  color: #3ecb90;
}
[data-theme='dark'] .rate-failed {
  color: #f0705a;
}
.stats-panels {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(380px, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}
.stats-panel {
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.stats-panel header {
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.stats-panel h2 {
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.012em;
}
.stats-panel header p {
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.4;
}
.channel-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.channel-heading > div {
  min-width: 0;
}
.stats-chart {
  padding: 16px;
}
.stats-chart > p,
.stats-no-data {
  color: var(--sl-text-muted);
  font-size: 12px;
}
.channel-content {
  container: stats-channel / inline-size;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 20px;
  padding: 16px;
}
.channel-chart {
  position: relative;
  width: 140px;
  height: 140px;
  flex: none;
}
.channel-center {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.channel-total {
  fill: var(--sl-text-primary);
  font: 700 20px var(--admin-font-family, sans-serif);
}
.channel-total-label {
  fill: var(--sl-text-subtle);
  font:
    400 10px 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.channel-content ul {
  display: flex;
  flex: 1;
  min-width: 130px;
  flex-direction: column;
  gap: 9px;
}
.channel-content li {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
  line-height: normal;
  overflow-wrap: anywhere;
}
.channel-content li i {
  width: 8px;
  height: 8px;
  border-radius: 2px;
  flex: none;
}
.channel-content li b {
  flex: none;
  margin-left: auto;
  color: var(--sl-text-muted);
  font:
    500 12px 'JetBrains Mono',
    ui-monospace,
    monospace;
  font-variant-numeric: tabular-nums;
}
/* Match the point where the 140px ring, 20px gap and 130px legend stop fitting inline. */
@container stats-channel (width < 290px) {
  .channel-content ul:has(> :nth-child(4)) {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 12px;
  }
}
.stats-records-link {
  height: auto;
  min-height: 32px;
  max-width: 45%;
  flex-shrink: 0;
  padding: 4px 8px;
  line-height: 1.25;
  text-align: right;
  white-space: normal;
}
@media (max-width: 820px), (pointer: coarse) {
  .stats-panel .stats-records-link[data-ui-button] {
    min-height: 44px;
    margin-block: -6px;
  }
}
.source-table-wrap {
  overflow-x: auto;
}
.source-panel table {
  width: 100%;
  min-width: 450px;
  border-collapse: collapse;
  table-layout: fixed;
  text-align: left;
}
.source-panel {
  border-radius: 8px;
}
.source-panel th,
.source-panel td {
  height: 40px;
  padding: 0 16px;
  border-bottom: 1px solid var(--sl-border-default);
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 400;
}
/* Include the prototype's 80px column and the surrounding grid spacing. */
.source-panel th:last-child {
  width: 112px;
}
.source-panel th {
  font-size: 13px;
  font-weight: 500;
}
.source-panel tbody td {
  height: 56px;
  border-bottom-color: var(--sl-border-soft);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 13px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.source-panel tbody tr:last-child td {
  border-bottom: 0;
}
.source-mobile-label {
  display: none;
}
.stats-no-data {
  padding: 24px;
  text-align: center;
}
@media (max-width: 1100px) {
  .stats-panels {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 820px) {
  .stats-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .stats-metric {
    padding: 12px;
  }
  .stats-metric strong {
    font-size: 21px;
  }
  .stats-panels .stats-panel {
    border-radius: 18px;
  }
  .stats-panel header {
    padding: 12px;
  }
  .channel-content {
    padding: 12px;
  }
  .stats-chart {
    padding: 12px;
  }
  .source-panel table {
    min-width: 0;
  }
  .source-panel thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
  .source-panel tbody,
  .source-panel tr,
  .source-panel td {
    display: block;
  }
  .source-panel tbody tr {
    padding: 12px 14px;
    border-bottom: 1px solid var(--sl-border-default);
  }
  .source-panel tbody tr:last-child {
    border-bottom-color: transparent;
  }
  .source-panel tbody td {
    display: flex;
    height: auto;
    align-items: baseline;
    gap: 10px;
    padding: 3px 0;
    border: 0;
    font-size: 11.5px;
    line-height: 1.4;
  }
  .source-panel tbody td:first-child {
    padding-bottom: 6px;
    padding-right: 30px;
  }
  .source-mobile-label {
    display: block;
    flex: 0 0 76px;
    color: var(--sl-text-subtle);
    font-family: var(--admin-font-family, sans-serif);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
  }
}
</style>
