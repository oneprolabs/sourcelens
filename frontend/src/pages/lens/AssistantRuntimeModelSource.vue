<template>
  <div class="contents">
    <BaseSelect
      v-if="connection"
      :model-value="source"
      :label="t('lensAdmin.assistantRuntime.modelSource')"
      :help="t(`lensAdmin.assistantRuntime.subscriptionStatus.${status}`)"
      :variant="variant"
      disabled
    >
      <option :value="source">{{ source === 'instance_managed'
        ? t('lensAdmin.assistantRuntime.subscriptionSource')
        : t('lensAdmin.assistantRuntime.platformSource') }}</option>
    </BaseSelect>
    <BaseSelect
      v-if="source === 'instance_managed'"
      :model-value="subscriptionModelId"
      :label="t('lensAdmin.assistantRuntime.subscriptionModel')"
      :help="
        status === 'authorized' && !models.length
          ? t('lensAdmin.assistantRuntime.subscriptionModelsEmpty')
          : undefined
      "
      :variant="variant"
      :disabled="disabled"
      @update:model-value="$emit('update:subscriptionModelId', $event)"
    >
      <option value="">
        {{ t('lensAdmin.assistantRuntime.subscriptionDefaultModel') }}
      </option>
      <option v-if="missingModel" :value="subscriptionModelId" disabled>
        {{
          t('lensAdmin.assistantRuntime.subscriptionModelUnavailable', {
            model: subscriptionModelId
          })
        }}
      </option>
      <option v-for="model in models" :key="model.id" :value="model.id">
        {{ model.name }}
      </option>
    </BaseSelect>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseSelect from '@/components/ui/BaseSelect.vue'

const props = defineProps({
  modelValue: { type: String, required: true },
  subscriptionModelId: { type: String, default: '' },
  connections: { type: Array, default: () => [] },
  connectionRef: { type: String, required: true },
  disabled: Boolean,
  variant: { type: String, default: 'default' }
})
defineEmits(['update:subscriptionModelId'])
const { t } = useI18n()
const connection = computed(() =>
  props.connections.find((item) => item.ref === props.connectionRef)
)
const source = computed(() => connection.value?.model_source || props.modelValue)
const models = computed(() => connection.value?.subscription_models || [])
const missingModel = computed(
  () =>
    Boolean(props.subscriptionModelId) &&
    !models.value.some(({ id }) => id === props.subscriptionModelId)
)
const status = computed(
  () =>
    connection.value?.subscription_status ||
    'unavailable'
)
</script>
