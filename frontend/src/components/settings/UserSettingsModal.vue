<template>
  <Transition
    enter-active-class="transition duration-200 ease-out"
    enter-from-class="opacity-0"
    enter-to-class="opacity-100"
    leave-active-class="transition duration-150 ease-in"
    leave-from-class="opacity-100"
    leave-to-class="opacity-0"
  >
    <div
      v-if="show"
      class="fixed inset-0 z-[70] flex items-end justify-center p-0 min-[821px]:items-center min-[821px]:p-4"
    >
      <div class="absolute inset-0 bg-black/35" @click="emit('close')" />

      <Transition
        enter-active-class="transition duration-200 ease-out"
        enter-from-class="opacity-0 translate-y-3 scale-[0.98]"
        enter-to-class="opacity-100 translate-y-0 scale-100"
        leave-active-class="transition duration-150 ease-in"
        leave-from-class="opacity-100 translate-y-0 scale-100"
        leave-to-class="opacity-0 translate-y-3 scale-[0.98]"
      >
        <section
          v-if="show"
          ref="dialogRef"
          role="dialog"
          aria-modal="true"
          aria-labelledby="settings-modal-title"
          class="settings-modal relative flex h-[min(501px,90dvh)] w-full max-w-none flex-col overflow-hidden border shadow-soft-lg min-[821px]:h-[501px] min-[821px]:max-h-[calc(100dvh_-_32px)] min-[821px]:max-w-[640px]"
          :class="{
            'settings-profile': activeSection === 'profile',
            'settings-appearance': activeSection === 'appearance',
            'settings-agent': activeSection === 'agent-integration',
            'settings-notifications': activeSection === 'notifications'
          }"
        >
          <header
            class="settings-header flex h-[59px] shrink-0 items-center justify-between border-b px-5"
          >
            <h2
              id="settings-modal-title"
              class="text-[15px] font-bold leading-[1.3]"
            >
              {{ t('common.settings') }}
            </h2>
            <button
              ref="closeButtonRef"
              type="button"
              class="settings-close flex items-center justify-center rounded-lg"
              :aria-label="t('common.close')"
              @click="emit('close')"
            >
              <svg
                class="size-[15px]"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2.25"
                aria-hidden="true"
              >
                <path
                  d="M6 18L18 6M6 6l12 12"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
              </svg>
            </button>
          </header>
          <div class="settings-layout min-h-0 flex-1">
            <!-- Left nav -->
            <nav
              class="settings-nav min-w-0"
              :aria-label="t('common.settings')"
            >
              <div ref="navTabsRef" class="settings-nav-tabs">
                <button
                  v-for="section in sections"
                  :key="section.key"
                  type="button"
                  class="settings-nav-button"
                  :aria-label="section.label"
                  :aria-current="
                    activeSection === section.key ? 'page' : undefined
                  "
                  @focus="keepNavButtonVisible($event.currentTarget)"
                  @click="activeSection = section.key"
                >
                  <span class="settings-nav-item">
                    <component :is="section.icon" aria-hidden="true" />
                    <span class="truncate">{{ section.label }}</span>
                    <span
                      v-if="
                        section.key === 'release-notes' &&
                        uiStore.hasUnreadReleaseNotes
                      "
                      class="size-2 shrink-0 rounded-full bg-primary-500"
                    >
                      <span class="sr-only">
                        {{ t('settings.modal.releaseNotesUnread') }}
                      </span>
                    </span>
                  </span>
                </button>
              </div>

              <div
                class="settings-logout-wrap hidden border-t border-line px-2 pt-2 min-[821px]:block"
              >
                <button
                  type="button"
                  class="settings-logout flex min-h-11 w-full items-center justify-start gap-2.5 rounded-lg px-3 py-2 text-left text-sm text-red-500 transition-colors hover:bg-red-50 hover:text-red-600 min-[821px]:min-h-0"
                  :aria-label="t('common.logout')"
                  @click="handleLogout"
                >
                  <svg
                    class="h-4 w-4 shrink-0"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    aria-hidden="true"
                  >
                    <path
                      d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    />
                    <polyline
                      points="16 17 21 12 16 7"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    />
                    <line
                      x1="21"
                      y1="12"
                      x2="9"
                      y2="12"
                      stroke-linecap="round"
                    />
                  </svg>
                  <span class="truncate text-sm">{{ t('common.logout') }}</span>
                </button>
              </div>
            </nav>

            <!-- Right content -->
            <div
              class="settings-content-shell flex min-h-0 min-w-0 flex-1 flex-col"
            >
              <div
                ref="contentRef"
                class="settings-content min-h-0 flex-1 overflow-y-auto px-3.5 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-4 min-[821px]:px-6 min-[821px]:py-5"
                :tabindex="activeSection === 'release-notes' ? 0 : undefined"
                :role="activeSection === 'release-notes' ? 'region' : undefined"
                :aria-label="
                  activeSection === 'release-notes'
                    ? t('settings.modal.releaseNotes')
                    : undefined
                "
              >
                <!-- Profile section -->
                <div v-show="activeSection === 'profile'" class="space-y-3.5">
                  <AccountProfileSettings />

                  <button
                    type="button"
                    class="settings-mobile-logout flex min-h-12 w-full items-center justify-center gap-2 rounded-xl border border-red-200 px-4 py-3 text-sm font-medium text-red-600 transition-colors hover:bg-red-50 min-[821px]:hidden"
                    :aria-label="t('common.logout')"
                    @click="handleLogout"
                  >
                    <svg
                      class="h-4 w-4 shrink-0"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      aria-hidden="true"
                    >
                      <path
                        d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                      <polyline
                        points="16 17 21 12 16 7"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                      <line
                        x1="21"
                        y1="12"
                        x2="9"
                        y2="12"
                        stroke-linecap="round"
                      />
                    </svg>
                    {{ t('common.logout') }}
                  </button>
                </div>

                <!-- Language section -->
                <div v-if="activeSection === 'language'" class="space-y-3">
                  <p class="text-sm text-theme-muted">
                    {{ t('settings.modal.languageDesc') }}
                  </p>
                  <BaseSelect
                    id="ui-language"
                    :model-value="locale"
                    @update:model-value="selectLanguage"
                  >
                    <option
                      v-for="lang in languages"
                      :key="lang.value"
                      :value="lang.value"
                    >
                      {{ lang.flag }} {{ lang.label }}
                    </option>
                  </BaseSelect>
                </div>

                <!-- Appearance section -->
                <div v-if="activeSection === 'appearance'" class="space-y-3.5">
                  <p id="appearance-mode-label" class="appearance-heading">
                    {{ t('settings.modal.appearanceDesc') }}
                  </p>
                  <div
                    class="grid gap-2.5"
                    role="radiogroup"
                    aria-labelledby="appearance-mode-label"
                  >
                    <label
                      v-for="option in themeOptions"
                      :key="option.value"
                      class="appearance-option relative flex min-h-16 cursor-pointer items-center gap-[11px] border transition-colors"
                    >
                      <span
                        class="appearance-option-icon flex h-9 w-9 shrink-0 items-center justify-center"
                        aria-hidden="true"
                      >
                        <component :is="option.icon" />
                      </span>
                      <span class="min-w-0 flex-1">
                        <span
                          :id="`appearance-title-${option.value}`"
                          class="appearance-option-title"
                          >{{ option.label }}</span
                        >
                        <span :id="`appearance-description-${option.value}`">
                          {{ option.description }}
                          <template v-if="option.value === 'scheduled'">
                            · {{ t('settings.modal.themeScheduleDescription') }}
                          </template>
                        </span>
                      </span>
                      <input
                        type="radio"
                        name="appearance-mode"
                        :value="option.value"
                        :checked="preferencesStore.themeMode === option.value"
                        :aria-labelledby="`appearance-title-${option.value}`"
                        :aria-describedby="`appearance-description-${option.value}`"
                        class="sr-only appearance-option-input"
                        @change="preferencesStore.setThemeMode(option.value)"
                        @focus="keepThemeOptionVisible"
                      />
                      <span
                        class="appearance-option-indicator"
                        aria-hidden="true"
                      />
                    </label>
                  </div>
                  <p
                    v-if="preferencesStore.themeOverride === 'light'"
                    class="text-xs text-theme-subtle"
                  >
                    {{ t('settings.modal.themeAdminNote') }}
                  </p>
                </div>

                <div v-if="activeSection === 'notifications'" class="space-y-5">
                  <AnswerNotificationSettings />
                  <AlertSubscriptionSettings />
                </div>

                <AgentIntegrationSettings
                  v-if="activeSection === 'agent-integration'"
                  class="settings-agent-panel"
                />

                <ReleaseNotesSettings
                  v-if="activeSection === 'release-notes'"
                />

                <PasswordChangeSettings v-if="activeSection === 'security'" />
              </div>
            </div>
          </div>
        </section>
      </Transition>
    </div>
  </Transition>
</template>

<script setup>
import AlertSubscriptionSettings from './AlertSubscriptionSettings.vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import {
  Bell,
  Clock3,
  Cpu,
  FileText,
  Globe2,
  LockKeyhole,
  Moon,
  Sun,
  Terminal,
  UserRound
} from '@lucide/vue'
import AccountProfileSettings from '@/components/settings/AccountProfileSettings.vue'
import AnswerNotificationSettings from '@/components/settings/AnswerNotificationSettings.vue'
import AgentIntegrationSettings from '@/components/settings/AgentIntegrationSettings.vue'
import PasswordChangeSettings from '@/components/settings/PasswordChangeSettings.vue'
import ReleaseNotesSettings from '@/components/settings/ReleaseNotesSettings.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import {
  acquireBodyScrollLock,
  isTopDialog,
  registerDialog,
  releaseBodyScrollLock,
  unregisterDialog
} from '@/components/ui/dialogScrollLock'
import { getPasswordManagementText } from '@/locales/passwordManagement'
import { getUiLanguageOptions } from '@/utils/languages'
import { usePreferencesStore } from '@/store/preferences'
import { useUiStore } from '@/store/ui'
import { useUserStore } from '@/store/user'

const props = defineProps({
  show: { type: Boolean, default: false }
})

const emit = defineEmits(['close'])

const { t, locale } = useI18n()
const router = useRouter()
const userStore = useUserStore()
const uiStore = useUiStore()
const preferencesStore = usePreferencesStore()
const languages = computed(() => getUiLanguageOptions())
const activeSection = ref('profile')
const dialogRef = ref(null)
const navTabsRef = ref(null)
const contentRef = ref(null)
const closeButtonRef = ref(null)
const dialogToken = Symbol('user-settings')
let previousFocus = null

const themeOptions = computed(() => [
  {
    value: 'light',
    label: t('settings.modal.themeLight'),
    description: t('settings.modal.themeLightDesc'),
    icon: Sun
  },
  {
    value: 'dark',
    label: t('settings.modal.themeDark'),
    description: t('settings.modal.themeDarkDesc'),
    icon: Moon
  },
  {
    value: 'system',
    label: t('settings.modal.themeSystem'),
    description: t('settings.modal.themeSystemDesc'),
    icon: Cpu
  },
  {
    value: 'scheduled',
    label: t('settings.modal.themeScheduled'),
    description: t('settings.modal.themeScheduledDesc'),
    icon: Clock3
  }
])

function keepThemeOptionVisible(event) {
  event.currentTarget.parentElement.scrollIntoView({
    block: 'nearest',
    inline: 'nearest'
  })
}

const sections = computed(() => [
  { key: 'profile', label: t('settings.modal.title'), icon: UserRound },
  {
    key: 'appearance',
    label: t('settings.modal.appearance'),
    icon: Sun
  },
  {
    key: 'security',
    label: getPasswordManagementText(locale.value).security.title,
    icon: LockKeyhole
  },
  {
    key: 'notifications',
    label: t('settings.modal.notifications'),
    icon: Bell
  },
  {
    key: 'agent-integration',
    label: t('settings.modal.agentIntegration'),
    icon: Terminal
  },
  {
    key: 'release-notes',
    label: t('settings.modal.releaseNotes'),
    icon: FileText
  },
  {
    key: 'language',
    label: t('settings.modal.language'),
    icon: Globe2
  }
])

const selectLanguage = async (language) => {
  await userStore.updateLanguage(language)
}

const handleLogout = async () => {
  await userStore.logout().catch(() => {})
  uiStore.closeSettings()
  await router.push('/login')
}

const handleKeydown = (event) => {
  if (!props.show || !isTopDialog(dialogToken) || event.defaultPrevented) return
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab' || !dialogRef.value) return

  const controls = [
    ...dialogRef.value.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), details > summary:first-of-type, [tabindex]:not([tabindex="-1"])'
    )
  ].filter(
    (element) => element.tabIndex >= 0 && element.getClientRects().length
  )
  const focusable = controls.filter(
    (element) =>
      !element.matches('input[type="radio"][name]:not(:checked)') ||
      !controls.some(
        (other) =>
          other.checked &&
          other.type === 'radio' &&
          other.name === element.name &&
          other.form === element.form
      )
  )
  const current = document.activeElement
  const first = focusable[0]
  const last = focusable.at(-1)
  if (
    !dialogRef.value.contains(current) ||
    (event.shiftKey ? current === first : current === last)
  ) {
    event.preventDefault()
    const target = event.shiftKey ? last : first
    target?.focus()
  }
}

function closeDialog() {
  if (!previousFocus) return
  const target = previousFocus
  previousFocus = null
  unregisterDialog(dialogToken)
  releaseBodyScrollLock()
  window.removeEventListener('keydown', handleKeydown)
  nextTick(() => {
    if (!props.show && target.isConnected) target.focus()
  })
}

function keepNavButtonVisible(button) {
  const rail = navTabsRef.value
  if (!rail || !button) return
  const viewport = rail.getBoundingClientRect()
  const item = button.getBoundingClientRect()
  const right = viewport.left + rail.clientWidth
  const bottom = viewport.top + rail.clientHeight
  rail.scrollBy({
    left:
      item.left < viewport.left
        ? item.left - viewport.left
        : Math.max(0, item.right - right),
    top:
      item.top < viewport.top
        ? item.top - viewport.top
        : Math.max(0, item.bottom - bottom),
    behavior: 'instant'
  })
}

watch(
  () => props.show,
  async (show) => {
    if (typeof window === 'undefined') return
    if (!show) {
      closeDialog()
      return
    }
    previousFocus = document.activeElement
    registerDialog(dialogToken)
    acquireBodyScrollLock()
    window.addEventListener('keydown', handleKeydown)
    activeSection.value = uiStore.settingsTab || 'profile'
    await nextTick()
    if (props.show) closeButtonRef.value?.focus()
  },
  { immediate: true }
)

watch(
  [() => props.show, activeSection],
  ([show, section]) => {
    if (show && contentRef.value) contentRef.value.scrollTop = 0
    if (show && section === 'release-notes') {
      uiStore.markReleaseNotesViewed()
    }
  },
  { immediate: true }
)

watch(
  [() => props.show, activeSection, locale],
  ([show]) => {
    if (!show) return
    keepNavButtonVisible(
      navTabsRef.value?.querySelector('[aria-current="page"]')
    )
  },
  { flush: 'post' }
)

onBeforeUnmount(closeDialog)
</script>

<style scoped>
.settings-modal {
  --settings-accent: #6384f4;
  --settings-accent-soft: #eff3ff;
  --settings-canvas: #f3f3f5;
  --settings-surface: #fff;
  --settings-line: #e8e8ec;
  --settings-edge: #dcdce1;
  --settings-ink: #17181c;
  --settings-muted: #43454c;
  --settings-hover: #f1f1f4;
  --settings-tab-shadow:
    0 1px 2px rgb(23 24 28 / 3%), 0 4px 16px rgb(23 24 28 / 4%);
  border-color: var(--settings-edge);
  border-radius: 14px 14px 0 0;
  background: var(--settings-surface);
}

.settings-header {
  border-color: var(--settings-line);
  color: var(--settings-ink);
}

.settings-close {
  inline-size: 44px;
  block-size: 44px;
  margin-inline-end: -7px;
  color: var(--settings-muted);
}

.settings-close:hover {
  background: var(--settings-hover);
  color: var(--settings-ink);
}

.settings-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: auto minmax(0, auto);
}

.settings-nav {
  display: flex;
  flex-direction: column;
  padding: 3px 8px;
  border-block-end: 1px solid var(--settings-line);
  background: var(--settings-canvas);
}

.settings-nav-tabs {
  display: flex;
  gap: 1px;
  overflow-x: auto;
  scrollbar-width: none;
}

.settings-nav-button {
  display: flex;
  flex: none;
  align-items: center;
  min-inline-size: 44px;
  min-block-size: 44px;
  text-align: start;
}

.settings-nav-item {
  display: flex;
  align-items: center;
  gap: 9px;
  inline-size: 100%;
  min-block-size: 34px;
  padding-inline: 10px;
  border-radius: 10px;
  color: var(--settings-muted);
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
}

.settings-nav-item svg {
  flex: none;
  inline-size: 15px;
  block-size: 15px;
  opacity: 0.7;
}

.settings-nav-button:hover .settings-nav-item {
  background: var(--settings-hover);
}

.settings-nav-button[aria-current='page'] .settings-nav-item {
  background: var(--settings-surface);
  color: var(--settings-ink);
  font-weight: 600;
  box-shadow: var(--settings-tab-shadow);
}

.settings-nav-button:focus-visible .settings-nav-item {
  outline: 2px solid var(--settings-accent);
  outline-offset: -2px;
}

.settings-content {
  scrollbar-width: thin;
  scrollbar-color: var(--settings-edge) transparent;
}

@supports (width: 1cqi) {
  .settings-agent .settings-content-shell {
    container-type: inline-size;
  }

  .settings-agent .settings-content {
    padding-inline-end: 0;
  }

  .settings-agent-panel {
    /* Keep the outer insets balanced whether the scrollbar takes space or overlays. */
    inline-size: calc(100cqi - 28px);
    max-inline-size: 100%;
  }

  @media (min-width: 821px) {
    .settings-agent-panel {
      inline-size: calc(100cqi - 48px);
    }
  }
}

@supports selector(::-webkit-scrollbar) {
  .settings-content {
    scrollbar-width: auto;
    scrollbar-color: auto;
  }

  .settings-content::-webkit-scrollbar {
    width: 8px;
  }

  .settings-content::-webkit-scrollbar-thumb,
  .settings-nav-tabs::-webkit-scrollbar-thumb {
    border-radius: 4px;
    background: var(--settings-edge);
  }

  .settings-content::-webkit-scrollbar-track,
  .settings-nav-tabs::-webkit-scrollbar-track {
    background: transparent;
  }
}

@media (max-width: 820px) {
  .settings-notifications {
    height: auto;
    min-height: min(501px, 90dvh);
    max-height: 90dvh;
  }

  .settings-notifications .settings-content-shell {
    /* Match the prototype's stacked preference area and let the rail size the sheet. */
    max-height: 386px;
  }

  .settings-agent .settings-layout {
    /* Match the prototype's body slot but let it shrink in short viewports. */
    grid-template-rows: auto minmax(0, 360px);
  }

  @media (min-width: 600px) {
    .settings-agent .settings-layout {
      grid-template-rows: auto minmax(0, 354px);
    }
  }

  .settings-nav {
    padding: 0;
  }

  .settings-nav-tabs {
    /* Keep the scrollbar at the divider without stretching the tab targets. */
    flex: 1 0 auto;
    align-items: flex-start;
    padding: 3px 8px;
    scrollbar-width: thin;
    scrollbar-color: var(--settings-edge) transparent;
  }

  @supports selector(::-webkit-scrollbar) {
    .settings-nav-tabs {
      scrollbar-width: auto;
      scrollbar-color: auto;
    }

    .settings-nav-tabs::-webkit-scrollbar {
      height: 8px;
    }
  }
}

@media (min-width: 821px) {
  .settings-modal {
    border-radius: 14px;
  }

  .settings-layout {
    grid-template-columns: 188px minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
  }

  .settings-close {
    inline-size: 30px;
    block-size: 30px;
    margin-inline-end: 0;
  }

  .settings-nav {
    padding: 10px;
    border-block-end: 0;
    border-inline-end: 1px solid var(--settings-line);
  }

  .settings-nav-tabs {
    flex: 1;
    flex-direction: column;
    overflow: auto;
  }

  .settings-nav-button {
    min-block-size: 34px;
  }
}

@media (min-width: 821px) and (any-pointer: coarse) {
  .settings-close {
    inline-size: 44px;
    block-size: 44px;
    margin-inline-end: -7px;
  }

  .settings-nav-button {
    min-block-size: 44px;
  }

  .settings-logout {
    min-block-size: 44px;
  }
}

.settings-appearance {
  --appearance-surface: var(--settings-surface);
  --appearance-line: var(--settings-edge);
  --appearance-ink: #6b6e77;
  --appearance-chip: #ececf0;
  --appearance-hover: var(--settings-hover);
  --appearance-accent-ink: #4a68d8;
}

.settings-notifications {
  --notification-ink: #17181c;
  --notification-muted: #6b6e77;
  --notification-divider: #f1f1f4;
  --notification-track: #dcdce1;
}

:global(:root[data-theme='dark'] .settings-notifications) {
  --notification-ink: #ececef;
  --notification-muted: #9c9fa9;
  --notification-divider: #292b31;
  --notification-track: #3a3c44;
}

.appearance-heading {
  color: var(--appearance-ink);
  font-size: 12px;
  line-height: 1.4;
}

.appearance-option {
  padding: 11px 13px;
  border-color: var(--appearance-line);
  border-radius: 18px;
  background: var(--appearance-surface);
  color: var(--appearance-ink);
  font-size: 12px;
  line-height: 1.5;
  scroll-margin-block: 4px;
}

.appearance-option:hover {
  background: var(--appearance-hover);
}

.appearance-option:has(input:checked) {
  border-color: var(--settings-accent);
  background: var(--settings-accent-soft);
}

.appearance-option:has(input:focus-visible) {
  outline: 2px solid var(--appearance-accent-ink);
  outline-offset: 2px;
}

.appearance-option-title {
  display: block;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
}

.appearance-option-icon {
  border-radius: 10px;
  background: var(--appearance-chip);
}

.appearance-option-icon svg {
  width: 15px;
  height: 15px;
}

.appearance-option:has(input:checked) .appearance-option-icon {
  background: var(--settings-accent-soft);
  color: var(--appearance-accent-ink);
}

.appearance-option-input {
  inset-inline-end: 13px;
  top: 50%;
}

.appearance-option-indicator {
  position: relative;
  flex: none;
  width: 16px;
  height: 16px;
  margin-top: 2px;
  border: 1.5px solid var(--appearance-line);
  border-radius: 50%;
  background: var(--appearance-surface);
}

input:checked + .appearance-option-indicator {
  border-color: var(--settings-accent);
}

input:checked + .appearance-option-indicator::after {
  position: absolute;
  inset: 3px;
  border-radius: 50%;
  background: var(--settings-accent);
  content: '';
}

@media (min-width: 821px) {
  .appearance-heading {
    font-size: 13px;
  }

  .appearance-option-icon svg {
    width: 17px;
    height: 17px;
  }
}

@media (forced-colors: active) {
  .settings-content::-webkit-scrollbar-thumb,
  .settings-nav-tabs::-webkit-scrollbar-thumb {
    background: ButtonText;
  }

  .settings-nav-button[aria-current='page'] .settings-nav-item {
    border: 1px solid ButtonText;
  }

  .settings-nav-button:focus-visible .settings-nav-item {
    outline-color: Highlight;
  }

  .appearance-option:has(input:focus-visible) {
    outline-color: Highlight;
  }

  .appearance-option-indicator {
    --appearance-line: ButtonText;
    --appearance-surface: Canvas;
    --settings-accent: Highlight;
    forced-color-adjust: none;
  }
}

:global(:root[data-theme='dark'] .settings-appearance) {
  --appearance-ink: #9c9fa9;
  --appearance-chip: #2c2e35;
  --appearance-accent-ink: #aebdfb;
}

.settings-content {
  scroll-padding-block: 12px;
}

.settings-content:focus-visible {
  outline: 2px solid var(--settings-accent);
  outline-offset: -2px;
}

@media (max-width: 820px) {
  .settings-profile {
    height: min(640px, 90dvh);
  }
}

:global(:root[data-theme='dark'] .settings-modal) {
  --settings-accent: #849df7;
  --settings-accent-soft: rgb(132 157 247 / 15%);
  --settings-canvas: #1b1c20;
  --settings-surface: #222328;
  --settings-line: #2e3036;
  --settings-edge: #3a3c44;
  --settings-ink: #ececef;
  --settings-muted: #c6c8cf;
  --settings-hover: #26272c;
  --settings-tab-shadow:
    0 1px 2px rgb(0 0 0 / 30%), 0 4px 16px rgb(0 0 0 / 18%);
}

.settings-logout-wrap {
  border-color: var(--settings-line);
}

:global(:root[data-theme='dark'] .settings-logout:hover),
:global(:root[data-theme='dark'] .settings-mobile-logout:hover) {
  background: var(--sl-bg-hover);
}
</style>
