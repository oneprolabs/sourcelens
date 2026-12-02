<template>
  <div
    class="channel-ring"
    role="group"
    :aria-label="label"
    tabindex="0"
    @focus="showFromKeyboard"
    @blur="clear"
    @keydown.left.prevent="step(-1)"
    @keydown.right.prevent="step(1)"
    @keydown.esc="clear"
  >
    <svg
      viewBox="0 0 140 140"
      width="140"
      height="140"
      aria-hidden="true"
      @pointerdown="clear"
    >
      <circle
        class="channel-track"
        cx="70"
        cy="70"
        :r="RADIUS"
        fill="none"
        stroke-width="16"
      />
      <circle
        v-for="arc in arcs"
        :key="arc.provider_type"
        cx="70"
        cy="70"
        :r="RADIUS"
        fill="none"
        :stroke="arc.color"
        stroke-width="16"
        :stroke-dasharray="arc.dashes"
        :stroke-dashoffset="arc.offset"
        transform="rotate(-90 70 70)"
        @pointerenter="select(arc)"
        @pointerdown.stop="select(arc)"
        @pointerleave="leaveArc"
      />
      <text
        class="channel-total"
        x="70"
        y="68"
        text-anchor="middle"
        :style="{ fontSize: totalSize }"
      >
        {{ total }}
      </text>
      <text class="channel-total-label" x="70" y="84" text-anchor="middle">
        {{ totalLabel }}
      </text>
    </svg>
    <span class="sr-only">{{ totalLabel }}: {{ total }}</span>
    <div v-if="active" class="channel-tip" aria-hidden="true">
      <strong>{{ active.label }}</strong> · {{ activeValue }}
    </div>
    <span class="sr-only" role="status">{{
      keyboard && active ? `${active.label}: ${activeValue}` : ''
    }}</span>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  label: { type: String, required: true },
  rows: { type: Array, required: true },
  total: { type: String, required: true },
  totalLabel: { type: String, required: true },
  formatNumber: { type: Function, required: true },
  formatRatio: { type: Function, required: true }
})

const RADIUS = 54
const CIRCUMFERENCE = 2 * Math.PI * RADIUS
const arcs = computed(() => {
  const rows = props.rows.filter((row) => row.count > 0)
  const sum = rows.reduce((total, row) => total + row.count, 0)
  const complete =
    rows.length === props.rows.length && Number.isSafeInteger(sum)
  let offset = 0
  return rows.map((row) => {
    const length = (CIRCUMFERENCE * row.count) / sum
    const arc = {
      ...row,
      ratio: complete ? row.count / sum : null,
      dashes:
        rows.length > 1 ? `${length} ${CIRCUMFERENCE - length}` : undefined,
      offset: -offset
    }
    offset += length
    return arc
  })
})

const totalSize = computed(() => `${Math.min(20, 136 / props.total.length)}px`)
const selected = ref(null)
const keyboard = ref(false)
const active = computed(() =>
  arcs.value.find((arc) => arc.provider_type === selected.value)
)
const activeValue = computed(() => {
  const arc = active.value
  if (!arc) return ''
  const count = props.formatNumber(arc.count)
  return arc.ratio === null
    ? count
    : `${count} · ${props.formatRatio(arc.ratio)}`
})

function select(arc) {
  keyboard.value = false
  selected.value = arc.provider_type
}

function showFromKeyboard(event) {
  if (!event.currentTarget.matches(':focus-visible')) return
  keyboard.value = true
  selected.value ??= arcs.value[0]?.provider_type ?? null
}

function step(delta) {
  const list = arcs.value
  if (!list.length) return
  keyboard.value = true
  const index = list.findIndex((arc) => arc.provider_type === selected.value)
  const start = index < 0 && delta < 0 ? 0 : index
  selected.value =
    list[(start + delta + list.length) % list.length].provider_type
}

function clear() {
  selected.value = null
  keyboard.value = false
}

function leaveArc(event) {
  if (!keyboard.value && event.pointerType !== 'touch') clear()
}

watch(() => props.rows, clear)
</script>

<style scoped>
.channel-ring {
  position: relative;
}
.channel-ring:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
  border-radius: 4px;
}
.channel-track {
  stroke: rgb(var(--sl-bg-selected-rgb));
  pointer-events: none;
}
.channel-total {
  fill: var(--sl-text-primary);
  font: 700 20px var(--admin-font-family, sans-serif);
}
.channel-total-label {
  fill: var(--sl-text-subtle);
  font:
    400 10px 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.channel-tip {
  position: absolute;
  z-index: 1;
  top: 0;
  left: 0;
  width: max-content;
  max-width: min(220px, calc(100vw - 64px));
  padding: 5px 8px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 11px;
  overflow-wrap: anywhere;
  pointer-events: none;
}
</style>
