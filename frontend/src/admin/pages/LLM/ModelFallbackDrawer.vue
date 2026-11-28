<template>
  <BaseDrawer
    show
    :title="t('llm.config.openFallbackOrder')"
    :subtitle="modelName(current || model)"
    width="5xl"
    panel-class="llm-fallback-drawer !max-w-[860px]"
    @close="!saving && emit('close')"
  >
    <section v-if="loading || !current" class="fallback-group">
      <p v-if="loading" role="status">{{ t('llm.config.fallbackLoading') }}</p>
      <template v-else>
        <p role="alert">{{ error }}</p>
        <button type="button" class="fallback-button" @click="loadOrder">
          {{ t('common.tryAgain') }}
        </button>
      </template>
    </section>
    <div v-else class="fallback-content">
      <section class="fallback-group">
        <h3>{{ t('llm.config.fallbackPrimary') }}</h3>
        <div class="fallback-primary">
          <span class="fallback-primary-icon" aria-hidden="true">
            {{ providerLabel(current.provider).slice(0, 1) }}
          </span>
          <div>
            <strong>{{ modelName(current) }}</strong>
            <p>
              {{ providerLabel(current.provider) }} ·
              {{ t('llm.config.fallbackPrimaryHint') }}
            </p>
          </div>
        </div>
      </section>

      <section class="fallback-group">
        <h3>
          {{
            t('llm.config.fallbackCount', {
              count: draft.length,
              max: MAX_FALLBACK_MODELS
            })
          }}
        </h3>
        <p class="fallback-hint">{{ t('llm.config.fallbackOrderHint') }}</p>
        <ol v-if="draft.length" class="fallback-list">
          <li v-for="(id, index) in draft" :key="index" class="fallback-row">
            <span class="fallback-number" aria-hidden="true">{{
              index + 1
            }}</span>
            <div class="fallback-model">
              <strong>{{ nameFor(id) }}</strong>
              <p v-if="!eligibleIds.has(id)">
                {{ t('llm.config.fallbackUnavailable') }}
              </p>
            </div>
            <div
              v-if="!readOnly"
              :ref="(el) => (rowControls[index] = el)"
              class="fallback-row-actions"
            >
              <button
                type="button"
                :aria-label="
                  t('llm.config.fallbackMoveUp', { model: nameFor(id) })
                "
                :disabled="saving || index === 0"
                @click="move(index, -1, 0)"
              >
                <ArrowUp :size="14" aria-hidden="true" />
              </button>
              <button
                type="button"
                :aria-label="
                  t('llm.config.fallbackMoveDown', { model: nameFor(id) })
                "
                :disabled="saving || index === draft.length - 1"
                @click="move(index, 1, 1)"
              >
                <ArrowDown :size="14" aria-hidden="true" />
              </button>
              <button
                type="button"
                :aria-label="
                  t('llm.config.fallbackRemove', { model: nameFor(id) })
                "
                :disabled="saving"
                @click="remove(index)"
              >
                <X :size="14" aria-hidden="true" />
              </button>
            </div>
          </li>
        </ol>
        <p v-else class="fallback-empty">{{ t('llm.config.fallbackEmpty') }}</p>
        <div v-if="!readOnly" class="fallback-add">
          <BaseSelect
            id="model-fallback-picker"
            ref="picker"
            v-model="chosen"
            class="fallback-picker"
            :aria-label="t('llm.config.fallbackSelect')"
            :disabled="saving || atLimit || !unselected.length"
            mobile-touch
          >
            <option value="">{{ t('llm.config.fallbackSelect') }}</option>
            <option
              v-for="candidate in unselected"
              :key="candidate.uuid"
              :value="candidate.uuid"
            >
              {{ providerLabel(candidate.provider) }} ·
              {{ modelName(candidate) }}
            </option>
            <template #option="{ option }">
              <span class="break-all">{{ option.label }}</span>
            </template>
          </BaseSelect>
          <button
            type="button"
            class="fallback-button"
            :disabled="saving || atLimit || !chosen"
            @click="add"
          >
            {{ t('common.add') }}
          </button>
        </div>
        <p v-if="!readOnly" class="fallback-hint">
          {{ t('llm.config.fallbackModelsHint') }}
        </p>
      </section>

      <section
        class="fallback-group"
        aria-labelledby="fallback-conditions-label"
      >
        <h3 id="fallback-conditions-label">
          {{ t('llm.config.fallbackConditions') }}
        </h3>
        <div class="fallback-condition-grid">
          <label
            v-for="condition in CONDITIONS"
            :key="condition"
            class="fallback-condition"
          >
            <input
              type="checkbox"
              :value="condition"
              :checked="activeConditions.includes(condition)"
              :disabled="readOnly || saving"
              @change="setCondition(condition, $event.target.checked)"
            />
            <span class="fallback-check" aria-hidden="true"
              ><Check :size="11"
            /></span>
            {{ t(`llm.config.fallbackCondition.${condition}`) }}
          </label>
        </div>
        <p class="fallback-hint">
          {{ t('llm.config.fallbackConditionsHint') }}
        </p>
        <p v-if="conditions === null" class="fallback-hint">
          {{ t('llm.config.fallbackSystemConditions') }}
        </p>
        <button
          v-else-if="!readOnly"
          type="button"
          class="fallback-button fallback-reset"
          :disabled="saving"
          @click="resetConditions"
        >
          {{ t('llm.config.fallbackResetConditions') }}
        </button>
      </section>

      <section class="fallback-group" aria-labelledby="fallback-runtime-label">
        <h3 id="fallback-runtime-label">
          {{ t('llm.config.fallbackRuntime') }}
        </h3>
        <div class="fallback-runtime-grid">
          <div class="fallback-runtime-field">
            <label for="fallback-timeout">{{
              t('llm.config.fallbackTimeout')
            }}</label>
            <input
              id="fallback-timeout"
              ref="timeoutInput"
              v-model="runtimeDraft.request_timeout_seconds"
              type="number"
              min="1"
              step="1"
              :max="Number.MAX_SAFE_INTEGER"
              :placeholder="String(DEFAULT_LLM_REQUEST_TIMEOUT_SECONDS)"
              :disabled="readOnly || saving"
              :aria-invalid="timeoutInvalid || undefined"
              :aria-describedby="
                timeoutInvalid
                  ? 'fallback-timeout-error'
                  : 'fallback-timeout-hint'
              "
              @input="timeoutBadInput = $event.target.validity.badInput"
            />
            <p id="fallback-timeout-hint" class="fallback-hint">
              {{
                t('llm.config.fallbackTimeoutHint', {
                  seconds: DEFAULT_LLM_REQUEST_TIMEOUT_SECONDS
                })
              }}
            </p>
            <p
              v-if="timeoutInvalid"
              id="fallback-timeout-error"
              class="fallback-runtime-error"
              role="alert"
            >
              {{ t('llm.config.fallbackTimeoutInvalid') }}
            </p>
          </div>
          <div class="fallback-runtime-field">
            <label for="fallback-retries">{{
              t('llm.config.fallbackRetries')
            }}</label>
            <BaseSelect
              id="fallback-retries"
              v-model="runtimeDraft.num_retries"
              class="fallback-runtime-select"
              variant="unstyled"
              mobile-touch
              :disabled="readOnly || saving"
            >
              <option value="">
                {{
                  defaultRetries == null
                    ? t('llm.config.fallbackRuntimeDefault')
                    : t('llm.config.fallbackRetriesDefault', {
                        count: defaultRetries
                      })
                }}
              </option>
              <option v-for="count in 11" :key="count - 1" :value="count - 1">
                {{
                  count === 1
                    ? t('llm.config.fallbackNoRetry')
                    : t('llm.config.fallbackRetryCount', { count: count - 1 })
                }}
              </option>
            </BaseSelect>
          </div>
          <div class="fallback-runtime-field">
            <label for="fallback-cooldown">{{
              t('llm.config.fallbackCooldown')
            }}</label>
            <input
              id="fallback-cooldown"
              ref="cooldownInput"
              v-model="recoveryDraft.fallback_cooldown_seconds"
              type="number"
              min="0"
              max="3600"
              step="1"
              :disabled="readOnly || saving"
              :aria-invalid="cooldownInvalid || undefined"
              :aria-describedby="
                cooldownInvalid
                  ? 'fallback-cooldown-error'
                  : 'fallback-cooldown-hint'
              "
              @input="cooldownBadInput = $event.target.validity.badInput"
            />
            <p id="fallback-cooldown-hint" class="fallback-hint">
              {{ t('llm.config.fallbackCooldownHint') }}
            </p>
            <p
              v-if="cooldownInvalid"
              id="fallback-cooldown-error"
              class="fallback-runtime-error"
              role="alert"
            >
              {{ t('llm.config.fallbackCooldownInvalid') }}
            </p>
          </div>
        </div>
        <div class="fallback-recovery-row">
          <div>
            <h4 id="fallback-auto-label">
              {{ t('llm.config.fallbackAutoRecover') }}
            </h4>
            <p id="fallback-auto-hint" class="fallback-hint">
              {{ t('llm.config.fallbackAutoRecoverHint') }}
            </p>
          </div>
          <button
            ref="autoSwitch"
            class="fallback-recovery-switch"
            type="button"
            role="switch"
            aria-labelledby="fallback-auto-label"
            aria-describedby="fallback-auto-hint"
            :aria-checked="Boolean(recoveryDraft.fallback_auto_recover)"
            :disabled="
              readOnly ||
              saving ||
              Number(recoveryDraft.fallback_cooldown_seconds) === 0
            "
            @click="
              recoveryDraft.fallback_auto_recover =
                !recoveryDraft.fallback_auto_recover
            "
          >
            <span aria-hidden="true" />
          </button>
        </div>
        <div
          v-if="current.fallback_circuit_open"
          class="fallback-recovery-state"
        >
          <p class="fallback-hint" role="status">
            {{ t('llm.config.fallbackCircuitOpen') }}
          </p>
          <button
            v-if="!readOnly"
            type="button"
            class="fallback-button fallback-circuit-reset"
            :disabled="saving"
            @click="resetCircuit"
          >
            {{ t('llm.config.fallbackCircuitReset') }}
          </button>
        </div>
        <p class="fallback-hint fallback-runtime-note">
          {{ t('llm.config.fallbackRuntimeHint') }}
        </p>
      </section>

      <section class="fallback-group">
        <h3>{{ t('llm.config.fallbackPreview') }}</h3>
        <p class="fallback-hint">{{ t('llm.config.fallbackPreviewHint') }}</p>
        <div class="fallback-add">
          <BaseSelect
            id="model-fallback-preview"
            v-model="previewCondition"
            class="fallback-picker"
            :aria-label="t('llm.config.fallbackPreviewCondition')"
            mobile-touch
            @update:model-value="preview = false"
          >
            <option
              v-for="condition in CONDITIONS"
              :key="condition"
              :value="condition"
            >
              {{ t(`llm.config.fallbackCondition.${condition}`) }}
            </option>
          </BaseSelect>
          <button
            ref="previewButton"
            type="button"
            class="fallback-button"
            :aria-expanded="preview"
            @click="preview = !preview"
          >
            {{ t('llm.config.fallbackPreview') }}
          </button>
        </div>
        <p v-if="preview" class="fallback-preview" role="status">
          {{
            !activeConditions.includes(previewCondition)
              ? t('llm.config.fallbackPreviewDisabled')
              : !draft.length
                ? t('llm.config.fallbackEmpty')
                : [modelName(current), ...draft.map(nameFor)].join(' → ')
          }}
        </p>
      </section>
    </div>
    <template #footer>
      <p v-if="current && error" class="fallback-error" role="alert">
        {{ error }}
      </p>
      <div class="fallback-footer">
        <button
          v-if="!readOnly"
          type="button"
          class="fallback-button fallback-clear"
          :disabled="saving || loading || !draft.length"
          @click="clear"
        >
          {{ t('llm.config.fallbackClear') }}
        </button>
        <button
          v-if="conflicted"
          type="button"
          class="fallback-button"
          :disabled="loading"
          @click="loadOrder"
        >
          {{ t('llm.config.fallbackReload') }}
        </button>
        <button
          type="button"
          class="fallback-button fallback-cancel"
          :disabled="saving"
          @click="emit('close')"
        >
          {{ t(readOnly ? 'common.close' : 'common.cancel') }}
        </button>
        <button
          v-if="!readOnly"
          type="button"
          class="fallback-button fallback-save"
          :disabled="!canSave"
          @click="save"
        >
          {{ t(saving ? 'common.saving' : 'common.save') }}
        </button>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { ArrowDown, ArrowUp, Check, X } from '@lucide/vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { llmAdminApi } from '@/admin/api'
import { DEFAULT_LLM_REQUEST_TIMEOUT_SECONDS } from '@/admin/api/llmTimeout'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { extractErrorMessage } from '@/utils/api'
import {
  MAX_FALLBACK_MODELS,
  eligibleFallbacks,
  moveFallback,
  readFallbackOrder
} from './modelFallbackOrder'

const props = defineProps({
  model: { type: Object, required: true },
  models: { type: Array, required: true },
  providerLabel: { type: Function, required: true },
  catalogHasVision: { type: Function, required: true },
  defaultRetries: { type: Number, default: null },
  readOnly: Boolean
})
const emit = defineEmits(['close', 'saved'])
const { t } = useI18n()
const current = ref(null)
const initial = ref([])
const draft = ref([])
const CONDITIONS = [
  'timeout',
  'rate_limited',
  'server_error',
  'connection_error',
  'quota_exhausted',
  'empty_response'
]
const initialConditions = ref(null)
const conditions = ref(null)
const activeConditions = computed(() => conditions.value ?? CONDITIONS)
const previewCondition = ref(CONDITIONS[0])
const RUNTIME_FIELDS = ['request_timeout_seconds', 'num_retries']
const initialRuntime = ref({})
const runtimeDraft = ref({})
const RECOVERY_FIELDS = ['fallback_cooldown_seconds', 'fallback_auto_recover']
const initialRecovery = ref({})
const recoveryDraft = ref({})
const timeoutInput = ref(null)
const timeoutBadInput = ref(false)
const cooldownInput = ref(null)
const cooldownBadInput = ref(false)
const autoSwitch = ref(null)
const chosen = ref('')
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const conflicted = ref(false)
const preview = ref(false)
const picker = ref(null)
const previewButton = ref(null)
const rowControls = []

const eligible = computed(() =>
  current.value
    ? eligibleFallbacks(current.value, props.models, props.catalogHasVision)
    : []
)
const eligibleIds = computed(
  () => new Set(eligible.value.map((item) => item.uuid))
)
const unselected = computed(() =>
  eligible.value.filter((item) => !draft.value.includes(item.uuid))
)
const atLimit = computed(() => draft.value.length >= MAX_FALLBACK_MODELS)
const orderChanged = computed(
  () =>
    draft.value.length !== initial.value.length ||
    draft.value.some((id, index) => id !== initial.value[index])
)
const conditionsChanged = computed(() =>
  conditions.value === null || initialConditions.value === null
    ? conditions.value !== initialConditions.value
    : conditions.value.length !== initialConditions.value.length ||
      conditions.value.some((value) => !initialConditions.value.includes(value))
)
const canSave = computed(
  () =>
    current.value &&
    !props.readOnly &&
    !saving.value &&
    !loading.value &&
    !conflicted.value &&
    !timeoutInvalid.value &&
    !cooldownInvalid.value &&
    (!orderChanged.value ||
      (draft.value.length <= MAX_FALLBACK_MODELS &&
        new Set(draft.value).size === draft.value.length &&
        draft.value.every((id) => eligibleIds.value.has(id)))) &&
    (orderChanged.value ||
      conditionsChanged.value ||
      Object.keys(runtimeChanges.value).length ||
      Object.keys(recoveryChanges.value).length)
)

const timeoutInvalid = computed(() => {
  const value = runtimeDraft.value.request_timeout_seconds
  return (
    timeoutBadInput.value ||
    (value !== '' &&
      (!Number.isSafeInteger(Number(value)) || Number(value) < 1))
  )
})
const runtimeChanges = computed(() =>
  Object.fromEntries(
    RUNTIME_FIELDS.filter(
      (key) =>
        String(runtimeDraft.value[key] ?? '') !==
        String(initialRuntime.value[key] ?? '')
    ).map((key) => [
      key,
      runtimeDraft.value[key] === '' ? null : Number(runtimeDraft.value[key])
    ])
  )
)
const cooldownInvalid = computed(() => {
  const seconds = Number(recoveryDraft.value.fallback_cooldown_seconds ?? 0)
  return (
    cooldownBadInput.value ||
    !Number.isInteger(seconds) ||
    seconds < 0 ||
    seconds > 3600
  )
})
const recoveryChanges = computed(() => {
  const values = {
    fallback_cooldown_seconds: Number(
      recoveryDraft.value.fallback_cooldown_seconds
    ),
    fallback_auto_recover: recoveryDraft.value.fallback_auto_recover
  }
  return Object.fromEntries(
    RECOVERY_FIELDS.filter(
      (key) =>
        values[key] !==
        (initialRecovery.value[key] ??
          (key === 'fallback_auto_recover' ? true : 0))
    ).map((key) => [key, values[key]])
  )
})

function modelName(row) {
  return row.config?.model || row.uuid
}

function nameFor(id) {
  const row = props.models.find((candidate) => candidate.uuid === id)
  return row ? modelName(row) : t('llm.config.fallbackUnknownModel')
}

async function loadOrder(event) {
  if (loading.value || saving.value) return
  loading.value = true
  error.value = ''
  try {
    const row = await llmAdminApi.getLLMConfigDetail(props.model.uuid)
    const refs = readFallbackOrder(row)
    current.value = row
    initial.value = refs
    draft.value = [...refs]
    initialConditions.value = row.config?.fallback_conditions ?? null
    conditions.value = initialConditions.value
    initialRuntime.value = Object.fromEntries(
      RUNTIME_FIELDS.map((key) => [key, row.config?.[key] ?? null])
    )
    runtimeDraft.value = Object.fromEntries(
      RUNTIME_FIELDS.map((key) => [key, initialRuntime.value[key] ?? ''])
    )
    timeoutBadInput.value = false
    initialRecovery.value = Object.fromEntries(
      RECOVERY_FIELDS.map((key) => [key, row.config?.[key] ?? null])
    )
    recoveryDraft.value = {
      fallback_cooldown_seconds:
        initialRecovery.value.fallback_cooldown_seconds ?? 0,
      fallback_auto_recover: initialRecovery.value.fallback_auto_recover ?? true
    }
    cooldownBadInput.value = false
    chosen.value = ''
    conflicted.value = false
    preview.value = false
  } catch (err) {
    error.value = extractErrorMessage(err, t('llm.config.loadError'))
  } finally {
    loading.value = false
  }
  if (event && current.value && !error.value) focusPicker()
}

async function focusPicker() {
  await nextTick()
  const selectButton = picker.value?.$el.querySelector('button')
  const control =
    selectButton && !selectButton.disabled ? selectButton : previewButton.value
  control?.focus()
}

function add() {
  if (
    saving.value ||
    atLimit.value ||
    !unselected.value.some((row) => row.uuid === chosen.value)
  )
    return
  draft.value = [...draft.value, chosen.value]
  chosen.value = ''
  focusPicker()
}

async function move(index, direction, control) {
  draft.value = moveFallback(draft.value, index, direction)
  await nextTick()
  const buttons = Array.from(
    rowControls[index + direction]?.querySelectorAll('button') || []
  )
  const target = buttons[control]?.disabled
    ? buttons.find((button) => !button.disabled)
    : buttons[control]
  target?.focus()
}

async function remove(index) {
  draft.value = draft.value.filter((_, slot) => slot !== index)
  if (!draft.value.length) {
    focusPicker()
    return
  }
  await nextTick()
  rowControls[Math.min(index, draft.value.length - 1)]
    ?.querySelector('button:last-child')
    ?.focus()
}

function clear() {
  draft.value = []
  chosen.value = ''
  focusPicker()
}

function setCondition(condition, checked) {
  const active = new Set(activeConditions.value)
  if (checked) active.add(condition)
  else active.delete(condition)
  conditions.value = CONDITIONS.filter((value) => active.has(value))
}

async function resetConditions(event) {
  const group = event.currentTarget.closest('section')
  conditions.value = null
  await nextTick()
  group?.querySelector('input')?.focus()
}

async function save() {
  if (
    !canSave.value ||
    !timeoutInput.value?.reportValidity() ||
    !cooldownInput.value?.reportValidity()
  )
    return
  saving.value = true
  error.value = ''
  try {
    const row = await llmAdminApi.putLLMConfigDetail(current.value.uuid, {
      expected_fallback_model_uuids: initial.value,
      expected_fallback_conditions: initialConditions.value,
      expected_fallback_runtime: initialRuntime.value,
      expected_fallback_recovery: initialRecovery.value,
      config: {
        ...(orderChanged.value && { fallback_model_uuids: draft.value }),
        ...(conditionsChanged.value && {
          fallback_conditions: conditions.value
        }),
        ...runtimeChanges.value,
        ...recoveryChanges.value
      }
    })
    emit('saved', row)
  } catch (err) {
    conflicted.value = err?.response?.status === 409
    error.value = conflicted.value
      ? t('llm.config.fallbackConflict')
      : extractErrorMessage(err, t('llm.config.saveError'))
  } finally {
    saving.value = false
  }
}

async function resetCircuit() {
  if (!current.value?.fallback_circuit_open || saving.value || props.readOnly)
    return
  saving.value = true
  error.value = ''
  try {
    await llmAdminApi.resetFallbackCircuit(current.value.uuid)
    current.value = { ...current.value, fallback_circuit_open: false }
  } catch (err) {
    error.value = extractErrorMessage(
      err,
      t('llm.config.fallbackCircuitResetError')
    )
  } finally {
    saving.value = false
  }
  if (!error.value) {
    await nextTick()
    if (autoSwitch.value?.disabled) cooldownInput.value?.focus()
    else autoSwitch.value?.focus()
  }
}

onMounted(loadOrder)
</script>

<style scoped>
:global(.llm-fallback-drawer [data-drawer-header]) {
  padding: 14px 18px;
}
:global(.llm-fallback-drawer [data-drawer-header] h2) {
  font-size: 16px;
  line-height: 1.3;
}
:global(.llm-fallback-drawer [data-drawer-header] p) {
  font:
    11px/1.4 ui-monospace,
    monospace;
}
:global(.llm-fallback-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.llm-fallback-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
.fallback-content,
.fallback-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.fallback-content {
  gap: 16px;
}
.fallback-group h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-muted);
  font:
    600 10px/1 ui-monospace,
    monospace;
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.fallback-group h3::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.fallback-hint,
.fallback-primary p,
.fallback-model p {
  color: var(--sl-text-secondary);
  font-size: 11.5px;
}
.fallback-condition-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
}
.fallback-runtime-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.fallback-runtime-field {
  display: grid;
  align-content: start;
  gap: 6px;
  min-width: 0;
}
.fallback-runtime-field label {
  color: var(--sl-text-primary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.fallback-runtime-field input,
.fallback-runtime-select :deep(button) {
  width: 100%;
  min-height: 34px;
  padding-inline: 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 13px;
}
.fallback-runtime-field input {
  font-family: ui-monospace, monospace;
}
.fallback-runtime-field input::placeholder {
  color: var(--sl-text-muted);
}
.fallback-runtime-select :deep(button) {
  padding-inline-end: 30px;
}
.fallback-runtime-error {
  color: var(--sl-text-primary);
  font-size: 12px;
}
.fallback-runtime-note {
  margin-block-start: 8px;
}
.fallback-recovery-row,
.fallback-recovery-state {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.fallback-recovery-row {
  min-height: 65px;
  padding-block: 12px;
  border-bottom: 1px solid var(--sl-border-default);
}
.fallback-recovery-row h4 {
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}
.fallback-recovery-switch {
  display: grid;
  width: 34px;
  min-height: 24px;
  flex: none;
  place-items: center;
}
.fallback-recovery-switch span {
  position: relative;
  display: block;
  width: 34px;
  height: 20px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 10px;
  background: var(--sl-bg-hover);
}
.fallback-recovery-switch span::after {
  position: absolute;
  inset-block-start: 2px;
  inset-inline-start: 2px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--sl-text-muted);
  content: '';
}
.fallback-recovery-switch[aria-checked='true'] span {
  border-color: var(--sl-accent);
  background: var(--sl-accent);
}
.fallback-recovery-switch[aria-checked='true'] span::after {
  inset-inline-start: 16px;
  background: var(--sl-on-accent);
}
.fallback-recovery-state {
  flex-wrap: wrap;
}
.fallback-condition {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  padding-block: 3px;
  color: var(--sl-text-primary);
  font-size: 13px;
  line-height: 18.5px;
  cursor: pointer;
}
.fallback-condition:has(input:disabled) {
  cursor: default;
}
.fallback-condition input {
  position: absolute;
  opacity: 0;
}
.fallback-check {
  display: grid;
  width: 18px;
  height: 18px;
  flex: none;
  place-items: center;
  border: 1.5px solid var(--sl-border-strong);
  border-radius: 5px;
  background: var(--sl-bg-surface);
  color: transparent;
}
input:checked + .fallback-check {
  border-color: var(--sl-accent);
  background: var(--sl-accent);
  color: var(--sl-on-accent);
}
input:focus-visible + .fallback-check {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.fallback-primary,
.fallback-row,
.fallback-add,
.fallback-footer,
.fallback-row-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.fallback-primary {
  gap: 10px;
  padding-block: 8px;
}
.fallback-primary-icon,
.fallback-number {
  display: grid;
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  place-items: center;
  border-radius: 8px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
}
.fallback-number {
  width: 22px;
  height: 22px;
  font:
    600 11px/1 ui-monospace,
    monospace;
}
.fallback-primary strong,
.fallback-model strong {
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
}
.fallback-list {
  display: grid;
  gap: 6px;
}
.fallback-row,
.fallback-empty {
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 10px;
}
.fallback-empty {
  border-style: dashed;
  border-color: var(--sl-border-strong);
}
.fallback-empty,
.fallback-preview {
  padding: 12px 14px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
  font-size: 12.5px;
}
.fallback-model,
.fallback-picker {
  flex: 1;
  min-width: 0;
}
.fallback-row-actions {
  flex: none;
  gap: 4px;
}
.fallback-row-actions button,
.fallback-button,
.fallback-picker :deep(button) {
  min-height: 34px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 12.5px;
}
.fallback-button {
  align-self: flex-start;
}
.fallback-picker :deep(button) {
  padding-inline-end: 32px;
}
.fallback-row-actions button {
  display: grid;
  width: 28px;
  min-height: 28px;
  padding: 0;
  place-items: center;
  border-radius: 6px;
  border-color: transparent;
  background: transparent;
}
.fallback-button:hover:not(:disabled),
.fallback-row-actions button:hover:not(:disabled) {
  background: var(--sl-bg-hover);
}
.fallback-content :is(button, input, select):focus-visible,
.fallback-footer button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 1px;
}
.fallback-content :disabled,
.fallback-footer :disabled {
  cursor: default;
  opacity: 0.48;
}
.fallback-cancel {
  margin-inline-start: auto;
}
.fallback-clear {
  border-color: transparent;
}
.fallback-save,
.fallback-save:hover:not(:disabled) {
  border-color: var(--sl-accent);
  background: var(--sl-accent);
  color: var(--sl-on-accent);
}
.fallback-error {
  margin-bottom: 8px;
  color: var(--sl-text-primary);
  font-size: 13px;
}
.fallback-footer {
  flex-wrap: wrap;
}
@media (max-width: 820px) {
  :global(.llm-fallback-drawer [data-drawer-header]),
  :global(.llm-fallback-drawer [data-drawer-footer]) {
    padding: 10px 12px;
  }
  :global(.llm-fallback-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.llm-fallback-drawer [data-drawer-header] > button),
  .fallback-button,
  .fallback-picker :deep(button),
  .fallback-row-actions button {
    min-width: 44px;
    min-height: 44px;
  }
  .fallback-row {
    padding-block: 0;
  }
  .fallback-condition {
    min-height: 44px;
  }
  .fallback-runtime-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .fallback-runtime-field input,
  .fallback-runtime-select :deep(button) {
    min-height: 44px;
  }
  .fallback-recovery-switch {
    width: 44px;
    min-height: 44px;
  }
  .fallback-check {
    border-radius: 4px;
  }
  .fallback-footer > button {
    flex: 1 1 0;
    margin-inline-start: 0;
    border-color: var(--sl-border-default);
  }
}
@media (max-width: 520px) {
  .fallback-recovery-row {
    padding-block: 15px;
  }
  .fallback-condition-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
