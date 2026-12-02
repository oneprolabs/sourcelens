<template>
  <span v-if="loading" class="sr-only" role="status">
    {{ t('common.loading') }}
  </span>
  <ListResultState error :error-message="errorMessage">
    <template #retry-action>
      <BaseButton
        class="catalog-retry"
        size="sm"
        :aria-disabled="loading"
        @click="retry"
      >
        <RefreshCw
          :size="14"
          :class="{ 'motion-safe:animate-spin': loading }"
          aria-hidden="true"
        />
        {{ t('common.tryAgain') }}
      </BaseButton>
    </template>
  </ListResultState>
</template>

<script setup>
import { RefreshCw } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import BaseButton from '@/components/ui/BaseButton.vue'

import ListResultState from './ListResultState.vue'

const props = defineProps({
  loading: Boolean,
  errorMessage: { type: String, default: '' }
})
const emit = defineEmits(['retry'])
const { t } = useI18n()

function retry(event) {
  if (!props.loading) emit('retry', event.currentTarget)
}
</script>

<style scoped>
.catalog-retry {
  position: relative;
  height: 36px;
  gap: 6px;
  padding-inline: 18px;
  border-radius: 999px;
  font-size: 12.5px;
}
.catalog-retry[aria-disabled='true'] {
  cursor: wait;
}
@media (width < 821px), (hover: none), (any-pointer: coarse) {
  .catalog-retry::after {
    position: absolute;
    inset: -5px 0;
    content: '';
  }
}
</style>
