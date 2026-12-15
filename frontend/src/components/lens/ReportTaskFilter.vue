<template>
  <fieldset class="report-filters">
    <legend class="px-2 text-xs font-semibold text-theme-secondary">
      {{ t('reportCalendar.tasks') }}
    </legend>
    <div v-if="tasks.length" class="report-filter-controls">
      <label class="report-filter-search">
        <Search :size="15" aria-hidden="true" />
        <input
          v-model.trim="search"
          type="search"
          :aria-label="t('reportCalendar.search')"
          :placeholder="t('reportCalendar.searchPlaceholder')"
        />
      </label>
      <div
        class="report-filter-actions"
        role="group"
        :aria-label="t('reportCalendar.bulkSelection')"
      >
        <BaseButton
          size="sm"
          variant="outline"
          :disabled="allMatchesSelected"
          @click="selectMatches(false)"
        >
          {{ t('reportCalendar.all') }}
        </BaseButton>
        <BaseButton
          size="sm"
          variant="outline"
          :disabled="!matches.length"
          @click="selectMatches(true)"
        >
          {{ t('reportCalendar.invert') }}
        </BaseButton>
        <BaseButton
          size="sm"
          variant="outline"
          :disabled="!selected.length"
          @click="selected = []"
        >
          {{ t('reportCalendar.clear') }}
        </BaseButton>
      </div>
      <p class="report-filter-count text-xs text-theme-secondary" role="status">
        <span>{{
          t('reportCalendar.selected', {
            selected: selected.length,
            total: tasks.length
          })
        }}</span>
        <span v-if="search && matches.length">{{
          t('reportCalendar.matches', { count: matches.length })
        }}</span>
      </p>
    </div>
    <label v-for="task in matches" :key="task.uuid" class="report-filter">
      <span
        class="report-task-control"
        :style="{ '--task-color': colors.get(task.uuid) }"
      >
        <input
          v-model="selected"
          type="checkbox"
          class="report-task-input"
          :value="task.uuid"
        />
        <span class="report-task-box" aria-hidden="true">
          <Check :size="14" :stroke-width="2.5" />
        </span>
      </span>
      <span class="min-w-0 break-words">{{ task.name }}</span>
    </label>
    <p
      v-if="!matches.length"
      role="status"
      class="px-2 py-2 text-xs text-theme-secondary"
    >
      {{
        t(tasks.length ? 'reportCalendar.noMatches' : 'reportCalendar.noTasks')
      }}
    </p>
  </fieldset>
</template>

<script setup>
import { Check, Search } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'

const props = defineProps({
  tasks: { type: Array, required: true },
  colors: { type: Map, required: true }
})
const selected = defineModel({ type: Array, required: true })
const search = defineModel('search', { type: String, required: true })
const { t } = useI18n()
const matches = computed(() =>
  props.tasks.filter(({ name }) =>
    name.toLocaleLowerCase().includes(search.value.toLocaleLowerCase())
  )
)
const allMatchesSelected = computed(() =>
  matches.value.every(({ uuid }) => selected.value.includes(uuid))
)

function selectMatches(invert) {
  const next = new Set(selected.value)
  for (const { uuid } of matches.value) {
    if (invert && next.has(uuid)) next.delete(uuid)
    else next.add(uuid)
  }
  selected.value = [...next]
}
</script>

<style scoped>
.report-filters {
  min-inline-size: 0;
}
.report-filter-controls {
  display: grid;
  gap: 0.5rem;
  margin: 0.5rem 0.5rem 0.375rem;
}
.report-filter-search {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  min-height: 2.25rem;
  padding-inline: 0.625rem;
  border: 1px solid var(--sl-border-default);
  border-radius: 0.5rem;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
}
.report-filter-search:focus-within {
  outline: 2px solid var(--sl-accent);
  outline-offset: 1px;
}
.report-filter-search svg {
  flex: none;
}
.report-filter-search input {
  width: 100%;
  min-width: 0;
  padding-block: 0.375rem;
  background: transparent;
  color: var(--sl-text-primary);
  font-size: 0.875rem;
  outline: none;
}
.report-filter-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.375rem;
}
.report-filter-actions > button {
  min-width: 0;
  padding-inline: 0.25rem;
}
.report-filter-count {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.25rem 0.5rem;
}
.report-filter {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  min-height: 2.75rem;
  padding: 0.375rem 0.5rem;
  border-radius: 0.5rem;
  cursor: pointer;
  font-size: 0.875rem;
}
.report-filter:hover,
.report-filter:focus-within {
  background: var(--sl-bg-hover);
}
.report-task-control {
  position: relative;
  flex: none;
  width: 1.25rem;
  height: 1.25rem;
}
.report-task-input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
}
.report-task-box {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  border: 2px solid var(--task-color, var(--sl-brand-strong));
  border-radius: 0.25rem;
  background: var(--sl-bg-surface);
  color: white;
  pointer-events: none;
}
.report-task-box svg {
  visibility: hidden;
}
.report-task-input:checked + .report-task-box {
  background: var(--task-color, var(--sl-brand-strong));
  background: color-mix(
    in srgb,
    var(--task-color, var(--sl-brand-strong)) 85%,
    black
  );
}
.report-task-input:checked + .report-task-box svg {
  visibility: visible;
}
.report-task-input:focus-visible + .report-task-box {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
@media (max-width: 820px) {
  .report-filter-search,
  .report-filter-actions > button {
    min-height: 2.75rem;
  }
  .report-filter-search input {
    font-size: 1rem;
  }
  .report-filter-actions > button {
    white-space: normal;
  }
}
@media (forced-colors: active) {
  .report-task-box {
    border-color: ButtonText;
  }
  .report-task-input:checked + .report-task-box {
    forced-color-adjust: none;
    border-color: Highlight;
    background: Highlight;
    color: HighlightText;
  }
}
</style>
