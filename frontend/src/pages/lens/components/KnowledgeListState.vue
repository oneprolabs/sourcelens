<template>
  <div
    v-if="kind === 'loading'"
    class="knowledge-state"
    data-knowledge-state="loading"
  >
    <p class="sr-only" role="status">{{ t('common.loading') }}</p>
    <div aria-hidden="true">
      <div v-for="row in 7" :key="row" class="knowledge-state-skeleton-row">
        <span class="knowledge-state-skeleton-bar skeleton-icon" />
        <div>
          <span class="knowledge-state-skeleton-bar skeleton-title" />
          <span class="knowledge-state-skeleton-bar skeleton-caption" />
        </div>
        <span class="knowledge-state-skeleton-bar" />
        <span class="knowledge-state-skeleton-bar" />
      </div>
    </div>
  </div>
  <div
    v-else
    class="knowledge-state knowledge-state-message"
    :data-knowledge-state="kind"
  >
    <div
      class="knowledge-state-copy"
      :role="kind === 'error' ? 'alert' : 'status'"
    >
      <span class="knowledge-state-icon">
        <component :is="icons[kind]" :size="22" aria-hidden="true" />
      </span>
      <h2>{{ t(`lensAdmin.knowledgeList.states.${kind}.title`) }}</h2>
      <p>{{ t(`lensAdmin.knowledgeList.states.${kind}.description`) }}</p>
    </div>
    <button
      type="button"
      class="knowledge-state-action"
      :aria-disabled="busy || undefined"
      @click="$emit('action', $event)"
    >
      <span class="knowledge-state-action-face">
        <RefreshCw
          v-if="kind === 'error'"
          :class="{ 'animate-spin motion-reduce:animate-none': busy }"
          :size="14"
          aria-hidden="true"
        />
        <Search v-else-if="kind === 'empty'" :size="14" aria-hidden="true" />
        {{ t(actionKeys[kind]) }}
      </span>
    </button>
  </div>
</template>

<script setup>
import { AlertTriangle, Database, RefreshCw, Search } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

defineProps({
  kind: { type: String, required: true },
  busy: Boolean
})
defineEmits(['action'])

const { t } = useI18n()
const icons = { error: AlertTriangle, empty: Database, filtered: Search }
const actionKeys = {
  error: 'common.tryAgain',
  empty: 'lensAdmin.knowledgeList.states.browseSources',
  filtered: 'lensAdmin.knowledgeList.states.clearFilters'
}
</script>

<style scoped>
.knowledge-state {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
}
.knowledge-state[data-knowledge-state='loading'] {
  overflow: hidden;
}
.knowledge-state-skeleton-row {
  display: grid;
  min-width: 0;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
}
.knowledge-state-skeleton-bar {
  display: block;
  height: 14px;
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
  animation: knowledge-state-shimmer 1.3s linear infinite;
}
.knowledge-state-skeleton-bar.skeleton-icon {
  height: 30px;
  border-radius: 6px;
}
.knowledge-state-skeleton-bar.skeleton-title {
  width: 60%;
  height: 12px;
  margin-bottom: 6px;
}
.knowledge-state-skeleton-bar.skeleton-caption {
  width: 35%;
  height: 9px;
}
@keyframes knowledge-state-shimmer {
  to {
    background-position: -200% 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .knowledge-state-skeleton-bar {
    animation: none;
  }
}
.knowledge-state-message,
.knowledge-state-copy {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  text-align: center;
}
.knowledge-state-message {
  padding: 56px 20px;
}
.knowledge-state-copy {
  width: 100%;
  overflow-wrap: anywhere;
}
.knowledge-state[data-knowledge-state='error'] {
  border-radius: 16px;
}
.knowledge-state[data-knowledge-state='filtered'] {
  padding: 28px 16px;
  border: 0;
  background: transparent;
}
.knowledge-state-icon {
  display: grid;
  width: 44px;
  height: 44px;
  flex: none;
  place-items: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
[data-knowledge-state='error'] .knowledge-state-icon {
  background: #fdeceb;
  color: #d4503f;
}
:global(:root[data-theme='dark'])
  [data-knowledge-state='error']
  .knowledge-state-icon {
  background: rgb(242 128 111 / 14%);
  color: #f2806f;
}
.knowledge-state-copy h2 {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.knowledge-state-copy p {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.knowledge-state-action {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  justify-content: center;
  margin-top: 4px;
  border-radius: 999px;
}
.knowledge-state-action-face {
  display: inline-flex;
  min-height: 36px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0 18px;
  border: 1px solid transparent;
  border-radius: inherit;
  background: linear-gradient(180deg, #7c99f8, #6384f4);
  color: #0f1530;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: normal;
}
.knowledge-state-action-face svg {
  flex: none;
}
:global(:root[data-theme='dark']) .knowledge-state-action-face {
  background: var(--sl-accent);
}
[data-knowledge-state='filtered'] .knowledge-state-action-face {
  min-height: 30px;
  padding-inline: 13px;
  border-color: var(--sl-border-default);
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 11.5px;
}
.knowledge-state-action:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.knowledge-state-action[aria-disabled='true'] {
  cursor: wait;
}
@media (hover: hover) {
  .knowledge-state-action:not([aria-disabled='true']):hover
    .knowledge-state-action-face {
    filter: brightness(1.06);
  }
}
@media (max-width: 820px) {
  .knowledge-state[data-knowledge-state='error'] {
    border-radius: 18px;
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .knowledge-state-action {
    min-width: 44px;
    min-height: 44px;
  }
}
</style>
