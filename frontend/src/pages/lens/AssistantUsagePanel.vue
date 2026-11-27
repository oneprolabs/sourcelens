<template>
  <div ref="panel" class="assistant-usage" :aria-busy="loading" tabindex="-1">
    <BaseLoading v-if="loading" role="status" />
    <div v-else-if="error" class="space-y-3" role="alert">
      <p>{{ t('lensAdmin.assistantUsage.loadFailed') }}</p>
      <BaseButton variant="outline" @click="retry">{{
        t('common.tryAgain')
      }}</BaseButton>
    </div>
    <template v-else-if="usage">
      <div class="assistant-usage-kpis">
        <div
          v-for="metric in metrics"
          :key="metric.id"
          class="assistant-usage-kpi"
        >
          <span>{{ metric.label }}</span>
          <strong>
            {{ metric.value
            }}<small v-if="metric.unit">{{ metric.unit }}</small>
          </strong>
          <span
            v-if="metric.change !== undefined && metric.change !== null"
            class="assistant-usage-trend"
            :data-tone="metric.tone"
            :title="
              t('lensAdmin.assistantUsage.comparison', {
                change: metric.change
              })
            "
          >
            <span class="sr-only">{{
              t('lensAdmin.assistantUsage.comparison', {
                change: metric.change
              })
            }}</span>
            <span aria-hidden="true">{{ metric.change }}</span>
          </span>
        </div>
      </div>
      <section class="assistant-usage-chart">
        <h3>{{ t('lensAdmin.assistantUsage.daily') }}</h3>
        <div class="assistant-usage-plot">
          <svg
            v-if="maxDaily > 0"
            viewBox="0 0 640 150"
            role="img"
            :aria-label="t('lensAdmin.assistantUsage.daily')"
          >
            <g v-for="step in 5" :key="step">
              <line
                x1="40"
                x2="630"
                :y1="10 + (step - 1) * 29"
                :y2="10 + (step - 1) * 29"
                :stroke-dasharray="step === 5 ? '0' : '3 4'"
              />
              <text x="34" :y="13 + (step - 1) * 29" text-anchor="end">
                {{ number.format(tickSize * (5 - step)) }}
              </text>
            </g>
            <g v-for="(item, index) in usage.daily_questions" :key="item.date">
              <rect
                v-if="item.count"
                class="assistant-usage-bar"
                :x="40 + (index + 0.19) * columnWidth"
                :y="126 - barHeight(item.count)"
                :width="columnWidth * 0.62"
                :height="barHeight(item.count)"
                rx="2"
              />
              <text
                v-if="index % 2 === 0"
                :x="40 + (index + 0.5) * columnWidth"
                y="144"
                text-anchor="middle"
              >
                {{ shortDate(item.date) }}
              </text>
              <rect
                :x="40 + index * columnWidth"
                y="10"
                :width="columnWidth"
                height="116"
                fill="transparent"
              >
                <title>{{ item.date }}: {{ number.format(item.count) }}</title>
              </rect>
            </g>
          </svg>
          <p v-else class="assistant-usage-empty">
            {{ t('lensAdmin.assistantUsage.noData') }}
          </p>
        </div>
      </section>
      <details v-if="maxDaily > 0" class="assistant-usage-values">
        <summary>{{ t('lensAdmin.assistantUsage.dailyValues') }}</summary>
        <ul>
          <li v-for="item in usage.daily_questions" :key="item.date">
            <time :datetime="item.date">{{ shortDate(item.date) }}</time>
            <span>{{ number.format(item.count) }}</span>
          </li>
        </ul>
      </details>
    </template>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getAssistantUsage } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'

const props = defineProps({ assistantUuid: { type: String, required: true } })
const { t, locale } = useI18n()
const panel = ref(null)
const usage = ref(null)
const loading = ref(true)
const error = ref(false)
let controller

const number = computed(() => new Intl.NumberFormat(locale.value))
const duration = computed(
  () => new Intl.NumberFormat(locale.value, { maximumFractionDigits: 1 })
)
const percent = computed(
  () =>
    new Intl.NumberFormat(locale.value, {
      style: 'percent',
      maximumFractionDigits: 1
    })
)
const signedPercent = computed(
  () =>
    new Intl.NumberFormat(locale.value, {
      style: 'percent',
      signDisplay: 'exceptZero',
      maximumFractionDigits: 1
    })
)
const signedPoints = computed(
  () =>
    new Intl.NumberFormat(locale.value, {
      signDisplay: 'exceptZero',
      maximumFractionDigits: 1
    })
)
const dailyDate = computed(
  () =>
    new Intl.DateTimeFormat(locale.value, {
      month: 'numeric',
      day: 'numeric',
      timeZone: 'UTC'
    })
)
const empty = '—'

const metrics = computed(() => {
  const {
    questions_30d,
    questions_change,
    average_duration_ms,
    failure_rate,
    failure_rate_change
  } = usage.value
  return [
    {
      id: 'questions',
      label: t('lensAdmin.assistantUsage.questions'),
      value: number.value.format(questions_30d),
      change:
        questions_change === null
          ? null
          : signedPercent.value.format(questions_change),
      tone: questions_change > 0 ? 'positive' : undefined
    },
    {
      id: 'duration',
      label: t('lensAdmin.assistantUsage.average'),
      value:
        average_duration_ms === null
          ? empty
          : duration.value.format(average_duration_ms / 1000),
      unit:
        average_duration_ms === null
          ? null
          : t('lensAdmin.assistantUsage.seconds')
    },
    {
      id: 'failures',
      label: t('lensAdmin.assistantUsage.failure'),
      value: failure_rate === null ? empty : percent.value.format(failure_rate),
      change:
        failure_rate_change === null
          ? null
          : t('lensAdmin.assistantUsage.points', {
              points: signedPoints.value.format(failure_rate_change * 100)
            }),
      tone:
        failure_rate_change < 0
          ? 'positive'
          : failure_rate_change > 0
            ? 'negative'
            : undefined
    }
  ]
})
const maxDaily = computed(() =>
  Math.max(0, ...(usage.value?.daily_questions || []).map((item) => item.count))
)
const tickSize = computed(() => {
  const raw = Math.max(1, maxDaily.value / 4)
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  return [1, 2, 5, 10].find((step) => step * magnitude >= raw) * magnitude
})
const columnWidth = 590 / 14
const barHeight = (count) => Math.max(1, (count / (tickSize.value * 4)) * 116)
const shortDate = (date) =>
  dailyDate.value.format(new Date(`${date}T00:00:00Z`))

async function load() {
  controller?.abort()
  const request = new AbortController()
  controller = request
  loading.value = true
  error.value = false
  usage.value = null
  try {
    const result = await getAssistantUsage(props.assistantUuid, request.signal)
    if (!request.signal.aborted) usage.value = result
  } catch {
    if (!request.signal.aborted) error.value = true
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

function retry() {
  panel.value?.focus()
  return load()
}

watch(() => props.assistantUuid, load, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>

<style scoped>
.assistant-usage {
  display: grid;
  gap: 16px;
}
.assistant-usage-kpis {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.assistant-usage-kpi,
.assistant-usage-chart {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
}
.assistant-usage-kpi {
  display: flex;
  min-height: 110.55px;
  flex-direction: column;
  gap: 8px;
  padding: 18px 20px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.assistant-usage-kpi strong {
  color: var(--sl-text-primary);
  font-size: 26px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.03em;
  line-height: 1;
}
.assistant-usage-kpi small {
  margin-inline-start: 3px;
  color: var(--sl-text-muted);
  font:
    500 12px/1 ui-monospace,
    monospace;
  letter-spacing: 0;
}
.assistant-usage-trend {
  font:
    500 11.5px/1.3 ui-monospace,
    monospace;
}
.assistant-usage-trend[data-tone='positive'] {
  color: #138354;
}
.assistant-usage-trend[data-tone='negative'] {
  color: #b84035;
}
:global(:root[data-theme='dark']) .assistant-usage-trend[data-tone='positive'] {
  color: #49d39a;
}
:global(:root[data-theme='dark']) .assistant-usage-trend[data-tone='negative'] {
  color: #f2806f;
}
.assistant-usage-chart h3 {
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
}
.assistant-usage-plot {
  padding: 16px;
}
.assistant-usage-plot svg {
  display: block;
  width: 100%;
}
.assistant-usage-plot line {
  stroke: var(--sl-border-default);
}
.assistant-usage-plot svg text {
  fill: var(--sl-text-muted);
  font:
    400 10px ui-monospace,
    monospace;
}
.assistant-usage-bar {
  fill: var(--sl-accent);
}
.assistant-usage-empty {
  display: grid;
  min-height: 80px;
  place-items: center;
  color: var(--sl-text-muted);
}
.assistant-usage-values summary {
  align-content: center;
  min-height: 32px;
  cursor: pointer;
  color: var(--sl-text-muted);
}
.assistant-usage-values ul {
  padding: 0 12px;
}
.assistant-usage-values li {
  display: flex;
  justify-content: space-between;
  padding: 6px 0;
  border-bottom: 1px solid var(--sl-border-default);
}
@media (max-width: 820px) {
  .assistant-usage-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .assistant-usage-kpi {
    min-height: 93.55px;
    padding: 12px;
  }
  .assistant-usage-kpi strong {
    font-size: 21px;
  }
  .assistant-usage-chart h3,
  .assistant-usage-plot {
    padding: 12px;
  }
  .assistant-usage-values summary {
    min-height: 44px;
  }
}
</style>
