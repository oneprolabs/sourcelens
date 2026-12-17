<template>
  <ConfirmDeleteModal
    :show="show"
    :title="t('lensAdmin.messages.discardTitle')"
    :message="t('lensAdmin.messages.discardMessage')"
    icon-type="warning"
    :confirm-text="t('lensAdmin.messages.discardChanges')"
    :cancel-text="t('lensAdmin.messages.keepEditing')"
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
