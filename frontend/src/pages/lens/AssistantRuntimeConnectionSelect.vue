<template>
  <div class="min-w-0">
    <BaseSelect
      :model-value="modelValue"
      :label="t('lensAdmin.assistantRuntime.connection')"
      :disabled="disabled"
      :variant="variant"
      @update:model-value="$emit('update:modelValue', $event)"
    >
      <option v-if="!modelValue" value="" disabled>{{ t('lensAdmin.assistantRuntime.selectConnection') }}</option>
      <option v-if="modelValue && !selectedRuntime" :value="modelValue" disabled>
        {{ connectionName || t('lensAdmin.assistantRuntime.unavailable') }}
      </option>
      <option v-for="connection in connections" :key="connection.ref" :value="connection.ref">
        {{ connection.built_in ? connectionLabel(connection) : `${connection.name} · ${runtimeLabel(connection)}` }}
      </option>
      <template #selected="{ option }">
        <span class="flex min-w-0 items-center gap-2">
          <RuntimePluginIcon v-if="selectedRuntime" :name="selectedRuntime.runtime_icon" :size="16" class="shrink-0" />
          <span class="truncate">{{ selectedRuntime ? connectionLabel(selectedRuntime) : option?.label }}</span>
        </span>
      </template>
      <template #option="{ option }">
        <span v-if="connectionByRef.get(option.value)" class="flex items-center gap-2">
          <RuntimePluginIcon :name="connectionByRef.get(option.value).runtime_icon" :size="16" class="shrink-0" />
          <span>{{ option.label }}</span>
        </span>
        <span v-else>{{ option.label }}</span>
      </template>
    </BaseSelect>
    <div v-if="selectedRuntime" class="mt-2 grid gap-1 text-xs leading-relaxed text-theme-muted">
      <p>{{ t(`lensAdmin.assistantRuntime.${modelSourceHint}`) }}</p>
      <p v-if="modelLabel" class="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
        <span>{{ t('lensAdmin.assistantRuntime.modelInUse') }}</span>
        <span class="break-words font-medium text-theme-secondary">{{ modelLabel }}</span>
      </p>
    </div>
    <p v-else-if="modelValue && !disabled" class="mt-2 text-xs text-theme-muted" role="status">
      {{ t('lensAdmin.assistantRuntime.connectionUnavailable') }}
    </p>
    <p
      v-if="!disabled && !connections.length"
      class="mt-2 text-xs leading-relaxed text-warning-700"
      role="status"
    >
      {{ t('lensAdmin.assistantRuntime.noConnections') }}
      <router-link
        to="/management/lens/resources/connections?view=runtime"
        target="_blank"
        rel="noopener"
        class="ml-1 font-medium text-brand-700 underline underline-offset-2 hover:text-brand-800"
      >
        {{ t('lensAdmin.assistantRuntime.configureConnections') }}
      </router-link>
    </p>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseSelect from '@/components/ui/BaseSelect.vue'
import RuntimePluginIcon from '@/components/ui/RuntimePluginIcon.vue'
import { useRuntimeLabels } from '@/composables/useRuntimeLabels'

const props = defineProps({
  modelValue: { type: String, default: '' },
  connectionName: { type: String, default: '' },
  modelSource: { type: String, default: 'platform_managed' },
  modelOverride: Boolean,
  modelLabel: { type: String, default: '' },
  connections: { type: Array, default: () => [] },
  disabled: Boolean,
  variant: { type: String, default: 'default' }
})
defineEmits(['update:modelValue'])
const { t } = useI18n()
const { connectionLabel, runtimeLabel } = useRuntimeLabels()
const connectionByRef = computed(() => new Map(props.connections.map((item) => [item.ref, item])))
const selectedRuntime = computed(() => connectionByRef.value.get(props.modelValue))
const modelSourceHint = computed(() => {
  if (props.modelSource === 'instance_managed') return 'tenantSubscriptionHint'
  if (props.modelOverride) return 'platformOverride'
  return selectedRuntime.value?.default_model_ref ? 'platformConnectionDefault' : 'platformGateway'
})
</script>
