<template>
  <div class="selected-rows-bar">
    <div class="selected-rows-summary">
      <button
        type="button"
        class="selected-rows-clear"
        :aria-label="clearLabel"
        :title="clearLabel"
        :disabled="disabled"
        @click="$emit('clear')"
      >
        <X :size="15" aria-hidden="true" />
      </button>
      <span>{{ t('lens.qa.selectedShares', { count }) }}</span>
    </div>
    <span class="selected-rows-divider" aria-hidden="true" />
    <button
      type="button"
      class="selected-rows-action"
      :disabled="disabled"
      @click="$emit('action')"
    >
      <slot />
    </button>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { X } from '@lucide/vue'

defineProps({
  count: { type: Number, required: true },
  disabled: { type: Boolean, default: false }
})
defineEmits(['clear', 'action'])

const { t } = useI18n()
const clearLabel = computed(() => t('lens.qa.clearSelection'))
</script>

<style scoped>
.selected-rows-bar {
  --selected-height: 28px;
  --selected-accent: #6384f4;
  --selected-ink: #2440c5;
  --selected-bg: #eff3ff;
  --selected-line: #e8e8ec;
  --selected-muted: #6b6e77;
  --selected-surface: #fff;
  --selected-hover: #f1f1f4;
  --selected-danger: #b83b28;
  --selected-danger-line: #d4503f;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--selected-line);
  background: var(--selected-bg);
}
:global(:root[data-theme='dark'] .selected-rows-bar) {
  --selected-accent: #849df7;
  --selected-ink: #aebdfb;
  --selected-bg: rgb(132 157 247 / 15%);
  --selected-line: #2e3036;
  --selected-muted: #9c9fa9;
  --selected-surface: #222328;
  --selected-hover: #2d2f38;
  --selected-danger: #f2806f;
  --selected-danger-line: var(--selected-danger);
}
.selected-rows-summary {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--selected-ink);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.selected-rows-bar button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: var(--selected-height);
  min-height: var(--selected-height);
  border: 1px solid transparent;
}
.selected-rows-clear {
  border-radius: 5px;
  color: var(--selected-muted);
}
.selected-rows-divider {
  flex: none;
  width: 1px;
  height: 18px;
  background: var(--selected-accent);
  opacity: 0.25;
}
.selected-rows-bar .selected-rows-action {
  gap: 6px;
  padding: 0 10px;
  border-color: var(--selected-danger-line);
  border-radius: 8px;
  background: var(--selected-surface);
  color: var(--selected-danger);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.selected-rows-action :slotted(svg) {
  flex: none;
  opacity: 0.75;
}
.selected-rows-bar button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
@media (hover: hover) {
  .selected-rows-bar button:enabled:hover {
    background: var(--selected-hover);
  }
}
@media (max-width: 820px) {
  .selected-rows-bar {
    padding: 8px 14px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .selected-rows-bar {
    --selected-height: 44px;
  }
}
</style>
