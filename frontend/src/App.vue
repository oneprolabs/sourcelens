<template>
  <div id="app" class="min-h-screen bg-surface-sunken">
    <ErrorBoundary>
      <router-view v-slot="{ Component, route }">
        <KeepAlive
          v-if="route.meta.workspaceView"
          :key="workspaceScope"
          :include="workspaceViews"
        >
          <component :is="Component" />
        </KeepAlive>
        <component
          :is="Component"
          v-else
          :key="route.meta.notificationScope || route.meta.modelScope"
        />
      </router-view>
    </ErrorBoundary>
    <Teleport to="body">
      <UserSettingsModal
        v-if="settingsRequested"
        :show="uiStore.settingsOpen"
        @close="uiStore.closeSettings()"
      />
    </Teleport>
    <ActivityNotificationStack />
    <Toast />
    <RouteLoadNotice />
  </div>
</template>

<script setup>
import {
  computed,
  defineAsyncComponent,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from 'vue'
import { useRouter } from 'vue-router'

import { useSessionActivity } from '@/composables/useSessionActivity'
import { useUserStore } from '@/store/user'
import { useUiStore } from '@/store/ui'
import { usePreferencesStore } from '@/store/preferences'
import ErrorBoundary from '@/components/ui/ErrorBoundary.vue'
import ActivityNotificationStack from '@/components/ui/ActivityNotificationStack.vue'
import RouteLoadNotice from '@/components/ui/RouteLoadNotice.vue'
import Toast from '@/components/ui/Toast.vue'
import {
  readUnreadSessions,
  UNREAD_STORAGE_KEY
} from '@/utils/answerCompletionNotifications'
import { stopRunCompletionTracking } from '@/utils/runCompletionTracking'

const UserSettingsModal = defineAsyncComponent(
  () => import('@/components/settings/UserSettingsModal.vue')
)

const userStore = useUserStore()
const router = useRouter()
const uiStore = useUiStore()
const preferencesStore = usePreferencesStore()
const sessionActivity = useSessionActivity()
const workspaceScope = ref(0)
const workspaceViews = computed(() => {
  const workspace = router.currentRoute.value.meta.workspaceView
  const { delegation, isAuthenticated } = userStore
  return workspace &&
    isAuthenticated &&
    (!delegation || Date.parse(delegation.expires_at) > Date.now())
    ? ['Chat', 'Reports']
    : []
})
watch(
  [() => userStore.user, () => userStore.delegation],
  ([, delegation], [previousUser, previousDelegation]) => {
    if (previousUser || delegation !== previousDelegation) {
      workspaceScope.value += 1
    }
  },
  { flush: 'sync' }
)
const settingsRequested = ref(false)
watch(
  () => uiStore.settingsOpen,
  (open) => {
    if (open) settingsRequested.value = true
  },
  { immediate: true }
)

function refreshUnreadSessions() {
  sessionActivity.setUnreadSessions(readUnreadSessions(window.localStorage))
}

function handleCompletionStorage(event) {
  if (event.key === UNREAD_STORAGE_KEY) {
    refreshUnreadSessions()
  }
  if (event.key === 'answerCompletionIndicator') {
    preferencesStore.answerCompletionIndicator = event.newValue !== 'false'
  }
  if (event.key === 'nativeBrowserNotifications') {
    preferencesStore.nativeBrowserNotifications = event.newValue === 'true'
  }
}

watch(
  () => preferencesStore.answerCompletionIndicator,
  () => {
    refreshUnreadSessions()
  }
)

watch(
  () => userStore.token,
  (token, previousToken) => {
    if (previousToken && token !== previousToken) {
      stopRunCompletionTracking()
      sessionActivity.clearSessionActivity()
    }
  }
)

// Initialize app
onMounted(async () => {
  window.addEventListener('storage', handleCompletionStorage)
  refreshUnreadSessions()
  try {
    await router.isReady()
    if (
      !router.currentRoute.value.meta.requiresAuth &&
      !userStore.user &&
      localStorage.getItem('access_token')
    ) {
      await userStore.checkAuth()
    }
  } catch {
    // Protected pages handle authentication and recovery on entry.
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('storage', handleCompletionStorage)
})
</script>
