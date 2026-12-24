<template>
  <section :aria-busy="loading">
    <header class="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h2 class="sr-only">{{ label('title') }}</h2>
      <p class="text-sm text-theme-muted">{{ label('description') }}</p>
      <BaseButton v-if="!readonly" size="sm" :disabled="!runtimes.length || loading" @click="open()">
        <Plus :size="16" aria-hidden="true" />
        {{ label('add') }}
      </BaseButton>
    </header>

    <ListResultState v-if="loadError" error :error-message="label('loadFailed')" @retry="load" />
    <p v-else-if="loading" class="admin-list-panel p-4 text-sm text-theme-muted" role="status">
      {{ t('common.loading') }}
    </p>
    <template v-else>
      <nav class="runtime-flow" :aria-label="label('flowLabel')">
        <router-link to="/management/llm/config" class="runtime-flow-step">
          <span class="runtime-flow-icon"><BrainCircuit :size="16" aria-hidden="true" /></span>
          <span class="min-w-0 flex-1">
            <span class="runtime-flow-title">{{ label('flowModels') }}</span>
            <span class="runtime-flow-copy" :data-state="flow.modelCount ? 'ready' : 'attention'">
              {{
                flow.modelCount
                  ? label('flowModelsReady', { count: flow.modelCount, model: flow.defaultModelLabel })
                  : label('flowModelsMissing')
              }}
            </span>
          </span>
          <ChevronRight :size="16" class="runtime-flow-arrow" aria-hidden="true" />
        </router-link>
        <span class="runtime-flow-step" aria-current="step" data-current>
          <span class="runtime-flow-icon"><SquareTerminal :size="16" aria-hidden="true" /></span>
          <span class="min-w-0 flex-1">
            <span class="runtime-flow-title">{{ label('flowConnections') }}</span>
            <span class="runtime-flow-copy">
              {{
                label('flowConnectionsReady', {
                  enabled: flow.enabledConnectionCount,
                  total: flow.connectionCount,
                  builtIn: flow.builtInCount
                })
              }}
            </span>
          </span>
        </span>
        <router-link to="/management/lens/assistants" class="runtime-flow-step">
          <span class="runtime-flow-icon"><Bot :size="16" aria-hidden="true" /></span>
          <span class="min-w-0 flex-1">
            <span class="runtime-flow-title">{{ label('flowAssistants') }}</span>
            <span class="runtime-flow-copy">
              {{
                flow.assistantCount
                  ? label('flowAssistantsReady', { count: flow.assistantCount })
                  : label('flowAssistantsEmpty')
              }}
            </span>
          </span>
          <ChevronRight :size="16" class="runtime-flow-arrow" aria-hidden="true" />
        </router-link>
      </nav>

      <div class="mb-3 flex flex-wrap items-center gap-3">
        <BaseSelect v-model="runtimeFilter" :full-width="false" class="w-48 max-w-full" :aria-label="label('runtimeFilter')">
          <option value="">{{ label('allRuntimes') }}</option>
          <option v-for="runtime in runtimes" :key="runtime.runtime_id" :value="runtime.runtime_id">
            {{ runtimeLabel(runtime) }}
          </option>
        </BaseSelect>
        <span class="text-xs text-theme-muted" role="status">
          {{ label('resultCount', { count: filteredRows.length }) }}
        </span>
      </div>
      <div v-if="!filteredRows.length" class="admin-list-panel grid justify-items-center gap-2 p-8 text-center">
        <p class="text-sm text-theme-muted">{{ label(runtimeFilter ? 'emptyFiltered' : 'empty') }}</p>
        <BaseButton v-if="runtimeFilter" size="sm" variant="ghost" @click="runtimeFilter = ''">
          {{ t('management.memberClearFilters') }}
        </BaseButton>
      </div>
      <ul v-else class="admin-list-panel divide-y divide-line-soft">
        <li v-for="row in filteredRows" :key="row.uuid" class="runtime-row">
          <div class="flex min-w-0 items-center gap-3">
            <span class="runtime-icon"><RuntimePluginIcon :name="row.runtime_icon" /></span>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span class="break-words font-medium text-theme [overflow-wrap:anywhere]">{{ connectionLabel(row) }}</span>
                <span v-if="row.built_in" class="runtime-tag">{{ label('builtIn') }}</span>
              </div>
              <p class="break-words text-xs text-theme-muted">
                {{ row.built_in ? runtimeDescription(row) : runtimeLabel(row) }}
                <span aria-hidden="true"> · </span>
                {{ label('assistantCount', { count: row.assistant_count || 0 }) }}
              </p>
            </div>
          </div>
          <div class="min-w-0">
            <p class="break-words text-sm font-medium text-theme">{{ modelSummary(row).label }}</p>
            <p class="break-words text-xs text-theme-muted">
              {{ modelSummary(row).scope }} · {{ modelSummary(row).source }} ·
              {{ row.lensnode_name || label('automatic') }}
            </p>
            <p v-if="modelSummary(row).warning" class="runtime-warning">
              {{ modelSummary(row).warning }}
            </p>
          </div>
          <div class="flex flex-wrap items-center justify-between gap-3 sm:flex-col sm:items-end sm:justify-center">
            <span class="runtime-status" :data-enabled="row.enabled">
              {{ label(row.enabled ? 'enabled' : 'disabled') }}
            </span>
            <div v-if="!readonly" class="flex flex-wrap items-center gap-2">
              <router-link
                v-if="row.enabled"
                class="runtime-action"
                :to="assistantCreateRoute(row)"
                :aria-label="label('createAssistantFor', { name: connectionLabel(row) })"
              >
                <Bot :size="14" aria-hidden="true" />
                {{ label('createAssistant') }}
              </router-link>
              <BaseButton
                v-if="!row.built_in" size="sm" variant="outline"
                :aria-label="`${t('common.edit')}: ${row.name}`" @click="open(row)"
              >
                {{ t('common.edit') }}
              </BaseButton>
            </div>
          </div>
        </li>
      </ul>
    </template>

    <BaseModal :show="Boolean(draft)" :title="label(draft?.uuid ? 'editTitle' : 'add')" @close="close">
      <form v-if="draft" id="runtime-connection-form" class="grid gap-5" @submit.prevent="save">
        <fieldset v-if="!draft.uuid" :disabled="saving">
          <legend class="mb-2 text-sm font-medium text-theme">{{ label('runtime') }}</legend>
          <div class="grid gap-2 sm:grid-cols-2">
            <label v-for="runtime in runtimes" :key="runtime.runtime_id" class="runtime-option">
              <input
                v-model="draft.runtime_id" type="radio" name="runtime-type"
                :value="runtime.runtime_id" :aria-label="runtimeLabel(runtime)" class="sr-only"
                required @change="changeRuntime"
              />
              <span class="runtime-icon"><RuntimePluginIcon :name="runtime.icon" /></span>
              <span class="min-w-0 flex-1">
                <span class="block text-sm font-medium text-theme">{{ runtimeLabel(runtime) }}</span>
                <span class="mt-1 block text-xs text-theme-muted">{{ runtimeDescription(runtime) }}</span>
              </span>
              <Check v-if="draft.runtime_id === runtime.runtime_id" :size="16" aria-hidden="true" class="shrink-0 text-theme" />
            </label>
          </div>
        </fieldset>
        <div v-else-if="selectedRuntime" class="flex items-center gap-3">
          <span class="runtime-icon"><RuntimePluginIcon :name="selectedRuntime.icon" /></span>
          <div>
            <p class="text-sm font-medium text-theme">{{ runtimeLabel(selectedRuntime) }}</p>
            <p class="text-xs text-theme-muted">{{ label('typeLocked') }}</p>
          </div>
        </div>

        <template v-if="selectedRuntime">
          <BaseInput
            v-model="draft.name" :label="label('name')" :placeholder="runtimeLabel(selectedRuntime)"
            :error="saveError === 'nameExists' ? label(saveError) : ''"
            :disabled="saving" required maxlength="120" @update:model-value="saveError = ''"
          />

          <BaseSelect
            v-if="selectedRuntime.model_modes?.includes('instance_managed')"
            v-model="draft.model_source"
            :label="label('modelSource')"
            :help="label('modelSourceHint')"
            :disabled="saving"
            @update:model-value="changeSource"
          >
            <option value="platform_managed">{{ label('platformSource') }}</option>
            <option value="instance_managed">{{ label('subscriptionSource') }}</option>
          </BaseSelect>

          <BaseSelect
            v-if="draft.model_source !== 'instance_managed'"
            v-model="draft.default_model_ref"
            :label="label('defaultModel')"
            :help="label('defaultModelHint')"
            :disabled="saving || loadingModels || modelsError"
          >
            <option value="">{{ t('lensAdmin.assistantRuntime.defaultModel') }}</option>
            <option v-if="draft.default_model_ref && !models.some(({ uuid }) => uuid === draft.default_model_ref)" :value="draft.default_model_ref" disabled>
              {{ label('modelUnavailable') }}
            </option>
            <option v-for="model in models" :key="model.uuid" :value="model.uuid">
              {{ formatLLMConfigLabel(model) }}{{ model.is_default ? ` · ${label('tenantDefaultBadge')}` : '' }}
            </option>
          </BaseSelect>
          <BaseSelect
            v-else
            v-model="draft.subscription_model_id"
            :label="label('subscriptionModel')"
            :help="label('subscriptionModelHint')"
            :disabled="saving || !draft.subscription_models?.length"
          >
            <option value="">{{ label('subscriptionDefaultModel') }}</option>
            <option v-for="model in draft.subscription_models || []" :key="model.id" :value="model.id">
              {{ model.name }}
            </option>
          </BaseSelect>

          <div v-if="modelsError" class="flex flex-wrap items-center gap-2 text-sm" role="alert">
            {{ t('lensAdmin.assistantRuntime.modelsFailed') }}
            <BaseButton size="sm" variant="outline" @click="loadModels">{{ t('common.tryAgain') }}</BaseButton>
          </div>
          <div
            v-else-if="draft.model_source !== 'instance_managed' && !loadingModels && !models.length"
            class="runtime-model-empty"
            role="status"
          >
            <p>{{ label('noGatewayModelHint') }}</p>
            <div class="flex flex-wrap items-center gap-2">
              <router-link
                to="/management/llm/config" target="_blank" rel="noopener" class="runtime-inline-link"
              >
                {{ label('configureModels') }}
              </router-link>
              <BaseButton size="sm" variant="outline" @click="loadModels">
                {{ t('common.refresh') }}
              </BaseButton>
            </div>
          </div>
          <p
            v-if="draft.model_source === 'instance_managed' && draft.subscription_status && draft.subscription_status !== 'authorized'"
            class="runtime-warning"
            role="status"
          >
            {{ t(`lensAdmin.assistantRuntime.subscriptionStatus.${draft.subscription_status}`) }}
          </p>

          <div class="runtime-model-card">
            <div class="min-w-0">
              <p class="text-xs text-theme-muted">{{ label('modelInEffect') }}</p>
              <p class="mt-1 break-words text-sm font-medium text-theme">{{ draftModelSummary }}</p>
            </div>
            <router-link
              v-if="draft.model_source !== 'instance_managed'"
              to="/management/llm/config" target="_blank" rel="noopener" class="runtime-inline-link shrink-0"
            >
              {{ label('manageModels') }}
            </router-link>
          </div>

          <details class="group rounded-lg border border-line">
            <summary class="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-sm font-medium text-theme [&::-webkit-details-marker]:hidden">
              {{ t('lensAdmin.assistantRuntime.advancedSettings') }}
              <ChevronDown :size="16" aria-hidden="true" class="shrink-0 text-theme-muted group-open:rotate-180" />
            </summary>
            <div class="grid gap-4 border-t border-line-soft p-3">
              <BaseSelect
                v-model="draft.lensnode_uuid" :label="label('target')"
                :help="label(loadingTargets ? 'loadingTargets' : targets.length ? 'targetHint' : 'noTargets')"
                :disabled="saving || loadingTargets || targetError"
                @update:model-value="selectTarget"
              >
                <option value="">{{ label('automatic') }}</option>
                <option v-if="missingTarget" :value="draft.lensnode_uuid" disabled>
                  {{ draft.lensnode_name }} · {{ t('lensAdmin.assistantRuntime.unavailable') }}
                </option>
                <option v-for="node in targets" :key="node.uuid" :value="node.uuid">{{ node.name }}</option>
              </BaseSelect>
              <div v-if="targetError" class="flex flex-wrap items-center gap-2 text-sm" role="alert">
                {{ label('targetsFailed') }}
                <BaseButton size="sm" variant="outline" @click="loadTargets">{{ t('common.tryAgain') }}</BaseButton>
              </div>
              <label v-if="draft.uuid" class="flex cursor-pointer items-start gap-2 text-sm text-theme">
                <BaseCheckbox v-model="draft.enabled" :disabled="saving" />
                <span>
                  {{ label('enabled') }}
                  <span class="mt-1 block text-xs text-theme-muted">{{ label('enabledHint') }}</span>
                </span>
              </label>
            </div>
          </details>
        </template>
        <p v-if="saveError && saveError !== 'nameExists'" role="alert" class="text-sm text-danger-700">
          {{ label(saveError) }}
        </p>
      </form>
      <template #footer>
        <div class="flex flex-wrap justify-end gap-2">
          <BaseButton variant="outline" :disabled="saving" @click="close">{{ t('common.cancel') }}</BaseButton>
          <BaseButton type="submit" form="runtime-connection-form" :loading="saving" :disabled="!canSave">
            {{ draft?.uuid ? t('common.save') : label('create') }}
          </BaseButton>
        </div>
      </template>
    </BaseModal>
  </section>
</template>

<script setup>
import { Bot, BrainCircuit, Check, ChevronDown, ChevronRight, Plus, SquareTerminal } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { listRuntimeCatalog, listRuntimeConnectionModels, listRuntimeConnections, listRuntimeConnectionTargets, saveRuntimeConnection } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import RuntimePluginIcon from '@/components/ui/RuntimePluginIcon.vue'
import { useRuntimeLabels } from '@/composables/useRuntimeLabels'
import { useToast } from '@/composables/useToast'
import { readApiErrorDetail } from '@/utils/api'

import ListResultState from './components/ListResultState.vue'
import { formatLLMConfigLabel } from './adminHelpers'
import { runtimeConnectionFlowSummary, runtimeModelSummary } from './runtimeConnectionSummary'

const props = defineProps({ readonly: Boolean })
const { t } = useI18n()
const { showSuccess } = useToast()
const { runtimeLabel, runtimeDescription, connectionLabel } = useRuntimeLabels()
const label = (key, params = {}) => t(`lensAdmin.runtimeConnections.${key}`, params)
const runtimes = ref([])
const rows = ref([])
const models = ref([])
const runtimeFilter = ref('')
const targets = ref([])
const draft = ref(null)
const loading = ref(true)
const loadingTargets = ref(false)
const loadingModels = ref(false)
const saving = ref(false)
const loadError = ref(false)
const targetError = ref(false)
const modelsError = ref(false)
const saveError = ref('')
let targetRequest = 0

const selectedRuntime = computed(() => runtimes.value.find(({ runtime_id }) => runtime_id === draft.value?.runtime_id))
const filteredRows = computed(() => rows.value.filter((row) => !runtimeFilter.value || row.runtime_id === runtimeFilter.value))
const flow = computed(() => runtimeConnectionFlowSummary(rows.value, models.value))
const modelSummaries = computed(() => new Map(rows.value.map((row) => [row.uuid, runtimeModelSummary(row, models.value, t)])))
const tenantDefaultModel = computed(() => models.value.find((model) => model.is_default) || models.value[0])
const draftModelSummary = computed(() => {
  if (!draft.value) return ''
  if (draft.value.model_source === 'instance_managed') {
    const selected = (draft.value.subscription_models || []).find(({ id }) => id === draft.value.subscription_model_id)
    return selected?.name || label('subscriptionDefaultModel')
  }
  if (draft.value.default_model_ref) {
    const configured = models.value.find(({ uuid }) => uuid === draft.value.default_model_ref)
    return configured ? formatLLMConfigLabel(configured) : label('configuredModel')
  }
  return tenantDefaultModel.value
    ? label('tenantDefaultPreview', { model: formatLLMConfigLabel(tenantDefaultModel.value) })
    : label('noGatewayModel')
})
const missingTarget = computed(() => !loadingTargets.value && draft.value?.lensnode_uuid &&
  !targets.value.some(({ uuid }) => uuid === draft.value.lensnode_uuid))
const canSave = computed(() => !props.readonly && !saving.value && selectedRuntime.value && Boolean(draft.value?.name.trim()))

function modelSummary(row) {
  return modelSummaries.value.get(row.uuid) || runtimeModelSummary(row, models.value, t)
}

function assistantCreateRoute(row) {
  return { path: '/management/lens/assistants', query: { create: '1', connection: row.uuid } }
}

async function load() {
  loading.value = true
  loadError.value = false
  try {
    const [connections, catalog] = await Promise.all([listRuntimeConnections(), listRuntimeCatalog()])
    rows.value = [...connections].sort((a, b) => Number(b.built_in) - Number(a.built_in) || a.name.localeCompare(b.name))
    runtimes.value = catalog
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function loadTargets() {
  const request = ++targetRequest
  targets.value = []
  targetError.value = false
  const id = draft.value?.runtime_id
  loadingTargets.value = Boolean(id)
  if (!id) return
  try {
    const result = await listRuntimeConnectionTargets(id, draft.value?.model_source)
    if (request === targetRequest) {
      targets.value = result
      if (draft.value?.model_source === 'instance_managed') {
        const selected = result.find(({ uuid }) => uuid === draft.value.lensnode_uuid)
        draft.value.subscription_models = selected?.subscription_models || []
        if (selected?.subscription_status) draft.value.subscription_status = selected.subscription_status
      }
    }
  } catch {
    if (request === targetRequest) targetError.value = true
  } finally {
    if (request === targetRequest) loadingTargets.value = false
  }
}

async function loadModels() {
  loadingModels.value = true
  modelsError.value = false
  try {
    models.value = await listRuntimeConnectionModels()
  } catch {
    modelsError.value = true
  } finally {
    loadingModels.value = false
  }
}

function changeRuntime() {
  draft.value.lensnode_uuid = ''
  draft.value.model_source = 'platform_managed'
  draft.value.subscription_model_id = ''
  draft.value.subscription_models = []
  draft.value.subscription_status = ''
  saveError.value = ''
  loadTargets()
}

function changeSource() {
  draft.value.lensnode_uuid = ''
  draft.value.default_model_ref = ''
  draft.value.subscription_model_id = ''
  draft.value.subscription_models = []
  draft.value.subscription_status = ''
  saveError.value = ''
  loadTargets()
}

function selectTarget(uuid) {
  draft.value.lensnode_uuid = uuid
  const target = targets.value.find((item) => item.uuid === uuid)
  draft.value.subscription_models = target?.subscription_models || []
  draft.value.subscription_status = target?.subscription_status || ''
  if (
    draft.value.model_source === 'instance_managed' &&
    !draft.value.subscription_models.some(({ id }) => id === draft.value.subscription_model_id)
  ) {
    draft.value.subscription_model_id = ''
  }
}

function open(row) {
  if (props.readonly) return
  draft.value = row
    ? {
        ...row,
        model_source: row.model_source || 'platform_managed',
        lensnode_uuid: row.lensnode_uuid || '',
        default_model_ref: row.default_model_ref || '',
        subscription_model_id: row.subscription_model_id || '',
        subscription_models: row.subscription_models || [],
        subscription_status: row.subscription_status || ''
      }
    : {
        name: '', runtime_id: runtimeFilter.value, model_source: 'platform_managed', lensnode_uuid: '',
        default_model_ref: '', subscription_model_id: '', subscription_models: [], subscription_status: '',
        enabled: true
      }
  saveError.value = ''
  if (!loadingModels.value) loadModels()
  loadTargets()
}

function close() {
  if (!saving.value) {
    draft.value = null
    targetRequest++
  }
}

async function save() {
  if (!canSave.value) return
  const { uuid, name, runtime_id, model_source, enabled, lensnode_uuid, default_model_ref, subscription_model_id } = draft.value
  const original = rows.value.find((row) => row.uuid === uuid)
  saving.value = true
  saveError.value = ''
  try {
    const saved = await saveRuntimeConnection(uuid, {
      name: name.trim(),
      ...(!uuid && { runtime_id }),
      model_source,
      enabled,
      ...(model_source === 'instance_managed'
        ? { subscription_model_id: subscription_model_id || '', default_model_ref: null }
        : { default_model_ref: default_model_ref || null, subscription_model_id: '' }),
      ...((original?.lensnode_uuid || '') !== lensnode_uuid && { lensnode_uuid: lensnode_uuid || null })
    })
    if (runtimeFilter.value && runtimeFilter.value !== saved.runtime_id) runtimeFilter.value = saved.runtime_id
    draft.value = null
    showSuccess(label(uuid ? 'updated' : 'created'))
    await load()
  } catch (error) {
    const detail = readApiErrorDetail(error)
    saveError.value = {
      RUNTIME_CONNECTION_NAME_EXISTS: 'nameExists',
      RUNTIME_MODEL_UNAVAILABLE: 'modelUnavailable',
      RUNTIME_TARGET_UNAVAILABLE: 'targetUnavailable'
    }[detail] || 'saveFailed'
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  load()
  loadModels()
})
</script>

<style scoped>
.runtime-flow {
  @apply mb-4 grid gap-2 md:grid-cols-3;
}

.runtime-flow-step {
  @apply flex min-w-0 items-center gap-3 rounded-lg border border-line bg-surface-sunken px-3 py-2.5 text-left;
}

a.runtime-flow-step {
  @apply transition-colors hover:border-primary-300 hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500;
}

.runtime-flow-step[data-current] {
  @apply border-primary-300 bg-surface;
}

.runtime-flow-icon {
  @apply grid size-8 shrink-0 place-items-center rounded-md bg-surface text-theme-secondary;
}

.runtime-flow-title {
  @apply block text-sm font-medium text-theme;
}

.runtime-flow-copy {
  @apply mt-0.5 block text-xs leading-relaxed text-theme-muted;
}

.runtime-flow-copy[data-state='attention'] {
  @apply text-warning-700;
}

.runtime-flow-arrow {
  @apply hidden shrink-0 text-theme-subtle md:block;
}

.runtime-row {
  @apply grid items-center gap-3 px-4 py-3 sm:grid-cols-[minmax(0,1.6fr)_minmax(0,1.5fr)_minmax(11rem,auto)];
}

.runtime-icon {
  @apply grid size-9 shrink-0 place-items-center rounded-lg bg-surface-hover text-theme-secondary;
}

.runtime-tag {
  @apply rounded border border-line px-1.5 py-0.5 text-xs text-theme-muted;
}

.runtime-status {
  @apply inline-flex shrink-0 items-center gap-1.5 text-xs font-medium text-theme-muted;
}

.runtime-status::before {
  @apply size-1.5 rounded-full bg-current;
  content: '';
}

.runtime-status[data-enabled='true']::before {
  @apply text-success-600;
}

.runtime-action {
  @apply inline-flex h-11 min-w-11 items-center justify-center gap-1.5 rounded-lg border border-line px-2.5 text-xs font-medium text-ink-700 transition-colors hover:border-primary-300 hover:bg-primary-50 hover:text-primary-700 focus:outline-none focus:ring-2 focus:ring-primary-500/20 md:h-8 md:min-w-0;
}

.runtime-warning {
  @apply mt-1 text-xs leading-relaxed text-warning-700;
}

.runtime-model-card {
  @apply flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface-sunken px-3 py-2.5;
}

.runtime-model-empty {
  @apply grid gap-2 rounded-lg bg-warning-50 px-3 py-2.5 text-sm text-warning-700;
}

.runtime-inline-link {
  @apply text-xs font-medium text-brand-700 underline underline-offset-2 hover:text-brand-800;
}

.runtime-option {
  @apply flex cursor-pointer items-start gap-2.5 rounded-lg border border-line p-3 transition-colors hover:bg-surface-hover;
}

.runtime-option:has(:checked) {
  @apply border-primary-500 bg-surface-hover;
}

.runtime-option:has(:focus-visible) {
  @apply ring-2 ring-primary-500;
}
</style>
