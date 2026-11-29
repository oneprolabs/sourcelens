<template>
  <ErrorPage
    :key="code"
    :code="code"
    :title="t(code === 403 ? 'forbiddenPage.title' : 'notFound.pageTitle')"
    :description="
      t(code === 403 ? 'forbiddenPage.description' : 'notFound.pageDescription')
    "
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

defineProps({ code: { type: Number, default: 404 } })

const router = useRouter()
const { t } = useI18n()

const goHome = () => {
  router.push('/dashboard')
}

const goBack = () => {
  const previous = router.options.history.state.back
  if (typeof previous === 'string') {
    const { name } = router.resolve(previous)
    if (name && !['CatchAll', 'NotFound', 'Forbidden'].includes(name)) {
      router.back()
      return
    }
  }
  router.replace('/dashboard')
}
</script>
