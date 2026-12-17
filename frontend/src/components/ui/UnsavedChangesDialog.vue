<template>
  <ConfirmDeleteModal
    :show="show"
    :title="t('lensAdmin.messages.unsavedChanges')"
    icon-type="warning"
    variant="primary"
    :confirm-text="t('lensAdmin.messages.discardChanges')"
    :cancel-text="t('common.cancel')"
    @confirm="$emit('discard')"
    @cancel="$emit('keep')"
  />
</template>

<script setup>
import { useI18n } from 'vue-i18n'

import ConfirmDeleteModal from './ConfirmDeleteModal.vue'

defineProps({ show: Boolean })
defineEmits(['discard', 'keep'])

const { t } = useI18n()
</script>
