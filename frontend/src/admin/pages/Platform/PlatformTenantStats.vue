<template>
  <AdminLayout>
    <div class="tenant-stats-page">
      <section class="tenant-stats-surface">
        <div class="admin-page-heading tenant-stats-heading">
          <div class="admin-heading-copy">
            <h1 ref="pageHeading" tabindex="-1">
              {{ t('management.platformStatsTitle') }}
              <span
                v-if="!loading && !error && rows.length"
                class="admin-heading-count"
                >{{ formatNumber(rows.length) }}</span
              >
            </h1>
            <p>
              {{ t('management.platformStatsSubtitle') }}
            </p>
          </div>
          <BaseButton
            variant="outline"
            size="sm"
            :disabled="loading || !!error"
            @click="exportCsv"
          >
            <Download :size="14" aria-hidden="true" />
            {{ t('management.platformStatsExport') }}
          </BaseButton>
        </div>

        <p class="sr-only" role="status">
          {{
            loading
              ? t('common.loading')
              : error
                ? t('management.platformStatsLoadFailed')
                : ''
          }}
        </p>

        <div v-if="error" class="tenant-stats-load-error tenant-stats-empty">
          <span class="tenant-stats-empty-icon tenant-stats-error-icon">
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
              <path d="M12 4 2.5 20h19zM12 10v4M12 17h.01" />
            </svg>
          </span>
          <h2>{{ t('management.platformStatsLoadFailed') }}</h2>
          <p>
            {{
              t(
                error.requestId
                  ? 'management.platformStatsRetryHintWithId'
                  : 'management.platformStatsRetryHint'
              )
            }}
          </p>
          <p v-if="error.requestId" class="tenant-stats-request-id">
            {{ t('serviceError.requestId', { id: error.requestId }) }}
          </p>
          <div class="tenant-stats-error-actions">
            <BaseButton
              class="tenant-stats-empty-action tenant-stats-retry"
              size="sm"
              :aria-disabled="loading"
              @click="fetchStats($event.currentTarget)"
            >
              <svg
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                :class="{ 'motion-safe:animate-spin': loading }"
                aria-hidden="true"
              >
                <path
                  d="M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5"
                />
              </svg>
              {{ t('common.tryAgain') }}
            </BaseButton>
            <RouterLink
              class="tenant-stats-empty-action tenant-stats-outline-action tenant-stats-error-back"
              :to="{ name: 'ManagementPlatformOverview' }"
              :aria-label="t('management.platformStatsBackToOverview')"
              data-ui-button
              data-variant="outline"
            >
              {{ t('common.back') }}
            </RouterLink>
          </div>
        </div>

        <div
          v-else-if="loading"
          class="admin-list-panel tenant-stats-loading"
          aria-busy="true"
          aria-hidden="true"
        >
          <div v-for="row in 7" :key="row" class="tenant-stats-skeleton-row">
            <div
              class="tenant-stats-skeleton-shape tenant-stats-skeleton-avatar"
            />
            <div>
              <div
                class="tenant-stats-skeleton-shape tenant-stats-skeleton-name"
              />
              <div
                class="tenant-stats-skeleton-shape tenant-stats-skeleton-detail"
              />
            </div>
            <div class="tenant-stats-skeleton-shape" />
            <div class="tenant-stats-skeleton-shape" />
          </div>
        </div>

        <div v-else class="tenant-stats-content">
          <div v-if="rows.length" class="tenant-stats-kpis">
            <article
              v-for="card in cards"
              :key="card.key"
              class="tenant-stats-kpi"
              :style="{ '--tenant-stats-kpi-fit': card.fit }"
            >
              <p class="tenant-stats-kpi-label">
                <component :is="card.icon" :size="13" aria-hidden="true" />
                <span>{{ card.label }}</span>
              </p>
              <p
                v-if="card.amounts?.length"
                class="tenant-stats-kpi-value tenant-stats-kpi-costs"
              >
                <span
                  v-for="[currency, amount] in card.amounts"
                  :key="currency"
                  class="tenant-stats-kpi-cost"
                >
                  <span class="tenant-stats-kpi-currency">{{ currency }}</span>
                  <span>{{ amount }}</span>
                </span>
              </p>
              <p
                v-else
                class="tenant-stats-kpi-value"
                :class="{
                  'tenant-stats-kpi-count':
                    card.key === 'runs' || card.key === 'tokens'
                }"
              >
                {{ card.value }}
              </p>
            </article>
          </div>

          <div v-if="highFailureRows.length" class="tenant-stats-warning">
            <AlertTriangle :size="16" aria-hidden="true" />
            <i18n-t
              keypath="management.platformStatsHighFailure"
              scope="global"
              tag="p"
            >
              <template #heading>
                <strong>{{
                  t(
                    'management.platformStatsHighFailureHeading',
                    highFailureRows.length
                  )
                }}</strong>
              </template>
              <template #tenants>
                {{ highFailureNames
                }}<template v-if="moreHighFailureTenants">
                  {{
                    t(
                      'management.platformStatsHighFailureMore',
                      moreHighFailureTenants
                    )
                  }}
                </template>
              </template>
            </i18n-t>
          </div>

          <div class="admin-list-panel tenant-stats-list">
            <div v-if="rows.length" class="admin-list-toolbar">
              <div
                class="admin-status-tabs"
                role="group"
                :aria-label="t('management.memberStatus')"
              >
                <button
                  v-for="segment in segments"
                  :key="segment.value"
                  type="button"
                  :aria-pressed="statusFilter === segment.value"
                  @click="setStatusFilter(segment.value)"
                >
                  <span>{{ segment.label }}</span>
                  <small>{{ formatNumber(segment.count) }}</small>
                </button>
              </div>
              <div class="admin-toolbar-search platform-list-search">
                <Search :size="14" aria-hidden="true" />
                <input
                  ref="searchInput"
                  v-model="search"
                  type="search"
                  :aria-label="t('common.search')"
                  :placeholder="t('management.platformStatsSearch')"
                  @input="page = 1"
                />
                <button
                  v-if="search"
                  type="button"
                  class="platform-list-search-clear"
                  :aria-label="t('lensAdmin.datasourceSearch.clear')"
                  @click="clearSearch"
                >
                  <X :size="14" aria-hidden="true" />
                </button>
              </div>
              <BaseButton
                v-if="search || statusFilter"
                type="button"
                size="sm"
                variant="ghost"
                @click="clearFilters"
              >
                {{ t('management.memberClearFilters') }}
              </BaseButton>
            </div>
            <div class="tenant-stats-table-wrap">
              <table
                v-if="visibleRows.length"
                class="tenant-stats-data w-full divide-y divide-line"
              >
                <colgroup>
                  <col class="tenant-stats-name-col" />
                  <col span="2" class="tenant-stats-wide-col" />
                  <col class="tenant-stats-value-col tenant-stats-runs-col" />
                  <col span="2" class="tenant-stats-token-col" />
                  <col span="3" class="tenant-stats-value-col" />
                  <col class="tenant-stats-running-col" />
                  <col class="tenant-stats-actions-col" />
                </colgroup>
                <thead>
                  <tr>
                    <th class="table-head">
                      {{ t('management.platformTenant') }}
                    </th>
                    <th class="table-head tenant-stats-pair">
                      {{ t('management.statsActiveMembers') }}
                    </th>
                    <th class="table-head tenant-stats-pair">
                      {{ t('management.statsAssistantsData') }}
                    </th>
                    <template
                      v-for="column in sortableColumns"
                      :key="column.key"
                    >
                      <th
                        class="table-head tenant-stats-number-heading"
                        :aria-sort="
                          sortKey === column.key
                            ? sortDir === 'asc'
                              ? 'ascending'
                              : 'descending'
                            : 'none'
                        "
                      >
                        <button
                          type="button"
                          class="tenant-sort"
                          @click="toggleSort(column.key)"
                          @focus="revealSortControl"
                        >
                          {{ t(column.label) }}
                          <span
                            v-if="sortKey === column.key"
                            aria-hidden="true"
                            >{{ sortDir === 'asc' ? '▲' : '▼' }}</span
                          >
                        </button>
                      </th>
                      <th
                        v-if="column.key === 'tokens'"
                        class="table-head tenant-stats-number-heading"
                      >
                        {{ t('management.statsCost') }}
                      </th>
                    </template>
                    <th class="table-head">
                      <span class="sr-only">{{ t('common.actions') }}</span>
                    </th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-line bg-surface">
                  <tr
                    v-for="row in visibleRows"
                    :key="row.uuid"
                    class="hover:bg-line-soft"
                    @click="handleAction('summary', row)"
                  >
                    <td class="px-4 py-3 tenant-stats-identity">
                      <div class="flex items-center gap-3">
                        <span class="tenant-stats-avatar">
                          {{ tenantInitial(row) }}
                        </span>
                        <div class="min-w-0">
                          <button
                            type="button"
                            class="tenant-stats-tenant-link truncate text-left text-sm font-medium text-ink-900"
                            :aria-label="
                              t('management.tenantViewSummary') +
                              ' — ' +
                              row.name
                            "
                            @click.stop="handleAction('summary', row)"
                          >
                            {{ row.name }}
                          </button>
                          <span
                            class="tenant-stats-status"
                            :class="'is-' + publicTenantStatus(row.status)"
                          >
                            {{ tenantStatusLabel(row.status, t) }}
                          </span>
                        </div>
                      </div>
                    </td>
                    <td
                      :data-label="t('management.statsActiveMembers')"
                      class="tenant-stats-pair tenant-stats-secondary px-4 py-3 font-mono text-sm text-ink-700"
                    >
                      {{
                        formatRatio(row.active_member_count, row.member_count)
                      }}
                    </td>
                    <td
                      :data-label="t('management.statsAssistantsData')"
                      class="tenant-stats-pair tenant-stats-secondary px-4 py-3 font-mono text-sm text-ink-700"
                    >
                      {{
                        formatRatio(row.assistant_count, row.datasource_count)
                      }}
                    </td>
                    <td
                      :data-label="t('management.statsRuns')"
                      class="px-4 py-3 text-right font-mono text-sm text-ink-700"
                    >
                      {{ formatNumber(row.run_count) }}
                    </td>
                    <td
                      :data-label="t('management.statsTokens')"
                      class="tenant-stats-secondary px-4 py-3 text-right font-mono text-sm text-ink-700"
                    >
                      {{ formatNumber(row.tokens) }}
                    </td>
                    <td
                      :data-label="t('management.statsCost')"
                      class="tenant-stats-secondary px-4 py-3 text-right font-mono text-sm text-ink-700"
                    >
                      {{ formatCosts(row.costs) }}
                    </td>
                    <td
                      :data-label="t('management.statsFailRate')"
                      class="px-4 py-3 text-right font-mono text-sm"
                      :class="[
                        failureClass(row),
                        { 'tenant-stats-failure-empty': !row.run_count }
                      ]"
                    >
                      {{ formatFailureRate(row) }}
                    </td>
                    <td
                      :data-label="t('management.statsP95')"
                      class="tenant-stats-secondary px-4 py-3 text-right font-mono text-sm text-ink-700"
                    >
                      {{ formatDuration(row.p95_duration_ms) }}
                    </td>
                    <td
                      :data-label="t('management.statsLikeRate')"
                      class="tenant-stats-secondary px-4 py-3 text-right font-mono text-sm text-ink-700"
                    >
                      {{ formatPercent(row.like_rate) }}
                    </td>
                    <td
                      :data-label="t('management.statsRunning')"
                      class="tenant-stats-secondary px-4 py-3 text-right font-mono text-sm text-ink-700"
                    >
                      {{ formatNumber(row.running_count) }}
                    </td>
                    <td class="tenant-stats-mobile-details" @click.stop>
                      <details>
                        <summary>
                          {{ t('management.platformStatsMoreMetrics') }}
                        </summary>
                        <dl>
                          <div>
                            <dt>{{ t('management.statsActiveMembers') }}</dt>
                            <dd>
                              {{
                                formatRatio(
                                  row.active_member_count,
                                  row.member_count
                                )
                              }}
                            </dd>
                          </div>
                          <div>
                            <dt>{{ t('management.statsAssistantsData') }}</dt>
                            <dd>
                              {{
                                formatRatio(
                                  row.assistant_count,
                                  row.datasource_count
                                )
                              }}
                            </dd>
                          </div>
                          <div>
                            <dt>{{ t('management.statsTokens') }}</dt>
                            <dd>{{ formatNumber(row.tokens) }}</dd>
                          </div>
                          <div>
                            <dt>{{ t('management.statsCost') }}</dt>
                            <dd>{{ formatCosts(row.costs) }}</dd>
                          </div>
                          <div>
                            <dt>{{ t('management.statsP95') }}</dt>
                            <dd>{{ formatDuration(row.p95_duration_ms) }}</dd>
                          </div>
                          <div>
                            <dt>{{ t('management.statsLikeRate') }}</dt>
                            <dd>
                              {{ formatPercent(row.like_rate) }}
                            </dd>
                          </div>
                          <div>
                            <dt>{{ t('management.statsRunning') }}</dt>
                            <dd>{{ formatNumber(row.running_count) }}</dd>
                          </div>
                        </dl>
                      </details>
                    </td>
                    <td
                      class="px-4 py-3 text-right tenant-stats-action"
                      @click.stop
                    >
                      <RowActionMenu
                        :label="t('common.moreActions') + ' — ' + row.name"
                        :actions="[
                          {
                            key: 'enter',
                            label: t('management.enterTenant'),
                            disabled: !!startingTenantId
                          },
                          {
                            key: 'summary',
                            label: t('management.tenantViewSummary')
                          }
                        ]"
                        @select="(action) => handleAction(action, row)"
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
              <div v-else class="tenant-stats-empty">
                <span class="tenant-stats-empty-icon">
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
                    <template v-if="rows.length">
                      <circle cx="11" cy="11" r="7" />
                      <path d="m20 20-3.5-3.5" />
                    </template>
                    <path v-else d="M5 20V10M12 20V4M19 20v-7" />
                  </svg>
                </span>
                <h2>
                  {{
                    t(
                      rows.length
                        ? 'management.platformStatsEmpty'
                        : 'management.platformStatsNoData'
                    )
                  }}
                </h2>
                <p v-if="rows.length && searchTerm">
                  {{
                    t('management.platformStatsNoSearchResults', {
                      keyword: searchTerm
                    })
                  }}
                </p>
                <p v-else>
                  {{
                    t(
                      rows.length
                        ? 'management.platformStatsEmptyHint'
                        : 'management.platformStatsNoDataHint'
                    )
                  }}
                </p>
                <BaseButton
                  v-if="rows.length"
                  class="tenant-stats-empty-action tenant-stats-outline-action tenant-stats-clear-filters"
                  variant="outline"
                  size="sm"
                  @click="clearFilters"
                  >{{ t('management.platformStatsClearFilters') }}</BaseButton
                >
                <BaseButton
                  v-else
                  class="tenant-stats-empty-action tenant-stats-create"
                  size="sm"
                  @click="showCreateTenant = true"
                >
                  <Plus :size="14" :stroke-width="1.8" aria-hidden="true" />
                  {{ t('management.createTenant.title') }}
                </BaseButton>
              </div>
            </div>
            <PaginationBar
              v-if="visibleRows.length"
              class="admin-pagination-touch-layout tenant-stats-pagination"
              prototype
              numbered
              :current-page="page"
              :page-size="pageSize"
              :total="filteredRows.length"
              @update:current-page="setPage"
              @update:page-size="setPageSize"
            />
          </div>

          <section class="tenant-stats-metrics admin-metric-definitions">
            <header>
              <h2 id="tenant-stats-metrics-title">
                {{ t('management.statsMetricsTitle') }}
              </h2>
              <p>
                {{
                  t('management.statsMetricsHint', {
                    count: pendingMetricCount
                  })
                }}
              </p>
            </header>
            <table role="table" aria-labelledby="tenant-stats-metrics-title">
              <thead role="rowgroup">
                <tr role="row">
                  <th scope="col" role="columnheader">
                    {{ t('management.statsMetric') }}
                  </th>
                  <th scope="col" role="columnheader">
                    {{ t('management.statsDefinition') }}
                  </th>
                  <th scope="col" role="columnheader">
                    {{ t('management.statsSource') }}
                  </th>
                  <th scope="col" role="columnheader">
                    {{ t('management.statsStatus') }}
                  </th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                <tr v-for="metric in metrics" :key="metric.key" role="row">
                  <th scope="row" role="rowheader">
                    {{ t(metric.name) }}
                  </th>
                  <td role="cell">
                    {{ t(metric.definition) }}
                  </td>
                  <td class="admin-metric-source" role="cell">
                    {{ metric.source }}
                  </td>
                  <td role="cell">
                    <span
                      class="admin-metric-status"
                      :class="{ 'is-pending': !metric.ready }"
                    >
                      {{
                        metric.ready
                          ? t('management.statsReady')
                          : t('management.statsPending')
                      }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </section>
        </div>
      </section>
      <TenantCreateDrawer
        :show="showCreateTenant"
        @close="showCreateTenant = false"
        @created="handleTenantCreated"
      />
      <TenantSummaryDrawer
        :tenant="selectedTenant"
        :starting-tenant-id="startingTenantId"
        :summary-loading="summaryLoading"
        :summary-error="summaryError"
        @close="closeSummary"
        @enter="enterTenant"
        @retry="loadSummary(true)"
      />
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  AlertTriangle,
  Coins,
  Download,
  Layers,
  MessageSquare,
  Plus,
  Search,
  X,
  Zap
} from '@lucide/vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  publicTenantStatus,
  tenantStatusLabel
} from '@/admin/utils/tenantStatus'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import { getPlatformTenantStats, getPlatformTenants } from '@/api/platform'
import { useToast } from '@/composables/useToast'
import { sumTenantCosts } from './tenantStatsCosts'
import { useEnterTenant } from './useEnterTenant'
import TenantCreateDrawer from './TenantCreateDrawer.vue'
import TenantSummaryDrawer from './TenantSummaryDrawer.vue'

const { t, locale } = useI18n()
const { enterTenant, startingTenantId } = useEnterTenant()

const numberFormats = computed(() => {
  const language = locale.value
  return {
    count: new Intl.NumberFormat(language),
    amount: new Intl.NumberFormat(language, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2
    }),
    seconds: new Intl.NumberFormat(language, {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1
    }),
    percent: new Intl.NumberFormat(language, {
      style: 'percent',
      maximumFractionDigits: 2
    })
  }
})

const HIGH_FAILURE_THRESHOLD = 5
const HIGH_FAILURE_NAME_LIMIT = 3
const rows = ref([])
const loading = ref(false)
const error = ref(null)
const search = ref('')
const searchTerm = computed(() => search.value.trim())
const searchInput = ref(null)
const pageHeading = ref(null)
const showCreateTenant = ref(false)
const statusFilter = ref('')
const sortKey = ref('run_count')
const sortDir = ref('desc')
const page = ref(1)
const pageSize = ref(20)
const selectedTenant = ref(null)
const summaryLoading = ref(false)
const summaryError = ref(false)
let summaryRequest = 0

async function handleAction(action, row) {
  if (action === 'enter') return enterTenant(row.uuid)
  if (action === 'summary') {
    await nextTick()
    selectedTenant.value = row
    loadSummary()
  }
}

function closeSummary() {
  summaryRequest++
  selectedTenant.value = null
}

async function loadSummary(retry = false) {
  const uuid = selectedTenant.value?.uuid
  if (!uuid || (retry && summaryLoading.value)) return
  const request = ++summaryRequest
  summaryLoading.value = true
  if (!retry) summaryError.value = false
  try {
    const data = await getPlatformTenants()
    const tenant = data?.results?.find((item) => item.uuid === uuid)
    if (!tenant) throw new Error('Tenant not found')
    if (request === summaryRequest) {
      selectedTenant.value = tenant
      summaryError.value = false
    }
  } catch {
    if (request === summaryRequest) summaryError.value = true
  } finally {
    if (request === summaryRequest) summaryLoading.value = false
  }
}

const sortableColumns = [
  { key: 'run_count', label: 'management.statsRuns' },
  { key: 'tokens', label: 'management.statsTokens' },
  { key: 'fail_rate', label: 'management.statsFailRate' },
  { key: 'p95_duration_ms', label: 'management.statsP95' },
  { key: 'like_rate', label: 'management.statsLikeRate' },
  { key: 'running_count', label: 'management.statsRunning' }
]

const metrics = [
  {
    key: 'runs',
    name: 'management.metricRunsName',
    definition: 'management.metricRunsDefinition',
    source: 'Run.created_at',
    ready: true
  },
  {
    key: 'failure',
    name: 'management.metricFailureName',
    definition: 'management.metricFailureDefinition',
    source: 'Run.status / Run.outcome',
    ready: true
  },
  {
    key: 'duration',
    name: 'management.metricDurationName',
    definition: 'management.metricDurationDefinition',
    source: 'Run.started_at / finished_at',
    ready: true
  },
  {
    key: 'feedback',
    name: 'management.metricFeedbackName',
    definition: 'management.metricFeedbackDefinition',
    source: 'Run.feedback',
    ready: true
  },
  {
    key: 'tokens',
    name: 'management.metricTokensName',
    definition: 'management.metricTokensDefinition',
    source: 'LLMUsage / LLMUsageScope',
    ready: true
  },
  {
    key: 'active',
    name: 'management.metricActiveName',
    definition: 'management.metricActiveDefinition',
    source: 'Run / Session.user',
    ready: true
  },
  {
    key: 'storage',
    name: 'management.metricStorageName',
    definition: 'management.metricStorageDefinition',
    source: 'LensNode.last_metrics',
    ready: false
  },
  {
    key: 'keyusage',
    name: 'management.metricKeyUsageName',
    definition: 'management.metricKeyUsageDefinition',
    source: 'TenantApiKey.last_used_at / TenantApiKeyCall',
    ready: true
  }
]
const pendingMetricCount = metrics.filter((metric) => !metric.ready).length

const cards = computed(() => {
  const activeTenants = rows.value.filter(
    (row) => row.status === 'active'
  ).length
  const runs = rows.value.reduce((total, row) => total + row.run_count, 0)
  const tokens = rows.value.reduce((total, row) => total + row.tokens, 0)
  const runCount = formatNumber(runs)
  const tokenCount = formatNumber(tokens)
  const amounts = Object.entries(sumTenantCosts(rows.value)).map(
    ([currency, amount]) => [currency, formatAmount(amount)]
  )
  return [
    {
      key: 'tenants',
      icon: Layers,
      label: t('management.platformStatsActiveTenants'),
      value: formatRatio(activeTenants, rows.value.length)
    },
    {
      key: 'runs',
      icon: MessageSquare,
      label: t('management.platformRuns7d'),
      value: runCount,
      fit: metricWidthInEm(runCount)
    },
    {
      key: 'tokens',
      icon: Zap,
      label: t('management.platformTokens7d'),
      value: tokenCount,
      fit: metricWidthInEm(tokenCount)
    },
    {
      key: 'costs',
      icon: Coins,
      label: t('platformOverview.modelCosts'),
      amounts,
      fit:
        amounts.length <= 2
          ? amounts.reduce(
              (sum, [, amount]) => sum + metricWidthInEm(amount),
              0
            )
          : undefined,
      value: '—'
    }
  ]
})

const highFailureRows = computed(() => rows.value.filter(hasHighFailureRate))

const highFailureNames = computed(() =>
  new Intl.ListFormat(locale.value).format(
    highFailureRows.value
      .slice(0, HIGH_FAILURE_NAME_LIMIT)
      .map((row) => row.name)
  )
)
const moreHighFailureTenants = computed(() =>
  Math.max(0, highFailureRows.value.length - HIGH_FAILURE_NAME_LIMIT)
)

const segments = computed(() => [
  { value: '', label: t('common.all'), count: rows.value.length },
  {
    value: 'active',
    label: t('management.tenantActive'),
    count: rows.value.filter((row) => row.status === 'active').length
  },
  {
    value: 'pending',
    label: t('management.tenantPending'),
    count: rows.value.filter((row) => row.status === 'pending').length
  },
  {
    value: 'suspended',
    label: t('management.tenantSuspended'),
    count: rows.value.filter((row) => row.status === 'suspended').length
  }
])

const filteredRows = computed(() => {
  const keyword = searchTerm.value.toLowerCase()
  const filtered = rows.value.filter((row) => {
    if (statusFilter.value && row.status !== statusFilter.value) return false
    if (!keyword) return true
    return (
      row.name.toLowerCase().includes(keyword) ||
      row.slug.toLowerCase().includes(keyword)
    )
  })
  const multiplier = sortDir.value === 'asc' ? 1 : -1
  const key = sortKey.value
  const sortValue = key === 'fail_rate' ? failureRateValue : (row) => row[key]
  return [...filtered].sort((left, right) => {
    const leftValue = sortValue(left) ?? -1
    const rightValue = sortValue(right) ?? -1
    if (leftValue === rightValue) return left.name.localeCompare(right.name)
    return leftValue > rightValue ? multiplier : -multiplier
  })
})
const visibleRows = computed(() =>
  filteredRows.value.slice(
    (page.value - 1) * pageSize.value,
    page.value * pageSize.value
  )
)

function setStatusFilter(value) {
  statusFilter.value = value
  page.value = 1
}

function clearSearch() {
  search.value = ''
  page.value = 1
  searchInput.value?.focus()
}

function clearFilters() {
  clearSearch()
  statusFilter.value = ''
}

async function setPage(value) {
  const focused = document.activeElement
  const nav = focused?.closest('.tenant-stats-pagination .admin-page-nav')
  page.value = value
  if (!nav) return

  await nextTick()
  if (
    focused.disabled &&
    [focused, document.body].includes(document.activeElement)
  ) {
    nav.querySelector('[aria-current="page"]')?.focus()
  } else if (focused === document.activeElement) {
    focused.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
}

async function setPageSize(value) {
  const focused = document.activeElement
  pageSize.value = value
  page.value = 1
  await nextTick()
  if (
    focused === document.activeElement &&
    focused?.matches('.tenant-stats-pagination [role="combobox"]')
  ) {
    focused.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
}

function tenantInitial(row) {
  return (row.name || row.slug || 'T').trim().charAt(0).toUpperCase()
}

function hasHighFailureRate(row) {
  return (
    row.run_count > 0 &&
    row.failed_count * 100 >= row.run_count * HIGH_FAILURE_THRESHOLD
  )
}

function failureRateValue(row) {
  if (row.fail_rate !== HIGH_FAILURE_THRESHOLD || !row.run_count)
    return row.fail_rate
  const exactRate = (row.failed_count * 100) / row.run_count
  return exactRate < HIGH_FAILURE_THRESHOLD ? exactRate : row.fail_rate
}

function failureClass(row) {
  if (hasHighFailureRate(row)) return 'font-semibold text-danger-700'
  return 'text-ink-700'
}

function formatFailureRate(row) {
  if (!row.run_count) return '—'
  const rate = failureRateValue(row)
  if (rate === row.fail_rate) return formatPercent(rate)
  const rounded = Number(rate.toFixed(2))
  return rounded < HIGH_FAILURE_THRESHOLD
    ? formatPercent(rounded)
    : `<${formatPercent(HIGH_FAILURE_THRESHOLD)}`
}

function formatNumber(value) {
  return numberFormats.value.count.format(value || 0)
}

function formatRatio(part, total) {
  return `${formatNumber(part)} / ${formatNumber(total)}`
}

function formatAmount(value) {
  return numberFormats.value.amount.format(value)
}

function metricWidthInEm(value) {
  // Estimate tabular digits and separators; actual text can still wrap.
  return [...value].reduce(
    (width, char) => width + (/[.,\s]/.test(char) ? 0.25 : 0.62),
    0
  )
}

function formatPercent(value) {
  return value == null ? '—' : numberFormats.value.percent.format(value / 100)
}

function formatCosts(costs, format = formatAmount) {
  const entries = Object.entries(costs || {})
  if (!entries.length) return '—'
  return entries
    .map(([currency, value]) => `${currency} ${format(value)}`)
    .join(' / ')
}

function formatDuration(value) {
  if (value == null) return '—'
  if (value < 1000) return `${formatNumber(value)} ms`
  return `${numberFormats.value.seconds.format(value / 1000)} s`
}

function toggleSort(key) {
  page.value = 1
  if (sortKey.value === key) {
    sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
    return
  }
  sortKey.value = key
  sortDir.value = 'desc'
}

function revealSortControl(event) {
  event.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

function exportCsv() {
  const header = [
    'tenant',
    'status',
    'active_members',
    'members',
    'assistants',
    'datasources',
    'runs',
    'tokens',
    'costs',
    'fail_rate',
    'p95_duration_ms',
    'like_rate',
    'running'
  ]
  const lines = filteredRows.value.map((row) => [
    row.name,
    row.status,
    row.active_member_count,
    row.member_count,
    row.assistant_count,
    row.datasource_count,
    row.run_count,
    row.tokens,
    formatCosts(row.costs, (value) => value.toFixed(2)),
    row.fail_rate ?? '',
    row.p95_duration_ms ?? '',
    row.like_rate ?? '',
    row.running_count
  ])
  const csv = [header, ...lines]
    .map((line) =>
      line
        .map((value) => {
          let text = String(value ?? '')
          if (/^[\s]*[=+\-@\t\r]/.test(text)) text = `'${text}`
          return `"${text.replaceAll('"', '""')}"`
        })
        .join(',')
    )
    .join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'tenant-stats.csv'
  link.click()
  URL.revokeObjectURL(url)
}

async function fetchStats(retryButton) {
  if (loading.value) return
  loading.value = true
  let restoreFocus = false
  try {
    const data = await getPlatformTenantStats({ days: 7 })
    restoreFocus = retryButton && document.activeElement === retryButton
    rows.value = data?.results || []
    page.value = 1
    error.value = null
  } catch (err) {
    const { status, headers } = err?.response || {}
    const id = headers?.['x-request-id']
    error.value = {
      requestId:
        Number.isInteger(status) &&
        status >= 500 &&
        status < 600 &&
        typeof id === 'string' &&
        /^[0-9a-f]{32}$/.test(id)
          ? id
          : ''
    }
  } finally {
    loading.value = false
  }
  if (restoreFocus) {
    await nextTick()
    if (document.activeElement === document.body)
      pageHeading.value?.focus({ preventScroll: true })
  }
}

async function handleTenantCreated(result, setupMode) {
  showCreateTenant.value = false
  const { showSuccess, showError } = useToast()
  const options = { placement: 'bottom' }
  if (result.invitation_delivered)
    showSuccess(t('management.createTenant.created'), undefined, options)
  else
    showError(t('management.createTenant.deliveryFailed'), undefined, options)

  await fetchStats()
  if (setupMode === 'proxy') await enterTenant(result.tenant?.uuid)
  await nextTick()
  if (document.activeElement === document.body)
    pageHeading.value?.focus({ preventScroll: true })
}

onMounted(fetchStats)
</script>

<style scoped>
.tenant-stats-page,
.tenant-stats-content {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.tenant-stats-surface {
  display: contents;
}
.tenant-stats-heading {
  flex-wrap: wrap;
}
.tenant-stats-heading > button[data-variant='outline'] {
  flex: none;
  gap: 6px;
  margin-inline-start: auto;
  background: var(--sl-bg-surface);
  white-space: nowrap;
}
.tenant-stats-heading > button[data-variant='outline']:hover {
  background: var(--sl-bg-hover);
}
.tenant-stats-kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  container-type: inline-size;
}
.tenant-stats-kpi {
  --tenant-stats-kpi-value-size: 26px;
  --tenant-stats-kpi-multi-size: 24px;
  min-width: 0;
  padding: 18px clamp(8px, calc(3cqi - 6px), 20px);
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
  container-type: inline-size;
}
.tenant-stats-kpi-label {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
}
.tenant-stats-kpi-label svg {
  flex: none;
}
.tenant-stats-kpi-label span {
  min-width: 0;
  overflow-wrap: anywhere;
}
.tenant-stats-kpi-value {
  margin-top: 8px;
  overflow-wrap: anywhere;
  color: var(--sl-text-primary);
  font-size: var(--tenant-stats-kpi-value-size);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.03em;
  line-height: 1;
}
.tenant-stats-kpi-count {
  font-size: clamp(
    16px,
    min(18cqi, calc(100cqi / var(--tenant-stats-kpi-fit))),
    var(--tenant-stats-kpi-value-size)
  );
}
.tenant-stats-kpi-costs {
  --tenant-stats-cost-gaps: 4px;
  --tenant-stats-code-min-width: 22px;
  --tenant-stats-code-width-em: 1.09;
  --tenant-stats-cost-fit: min(
    calc(
      (
          100cqi - var(--tenant-stats-cost-gaps) -
            var(--tenant-stats-code-min-width)
        ) /
        var(--tenant-stats-kpi-fit)
    ),
    calc(
      (100cqi - var(--tenant-stats-cost-gaps)) /
        (var(--tenant-stats-kpi-fit) + var(--tenant-stats-code-width-em))
    )
  );
  display: flex;
  flex-wrap: wrap;
  gap: 3px 8px;
}
.tenant-stats-kpi-costs:has(> span:only-child) {
  font-size: clamp(
    16px,
    min(18cqi, var(--tenant-stats-cost-fit)),
    var(--tenant-stats-kpi-value-size)
  );
}
.tenant-stats-kpi-costs:has(> span + span) {
  font-size: clamp(16px, 13cqi, var(--tenant-stats-kpi-multi-size));
}
@container (width >= 175px) {
  .tenant-stats-kpi-costs:has(> span:nth-child(2):last-child) {
    --tenant-stats-cost-gaps: 16px;
    --tenant-stats-code-min-width: 44px;
    --tenant-stats-code-width-em: 2.18;
    font-size: clamp(
      16px,
      min(13cqi, var(--tenant-stats-cost-fit)),
      var(--tenant-stats-kpi-multi-size)
    );
  }
}
.tenant-stats-kpi-cost {
  display: inline-flex;
  max-width: 100%;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 4px;
}
.tenant-stats-kpi-cost > span {
  min-width: 0;
}
.tenant-stats-kpi-currency {
  font-size: max(10px, 0.5em);
  letter-spacing: 0;
}
@media (min-width: 821px) {
  @container (width < 96px) {
    .tenant-stats-kpi-cost {
      column-gap: 1px;
    }
    .tenant-stats-kpi-costs:has(> span:nth-child(2):last-child) {
      line-height: 1.2;
    }
  }
}
.tenant-stats-metrics {
  --tenant-metric-ready: #1fa56f;
  --tenant-metric-pending: #d4503f;
}
:global(:root[data-theme='dark'] .tenant-stats-metrics) {
  --tenant-metric-ready: #49d39a;
  --tenant-metric-pending: #f2806f;
}
.tenant-stats-metrics .admin-metric-status {
  display: inline-flex;
  max-width: 100%;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}
.tenant-stats-metrics .admin-metric-status::before {
  background: var(--tenant-metric-ready);
}
.tenant-stats-metrics .admin-metric-status.is-pending::before {
  background: var(--tenant-metric-pending);
}
@media (max-width: 820px) {
  .tenant-stats-metrics .admin-metric-status {
    font-size: 12px;
  }
}
.tenant-stats-list {
  container: tenant-stats / inline-size;
}
.tenant-stats-list .tenant-stats-pagination {
  padding-block: 9px;
}
.tenant-stats-pagination :deep(.admin-page-button:focus) {
  display: inline-flex;
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .tenant-stats-list .tenant-stats-pagination {
    padding-block: 4px;
  }
  .tenant-stats-pagination :deep(.admin-page-button),
  .tenant-stats-pagination :deep([role='combobox']) {
    min-width: 44px;
    min-height: 44px;
  }
  @container tenant-stats (width <= 580px) {
    .tenant-stats-pagination :deep(.admin-page-distant:not(:focus)),
    .tenant-stats-pagination :deep(.admin-page-ellipsis) {
      display: none;
    }
  }
}
@media (max-width: 820px) {
  .tenant-stats-list .tenant-stats-pagination {
    padding-block: 2px;
  }
}
@container tenant-stats (width <= 580px) {
  .tenant-stats-pagination {
    gap: 4px 8px;
  }
  .tenant-stats-pagination :deep(.admin-page-size-full) {
    display: none;
  }
  .tenant-stats-pagination :deep(.admin-page-size-compact) {
    display: inline;
  }
  .tenant-stats-pagination :deep([role='combobox']) {
    padding-inline: 5px 16px;
  }
  .tenant-stats-pagination :deep([role='combobox'] > svg) {
    inset-inline-end: 3px;
    width: 12px;
    height: 12px;
  }
}
@container tenant-stats (width <= 400px) {
  .tenant-stats-pagination
    :deep(
      .admin-page-button:not(:first-child, :last-child, [aria-current], :focus)
    ) {
    display: none;
  }
}
@container tenant-stats (width <= 330px) {
  .tenant-stats-pagination {
    column-gap: 4px;
    padding-inline: 10px;
  }
}
.tenant-stats-list .admin-status-tabs {
  gap: 2px;
}
.tenant-stats-list .admin-status-tabs button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  font-size: 12px;
  line-height: 1;
}
.tenant-stats-list .admin-status-tabs small {
  margin-left: 0;
  font-variant-numeric: tabular-nums;
}
.tenant-stats-list .admin-toolbar-search {
  gap: 7px;
  min-width: 0;
  padding-inline: 14px;
}
.tenant-stats-list .admin-toolbar-search > svg {
  flex: none;
}
.tenant-stats-list .admin-toolbar-search input {
  padding: 0;
}
.tenant-stats-warning {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgba(212, 80, 63, 0.22);
  border-radius: 14px;
  background: #fdeceb;
  color: #d4503f;
  font-size: 12.5px;
  line-height: 1.55;
}
.tenant-stats-warning p {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
  color: #a73729;
}
.tenant-stats-warning svg {
  flex: none;
  margin-top: 2px;
}
.tenant-stats-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.tenant-stats-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.tenant-stats-load-error {
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.tenant-stats-error-icon {
  background: #fdeceb;
  color: #d4503f;
}
:global(:root[data-theme='dark'] .tenant-stats-error-icon) {
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
}
.tenant-stats-load-error .tenant-stats-request-id {
  max-width: 100%;
  color: var(--sl-text-muted);
  font:
    400 11px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.tenant-stats-error-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}
.tenant-stats-error-back {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid;
}
.tenant-stats-retry[aria-disabled='true'] {
  cursor: wait;
}
.tenant-stats-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
}
.tenant-stats-skeleton-shape {
  height: 14px;
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
}
.tenant-stats-skeleton-avatar {
  height: 30px;
  border-radius: 6px;
}
.tenant-stats-skeleton-name {
  width: 60%;
  height: 12px;
  margin-bottom: 6px;
}
.tenant-stats-skeleton-detail {
  width: 35%;
  height: 9px;
}
@media (prefers-reduced-motion: no-preference) {
  .tenant-stats-skeleton-shape {
    animation: tenant-stats-shimmer 1.3s linear infinite;
  }
}
@keyframes tenant-stats-shimmer {
  to {
    background-position: -200% 0;
  }
}
@media (max-width: 820px) {
  .tenant-stats-load-error {
    border-radius: 18px;
  }
}
.tenant-stats-empty h2 {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.tenant-stats-empty p {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.tenant-stats-empty-action {
  height: 36px;
  gap: 6px;
  margin-top: 4px;
  padding: 0 18px;
  line-height: 1;
  letter-spacing: normal;
}
.tenant-stats-empty .tenant-stats-outline-action {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
}
.tenant-stats-empty .tenant-stats-empty-action[data-variant='primary'] {
  color: #0f1530;
}
.tenant-stats-empty .tenant-stats-retry[data-variant='primary'] {
  --tenant-stats-retry-bg: linear-gradient(180deg, #7c99f8, #6384f4);
  background: var(--tenant-stats-retry-bg);
}
:global(
  :root[data-theme='dark']
    .tenant-stats-empty
    .tenant-stats-retry[data-variant='primary']
) {
  --tenant-stats-retry-bg: #849df7;
  border-color: transparent;
  box-shadow: none;
}
@media (hover: hover) {
  .tenant-stats-empty .tenant-stats-create[data-variant='primary']:hover {
    background: #6384f4;
  }
  :global(
    :root[data-theme='dark']
      .tenant-stats-empty
      .tenant-stats-create[data-variant='primary']:hover
  ) {
    background: #849df7;
    filter: brightness(1.08);
  }
  .tenant-stats-empty .tenant-stats-retry[data-variant='primary']:hover {
    background: var(--tenant-stats-retry-bg);
    filter: brightness(1.08);
  }
  .tenant-stats-empty
    .tenant-stats-outline-action[data-variant='outline']:hover {
    color: var(--sl-text-secondary);
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .tenant-stats-empty-action {
    position: relative;
  }
  .tenant-stats-empty-action::after {
    position: absolute;
    inset: -5px 0;
    content: '';
  }
}
:global(:root[data-theme='dark'] .tenant-stats-warning),
:global(:root[data-theme='dark'] .tenant-stats-error) {
  border-color: rgba(242, 128, 111, 0.3);
  background: rgba(242, 128, 111, 0.14);
  color: #f2806f;
}
:global(:root[data-theme='dark'] .tenant-stats-warning) {
  border-color: rgba(242, 128, 111, 0.22);
}
:global(:root[data-theme='dark'] .tenant-stats-warning p) {
  color: inherit;
}
.tenant-stats-table-wrap {
  overflow-x: auto;
}
.tenant-stats-mobile-details {
  display: none;
}
.tenant-stats-data tbody td[data-label] {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  line-height: 1.4;
}
.tenant-stats-data tbody td[data-label]:not(.text-danger-700) {
  color: var(--sl-text-muted);
}
.tenant-stats-avatar {
  display: grid;
  flex: 0 0 34px;
  height: 34px;
  place-items: center;
  border-radius: 8px;
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
  font-weight: 600;
}
.tenant-stats-list tbody tr {
  cursor: pointer;
}
.tenant-stats-tenant-link {
  display: block;
  max-width: 100%;
  overflow-wrap: anywhere;
  white-space: normal;
}
.tenant-stats-tenant-link:hover {
  color: var(--sl-brand-strong);
}
.tenant-stats-tenant-link:focus-visible {
  border-radius: 6px;
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
.tenant-stats-status {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-secondary);
  font-size: 12px;
}
.tenant-stats-status::before {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: #18a76b;
  content: '';
}
.tenant-stats-status.is-pending::before {
  background: #d28a0b;
}
.tenant-stats-status.is-suspended::before {
  background: #8d9099;
}
.tenant-stats-list td:last-child button {
  white-space: nowrap;
}
@media (hover: hover) and (min-width: 821px) {
  .tenant-stats-action :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 0.12s;
  }
  .tenant-stats-list tr:hover :deep(.row-action-menu),
  .tenant-stats-list tr:focus-within :deep(.row-action-menu),
  .tenant-stats-action :deep(.row-action-menu-open) {
    opacity: 1;
  }
}
.tenant-stats-list th {
  line-height: 1.3;
  white-space: normal;
}
.tenant-sort {
  display: inline-block;
  max-width: 100%;
  text-align: inherit;
}
.tenant-sort span {
  margin-inline-start: 4px;
  font-size: 10px;
}
@media (min-width: 821px) {
  .tenant-stats-list {
    --tenant-stats-action-width: calc(var(--sl-dropdown-height) + 18px);
  }
  .tenant-stats-table-wrap {
    scroll-padding-inline: 224px calc(var(--tenant-stats-action-width) + 4px);
  }
  .tenant-stats-list .tenant-stats-data {
    min-width: 1080px;
    table-layout: fixed;
    border-collapse: separate;
    border-spacing: 0;
  }
  .tenant-stats-wide-col {
    width: clamp(100px, 9.3cqi, 116px);
  }
  .tenant-stats-value-col {
    width: clamp(88px, 7.7cqi, 96px);
  }
  .tenant-stats-token-col {
    width: clamp(96px, 8.5cqi, 106px);
  }
  .tenant-stats-running-col {
    width: clamp(78px, 6.9cqi, 86px);
  }
  .tenant-stats-actions-col {
    width: var(--tenant-stats-action-width);
  }
  .tenant-stats-data th {
    border-bottom: 1px solid var(--sl-border-default);
  }
  .tenant-stats-data th:not(:first-child, :last-child) {
    padding-inline: 4px;
  }
  .tenant-stats-data .tenant-stats-pair {
    text-align: center;
  }
  .tenant-stats-data th.tenant-stats-number-heading {
    padding-inline-end: 8px;
    text-align: right;
  }
  .tenant-stats-action :deep(.row-action-menu) {
    vertical-align: middle;
  }
  .tenant-stats-data :is(th, td) {
    overflow-wrap: anywhere;
  }
  .tenant-stats-data
    :is(th:first-child, th:last-child, td:first-child, td:last-child) {
    position: sticky;
    z-index: 1;
  }
  .tenant-stats-data :is(th:first-child, th:last-child) {
    background: var(--sl-bg-surface);
  }
  .tenant-stats-data :is(td:first-child, td:last-child) {
    background: inherit;
  }
  .tenant-stats-data :is(th:first-child, td:first-child) {
    inset-inline-start: 0;
  }
  .tenant-stats-data :is(th:last-child, td:last-child) {
    inset-inline-end: 0;
    padding-inline: 8px 10px;
  }
  .tenant-stats-data tbody tr {
    background: var(--sl-bg-surface);
  }
  .tenant-stats-data tbody tr:hover {
    background: var(--sl-bg-hover);
  }
  .tenant-stats-avatar {
    font-size: 15px;
    font-weight: 700;
  }
  .tenant-stats-tenant-link {
    font-weight: 600;
    line-height: 1.3;
  }
  .tenant-stats-status {
    margin-top: 3px;
    line-height: 1.2;
  }
  @container (width < 1080px) {
    .tenant-stats-data :is(th:first-child, td:first-child) {
      box-shadow: 1px 0 var(--sl-border-soft);
    }
    .tenant-stats-data :is(th:last-child, td:last-child) {
      box-shadow: -1px 0 var(--sl-border-soft);
    }
    .tenant-stats-action :deep(.row-action-menu) {
      opacity: 1;
    }
  }
  @container (max-width: 720px) {
    .tenant-stats-list .tenant-stats-data {
      min-width: 998px;
    }
    .tenant-stats-wide-col {
      width: 86px;
    }
    .tenant-stats-runs-col {
      width: 68px;
    }
    .tenant-stats-table-wrap {
      scroll-padding-inline-start: 180px;
    }
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .tenant-stats-list .admin-toolbar-search,
  .tenant-stats-list .admin-status-tabs button,
  .tenant-stats-list .admin-list-toolbar > button {
    min-height: 44px;
  }
}
@media (max-width: 820px) {
  .tenant-stats-heading {
    gap: 10px;
  }
  .tenant-stats-heading p {
    margin-top: 2px;
  }
  .tenant-stats-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .tenant-stats-kpi {
    --tenant-stats-kpi-value-size: 21px;
    --tenant-stats-kpi-multi-size: 18px;
    padding: 12px;
    border-radius: 18px;
  }
  .tenant-stats-list .admin-status-tabs {
    flex-wrap: wrap;
    overflow: visible;
  }
  .tenant-stats-list .admin-status-tabs button {
    flex: 1 0 auto;
    min-width: 44px;
    padding-inline: 6px;
  }
  .tenant-stats-list table,
  .tenant-stats-list tbody,
  .tenant-stats-list tr,
  .tenant-stats-list td {
    display: block;
    min-width: 0;
  }
  .tenant-stats-list colgroup,
  .tenant-stats-list thead {
    display: none;
  }
  .tenant-stats-list .tenant-stats-data tbody tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 44px;
    padding: 12px 14px 5px;
    border-top: 0;
    border-bottom: 1px solid var(--sl-border-default);
  }
  .tenant-stats-list tbody td,
  .tenant-stats-list tbody td:first-child,
  .tenant-stats-list tbody td:last-child {
    height: auto;
    padding: 3px 0;
    border: 0;
    grid-column: 1 / -1;
    text-align: left;
  }
  .tenant-stats-list tbody td[data-label]:not(.tenant-stats-secondary) {
    display: flex;
    align-items: baseline;
    gap: 10px;
    overflow-wrap: anywhere;
    font-size: 11.5px;
  }
  .tenant-stats-list tbody td[data-label].tenant-stats-failure-empty {
    font: 400 12px/1.4 var(--admin-font-family);
  }
  .tenant-stats-list td[data-label]::before {
    flex: 0 0 76px;
    color: var(--sl-text-subtle);
    content: attr(data-label);
    font: 500 11px/1.5 var(--admin-font-family);
  }
  .tenant-stats-list tbody td.tenant-stats-identity {
    padding-bottom: 6px;
  }
  .tenant-stats-identity > div {
    gap: 10px;
  }
  .tenant-stats-avatar {
    flex-basis: 30px;
    height: 30px;
    font-size: 15px;
    font-weight: 700;
  }
  .tenant-stats-tenant-link {
    font-size: 13px;
    font-weight: 600;
    line-height: 1.3;
  }
  .tenant-stats-status {
    margin-top: 2px;
    font-weight: 500;
    line-height: 1.05;
  }
  .tenant-stats-list tbody td.tenant-stats-secondary {
    display: none;
  }
  .tenant-stats-list tbody td.tenant-stats-mobile-details {
    display: block;
    grid-row: 4;
    padding-block: 0;
  }
  .tenant-stats-mobile-details summary {
    min-height: 44px;
    margin-inline-end: 44px;
    padding: 10px 0;
    color: var(--sl-brand-strong);
    cursor: pointer;
  }
  .tenant-stats-mobile-details dl > div {
    display: flex;
    gap: 12px;
    padding: 4px 0;
  }
  .tenant-stats-mobile-details dt {
    flex: 0 0 120px;
    color: var(--sl-text-subtle);
  }
  .tenant-stats-mobile-details dd {
    min-width: 0;
    overflow-wrap: anywhere;
    font-family: var(--font-mono, monospace);
  }
  .tenant-stats-list tbody td.tenant-stats-action {
    grid-column: 2;
    grid-row: 4;
    align-self: start;
    padding-block: 0;
    text-align: right;
  }
  /* Align the glyph with the prototype's 28px button inside the 44px target. */
  .tenant-stats-action :deep(.row-action-trigger svg) {
    position: relative;
    inset-block-start: -2px;
    inset-inline-start: 8px;
    inline-size: 15px;
    block-size: 15px;
    rotate: 90deg;
    stroke-width: 1.8px;
  }
  .tenant-stats-action :deep(.row-action-trigger circle) {
    r: 1.2px;
  }
}
@media (max-width: 480px) {
  .tenant-stats-list .admin-status-tabs button {
    flex-direction: column;
    gap: 3px;
  }
}
@media (max-width: 820px) and (pointer: fine) {
  .tenant-stats-list .admin-toolbar-search {
    height: 36px;
    min-height: 0;
  }
  .tenant-stats-list .platform-list-search-clear {
    height: 34px;
  }
  .tenant-stats-list .admin-status-tabs {
    min-width: 272px;
  }
  .tenant-stats-list .admin-status-tabs button {
    height: 28px;
    min-height: 0;
  }
}
@media (max-width: 480px) and (pointer: fine) {
  .tenant-stats-list .admin-status-tabs {
    flex: 1 1 0;
    min-width: 0;
    max-width: min(272px, 100%);
  }
}
</style>
