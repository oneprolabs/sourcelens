<template>
  <BaseModal
    :show="show"
    :title="
      t('management.tenantBulk.singleTitle', {
        action: t('catalog.disable'),
        name
      })
    "
    :description-id="descriptionId"
    :icon="TriangleAlert"
    :close-on-backdrop="!loading"
    confirmation
    fit-visual-viewport
    @close="cancel"
  >
    <p :id="descriptionId" class="confirmation-description">
      {{ t('management.tenantBulk.suspendWarning') }}
    </p>
    <form :id="formId" class="suspend-name-field" @submit.prevent="confirm">
      <label :for="inputId">{{ t('management.tenantBulk.confirmName') }}</label>
      <input
        :id="inputId"
        v-model="enteredName"
        :placeholder="name"
        :disabled="loading"
        autocomplete="off"
        spellcheck="false"
        required
      />
    </form>
    <template #footer>
      <BaseButton variant="outline" :disabled="loading" @click="cancel">
        {{ t('common.cancel') }}
      </BaseButton>
      <BaseButton
        class="suspend-confirm"
        type="submit"
        :form="formId"
        variant="danger"
        :disabled="!matchesName"
        :loading="loading"
      >
        {{ t('management.tenantBulk.confirmSuspend') }}
      </BaseButton>
    </template>
  </BaseModal>
</template>

<script setup>
import { TriangleAlert } from '@lucide/vue'
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'
import BaseModal from '@/components/ui/BaseModal.vue'

const props = defineProps({
  show: Boolean,
  name: { type: String, default: '' },
  loading: Boolean
})
const emit = defineEmits(['confirm', 'cancel'])
const { t } = useI18n()
const id = useId()
const descriptionId = `${id}-description`
const formId = `${id}-form`
const inputId = `${id}-name`
const enteredName = ref('')
const matchesName = computed(
  () => !!props.name && enteredName.value === props.name
)

watch([() => props.show, () => props.name], () => {
  enteredName.value = ''
})

function cancel() {
  if (!props.loading) emit('cancel')
}

function confirm() {
  if (matchesName.value && !props.loading) emit('confirm')
}
</script>

<style scoped>
.suspend-name-field {
  display: grid;
  gap: 6px;
  margin-top: 10px;
}
.suspend-name-field label {
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.suspend-name-field input {
  width: 100%;
  min-width: 0;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 13px;
  line-height: 1;
}
.suspend-name-field input:focus-visible {
  border-color: var(--sl-brand-strong);
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 1px;
}
.suspend-confirm {
  line-height: 1;
}
:global(
  :root[data-theme='dark'] button.suspend-confirm[data-variant='danger']
) {
  border-color: transparent;
  background: #f2806f;
  color: #17181c;
}
:global(:root[data-theme='dark'] .suspend-confirm:hover:not(:disabled)) {
  filter: brightness(1.08);
}
@media (min-width: 821px) {
  .suspend-name-field {
    margin-bottom: 14px;
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .suspend-name-field input {
    height: 44px;
    font-size: 16px;
  }
}
@media (max-width: 820px) and (max-height: 350px) {
  :global(
    .modal-confirmation [data-modal-panel] .modal-footer:has(> .suspend-confirm)
  ) {
    gap: 4px;
    padding-block: 5px max(5px, env(safe-area-inset-bottom));
  }
}
</style>
