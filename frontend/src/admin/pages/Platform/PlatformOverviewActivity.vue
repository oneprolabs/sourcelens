<template>
  <div class="overview-activity">
    <section class="overview-panel">
      <div class="overview-panel-heading">
        <div>
          <h2 class="text-sm font-semibold text-ink-900">
            {{ t('platformOverview.questionsTitle') }}
          </h2>
          <p class="mt-1 text-xs text-ink-500">
            {{ t('platformOverview.questionsHint') }}
          </p>
        </div>
      </div>
      <div v-if="hasQuestions" class="overview-chart">
        <div class="overview-chart-plot">
          <Bar
            :data="questionData"
            :options="barOptions"
            :aria-label="t('platformOverview.questionsTitle')"
            role="img"
          />
        </div>
      </div>
      <table v-if="hasQuestions" class="sr-only">
        <caption>
          {{
            t('platformOverview.questionsTitle')
          }}
        </caption>
        <thead>
          <tr>
            <th>{{ t('platformOverview.date') }}</th>
            <th>{{ t('platformOverview.questionCount') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in questionSeries" :key="row.date">
            <th>{{ row.date }}</th>
            <td>{{ row.count }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="!hasQuestions" class="overview-empty">
        <span class="overview-empty-icon"
          ><ChartColumn :size="22" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">{{ t('platformOverview.noData') }}</p>
        <p class="overview-empty-hint">
          {{ t('platformOverview.questionsEmpty') }}
        </p>
      </div>
    </section>

    <section class="overview-panel">
      <div class="overview-panel-heading">
        <div>
          <h2 class="text-sm font-semibold text-ink-900">
            {{ t('platformOverview.topTenantsTitle') }}
          </h2>
          <p class="mt-1 text-xs text-ink-500">
            {{ t('management.platformRuns7d') }}
          </p>
        </div>
        <router-link
          to="/management/platform/tenants"
          class="overview-top-link text-brand-700 hover:underline"
        >
          {{ t('platformOverview.allTenants') }}
        </router-link>
      </div>
      <ol v-if="overview.top_tenants_7d?.length" class="overview-ranking">
        <li v-for="tenant in overview.top_tenants_7d" :key="tenant.uuid">
          <div
            class="overview-ranking-label flex min-w-0 justify-between gap-2"
          >
            <span :title="tenant.name" class="truncate text-ink-700">{{
              tenant.name
            }}</span>
            <span class="shrink-0 font-mono text-ink-500">{{
              formatNumber(tenant.run_count)
            }}</span>
          </div>
          <div class="h-1.5 overflow-hidden rounded-full bg-surface-sunken">
            <div
              class="h-full rounded-full bg-brand-500"
              :style="{ width: `${(tenant.run_count / topCount) * 100}%` }"
            />
          </div>
        </li>
      </ol>
      <div v-else class="overview-empty">
        <span class="overview-empty-icon"
          ><Layers :size="22" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">
          {{ t('platformOverview.tenantsEmpty') }}
        </p>
      </div>
    </section>

    <section class="overview-panel">
      <div class="overview-panel-heading">
        <div>
          <h2 class="text-sm font-semibold text-ink-900">
            {{ t('platformOverview.attentionTitle') }}
          </h2>
          <p class="mt-1 text-xs text-ink-500">
            {{ t('platformOverview.attentionHint') }}
          </p>
        </div>
        <span v-if="attention.length" class="overview-attention-count">
          {{ t('platformOverview.attentionCount', attention.length) }}
        </span>
      </div>
      <div v-if="attention.length" class="overview-attention">
        <router-link
          v-for="item in attention"
          :key="item.key"
          :to="item.to"
          class="overview-attention-item flex items-center gap-3 hover:bg-surface-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-500"
        >
          <span class="overview-attention-icon" :class="`is-${item.key}`">
            <component :is="item.icon" :size="16" aria-hidden="true" />
          </span>
          <div class="min-w-0 flex-1">
            <p class="overview-attention-title text-ink-900">
              {{ t(item.title, { count: item.count }) }}
            </p>
            <p class="overview-attention-hint text-ink-500">
              {{ t(item.hint) }}
            </p>
          </div>
          <ChevronRight
            class="h-3.5 w-3.5 shrink-0 text-ink-400"
            aria-hidden="true"
          />
        </router-link>
      </div>
      <div v-else class="overview-empty">
        <span class="overview-empty-icon is-success"
          ><CircleCheck :size="22" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">{{ t('platformOverview.allClear') }}</p>
        <p class="overview-empty-hint">
          {{ t('platformOverview.allClearHint') }}
        </p>
      </div>
    </section>

    <section class="overview-panel">
      <div class="overview-panel-heading">
        <div>
          <h2 class="text-sm font-semibold text-ink-900">
            {{ t('platformOverview.modelsTitle') }}
          </h2>
          <p class="mt-1 text-xs text-ink-500">
            {{ t('platformOverview.modelsHint') }}
          </p>
        </div>
      </div>
      <div v-if="models.length" class="overview-models">
        <div class="overview-donut">
          <Doughnut
            :data="modelData"
            :options="donutOptions"
            :aria-label="t('platformOverview.modelsTitle')"
            role="img"
          />
          <div class="overview-donut-total">
            <strong aria-hidden="true">{{ compactNumber(modelTotal) }}</strong>
            <strong class="sr-only">{{ formatNumber(modelTotal) }}</strong>
            <span>{{ t('platformOverview.modelTotal') }}</span>
          </div>
        </div>
        <ul class="overview-model-legend w-full min-w-0 flex-1">
          <li
            v-for="(model, index) in models"
            :key="index"
            class="flex min-w-0 items-center gap-2 text-xs"
          >
            <span
              class="h-2 w-2 shrink-0 rounded-sm"
              :style="{ backgroundColor: modelColor(model, index) }"
            />
            <span class="min-w-0 flex-1 break-words text-ink-700">{{
              modelLabel(model)
            }}</span>
            <span class="shrink-0 font-mono text-ink-900">{{
              formatNumber(model.tokens)
            }}</span>
          </li>
        </ul>
      </div>
      <div v-else class="overview-empty">
        <span class="overview-empty-icon"
          ><ChartColumn :size="22" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">
          {{ t('platformOverview.modelsEmpty') }}
        </p>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePreferencesStore } from '@/store/preferences'
import {
  ChartColumn,
  ChevronRight,
  CircleCheck,
  Clock,
  Layers,
  Send,
  WifiOff
} from '@lucide/vue'
import { Bar, Doughnut } from 'vue-chartjs'
import {
  ArcElement,
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  LinearScale,
  Tooltip
} from 'chart.js'

ChartJS.register(ArcElement, BarElement, CategoryScale, LinearScale, Tooltip)
const props = defineProps({ overview: { type: Object, required: true } })
const { t, locale } = useI18n()
const preferencesStore = usePreferencesStore()
const chartColors = computed(() => {
  const dark = preferencesStore.resolvedTheme === 'dark'
  const styles = getComputedStyle(document.documentElement)
  return {
    series: [
      '--sl-accent',
      '--sl-success',
      '--sl-text-secondary',
      '--sl-brand-strong',
      '--sl-text-muted',
      '--sl-text-subtle'
    ].map((token) => styles.getPropertyValue(token).trim()),
    text: dark ? '#9c9fa9' : '#6b6e77',
    grid: dark ? '#2e3036' : '#e8e8ec'
  }
})
const questionSeries = computed(() => props.overview.question_series_30d || [])
const hasQuestions = computed(() =>
  questionSeries.value.some((row) => row.count > 0)
)
const models = computed(() => props.overview.model_usage_7d || [])
const modelTotal = computed(() =>
  models.value.reduce((total, model) => total + Number(model.tokens || 0), 0)
)
const topCount = computed(() =>
  Math.max(
    1,
    ...(props.overview.top_tenants_7d || []).map((row) => row.run_count)
  )
)
const questionData = computed(() => ({
  labels: questionSeries.value.map((row) =>
    new Intl.DateTimeFormat(locale.value, {
      month: 'numeric',
      day: 'numeric',
      timeZone: 'UTC'
    }).format(new Date(`${row.date}T00:00:00Z`))
  ),
  datasets: [
    {
      label: t('platformOverview.questionCount'),
      data: questionSeries.value.map((row) => row.count),
      backgroundColor: chartColors.value.series[0],
      borderRadius: 2,
      categoryPercentage: 0.62,
      barPercentage: 1
    }
  ]
}))
const modelData = computed(() => ({
  labels: models.value.map(modelLabel),
  datasets: [
    {
      data: models.value.map((model) => model.tokens),
      backgroundColor: models.value.map(modelColor),
      borderWidth: 0
    }
  ]
}))
const barOptions = computed(() => ({
  responsive: true,
  maintainAspectRatio: false,
  plugins: { legend: { display: false } },
  scales: {
    x: {
      grid: { display: false },
      ticks: {
        maxTicksLimit: 8,
        color: chartColors.value.text,
        font: { size: 10 }
      }
    },
    y: {
      beginAtZero: true,
      border: {
        display: false,
        dash: (context) => (context.tick?.value === 0 ? [] : [3, 4])
      },
      grid: { color: chartColors.value.grid, drawTicks: false },
      ticks: {
        precision: 0,
        color: chartColors.value.text,
        font: { size: 10 }
      }
    }
  }
}))
const donutOptions = {
  responsive: true,
  maintainAspectRatio: false,
  cutout: '74.2%',
  layout: { padding: 8 },
  plugins: { legend: { display: false } }
}
const attention = computed(() => {
  const data = props.overview.attention || {}
  return [
    {
      key: 'nodes',
      count: data.offline_node_count,
      icon: WifiOff,
      title: 'platformOverview.offlineNodes',
      hint: 'platformOverview.offlineNodesHint',
      to: '/management/platform/nodes'
    },
    {
      key: 'notifications',
      count: data.notification_failure_count_7d,
      icon: Send,
      title: 'platformOverview.failedNotifications',
      hint: 'platformOverview.failedNotificationsHint',
      to: {
        path: '/management/platform/notifications/records',
        query: {
          status: 'failed',
          start_date: data.notification_start_at,
          end_date: data.notification_end_at
        }
      }
    },
    {
      key: 'tenants',
      count: data.stale_pending_tenant_count,
      icon: Clock,
      title: 'platformOverview.pendingTenants',
      hint: 'platformOverview.pendingTenantsHint',
      to: '/management/platform/tenants?status=pending'
    }
  ].filter((item) => item.count > 0)
})
function formatNumber(value) {
  return new Intl.NumberFormat(locale.value).format(value || 0)
}
function compactNumber(value) {
  return new Intl.NumberFormat('en', {
    notation: 'compact',
    maximumFractionDigits: 1
  }).format(value)
}
function modelColor(model, index) {
  return model.other
    ? '#8d9099'
    : [chartColors.value.series[0], '#19b79e', '#f5a02e', '#a78bfa', '#ef7777'][
        index % 5
      ]
}
function modelLabel(model) {
  return model.other
    ? t('platformOverview.otherModels')
    : model.model || t('platformOverview.unknownModel')
}
</script>

<style scoped>
.overview-activity {
  display: grid;
  min-width: 0;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 14px;
}
.overview-panel {
  min-width: 0;
  min-height: 242px;
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.overview-panel:nth-child(2),
.overview-panel:first-child:not(:has(.overview-chart)) {
  min-height: 264px;
}
.overview-panel:has(.overview-chart) {
  min-height: 0;
}
.overview-panel-heading {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.overview-top-link {
  display: inline-flex;
  align-items: center;
  min-height: 30px;
  padding: 0 13px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 11.5px;
}
.overview-panel-heading h2 {
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: -0.012em;
  line-height: 1.3;
}
.overview-panel-heading p {
  margin-top: 0;
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.4;
}
.overview-chart {
  padding: 16px;
}
.overview-chart-plot {
  position: relative;
  width: 100%;
  min-height: 112px;
  aspect-ratio: 640 / 190;
}
.overview-chart-plot :deep(canvas) {
  position: absolute;
  inset: 0;
}
.overview-ranking {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 11px;
  padding: 6px 16px 16px;
}
.overview-ranking-label {
  margin-bottom: 5px;
  font-size: 12px;
  font-weight: 500;
  line-height: normal;
}
.overview-models {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 16px;
}
.overview-model-legend {
  display: grid;
  gap: 9px;
}
.overview-model-legend li {
  font-weight: 500;
  line-height: normal;
}
.overview-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 11px;
  padding: 28px 16px;
  text-align: center;
}
.overview-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 12px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-subtle);
}
.overview-empty-icon.is-success {
  color: var(--sl-success);
}
.overview-empty-title {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
}
.overview-empty-hint {
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.overview-donut {
  position: relative;
  width: 140px;
  height: 140px;
  flex-shrink: 0;
}
.overview-donut-total {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  pointer-events: none;
}
.overview-donut-total strong {
  color: var(--sl-text-primary);
  font-size: 20px;
  line-height: 1.2;
}
.overview-donut-total span {
  color: var(--sl-text-subtle);
  font-size: 10px;
}
.overview-attention-count {
  border-radius: 9999px;
  padding: 3px 8px;
  background: #fdeceb;
  color: #d4503f;
  font-size: 11px;
  line-height: 1.2;
}
.overview-attention {
  padding: 4px 8px 8px;
}
.overview-attention-item {
  min-height: 56px;
  padding: 10px;
  border-radius: 8px;
}
.overview-attention-title {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
}
.overview-attention-hint {
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.4;
}
:global([data-theme='dark'] .overview-attention-count) {
  background: #45302f;
  color: #f38c80;
}
.overview-attention-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 9px;
  background: #fff4de;
  color: #c27a0a;
}
.overview-attention-icon.is-nodes {
  background: #fdeceb;
  color: #d4503f;
}
.overview-attention-icon.is-tenants {
  background: #e6efff;
  color: #437beb;
}
:global([data-theme='dark'] .overview-attention-icon.is-nodes) {
  background: #45302f;
  color: #f38c80;
}
:global([data-theme='dark'] .overview-attention-icon.is-notifications) {
  background: #493c25;
  color: #f4b957;
}
:global([data-theme='dark'] .overview-attention-icon.is-tenants) {
  background: #293a57;
  color: #91b4ff;
}
@media (max-width: 1100px) {
  .overview-activity {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 820px) {
  .overview-chart {
    padding: 12px;
  }
  .overview-top-link {
    min-height: 44px;
  }
}
@media (pointer: coarse) {
  .overview-top-link {
    min-height: 44px;
  }
}
@media (max-width: 420px) {
  .overview-models {
    flex-wrap: wrap;
    gap: 16px;
  }
}
</style>
