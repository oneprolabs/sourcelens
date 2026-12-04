<template>
  <div
    :data-assistant-resource="kind"
    tabindex="-1"
    class="my-2 space-y-2 text-sm text-ink-600"
  >
    <p v-if="message" role="status">{{ message }}</p>
    <BaseButton
      v-if="status === 'error'"
      type="button"
      size="sm"
      variant="outline"
      @click="$emit('refresh')"
    >
      {{ t('common.retry') }}
    </BaseButton>
    <BaseButton
      v-else-if="canCreate && status !== 'forbidden' && !pending"
      type="button"
      size="sm"
      variant="outline"
      :disabled="busy || status === 'loading'"
      @click="$emit('create')"
    >
      {{ t(`lensAdmin.creation.addResource.${kind}`) }}
    </BaseButton>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'

const props = defineProps({
  kind: { type: String, required: true },
  status: { type: String, default: 'ready' },
  canCreate: Boolean,
  busy: Boolean,
  opening: Boolean,
  pending: Boolean,
  available: Boolean,
  hasEntries: Boolean,
  notice: { type: String, default: '' }
})
defineEmits(['create', 'refresh'])

const { t } = useI18n()
const message = computed(() => {
  if (props.opening || props.status === 'loading') return t('common.loading')
  if (props.status === 'forbidden')
    return t('lensAdmin.creation.resourcePermission')
  if (props.status === 'error')
    return t(
      props.pending
        ? 'lensAdmin.creation.resourceSavedRefreshFailed'
        : 'lensAdmin.creation.resourceLoadFailed'
    )
  if (props.notice) return props.notice
  if (props.available) return ''
  if (!props.canCreate) return t('lensAdmin.creation.resourcePermission')
  return t(
    props.hasEntries
      ? 'lensAdmin.creation.resourceIneligible'
      : 'lensAdmin.creation.resourceEmpty'
  )
})
</script>
