<template>
  <div class="notification-preferences space-y-3.5">
    <p class="notification-intro">
      {{ t('settings.modal.notificationsDesc') }}
    </p>
    <div class="grid gap-3.5">
      <div class="notification-preference-row">
        <div class="min-w-0">
          <div class="notification-label" id="native-notification-label">
            {{ t('settings.modal.nativeBrowserNotifications') }}
          </div>
          <p class="notification-description" id="native-notification-help">
            {{ t('settings.modal.nativeBrowserNotificationsDesc') }}
          </p>
          <p
            v-if="permissionError"
            id="native-notification-error"
            role="alert"
            class="mt-1 text-xs leading-normal text-danger-700"
          >
            {{ t(permissionError) }}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          :aria-checked="preferencesStore.nativeBrowserNotifications"
          :aria-disabled="requestingPermission"
          :aria-describedby="
            permissionError
              ? 'native-notification-help native-notification-error'
              : 'native-notification-help'
          "
          aria-labelledby="native-notification-label"
          class="notification-switch"
          @click="toggleNativeBrowserNotifications"
        >
          <span class="notification-switch-track" aria-hidden="true" />
        </button>
      </div>
      <div class="notification-preference-row">
        <div class="min-w-0">
          <div class="notification-label" id="completion-indicator-label">
            {{ t('settings.modal.completionIndicator') }}
          </div>
          <p class="notification-description" id="completion-indicator-help">
            {{ t('settings.modal.completionIndicatorDesc') }}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          :aria-checked="preferencesStore.answerCompletionIndicator"
          aria-labelledby="completion-indicator-label"
          aria-describedby="completion-indicator-help"
          class="notification-switch"
          @click="toggleCompletionIndicator"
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
const permissionError = ref('')

function toggleCompletionIndicator() {
  preferencesStore.setAnswerCompletionIndicator(
    !preferencesStore.answerCompletionIndicator
  )
}

async function toggleNativeBrowserNotifications() {
  if (requestingPermission.value) return
  permissionError.value = ''
  if (preferencesStore.nativeBrowserNotifications) {
    preferencesStore.setNativeBrowserNotifications(false)
    return
  }

  if (!window.Notification) {
    permissionError.value =
      'settings.modal.nativeBrowserNotificationsUnavailable'
    return
  }

  requestingPermission.value = true
  try {
    const permission = await requestNativeNotificationPermission(
      window.Notification
    )
    preferencesStore.setNativeBrowserNotifications(permission === 'granted')
    if (permission !== 'granted')
      permissionError.value =
        'settings.modal.nativeBrowserNotificationsPermission'
  } finally {
    requestingPermission.value = false
  }
}
</script>

<style scoped>
.notification-intro {
  color: var(--notification-muted);
  font-size: 13px;
  line-height: 1.4;
}

.notification-preference-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  border-bottom: 1px solid var(--notification-divider);
  padding-block: 13px;
}

.notification-preference-row:last-child {
  border-bottom: 0;
}

.notification-label {
  color: var(--notification-ink);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}

.notification-description {
  color: var(--notification-muted);
  font-size: 12px;
  line-height: 1.5;
}

.notification-switch {
  @apply inline-flex h-11 w-11 shrink-0 items-center justify-end rounded-lg aria-disabled:cursor-wait aria-disabled:opacity-60;
  margin-block: -12px;
}

.notification-switch:focus-visible {
  outline: 2px solid var(--settings-accent);
  outline-offset: 2px;
}

.notification-switch-track {
  @apply relative h-5 w-[34px] rounded-full transition-colors motion-reduce:transition-none;
  background: var(--notification-track);
  box-shadow: inset 0 0 0 1px var(--notification-muted);
}

.notification-switch-track::after {
  @apply absolute left-0.5 top-0.5 size-4 rounded-full bg-white transition-transform motion-reduce:transition-none;
  content: '';
  box-shadow: 0 1px 2px rgb(0 0 0 / 25%);
}

.notification-switch[aria-checked='true'] .notification-switch-track {
  background: var(--settings-accent);
  box-shadow: none;
}

.notification-switch[aria-checked='true'] .notification-switch-track::after {
  transform: translateX(14px);
}

@media (max-width: 820px) {
  .notification-intro {
    font-size: 12px;
  }

  .notification-preference-row {
    flex-direction: column;
    align-items: flex-start;
  }

  .notification-switch {
    justify-content: flex-start;
  }
}

@media (forced-colors: active) {
  .notification-switch-track {
    outline: 1px solid ButtonText;
  }

  .notification-switch-track::after {
    background: ButtonText;
  }
}
</style>
