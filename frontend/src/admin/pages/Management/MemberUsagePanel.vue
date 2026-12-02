<template>
  <div class="member-usage-panel">
    <BaseLoading v-if="loading" />
    <div v-else-if="error" class="space-y-3" role="alert">
      <p class="text-sm text-danger-700">{{ error }}</p>
      <BaseButton variant="outline" @click="load">{{
        t('management.memberUsageRetry')
      }}</BaseButton>
    </div>
    <template v-else-if="usage">
      <div class="member-usage-kpis">
        <div>
          <span>{{ t('management.memberUsageQuestions') }}</span>
          <strong>{{ formatNumber(usage.questions_30d) }}</strong>
        </div>
        <div>
          <span>{{ t('management.memberUsageTokens') }}</span>
          <strong>{{ formatNumber(usage.tokens_30d) }}</strong>
        </div>
        <div>
          <span>{{ t('management.memberUsageShares') }}</span>
          <strong>{{ formatNumber(usage.shares) }}</strong>
        </div>
      </div>
      <section class="member-usage-chart-section">
        <h3>{{ t('management.memberUsageDaily') }}</h3>
        <svg
          v-if="hasQuestions"
          class="member-usage-chart"
          viewBox="0 0 640 150"
          role="img"
          :aria-label="chartLabel"
        >
          <g v-for="step in 5" :key="`grid-${step}`">
            <line
              x1="40"
              x2="630"
              :y1="10 + (step - 1) * 29"
              :y2="10 + (step - 1) * 29"
              :stroke-dasharray="step === 5 ? '0' : '3 4'"
            />
            <text x="34" :y="13 + (step - 1) * 29" text-anchor="end">
              {{ formatNumber((maxDaily * (5 - step)) / 4) }}
            </text>
          </g>
          <g v-for="(item, index) in usage.daily_questions" :key="item.date">
            <rect
              v-if="item.count"
              :x="40 + index * (590 / 14) + (590 / 14 - 26) / 2"
              :y="126 - (item.count / maxDaily) * 116"
              width="26"
              :height="Math.max((item.count / maxDaily) * 116, 1)"
              rx="2"
            />
            <text
              v-if="index % 2 === 0"
              :x="40 + (index + 0.5) * (590 / 14)"
              y="144"
              text-anchor="middle"
            >
              {{ shortDate(item.date) }}
            </text>
            <title>{{ item.date }}: {{ item.count }}</title>
          </g>
        </svg>
        <div v-else class="member-usage-empty">
          <p>{{ t('management.memberUsageNoData') }}</p>
        </div>
        <ul class="sr-only" :aria-label="t('management.memberUsageDaily')">
          <li v-for="item in usage.daily_questions" :key="`text-${item.date}`">
            {{ item.date }}: {{ item.count }}
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getTenantMemberUsage } from '@/api/tenant'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'

const props = defineProps({
  memberId: { type: [Number, String], required: true }
})
const { t, locale } = useI18n()
const loading = ref(false)
const error = ref('')
const usage = ref(null)
let requestVersion = 0

const maxDaily = computed(() => {
  const maximum = Math.max(
    1,
    ...(usage.value?.daily_questions || []).map((item) => item.count)
  )
  const magnitude = 10 ** Math.floor(Math.log10(maximum))
  const scaled = maximum / magnitude
  return (scaled <= 1 ? 1 : scaled <= 2 ? 2 : scaled <= 5 ? 5 : 10) * magnitude
})
const hasQuestions = computed(() =>
  (usage.value?.daily_questions || []).some((item) => item.count > 0)
)
const chartLabel = computed(() => {
  const total =
    usage.value?.daily_questions?.reduce((sum, item) => sum + item.count, 0) ||
    0
  return `${t('management.memberUsageDaily')}: ${total}`
})

function formatNumber(value) {
  return new Intl.NumberFormat(locale.value).format(value || 0)
}
function shortDate(value) {
  return new Intl.DateTimeFormat(locale.value, {
    month: 'numeric',
    day: 'numeric',
    timeZone: 'UTC'
  }).format(new Date(`${value}T00:00:00Z`))
}
async function load() {
  const version = ++requestVersion
  loading.value = true
  error.value = ''
  try {
    const data = await getTenantMemberUsage(props.memberId)
    if (version !== requestVersion) return
    usage.value = data
  } catch {
    if (version === requestVersion)
      error.value = t('management.memberUsageLoadFailed')
  } finally {
    if (version === requestVersion) loading.value = false
  }
}
watch(() => props.memberId, load, { immediate: true })
onBeforeUnmount(() => {
  requestVersion++
})
</script>

<style scoped>
.member-usage-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.member-usage-kpis {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.member-usage-kpis > div {
  min-width: 0;
  padding: 14px 16px;
  border: 1px solid var(--sl-border-default);
  background: var(--sl-bg-surface);
}
.member-usage-kpis strong {
  display: block;
  color: var(--sl-text-primary);
  margin-top: 8px;
  font-size: 26px;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}
.member-usage-kpis span {
  display: block;
  color: var(--sl-text-muted);
  font-size: 12px;
}
.member-usage-chart-section {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--sl-border-default);
  background: var(--sl-bg-surface);
}
.member-usage-chart-section h3 {
  border-bottom: 1px solid var(--sl-border-default);
  padding: 12px 16px;
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
}
.member-usage-chart {
  display: block;
  width: calc(100% - 32px);
  height: auto;
  margin: 12px 16px 16px;
}
.member-usage-chart line {
  stroke: var(--sl-border-default);
}
.member-usage-chart rect {
  fill: var(--sl-accent);
}
.member-usage-chart text {
  fill: var(--sl-text-muted);
  font-size: 10px;
}
.member-usage-empty {
  display: grid;
  min-height: 120px;
  place-items: center;
  color: var(--sl-text-muted);
  font-size: 12px;
}
@media (max-width: 560px) {
  .member-usage-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .member-usage-kpis > div {
    padding: 12px;
  }
  .member-usage-kpis strong {
    font-size: 21px;
  }
}
</style>
