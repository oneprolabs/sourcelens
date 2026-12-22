<template>
  <BaseSelect
    v-if="offersSubscription || modelValue === 'instance_managed'"
    :model-value="modelValue"
    :label="t('lensAdmin.assistantRuntime.modelSource')"
    :help="t(`lensAdmin.assistantRuntime.subscriptionStatus.${status}`)"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <option value="platform_managed">
      {{ t('lensAdmin.assistantRuntime.platformSource') }}
    </option>
    <option
      value="instance_managed"
      :disabled="!offersSubscription || status !== 'authorized' || !eligible"
    >
      {{ t('lensAdmin.assistantRuntime.subscriptionSource') }}
    </option>
  </BaseSelect>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseSelect from '@/components/ui/BaseSelect.vue'

const props = defineProps({
  modelValue: { type: String, required: true },
  connections: { type: Array, default: () => [] },
  connectionRef: { type: String, required: true },
  eligible: { type: Boolean, default: true }
})
defineEmits(['update:modelValue'])
const { t } = useI18n()
const connection = computed(() =>
  props.connections.find((item) => item.ref === props.connectionRef)
)
const offersSubscription = computed(() =>
  connection.value?.allowed_model_modes?.includes('instance_managed')
)
const status = computed(
  () =>
    (!props.eligible && 'private_only') ||
    connection.value?.subscription_status ||
    'unavailable'
)
</script>
