<template>
  <div class="question-trend-chart" @pointerleave="clearHover">
    <svg
      class="question-trend-plot"
      viewBox="0 0 640 190"
      role="img"
      :aria-label="label"
    >
      <g v-for="tick in ticks" :key="tick.value">
        <line
          x1="40"
          x2="630"
          :y1="tick.y"
          :y2="tick.y"
          :stroke-dasharray="tick.value ? '3 4' : undefined"
        />
        <text x="34" :y="tick.y + 3" text-anchor="end">
          {{ axisNumbers.format(tick.value) }}
        </text>
      </g>
      <g v-for="(bar, index) in bars" :key="bar.date">
        <rect
          v-if="bar.count > 0"
          class="question-trend-bar"
          :x="bar.x - barWidth / 2"
          :y="bar.y"
          :width="barWidth"
          :height="166 - bar.y"
          rx="2"
        />
        <text
          v-if="index % labelInterval === 0"
          :class="{
            'question-trend-date-dense':
              labelInterval > 1 && index % (labelInterval * 2) === 0
          }"
          :x="bar.x"
          y="184"
          text-anchor="middle"
        >
          {{ shortDate.format(new Date(`${bar.date}T00:00:00Z`)) }}
        </text>
        <rect
          :x="bar.x - slotWidth / 2"
          y="10"
          :width="slotWidth"
          height="156"
          fill="transparent"
          @pointerenter="showHover($event, bar)"
          @click="selected = bar"
        />
      </g>
    </svg>
    <div v-if="selected" class="question-trend-tooltip" aria-hidden="true">
      <time :datetime="selected.date">{{ selected.date }}</time>
      <div>
        {{ t('platformOverview.questionCount') }}
        <strong>{{ numbers.format(selected.count) }}</strong>
      </div>
    </div>
    <table class="sr-only">
      <caption>
        {{
          label
        }}
      </caption>
      <thead>
        <tr>
          <th scope="col">{{ t('platformOverview.date') }}</th>
          <th scope="col">{{ t('platformOverview.questionCount') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in series" :key="row.date">
          <th scope="row">{{ row.date }}</th>
          <td>{{ numbers.format(row.count) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  series: { type: Array, required: true },
  label: { type: String, required: true }
})
const selected = ref(null)
const { t, locale } = useI18n()
const numbers = computed(() => new Intl.NumberFormat(locale.value))
const axisNumbers = computed(
  () => new Intl.NumberFormat(locale.value, { notation: 'compact' })
)
const shortDate = computed(
  () =>
    new Intl.DateTimeFormat(locale.value, {
      timeZone: 'UTC',
      month: 'numeric',
      day: 'numeric'
    })
)
const slotWidth = computed(() => 590 / Math.max(1, props.series.length))
const barWidth = computed(() => Math.min(slotWidth.value * 0.62, 28))
const labelInterval = computed(() =>
  Math.max(1, Math.ceil(props.series.length / 10))
)
const step = computed(() => {
  const maxCount = Math.max(...props.series.map((row) => row.count))
  const ideal = Math.max(1, maxCount / 4)
  const scale = 10 ** Math.floor(Math.log10(ideal))
  return [1, 2, 5, 10].find((factor) => factor >= ideal / scale) * scale
})
const toY = (value) => 166 - (value * 39) / step.value
const ticks = computed(() =>
  [4, 3, 2, 1, 0].map((tick) => ({
    value: tick * step.value,
    y: toY(tick * step.value)
  }))
)
const bars = computed(() =>
  props.series.map((row, index) => ({
    ...row,
    x: 40 + slotWidth.value * (index + 0.5),
    y: toY(row.count)
  }))
)
function showHover(event, bar) {
  if (event.pointerType !== 'touch') selected.value = bar
}

function clearHover(event) {
  if (event.pointerType !== 'touch') selected.value = null
}
</script>
