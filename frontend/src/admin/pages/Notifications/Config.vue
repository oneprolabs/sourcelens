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
              <h2 class="config-section-title">
                {{ t('notificationManagement.settings.scheduleSection') }}
              </h2>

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
            <section
              class="config-row grid grid-cols-1 md:grid-cols-3 gap-4 items-center"
            >
              <div class="md:col-span-2">
                <h3 class="text-sm font-semibold text-gray-900 mb-1">
                  {{ t('notificationManagement.settings.retentionTitle') }}
                </h3>
                <p class="text-sm text-gray-600">
                  {{ t('notificationManagement.settings.retentionDesc') }}
                </p>
              </div>
              <div class="md:col-span-1 flex justify-end">
                <div class="w-full flex items-center justify-end">
                  <input
                    ref="retentionInput"
                    v-model.number="form.retention_days"
                    :aria-label="
                      t('notificationManagement.settings.retentionTitle')
                    "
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
                    class="rounded-md border px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary-500 focus:border-primary-500"
                  />
                </div>
              </div>
            </section>

            <section class="config-cleanup">
              <div
                class="config-row grid grid-cols-1 md:grid-cols-3 gap-4 items-center"
              >
                <div class="md:col-span-2">
                  <h3 class="text-sm font-semibold text-gray-900 mb-1">
                    {{ t('notificationManagement.settings.cleanupTitle') }}
                  </h3>
                  <p class="text-sm text-gray-600">
                    {{ t('notificationManagement.settings.cleanupDesc') }}
                  </p>
                </div>
                <div class="md:col-span-1 flex justify-end">
                  <div class="w-full md:w-64 flex justify-end">
                    <label
                      class="relative inline-flex items-center cursor-pointer"
                    >
                      <input
                        v-model="form.cleanup_enabled"
                        :disabled="saving || !cleanupAvailable"
                        :aria-label="
                          t('notificationManagement.settings.cleanupTitle')
                        "
                        type="checkbox"
                        role="switch"
                        class="sr-only peer"
                      />
                      <div
                        class="w-11 h-6 bg-gray-200 peer-focus:outline-none peer-focus:ring-4 peer-focus:ring-primary-300 rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-primary-600"
                      />
                    </label>
                  </div>
                </div>
              </div>
              <div
                class="config-row grid grid-cols-1 md:grid-cols-3 gap-4 items-center"
              >
                <div class="md:col-span-2">
                  <label class="text-sm font-medium text-gray-700">
                    {{ t('notificationManagement.settings.cleanupCrontab') }}
                  </label>
                  <p class="text-xs text-gray-500 mt-0.5">
                    {{ t('notificationManagement.settings.crontabHelp') }}
                  </p>
                </div>
                <div class="md:col-span-1 flex justify-end">
                  <div class="w-full flex justify-end">
                    <input
                      v-model="form.cleanup_crontab"
                      :aria-label="
                        t('notificationManagement.settings.cleanupCrontab')
                      "
                      type="text"
                      :placeholder="
                        t(
                          'notificationManagement.settings.cleanupCrontabPlaceholder'
                        )
                      "
                      :disabled="saving || !form.cleanup_enabled"
                      class="rounded-md border px-3 py-2 text-sm font-mono focus:outline-none focus:ring-1 focus:ring-primary-500 focus:border-primary-500 disabled:cursor-not-allowed"
                    />
                  </div>
                </div>
              </div>
            </section>

            <p
              v-if="saveErrorKey"
              role="alert"
              class="text-sm text-red-600 mt-2"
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
const { showSuccess, showError } = useToast()
const loading = ref(false)
const loadFailed = ref(false)
const cleanupAvailable = ref(true)
const saving = ref(false)
const retentionInput = ref(null)
const saveErrorKey = ref('')
const saveSuccess = ref(false)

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
    saveErrorKey.value = fields?.cleanup_crontab
      ? 'notificationManagement.invalidCleanupSchedule'
      : 'notificationManagement.settings.saveFailed'
    showError(t(saveErrorKey.value))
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
  min-height: 59px;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.config-section-title {
  margin: 0;
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--sl-text-primary);
}
.config-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.config-actions :deep(button) {
  height: 30px;
  padding: 0 13px;
}
.config-row {
  display: flex;
  align-items: center;
  min-height: 0;
  margin: 0 16px;
  padding: 13px 0;
  border-bottom: 1px solid var(--sl-border-soft);
}
.config-row > div:first-child {
  flex: 1;
  min-width: 0;
}
.config-row > div:last-child {
  flex: 0 0 170px;
}
.config-panel-header + .config-row {
  margin-top: 6px;
}
.config-cleanup {
  padding-bottom: 16px;
}
.config-cleanup .config-row:last-child {
  border-bottom: 0;
}
.config-row h3,
.config-row label:not(.relative) {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}
.config-row h3 {
  margin-bottom: 3px;
}
.config-row label:not(.relative) {
  display: block;
}
.config-row p {
  font-size: 11.6667px;
  line-height: 1.4;
}
.config-row label:not(.relative) + p {
  margin-top: 3px;
}
.config-row input:not([type='checkbox']) {
  --sl-form-bg: var(--sl-bg-surface);
  --sl-form-text: var(--sl-text-primary);
  width: min(170px, 100%);
  height: 34px;
  border-color: var(--sl-border-strong);
  border-radius: 12px;
  padding: 0 10px;
  color: var(--sl-text-primary);
  background: var(--sl-bg-surface);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  line-height: 1;
}
.config-row input:not([type='checkbox']):focus {
  border-color: var(--sl-accent);
}
.config-row input:not([type='checkbox']):disabled {
  --sl-form-bg: var(--sl-bg-canvas);
  --sl-form-text: var(--sl-text-muted);
}
.config-row div.peer {
  position: relative;
  width: 34px;
  height: 20px;
}
.config-row div.peer::after {
  width: 16px;
  height: 16px;
  background: #fff;
}
.config-content > p {
  margin: 12px 16px;
}
@media (max-width: 640px) {
  .config-panel-header {
    flex-wrap: wrap;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .config-panel-header {
    padding-block: 7px;
  }
  .config-panel .config-actions > [data-ui-button] {
    min-height: 44px;
  }
  .config-row label.relative {
    width: 44px;
    height: 44px;
    margin-block: -12px;
  }
}
@media (max-width: 820px) {
  .config-panel-header {
    padding-inline: 12px;
  }
  .config-row {
    flex-wrap: wrap;
    gap: 14px;
    margin-inline: 12px;
  }
  .config-row > div:first-child,
  .config-row > div:last-child {
    flex: 0 0 100%;
  }
  .config-row > div:last-child,
  .config-row > div:last-child > div {
    justify-content: flex-start;
  }
  .config-row input:not([type='checkbox']) {
    height: 44px;
  }
}
</style>
