<template>
  <form
    :id="formId"
    ref="form"
    class="assistant-runtime"
    tabindex="-1"
    @submit.prevent="save"
  >
    <section class="detail-panel">
      <div class="detail-panel-heading">
        <h2>{{ t('lensAdmin.assistantRuntime.executionMode') }}</h2>
      </div>
      <div class="assistant-runtime-grid">
        <AssistantRuntimeConnectionSelect
          :model-value="draft.runtime_connection_ref"
          :connection-name="assistant.runtime_connection_name || ''"
          :model-source="draft.runtime_model_mode"
          :model-override="Boolean(draft.agent_model_ref)"
          variant="unstyled"
          :connections="connections"
          :disabled="locked || loadingConnections || connectionsError"
          @update:model-value="selectConnection"
        />
      </div>
      <div
        v-if="connectionsError"
        class="assistant-runtime-message"
        role="alert"
      >
        <p>{{ t('lensAdmin.assistantRuntime.connectionsFailed') }}</p>
        <BaseButton variant="outline" @click="loadConnections">{{
          t('common.tryAgain')
        }}</BaseButton>
      </div>
    </section>

    <section class="detail-panel">
      <details class="assistant-runtime-other">
        <summary>
          {{ t('lensAdmin.assistantRuntime.advancedSettings') }}
        </summary>
        <div class="assistant-runtime-grid">
          <AssistantRuntimeModelSource
            v-model="draft.runtime_model_mode"
            v-model:subscription-model-id="draft.subscription_model_id"
            variant="unstyled"
            :connection-ref="draft.runtime_connection_ref"
            :connections="connections"
            :eligible="subscriptionEligible"
            :disabled="locked || loadingConnections"
          />
          <BaseSelect
            v-if="!personal"
            v-model="draft.agent_model_ref"
            variant="unstyled"
            :label="t('lensAdmin.assistantRuntime.model')"
            :disabled="locked || !models"
          >
            <option value="">{{ modelLabel(null) }}</option>
            <option
              v-if="missingModel"
              :value="baseline.agent_model_ref"
              disabled
            >
              {{ modelLabel(baseline.agent_model_ref) }}
            </option>
            <option
              v-for="model in models"
              :key="model.uuid"
              :value="model.uuid"
            >
              {{ formatLLMConfigLabel(model) }}
            </option>
            <template #option="{ option }">
              <span class="whitespace-normal break-words">{{
                option.label
              }}</span>
            </template>
          </BaseSelect>
          <BaseSelect
            v-if="!personal"
            v-model="draft.deep_thinking"
            variant="unstyled"
            :label="t('lensAdmin.assistantRuntime.thinking')"
            :disabled="locked"
          >
            <option value="standard">
              {{ t('lensAdmin.assistantRuntime.standard') }}
            </option>
            <option value="deep">
              {{ t('lensAdmin.assistantRuntime.deep') }}
            </option>
          </BaseSelect>
          <label v-for="field in personal ? [] : budgetFields" :key="field">
            <span>{{ t(`lensAdmin.assistantRuntime.${field}`) }}</span>
            <input
              v-model.number="draft[field]"
              :name="field"
              :aria-describedby="`${formId}-budget-hint`"
              :disabled="locked"
              required
              type="number"
              min="0"
              max="2147483647"
              step="1"
            />
          </label>
        </div>
        <div v-if="!personal && modelError" class="assistant-runtime-message" role="alert">
          <p>{{ t('lensAdmin.assistantRuntime.modelsFailed') }}</p>
          <BaseButton variant="outline" @click="loadModels">{{
            t('common.tryAgain')
          }}</BaseButton>
        </div>
        <p v-if="!personal" :id="`${formId}-budget-hint`" class="assistant-runtime-hint">
          {{ t('lensAdmin.executionBudgetHint') }}
        </p>
      </details>
    </section>

    <section class="detail-panel">
      <div class="detail-panel-heading">
        <h2>{{ t('lensAdmin.assistantRuntime.node') }}</h2>
      </div>
      <div class="assistant-runtime-node">
        <Server :size="16" aria-hidden="true" />
        <span>{{ personal ? t('lensAdmin.assistantRuntime.personalNode') : connectionNode || nodeName }}</span>
        <span
          v-if="!personal && !connectionNode && !connectionChanged && nodeState"
          class="assistant-runtime-node-state"
          :data-online="nodeState === 'online'"
        >
          {{ t(`lensAdmin.assistantRuntime.${nodeState}`) }}
        </span>
      </div>
    </section>

    <div
      v-if="error"
      ref="errorRegion"
      class="assistant-runtime-message"
      role="alert"
      tabindex="-1"
    >
      <p>{{ error }}</p>
      <BaseButton
        v-if="conflict"
        variant="outline"
        :loading="reloading"
        @click="reload"
      >
        {{ t('common.refresh') }}
      </BaseButton>
    </div>

    <details class="assistant-runtime-other">
      <summary>{{ t('lensAdmin.assistantRuntime.otherSettings') }}</summary>
      <dl class="detail-definition-grid">
        <div v-for="item in otherSettings" :key="item.label">
          <dt>{{ item.label }}</dt>
          <dd>{{ item.value }}</dd>
        </div>
      </dl>
    </details>
  </form>
</template>

<script setup>
import { Server } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { llmAdminApi } from '@/admin/api/llmAdmin'
import {
  getAssistant,
  listAssistantRuntimeConnections,
  updateAssistantRuntime
} from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { lensConfigurationErrorMessage } from '@/utils/lensConfigurationErrors'

import { formatLLMConfigLabel, normalizeList } from './adminHelpers'
import AssistantRuntimeConnectionSelect from './AssistantRuntimeConnectionSelect.vue'
import AssistantRuntimeModelSource from './AssistantRuntimeModelSource.vue'

const props = defineProps({
  assistant: { type: Object, required: true },
  formId: { type: String, required: true },
  active: { type: Boolean, default: false },
  editable: { type: Boolean, default: false },
  lensnodeName: { type: String, default: '' },
  nodeState: { type: String, default: '' },
  modelNames: { type: Object, default: () => ({}) },
  otherSettings: { type: Array, default: () => [] }
})
const emit = defineEmits(['updated'])
const { t } = useI18n()
const budgetFields = ['max_agent_turns', 'max_tokens']
const form = ref(null)
const baselineVersion = ref('')
const baseline = ref({})
const draft = ref({})
const models = ref(null)
const modelError = ref(false)
const loadingModels = ref(false)
const connections = ref([])
const loadingConnections = ref(false)
const connectionsError = ref(false)
const error = ref('')
const errorRegion = ref(null)
const conflict = ref(false)
const saving = ref(false)
const reloading = ref(false)
let disposed = false

const locked = computed(
  () => !props.editable || saving.value || reloading.value || conflict.value
)
const personal = computed(
  () => Boolean(draft.value.runtime_connection_ref) && draft.value.runtime_model_mode === 'instance_managed'
)
const selectedConnection = computed(() =>
  connections.value.find(({ ref }) => ref === draft.value.runtime_connection_ref)
)
const connectionNode = computed(() => selectedConnection.value?.lensnode_name)
const connectionChanged = computed(() => draft.value.runtime_connection_ref !== baseline.value.runtime_connection_ref)
const nodeName = computed(() =>
  (!connectionChanged.value && props.lensnodeName) || t('lensAdmin.runtimeConnections.automatic')
)
const subscriptionEligible = computed(() =>
  props.assistant.visibility === 'private' &&
  props.assistant.capability === 'general_chat' &&
  props.assistant.routing_mode === 'direct' &&
  props.assistant.is_owned_by_viewer &&
  !props.assistant.access_grants?.length
)
const missingModel = computed(
  () =>
    baseline.value.agent_model_ref &&
    !models.value?.some(
      (model) => model.uuid === baseline.value.agent_model_ref
    )
)
const changes = computed(() =>
  Object.fromEntries(
    Object.entries(draft.value).filter(
      ([key, value]) => value !== baseline.value[key]
    )
  )
)
const dirty = computed(() => Object.keys(changes.value).length > 0)
const canSave = computed(
  () => !locked.value && Boolean(baselineVersion.value) && dirty.value
)

function modelLabel(ref) {
  return ref
    ? props.modelNames[ref] || t('lensAdmin.assistantDetail.modelConfigured')
    : t(`lensAdmin.assistantRuntime.${selectedConnection.value?.default_model_ref ? 'defaultConnectionModel' : 'defaultModel'}`)
}

function reset(assistant) {
  baselineVersion.value = assistant.updated_at
  baseline.value = {
    agent_model_ref: assistant.agent_model_ref || '',
    deep_thinking: assistant.deep_thinking ? 'deep' : 'standard',
    runtime_connection_ref: assistant.runtime_connection_ref || '',
    runtime_model_mode: assistant.runtime_model_mode || 'platform_managed',
    subscription_model_id: assistant.subscription_model_id || '',
    ...Object.fromEntries(
      budgetFields.map((key) => [
        key,
        assistant.settings?.execution_budget?.[key] ?? 0
      ])
    )
  }
  draft.value = { ...baseline.value }
  error.value = ''
  conflict.value = false
}

async function loadModels() {
  if (models.value || loadingModels.value || !props.editable || personal.value) return
  loadingModels.value = true
  modelError.value = false
  try {
    models.value = normalizeList(
      await llmAdminApi.getLLMConfigAll({ scope: 'global' })
    ).filter(
      (model) =>
        model.scope === 'global' &&
        model.is_active &&
        model.model_type === 'llm'
    )
  } catch {
    modelError.value = true
  } finally {
    loadingModels.value = false
  }
}

async function loadConnections() {
  if (loadingConnections.value || !props.editable) return
  loadingConnections.value = true
  connectionsError.value = false
  try {
    connections.value = normalizeList(await listAssistantRuntimeConnections())
  } catch {
    connectionsError.value = true
  } finally {
    loadingConnections.value = false
  }
}

async function showSaveError(message) {
  error.value = message
  await nextTick()
  errorRegion.value?.focus()
}

async function save() {
  if (!canSave.value) return
  saving.value = true
  error.value = ''
  try {
    const assistant = await updateAssistantRuntime(props.assistant.uuid, {
      updated_at: baselineVersion.value,
      ...Object.fromEntries(Object.entries(changes.value).filter(([key]) =>
        personal.value
          ? ['runtime_model_mode', 'runtime_connection_ref', 'subscription_model_id'].includes(key)
          : key !== 'subscription_model_id'
      )),
      ...(!personal.value && 'agent_model_ref' in changes.value && {
        agent_model_ref: changes.value.agent_model_ref || null
      }),
      ...(!personal.value && 'deep_thinking' in changes.value && {
        deep_thinking: changes.value.deep_thinking === 'deep'
      })
    })
    if (disposed) return
    reset(assistant)
    emit('updated', assistant, true)
    await nextTick()
    form.value?.focus({ preventScroll: true })
  } catch (err) {
    if (disposed) return
    conflict.value = err.response?.status === 409
    await showSaveError(
      conflict.value
        ? t('lensAdmin.assistantRuntime.conflict')
        : lensConfigurationErrorMessage(
            err,
            t,
            t('lensAdmin.messages.saveFailed')
          )
    )
  } finally {
    saving.value = false
  }
}

async function reload() {
  if (!conflict.value || reloading.value) return
  reloading.value = true
  try {
    const assistant = await getAssistant(props.assistant.uuid)
    if (disposed) return
    reset(assistant)
    models.value = null
    loadModels()
    loadConnections()
    emit('updated', assistant, false)
    await nextTick()
    form.value?.focus({ preventScroll: true })
  } catch {
    if (!disposed)
      await showSaveError(t('lensAdmin.assistantRuntime.reloadFailed'))
  } finally {
    reloading.value = false
  }
}

watch(
  () => props.assistant.updated_at,
  () => {
    if (!dirty.value) reset(props.assistant)
  },
  { immediate: true }
)
function selectConnection(ref) {
  draft.value.runtime_connection_ref = ref
  const connection = connections.value.find((item) => item.ref === ref)
  if (draft.value.runtime_model_mode === 'instance_managed' &&
    (!connection?.allowed_model_modes?.includes('instance_managed') || connection.subscription_status !== 'authorized')) {
    draft.value.runtime_model_mode = 'platform_managed'
  }
}
watch(personal, (enabled) => {
  if (!enabled && props.active) loadModels()
})
watch(
  () => props.active && props.editable,
  (active) => {
    if (active) {
      loadModels()
      loadConnections()
    }
  },
  { immediate: true }
)
onBeforeUnmount(() => {
  disposed = true
})
defineExpose({ canSave, dirty, saving })
</script>

<style scoped>
.assistant-runtime {
  --sl-form-bg: var(--sl-bg-surface);
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.assistant-runtime-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.assistant-runtime-grid > label,
.assistant-runtime-grid :deep(label) {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}

.assistant-runtime-grid :deep(.space-y-1 > .relative) {
  margin-top: 6px;
}

.assistant-runtime-grid label > input,
.assistant-runtime-grid :deep([role='combobox']) {
  width: 100%;
  min-width: 0;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--sl-form-border);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-form-text);
  font: 400 13px/1 var(--admin-font-family);
}

.assistant-runtime-grid input {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
}

.assistant-runtime-grid input:focus-visible,
.assistant-runtime-grid :deep([role='combobox']:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 1px;
}

.assistant-runtime-node {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 34px;
  padding: 8px 0;
  color: var(--sl-text-secondary);
  font:
    400 12px/1.5 'JetBrains Mono',
    ui-monospace,
    monospace;
  overflow-wrap: anywhere;
}

.assistant-runtime-node svg {
  flex: none;
}

.assistant-runtime-node-state {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex: none;
  color: var(--sl-text-muted);
  font: 500 11.5px/1.4 var(--admin-font-family);
}

.assistant-runtime-node-state::before {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #db8742;
}

.assistant-runtime-node-state[data-online='true']::before {
  background: #3eaa83;
}

.assistant-runtime-message,
.assistant-runtime-hint,
.assistant-runtime-other {
  color: var(--sl-text-muted);
  font-size: 12px;
}

.assistant-runtime-message {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.assistant-runtime-other summary {
  width: fit-content;
  cursor: pointer;
}

.assistant-runtime-other[open] summary {
  margin-bottom: 10px;
}

@media (max-width: 820px) {
  .assistant-runtime-grid {
    grid-template-columns: 1fr;
  }

  .assistant-runtime-grid input,
  .assistant-runtime-grid :deep([role='combobox']),
  .assistant-runtime-message button,
  .assistant-runtime-other summary {
    min-height: 44px;
  }

  .assistant-runtime-other summary {
    line-height: 44px;
  }
}
</style>
