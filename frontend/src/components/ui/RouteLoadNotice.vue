<template>
  <Teleport to="body">
    <div
      v-if="showRefresh"
      class="fixed inset-x-4 top-4 z-[9998] mx-auto max-w-md rounded-lg border border-line bg-surface p-4 shadow-lg"
    >
      <p class="text-sm text-ink-900" role="alert">
        {{ t('routeLoadError.message') }}
      </p>
      <div class="mt-3 flex flex-wrap justify-end gap-2">
        <BaseButton size="sm" variant="outline" @click="dismiss">
          {{ t('common.close') }}
        </BaseButton>
        <BaseButton size="sm" @click="refreshPage">
          {{ t('routeLoadError.refresh') }}
        </BaseButton>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { routeLoadRecovery } from '@/router/routeLoadRecovery'
import BaseButton from './BaseButton.vue'

const { t } = useI18n()
const { showRefresh, dismiss } = routeLoadRecovery

function refreshPage() {
  window.location.reload()
}
</script>
