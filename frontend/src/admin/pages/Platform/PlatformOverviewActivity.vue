<template>
  <div class="overview-activity">
    <section class="overview-panel overview-trend-panel">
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
      <QuestionTrendChart
        v-if="hasQuestions"
        :series="questionSeries"
        :label="t('platformOverview.questionsTitle')"
      />
      <div v-if="!hasQuestions" class="overview-empty">
        <span class="overview-empty-icon"
          ><ChartColumn :size="22" :stroke-width="1.8" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">{{ t('platformOverview.noData') }}</p>
        <p class="overview-empty-hint">
          {{ t('platformOverview.questionsEmpty') }}
        </p>
      </div>
    </section>

    <section class="overview-panel overview-ranking-panel">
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
          class="overview-top-link hover:underline"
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
          <div class="overview-ranking-track">
            <div
              class="overview-ranking-fill"
              :style="{ width: `${(tenant.run_count / topCount) * 100}%` }"
            />
          </div>
        </li>
      </ol>
      <div v-else class="overview-empty">
        <span class="overview-empty-icon"
          ><Layers :size="22" :stroke-width="1.8" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">
          {{
            t(
              overview.tenant_count === 0
                ? 'platformOverview.tenantsEmpty'
                : 'platformOverview.noData'
            )
          }}
        </p>
        <template v-if="overview.tenant_count === 0">
          <p class="overview-empty-hint">
            {{ t('platformOverview.tenantsEmptyHint') }}
          </p>
          <BaseButton
            class="overview-empty-action"
            size="sm"
            @click="emit('create-tenant')"
          >
            {{ t('management.createTenant.title') }}
          </BaseButton>
        </template>
      </div>
    </section>

    <section
      class="overview-panel overview-attention-panel"
      aria-labelledby="platform-overview-attention-title"
    >
      <div class="overview-panel-heading">
        <div>
          <h2
            id="platform-overview-attention-title"
            class="text-sm font-semibold text-ink-900"
          >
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
          class="overview-attention-item flex items-center gap-3 hover:bg-surface-hover"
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
        <span class="overview-empty-icon"
          ><CircleCheck :size="22" :stroke-width="1.8" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">{{ t('platformOverview.allClear') }}</p>
        <p class="overview-empty-hint">
          {{ t('platformOverview.allClearHint') }}
        </p>
      </div>
    </section>

    <section class="overview-panel overview-model-panel">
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
        <div class="overview-donut" @pointerleave="clearModelTooltip">
          <svg
            viewBox="0 0 140 140"
            width="140"
            height="140"
            role="img"
            :aria-label="`${t('platformOverview.modelsTitle')}: ${t('platformOverview.modelTotal')} ${formatNumber(modelTotal)}`"
          >
            <circle
              class="overview-donut-track"
              cx="70"
              cy="70"
              r="54"
              fill="none"
              stroke-width="16"
            />
            <circle
              v-for="(model, index) in modelSegments"
              :key="index"
              class="overview-donut-segment"
              cx="70"
              cy="70"
              r="54"
              fill="none"
              :stroke="model.color"
              stroke-width="16"
              :stroke-dasharray="`${model.length} ${modelCircumference - model.length}`"
              :stroke-dashoffset="model.offset"
              transform="rotate(-90 70 70)"
              @pointerenter="showModelTooltip($event, index)"
              @click="
                activeModelIndex = activeModelIndex === index ? null : index
              "
            />
            <text
              class="overview-donut-total"
              x="70"
              y="68"
              text-anchor="middle"
            >
              {{ compactNumber(modelTotal) }}
            </text>
            <text
              class="overview-donut-label"
              x="70"
              y="84"
              text-anchor="middle"
            >
              {{ t('platformOverview.modelTotal') }}
            </text>
          </svg>
          <div
            v-if="activeModel"
            class="overview-donut-tooltip"
            aria-hidden="true"
          >
            {{ modelLabel(activeModel) }}
            <strong>{{ formatNumber(activeModel.tokens) }}</strong>
            · {{ modelPercent.format(activeModel.share) }}
          </div>
        </div>
        <ul class="overview-model-legend">
          <li
            v-for="(model, index) in modelSegments"
            :key="index"
            class="text-xs"
          >
            <span
              class="overview-model-swatch"
              aria-hidden="true"
              :style="{ backgroundColor: model.color }"
            />
            <span
              class="overview-model-count font-mono text-ink-500"
              aria-hidden="true"
            >
              {{ formatNumber(model.tokens) }}
            </span>
            <span class="overview-model-name text-ink-700">{{
              modelLabel(model)
            }}</span>
            <span class="sr-only">
              {{ formatNumber(model.tokens) }}
              ({{ modelPercent.format(model.share) }})
            </span>
          </li>
        </ul>
      </div>
      <div v-else class="overview-empty">
        <span class="overview-empty-icon"
          ><ChartColumn :size="22" :stroke-width="1.8" aria-hidden="true"
        /></span>
        <p class="overview-empty-title">
          {{ t('platformOverview.modelsEmpty') }}
        </p>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  ChartColumn,
  ChevronRight,
  CircleCheck,
  Clock,
  Layers,
  Send,
  WifiOff
} from '@lucide/vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import QuestionTrendChart from '@/components/ui/QuestionTrendChart.vue'

const props = defineProps({ overview: { type: Object, required: true } })
const emit = defineEmits(['create-tenant'])
const { t, locale } = useI18n()
const questionSeries = computed(() => props.overview.question_series_30d || [])
const hasQuestions = computed(() =>
  questionSeries.value.some((row) => row.count > 0)
)
const models = computed(() =>
  (props.overview.model_usage_7d || []).filter((model) => model.tokens > 0)
)
const modelTotal = computed(() =>
  models.value.reduce((total, model) => total + Number(model.tokens || 0), 0)
)
const topCount = computed(() =>
  Math.max(
    1,
    ...(props.overview.top_tenants_7d || []).map((row) => row.run_count)
  )
)
const modelCircumference = 2 * Math.PI * 54
const modelSegments = computed(() => {
  let offset = 0
  return models.value.map((model, index) => {
    const share = model.tokens / modelTotal.value
    const length = modelCircumference * share
    const segment = {
      ...model,
      share,
      length,
      offset,
      color: modelColor(model, index)
    }
    offset -= length
    return segment
  })
})
const modelPercent = computed(
  () =>
    new Intl.NumberFormat(locale.value, {
      style: 'percent',
      minimumFractionDigits: 1,
      maximumFractionDigits: 1
    })
)
const activeModelIndex = ref(null)
const activeModel = computed(() => modelSegments.value[activeModelIndex.value])
watch(modelSegments, () => {
  activeModelIndex.value = null
})

function showModelTooltip(event, index) {
  if (event.pointerType !== 'touch') activeModelIndex.value = index
}
function clearModelTooltip(event) {
  if (event.pointerType !== 'touch') activeModelIndex.value = null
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
    ? 'var(--overview-model-other)'
    : [
        'var(--overview-model-first)',
        '#19b5a0',
        '#f2a33a',
        '#e8639f',
        '#3aa0f0'
      ][index % 5]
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
  gap: 14px;
}
.overview-panel {
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.overview-panel-heading {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.overview-ranking-panel .overview-panel-heading {
  flex-wrap: nowrap;
}
.overview-ranking-panel .overview-panel-heading > div {
  min-width: 0;
}
.overview-top-link {
  display: inline-flex;
  flex: none;
  align-items: center;
  min-height: 30px;
  max-width: 50%;
  padding: 0 13px;
  border-radius: 999px;
  color: #4a68d8;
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
:global([data-theme='dark'] .overview-top-link) {
  color: #aebdfb;
}
.overview-ranking-track {
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: #ececf0;
}
:global([data-theme='dark'] .overview-ranking-track) {
  background: #2c2e35;
}
.overview-ranking-fill {
  height: 100%;
  border-radius: inherit;
  background: var(--sl-accent);
}
.overview-ranking {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 11px;
  padding: 6px 16px 16px;
}
.overview-ranking-label {
  min-height: 16.5px;
  margin-bottom: 5px;
  font-size: 12px;
  font-weight: 500;
  line-height: normal;
}
.overview-models {
  --overview-model-first: #6384f4;
  --overview-model-other: #8d9099;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 20px;
  padding: 16px;
}
:global([data-theme='dark'] .overview-models) {
  --overview-model-first: #7893ff;
  --overview-model-other: #98a0ad;
}
.overview-model-legend {
  display: grid;
  min-width: 0;
  flex: 1 1 130px;
  grid-template-columns: minmax(0, 1fr);
  gap: 9px;
}
.overview-model-legend li {
  position: relative;
  display: flow-root;
  min-width: 0;
  padding-inline-start: 16px;
  font-weight: 500;
  line-height: normal;
}
.overview-model-swatch {
  position: absolute;
  inset-block-start: 4px;
  inset-inline-start: 0;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}
.overview-model-name {
  overflow-wrap: anywhere;
}
.overview-model-count {
  float: inline-end;
  max-inline-size: 45%;
  margin-inline-start: 8px;
  overflow-wrap: anywhere;
  text-align: end;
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
:is(.overview-trend-panel, .overview-model-panel) > .overview-empty {
  padding: 44px 32px;
}
.overview-ranking-panel > .overview-empty {
  padding: 34px 32px 44px;
}
.overview-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.overview-empty-title {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.overview-empty-hint {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.overview-ranking-panel .overview-empty-action {
  height: auto;
  min-height: 30px;
  margin-top: 4px;
  padding: 0 13px;
  font-size: 11.5px;
  line-height: 1;
}
.overview-donut {
  position: relative;
  width: 140px;
  height: 140px;
  flex-shrink: 0;
}
.overview-donut-track {
  stroke: rgb(var(--sl-bg-selected-rgb));
}
.overview-donut-total {
  fill: var(--sl-text-primary);
  font-size: 20px;
  font-weight: 700;
}
.overview-donut-label {
  fill: var(--sl-text-subtle);
  font:
    400 10px 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.overview-donut-tooltip {
  position: absolute;
  z-index: 1;
  inset-block-end: calc(100% - 8px);
  inset-inline-start: 0;
  width: max-content;
  max-width: min(240px, calc(100vw - 56px));
  padding: 6px 9px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 11.5px;
  overflow-wrap: anywhere;
  pointer-events: none;
}
.overview-attention-panel {
  --overview-attention-danger: #d4503f;
  --overview-attention-danger-bg: #fdeceb;
}
:global([data-theme='dark'] .overview-attention-panel) {
  --overview-attention-danger: #f2806f;
  --overview-attention-danger-bg: rgb(242 128 111 / 14%);
}
.overview-attention-count {
  display: inline-flex;
  flex: none;
  align-items: center;
  height: 22px;
  border-radius: 999px;
  padding: 0 10px;
  background: var(--overview-attention-danger-bg);
  color: var(--overview-attention-danger);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
.overview-attention {
  padding: 4px 8px 8px;
}
.overview-attention-item {
  min-height: 56px;
  padding: 10px;
  border-radius: 8px;
}
.overview-attention-item:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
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
  background: var(--overview-attention-danger-bg);
  color: var(--overview-attention-danger);
}
.overview-attention-icon.is-tenants {
  background: #e8f0fd;
  color: #3b78d8;
}
:global([data-theme='dark'] .overview-attention-icon.is-notifications) {
  background: rgb(239 176 76 / 14%);
  color: #efb04c;
}
:global([data-theme='dark'] .overview-attention-icon.is-tenants) {
  background: rgb(127 176 245 / 14%);
  color: #7fb0f5;
}
@media (max-width: 1100px) {
  .overview-activity {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 820px) {
  .overview-panel {
    border-radius: 18px;
    box-shadow:
      0 1px 2px rgb(23 24 28 / 3%),
      0 4px 16px rgb(23 24 28 / 4%);
  }
  :global([data-theme='dark'] .overview-panel) {
    box-shadow:
      0 1px 2px rgb(0 0 0 / 30%),
      0 4px 16px rgb(0 0 0 / 18%);
  }
  .overview-panel-heading,
  .overview-models {
    padding: 12px;
  }
  :is(.overview-trend-panel, .overview-model-panel) > .overview-empty {
    padding: 40px 28px;
  }
  .overview-attention-count {
    height: 20px;
    padding-inline: 9px;
    font-size: 11px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .overview-ranking-panel .overview-empty-action {
    min-height: 44px;
  }
  .overview-top-link {
    min-height: 44px;
    min-width: 44px;
    margin-block: -6px;
  }
}
</style>
