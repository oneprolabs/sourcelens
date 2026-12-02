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
    <template v-if="canGoBack" #recovery>
      <BaseButton variant="ghost" @click="router.back()">
        {{ t('notFound.goBack') }}
      </BaseButton>
    </template>
  </ErrorPage>
</template>

<script setup>
import { computed } from 'vue'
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

const canGoBack = computed(() => {
  const { fullPath } = router.currentRoute.value
  const previous = router.options.history.state.back
  if (typeof previous !== 'string' || previous === fullPath) return false
  const { name } = router.resolve(previous)
  return !!name && !['CatchAll', 'NotFound', 'Forbidden'].includes(name)
})
</script>
