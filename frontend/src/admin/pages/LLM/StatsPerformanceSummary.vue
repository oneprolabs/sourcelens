<template>
  <section>
    <header class="performance-heading">
      <div>
        <h2>{{ t('llm.stats.performanceTitle') }}</h2>
        <p>{{ t('llm.stats.performanceP50') }}</p>
      </div>
      <div class="performance-actions">
        <BaseSelect
          v-model="selectedMetric"
          :aria-label="t('llm.stats.performanceMetric')"
          :full-width="false"
          class="performance-metric"
          size="sm"
        >
          <option
            v-for="metric in metrics"
            :key="metric.key"
            :value="metric.key"
          >
            {{ metric.label }}
          </option>
        </BaseSelect>
        <button
          v-if="hasTrends"
          class="performance-trends-toggle"
          type="button"
          :aria-expanded="showTrends"
          :aria-label="trendsLabel"
          :title="trendsLabel"
          @click="$emit('toggle-trends')"
        >
          <ChartLine :size="16" aria-hidden="true" />
        </button>
      </div>
    </header>

    <div
      v-if="visibleRows.length"
      class="performance-list sl-scrollbar"
      role="region"
      :aria-label="t('llm.stats.performanceP50')"
      tabindex="0"
    >
      <ul>
        <li v-for="row in visibleRows" :key="row.model">
          <div class="performance-row">
            <span class="performance-model">{{ row.model }}</span>
            <span>{{ formatValue(row.value) }}</span>
          </div>
          <div class="performance-track" aria-hidden="true">
            <span :style="{ width: (row.value / maxValue) * 100 + '%' }" />
          </div>
        </li>
      </ul>
    </div>
    <p v-else class="performance-empty" role="status">
      {{ t('llm.stats.performanceEmpty') }}
    </p>
  </section>
</template>

<script setup>
import { ChartLine } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseSelect from '@/components/ui/BaseSelect.vue'

const props = defineProps({
  rows: { type: Array, required: true },
  hasTrends: { type: Boolean, default: false },
  showTrends: { type: Boolean, default: false }
})
defineEmits(['toggle-trends'])

const { t, locale } = useI18n()
const metrics = [
  { key: 'p50_e2e_latency_sec', label: 'E2E' },
  { key: 'p50_ttft_sec', label: 'TTFT' },
  { key: 'p50_output_tps', label: 'TPS' }
]
const selectedMetric = defineModel({ type: String, required: true })
const trendsLabel = computed(() =>
  t(
    props.showTrends
      ? 'llm.stats.performanceHideTrends'
      : 'llm.stats.performanceShowTrends'
  )
)
const visibleRows = computed(() =>
  props.rows
    .filter((row) => Number.isFinite(row[selectedMetric.value]))
    .map((row) => ({
      model: row.model || '-',
      value: row[selectedMetric.value]
    }))
)
const maxValue = computed(() =>
  visibleRows.value.reduce((max, row) => Math.max(max, row.value), 1)
)
const formattedNumber = computed(
  () => new Intl.NumberFormat(locale.value, { maximumFractionDigits: 4 })
)

function formatValue(value) {
  return t(
    selectedMetric.value === 'p50_output_tps'
      ? 'llm.stats.performanceRate'
      : 'llm.stats.performanceSeconds',
    { value: formattedNumber.value.format(value) }
  )
}
</script>

<style scoped>
.performance-heading {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px var(--stats-plot-inset);
  border-bottom: 1px solid var(--sl-border-soft);
}

.performance-heading h2 {
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.3;
}

.performance-heading p {
  color: var(--sl-text-muted);
  font-size: 11.5px;
}

.performance-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
}

.performance-metric {
  width: 74px;
}

.performance-list,
.performance-empty {
  min-height: 0;
  flex: 1;
  padding: var(--stats-plot-inset) var(--stats-plot-inset) 6px;
}

.performance-list {
  overflow-y: auto;
}

.performance-list:focus-visible {
  outline: 2px solid var(--sl-text-muted);
  outline-offset: -2px;
}

.performance-list li + li {
  margin-top: 11px;
}

.performance-row {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 5px;
  color: var(--sl-text-secondary);
  font-size: 12px;
}

.performance-row span:last-child {
  flex: none;
  font-variant-numeric: tabular-nums;
}

.performance-model {
  min-width: 0;
  overflow-wrap: anywhere;
}

.performance-track {
  height: 6px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--sl-bg-raised);
}

.performance-track span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--sl-accent);
}

.performance-empty {
  color: var(--sl-text-muted);
  font-size: 12px;
}

.performance-trends-toggle {
  display: grid;
  width: 34px;
  height: 34px;
  place-items: center;
  border-radius: 8px;
  color: var(--sl-text-muted);
}

.performance-trends-toggle:hover,
.performance-trends-toggle[aria-expanded='true'] {
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}

.performance-trends-toggle:focus-visible {
  outline: 2px solid var(--sl-accent);
}

@media (max-width: 820px), (hover: none), (pointer: coarse) {
  .performance-heading {
    padding-block: 7px;
  }

  .performance-metric :deep([role='combobox']),
  .performance-trends-toggle {
    min-height: 44px;
  }

  .performance-trends-toggle {
    width: 44px;
  }
}
</style>
