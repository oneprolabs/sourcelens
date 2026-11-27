<template>
  <section class="load-history" data-testid="lensnode-load-history">
    <h3>{{ t('lensAdmin.detail.loadHistoryTitle') }}</h3>
    <div v-if="loading" class="load-history-state" aria-busy="true">
      {{ t('lensAdmin.detail.loadHistoryLoading') }}
    </div>
    <div v-else-if="error" class="load-history-state" role="alert">
      <span>{{ t('lensAdmin.detail.loadHistoryLoadFailed') }}</span>
      <BaseButton variant="outline" size="sm" @click="load">
        {{ t('common.retry') }}
      </BaseButton>
    </div>
    <div v-else-if="!chart.segments.length" class="load-history-state">
      {{ t('lensAdmin.detail.loadHistoryEmpty') }}
    </div>
    <template v-else>
      <svg
        class="load-history-svg"
        viewBox="0 0 640 140"
        role="img"
        :aria-label="t('lensAdmin.detail.loadHistoryTitle')"
      >
        <template v-for="step in 5" :key="step">
          <line
            x1="40"
            x2="630"
            :y1="116 - (step - 1) * 26.5"
            :y2="116 - (step - 1) * 26.5"
            stroke="var(--sl-border-default)"
            :stroke-dasharray="step === 1 ? '0' : '3 4'"
          />
          <text x="34" :y="119 - (step - 1) * 26.5" text-anchor="end">
            {{ ((step - 1) * chart.ceiling) / 4 }}
          </text>
        </template>
        <text
          v-for="tick in chart.ticks"
          :key="tick.x"
          :x="tick.x"
          y="134"
          text-anchor="middle"
        >
          {{ formatTime(tick.sample.timestamp) }}
        </text>
        <template v-for="segment in chart.segments" :key="segment[0].index">
          <polygon
            v-if="segment.length > 1"
            :points="areaPoints(segment)"
            fill="var(--sl-brand-strong)"
            opacity=".1"
          />
          <polyline
            v-if="segment.length > 1"
            :points="linePoints(segment)"
            fill="none"
            stroke="var(--sl-brand-strong)"
            stroke-width="2"
            stroke-linejoin="round"
            stroke-linecap="round"
          />
          <circle
            v-for="point in segment"
            :key="point.index"
            :cx="point.x"
            :cy="point.y"
            :r="segment.length === 1 ? 2.5 : 1"
            fill="var(--sl-brand-strong)"
          >
            <title>{{ sampleDescription(point.sample) }}</title>
          </circle>
        </template>
      </svg>
      <details class="load-history-details">
        <summary>{{ t('lensAdmin.detail.loadHistorySamples') }}</summary>
        <ul>
          <li v-for="point in chart.segments.flat()" :key="point.index">
            {{ sampleDescription(point.sample) }}
          </li>
        </ul>
      </details>
    </template>
  </section>
</template>

<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getLensNodeLoadHistory } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'

import { buildNodeLoadChart } from './nodeLoadChart'

const props = defineProps({ node: { type: Object, required: true } })
const { t, locale } = useI18n()
const samples = ref([])
const loading = ref(false)
const error = ref(false)
const chart = computed(() => buildNodeLoadChart(samples.value))
let requestVersion = 0

async function load() {
  const version = ++requestVersion
  loading.value = true
  error.value = false
  try {
    const result = await getLensNodeLoadHistory(props.node.uuid)
    if (version !== requestVersion) return
    samples.value = Array.isArray(result?.samples) ? result.samples : []
  } catch {
    if (version !== requestVersion) return
    samples.value = []
    error.value = true
  } finally {
    if (version === requestVersion) loading.value = false
  }
}

function formatTime(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : new Intl.DateTimeFormat(locale.value, {
        hour: '2-digit',
        minute: '2-digit'
      }).format(date)
}

function sampleDescription(sample) {
  return t('lensAdmin.detail.loadHistorySample', {
    time: formatTime(sample.sampled_at || sample.timestamp),
    count: sample.active_run_count
  })
}

const linePoints = (segment) =>
  segment.map((point) => `${point.x},${point.y}`).join(' ')
const areaPoints = (segment) =>
  `${segment[0].x},116 ${linePoints(segment)} ${segment.at(-1).x},116`

watch(() => props.node.uuid, load, { immediate: true })
onUnmounted(() => {
  requestVersion += 1
})
</script>

<style scoped>
.load-history h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-muted);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 1;
}
.load-history h3::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.load-history-svg {
  display: block;
  width: 100%;
  margin-top: 10px;
}
.load-history-svg text {
  fill: var(--sl-text-muted);
  font-size: 10px;
}
.load-history-state {
  display: flex;
  min-height: 100px;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: var(--sl-text-muted);
  font-size: 13px;
}
.load-history-details {
  color: var(--sl-text-muted);
  font-size: 12px;
}
.load-history-details summary {
  cursor: pointer;
}
.load-history-details ul {
  margin-top: 8px;
}
</style>
