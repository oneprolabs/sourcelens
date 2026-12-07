<template>
  <AdminLayout>
    <div
      class="flex h-full min-h-0 max-w-full flex-col py-4"
      :class="isNodeSettings ? 'node-settings' : 'global-settings'"
    >
      <section
        class="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-sm"
      >
        <div
          class="settings-page-header flex shrink-0 flex-col gap-4 border-b border-line px-5 py-4 lg:flex-row lg:items-start lg:justify-between"
        >
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <h1 class="text-xl font-semibold text-ink-900">
                {{
                  isNodeSettings
                    ? t('management.platformNodeSettings')
                    : t('lensAdmin.pages.settings.title')
                }}
              </h1>
              <p class="node-settings-description">
                {{
                  isNodeSettings
                    ? t('management.nodeSettingsDescription')
                    : t('lensAdmin.settings.globalDescription')
                }}
              </p>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <BaseButton
              variant="outline"
              size="sm"
              :loading="loading"
              :disabled="saving"
              @click="refreshSettings"
            >
              <RefreshCw
                v-if="isNodeSettings && !loading"
                class="node-settings-refresh-icon"
                :size="16"
                aria-hidden="true"
              />
              <span class="settings-refresh-text">{{
                t('common.refresh')
              }}</span>
            </BaseButton>
          </div>
        </div>

        <div
          class="settings-page-content min-h-0 flex-1 overflow-y-auto px-5 py-4"
        >
          <BaseLoading v-if="loading" />

          <div v-else-if="loadError" role="alert" class="settings-load-error">
            <p>{{ formErrorText }}</p>
            <BaseButton size="sm" @click="load">{{
              t('common.tryAgain')
            }}</BaseButton>
          </div>
          <template v-else>
            <div class="space-y-4">
              <RegistrationPolicySettings
                v-if="!isNodeSettings"
                ref="registrationForm"
                :value="registrationPolicy"
                :disabled="saving"
              />
              <div
                v-for="grp in groupedSettings"
                :key="grp.group"
                class="settings-group-card overflow-hidden border border-line"
              >
                <div
                  class="node-settings-group-heading border-b border-line bg-surface-sunken px-4 py-2.5"
                >
                  <h3 class="text-sm font-semibold text-ink-900">
                    {{ grp.title }}
                  </h3>
                  <span class="node-settings-group-hint">
                    {{ grp.hint }}
                  </span>
                </div>
                <table
                  class="settings-table min-w-full table-fixed"
                  :class="{
                    'settings-table-wide': grp.items.some(
                      (setting) => setting.type === 'text'
                    )
                  }"
                >
                  <colgroup>
                    <col class="w-[48%]" />
                    <col class="w-[52%]" />
                  </colgroup>
                  <tbody>
                    <tr
                      v-for="setting in grp.items"
                      :key="setting.field?.key || setting.key"
                      class="align-top transition-colors hover:bg-line-soft"
                    >
                      <td class="table-cell">
                        <div class="text-sm font-semibold text-ink-900">
                          {{ setting.label
                          }}<span v-if="setting.unit"
                            >（{{ setting.unit }}）</span
                          ><span
                            >（{{ setting.field?.key || setting.key }}）</span
                          >
                        </div>
                        <p class="mt-1 text-sm leading-6 text-ink-500">
                          {{ setting.description }}
                        </p>
                      </td>
                      <td class="table-cell">
                        <div
                          class="settings-control flex w-full items-center justify-end gap-3"
                        >
                          <input
                            v-if="setting.type === 'history_field'"
                            v-model.number="
                              settingsForm['lens.history_budget'][
                                setting.field.key
                              ]
                            "
                            :aria-label="setting.label"
                            :disabled="saving"
                            type="number"
                            :min="setting.field.min"
                            :max="setting.field.max"
                            class="settings-input w-full max-w-40 rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink-900"
                          />
                          <input
                            v-else-if="setting.type === 'number'"
                            :aria-label="
                              setting.unit
                                ? `${setting.label}（${setting.unit}）`
                                : setting.label
                            "
                            :disabled="saving"
                            v-model.number="settingsForm[setting.key]"
                            type="number"
                            min="1"
                            class="settings-input w-full max-w-40 rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
                          />
                          <BaseSelect
                            v-else-if="setting.type === 'select'"
                            :aria-label="setting.label"
                            :disabled="saving"
                            v-model="settingsForm[setting.key]"
                            class="settings-select min-w-0 max-w-lg"
                          >
                            <option
                              v-for="option in setting.options"
                              :key="option.value"
                              :value="option.value"
                            >
                              {{ option.label }}
                            </option>
                          </BaseSelect>
                          <BaseSelect
                            v-else-if="setting.type === 'model_ref'"
                            :aria-label="setting.label"
                            :disabled="saving"
                            v-model="settingsForm[setting.key]"
                            class="settings-select min-w-0 max-w-lg"
                          >
                            <option value="">
                              {{ t('lensAdmin.placeholders.noModel') }}
                            </option>
                            <option
                              v-for="config in llmConfigOptions"
                              :key="config.uuid"
                              :value="config.uuid"
                            >
                              {{ formatLLMConfigLabel(config) }}
                            </option>
                          </BaseSelect>
                          <input
                            v-else-if="setting.type === 'text'"
                            :aria-label="setting.label"
                            :disabled="saving"
                            v-model="settingsForm[setting.key]"
                            type="text"
                            :placeholder="setting.placeholder"
                            class="settings-input min-w-0 w-full max-w-lg rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
                          />
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div
              class="scheduled-tasks mt-6 overflow-hidden rounded-lg border border-line"
            >
              <div class="border-b border-line px-4 py-3">
                <h3 class="text-sm font-semibold text-ink-900">
                  {{ t('lensAdmin.tasks.title') }}
                </h3>
                <p class="mt-1 text-sm text-ink-500">
                  {{ t('lensAdmin.tasks.description') }}
                </p>
              </div>
              <table
                class="scheduled-tasks-table min-w-full divide-y divide-line"
              >
                <thead class="bg-surface-sunken">
                  <tr>
                    <th class="table-head">
                      {{ t('lensAdmin.tasks.task') }}
                    </th>
                    <th class="table-head">
                      {{ t('lensAdmin.tasks.enabled') }}
                    </th>
                    <th class="table-head">
                      {{ t('lensAdmin.tasks.lastRun') }}
                    </th>
                    <th class="table-head">
                      {{ t('lensAdmin.tasks.lastStatus') }}
                    </th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-line bg-surface">
                  <tr
                    v-for="task in defaultScheduledTasks"
                    :key="task.task_type"
                    class="align-top transition-colors hover:bg-line-soft"
                  >
                    <td class="table-cell">
                      <div class="text-sm font-semibold text-ink-900">
                        {{ task.label }}
                      </div>
                      <p class="mt-1 text-sm leading-6 text-ink-500">
                        {{ task.description }}
                      </p>
                    </td>
                    <td
                      class="task-detail table-cell"
                      :data-label="t('lensAdmin.tasks.enabled')"
                    >
                      <label class="inline-flex items-center gap-2">
                        <input
                          :checked="task.enabled"
                          :disabled="taskSaving[task.task_type]"
                          type="checkbox"
                          class="h-4 w-4 rounded border-line text-brand-600 focus:ring-brand-500"
                          @change="
                            updateScheduledTaskEnabled(
                              task.task_type,
                              $event.target.checked
                            )
                          "
                        />
                        <span class="text-sm text-ink-600">
                          {{
                            task.enabled
                              ? t('common.status.enabled')
                              : t('common.status.disabled')
                          }}
                        </span>
                      </label>
                    </td>
                    <td
                      class="task-detail table-cell text-sm text-ink-600"
                      :data-label="t('lensAdmin.tasks.lastRun')"
                    >
                      {{ formatDateTime(task.last_run_at) }}
                    </td>
                    <td
                      class="task-detail table-cell"
                      :data-label="t('lensAdmin.tasks.lastStatus')"
                    >
                      <StatusBadge :status="task.last_status || 'unknown'" />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </div>
        <div
          v-if="!loading && !loadError"
          class="settings-page-footer flex shrink-0 flex-wrap items-center justify-end gap-3 border-t border-line bg-surface px-5 py-4"
        >
          <p
            v-if="formError"
            role="alert"
            class="settings-save-error w-full break-words text-sm text-danger-700"
          >
            {{ formErrorText }}
          </p>
          <span :class="{ 'settings-dirty': hasChanges }" role="status">
            {{
              hasChanges
                ? t('management.settingsUnsaved')
                : t('management.settingsSaved')
            }}
          </span>
          <BaseButton
            variant="outline"
            size="sm"
            :disabled="saving || !hasChanges"
            @click="resetSettingsForm"
          >
            {{ t('lensAdmin.settings.reset') }}
          </BaseButton>
          <BaseButton
            variant="primary"
            size="sm"
            :loading="saving"
            :disabled="!hasChanges || registrationInvalid || !!loadError"
            @click="saveSettings"
          >
            {{ t('lensAdmin.settings.saveChanges') }}
          </BaseButton>
        </div>
      </section>
    </div>
  </AdminLayout>
</template>

<script setup>
import { RefreshCw } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute } from 'vue-router'

import { llmAdminApi } from '@/admin/api/llmAdmin'
import { lensConfigurationErrorMessage } from '@/utils/lensConfigurationErrors'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import RegistrationPolicySettings from '@/admin/pages/Platform/RegistrationPolicySettings.vue'
import {
  getSystemHealth,
  listGlobalSettings,
  updateGlobalSetting,
  updateSystemTaskEnabled
} from '@/api/lens'
import { useToast } from '@/composables/useToast'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'

import {
  DEFAULT_NODE_IMAGE,
  formatLLMConfigLabel,
  normalizeList
} from './adminHelpers'
import { useShortDateTime } from './useShortDateTime'
import {
  HISTORY_BUDGET_FIELDS,
  invalidHistoryBudgetField,
  normalizeHistoryBudget
} from './historyBudget'

const { t } = useI18n()
const { showSuccess, showError } = useToast()
const formatDateTime = useShortDateTime()
const route = useRoute()
const isNodeSettings = computed(() => route.meta.settingsScope === 'nodes')
const nodeSettingKeys = new Set([
  'public_base_url',
  'lensnode.image',
  'lensnode.defaults.timeout',
  'lensnode.defaults.idle_timeout',
  'lensnode_cleanup.run_absolute_timeout_s',
  'lensnode.health.offline_threshold_s',
  'lensnode.health.probe_timeout_s',
  'lensnode_cleanup.interval_seconds',
  'lensnode_health.interval_seconds'
])

const loading = ref(false)
const saving = ref(false)
const formError = ref(null)
const formErrorText = computed(() => formError.value?.() ?? '')
const loadError = ref(false)
const llmConfigOptions = ref([])
const globalSettings = ref([])
const registrationForm = ref(null)
const registrationPolicyKey = 'auth.registration_policy'
const registrationPolicy = computed(
  () =>
    globalSettings.value.find((item) => item.key === registrationPolicyKey)
      ?.value ?? null
)
const registrationInvalid = computed(
  () => registrationForm.value?.hasChanges && !registrationForm.value.canSave
)
function updateSavedSetting(setting) {
  globalSettings.value = [
    ...globalSettings.value.filter((item) => item.key !== setting.key),
    setting
  ]
}
const systemHealth = ref([])
const taskSaving = ref({})
let loadRequestId = 0

const defaultSettings = {
  public_base_url: '',
  'lensnode.image': '',
  'lensnode.defaults.timeout': 600,
  'lensnode.defaults.idle_timeout': 300,
  'lensnode_cleanup.run_absolute_timeout_s': 14400,
  'retention.run_days': 90,
  'lensnode.health.offline_threshold_s': 120,
  'lensnode.health.probe_timeout_s': 5,
  'lensnode_cleanup.interval_seconds': 3600,
  'lensnode_health.interval_seconds': 60,
  'run_retention.interval_seconds': 86400,
  'lens.skills.generator_model_ref': '',
  'lens.smart_collaboration.model_ref': '',
  'lens.history_budget': { pairs: 20, message_chars: 2000, total_chars: 32000 },
  'lens.datasource_upload.max_bytes': 52428800,
  'lens.datasource_upload.max_extracted_bytes': 104857600,
  'lens.datasource_upload.max_extracted_files': 300,
  'lens.datasource_sync.timeout_s': 21600,
  'lens.datasource_sync.workers': 4,
  'lens.datasource_sync.max_concurrent': 3,
  'lens.datasource_conversion.vision_model_ref': '',
  'lens.datasource_conversion.document_model_ref': '',
  'lens.public_share.policy': 'inherit',
  'evaluation.execution_pool': 'default',
  'evaluation.judge_model_ref': '',
  'evaluation.judge_secondary_model_ref': ''
}

const settingsForm = ref({ ...defaultSettings })
const initialSettings = ref({ ...defaultSettings })

const defaultScheduledTaskMeta = {
  lensnode_cleanup: {
    label: () => t('lensAdmin.tasks.cleanup'),
    description: () => t('lensAdmin.tasks.cleanupDesc')
  },
  lensnode_health: {
    label: () => t('lensAdmin.tasks.health'),
    description: () => t('lensAdmin.tasks.healthDesc')
  },
  run_retention: {
    label: () => t('lensAdmin.tasks.retention'),
    description: () => t('lensAdmin.tasks.retentionDesc')
  }
}

const defaultScheduledTasks = computed(() => {
  const taskTypes = isNodeSettings.value
    ? ['lensnode_cleanup', 'lensnode_health']
    : ['run_retention']
  return taskTypes.map((taskType) => {
    const existing =
      systemHealth.value.find((row) => row.task_type === taskType) || {}
    const meta = defaultScheduledTaskMeta[taskType]
    return {
      task_type: taskType,
      label: meta.label(),
      description: meta.description(),
      enabled: existing.enabled !== false,
      last_run_at: existing.last_run_at || null,
      last_status: existing.last_status || null
    }
  })
})

const settingDefinitions = computed(() => {
  return [
    {
      key: 'public_base_url',
      group: 'deploy',
      label: t('lensAdmin.settings.publicBaseUrlTitle'),
      description: t('lensAdmin.settings.publicBaseUrlDesc'),
      type: 'text',
      unit: '',
      placeholder: window.location.origin
    },
    {
      key: 'lensnode.image',
      group: 'deploy',
      label: t('lensAdmin.settings.nodeImageTitle'),
      description: t('lensAdmin.settings.nodeImageDesc'),
      type: 'text',
      unit: '',
      placeholder: DEFAULT_NODE_IMAGE
    },
    {
      key: 'lensnode.defaults.timeout',
      group: 'runtime',
      label: t('lensAdmin.settings.timeoutTitle'),
      description: t('lensAdmin.settings.timeoutDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lensnode.defaults.idle_timeout',
      group: 'runtime',
      label: t('management.nodeIdleTimeout'),
      description: t('management.nodeIdleTimeoutHint'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lensnode_cleanup.run_absolute_timeout_s',
      group: 'runtime',
      label: t('management.nodeAbsoluteTimeout'),
      description: t('management.nodeAbsoluteTimeoutHint'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lens.smart_collaboration.model_ref',
      group: 'runtime',
      label: t('lensAdmin.settings.smartCollaborationModelTitle'),
      description: t('lensAdmin.settings.smartCollaborationModelDesc'),
      type: 'model_ref',
      unit: ''
    },
    {
      key: 'evaluation.execution_pool',
      group: 'runtime',
      label: t('lensAdmin.settings.evaluationPoolTitle'),
      description: t('lensAdmin.settings.evaluationPoolDesc'),
      type: 'select',
      unit: '',
      options: [
        {
          value: 'default',
          label: t('lensAdmin.settings.evaluationPoolDefault')
        },
        {
          value: 'evaluation',
          label: t('lensAdmin.settings.evaluationPoolDedicated')
        }
      ]
    },
    {
      key: 'evaluation.judge_model_ref',
      group: 'runtime',
      label: t('lensAdmin.settings.evaluationJudgeTitle'),
      description: t('lensAdmin.settings.evaluationJudgeDesc'),
      type: 'model_ref',
      unit: ''
    },
    {
      key: 'evaluation.judge_secondary_model_ref',
      group: 'runtime',
      label: t('lensAdmin.settings.evaluationJudgeSecondaryTitle'),
      description: t('lensAdmin.settings.evaluationJudgeSecondaryDesc'),
      type: 'model_ref',
      unit: ''
    },
    {
      key: 'retention.run_days',
      group: 'runtime',
      label: t('lensAdmin.settings.retentionTitle'),
      description: t('lensAdmin.settings.retentionDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.daysUnit')
    },
    {
      key: 'lensnode.health.offline_threshold_s',
      group: 'health',
      label: t('lensAdmin.settings.offlineTitle'),
      description: t('lensAdmin.settings.offlineDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lensnode.health.probe_timeout_s',
      group: 'health',
      label: t('lensAdmin.settings.probeTimeoutTitle'),
      description: t('lensAdmin.settings.probeTimeoutDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lensnode_health.interval_seconds',
      group: 'health',
      label: t('lensAdmin.settings.healthIntervalTitle'),
      description: t('lensAdmin.settings.healthIntervalDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lensnode_cleanup.interval_seconds',
      group: 'health',
      label: t('lensAdmin.settings.cleanupIntervalTitle'),
      description: t('lensAdmin.settings.cleanupIntervalDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'run_retention.interval_seconds',
      group: 'health',
      label: t('lensAdmin.settings.retentionIntervalTitle'),
      description: t('lensAdmin.settings.retentionIntervalDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lens.history_budget',
      group: 'history',
      label: t('lensAdmin.settings.historyBudgetTitle'),
      description: t('lensAdmin.settings.historyBudgetDesc'),
      type: 'history_budget',
      unit: '',
      fields: HISTORY_BUDGET_FIELDS.map((field) => ({
        ...field,
        label: t(`lensAdmin.settings.historyFields.${field.key}.title`),
        description: t(
          `lensAdmin.settings.historyFields.${field.key}.description`
        )
      }))
    },
    ...['max_bytes', 'max_extracted_bytes', 'max_extracted_files'].map(
      (key) => ({
        key: `lens.datasource_upload.${key}`,
        group: 'knowledge_upload',
        label: t(`lensAdmin.resourceSettings.${key}`),
        description: t(`lensAdmin.resourceSettings.${key}Desc`),
        type: 'number',
        unit: key === 'max_extracted_files' ? '' : 'bytes'
      })
    ),
    {
      key: 'lens.datasource_sync.timeout_s',
      group: 'knowledge_sync',
      label: t('lensAdmin.resourceSettings.syncTimeoutTitle'),
      description: t('lensAdmin.resourceSettings.syncTimeoutDesc'),
      type: 'number',
      unit: t('lensAdmin.settings.secondsUnit')
    },
    {
      key: 'lens.datasource_sync.workers',
      group: 'knowledge_sync',
      label: t('lensAdmin.resourceSettings.syncWorkersTitle'),
      description: t('lensAdmin.resourceSettings.syncWorkersDesc'),
      type: 'number',
      unit: t('lensAdmin.resourceSettings.workersUnit')
    },
    {
      key: 'lens.datasource_sync.max_concurrent',
      group: 'knowledge_sync',
      label: t('lensAdmin.resourceSettings.maxConcurrentTitle'),
      description: t('lensAdmin.resourceSettings.maxConcurrentDesc'),
      type: 'number',
      unit: t('lensAdmin.resourceSettings.workersUnit')
    },
    {
      key: 'lens.datasource_conversion.vision_model_ref',
      group: 'knowledge_conversion',
      label: t('lensAdmin.resourceSettings.visionModelTitle'),
      description: t('lensAdmin.resourceSettings.visionModelDesc'),
      type: 'model_ref',
      unit: ''
    },
    {
      key: 'lens.datasource_conversion.document_model_ref',
      group: 'knowledge_conversion',
      label: t('lensAdmin.resourceSettings.documentModelTitle'),
      description: t('lensAdmin.resourceSettings.documentModelDesc'),
      type: 'model_ref',
      unit: ''
    },
    {
      key: 'lens.skills.generator_model_ref',
      group: 'advanced',
      label: t('lensAdmin.settings.skillGeneratorModelTitle'),
      description: t('lensAdmin.settings.skillGeneratorModelDesc'),
      type: 'model_ref',
      unit: ''
    },
    {
      key: 'lens.public_share.policy',
      group: 'advanced',
      label: t('lensAdmin.settings.publicSharePolicyTitle'),
      description: t('lensAdmin.settings.publicSharePolicyDesc'),
      type: 'select',
      unit: '',
      options: [
        {
          value: 'inherit',
          label: t('lensAdmin.settings.publicSharePolicyInherit')
        },
        {
          value: 'public',
          label: t('lensAdmin.settings.publicSharePolicyPublic')
        },
        {
          value: 'login',
          label: t('lensAdmin.settings.publicSharePolicyLogin')
        }
      ]
    }
  ].filter(
    (setting) => nodeSettingKeys.has(setting.key) === isNodeSettings.value
  )
})

const hasChanges = computed(
  () =>
    registrationForm.value?.hasChanges ||
    settingDefinitions.value.some(
      ({ key }) =>
        JSON.stringify(settingsForm.value[key]) !==
        JSON.stringify(initialSettings.value[key])
    )
)

const nodeSettingGroupOrder = ['deploy', 'runtime', 'health']
const globalSettingGroupOrder = [
  'records',
  'history',
  'models',
  'evaluation',
  'sharing',
  'knowledge_upload',
  'knowledge_sync',
  'knowledge_conversion'
]
const globalSettingGroups = {
  'retention.run_days': 'records',
  'run_retention.interval_seconds': 'records',
  'lens.history_budget': 'history',
  'lens.datasource_upload.max_bytes': 'knowledge_upload',
  'lens.datasource_upload.max_extracted_bytes': 'knowledge_upload',
  'lens.datasource_upload.max_extracted_files': 'knowledge_upload',
  'lens.datasource_sync.timeout_s': 'knowledge_sync',
  'lens.datasource_sync.workers': 'knowledge_sync',
  'lens.datasource_sync.max_concurrent': 'knowledge_sync',
  'lens.datasource_conversion.vision_model_ref': 'knowledge_conversion',
  'lens.datasource_conversion.document_model_ref': 'knowledge_conversion',
  'lens.smart_collaboration.model_ref': 'models',
  'lens.skills.generator_model_ref': 'models',
  'evaluation.execution_pool': 'evaluation',
  'evaluation.judge_model_ref': 'evaluation',
  'evaluation.judge_secondary_model_ref': 'evaluation',
  'lens.public_share.policy': 'sharing'
}

const groupedSettings = computed(() => {
  const order = isNodeSettings.value
    ? nodeSettingGroupOrder
    : globalSettingGroupOrder
  return order
    .map((group) => ({
      group,
      title: isNodeSettings.value
        ? t(`management.nodeSettingsGroupTitles.${group}`)
        : t(`lensAdmin.settings.globalGroups.${group}.title`),
      hint: isNodeSettings.value
        ? t(`management.nodeSettingsGroups.${group}`)
        : t(`lensAdmin.settings.globalGroups.${group}.description`),
      items: settingDefinitions.value
        .filter(
          (item) =>
            (isNodeSettings.value
              ? item.group
              : globalSettingGroups[item.key]) === group
        )
        .flatMap((item) =>
          item.type === 'history_budget'
            ? item.fields.map((field) => ({
                ...item,
                field,
                label: field.label,
                description: field.description,
                type: 'history_field'
              }))
            : [item]
        )
    }))
    .filter((entry) => entry.items.length)
})

async function load() {
  const requestId = ++loadRequestId
  loading.value = true
  formError.value = null
  loadError.value = false
  try {
    const [settingRows, healthRows, llmRows] = await Promise.all([
      listGlobalSettings(),
      getSystemHealth(),
      isNodeSettings.value
        ? []
        : llmAdminApi.getLLMConfigAll({ scope: 'global' }).catch(() => [])
    ])

    if (requestId !== loadRequestId) return

    globalSettings.value = normalizeList(settingRows)
    systemHealth.value = normalizeList(healthRows)
    llmConfigOptions.value = normalizeList(llmRows)
    hydrateSettingsForm()
  } catch (error) {
    if (requestId !== loadRequestId) return
    loadError.value = true
    const key = lensConfigurationErrorMessage(
      error,
      (key) => key,
      'lensAdmin.messages.loadFailed'
    )
    formError.value = () => t(key)
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}

function hydrateSettingsForm() {
  const next = { ...defaultSettings }
  globalSettings.value.forEach((setting) => {
    if (setting.key in next) {
      const definition = settingDefinitions.value.find(
        (item) => item.key === setting.key
      )
      if (definition?.type === 'select') {
        next[setting.key] = String(setting.value ?? next[setting.key])
        return
      }
      next[setting.key] =
        definition?.type === 'number'
          ? Number(setting.value ?? next[setting.key])
          : definition?.type === 'history_budget'
            ? normalizeHistoryBudget(setting.value)
            : (setting.value ?? next[setting.key])
    }
  })
  settingsForm.value = {
    ...next,
    'lens.history_budget': { ...next['lens.history_budget'] }
  }
  initialSettings.value = {
    ...next,
    'lens.history_budget': { ...next['lens.history_budget'] }
  }
}

function resetSettingsForm() {
  settingsForm.value = {
    ...initialSettings.value,
    'lens.history_budget': { ...initialSettings.value['lens.history_budget'] }
  }
  registrationForm.value?.reset()
  formError.value = null
}

function refreshSettings() {
  if (confirmNavigation()) load()
}

async function saveSettings(event) {
  if (saving.value || registrationInvalid.value) return
  const registration = registrationForm.value
  const policy = registration?.hasChanges ? registration.payload : null
  const saveButton = event.currentTarget
  const ownerDocument = saveButton.ownerDocument
  const hadSaveFocus = ownerDocument.activeElement === saveButton
  formError.value = null
  for (const setting of settingDefinitions.value) {
    if (setting.type === 'history_budget') {
      const invalid = invalidHistoryBudgetField(settingsForm.value[setting.key])
      if (invalid) {
        formError.value = () =>
          t('lensAdmin.settings.historyInvalid', {
            field: t(`lensAdmin.settings.historyFields.${invalid.key}.title`),
            min: invalid.min,
            max: invalid.max
          })
      }
    }
    if (setting.type === 'number') {
      const value = Number(settingsForm.value[setting.key])
      if (!Number.isInteger(value) || value < 1) {
        formError.value = () =>
          t('management.settingPositiveInteger', {
            setting: settingDefinitions.value.find(
              ({ key }) => key === setting.key
            )?.label
          })
      }
    }
    if (formError.value) return
  }

  saving.value = true
  let savedRegularSetting = false
  let savingRegistration = false
  try {
    for (const setting of settingDefinitions.value) {
      if (
        JSON.stringify(settingsForm.value[setting.key]) ===
        JSON.stringify(initialSettings.value[setting.key])
      )
        continue
      const value =
        setting.type === 'number'
          ? Number(settingsForm.value[setting.key])
          : setting.type === 'select'
            ? settingsForm.value[setting.key] || defaultSettings[setting.key]
            : settingsForm.value[setting.key] || ''
      const payload = {
        key: setting.key,
        value,
        description: setting.description
      }
      const saved = await updateGlobalSetting(setting.key, payload)
      updateSavedSetting(saved)
      settingsForm.value[setting.key] = value
      initialSettings.value[setting.key] =
        setting.type === 'history_budget' ? { ...value } : value
      savedRegularSetting = true
    }
    if (policy) {
      savingRegistration = true
      updateSavedSetting(
        await updateGlobalSetting(registrationPolicyKey, { value: policy })
      )
    }
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    if (isNodeSettings.value) await load()
    return
  } catch (error) {
    if (savingRegistration) {
      const key = error?.response?.status === 400 ? 'invalid' : 'saveFailed'
      formError.value = () => {
        const reason = t(`platformRegistration.${key}`)
        return savedRegularSetting
          ? t('platformRegistration.partialSave', { reason })
          : reason
      }
    } else {
      const key = lensConfigurationErrorMessage(
        error,
        (key) => key,
        'lensAdmin.messages.saveFailed'
      )
      formError.value = () => t(key)
    }
  } finally {
    saving.value = false
  }
  if (!hadSaveFocus) return
  await nextTick()
  if (
    saveButton.isConnected &&
    !saveButton.disabled &&
    ownerDocument.activeElement === ownerDocument.body
  ) {
    saveButton.focus()
  }
}

async function updateScheduledTaskEnabled(taskType, enabled) {
  taskSaving.value = { ...taskSaving.value, [taskType]: true }
  try {
    const task = await updateSystemTaskEnabled(taskType, enabled)
    systemHealth.value = [
      ...systemHealth.value.filter((row) => row.task_type !== taskType),
      task
    ]
    showSuccess(t('lensAdmin.messages.saveSuccess'))
  } catch (error) {
    showError(
      lensConfigurationErrorMessage(
        error,
        t,
        t('lensAdmin.messages.saveFailed')
      )
    )
  } finally {
    taskSaving.value = { ...taskSaving.value, [taskType]: false }
  }
}

onMounted(load)
onBeforeUnmount(() => {
  loadRequestId++
})
watch(() => route.meta.settingsScope, load)
const confirmNavigation = () =>
  !hasChanges.value || window.confirm(t('lensAdmin.messages.unsavedChanges'))
onBeforeRouteLeave(confirmNavigation)
onBeforeRouteUpdate(confirmNavigation)
</script>

<style scoped>
:is(.node-settings, .global-settings) {
  --sl-form-bg: var(--sl-bg-surface);
  --settings-card-shadow:
    0 1px 2px rgb(23 24 28 / 3%), 0 4px 16px rgb(23 24 28 / 4%);
  --settings-footer-shadow:
    0 6px 20px rgb(23 24 28 / 10%), 0 18px 48px rgb(23 24 28 / 8%);
  --settings-dirty-color: #c27a0a;
  height: auto;
  padding: 0;
}
:global(:root[data-theme='dark'] :is(.node-settings, .global-settings)) {
  --settings-card-shadow:
    0 1px 2px rgb(0 0 0 / 30%), 0 4px 16px rgb(0 0 0 / 18%);
  --settings-footer-shadow:
    0 8px 24px rgb(0 0 0 / 50%), 0 20px 48px rgb(0 0 0 / 40%);
  --settings-dirty-color: #efb04c;
}
:global(.admin-main:has(.node-settings, .global-settings)) {
  padding-bottom: 12px;
  scroll-padding-block-end: 118px;
}
:is(.node-settings, .global-settings) > section {
  height: auto;
  overflow: visible;
  border: 0;
  background: transparent;
  box-shadow: none;
}
.node-settings .settings-page-header {
  flex-direction: row;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 0 0 6px;
  border: 0;
}
.node-settings .settings-page-header > div:first-child > div {
  align-items: baseline;
  gap: 4px 14px;
}
.node-settings .settings-page-header > div:last-child {
  flex: none;
}
.node-settings-refresh-icon {
  display: none;
}
.node-settings h1 {
  font-size: 20px;
  line-height: 1.3;
}
.node-settings-description {
  color: var(--sl-text-muted);
  font-size: 13px;
}
.node-settings .node-settings-description {
  line-height: 1.5;
}
.node-settings .settings-page-content {
  overflow: visible;
  padding: 0;
  container-type: inline-size;
}
.node-settings .node-settings-group-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  min-height: 42px;
  padding: 12px 16px;
  background: var(--sl-bg-surface);
}
:is(.node-settings, .global-settings) .node-settings-group-heading h3 {
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: -0.012em;
  line-height: 17.55px;
}
.settings-group-card {
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.settings-group-card + .settings-group-card {
  margin-top: 12px;
}
.node-settings-group-hint {
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.4;
}
.node-settings .settings-table {
  width: calc(100% - 32px);
  min-width: 0;
  margin: 6px 16px 16px;
  table-layout: auto;
}
.settings-table tr:not(:last-child) {
  border-bottom: 1px solid var(--sl-border-soft);
}
.node-settings .settings-table .table-cell {
  padding: 13px 0;
  vertical-align: middle;
}
:is(.node-settings, .global-settings) .settings-table .table-cell p {
  margin-top: 0;
  font-size: 12px;
  line-height: 19.6px;
}
.node-settings .settings-table .table-cell:first-child > div {
  font-size: 13px;
  line-height: 18.2px;
  overflow-wrap: anywhere;
}
:is(.node-settings, .global-settings) .settings-input {
  font-family: var(--sl-font-mono, monospace);
  font-size: 12px;
  border-color: var(--sl-border-strong);
  padding: 0 10px;
  border-radius: 12px;
  line-height: 1;
}
@media (min-width: 821px) {
  .node-settings .settings-table {
    table-layout: fixed;
  }
  .node-settings .settings-table col:first-child {
    width: auto;
  }
  .node-settings .settings-table col:last-child {
    width: 180px;
  }
  .node-settings .settings-table-wide col:last-child {
    width: clamp(180px, 100cqw - 250px, 420px);
  }
  .node-settings .settings-table .table-cell:first-child {
    padding-right: 12px;
  }
  .node-settings .settings-input[type='text'] {
    max-width: 420px;
  }
  .node-settings .settings-input[type='number'] {
    max-width: 180px;
  }
  .node-settings .settings-input {
    height: 34px;
  }
}
:is(.node-settings, .global-settings) .settings-page-footer {
  position: sticky;
  z-index: 1;
  bottom: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) repeat(2, fit-content(35%));
  gap: 10px;
  margin-top: 12px;
  padding: 16px;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  box-shadow: var(--settings-footer-shadow);
}
:is(.node-settings, .global-settings) .settings-save-error {
  grid-column: 1 / -1;
}
:is(.node-settings, .global-settings) .settings-page-footer > [role='status'] {
  margin: 0;
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.settings-dirty::before {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-inline-end: 4px;
  border-radius: 50%;
  background: var(--settings-dirty-color);
  content: '';
}
:is(.node-settings, .global-settings)
  .settings-page-footer
  :deep(button[data-ui-button]) {
  height: auto;
  min-width: 0;
  min-height: 36px;
  padding: 3px 18px;
  overflow-wrap: anywhere;
  white-space: normal;
  line-height: 1.2;
}
:is(.node-settings, .global-settings)
  .settings-page-footer
  :deep(button[data-variant='outline']) {
  border-color: var(--sl-border-strong);
}
@media (max-width: 820px), (pointer: coarse) {
  :is(.node-settings, .global-settings)
    .settings-page-footer
    :deep(button[data-ui-button]) {
    min-width: 44px;
    min-height: 44px;
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  :is(.node-settings, .global-settings) .settings-page-footer {
    padding-block: 12px;
  }
}
.global-settings .settings-page-header {
  flex-direction: row;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 0 0 6px;
  border: 0;
}
.global-settings .settings-page-header > div:first-child > div {
  align-items: baseline;
  gap: 4px 14px;
}
.global-settings .settings-page-header > div:last-child {
  flex: none;
}
.global-settings h1 {
  font-size: 20px;
  line-height: 1.3;
}
.global-settings .node-settings-description {
  line-height: 1.5;
}
.global-settings .settings-page-content {
  overflow: visible;
  padding: 0;
  container-type: inline-size;
}
.global-settings .node-settings-group-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  min-height: 42px;
  padding-block: 12px;
  background: var(--sl-bg-surface);
}
.global-settings .settings-table {
  width: calc(100% - 32px);
  min-width: 0;
  margin: 6px 16px 16px;
}
.global-settings .settings-table .table-cell {
  padding: 13px 0;
  vertical-align: middle;
}
.global-settings .settings-table .table-cell:first-child > div {
  font-size: 13px;
  line-height: 18.2px;
  overflow-wrap: anywhere;
}
@media (min-width: 821px) {
  .global-settings .settings-table col:first-child {
    width: auto;
  }
  .global-settings .settings-table col:last-child {
    width: 180px;
  }
  .global-settings .settings-table-wide col:last-child {
    width: min(420px, 55cqw);
  }
  .global-settings .settings-table .table-cell:first-child {
    padding-right: 14px;
  }
  .global-settings .settings-input[type='number'] {
    max-width: 180px;
  }
  .global-settings .settings-input {
    height: 34px;
  }
}
.global-settings .settings-select :deep(.sl-dropdown-trigger) {
  border-radius: 12px;
}
@media (max-width: 820px) {
  .global-settings .settings-page-footer {
    padding: 8px 12px;
    border-radius: 18px;
  }
}
.settings-load-error {
  padding: 16px;
  color: var(--sl-text-primary);
}
.settings-load-error button {
  margin-top: 12px;
}
.table-head {
  @apply border-b border-line px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-ink-500;
}

.table-cell {
  @apply px-4 py-3 align-top text-sm text-ink-700;
}

@media (max-width: 820px) {
  .node-settings .settings-table {
    width: auto;
    min-width: 0 !important;
  }
  .global-settings .settings-table {
    min-width: 0 !important;
  }
  .settings-table,
  .settings-table tbody,
  .scheduled-tasks-table,
  .scheduled-tasks-table tbody {
    display: block;
    width: 100%;
  }

  .settings-table,
  .scheduled-tasks-table {
    min-width: 100% !important;
    table-layout: auto;
  }
  .settings-table colgroup {
    display: none;
  }

  .scheduled-tasks-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
  }

  .settings-table tr,
  .settings-table .table-cell,
  .scheduled-tasks-table tr {
    display: block;
    width: 100%;
  }

  .settings-table .table-cell:first-child {
    @apply pb-2;
  }

  .settings-table .table-cell:last-child {
    @apply pt-0;
  }

  .settings-control {
    @apply flex-col items-stretch gap-2;
  }

  .settings-control .settings-input {
    min-width: 0;
    max-width: none;
  }

  .global-settings .settings-page-header {
    flex-direction: row;
    align-items: flex-start;
    gap: 8px;
    padding-bottom: 12px;
  }

  .global-settings .settings-page-header > div:first-child {
    flex: 1;
  }

  .global-settings .settings-page-header > div:first-child > div {
    display: block;
  }

  .global-settings h1 {
    font-size: 17px;
  }

  .global-settings .node-settings-description {
    margin-top: 2px;
    font-size: 12.5px;
  }

  .global-settings .settings-table {
    width: calc(100% - 24px);
    margin: 6px 12px 12px;
  }

  .global-settings .node-settings-group-heading {
    padding-right: 12px;
    padding-left: 12px;
  }

  .global-settings .settings-table .table-cell:first-child {
    padding: 13px 0 14px;
  }

  .global-settings .settings-table .table-cell:first-child > div {
    font-size: 13px;
    line-height: 1.4;
  }

  .global-settings .settings-table .table-cell:last-child {
    padding: 0 0 13px;
  }

  .global-settings .settings-control {
    flex-direction: row;
    align-items: center;
  }

  .global-settings .settings-control .settings-input {
    flex: 1;
  }

  .global-settings .settings-select,
  .global-settings .settings-control .settings-input {
    width: 100%;
    max-width: none;
  }

  .global-settings .settings-control .settings-input {
    height: 42px;
  }

  .settings-group-card {
    border-radius: 18px;
    box-shadow: var(--settings-card-shadow);
  }

  .scheduled-tasks {
    @apply overflow-x-hidden;
  }

  .scheduled-tasks-table .table-cell {
    display: block;
    width: 100%;
  }

  .scheduled-tasks-table .task-detail {
    display: grid;
    grid-template-columns: minmax(5rem, 36%) minmax(0, 1fr);
    @apply gap-3 border-t border-line py-3;
  }

  .scheduled-tasks-table .task-detail::before {
    content: attr(data-label);
    @apply text-xs font-semibold uppercase tracking-wide text-ink-500;
  }
}

@media (max-width: 820px) {
  .node-settings .settings-page-header {
    gap: 8px;
    padding-bottom: 11px;
  }
  .node-settings .settings-page-header > div:first-child {
    flex: 1;
  }
  .node-settings .settings-page-header > div:first-child > div {
    display: block;
  }
  .node-settings h1 {
    font-size: 17px;
  }
  .node-settings-description {
    margin-top: 3px;
  }
  .node-settings .node-settings-description {
    font-size: 12.5px;
  }
  .node-settings .settings-table,
  .node-settings .settings-table tbody,
  .node-settings .settings-table tr,
  .node-settings .settings-table .table-cell {
    display: block;
    width: 100%;
  }
  .node-settings .settings-table {
    width: calc(100% - 24px);
    min-width: 0 !important;
    margin: 6px 12px 12px;
  }
  .node-settings .settings-table colgroup {
    display: none;
  }
  .node-settings .node-settings-group-heading {
    padding-right: 12px;
    padding-left: 12px;
  }
  .node-settings .settings-table .table-cell:first-child {
    padding: 13px 0 14px;
  }
  .node-settings .settings-table .table-cell:last-child {
    padding: 0 0 13px;
  }
  .node-settings .settings-control .settings-input {
    width: 100%;
    max-width: none;
    height: 42px;
  }
  .node-settings .settings-page-footer {
    padding: 8px 12px;
    border-radius: 18px;
  }
}
@media (821px <= width <= 1100px) {
  :is(.node-settings, .global-settings) .settings-page-header {
    padding-bottom: 12px;
  }
  :is(.node-settings, .global-settings)
    .settings-page-header
    > div:first-child
    > div {
    display: block;
  }
  :is(.node-settings, .global-settings) .node-settings-description {
    margin-top: 4px;
  }
}
@media (max-width: 359px) {
  .node-settings .settings-page-header :deep(button[data-ui-button]) {
    width: 44px;
    padding: 0;
  }
  .node-settings-refresh-icon {
    display: block;
  }
  .node-settings .settings-refresh-text {
    @apply sr-only;
  }
}
</style>
