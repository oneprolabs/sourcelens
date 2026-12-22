<template>
  <BaseSelect
    :model-value="modelValue"
    :label="t('lensAdmin.assistantRuntime.connection')"
    :help="modelValue ? t(modelSource === 'instance_managed'
      ? 'lensAdmin.assistantRuntime.personalSubscriptionHint'
      : 'lensAdmin.assistantRuntime.platformGateway') : ''"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <option value="">Deep Agents</option>
    <option
      v-if="modelValue && !connections.some(({ ref }) => ref === modelValue)"
      :value="modelValue"
      disabled
    >
      Codex ACP
    </option>
    <option
      v-for="connection in connections"
      :key="connection.ref"
      :value="connection.ref"
    >
      {{ connection.name }}
    </option>
  </BaseSelect>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

import BaseSelect from '@/components/ui/BaseSelect.vue'

defineProps({
  modelValue: { type: String, default: '' },
  modelSource: { type: String, default: 'platform_managed' },
  connections: { type: Array, default: () => [] }
})
defineEmits(['update:modelValue'])
const { t } = useI18n()
</script>
