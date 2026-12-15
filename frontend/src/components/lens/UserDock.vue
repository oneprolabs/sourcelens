<template>
  <button
    v-if="isAnonymous"
    type="button"
    class="anon-login-btn"
    :class="{ 'anon-login-btn-collapsed': isCollapsed }"
    :title="t('auth.signIn')"
    @click="$emit('require-login')"
  >
    <LogIn :size="18" :stroke-width="2" aria-hidden="true" />
    <span v-if="!isCollapsed">{{ t('auth.signIn') }}</span>
  </button>

  <div
    v-else
    ref="dockMenuRef"
    class="dock-menu-wrap"
    :class="{ 'dock-compact': isCollapsed }"
    @keydown.esc="closeOnEscape"
  >
    <button
      ref="trigger"
      class="dock-trigger sl-dropdown-trigger"
      :class="{ 'sl-dropdown-icon-trigger': isCollapsed }"
      :aria-expanded="dockMenuOpen"
      :aria-controls="dockMenuOpen ? menuId : undefined"
      :aria-label="isCollapsed ? displayName : undefined"
      type="button"
      @click="dockMenuOpen = !dockMenuOpen"
    >
      <span class="dock-avatar" aria-hidden="true">{{ userInitial }}</span>
      <span v-if="!isCollapsed" class="dock-trigger-identity">
        <span class="dock-name" :title="displayName">{{ displayName }}</span>
        <small class="dock-subtitle" :title="subtitle">{{ subtitle }}</small>
      </span>
      <Ellipsis
        v-if="!isCollapsed"
        class="dock-more"
        :size="14"
        :stroke-width="1.8"
        aria-hidden="true"
      />
    </button>

    <div
      v-if="dockMenuOpen"
      :id="menuId"
      class="dock-menu sl-dropdown-panel"
      :style="{ '--dock-footer-height': dockHeight + 'px' }"
    >
      <div class="dock-identity">
        <span class="dock-avatar" aria-hidden="true">{{ userInitial }}</span>
        <span class="dock-menu-identity">
          <strong :title="displayName">{{ displayName }}</strong>
          <small
            v-if="accountEmail"
            class="dock-identity-email"
            :title="accountEmail"
            >{{ accountEmail }}</small
          >
        </span>
      </div>
      <template v-if="isAdmin">
        <router-link
          :to="getManagementEntry(userStore.userInfo)"
          class="dock-link sl-dropdown-item sl-dropdown-list-item"
          @click="openAdminConsole"
        >
          <Shield :size="18" aria-hidden="true" />
          <span>{{ t(managementLabel) }}</span>
        </router-link>
        <button
          v-if="
            isPlatformAdmin(userStore.userInfo) &&
            userStore.userInfo?.tenant_admin_access
          "
          type="button"
          class="dock-link sl-dropdown-item sl-dropdown-list-item"
          :disabled="enteringMyTenant"
          @click="openMyTenant"
        >
          <Shield :size="18" aria-hidden="true" />
          <span>{{ t('management.myTenant') }}</span>
        </button>
        <hr />
      </template>
      <button
        type="button"
        class="dock-link sl-dropdown-item sl-dropdown-list-item"
        @click="openMyShares"
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="18" cy="5" r="2.5" />
          <circle cx="6" cy="12" r="2.5" />
          <circle cx="18" cy="19" r="2.5" />
          <path d="m8.2 10.8 7.6-4.6M8.2 13.2l7.6 4.6" />
        </svg>
        <span>{{ t('lens.qa.mineEntry') }}</span>
      </button>
      <button
        type="button"
        class="dock-link sl-dropdown-item sl-dropdown-list-item"
        @click="openSettings('profile')"
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M4 7h10M18 7h2M4 17h2M10 17h10" />
          <circle cx="16" cy="7" r="2" />
          <circle cx="8" cy="17" r="2" />
        </svg>
        <span>{{ t('common.settings') }}</span>
        <span
          v-if="uiStore.hasUnreadReleaseNotes"
          class="dock-unread-indicator"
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
        class="dock-link sl-dropdown-item sl-dropdown-list-item"
        @click="openSettings('appearance')"
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4" />
          <path
            d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"
          />
        </svg>
        <span>{{ t('settings.modal.appearance') }}</span>
      </button>
      <button
        type="button"
        class="dock-link sl-dropdown-item sl-dropdown-list-item"
        @click="openGuide"
      >
        <CircleHelp :size="18" aria-hidden="true" />
        <span>{{ t('lens.dock.guide') }}</span>
      </button>
      <button
        type="button"
        class="dock-link dock-logout sl-dropdown-item sl-dropdown-list-item"
        @click="handleLogout"
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M10 4H5v16h5M15 8l4 4-4 4M19 12H9" />
        </svg>
        <span>{{ t('common.logout') }}</span>
      </button>
    </div>
  </div>

  <BaseModal
    :show="guideOpen"
    :title="t('lens.dock.guide')"
    @close="guideOpen = false"
  >
    <dl class="space-y-4 text-sm leading-relaxed">
      <div>
        <dt class="font-semibold text-theme">{{ t('lens.dock.mention') }}</dt>
        <dd class="mt-1 text-theme-secondary">
          {{ t('lens.dock.mentionHelp') }}
        </dd>
      </div>
      <div>
        <dt class="font-semibold text-theme">
          {{ t('lens.chat.deepThinking') }}
        </dt>
        <dd class="mt-1 text-theme-secondary">
          {{ t('lens.chat.deepThinkingHint') }}
        </dd>
      </div>
    </dl>
    <template #footer>
      <BaseButton variant="outline" @click="guideOpen = false">
        {{ t('common.close') }}
      </BaseButton>
    </template>
  </BaseModal>
</template>

<script setup>
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { onClickOutside, useElementSize } from '@vueuse/core'
import { CircleHelp, Ellipsis, LogIn, Shield } from '@lucide/vue'

import BaseButton from '@/components/ui/BaseButton.vue'
import { endTenantDelegation } from '@/api/platform'
import BaseModal from '@/components/ui/BaseModal.vue'
import { useToast } from '@/composables/useToast'
import { useUiStore } from '@/store/ui'
import { useUserStore } from '@/store/user'
import {
  getManagementEntry,
  isPlatformAdmin,
  saveAdminReturnPath
} from '@/utils/platformAccess'

const props = defineProps({
  collapsed: { type: Boolean, default: false },
  isMobile: { type: Boolean, default: false }
})
const emit = defineEmits(['require-login', 'open-my-shares'])

const { t } = useI18n()
const router = useRouter()
const userStore = useUserStore()
const { showError } = useToast()
const uiStore = useUiStore()
const menuId = useId()

const dockMenuOpen = ref(false)
const enteringMyTenant = ref(false)
const guideOpen = ref(false)
const dockMenuRef = ref(null)
const trigger = ref(null)
const { height: dockHeight } = useElementSize(dockMenuRef)
const isCollapsed = computed(() => props.collapsed && !props.isMobile)
const isAnonymous = computed(() => !userStore.isAuthenticated)
const isAdmin = computed(() => userStore.userHasFeature('admin_console'))
const managementLabel = computed(() =>
  isPlatformAdmin(userStore.userInfo)
    ? 'management.platformConsole'
    : 'management.tenantManagement'
)
const accountEmail = computed(() => userStore.userInfo?.email || '')

const displayName = computed(() => {
  const user = userStore.userInfo || {}
  return (
    user.display_name ||
    [user.first_name, user.last_name].filter(Boolean).join(' ') ||
    user.username ||
    accountEmail.value ||
    t('platforms.workspace')
  )
})
const userInitial = computed(
  () => Array.from(displayName.value.trim())[0]?.toUpperCase() || 'U'
)

const subtitle = computed(() => {
  const { tenant, tenant_role: role } = userStore.userInfo || {}
  if (isPlatformAdmin(userStore.userInfo))
    return t('management.platformConsole')
  if (!tenant?.name) return t('platforms.workspace')
  return [
    role === 'tenant_admin'
      ? t('management.tenantAdminRole')
      : role === 'member'
        ? t('management.memberRole')
        : '',
    tenant.name
  ]
    .filter(Boolean)
    .join(' · ')
})

watch(
  () => props.isMobile,
  () => {
    dockMenuOpen.value = false
  }
)

onClickOutside(dockMenuRef, () => {
  dockMenuOpen.value = false
})

function closeOnEscape(event) {
  if (!dockMenuOpen.value) return
  event.stopPropagation()
  event.preventDefault()
  dockMenuOpen.value = false
  trigger.value?.focus()
}

function openGuide() {
  trigger.value?.focus()
  dockMenuOpen.value = false
  guideOpen.value = true
}

function openMyShares() {
  emit('open-my-shares')
  dockMenuOpen.value = false
}

function openAdminConsole() {
  saveAdminReturnPath(router.currentRoute.value.fullPath)
  dockMenuOpen.value = false
}

async function openMyTenant() {
  if (enteringMyTenant.value) return
  enteringMyTenant.value = true
  const userId = userStore.userInfo?.id
  const delegationId = userStore.delegation?.delegation_id
  try {
    if (delegationId) {
      try {
        await endTenantDelegation(delegationId)
      } catch {
        showError(t('management.delegationFailed'))
        return
      }
      if (
        userStore.userInfo?.id !== userId ||
        userStore.delegation?.delegation_id !== delegationId ||
        !isPlatformAdmin(userStore.userInfo) ||
        !userStore.userInfo?.tenant_admin_access
      )
        return
      userStore.clearDelegation()
    }
    openAdminConsole()
    await router.push('/management/overview')
  } finally {
    enteringMyTenant.value = false
  }
}

function openSettings(tab) {
  trigger.value?.focus()
  uiStore.openSettings(tab)
  dockMenuOpen.value = false
}

async function handleLogout() {
  try {
    await userStore.logout()
  } catch {
    // Fall through to local redirect.
  } finally {
    dockMenuOpen.value = false
    await router.push('/login')
  }
}
</script>

<style scoped>
.dock-menu-wrap {
  --dock-trigger-slot: 47.2px;
  position: relative;
  display: flex;
  flex-direction: column;
  color: var(--dock-ink, #17181c);
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    BlinkMacSystemFont,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    system-ui,
    sans-serif;
}

.dock-trigger {
  @apply flex w-full min-w-0 items-center gap-[9px] px-1.5 text-left transition-colors;
  margin-block: max(
    0px,
    calc((var(--dock-trigger-slot) - var(--sl-dropdown-height)) / 2)
  );
  border-radius: 14px;
}
.dock-trigger:hover,
.dock-trigger[aria-expanded='true']:focus-visible {
  background: var(--dock-trigger-hover, #ebebef);
}
.dock-compact .dock-trigger {
  @apply mx-auto justify-center p-0;
}
.dock-trigger-identity,
.dock-menu-identity {
  @apply flex min-w-0 flex-col;
}
.dock-trigger-identity {
  @apply flex-1;
  gap: 4px;
  padding-bottom: 1px;
}
.dock-name,
.dock-subtitle,
.dock-menu-identity :is(strong, small) {
  @apply truncate;
}
.dock-name {
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.dock-subtitle {
  color: var(--dock-muted, #676a75);
  font-size: 13px;
  line-height: 1.4;
}
.dock-more {
  @apply shrink-0;
  color: var(--dock-muted, #676a75);
  translate: 0 -2px;
}

.dock-avatar {
  @apply flex h-7 w-7 shrink-0 items-center justify-center rounded-full font-semibold;
  background: linear-gradient(135deg, #8aa5fa, #6384f4);
  color: #111c46;
  font-size: 11px;
  line-height: 1;
}

.dock-menu {
  @apply absolute inset-x-1 z-40 overflow-y-auto overscroll-contain p-2;
  --dock-menu-offset: calc(var(--dock-footer-height) + 16px);
  bottom: var(--dock-menu-offset);
  max-height: calc(
    var(--chat-viewport-height, 100dvh) - var(--dock-menu-offset) - 16px -
      env(safe-area-inset-top) - env(safe-area-inset-bottom)
  );
  scroll-padding-block: 8px;
  border-color: var(--dock-line, #e8e8ec);
  background: var(--dock-raised, #fff);
  box-shadow:
    0 12px 40px rgb(23 24 28 / 16%),
    0 2px 8px rgb(23 24 28 / 6%);
}
.dock-compact .dock-menu {
  left: 0;
  right: auto;
  width: 258px;
}
.dock-identity {
  @apply mb-1 flex items-center gap-[11px] border-b px-2.5 pb-3 pt-2.5;
  border-color: var(--dock-line, #e8e8ec);
}
.dock-identity .dock-avatar {
  @apply h-[38px] w-[38px] text-sm;
}
.dock-menu-identity {
  @apply gap-[3px];
  letter-spacing: 0.07px;
}
.dock-menu-identity strong {
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.2;
}
.dock-identity-email {
  color: var(--dock-muted, #676a75);
  font-size: 12px;
  line-height: 1.2;
}
.dock-menu hr {
  margin: 6px 4px;
  border-color: var(--dock-line, #e8e8ec);
}
.dock-link {
  @apply flex w-full items-center gap-3 px-3 text-left font-medium transition-colors;
}
.dock-link > svg {
  @apply shrink-0;
  opacity: 0.75;
}
.dock-link:hover {
  background: var(--dock-hover, #ececf0);
}
.dock-logout {
  color: var(--dock-danger, #b83b28);
}
.dock-logout > svg {
  opacity: 1;
}
.dock-unread-indicator {
  @apply ml-auto min-w-[29px] shrink-0 rounded-full px-2 text-center text-[9px] font-semibold leading-4;
  background: var(--dock-badge-bg, #eef2ff);
  color: var(--dock-badge-ink, #3456c6);
}

@container chat-sidebar (max-height: 420px) {
  .dock-menu {
    --dock-menu-offset: calc(var(--dock-trigger-slot) + 8px);
  }
}

@media (min-width: 821px) and (min-height: 460px) and (pointer: fine) {
  .dock-menu {
    display: flex;
    flex-direction: column;
  }

  .dock-menu > * {
    flex-shrink: 0;
  }

  .dock-link {
    margin-block: max(0px, calc((42px - var(--sl-dropdown-height)) / 2));
  }
}

.anon-login-btn {
  @apply flex w-full items-center justify-center gap-2 rounded-xl border border-primary-200 bg-primary-50 px-3 py-2.5 text-sm font-medium text-primary-700 shadow-sm transition-colors;
}
.anon-login-btn:hover {
  @apply border-primary-300 bg-primary-100;
}
.anon-login-btn-collapsed {
  @apply gap-0 px-0;
}

:global(:root[data-theme='dark'] .dock-menu-wrap) {
  --dock-ink: #ececef;
  --dock-secondary: #9c9fa9;
  --dock-muted: #8f929b;
  --dock-line: #2e3036;
  --dock-surface: #222328;
  --dock-raised: #2a2b31;
  --dock-trigger-hover: #26272c;
  --dock-hover: #32333a;
  --dock-danger: #f2806f;
  --dock-badge-bg: #323b65;
  --dock-badge-ink: #c4ceff;
}
:global(:root[data-theme='dark'] .dock-menu) {
  box-shadow: 0 12px 40px rgb(0 0 0 / 55%);
}
:global(:root[data-theme='dark'] .anon-login-btn) {
  border-color: var(--sl-border-default);
  background: var(--sl-bg-raised);
}
:global(:root[data-theme='dark'] .anon-login-btn:hover) {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-hover);
}
</style>
