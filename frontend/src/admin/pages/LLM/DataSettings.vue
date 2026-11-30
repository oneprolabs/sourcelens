<template>
  <AdminLayout>
    <div class="llm-data-settings-page">
      <header class="admin-page-heading mb-4">
        <div class="admin-heading-copy">
          <h1>{{ t('llm.dataSettings.title') }}</h1>
          <p>{{ t('llm.dataSettings.subtitle') }}</p>
        </div>
      </header>
      <BaseLoading v-if="loading" />
      <div v-else-if="loadError" role="alert" class="llm-data-settings-error">
        <p>{{ loadError }}</p>
        <BaseButton class="mt-3" size="sm" @click="loadConfig">{{
          t('common.tryAgain')
        }}</BaseButton>
      </div>
      <form v-else class="llm-data-settings-panel" @submit.prevent="saveConfig">
        <div class="llm-data-settings-header">
          <div>
            <h2>{{ t('llm.dataSettings.sectionTitle') }}</h2>
            <p>{{ t('llm.dataSettings.configNote') }}</p>
          </div>
          <div class="llm-data-settings-actions">
            <span v-if="dirty">{{ t('management.unsavedChanges') }}</span
            ><BaseButton
              type="button"
              variant="secondary"
              size="sm"
              :disabled="saving || !dirty"
              @click="resetForm"
              >{{ t('llm.dataSettings.reset') }}</BaseButton
            ><BaseButton
              type="submit"
              size="sm"
              :loading="saving"
              :disabled="!dirty"
              @click="submitOnKeyboard"
              >{{ t('llm.dataSettings.saveChanges') }}</BaseButton
            >
          </div>
        </div>
        <fieldset :disabled="saving" class="llm-data-settings-fields">
          <div class="llm-data-settings-row">
            <div>
              <label for="llm-retention"
                >{{ t('llm.dataSettings.retentionTitle') }}
                <span>(retention_days)</span></label
              >
              <p>{{ t('llm.dataSettings.retentionDesc') }}</p>
            </div>
            <input
              id="llm-retention"
              v-model.number="form.retention_days"
              class="llm-data-settings-input"
              type="number"
              min="1"
              max="3650"
              required
            />
          </div>
          <div class="llm-data-settings-row">
            <div>
              <label for="llm-cleanup"
                >{{ t('llm.dataSettings.cleanupTitle') }}
                <span>(cleanup_enabled)</span></label
              >
              <p>{{ t('llm.dataSettings.cleanupDesc') }}</p>
            </div>
            <label class="llm-data-settings-switch"
              ><input
                id="llm-cleanup"
                v-model="form.cleanup_enabled"
                type="checkbox"
                role="switch"
                :aria-label="t('llm.dataSettings.cleanupTitle')"
                :disabled="!cleanupAvailable" /><span aria-hidden="true"
            /></label>
          </div>
          <div class="llm-data-settings-row">
            <div>
              <label for="llm-cleanup-cron"
                >{{ t('llm.dataSettings.cleanupCrontab') }}
                <span>(cleanup_crontab)</span></label
              >
              <p>{{ t('llm.dataSettings.crontabHelp') }}</p>
            </div>
            <input
              id="llm-cleanup-cron"
              v-model="form.cleanup_crontab"
              class="llm-data-settings-input is-cron"
              type="text"
              :disabled="!form.cleanup_enabled"
              required
            />
          </div>
          <div class="llm-data-settings-row">
            <div>
              <label for="llm-aggregate-cron"
                >{{ t('llm.dataSettings.aggregationCrontab') }}
                <span>(aggregation_crontab)</span></label
              >
              <p>{{ t('llm.dataSettings.aggregationCrontabDesc') }}</p>
            </div>
            <input
              id="llm-aggregate-cron"
              v-model="form.aggregation_crontab"
              class="llm-data-settings-input is-cron"
              type="text"
              required
            />
          </div>
        </fieldset>
        <p v-if="saveError" role="alert" class="llm-data-settings-error">
          {{ saveError }}
        </p>
        <p v-if="saveSuccess" role="status" class="llm-data-settings-success">
          {{ t('llm.dataSettings.saveSuccess') }}
        </p>
      </form>
      <template v-if="schedules && !loading && !loadError">
        <section
          v-for="kind in scheduleKinds"
          :key="kind"
          class="llm-schedule-card"
          :aria-labelledby="`llm-schedule-${kind}`"
        >
          <div>
            <h2 :id="`llm-schedule-${kind}`">
              {{ t(`llm.dataSettings.schedules.${kind}Title`) }}
            </h2>
            <p>{{ t(`llm.dataSettings.schedules.${kind}Help`) }}</p>
            <dl>
              <div>
                <dt>Cron</dt>
                <dd>
                  <code>{{ schedules[kind]?.cron ?? '—' }}</code>
                </dd>
              </div>
              <div>
                <dt>{{ t('llm.dataSettings.schedules.lastScheduled') }}</dt>
                <dd>
                  <time
                    v-if="schedules[kind]?.last_scheduled_at"
                    :datetime="schedules[kind].last_scheduled_at"
                  >
                    {{
                      formatZonedTimestamp(
                        schedules[kind].last_scheduled_at,
                        preferences.currentTimezone
                      )
                    }}
                  </time>
                  <span v-else>{{
                    t('llm.dataSettings.schedules.noRecord')
                  }}</span>
                </dd>
              </div>
              <div v-if="schedules[kind]?.timezone">
                <dt>{{ t('llm.dataSettings.schedules.timezone') }}</dt>
                <dd>{{ schedules[kind].timezone }}</dd>
              </div>
            </dl>
          </div>
          <span class="llm-schedule-card-status">
            {{ t(`llm.dataSettings.schedules.${scheduleState(kind)}`) }}
          </span>
        </section>
      </template>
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
import { llmAdminApi } from '@/admin/api'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { usePreferencesStore } from '@/store/preferences'
import { formatZonedTimestamp } from '@/utils/timezone'

const { t } = useI18n()
const { showSuccess, showError } = useToast()
const preferences = usePreferencesStore()
const scheduleKinds = ['cleanup', 'aggregation']

const loading = ref(false)
const saving = ref(false)
const cleanupAvailable = ref(true)
const schedules = ref(null)
const loadError = ref('')
const saveError = ref('')
const saveSuccess = ref(false)

const form = reactive({
  retention_days: 365,
  cleanup_enabled: true,
  cleanup_crontab: '0 2 * * *',
  aggregation_crontab: '5 * * * *'
})

const initialValues = reactive({
  retention_days: 365,
  cleanup_enabled: true,
  cleanup_crontab: '0 2 * * *',
  aggregation_crontab: '5 * * * *'
})

const dirty = computed(() =>
  Object.keys(form).some((key) => form[key] !== initialValues[key])
)

function scheduleState(kind) {
  const schedule = schedules.value[kind]
  if (!schedule) return 'notRegistered'
  if (kind === 'cleanup' && !cleanupAvailable.value) return 'unavailable'
  return schedule.enabled ? 'enabled' : 'disabled'
}

function resetForm() {
  Object.assign(form, initialValues)
  saveError.value = ''
  saveSuccess.value = false
}

function assignFromValue(raw) {
  for (const key of Object.keys(form)) {
    if (raw?.[key] !== undefined) form[key] = raw[key]
  }
  cleanupAvailable.value = raw?.cleanup_available !== false
  schedules.value = raw?.schedules ?? null
  Object.assign(initialValues, form)
}

async function loadConfig() {
  loading.value = true
  loadError.value = ''
  try {
    assignFromValue(await llmAdminApi.getMeteringConfig())
  } catch (error) {
    loadError.value = t('common.loadFailed')
  } finally {
    loading.value = false
  }
}

function submitOnKeyboard(event) {
  if (event.type === 'keydown') {
    event.currentTarget.form?.requestSubmit(event.currentTarget)
  }
}

async function saveConfig(event) {
  const saveButton = event?.submitter
  const ownerDocument = saveButton?.ownerDocument
  const hadSaveFocus =
    !!saveButton && ownerDocument?.activeElement === saveButton
  saveError.value = ''
  saveSuccess.value = false
  const payload = Object.fromEntries(
    Object.keys(form)
      .filter((key) => form[key] !== initialValues[key])
      .map((key) => [key, form[key]])
  )
  if (!Object.keys(payload).length) return
  saving.value = true
  try {
    assignFromValue(await llmAdminApi.updateMeteringConfig(payload))
    saveSuccess.value = true
    showSuccess(t('llm.dataSettings.saveSuccess'))
  } catch (error) {
    const payload = error?.response?.data
    const fields = payload?.data ?? payload
    saveError.value = t(
      fields?.cleanup_crontab || fields?.aggregation_crontab
        ? 'llm.dataSettings.invalidSchedule'
        : 'llm.dataSettings.saveFailed'
    )
    showError(saveError.value)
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

onBeforeRouteLeave(
  () => !dirty.value || window.confirm(t('llm.dataSettings.confirmLeave'))
)
function beforeUnload(event) {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}
if (typeof window !== 'undefined')
  window.addEventListener('beforeunload', beforeUnload)
onBeforeUnmount(() => {
  if (typeof window !== 'undefined')
    window.removeEventListener('beforeunload', beforeUnload)
})

onMounted(() => {
  loadConfig()
})
</script>
