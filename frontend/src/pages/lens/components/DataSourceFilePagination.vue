<template>
  <div
    class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line px-2 py-1 text-xs"
  >
    <p v-if="total" class="text-ink-500" role="status">
      {{ t('lensAdmin.datasourceDetail.files.progress', { loaded, total }) }}
    </p>
    <p v-if="error && !loading" class="text-danger-600" role="alert">
      {{ t('lensAdmin.datasourceDetail.files.loadFailed') }}
    </p>
    <button
      v-if="hasMore || error"
      type="button"
      class="ml-auto min-h-11 rounded border border-line bg-surface px-3 font-medium text-primary-700 hover:bg-surface-sunken focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500 min-[821px]:min-h-8"
      :aria-disabled="loading || undefined"
      @click="!loading && emit('load', $event.currentTarget)"
    >
      {{
        loading
          ? t('common.loading')
          : error
            ? t('lensAdmin.datasourceDetail.files.retry')
            : t('common.loadMore')
      }}
    </button>
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

defineProps({
  loaded: { type: Number, default: 0 },
  total: { type: Number, default: 0 },
  hasMore: Boolean,
  loading: Boolean,
  error: Boolean
})
const emit = defineEmits(['load'])
const { t } = useI18n()
</script>
