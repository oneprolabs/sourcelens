<template>
  <div ref="menuRef" class="admin-account">
    <button
      type="button"
      class="admin-account-trigger"
      :aria-expanded="open"
      @click="open = !open"
      @keydown.esc="closeOnEscape"
    >
      <span class="admin-avatar" aria-hidden="true">{{ userInitial }}</span>
      <span class="admin-account-identity">
        <strong>{{ displayName }}</strong>
        <small>{{ identity }}</small>
      </span>
      <MoreHorizontal :size="16" aria-hidden="true" />
    </button>
    <div
      v-if="open"
      class="admin-account-menu sl-dropdown-panel"
      @keydown.esc="closeOnEscape"
    >
      <div class="admin-account-menu-identity">
        <span class="admin-avatar" aria-hidden="true">{{ userInitial }}</span>
        <span>
          <strong :title="displayName">{{ displayName }}</strong>
          <small v-if="email" :title="email">{{ email }}</small>
        </span>
      </div>
      <RouterLink
        v-if="consoleSwitch"
        :to="consoleSwitch.path"
        class="admin-account-action sl-dropdown-item sl-dropdown-list-item"
        @click="open = false"
      >
        <Shield :size="18" aria-hidden="true" />
        <span>{{ t(consoleSwitch.label) }}</span>
      </RouterLink>
      <RouterLink
        :to="{ name: 'LensSmartChat', query: { panel: 'shares' } }"
        class="admin-account-action sl-dropdown-item sl-dropdown-list-item"
      >
        <Share2 :size="18" aria-hidden="true" />
        <span>{{ t('lens.qa.mineEntry') }}</span>
      </RouterLink>
      <button
        type="button"
        class="admin-account-action sl-dropdown-item sl-dropdown-list-item"
        @click="openSettings('profile')"
      >
        <SlidersHorizontal :size="18" aria-hidden="true" />
        <span>{{ t('common.settings') }}</span>
        <span
          v-if="uiStore.hasUnreadReleaseNotes"
          class="admin-account-unread"
          :title="t('settings.modal.releaseNotesUnread')"
        >
          <span aria-hidden="true">{{ t('lens.dock.unreadBadge') }}</span>
          <span class="sr-only">{{
            t('settings.modal.releaseNotesUnread')
          }}</span>
        </span>
      </button>
      <hr />
      <button
        type="button"
        class="admin-account-action sl-dropdown-item sl-dropdown-list-item"
        @click="openSettings('appearance')"
      >
        <Sun :size="18" aria-hidden="true" />
        <span>{{ t('settings.modal.appearance') }}</span>
      </button>
      <button
        type="button"
        class="admin-account-action admin-account-logout sl-dropdown-item sl-dropdown-list-item"
        @click="logout"
      >
        <LogOut :size="18" aria-hidden="true" />
        <span>{{ t('common.logout') }}</span>
      </button>
    </div>
  </div>
</template>

<script setup>
import {
  LogOut,
  MoreHorizontal,
  Share2,
  Shield,
  SlidersHorizontal,
  Sun
} from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useUiStore } from '@/store/ui'
import { useUserStore } from '@/store/user'
import { isPlatformAdmin } from '@/utils/platformAccess'

const { t } = useI18n()
const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const uiStore = useUiStore()
const open = ref(false)
const menuRef = ref(null)
const email = computed(() => userStore.userInfo?.email || '')
function closeOnEscape(event) {
  if (!open.value) return
  event.preventDefault()
  event.stopPropagation()
  open.value = false
  menuRef.value?.querySelector('.admin-account-trigger')?.focus()
}
const displayName = computed(() => {
  const user = userStore.userInfo || {}
  return (
    user.display_name ||
    [user.first_name, user.last_name].filter(Boolean).join(' ') ||
    user.username ||
    t('management.accountFallbackName')
  )
})
const userInitial = computed(
  () => Array.from(displayName.value.trim())[0]?.toUpperCase() || 'U'
)
const identity = computed(() => {
  if (route.meta.console === 'platform') return t('management.platformConsole')
  const user = userStore.userInfo || {}
  const role = t(
    userStore.delegation
      ? 'management.delegatedRole'
      : user.tenant_role === 'tenant_admin'
        ? 'management.tenantAdminRole'
        : 'management.memberRole'
  )
  return [role, userStore.delegation?.tenant?.name || user.tenant?.name]
    .filter(Boolean)
    .join(' · ')
})
const consoleSwitch = computed(() => {
  if (userStore.delegation || !isPlatformAdmin(userStore.userInfo)) return null
  if (route.meta.console === 'tenant') {
    return {
      path: '/management/platform/overview',
      label: 'management.platformConsole'
    }
  }
  if (!userStore.userInfo?.tenant_admin_access) return null
  return {
    path: '/management/overview',
    label: 'management.myTenant'
  }
})
function openSettings(tab) {
  menuRef.value?.querySelector('.admin-account-trigger')?.focus()
  open.value = false
  uiStore.openSettings(tab)
}
async function logout() {
  try {
    await userStore.logout()
  } finally {
    open.value = false
    router.push('/login')
  }
}
function dismiss(event) {
  if (!menuRef.value?.contains(event.target)) open.value = false
}
onMounted(() => document.addEventListener('click', dismiss))
onBeforeUnmount(() => document.removeEventListener('click', dismiss))
</script>
