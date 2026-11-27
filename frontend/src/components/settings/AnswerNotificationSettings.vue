<template>
  <div class="space-y-3.5">
    <p class="text-[13px] text-theme-muted">
      {{ t('settings.modal.notificationsDesc') }}
    </p>
    <div class="divide-y divide-line">
      <div class="flex items-center justify-between gap-3.5 py-[13px]">
        <div class="min-w-0">
          <div class="text-[13px] font-semibold leading-[1.4] text-theme">
            {{ t('settings.modal.completionIndicator') }}
          </div>
          <p class="text-xs leading-[1.5] text-theme-muted">
            {{ t('settings.modal.completionIndicatorDesc') }}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          :aria-checked="preferencesStore.answerCompletionIndicator"
          :aria-label="t('settings.modal.completionIndicator')"
          class="notification-switch"
          @click="toggleCompletionIndicator"
        >
          <span class="notification-switch-track" aria-hidden="true" />
        </button>
      </div>
      <div class="flex items-center justify-between gap-3.5 py-[13px]">
        <div class="min-w-0">
          <div class="text-[13px] font-semibold leading-[1.4] text-theme">
            {{ t('settings.modal.nativeBrowserNotifications') }}
          </div>
          <p class="text-xs leading-[1.5] text-theme-muted">
            {{ t('settings.modal.nativeBrowserNotificationsDesc') }}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          :aria-checked="preferencesStore.nativeBrowserNotifications"
          :aria-label="t('settings.modal.nativeBrowserNotifications')"
          :disabled="requestingPermission"
          class="notification-switch disabled:cursor-wait disabled:opacity-60"
          @click="toggleNativeBrowserNotifications"
        >
          <span class="notification-switch-track" aria-hidden="true" />
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { usePreferencesStore } from '@/store/preferences'
import { requestNativeNotificationPermission } from '@/utils/answerCompletionNotifications'

const { t } = useI18n()
const preferencesStore = usePreferencesStore()
const requestingPermission = ref(false)

function toggleCompletionIndicator() {
  preferencesStore.setAnswerCompletionIndicator(
    !preferencesStore.answerCompletionIndicator
  )
}

async function toggleNativeBrowserNotifications() {
  if (preferencesStore.nativeBrowserNotifications) {
    preferencesStore.setNativeBrowserNotifications(false)
    return
  }

  requestingPermission.value = true
  try {
    const permission = await requestNativeNotificationPermission(
      window.Notification
    )
    preferencesStore.setNativeBrowserNotifications(permission === 'granted')
  } finally {
    requestingPermission.value = false
  }
}
</script>

<style scoped>
.notification-switch {
  @apply inline-flex h-11 w-11 shrink-0 items-center justify-end rounded-lg;
}

.notification-switch:focus-visible {
  outline: 2px solid var(--settings-accent);
  outline-offset: 2px;
}

.notification-switch-track {
  @apply relative h-5 w-[34px] rounded-full transition-colors;
  background: var(--sl-border-strong);
  box-shadow: inset 0 0 0 1px var(--sl-text-muted);
}

.notification-switch-track::after {
  @apply absolute left-0.5 top-0.5 size-4 rounded-full bg-white shadow-sm transition-transform;
  content: '';
}

.notification-switch[aria-checked='true'] .notification-switch-track {
  background: var(--settings-accent);
  box-shadow: none;
}

.notification-switch[aria-checked='true'] .notification-switch-track::after {
  transform: translateX(14px);
}
</style>
