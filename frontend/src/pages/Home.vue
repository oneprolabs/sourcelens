<template>
  <div class="home-shell">
    <div v-if="state === 'loading'" class="home-loading">
      <div class="home-loading-status" role="status">
        <span
          class="home-spinner motion-safe:animate-spin"
          aria-hidden="true"
        />
        <p>{{ t('lens.onboarding.openingWorkspace') }}</p>
      </div>
      <div class="home-workspace-action">
        <button
          v-if="showWorkspaceLink"
          type="button"
          class="home-workspace-link"
          @click="openWorkspace"
        >
          {{ t('lens.onboarding.skipToWorkspace') }}
        </button>
      </div>
    </div>
    <AssistantEmptyState
      v-else
      :variant="state === 'error' ? 'error' : variant"
      :refreshable="true"
      :refreshing="refreshing"
      :error-status="errorStatus"
      @refresh="loadAssistants"
    />
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import AssistantEmptyState from '@/components/lens/AssistantEmptyState.vue'
import { useUserStore } from '@/store/user'
import { listWorkspaceAssistants } from '@/api/lens'
import { useLensStore } from '@/store/lens'
import { readRecentChat, pickRecentAssistant } from '@/utils/recentChat'

const router = useRouter()
const userStore = useUserStore()
const lensStore = useLensStore()
const { t } = useI18n()

const state = ref('loading')
const variant = ref('visitor')
const showWorkspaceLink = ref(false)
const refreshing = ref(false)
const errorStatus = ref(null)
let cancelLoad = () => {}

const loadAssistants = async () => {
  if (refreshing.value) return
  cancelLoad()
  const stayOnCard =
    state.value === 'error' ||
    (state.value === 'empty' && variant.value === 'visitor')
  refreshing.value = stayOnCard
  if (!stayOnCard) state.value = 'loading'
  showWorkspaceLink.value = false
  let canceled = false
  let timeout
  cancelLoad = () => {
    canceled = true
    clearTimeout(timeout)
  }
  try {
    if (!userStore.user) {
      const authenticated = await userStore.checkAuth()
      if (canceled) return
      if (!authenticated) {
        await router.replace({
          path: '/login',
          query: { next: router.currentRoute.value.fullPath }
        })
        return
      }
    }
    if (!stayOnCard) {
      timeout = setTimeout(() => {
        showWorkspaceLink.value = true
      }, 5000)
    }
    const { user, delegation } = userStore
    const assistants = await listWorkspaceAssistants()
    if (
      canceled ||
      user !== userStore.user ||
      delegation !== userStore.delegation
    )
      return
    errorStatus.value = null
    const target = pickRecentAssistant(
      (assistants || []).filter((item) => item.is_enabled !== false),
      readRecentChat(user)
    )
    if (target) {
      const discard = lensStore.stageWorkspaceEntry(
        user,
        delegation,
        target.slug,
        assistants
      )
      try {
        await router.replace(`/lens/assistants/${target.slug}/chat`)
        await nextTick()
      } finally {
        discard()
      }
      return
    }
    variant.value = userStore.userHasFeature('admin_console')
      ? 'admin'
      : 'visitor'
    state.value = 'empty'
  } catch (error) {
    if (canceled) return
    const status = error?.response?.status
    errorStatus.value =
      Number.isInteger(status) && status >= 400 && status <= 599 ? status : null
    state.value = 'error'
  } finally {
    clearTimeout(timeout)
    if (!canceled) refreshing.value = false
  }
}

function openWorkspace() {
  cancelLoad()
  return router.replace('/lens/chat')
}

onMounted(loadAssistants)
onBeforeUnmount(() => cancelLoad())
</script>

<style scoped>
.home-shell {
  @apply h-screen w-full overflow-y-auto;
  /* Keep contents centered when the browser reserves a scrollbar gutter. */
  --home-padding-end: max(8px, calc(100% + 24px - 100vw));
  --home-loading-text: #6b6e77;
  --home-loading-accent: #6384f4;
  --home-loading-link: #4a68d8;
  --home-loading-soft: #eff3ff;
  height: 100dvh;
  background: #f3f3f5;
}

:global(:root[data-theme='dark'] .home-shell) {
  --home-loading-text: #9c9fa9;
  --home-loading-accent: #849df7;
  --home-loading-link: #aebdfb;
  --home-loading-soft: rgb(132 157 247 / 15%);
  background: #1b1c20;
}

.home-loading,
.home-loading-status {
  @apply flex flex-col items-center justify-center gap-3.5;
}

.home-loading {
  @apply min-h-full px-6 py-8 text-center;
}

.home-loading,
.home-shell :deep(.onboarding) {
  padding-inline-end: var(--home-padding-end);
}

.home-loading-status {
  color: var(--home-loading-text);
  font-size: 12px;
  line-height: 1.4;
}

.home-spinner {
  @apply block size-[26px] shrink-0 rounded-full border-[3px];
  border-color: var(--home-loading-soft);
  border-top-color: var(--home-loading-accent);
  animation-duration: 700ms;
}

.home-workspace-action {
  @apply flex h-[30px] items-center justify-center;
}

.home-workspace-link {
  @apply flex min-h-11 min-w-11 items-center justify-center rounded-lg px-3 font-semibold;
  color: var(--home-loading-link);
  font-size: 11.5px;
  line-height: 1.4;
}

.home-workspace-link:hover {
  background: var(--home-loading-soft);
}

.home-workspace-link:focus-visible {
  outline: 2px solid var(--home-loading-link);
  outline-offset: 2px;
}

@media (min-width: 821px) {
  .home-loading-status {
    font-size: 13px;
  }
}
</style>
