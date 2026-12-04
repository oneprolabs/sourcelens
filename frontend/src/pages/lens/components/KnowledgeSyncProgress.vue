<template>
  <div
    class="knowledge-progress"
    :class="{ 'knowledge-table-progress': compact }"
    role="progressbar"
    :aria-label="label"
    :aria-valuenow="value"
  >
    <div class="knowledge-progress-caption" aria-hidden="true">
      <span class="knowledge-progress-label">{{ label }}</span>
      <span class="knowledge-progress-value">{{ value }}%</span>
    </div>
    <div class="knowledge-progress-track" aria-hidden="true">
      <span :style="{ width: `${value}%` }" />
    </div>
  </div>
</template>

<script setup>
defineProps({
  label: { type: String, required: true },
  value: { type: Number, required: true },
  compact: Boolean
})
</script>

<style scoped>
.knowledge-progress {
  width: 100%;
}
.knowledge-table-progress {
  width: fit-content;
  min-width: min(100%, 110px);
  max-width: 100%;
}
.knowledge-progress-caption {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 4px;
  margin-bottom: 5px;
  font:
    500 12px / 1.375 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.knowledge-table-progress .knowledge-progress-caption {
  gap: 3px;
  margin-bottom: 4px;
  font-size: 11px;
  line-height: 15px;
}
.knowledge-progress-label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.knowledge-progress-value {
  flex-shrink: 0;
}
.knowledge-progress-track {
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: #ececf0;
}
.knowledge-progress-track > span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #6384f4;
}
:global(:root[data-theme='dark'] .knowledge-progress-track) {
  background: #2c2e35;
}
:global(:root[data-theme='dark'] .knowledge-progress-track > span) {
  background: #849df7;
}
</style>
