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
      class="fixed inset-0 z-50 flex items-end justify-center p-0 min-[821px]:items-center min-[821px]:p-4"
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
          class="settings-modal relative flex h-[min(501px,90dvh)] w-full max-w-none flex-col overflow-hidden rounded-t-2xl border border-line bg-surface shadow-soft-lg min-[821px]:h-[501px] min-[821px]:max-h-[calc(100dvh_-_32px)] min-[821px]:max-w-[640px] min-[821px]:rounded-2xl"
          :class="{
            'settings-profile': activeSection === 'profile',
            'settings-appearance': activeSection === 'appearance',
            'settings-agent': activeSection === 'agent-integration',
            'settings-notifications': activeSection === 'notifications',
            'settings-security': activeSection === 'security',
            'settings-release': activeSection === 'release-notes'
          }"
        >
          <header
            class="settings-header flex h-[59px] shrink-0 items-center justify-between border-b border-line px-5"
          >
            <h2
              id="settings-modal-title"
              class="text-base font-semibold text-theme"
            >
              {{ t('common.settings') }}
            </h2>
            <button
              ref="closeButtonRef"
              type="button"
              class="flex h-11 w-11 items-center justify-center rounded-lg text-theme-subtle transition-colors hover:bg-surface-hover hover:text-theme-secondary min-[821px]:h-8 min-[821px]:w-8"
              :aria-label="t('common.close')"
              @click="emit('close')"
            >
              <svg
                class="h-4 w-4"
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
          <div
            class="settings-layout flex min-h-0 flex-1 flex-col min-[821px]:flex-row"
          >
            <!-- Left nav -->
            <nav
              class="settings-nav flex w-full shrink-0 flex-row border-b border-line bg-surface-sunken px-2 py-3 min-[821px]:w-[188px] min-[821px]:flex-col min-[821px]:border-b-0 min-[821px]:border-r min-[821px]:p-[10px]"
            >
              <div
                class="settings-nav-tabs settings-nav-scrollbar flex min-w-0 flex-1 gap-1 overflow-x-auto min-[821px]:block min-[821px]:space-y-px min-[821px]:overflow-auto"
              >
                <button
                  v-for="section in sections"
                  :key="section.key"
                  type="button"
                  class="flex min-h-11 w-auto shrink-0 items-center justify-center gap-2 rounded-lg px-3 py-2 text-left text-sm transition-colors min-[821px]:min-h-[34px] min-[821px]:w-full min-[821px]:justify-start min-[821px]:px-2.5 min-[821px]:py-1"
                  :aria-label="section.label"
                  :aria-current="
                    activeSection === section.key ? 'page' : undefined
                  "
                  :class="
                    activeSection === section.key
                      ? 'settings-nav-active bg-surface font-medium text-theme shadow-sm'
                      : 'text-theme-secondary hover:bg-surface-hover hover:text-theme'
                  "
                  @click="activeSection = section.key"
                >
                  <component :is="section.icon" class="h-4 w-4 shrink-0" />
                  <span
                    class="whitespace-nowrap text-sm min-[821px]:min-w-0 min-[821px]:flex-1 min-[821px]:truncate min-[821px]:text-[13px]"
                  >
                    {{ section.label }}
                  </span>
                  <span
                    v-if="
                      section.key === 'release-notes' &&
                      uiStore.hasUnreadReleaseNotes
                    "
                    class="h-2 w-2 shrink-0 rounded-full bg-primary-500"
                  >
                    <span class="sr-only">
                      {{ t('settings.modal.releaseNotesUnread') }}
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

onBeforeUnmount(closeDialog)
</script>

<style scoped>
.settings-modal {
  --settings-accent: #6384f4;
  --settings-accent-soft: #eff3ff;
}

.settings-appearance {
  --appearance-canvas: #f3f3f5;
  --appearance-surface: #fff;
  --appearance-line: #dcdce1;
  --appearance-ink: #6b6e77;
  --appearance-chip: #ececf0;
  --appearance-hover: #f1f1f4;
  --appearance-accent-ink: #4a68d8;
  background: var(--appearance-surface);
}

.settings-appearance .settings-nav {
  background: var(--appearance-canvas);
}

:is(
    .settings-agent,
    .settings-notifications,
    .settings-security,
    .settings-release
  )
  .settings-nav {
  background: #f3f3f5;
}

:is(
    .settings-agent,
    .settings-notifications,
    .settings-security,
    .settings-release
  )
  .settings-content {
  scrollbar-width: thin;
}

:global(
  :root[data-theme='dark']
    :is(
      .settings-agent,
      .settings-notifications,
      .settings-security,
      .settings-release
    )
) {
  background: #222328;
}

:global(
  :root[data-theme='dark']
    :is(
      .settings-agent,
      .settings-notifications,
      .settings-security,
      .settings-release
    )
    .settings-nav
) {
  background: #1b1c20;
}

:is(.settings-security, .settings-release) {
  border-color: #dcdce1;
  border-radius: 14px 14px 0 0;
}

:global(:root[data-theme='dark'] :is(.settings-security, .settings-release)) {
  border-color: #3a3c44;
}

@media (min-width: 821px) {
  :is(.settings-security, .settings-release) {
    border-radius: 14px;
  }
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

@media (max-width: 820px) {
  .settings-notifications .settings-nav {
    padding-block: 8px;
  }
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
  --appearance-canvas: #1b1c20;
  --appearance-surface: #222328;
  --appearance-line: #3a3c44;
  --appearance-ink: #9c9fa9;
  --appearance-chip: #2c2e35;
  --appearance-hover: #26272c;
  --appearance-accent-ink: #aebdfb;
}

.settings-nav-scrollbar {
  scrollbar-width: none;
}

.settings-nav-scrollbar::-webkit-scrollbar {
  display: none;
}

.settings-content {
  scroll-padding-block: 12px;
}

.settings-content:focus-visible {
  outline: 2px solid var(--settings-accent);
  outline-offset: -2px;
}

.settings-profile .settings-nav {
  background: var(--sl-bg-canvas);
}

@media (max-width: 820px) {
  .settings-profile {
    height: min(640px, 90dvh);
  }

  .settings-profile .settings-nav {
    padding-block: 7px;
  }
}

:global(:root[data-theme='dark'] .settings-modal) {
  --settings-accent: #849df7;
  --settings-accent-soft: rgb(132 157 247 / 15%);
  border-color: rgb(var(--sl-border-default-rgb) / 60%);
}

:global(:root[data-theme='dark'] .settings-nav),
:global(:root[data-theme='dark'] .settings-logout-wrap),
:global(:root[data-theme='dark'] .settings-header) {
  border-color: transparent;
}

:global(:root[data-theme='dark'] .settings-nav-title) {
  color: var(--sl-text-primary);
}

:global(:root[data-theme='dark'] .settings-nav-active) {
  background: var(--sl-bg-selected);
  box-shadow: none;
}

:global(:root[data-theme='dark'] .settings-logout:hover),
:global(:root[data-theme='dark'] .settings-mobile-logout:hover) {
  background: var(--sl-bg-hover);
}
</style>
