<template>
  <div
    ref="layout"
    class="layout-admin fixed inset-0 flex w-full flex-col overflow-hidden"
    :class="{
      'platform-console': isPlatformConsole,
      'admin-sidebar-collapsed': desktopSidebarCollapsed
    }"
    @keydown="handleNavigationKeydown"
  >
    <div
      v-if="!isPlatformConsole && userStore.delegation"
      class="admin-delegation-bar"
    >
      <Shield :size="15" aria-hidden="true" />
      <p
        ref="delegationCopy"
        :tabindex="delegationCopyOverflows ? 0 : undefined"
      >
        <strong>{{
          t(
            isReadonlyDelegation
              ? 'management.readonlyDelegationMode'
              : 'management.delegationMode'
          )
        }}</strong>
        <span>
          ·
          {{
            t(
              isReadonlyDelegation
                ? 'management.readonlyDelegationBanner'
                : 'management.delegationBanner',
              { tenant: userStore.delegation.tenant?.name || '' }
            )
          }}
        </span>
      </p>
      <button
        type="button"
        :aria-label="t('management.exitDelegation')"
        @click="exitDelegation"
      >
        {{ t('management.exitDelegationShort') }}
      </button>
    </div>
    <div class="admin-shell relative flex min-h-0 flex-1 overflow-hidden">
      <component
        :is="isPlatformConsole ? PlatformSidebar : AdminSidebar"
        :show-mobile-menu="showMobileMenu"
        :logo-version="logoVersion"
        @close="closeMobileNavigation"
      />
      <div
        class="admin-main-column flex min-w-0 flex-1 flex-col overflow-hidden"
      >
        <AdminHeader
          :show-mobile-menu="
            isMobile ? showMobileMenu : !desktopSidebarCollapsed
          "
          @open-menu="toggleNavigation"
        />
        <main class="admin-main flex-1 min-w-0 overflow-y-auto">
          <div :key="route.path" class="admin-page-content h-full min-h-0">
            <slot />
          </div>
        </main>
      </div>
    </div>
  </div>
</template>

<script setup>
import { Shield } from '@lucide/vue'
import { useResizeObserver } from '@vueuse/core'
import { computed, nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { endTenantDelegation } from '@/api/platform'
import { useUserStore } from '@/store/user'
import { useIsMobile } from '@/composables/useIsMobile'
import AdminHeader from './AdminHeader.vue'
import AdminSidebar from './AdminSidebar.vue'
import PlatformSidebar from './PlatformSidebar.vue'

const showMobileMenu = ref(false)
const layout = ref(null)
const desktopSidebarCollapsed = ref(false)
const logoVersion = ref(0)
defineExpose({ refreshTenantLogo: () => logoVersion.value++ })
const { isMobile } = useIsMobile(821)
function toggleNavigation() {
  if (!isMobile.value) {
    desktopSidebarCollapsed.value = !desktopSidebarCollapsed.value
    return
  }
  if (showMobileMenu.value) {
    closeMobileNavigation()
    return
  }
  showMobileMenu.value = true
  nextTick(() => {
    if (isMobile.value && showMobileMenu.value)
      layout.value
        ?.querySelector('#admin-sidebar .admin-nav-brand button')
        ?.focus()
  })
}
function closeMobileNavigation() {
  const sidebar = layout.value?.querySelector('#admin-sidebar')
  const restoreFocus =
    sidebar?.contains(document.activeElement) ||
    document.activeElement === document.body
  showMobileMenu.value = false
  if (restoreFocus)
    nextTick(() =>
      layout.value?.querySelector('.admin-navigation-toggle')?.focus()
    )
}
function handleNavigationKeydown(event) {
  if (
    event.defaultPrevented ||
    !isMobile.value ||
    !showMobileMenu.value ||
    !event.target.closest('#admin-sidebar, .admin-navigation-toggle')
  )
    return
  if (event.key === 'Escape') {
    event.preventDefault()
    closeMobileNavigation()
  } else if (event.key === 'Tab') {
    const focusable = [
      ...layout.value.querySelectorAll(
        '#admin-sidebar a[href], #admin-sidebar button:not(:disabled), #admin-sidebar input:not(:disabled), #admin-sidebar select:not(:disabled), #admin-sidebar textarea:not(:disabled), #admin-sidebar [tabindex]:not([tabindex="-1"])'
      )
    ].filter(
      (element) =>
        element.getClientRects().length && !element.closest('[inert]')
    )
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (event.shiftKey && event.target === first) {
      event.preventDefault()
      last?.focus()
    } else if (!event.shiftKey && event.target === last) {
      event.preventDefault()
      first?.focus()
    }
  }
}
const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()
const isPlatformConsole = computed(() => route.meta.console === 'platform')
const isReadonlyDelegation = computed(
  () => userStore.delegation?.mode === 'readonly'
)
const delegationCopy = ref(null)
const delegationCopyOverflows = ref(false)
useResizeObserver(delegationCopy, ([{ target }]) => {
  delegationCopyOverflows.value = target.scrollHeight > target.clientHeight
})

async function exitDelegation() {
  const delegationId = userStore.delegation?.delegation_id
  try {
    if (delegationId) {
      await endTenantDelegation(delegationId)
    }
  } finally {
    userStore.clearDelegation()
    router.push('/management/platform/tenants')
  }
}
</script>
