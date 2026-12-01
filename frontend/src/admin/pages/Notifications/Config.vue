<template>
  <AdminLayout>
    <div class="notification-config">
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('notificationManagement.settings.title') }}
          </h1>
          <p>
            {{ t('notificationManagement.settings.subtitle') }}
          </p>
        </div>
      </header>

      <div class="config-panel">
        <div class="config-content">
          <BaseLoading v-if="loading" />
          <p
            v-else-if="loadFailed"
            role="alert"
            class="text-sm text-danger-700"
          >
            {{ t('notificationManagement.loadFailed') }}
            <button class="underline" type="button" @click="load">
              {{ t('common.refresh') }}
            </button>
          </p>
          <template v-else>
            <div class="config-panel-header">
              <div class="config-panel-copy">
                <h2>
                  {{ t('notificationManagement.settings.scheduleSection') }}
                </h2>
                <p>{{ t('notificationManagement.settings.saveHint') }}</p>
              </div>

              <div class="config-actions">
                <BaseButton
                  variant="secondary"
                  size="sm"
                  :disabled="saving || !dirty"
                  @click="resetForm"
                >
                  {{ t('notificationManagement.settings.reset') }}
                </BaseButton>
                <BaseButton
                  variant="primary"
                  size="sm"
                  :loading="saving"
                  :disabled="!dirty"
                  @click="saveConfig"
                >
                  {{ t('notificationManagement.settings.saveChanges') }}
                </BaseButton>
              </div>
            </div>
            <div class="config-fields">
              <div class="config-row">
                <div class="config-field-copy">
                  <label for="notification-retention">
                    {{ t('notificationManagement.settings.retentionTitle') }}
                  </label>
                  <p id="notification-retention-help">
                    {{ t('notificationManagement.settings.retentionDesc') }}
                  </p>
                </div>
                <input
                  id="notification-retention"
                  ref="retentionInput"
                  v-model.number="form.retention_days"
                  aria-describedby="notification-retention-help"
                  type="number"
                  min="1"
                  max="3650"
                  required
                  :disabled="saving"
                  :placeholder="
                    t(
                      'notificationManagement.settings.retentionDaysPlaceholder'
                    )
                  "
                />
              </div>

              <div class="config-row">
                <div class="config-field-copy">
                  <label for="notification-cleanup">
                    {{ t('notificationManagement.settings.cleanupTitle') }}
                  </label>
                  <p v-if="!cleanupAvailable" id="notification-cleanup-help">
                    {{
                      t(
                        'notificationManagement.settings.cleanupRuntimeDisabled'
                      )
                    }}
                  </p>
                </div>
                <label class="config-switch">
                  <input
                    id="notification-cleanup"
                    v-model="form.cleanup_enabled"
                    :disabled="saving || !cleanupAvailable"
                    :aria-describedby="
                      !cleanupAvailable
                        ? 'notification-cleanup-help'
                        : cleanupRejected
                          ? 'notification-config-save-error'
                          : undefined
                    "
                    type="checkbox"
                    role="switch"
                    @change="clearFieldError(cleanupDisabledKey)"
                  />
                  <span class="config-switch-track" aria-hidden="true" />
                </label>
              </div>

              <div class="config-row">
                <div class="config-field-copy">
                  <label for="notification-cleanup-cron">
                    {{ t('notificationManagement.settings.cleanupCrontab') }}
                  </label>
                  <p id="notification-cron-help">
                    {{ t('notificationManagement.settings.crontabHelp') }}
                  </p>
                </div>
                <input
                  id="notification-cleanup-cron"
                  v-model="form.cleanup_crontab"
                  type="text"
                  :aria-invalid="invalidCleanupSchedule || undefined"
                  :aria-describedby="
                    invalidCleanupSchedule
                      ? 'notification-config-save-error notification-cron-help'
                      : 'notification-cron-help'
                  "
                  :placeholder="
                    t(
                      'notificationManagement.settings.cleanupCrontabPlaceholder'
                    )
                  "
                  :disabled="saving || !form.cleanup_enabled"
                  @input="clearFieldError(invalidScheduleKey)"
                />
              </div>
            </div>

            <p
              v-if="saveErrorKey"
              id="notification-config-save-error"
              role="alert"
              class="text-sm text-danger-700"
            >
              {{ t(saveErrorKey) }}
            </p>
            <p
              v-if="saveSuccess"
              role="status"
              class="text-sm text-green-600 mt-2"
            >
              {{ t('notificationManagement.settings.saveSuccess') }}
            </p>
          </template>
        </div>
      </div>
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  ref,
  reactive,
  computed,
  nextTick,
  onMounted,
  onBeforeUnmount
} from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useToast } from '@/composables/useToast'
import { notificationsAdminApi } from '@/admin/api'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'

const { t } = useI18n()
const { showSuccess } = useToast()
const loading = ref(false)
const loadFailed = ref(false)
const cleanupAvailable = ref(true)
const saving = ref(false)
const retentionInput = ref(null)
const saveErrorKey = ref('')
const saveSuccess = ref(false)
const invalidScheduleKey = 'notificationManagement.invalidCleanupSchedule'
const cleanupDisabledKey =
  'notificationManagement.settings.cleanupRuntimeDisabled'
const invalidCleanupSchedule = computed(
  () => saveErrorKey.value === invalidScheduleKey
)
const cleanupRejected = computed(
  () => saveErrorKey.value === cleanupDisabledKey
)

const form = reactive({
  retention_days: 180,
  cleanup_enabled: true,
  cleanup_crontab: '0 2 * * *'
})

const initialValues = reactive({
  retention_days: 180,
  cleanup_enabled: true,
  cleanup_crontab: '0 2 * * *'
})

const dirty = computed(() =>
  Object.keys(form).some((key) => form[key] !== initialValues[key])
)

function clearFieldError(key) {
  if (saveErrorKey.value === key) saveErrorKey.value = ''
}

function resetForm() {
  form.retention_days = initialValues.retention_days
  form.cleanup_enabled = initialValues.cleanup_enabled
  form.cleanup_crontab = initialValues.cleanup_crontab
  saveErrorKey.value = ''
  saveSuccess.value = false
}

function assignFromValue(raw) {
  if (!raw || typeof raw !== 'object') return
  cleanupAvailable.value = raw.cleanup_available !== false
  const rd = raw.retention_days
  form.retention_days = typeof rd === 'number' && rd > 0 ? rd : 180
  form.cleanup_enabled = raw.cleanup_enabled !== false
  form.cleanup_crontab =
    typeof raw.cleanup_crontab === 'string' && raw.cleanup_crontab.trim()
      ? raw.cleanup_crontab.trim()
      : '0 2 * * *'
  initialValues.retention_days = form.retention_days
  initialValues.cleanup_enabled = form.cleanup_enabled
  initialValues.cleanup_crontab = form.cleanup_crontab
}

async function load() {
  if (
    dirty.value &&
    !window.confirm(t('notificationManagement.settings.confirmLeave'))
  )
    return
  loading.value = true
  loadFailed.value = false
  saveErrorKey.value = ''
  saveSuccess.value = false
  try {
    const data = await notificationsAdminApi.getGlobalConfig()
    const raw = data?.value
    assignFromValue(raw)
  } catch {
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}

async function saveConfig(event) {
  const saveButton = event?.currentTarget
  const ownerDocument = saveButton?.ownerDocument
  const hadSaveFocus =
    !!saveButton && ownerDocument?.activeElement === saveButton
  saveErrorKey.value = ''
  saveSuccess.value = false
  const retentionDays = Number(form.retention_days)
  if (
    !Number.isInteger(retentionDays) ||
    retentionDays < 1 ||
    retentionDays > 3650
  ) {
    retentionInput.value?.reportValidity()
    return
  }
  const proposed = {
    retention_days: retentionDays,
    cleanup_enabled: !!form.cleanup_enabled,
    cleanup_crontab: (form.cleanup_crontab || '').trim() || '0 2 * * *'
  }
  const value = Object.fromEntries(
    Object.keys(proposed)
      .filter((key) => proposed[key] !== initialValues[key])
      .map((key) => [key, proposed[key]])
  )
  saving.value = true
  try {
    const result = await notificationsAdminApi.putGlobalConfig(value)
    assignFromValue(result.value)
    saveSuccess.value = true
    showSuccess(t('notificationManagement.settings.saveSuccess'))
    setTimeout(() => {
      saveSuccess.value = false
    }, 3000)
  } catch (error) {
    const payload = error?.response?.data
    const fields = payload?.data ?? payload
    if (fields?.cleanup_crontab) {
      saveErrorKey.value = invalidScheduleKey
    } else if (proposed.cleanup_enabled && fields?.cleanup_enabled) {
      saveErrorKey.value = cleanupDisabledKey
    } else {
      saveErrorKey.value = 'notificationManagement.settings.saveFailed'
    }
  } finally {
    saving.value = false
  }
  if (!saveErrorKey.value || !hadSaveFocus) return
  await nextTick()
  if (
    saveButton.isConnected &&
    !saveButton.disabled &&
    ownerDocument.activeElement === ownerDocument.body
  ) {
    saveButton.focus()
  }
}

function beforeUnload(event) {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}
onBeforeRouteLeave(
  () =>
    !dirty.value ||
    window.confirm(t('notificationManagement.settings.confirmLeave'))
)
onMounted(() => {
  load()
  window.addEventListener('beforeunload', beforeUnload)
})
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
</script>

<style scoped>
:global(.admin-page-content:has(> .notification-config)) {
  height: auto;
}
.notification-config {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
  padding: 0;
}
.notification-config .admin-page-heading {
  min-height: 26px;
}
.config-panel {
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.config-panel-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 32px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.config-panel-copy h2 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.012em;
  color: var(--sl-text-primary);
}
.config-panel-copy p {
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.4;
}
.config-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.config-panel .config-actions > [data-ui-button] {
  height: 30px;
}
.config-fields {
  padding: 6px 16px 16px;
}
.config-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 13px 0;
  border-bottom: 1px solid var(--sl-border-soft);
}
.config-row:last-child {
  border-bottom: 0;
}
.config-field-copy {
  min-width: 0;
}
.config-field-copy label {
  display: block;
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}
.config-field-copy p {
  color: var(--sl-text-secondary);
  font-size: 11.6667px;
  line-height: 19.6px;
}
.config-row > input {
  --sl-form-bg: var(--sl-bg-surface);
  --sl-form-text: var(--sl-text-primary);
  width: 170px;
  max-width: 100%;
  height: 34px;
  flex-shrink: 0;
  border: 1px solid var(--sl-border-strong);
  border-radius: 12px;
  padding: 0 10px;
  color: var(--sl-form-text);
  background: var(--sl-form-bg);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  line-height: 1;
}
.config-row > input:disabled {
  --sl-form-bg: var(--sl-bg-canvas);
  --sl-form-text: var(--sl-text-muted);
}
.config-row > input[aria-invalid='true'] {
  border-color: var(--sl-danger, #c23932);
}
.config-row > input:focus-visible,
.config-switch input:focus-visible + span {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.config-switch {
  position: relative;
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: flex-end;
}
.config-switch input {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
.config-switch-track {
  display: block;
  width: 34px;
  height: 20px;
  border-radius: 10px;
  background: var(--sl-border-default);
}
.config-switch-track::after {
  content: '';
  display: block;
  width: 16px;
  height: 16px;
  transform: translate(2px, 2px);
  border-radius: 50%;
  background: white;
  transition: transform 0.15s;
}
.config-switch input:checked + span {
  background: var(--sl-accent);
}
.config-switch input:checked + span::after {
  transform: translate(16px, 2px);
}
.config-switch input:disabled {
  cursor: not-allowed;
}
.config-switch input:disabled + span {
  opacity: 0.5;
}
.config-content > p {
  margin: 12px 16px;
}
@media (max-width: 820px), (pointer: coarse) {
  .config-panel-header {
    padding-block: 7px;
  }
  .config-panel .config-actions > [data-ui-button] {
    min-height: 44px;
  }
  .config-switch {
    width: 44px;
    height: 44px;
    margin-block: -12px;
  }
}
@media (max-width: 820px) {
  .config-panel-header,
  .config-fields {
    padding-inline: 12px;
  }
  .config-row {
    flex-wrap: wrap;
  }
  .config-field-copy {
    width: 100%;
  }
  .config-row > input {
    height: 44px;
  }
  .config-switch {
    justify-content: flex-start;
  }
}
</style>
