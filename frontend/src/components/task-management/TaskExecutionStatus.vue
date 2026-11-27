<template>
  <span class="task-state" :class="`task-state--${state}`">
    <span class="task-state-dot" aria-hidden="true" />
    {{ label }}
  </span>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  status: { type: String, default: '' }
})
const { t } = useI18n()
const state = computed(() => {
  const value = String(props.status || '').toUpperCase()
  return [
    'PENDING',
    'STARTED',
    'SUCCESS',
    'FAILURE',
    'RETRY',
    'REVOKED'
  ].includes(value)
    ? value.toLowerCase()
    : 'unknown'
})
const label = computed(() =>
  state.value === 'unknown'
    ? props.status || t('common.status.unknown')
    : t(`taskManagement.stats.${state.value}`)
)
</script>

<style scoped>
.task-state {
  --task-success: #1fa56f;
  --task-failure: #d4503f;
  --task-warning: #c27a0a;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-secondary, #43454c);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
:global(:root[data-theme='dark'] .task-state) {
  --task-success: #49d39a;
  --task-failure: #f2806f;
  --task-warning: #efb04c;
}
.task-state-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--sl-text-subtle, #8d9099);
}
.task-state--success .task-state-dot {
  background: var(--task-success);
}
.task-state--failure .task-state-dot {
  background: var(--task-failure);
}
.task-state--pending .task-state-dot,
.task-state--retry .task-state-dot {
  background: var(--task-warning);
}
.task-state--started .task-state-dot {
  background: var(--sl-accent, #6384f4);
  animation: task-state-pulse 1.4s infinite;
}
@keyframes task-state-pulse {
  50% {
    opacity: 0.35;
  }
}
@media (prefers-reduced-motion: reduce) {
  .task-state--started .task-state-dot {
    animation: none;
  }
}
</style>
