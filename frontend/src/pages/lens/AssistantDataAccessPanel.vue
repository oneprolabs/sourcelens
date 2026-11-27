<template>
  <section class="assistant-data-access">
    <h2>{{ t('lensAdmin.assistantDetail.dataAccessScope') }}</h2>
    <ul v-if="bindings.length" class="assistant-data-rows">
      <li v-for="binding in bindings" :key="binding.uuid">
        <span class="assistant-data-icon">
          <Database :size="15" aria-hidden="true" />
        </span>
        <div class="assistant-data-name">
          <strong>{{
            binding.datasource_name ||
            t('lensAdmin.assistantDetail.unnamedDatasource')
          }}</strong>
          <small v-if="sourceDescription(binding)">{{
            sourceDescription(binding)
          }}</small>
        </div>
        <span
          v-if="statusLabels[binding.display_status]"
          class="assistant-data-state"
          :data-state="binding.display_status"
          >{{ t(statusLabels[binding.display_status]) }}</span
        >
      </li>
    </ul>
    <div v-else class="assistant-data-empty">
      <span class="assistant-data-icon">
        <Database :size="22" aria-hidden="true" />
      </span>
      <h3>{{ t('lensAdmin.assistantDetail.noLinkedSources') }}</h3>
      <p>
        {{
          t(
            collaborative
              ? 'lensAdmin.assistantDetail.collaborationSources'
              : 'lensAdmin.assistantDetail.noLinkedSourcesHint'
          )
        }}
      </p>
      <div v-if="canAssociate" class="assistant-data-empty-action">
        <BaseButton size="sm" @click="$emit('associate')">
          {{ t('lensAdmin.assistantDetail.linkSources') }}
        </BaseButton>
      </div>
    </div>
  </section>
</template>

<script setup>
import { Database } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'

defineProps({
  bindings: { type: Array, default: () => [] },
  canAssociate: Boolean,
  collaborative: Boolean
})
defineEmits(['associate'])

const { t } = useI18n()
const statusLabels = {
  disabled: 'common.status.disabled',
  synced: 'lensAdmin.datasourceDetail.files.syncSynced',
  sync_failed: 'lensAdmin.datasourceDetail.files.syncFailed',
  syncing: 'lensAdmin.table.syncRunning',
  not_synced: 'lensAdmin.table.notSynced',
  available: 'lensAdmin.availability.available',
  unavailable: 'lensAdmin.availability.unavailable',
  error: 'lensAdmin.availability.error',
  unknown: 'lensAdmin.availability.unknown'
}

function sourceDescription(binding) {
  if (binding.item_name) return binding.item_name
  if (binding.item_names?.length) return binding.item_names.join(' · ')
  const key = binding.plugin_key || binding.source_type
  const typeLabel = {
    git: 'Git',
    github: 'GitHub',
    gitlab: 'GitLab',
    jira: 'Jira',
    upload: t('lensAdmin.datasourceWizard.fileUploadTitle'),
    feishu: t('lensAdmin.datasourceWizard.feishu'),
    managed_workspace: t('lensAdmin.datasourceWizard.managedWorkspace')
  }[key]
  return typeLabel || ''
}
</script>

<style scoped>
.assistant-data-access {
  --assistant-data-ok: #1fa56f;
  --assistant-data-failure: #d4503f;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
:global(:root[data-theme='dark']) .assistant-data-access {
  --assistant-data-ok: #49d39a;
  --assistant-data-failure: #f2806f;
}
.assistant-data-access > h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font:
    600 10px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.assistant-data-access > h2::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.assistant-data-rows {
  margin: 0;
  padding: 0;
  list-style: none;
}
.assistant-data-rows li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid var(--sl-border-soft);
}
.assistant-data-rows li:last-child {
  border-bottom: 0;
}
.assistant-data-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
}
.assistant-data-name {
  flex: 1;
  min-width: 0;
  font-size: 12.5px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.assistant-data-name strong {
  color: var(--sl-text-primary);
  display: block;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
}
.assistant-data-name small {
  color: var(--sl-text-subtle);
  font:
    400 12px/1.2 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.assistant-data-state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 42%;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}
.assistant-data-state::before {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--sl-text-subtle);
  content: '';
}
.assistant-data-state:is(
    [data-state='synced'],
    [data-state='available']
  )::before {
  background: var(--assistant-data-ok);
}
.assistant-data-state:is(
    [data-state='sync_failed'],
    [data-state='unavailable'],
    [data-state='error']
  )::before {
  background: var(--assistant-data-failure);
}
.assistant-data-state[data-state='syncing']::before {
  background: var(--sl-accent);
}
.assistant-data-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 28px 16px;
  text-align: center;
}
.assistant-data-empty .assistant-data-icon {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  color: var(--sl-text-subtle);
}
.assistant-data-empty h3 {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.assistant-data-empty p {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.assistant-data-empty-action {
  margin-top: 4px;
}
@media (max-width: 820px) {
  .assistant-data-rows .assistant-data-icon {
    width: 30px;
    height: 30px;
  }
  .assistant-data-name strong {
    font-size: 13px;
  }
  .assistant-data-name small {
    display: block;
    font-size: 10.5px;
  }
  .assistant-data-state {
    font-size: 12px;
    overflow-wrap: anywhere;
  }
}
</style>
