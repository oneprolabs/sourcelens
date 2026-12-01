<template>
  <div
    class="notification-trend"
    role="group"
    :aria-label="label"
    tabindex="0"
    @focus="showFromKeyboard"
    @blur="clear"
    @keydown.left.prevent="step(-1)"
    @keydown.right.prevent="step(1)"
    @keydown.esc="clear"
    @pointerleave="leavePlot"
  >
    <svg
      class="notification-trend-svg"
      :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
      aria-hidden="true"
    >
      <g v-for="tick in ticks" :key="tick.value">
        <line
          :x1="LEFT"
          :x2="RIGHT"
          :y1="tick.y"
          :y2="tick.y"
          :stroke-dasharray="tick.value === 0 ? undefined : '3 4'"
        />
        <text :x="LEFT - 6" :y="tick.y + 3" text-anchor="end">
          {{ formatNumber(tick.value) }}
        </text>
      </g>
      <g v-for="column in columns" :key="column.index">
        <rect
          v-for="bar in column.bars"
          :key="bar.color"
          :x="column.center - barWidth / 2"
          :y="bar.y"
          :width="barWidth"
          :height="bar.height"
          rx="2"
          :fill="bar.color"
        />
        <text
          v-if="column.index % labelStep === 0"
          :x="column.center"
          :y="HEIGHT - 6"
          text-anchor="middle"
        >
          {{ column.label }}
        </text>
        <rect
          :x="column.center - slotWidth / 2"
          :y="TOP"
          :width="slotWidth"
          :height="BASELINE - TOP"
          fill="transparent"
          @pointerenter="select(column.index)"
          @pointerdown="select(column.index)"
        />
      </g>
    </svg>
    <div
      v-if="active"
      class="notification-trend-tip"
      :style="{ '--tip-anchor': `${(active.center / WIDTH) * 100}%` }"
      aria-hidden="true"
    >
      <strong>{{ active.label }}</strong>
      <span v-for="series in datasets" :key="series.label">
        <i :style="{ background: series.color }" />
        {{ series.label }}
        <b>{{ formatNumber(series.data[active.index]) }}</b>
      </span>
    </div>
    <span class="sr-only" role="status">
      {{ keyboard && active ? announcement : '' }}
    </span>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  label: { type: String, required: true },
  labels: { type: Array, required: true },
  datasets: { type: Array, required: true },
  formatNumber: { type: Function, required: true }
})

const WIDTH = 640
const HEIGHT = 200
const LEFT = 40
const RIGHT = 630
const TOP = 10
const BASELINE = 176

const slotWidth = computed(() => (RIGHT - LEFT) / props.labels.length)
const barWidth = computed(() => Math.min(slotWidth.value * 0.62, 28))
const labelStep = computed(() => Math.ceil(props.labels.length / 10))
const axisMax = computed(() => {
  const peak = props.labels.reduce(
    (max, _, index) =>
      Math.max(
        max,
        props.datasets.reduce(
          (sum, series) => sum + (series.data[index] ?? 0),
          0
        )
      ),
    1
  )
  if (peak < 5) return peak
  const magnitude = 10 ** Math.floor(Math.log10(peak))
  return [1, 2, 5, 10].find((step) => step * magnitude >= peak) * magnitude
})
const yFor = (value) => BASELINE - (value / axisMax.value) * (BASELINE - TOP)
const ticks = computed(() => {
  const max = axisMax.value
  const intervals = max < 5 ? max : [4, 5, 2].find((n) => max % n === 0)
  return Array.from({ length: intervals + 1 }, (_, index) => {
    const value = (max / intervals) * index
    return { value, y: yFor(value) }
  })
})
const columns = computed(() =>
  props.labels.map((label, index) => {
    let sum = 0
    const bars = props.datasets.flatMap(({ color, data }) => {
      if (!data[index]) return []
      const previous = sum
      sum += data[index]
      return [
        { color, y: yFor(sum), height: Math.max(1, yFor(previous) - yFor(sum)) }
      ]
    })
    return {
      label,
      index,
      bars,
      center: LEFT + slotWidth.value * (index + 0.5)
    }
  })
)

const selected = ref(null)
const keyboard = ref(false)
const active = computed(() => columns.value[selected.value])
const announcement = computed(() => {
  const values = props.datasets.map(
    ({ label, data }) => `${label}: ${props.formatNumber(data[selected.value])}`
  )
  return [active.value?.label, ...values].join(' · ')
})

function select(index) {
  keyboard.value = false
  selected.value = index
}

function showFromKeyboard(event) {
  if (!event.currentTarget.matches(':focus-visible')) return
  keyboard.value = true
  selected.value ??= 0
}

function step(delta) {
  keyboard.value = true
  selected.value = Math.max(
    0,
    Math.min(columns.value.length - 1, (selected.value ?? 0) + delta)
  )
}

function clear() {
  selected.value = null
  keyboard.value = false
}

function leavePlot(event) {
  if (!keyboard.value && event.pointerType !== 'touch') clear()
}
</script>

<style scoped>
.notification-trend {
  position: relative;
}
.notification-trend:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
  border-radius: 4px;
}
.notification-trend-svg {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}
.notification-trend-svg line {
  stroke: var(--sl-border-default);
}
.notification-trend-svg text {
  fill: var(--sl-text-subtle);
  font:
    400 10px 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.notification-trend-tip {
  position: absolute;
  bottom: 12%;
  left: clamp(0px, var(--tip-anchor) - 80px, 100% - 160px);
  display: flex;
  width: 160px;
  flex-direction: column;
  gap: 2px;
  padding: 5px 8px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 11px;
  pointer-events: none;
}
.notification-trend-tip span {
  display: flex;
  align-items: center;
  gap: 5px;
}
.notification-trend-tip b {
  margin-left: auto;
}
.notification-trend-tip i {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
}
</style>
