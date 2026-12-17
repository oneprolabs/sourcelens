<template>
  <BaseModal
    :show="show"
    :title="title"
    :icon="iconComponent"
    :icon-type="iconType"
    :description-id="message || name || warning ? descriptionId : undefined"
    initial-focus-selector="[data-confirm-cancel]"
    :close-on-backdrop="!loading"
    confirmation
    fit-visual-viewport
    @close="handleCancel"
  >
    <div
      v-if="message || name || warning"
      :id="descriptionId"
      class="space-y-2"
    >
      <p v-if="message" class="confirmation-description">{{ message }}</p>
      <p
        v-if="name"
        class="text-sm font-medium text-theme [overflow-wrap:anywhere]"
      >
        {{ name }}
      </p>
      <p v-if="warning" class="text-sm leading-6 text-warning-700">
        {{ warning }}
      </p>
    </div>

    <div v-if="$slots.default" class="mt-3">
      <slot />
    </div>

    <div v-if="confirmLabel" class="mt-4">
      <label :for="inputId" class="block text-sm font-medium text-ink-700">
        {{ confirmLabel }}
      </label>
      <input
        :id="inputId"
        v-model="typedConfirmation"
        class="form-input mt-1"
        :placeholder="confirmPlaceholder || name"
        :disabled="loading"
        :aria-describedby="confirmHint ? hintId : undefined"
        autocomplete="off"
      />
      <p
        v-if="confirmHint"
        :id="hintId"
        class="mt-1 text-xs leading-5 text-ink-500"
      >
        {{ confirmHint }}
      </p>
    </div>

    <template #footer>
      <BaseButton
        data-confirm-cancel
        variant="outline"
        :disabled="loading"
        @click="handleCancel"
      >
        {{ cancelText }}
      </BaseButton>
      <BaseButton
        :variant="variant"
        :loading="loading"
        :disabled="!canConfirm"
        @click="handleConfirm"
      >
        {{ confirmText }}
      </BaseButton>
    </template>
  </BaseModal>
</template>

<script setup>
import { AlertTriangle, Check, Info, Trash2 } from '@lucide/vue'
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from './BaseButton.vue'
import BaseModal from './BaseModal.vue'

const { t } = useI18n()
const descriptionId = useId()
const inputId = useId()
const hintId = useId()

const props = defineProps({
  show: {
    type: Boolean,
    default: false
  },
  title: {
    type: String,
    default: ''
  },
  message: {
    type: String,
    default: ''
  },
  name: {
    type: String,
    default: ''
  },
  warning: {
    type: String,
    default: ''
  },
  iconType: {
    type: String,
    default: 'error',
    validator: (value) =>
      ['info', 'success', 'warning', 'error'].includes(value)
  },
  variant: {
    type: String,
    default: 'danger',
    validator: (value) =>
      ['primary', 'secondary', 'danger', 'danger-outline'].includes(value)
  },
  confirmText: {
    type: String,
    default: ''
  },
  cancelText: {
    type: String,
    default: ''
  },
  loading: {
    type: Boolean,
    default: false
  },
  confirmLabel: {
    type: String,
    default: ''
  },
  confirmPlaceholder: {
    type: String,
    default: ''
  },
  confirmHint: {
    type: String,
    default: ''
  }
})

const emit = defineEmits(['confirm', 'cancel'])

const typedConfirmation = ref('')

const requiresTypedName = computed(
  () => Boolean(props.confirmLabel) && Boolean(props.name)
)

const canConfirm = computed(
  () => !requiresTypedName.value || typedConfirmation.value === props.name
)

const confirmText = computed(() => props.confirmText || t('common.delete'))
const cancelText = computed(() => props.cancelText || t('common.cancel'))

const icons = {
  info: Info,
  success: Check,
  warning: AlertTriangle,
  error: Trash2
}
const iconComponent = computed(() => icons[props.iconType])

watch(
  () => props.show,
  (show) => {
    if (!show) typedConfirmation.value = ''
  }
)

function handleConfirm() {
  if (!canConfirm.value || props.loading) return
  emit('confirm')
}

function handleCancel() {
  if (props.loading) return
  emit('cancel')
}
</script>
