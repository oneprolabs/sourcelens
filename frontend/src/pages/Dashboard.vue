<template>
  <ErrorPage
    v-if="serviceError"
    :code="serviceError.status"
    :title="t('serviceError.title')"
    :description="t('serviceError.description')"
    :request-id="serviceError.requestId"
    @workspace="openWorkspace"
  >
    <BaseButton variant="outline" :aria-busy="loading" @click="redirectToChat">
      {{ t('applicationError.retry') }}
    </BaseButton>
  </ErrorPage>
  <div
    v-else
    class="flex min-h-screen items-center justify-center bg-surface-sunken"
  >
    <BaseLoading />
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import ErrorPage from '@/components/ui/ErrorPage.vue'
import { useLensStore } from '@/store/lens'

import { useUserStore } from '@/store/user'
import { readRecentChat, pickRecentAssistant } from '@/utils/recentChat'

const userStore = useUserStore()
const router = useRouter()
const lensStore = useLensStore()
const { t } = useI18n()
const loading = ref(false)
const serviceError = ref(null)
let canceled = false

async function redirectToChat() {
  if (loading.value || canceled) return
  loading.value = true
  let assistants
  try {
    assistants = await lensStore.loadAssistants()
  } catch (error) {
    if (canceled) return
    const status = error?.response?.status
    if (Number.isInteger(status) && status >= 500 && status < 600) {
      const id = error.response.headers?.['x-request-id']
      serviceError.value = {
        status,
        requestId: typeof id === 'string' && /^[0-9a-f]{32}$/.test(id) ? id : ''
      }
      return
    }
  } finally {
    loading.value = false
  }
  if (canceled) return

  const target = pickRecentAssistant(
    assistants ?? [],
    readRecentChat(userStore.user)
  )
  await router.replace(target ? `/lens/assistants/${target.slug}/chat` : '/')
}

function openWorkspace() {
  canceled = true
  return router.replace({ name: 'LensSmartChat' })
}

onMounted(redirectToChat)
onBeforeUnmount(() => {
  canceled = true
})
</script>
