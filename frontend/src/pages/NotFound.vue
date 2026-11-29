<template>
  <ErrorPage
    :code="404"
    :title="t('notFound.pageTitle')"
    :description="t('notFound.pageDescription')"
    @workspace="goHome"
  >
    <BaseButton variant="outline" @click="goBack">
      {{ t('notFound.goBack') }}
    </BaseButton>
  </ErrorPage>
</template>

<script setup>
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import BaseButton from '@/components/ui/BaseButton.vue'
import ErrorPage from '@/components/ui/ErrorPage.vue'

const router = useRouter()
const { t } = useI18n()

const goHome = () => {
  router.push('/dashboard')
}

const goBack = () => {
  const previous = router.options.history.state.back
  if (typeof previous === 'string') {
    const { name } = router.resolve(previous)
    if (name && name !== 'CatchAll' && name !== 'NotFound') {
      router.back()
      return
    }
  }
  router.replace('/dashboard')
}
</script>
