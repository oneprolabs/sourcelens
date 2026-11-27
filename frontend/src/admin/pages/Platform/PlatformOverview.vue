<template>
  <AdminLayout>
    <div class="platform-overview">
      <header class="admin-page-heading platform-overview-heading">
        <div class="admin-heading-copy">
          <h1>{{ t('management.platformOverviewTitle') }}</h1>
          <p>{{ t('management.platformOverviewSubtitle') }}</p>
        </div>
        <div class="platform-overview-actions">
          <BaseButton
            variant="outline"
            size="sm"
            :loading="loading"
            @click="fetchOverview"
          >
            {{ t('common.refresh') }}
          </BaseButton>
          <p
            v-if="!loading && !error && overview?.generated_at"
            class="text-xs text-ink-500"
          >
            {{ t('platformOverview.generatedAt') }}
            {{ formatDate(overview.generated_at) }}
          </p>
        </div>
      </header>

      <div class="platform-overview-data-note">
        <Info :size="16" aria-hidden="true" />
        <p>{{ t('platformOverview.dataNote') }}</p>
      </div>

      <div v-if="loading && !error" role="status" class="overview-loading">
        <span class="sr-only">{{ t('common.loading') }}</span>
        <div class="overview-loading-cards" aria-hidden="true">
          <div v-for="index in 4" :key="index" class="overview-loading-card">
            <div class="overview-skeleton overview-skeleton-label" />
            <div class="overview-skeleton overview-skeleton-value" />
            <div class="overview-skeleton overview-skeleton-caption" />
          </div>
        </div>
        <div class="overview-loading-chart" aria-hidden="true">
          <div class="overview-skeleton overview-skeleton-chart-label" />
          <div class="overview-skeleton overview-skeleton-chart" />
        </div>
      </div>

      <div v-else-if="error" class="platform-overview-load-error">
        <ListResultState
          error
          :error-message="
            error === t('management.platformOverviewLoadFailed')
              ? t('management.platformOverviewRetryHint')
              : error
          "
          @retry="fetchOverview"
        />
      </div>

      <div v-else class="platform-overview-content">
        <div v-if="overview" class="platform-overview-kpis">
          <article
            v-for="card in cards"
            :key="card.key"
            class="platform-overview-kpi"
          >
            <p class="platform-overview-kpi-label">
              <component
                :is="
                  {
                    tenants: Layers,
                    runs: MessageSquare,
                    tokens: Zap,
                    costs: BarChart3,
                    nodes: Server
                  }[card.key]
                "
                :size="13"
                aria-hidden="true"
              />
              {{ card.label }}
            </p>
            <p class="platform-overview-kpi-value">
              {{ card.value }}
            </p>
            <p v-if="card.hint" class="mt-1 text-xs text-ink-500">
              {{ card.hint }}
            </p>
            <p v-if="card.change != null" class="mt-1 text-xs text-ink-600">
              {{ card.change > 0 ? '↑ +' : card.change < 0 ? '↓ ' : ''
              }}{{ card.change }}%
              {{ t('platformOverview.previousWeek') }}
            </p>
          </article>
        </div>

        <PlatformOverviewActivity v-if="overview" :overview="overview" />

        <PlatformOverviewMetricDefinitions
          v-if="overview"
          :overview="overview"
        />

        <section
          v-if="overview"
          class="platform-overview-audit overflow-x-auto border border-line bg-surface"
        >
          <div
            class="flex items-center justify-between border-b border-line px-5 py-3"
          >
            <div>
              <h2 class="text-sm font-semibold text-ink-900">
                {{ t('management.platformRecentAudit') }}
              </h2>
              <p class="mt-1 text-xs text-ink-500">
                {{ t('management.platformRecentAuditHint') }}
              </p>
            </div>
            <router-link
              to="/management/platform/audit"
              class="text-sm font-medium text-brand-700 hover:text-brand-800"
            >
              {{ t('common.viewMore') }}
            </router-link>
          </div>
          <div
            v-if="!overview?.recent_audit?.length"
            class="px-5 py-8 text-center text-sm text-ink-500"
          >
            {{ t('management.platformNoAudit') }}
          </div>
          <table v-else class="w-full min-w-[600px] divide-y divide-line">
            <thead class="bg-surface-sunken">
              <tr>
                <th class="table-head">{{ t('management.auditTime') }}</th>
                <th class="table-head">{{ t('management.auditAction') }}</th>
                <th class="table-head">
                  {{ t('management.platformTenant') }}
                </th>
                <th class="table-head">{{ t('management.auditActor') }}</th>
                <th class="table-head">{{ t('management.auditResult') }}</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-line">
              <tr v-for="row in overview.recent_audit" :key="row.uuid">
                <td class="px-4 py-3 text-sm text-ink-500">
                  {{ formatDate(row.created_at) }}
                </td>
                <td class="px-4 py-3 text-sm font-medium text-ink-800">
                  {{ actionLabel(row.action) }}
                </td>
                <td class="px-4 py-3 text-sm text-ink-600">
                  {{ row.tenant?.name || '—' }}
                </td>
                <td class="px-4 py-3 text-sm text-ink-600">
                  {{ row.actor }}
                </td>
                <td class="px-4 py-3 text-sm">
                  <span
                    :class="
                      row.result === 'success'
                        ? 'text-success-700'
                        : row.result === 'failed' || row.result === 'denied'
                          ? 'text-danger-700'
                          : 'text-ink-500'
                    "
                  >
                    {{ resultLabel(row.result) }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      </div>
    </div>
  </AdminLayout>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  BarChart3,
  Info,
  Layers,
  MessageSquare,
  Server,
  Zap
} from '@lucide/vue'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import { getPlatformOverview } from '@/api/platform'
import PlatformOverviewActivity from './PlatformOverviewActivity.vue'
import PlatformOverviewMetricDefinitions from './PlatformOverviewMetricDefinitions.vue'

const { t, locale } = useI18n()
const overview = ref(null)
const loading = ref(false)
const error = ref('')

const cards = computed(() => {
  const data = overview.value || {}
  return [
    {
      key: 'tenants',
      label: t('management.platformTenantCount'),
      value: data.tenant_count ?? 0,
      hint: t('management.platformTenantBreakdown', {
        active: data.active_tenant_count ?? 0,
        pending: data.pending_tenant_count ?? 0,
        suspended: data.suspended_tenant_count ?? 0
      })
    },
    {
      key: 'runs',
      label: t('management.platformRuns7d'),
      value: formatNumber(data.run_count_7d ?? 0),
      change: data.run_change_percent
    },
    {
      key: 'tokens',
      label: t('management.platformTokens7d'),
      value: data.tokens_7d == null ? '—' : formatNumber(data.tokens_7d)
    },
    {
      key: 'costs',
      label: t('platformOverview.modelCosts'),
      value:
        Object.entries(data.costs_7d || {})
          .map(([currency, amount]) => {
            try {
              return new Intl.NumberFormat(locale.value, {
                style: 'currency',
                currency,
                maximumFractionDigits: 4
              }).format(amount)
            } catch {
              return `${currency} ${formatNumber(amount)}`
            }
          })
          .join(' · ') || '—',
      hint: data.unpriced_calls_7d
        ? t('platformOverview.unpricedCalls', { count: data.unpriced_calls_7d })
        : t('platformOverview.costsHint')
    },
    {
      key: 'nodes',
      label: t('management.platformNodeOnline'),
      value: `${data.node_online_count ?? 0} / ${data.node_total_count ?? 0}`
    }
  ]
})

function formatNumber(value) {
  return new Intl.NumberFormat(locale.value).format(value || 0)
}

function formatDate(value) {
  if (!value) return '—'
  return new Date(value).toLocaleString(locale.value)
}

function actionLabel(action) {
  return t(
    `management.auditActions.${String(action || '').replaceAll('.', '_')}`,
    action
  )
}

function resultLabel(result) {
  if (result === 'denied') return t('management.auditDenied')
  if (result === 'failed') return t('management.auditFailed')
  if (result === 'success') return t('management.auditSuccess')
  return result || '—'
}

async function fetchOverview() {
  if (loading.value) return
  loading.value = true
  try {
    overview.value = await getPlatformOverview()
    error.value = ''
  } catch (err) {
    error.value =
      err?.response?.data?.detail || t('management.platformOverviewLoadFailed')
  } finally {
    loading.value = false
  }
}

onMounted(fetchOverview)
</script>

<style scoped>
.platform-overview,
.platform-overview-content {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.platform-overview-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 10px;
}
.platform-overview-kpis {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
}
.platform-overview-kpi {
  min-width: 0;
  min-height: 110px;
  padding: 18px 20px;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.platform-overview-kpi-label {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-muted);
  font-size: 12px;
}
.platform-overview-kpi-value {
  margin-top: 6px;
  overflow-wrap: anywhere;
  color: var(--sl-text-primary);
  font-size: 26px;
  font-weight: 700;
  line-height: 1.2;
}
.platform-overview-data-note {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 16px;
  border: 1px solid #f0d39a;
  border-radius: 12px;
  background: #fff8e8;
  color: #9a6410;
  font-size: 12px;
  line-height: 1.55;
}
.platform-overview-data-note svg {
  flex: none;
  margin-top: 1px;
}
:global([data-theme='dark'] .platform-overview-data-note) {
  border-color: #66502b;
  background: #332b1d;
  color: #edbd69;
}
.platform-overview-audit {
  border-radius: 16px;
}
.overview-loading {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.overview-loading-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}
.overview-loading-card,
.overview-loading-chart {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.overview-loading-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 18px 20px;
}
.overview-loading-chart {
  padding: 16px;
}
.overview-skeleton {
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
  animation: overview-shimmer 1.3s infinite linear;
}
.overview-skeleton-label {
  width: 50%;
  height: 12px;
}
.overview-skeleton-value {
  width: 70%;
  height: 26px;
}
.overview-skeleton-caption {
  width: 40%;
  height: 10px;
}
.overview-skeleton-chart-label {
  width: 30%;
  height: 12px;
  margin-bottom: 16px;
}
.overview-skeleton-chart {
  height: 200px;
}
@keyframes overview-shimmer {
  to {
    background-position: -200% 0;
  }
}
.platform-overview-load-error {
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.platform-overview-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
@media (max-width: 1023px) {
  .platform-overview-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .platform-overview-heading,
  .platform-overview-actions {
    align-items: flex-start;
    flex-wrap: wrap;
  }
  .platform-overview-kpi {
    padding: 16px;
  }
  .platform-overview-kpi-value {
    font-size: 22px;
  }
}
@media (max-width: 820px) {
  .overview-loading-cards {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .overview-loading-card {
    padding: 12px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .overview-skeleton {
    animation: none;
  }
}
</style>
