<template>
  <ErrorPage
    v-if="hasError"
    :code="500"
    :title="t('applicationError.title')"
    :description="t('applicationError.description')"
    @workspace="goToWorkspace"
  >
    <BaseButton variant="outline" @click="retry">
      {{ t('applicationError.retry') }}
    </BaseButton>
  </ErrorPage>

  <slot v-else />
</template>

<script setup>
import { onErrorCaptured, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import BaseButton from './BaseButton.vue'
import ErrorPage from './ErrorPage.vue'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const hasError = ref(false)

onErrorCaptured((error, _instance, info) => {
  console.error('Component error:', error)
  console.error('Error info:', info)
  hasError.value = true
  return false
})

function retry() {
  hasError.value = false
}

function goToWorkspace() {
  if (route.name === 'Dashboard') {
    retry()
  } else {
    void router.replace({ name: 'Dashboard' })
  }
}

watch(() => route.fullPath, retry)
</script>
