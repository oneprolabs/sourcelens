<template>
  <AdminLayout>
    <div class="flex max-w-full flex-col gap-4 py-4">
      <section
        class="overflow-hidden rounded-lg border border-line bg-surface shadow-sm"
      >
        <div
          class="flex flex-col gap-4 border-b border-line px-5 py-4 lg:flex-row lg:items-start lg:justify-between"
        >
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <h1 class="text-xl font-semibold text-ink-900">
                {{ t('lensAdmin.pages.resourceSettings.title') }}
              </h1>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <BaseButton
              variant="outline"
              size="sm"
              :loading="loading"
              @click="load"
            >
              {{ t('common.refresh') }}
            </BaseButton>
          </div>
        </div>

        <div class="px-5 py-4">
          <BaseLoading v-if="loading" />

          <template v-else>
            <div class="space-y-4">
              <div
                v-for="grp in groupedSettings"
                :key="grp.group"
                class="overflow-hidden rounded-lg border border-line"
              >
                <div class="border-b border-line bg-surface-sunken px-4 py-2.5">
                  <h3 class="text-sm font-semibold text-ink-900">
                    {{ grp.title }}
                  </h3>
                </div>
                <table
                  class="settings-table min-w-full table-fixed divide-y divide-line"
                >
                  <colgroup>
                    <col class="w-[48%]" />
                    <col class="w-[52%]" />
                  </colgroup>
                  <tbody class="divide-y divide-line bg-surface">
                    <tr
                      v-for="setting in grp.items"
                      :key="setting.key"
                      class="align-top transition-colors hover:bg-line-soft"
                    >
                      <td class="table-cell">
                        <div class="text-sm font-semibold text-ink-900">
                          {{ setting.label }}
                        </div>
                        <p class="mt-1 text-sm leading-6 text-ink-500">
                          {{ setting.description }}
                        </p>
                      </td>
                      <td class="table-cell">
                        <div
                          class="settings-control flex w-full items-center justify-end gap-3"
                        >
                          <BaseSelect
                            v-model="settingsForm[setting.key]"
                            :aria-label="setting.label"
                          >
                            <option value="">
                              {{ t('lensAdmin.placeholders.noModel') }}
                            </option>
                            <option
                              v-for="config in llmConfigOptions"
                              :key="config.uuid || config.id"
                              :value="config.uuid || config.id"
                            >
                              {{ formatLLMConfigLabel(config) }}
                            </option>
                          </BaseSelect>
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div
              class="mt-4 flex items-center justify-end gap-3 border-t border-line pt-4"
            >
              <BaseButton
                variant="secondary"
                size="sm"
                :disabled="saving"
                @click="resetSettingsForm"
              >
                {{ t('lensAdmin.settings.reset') }}
              </BaseButton>
              <BaseButton
                variant="primary"
                size="sm"
                :loading="saving"
                @click="saveSettings"
              >
                {{ t('lensAdmin.settings.saveChanges') }}
              </BaseButton>
            </div>
            <p v-if="formError" class="mt-2 text-sm text-danger-700">
              {{ formError }}
            </p>
          </template>
        </div>
      </section>
    </div>
  </AdminLayout>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { llmAdminApi } from '@/admin/api/llmAdmin'
import {
  createTenantSetting,
  listTenantSettings,
  updateTenantSetting
} from '@/api/lens'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import { useToast } from '@/composables/useToast'
import { lensConfigurationErrorMessage } from '@/utils/lensConfigurationErrors'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'

import { formatLLMConfigLabel, normalizeList } from './adminHelpers'

const SMART_COLLABORATION_MODEL_KEY = 'lens.smart_collaboration.model_ref'

const { t } = useI18n()
const { showSuccess, showError } = useToast()

const loading = ref(false)
const saving = ref(false)
const formError = ref('')
const tenantSettings = ref([])
const llmConfigOptions = ref([])

const settingsForm = ref({ [SMART_COLLABORATION_MODEL_KEY]: '' })
const initialSettings = ref({ [SMART_COLLABORATION_MODEL_KEY]: '' })

const settingDefinitions = computed(() => [
  {
    key: SMART_COLLABORATION_MODEL_KEY,
    group: 'smart',
    label: t('lensAdmin.resourceSettings.smartCollaborationModelTitle'),
    description: t('lensAdmin.resourceSettings.smartCollaborationModelDesc'),
    type: 'model_ref',
    unit: ''
  }
])

const settingGroupOrder = ['smart']

const groupedSettings = computed(() =>
  settingGroupOrder
    .map((group) => ({
      group,
      title: t(`lensAdmin.resourceSettings.groups.${group}`),
      items: settingDefinitions.value.filter((item) => item.group === group)
    }))
    .filter((entry) => entry.items.length)
)

async function load() {
  loading.value = true
  formError.value = ''
  try {
    const [settingRows, llmRows] = await Promise.all([
      listTenantSettings(),
      llmAdminApi.getLLMConfigAll().catch(() => [])
    ])
    tenantSettings.value = normalizeList(settingRows)
    llmConfigOptions.value = normalizeList(llmRows).filter(
      (config) => config.is_active !== false
    )
    hydrateSettingsForm()
  } catch (error) {
    showError(t('lensAdmin.messages.loadFailed'))
  } finally {
    loading.value = false
  }
}

function hydrateSettingsForm() {
  const setting = tenantSettings.value.find(
    (item) => item.key === SMART_COLLABORATION_MODEL_KEY
  )
  const value =
    setting?.value === null || setting?.value === undefined
      ? ''
      : String(setting.value)
  settingsForm.value = { [SMART_COLLABORATION_MODEL_KEY]: value }
  initialSettings.value = { [SMART_COLLABORATION_MODEL_KEY]: value }
}

function resetSettingsForm() {
  settingsForm.value = { ...initialSettings.value }
  formError.value = ''
}

async function saveSettings() {
  if (saving.value) return
  saving.value = true
  formError.value = ''
  try {
    const payload = {
      key: SMART_COLLABORATION_MODEL_KEY,
      value: String(
        settingsForm.value[SMART_COLLABORATION_MODEL_KEY] || ''
      ).trim(),
      description: t('lensAdmin.resourceSettings.smartCollaborationModelDesc')
    }
    const exists = tenantSettings.value.some(
      (row) => row.key === SMART_COLLABORATION_MODEL_KEY
    )
    if (exists) {
      await updateTenantSetting(SMART_COLLABORATION_MODEL_KEY, payload)
    } else {
      await createTenantSetting(payload)
    }
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    await load()
  } catch (error) {
    formError.value = lensConfigurationErrorMessage(
      error,
      t,
      t('lensAdmin.messages.saveFailed')
    )
    showError(formError.value)
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.table-cell {
  @apply px-4 py-3 align-top text-sm text-ink-700;
}

@media (max-width: 767px) {
  .settings-table,
  .settings-table tbody {
    display: block;
    width: 100%;
  }

  .settings-table {
    min-width: 100% !important;
    table-layout: auto;
  }

  .settings-table colgroup {
    display: none;
  }

  .settings-table tr,
  .settings-table .table-cell {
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
}
</style>
