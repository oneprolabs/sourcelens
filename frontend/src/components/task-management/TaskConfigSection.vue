<template>
  <div :aria-busy="loading">
    <BaseLoading v-if="loading" />
    <div
      v-else-if="loadError"
      role="alert"
      class="task-config-error text-danger-700"
    >
      <p>{{ t(loadError) }}</p>
      <BaseButton variant="secondary" @click="loadConfig">
        {{ t('common.tryAgain') }}
      </BaseButton>
    </div>
    <form v-else class="task-config-panel" @submit.prevent="saveConfig">
      <div class="task-config-header">
        <div>
          <h2>{{ t('taskManagement.settings.settingsItems') }}</h2>
          <p>{{ t('taskManagement.settings.configNote') }}</p>
        </div>
        <div class="task-config-actions">
          <span v-if="dirty">{{ t('management.unsavedChanges') }}</span>
          <BaseButton
            variant="secondary"
            size="sm"
            :disabled="saving || !dirty"
            @click="resetForm"
          >
            {{ t('taskManagement.settings.reset') }}
          </BaseButton>
          <BaseButton
            type="submit"
            size="sm"
            :loading="saving"
            :disabled="!dirty"
            @click="submitOnKeyboard"
          >
            {{ t('taskManagement.settings.save') }}
          </BaseButton>
        </div>
      </div>
      <fieldset :disabled="saving" class="task-config-fields">
        <div
          v-for="field in fields"
          :key="field.key"
          class="task-config-row"
          :class="{ 'is-switch': field.type === 'switch' }"
        >
          <div class="task-config-copy">
            <label :for="field.key">
              {{ t(`taskManagement.settings.${field.title}`) }}
              <span>（{{ field.key }}）</span>
            </label>
            <p v-if="field.description" :id="`task-help-${field.key}`">
              {{ t(`taskManagement.settings.${field.description}`) }}
            </p>
            <p
              v-if="field.availability && !availability[field.availability]"
              :id="`task-help-${field.key}`"
            >
              {{ t('taskManagement.settings.runtimeDisabled') }}
            </p>
            <p
              v-if="fieldErrors[field.key]"
              :id="`task-error-${field.key}`"
              class="text-danger-700"
            >
              {{ t(fieldErrors[field.key], { max: field.max }) }}
            </p>
          </div>
          <label v-if="field.type === 'switch'" class="task-config-switch">
            <input
              :id="field.key"
              v-model="form[field.key]"
              type="checkbox"
              role="switch"
              :aria-label="t(`taskManagement.settings.${field.title}`)"
              v-bind="fieldFeedback(field)"
              :disabled="!availability[field.availability]"
              @change="clearFieldError(field.key)"
            />
            <span aria-hidden="true" />
          </label>
          <input
            v-else-if="field.type === 'number'"
            :id="field.key"
            v-model.number="form[field.key]"
            type="number"
            min="1"
            :max="field.max"
            step="1"
            required
            class="task-config-input"
            v-bind="fieldFeedback(field)"
            @input="clearFieldError(field.key)"
          />
          <input
            v-else
            :id="field.key"
            v-model.trim="form[field.key]"
            type="text"
            required
            class="task-config-input is-cron"
            v-bind="fieldFeedback(field)"
            @input="clearFieldError(field.key)"
          />
        </div>
      </fieldset>
      <p
        v-if="saveError"
        role="alert"
        class="task-config-save-error text-danger-700"
      >
        {{ t(saveError) }}
      </p>
    </form>
  </div>
</template>

<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref
} from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { taskManagementApi } from '@/admin/api'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { useToast } from '@/composables/useToast'
import { extractResponseData } from '@/utils/api'

const { t } = useI18n()
const { showSuccess } = useToast()
const loading = ref(true)
const saving = ref(false)
const loadError = ref('')
const saveError = ref('')
const fieldErrors = ref({})
const form = reactive({})
const initialValues = ref({})
const availability = reactive({ cleanup: true, mark_timeout: true })
const dirty = computed(
  () => JSON.stringify(form) !== JSON.stringify(initialValues.value)
)
const fields = [
  {
    key: 'retention_days',
    title: 'retentionTitle',
    description: 'retentionDesc',
    type: 'number',
    max: 3650
  },
  {
    key: 'cleanup_enabled',
    title: 'cleanupTitle',
    type: 'switch',
    availability: 'cleanup'
  },
  {
    key: 'cleanup_crontab',
    title: 'cleanupCrontab',
    description: 'crontabHelp',
    type: 'text'
  },
  {
    key: 'mark_timeout_enabled',
    title: 'markTimeoutTitle',
    type: 'switch',
    availability: 'mark_timeout'
  },
  {
    key: 'timeout_minutes',
    title: 'timeoutTitle',
    description: 'timeoutDesc',
    type: 'number',
    max: 1440
  },
  {
    key: 'mark_timeout_crontab',
    title: 'markTimeoutCrontab',
    description: 'crontabHelp',
    type: 'text'
  }
]
const schedules = [{ key: 'cleanup' }, { key: 'mark_timeout' }]
const keys = [
  'timeout_minutes',
  'retention_days',
  'cleanup_crontab',
  'mark_timeout_crontab',
  'cleanup_enabled',
  'mark_timeout_enabled'
]

function applyConfig(data) {
  for (const key of keys) form[key] = data[key]
  for (const { key } of schedules) availability[key] = data[`${key}_available`]
  initialValues.value = { ...form }
}
function resetForm() {
  Object.assign(form, initialValues.value)
  saveError.value = ''
  fieldErrors.value = {}
}
async function loadConfig() {
  loading.value = true
  loadError.value = ''
  try {
    applyConfig(extractResponseData(await taskManagementApi.getConfig()))
  } catch {
    loadError.value = 'taskManagement.settings.loadFailed'
  } finally {
    loading.value = false
  }
}
function submitOnKeyboard(event) {
  if (event.type === 'keydown') {
    event.currentTarget.form?.requestSubmit(event.currentTarget)
  }
}
function fieldFeedback(field) {
  const error = fieldErrors.value[field.key]
  const help =
    field.description ||
    (field.availability && !availability[field.availability])
  return {
    'aria-invalid': error ? 'true' : undefined,
    'aria-describedby':
      [error && `task-error-${field.key}`, help && `task-help-${field.key}`]
        .filter(Boolean)
        .join(' ') || undefined
  }
}
function clearFieldError(key) {
  if (!Object.hasOwn(fieldErrors.value, key)) return
  delete fieldErrors.value[key]
  if (!Object.keys(fieldErrors.value).length) saveError.value = ''
}
function applySaveError(error) {
  const payload = error?.response?.data
  const data = payload?.data ?? payload
  const details = data?.errors ?? data
  if (error?.response?.status === 400 && details) {
    for (const field of fields) {
      if (!Object.hasOwn(details, field.key)) continue
      const key =
        field.type === 'number'
          ? 'invalidRange'
          : field.type === 'switch'
            ? 'runtimeDisabled'
            : 'invalidCrontab'
      fieldErrors.value[field.key] = `taskManagement.settings.${key}`
    }
  }
  saveError.value = Object.keys(fieldErrors.value).length
    ? 'taskManagement.settings.reviewFields'
    : 'taskManagement.settings.saveFailed'
}
async function saveConfig(event) {
  if (saving.value || !dirty.value) return
  const saveButton = event?.submitter
  const ownerDocument = saveButton?.ownerDocument
  const hadSaveFocus =
    !!saveButton && ownerDocument?.activeElement === saveButton
  saving.value = true
  saveError.value = ''
  fieldErrors.value = {}
  try {
    const changes = Object.fromEntries(
      keys
        .filter((key) => form[key] !== initialValues.value[key])
        .map((key) => [key, form[key]])
    )
    applyConfig(
      extractResponseData(await taskManagementApi.updateConfig(changes))
    )
    showSuccess(t('taskManagement.settings.saveSuccess'))
  } catch (error) {
    applySaveError(error)
  } finally {
    saving.value = false
  }
  if (!saveError.value || !hadSaveFocus) return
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
    !dirty.value || window.confirm(t('taskManagement.settings.confirmLeave'))
)
onMounted(() => {
  loadConfig()
  window.addEventListener('beforeunload', beforeUnload)
})
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
</script>

<style scoped>
.task-config-panel {
  --sl-form-bg: var(--sl-bg-surface);

  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.task-config-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px 32px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.task-config-header h2 {
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
}
.task-config-copy label {
  display: block;
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}
.task-config-header p {
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.4;
}
.task-config-actions span {
  color: var(--sl-text-muted);
  font-size: 12px;
}
.task-config-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.task-config-panel .task-config-actions > [data-ui-button] {
  height: 30px;
}
.task-config-fields {
  padding: 6px 16px 16px;
}
.task-config-fields:disabled {
  opacity: 0.6;
}
.task-config-row {
  display: flex;
  min-height: 58px;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 13px 0;
  border-bottom: 1px solid var(--sl-border-soft);
}
.task-config-row:last-child {
  border-bottom: 0;
}
.task-config-row.is-switch {
  min-height: 47px;
}
.task-config-copy {
  min-width: 0;
}
.task-config-copy p {
  margin: 0;
  font-size: 11.6667px;
  line-height: 19.6px;
}
.task-config-copy p:not(.text-danger-700) {
  color: var(--sl-text-secondary);
}
.task-config-input {
  width: 170px;
  height: 34px;
  flex-shrink: 0;
  padding: 0 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 12px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  line-height: 1;
}
.task-config-input:focus-visible,
.task-config-switch input:focus-visible + span {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.task-config-input[aria-invalid='true'] {
  border-color: var(--sl-danger, #c23932);
}
.task-config-switch {
  position: relative;
  flex-shrink: 0;
}
.task-config-switch input {
  position: absolute;
  opacity: 0;
}
.task-config-switch span {
  display: block;
  width: 34px;
  height: 20px;
  border-radius: 999px;
  background: var(--sl-border-default);
  cursor: pointer;
}
.task-config-switch span::after {
  content: '';
  display: block;
  width: 16px;
  height: 16px;
  transform: translate(2px, 2px);
  border-radius: 50%;
  background: white;
  transition: transform 0.15s;
}
.task-config-switch input:checked + span {
  background: var(--sl-accent);
}
.task-config-switch input:checked + span::after {
  transform: translate(16px, 2px);
}
.task-config-switch input:disabled + span {
  cursor: not-allowed;
  opacity: 0.5;
}
.task-config-save-error,
.task-config-error {
  padding: 16px;
  font-size: 13px;
}
.task-config-error button {
  margin-top: 12px;
}
@media (max-width: 820px), (pointer: coarse) {
  .task-config-header {
    padding-block: 7px;
  }
  .task-config-panel .task-config-actions > [data-ui-button] {
    min-height: 44px;
  }
  .task-config-switch {
    display: flex;
    width: 44px;
    height: 44px;
    align-items: center;
  }
  .task-config-switch input {
    inset: 0;
    width: 100%;
    height: 100%;
    cursor: pointer;
  }
  .task-config-switch input:disabled {
    cursor: not-allowed;
  }
}
@media (width > 820px) and (pointer: coarse) {
  .task-config-row.is-switch {
    padding-block: 6px;
  }
}
@media (max-width: 820px) {
  .task-config-header {
    padding-inline: 12px;
  }
  .task-config-fields {
    padding-inline: 12px;
  }
  .task-config-row {
    flex-wrap: wrap;
    gap: 14px;
  }
  .task-config-copy {
    width: 100%;
  }
  .task-config-input {
    max-width: 100%;
    min-height: 44px;
  }
  .task-config-switch {
    margin: -12px 0;
  }
}
</style>
