<template>
  <div
    v-if="refs?.length"
    :class="stacked ? 'evidence-rows' : 'mt-2 flex flex-wrap gap-1.5'"
  >
    <button
      v-for="item in refs"
      :key="item"
      type="button"
      :class="
        stacked
          ? 'evidence-row'
          : 'rounded border border-gray-200 bg-white px-2 py-0.5 font-mono text-[11px] text-primary-700 transition-colors hover:border-primary-300 hover:bg-primary-50'
      "
      @click="$emit('navigate', item)"
    >
      <FileSearch v-if="stacked" :size="14" aria-hidden="true" />
      <span>{{ item }}</span>
      <small v-if="stacked">{{ t(evidenceDestination(item)) }}</small>
    </button>
  </div>
</template>

<script setup>
import { FileSearch } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

defineProps({
  refs: { type: Array, default: () => [] },
  stacked: { type: Boolean, default: false }
})
defineEmits(['navigate'])
const { t } = useI18n()

function evidenceDestination(ref) {
  if (ref === 'E-RUN') return 'lensRuns.tabOverview'
  if (ref.startsWith('E-FILE-')) return 'lensRuns.tabResultsAndArtifacts'
  return 'lensRuns.tabTrace'
}
</script>

<style scoped>
.evidence-rows {
  display: grid;
  gap: 6px;
}
.evidence-row {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 10px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-brand-strong);
  text-align: start;
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1.3;
}
.evidence-row:hover {
  background: var(--sl-bg-hover);
}
.evidence-row svg {
  flex: none;
}
.evidence-row span {
  min-width: 0;
  overflow-wrap: anywhere;
}
.evidence-row small {
  min-width: 0;
  margin-inline-start: auto;
  color: var(--sl-text-muted);
  text-align: end;
  font:
    400 10.5px/1.2 ui-monospace,
    monospace;
}
@media (pointer: coarse) {
  .evidence-row {
    min-height: 44px;
  }
}
</style>
