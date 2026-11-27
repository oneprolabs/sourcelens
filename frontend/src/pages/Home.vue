<template>
  <div class="home-shell">
    <div v-if="state === 'loading'" class="home-loading">
      <BaseLoading />
    </div>
    <AssistantEmptyState
      v-else-if="state === 'empty'"
      :variant="variant"
      :refreshable="true"
      @refresh="loadAssistants"
    />
    <AssistantEmptyState v-else variant="error" @refresh="loadAssistants" />
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import AssistantEmptyState from '@/components/lens/AssistantEmptyState.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { useUserStore } from '@/store/user'
import { listAssistants } from '@/api/lens'
import { readRecentChat, pickRecentAssistant } from '@/utils/recentChat'

const router = useRouter()
const userStore = useUserStore()

const state = ref('loading')
const variant = ref('visitor')

const loadAssistants = async () => {
  state.value = 'loading'
  try {
    const assistants = await listAssistants()
    const target = pickRecentAssistant(
      assistants || [],
      readRecentChat(userStore.user)
    )
    if (target) {
      await router.replace(`/lens/assistants/${target.slug}/chat`)
      return
    }
    variant.value = userStore.userHasFeature('admin_console')
      ? 'admin'
      : 'visitor'
    state.value = 'empty'
  } catch {
    state.value = 'error'
  }
}

onMounted(loadAssistants)
</script>

<style scoped>
.home-shell {
  @apply h-screen w-full overflow-y-auto;
  background: #f3f3f5;
}

:global(:root[data-theme='dark'] .home-shell) {
  background: #1b1c20;
}

.home-loading {
  @apply flex h-full w-full items-center justify-center;
}
</style>
