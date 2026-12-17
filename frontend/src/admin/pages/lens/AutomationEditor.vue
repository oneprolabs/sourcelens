<template>
  <BaseDrawer
    show
    :close-on-backdrop="false"
    :title="t(task ? 'automation.edit' : 'automation.create')"
    :subtitle="
      task
        ? t('automation.description')
        : t('automation.stepProgress', {
            current: step + 1,
            total: steps.length
          })
    "
    width="5xl"
    panel-class="admin-record-drawer"
    @close="cancel"
  >
    <form id="automation-editor" class="space-y-6" @submit.prevent="advance">
      <ol
        v-if="!task"
        class="grid grid-cols-4 gap-2 border-b border-line pb-4"
        :aria-label="
          t('automation.stepProgress', {
            current: step + 1,
            total: steps.length
          })
        "
      >
        <li
          v-for="(key, index) in steps"
          :key="key"
          :aria-current="index === step ? 'step' : undefined"
          class="automation-create-step"
        >
          <span class="automation-step-number" aria-hidden="true">{{
            step > index ? '✓' : index + 1
          }}</span>
          <span>{{ t(`automation.steps.${key}`) }}</span>
        </li>
      </ol>
      <fieldset v-if="task || step === 0" class="space-y-4">
        <legend :class="task ? 'automation-legend' : 'sr-only'">
          {{ t('automation.steps.basic') }}
        </legend>
        <label class="automation-field">
          {{ t('automation.name') }}
          <input
            v-model.trim="form.name"
            name="name"
            :placeholder="t('automation.nameExample')"
            required
            maxlength="160"
            class="automation-control"
          />
        </label>
        <div class="automation-field">
          <BaseSelect
            :label="t('automation.assistant')"
            v-model="form.assistant_uuid"
            name="assistant_uuid"
            required
            :disabled="loading"
          >
            <option disabled value="">
              {{ t('automation.selectAssistant') }}
            </option>
            <option
              v-for="item in catalog.assistants"
              :key="item.uuid"
              :value="item.uuid"
            >
              {{ item.name }}
            </option>
            <option
              v-if="missingAssistant"
              disabled
              :value="task.assistant.uuid"
            >
              {{ task.assistant.name }} · {{ t('automation.unavailable') }}
            </option>
          </BaseSelect>
        </div>
        <p
          v-if="!loading && !catalog.assistants.length"
          class="text-sm text-theme-muted"
        >
          {{ t('automation.noAssistants') }}
        </p>
      </fieldset>

      <fieldset v-if="task || step === 1" class="space-y-4">
        <legend class="automation-legend">
          {{ t('automation.steps.instruction') }}
        </legend>
        <label class="automation-field">
          {{ t('automation.instruction') }}
          <textarea
            ref="instructionInput"
            v-model.trim="form.instruction"
            name="instruction"
            required
            maxlength="20000"
            rows="6"
            class="automation-control"
          />
        </label>
        <BaseButton
          v-if="
            originalInstruction !== null &&
            form.instruction !== originalInstruction
          "
          size="sm"
          variant="ghost"
          :disabled="saving"
          @click="restoreOriginal"
        >
          <Undo2 :size="14" aria-hidden="true" />
          {{ t('automation.restoreOriginal') }}
        </BaseButton>
        <label class="automation-field">
          {{ t('automation.optimizationFocus') }}
          <input
            v-model.trim="optimizationFocus"
            type="text"
            maxlength="500"
            :placeholder="t('automation.optimizationFocusPlaceholder')"
            class="automation-control"
          />
        </label>
        <div class="flex flex-wrap items-center gap-2">
          <BaseButton
            variant="secondary"
            size="sm"
            :disabled="!canOptimize || optimizing"
            @click="optimizeInstruction"
          >
            {{ t('automation.optimize') }}
          </BaseButton>
          <span class="text-xs text-theme-muted">
            {{ t('automation.optimizeHint') }}
          </span>
        </div>
        <div role="status" class="empty:sr-only">
          <div
            v-if="optimizing"
            class="flex items-center gap-2 rounded-lg border border-line bg-line-soft p-3 text-sm text-theme"
          >
            <LoaderCircle
              class="shrink-0 text-primary-600 motion-safe:animate-spin"
              :size="16"
              aria-hidden="true"
            />
            {{ t('automation.optimizing') }}
          </div>
        </div>
        <p
          v-if="optimizationError"
          role="alert"
          class="text-sm text-danger-600"
        >
          {{ optimizationError }}
        </p>
        <div v-if="suggestion" class="automation-choices" role="status">
          <p class="font-semibold text-theme">
            {{ t('automation.optimizedSuggestion') }}
          </p>
          <p
            class="max-h-60 overflow-auto whitespace-pre-wrap break-words text-theme"
          >
            {{ suggestion }}
          </p>
          <div class="flex flex-wrap gap-2">
            <BaseButton size="sm" :disabled="saving" @click="applySuggestion">
              {{ t('automation.applySuggestion') }}
            </BaseButton>
            <BaseButton size="sm" variant="ghost" @click="discardSuggestion">
              {{ t('automation.discardSuggestion') }}
            </BaseButton>
          </div>
        </div>
      </fieldset>

      <fieldset v-if="task || step === 2" class="grid gap-4 sm:grid-cols-2">
        <legend class="automation-legend">
          {{ t('automation.steps.schedule') }}
        </legend>
        <label
          class="automation-schedule-toggle flex items-center gap-2 sm:col-span-2"
        >
          <input
            v-model="form.enabled"
            type="checkbox"
            class="admin-record-checkbox size-4"
          />
          {{ t('automation.enableSchedule') }}
        </label>
        <div class="automation-field">
          <BaseSelect
            :label="t('automation.frequency')"
            v-model="form.schedule.frequency"
            name="frequency"
          >
            <option
              v-for="frequency in ['daily', 'weekdays', 'weekly']"
              :key="frequency"
              :value="frequency"
            >
              {{ t(`automation.frequencies.${frequency}`) }}
            </option>
          </BaseSelect>
        </div>
        <div class="automation-field">
          <BaseSelect
            :label="t('automation.timeZone')"
            v-model="form.schedule.time_zone"
            name="time_zone"
            required
          >
            <option v-for="zone in timeZones" :key="zone" :value="zone">
              {{ zone }}
            </option>
          </BaseSelect>
        </div>
        <div
          v-if="form.schedule.frequency === 'weekly'"
          class="automation-field"
        >
          <BaseSelect
            :label="t('automation.weekday')"
            v-model.number="form.schedule.weekday"
            name="weekday"
          >
            <option v-for="day in 7" :key="day" :value="day">
              {{ t(`automation.days.d${day}`) }}
            </option>
          </BaseSelect>
        </div>
        <div v-else class="automation-field">
          <BaseSelect
            :label="t('automation.scheduleMode')"
            v-model="form.schedule.mode"
            name="schedule_mode"
          >
            <option value="fixed">{{ t('automation.fixed') }}</option>
            <option value="hourly">{{ t('automation.hourly') }}</option>
          </BaseSelect>
        </div>
        <label v-if="!hourly" class="automation-field">
          {{ t('automation.time') }}
          <input
            v-model="form.schedule.time"
            type="time"
            name="time"
            required
            class="automation-control"
          />
        </label>
        <template v-else>
          <label class="automation-field">
            {{ t('automation.interval') }}
            <input
              v-model.number="form.schedule.interval_hours"
              type="number"
              min="1"
              max="24"
              name="interval_hours"
              required
              class="automation-control"
            />
          </label>
          <label class="automation-field">
            {{ t('automation.windowStart') }}
            <input
              v-model="form.schedule.window_start"
              type="time"
              name="window_start"
              required
              class="automation-control"
            />
          </label>
          <label class="automation-field">
            {{ t('automation.windowEnd') }}
            <input
              v-model="form.schedule.window_end"
              type="time"
              name="window_end"
              required
              class="automation-control"
            />
          </label>
        </template>
      </fieldset>

      <fieldset v-if="task || step === 3" class="space-y-4">
        <legend class="automation-legend">
          {{ t('automation.steps.publish') }}
        </legend>
        <div class="automation-field">
          <BaseSelect
            :label="t('automation.audience')"
            v-model="form.audience"
            name="audience"
          >
            <option
              v-for="value in ['admin', 'group', 'assistant']"
              :key="value"
              :value="value"
            >
              {{ t(`automation.audiences.${value}`) }}
            </option>
          </BaseSelect>
        </div>
        <fieldset v-if="form.audience === 'group'" class="automation-choices">
          <legend class="px-1 text-sm font-medium">
            {{ t('automation.groups') }}
          </legend>
          <label v-for="group in catalog.groups" :key="group.uuid">
            <input
              v-model="form.group_uuids"
              type="checkbox"
              class="admin-record-checkbox size-4"
              name="group_uuids"
              :value="group.uuid"
            />
            {{ group.name }}
          </label>
          <p v-if="!catalog.groups.length" class="text-sm text-theme-muted">
            {{ t('automation.noGroups') }}
          </p>
        </fieldset>
        <fieldset class="automation-choices">
          <legend class="px-1 text-sm font-medium">
            {{ t('automation.channels') }}
          </legend>
          <label
            v-for="channel in channelChoices"
            :key="channel.uuid"
            class="cursor-pointer"
          >
            <input
              v-model="form.channel_uuids"
              type="checkbox"
              class="admin-record-checkbox size-4"
              name="channel_uuids"
              :value="channel.uuid"
            />
            <span>
              {{ channel.name
              }}<template v-if="channel.unavailable">
                · {{ t('automation.unavailable') }}
              </template>
            </span>
          </label>
          <p v-if="!channelChoices.length" class="text-sm text-theme-muted">
            {{ t('automation.noChannels') }}
          </p>
          <div class="flex flex-wrap items-center gap-3">
            <RouterLink
              to="/management/notifier/channels"
              target="_blank"
              rel="noopener"
              class="automation-channel-link text-primary-600 hover:underline"
            >
              {{ t('automation.manageChannels') }}
            </RouterLink>
            <BaseButton
              size="sm"
              variant="ghost"
              :loading="loading"
              @click="loadCatalog"
            >
              {{ t('automation.refreshChannels') }}
            </BaseButton>
          </div>
        </fieldset>
        <div v-if="form.channel_uuids.length" class="automation-field">
          <BaseSelect
            :label="t('automation.notifyRule')"
            v-model="form.notify_rule"
            name="notify_rule"
          >
            <option
              v-for="value in ['success', 'failure', 'always']"
              :key="value"
              :value="value"
            >
              {{ t(`automation.rules.${value}`) }}
            </option>
          </BaseSelect>
        </div>
      </fieldset>
    </form>
    <template #footer>
      <p v-if="error" role="alert" class="mb-3 text-sm text-danger-600">
        {{ error }}
      </p>
      <p v-if="catalogFailed" role="alert" class="mb-3 text-sm text-danger-600">
        {{ t('automation.catalogError') }}
        <button type="button" class="ml-2 underline" @click="loadCatalog">
          {{ t('automation.retry') }}
        </button>
      </p>
      <AdminFormActions>
        <template #primary>
          <BaseButton
            size="sm"
            type="submit"
            form="automation-editor"
            :disabled="loading || catalogFailed"
            :loading="saving"
          >
            {{
              t(
                !task && step < steps.length - 1
                  ? 'lensAdmin.wizard.next'
                  : 'common.save'
              )
            }}
          </BaseButton>
        </template>
        <template v-if="!task && step > 0" #back>
          <BaseButton
            size="sm"
            variant="outline"
            :disabled="saving"
            @click="back"
          >
            {{ t('lensAdmin.wizard.back') }}
          </BaseButton>
        </template>
        <template #cancel>
          <BaseButton
            size="sm"
            variant="outline"
            :disabled="saving"
            @click="cancel"
          >
            {{ t('common.cancel') }}
          </BaseButton>
        </template>
      </AdminFormActions>
    </template>
  </BaseDrawer>
  <UnsavedChangesDialog
    :show="discardConfirmOpen"
    @discard="emit('close')"
    @keep="discardConfirmOpen = false"
  />
</template>

<script setup>
import { LoaderCircle, Undo2 } from '@lucide/vue'
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'

import {
  getAutomationCatalog,
  optimizeAutomationInstruction,
  saveAutomationTask
} from '@/api/automations'
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import UnsavedChangesDialog from '@/components/ui/UnsavedChangesDialog.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'

const props = defineProps({
  task: { type: Object, default: null }
})
const emit = defineEmits(['close', 'saved'])
const { t, te } = useI18n()
const steps = ['basic', 'instruction', 'schedule', 'publish']
const step = ref(0)
const loading = ref(true)
const saving = ref(false)
const discardConfirmOpen = ref(false)
const error = ref('')
const instructionInput = ref(null)
const optimizing = ref(false)
const optimizationFocus = ref('')
const optimizationError = ref('')
const suggestion = ref('')
const originalInstruction = ref(null)
let optimizationRequest
const catalogFailed = ref(false)
const catalog = ref({ assistants: [], groups: [], channels: [] })
const browserTimeZone =
  Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
const form = reactive({
  name: props.task?.name || '',
  assistant_uuid: props.task?.assistant?.uuid || '',
  instruction: props.task?.instruction || '',
  enabled: props.task?.enabled ?? false,
  schedule: {
    frequency: 'daily',
    mode: 'fixed',
    time_zone: browserTimeZone,
    time: '09:00',
    weekday: 1,
    window_start: '09:00',
    window_end: '18:00',
    interval_hours: 1,
    ...props.task?.schedule
  },
  audience: props.task?.audience || 'admin',
  group_uuids: props.task?.groups.map(({ uuid }) => uuid) || [],
  channel_uuids: props.task?.channels.map(({ uuid }) => uuid) || [],
  notify_rule: props.task?.notify_rule || 'success'
})
const formBaseline = JSON.parse(JSON.stringify(form))
const timeZones = [
  ...new Set([
    'UTC',
    browserTimeZone,
    form.schedule.time_zone,
    ...(Intl.supportedValuesOf?.('timeZone') || [])
  ])
].filter(Boolean)
const hourly = computed(
  () => form.schedule.frequency !== 'weekly' && form.schedule.mode === 'hourly'
)
const missingAssistant = computed(
  () =>
    props.task?.assistant &&
    !catalog.value.assistants.some(
      ({ uuid }) => uuid === props.task.assistant.uuid
    )
)
const canOptimize = computed(
  () =>
    !loading.value &&
    !saving.value &&
    Boolean(form.instruction.trim()) &&
    catalog.value.assistants.some(({ uuid }) => uuid === form.assistant_uuid)
)
const channelChoices = computed(() => [
  ...catalog.value.channels,
  ...(props.task?.channels || [])
    .filter(
      ({ uuid }) =>
        !catalog.value.channels.some((channel) => channel.uuid === uuid)
    )
    .map((channel) => ({ ...channel, unavailable: true }))
])

function resetOptimization() {
  optimizationRequest?.abort()
  optimizationRequest = undefined
  optimizing.value = false
  suggestion.value = ''
  optimizationError.value = ''
}

watch(
  [() => form.assistant_uuid, () => form.instruction, optimizationFocus, step],
  resetOptimization,
  {
    flush: 'sync'
  }
)
onBeforeUnmount(resetOptimization)

async function optimizeInstruction() {
  if (!canOptimize.value || optimizing.value) return
  resetOptimization()
  const request = new AbortController()
  optimizationRequest = request
  optimizing.value = true
  try {
    const result = await optimizeAutomationInstruction(
      {
        assistant_uuid: form.assistant_uuid,
        instruction: form.instruction,
        optimization_focus: optimizationFocus.value
      },
      request.signal
    )
    if (!request.signal.aborted) suggestion.value = result.instruction
  } catch (err) {
    if (request.signal.aborted) return
    if (
      err.response?.status === 504 ||
      ['ECONNABORTED', 'ETIMEDOUT'].includes(err.code)
    ) {
      optimizationError.value = t('automation.optimizeTimeout')
      return
    }
    const reason = `automation.reasons.${err.response?.data?.reason}`
    optimizationError.value = te(reason)
      ? t(reason)
      : t('automation.optimizeError')
  } finally {
    if (optimizationRequest === request) {
      optimizationRequest = undefined
      optimizing.value = false
    }
  }
}

function applySuggestion() {
  if (!suggestion.value || saving.value) return
  if (suggestion.value !== form.instruction) {
    originalInstruction.value ??= form.instruction
    form.instruction = suggestion.value
  }
  discardSuggestion()
}

function restoreOriginal() {
  if (originalInstruction.value === null || saving.value) return
  form.instruction = originalInstruction.value
  originalInstruction.value = null
  instructionInput.value?.focus()
}

function discardSuggestion() {
  suggestion.value = ''
  instructionInput.value?.focus()
}

async function loadCatalog() {
  loading.value = true
  catalogFailed.value = false
  try {
    catalog.value = await getAutomationCatalog()
    const ids = new Set(catalog.value.groups.map(({ uuid }) => uuid))
    form.group_uuids = form.group_uuids.filter((uuid) => ids.has(uuid))
    formBaseline.group_uuids = formBaseline.group_uuids.filter((uuid) =>
      ids.has(uuid)
    )
  } catch {
    catalogFailed.value = true
  } finally {
    loading.value = false
  }
}

async function changeStep(next) {
  error.value = ''
  step.value = next
  await nextTick()
  document
    .querySelector('#automation-editor :is(input, select, textarea)')
    ?.focus()
}

function back() {
  changeStep(step.value - 1)
}

function cancel() {
  if (saving.value) return
  if (JSON.stringify(form) !== JSON.stringify(formBaseline)) {
    discardConfirmOpen.value = true
    return
  }
  emit('close')
}

function validateStep(index) {
  if (
    index === 0 &&
    !catalog.value.assistants.some(({ uuid }) => uuid === form.assistant_uuid)
  ) {
    return 'selectAssistant'
  }
  if (index === 2) {
    try {
      new Intl.DateTimeFormat(undefined, { timeZone: form.schedule.time_zone })
    } catch {
      return 'invalidTimeZone'
    }
    if (hourly.value && form.schedule.window_start === form.schedule.window_end)
      return 'invalidWindow'
  }
  if (index === 3) {
    if (form.audience === 'group' && !form.group_uuids.length)
      return 'selectGroups'
    if (
      channelChoices.value.some(
        ({ uuid, unavailable }) =>
          unavailable && form.channel_uuids.includes(uuid)
      )
    ) {
      return 'removeUnavailableChannels'
    }
  }
  return ''
}

async function advance() {
  if (loading.value || catalogFailed.value || saving.value) return
  error.value = ''
  const sections = props.task ? [0, 1, 2, 3] : [step.value]
  const issue = sections.map(validateStep).find(Boolean)
  if (issue) {
    error.value = t(`automation.${issue}`)
    return
  }
  if (!props.task && step.value < steps.length - 1) {
    await changeStep(step.value + 1)
    return
  }
  saving.value = true
  try {
    const saved = await saveAutomationTask(props.task?.uuid, {
      ...form,
      schedule: {
        frequency: form.schedule.frequency,
        time_zone: form.schedule.time_zone,
        ...(hourly.value
          ? {
              mode: 'hourly',
              window_start: form.schedule.window_start,
              window_end: form.schedule.window_end,
              interval_hours: form.schedule.interval_hours
            }
          : { mode: 'fixed', time: form.schedule.time }),
        ...(form.schedule.frequency === 'weekly'
          ? { weekday: form.schedule.weekday }
          : {})
      },
      group_uuids: form.audience === 'group' ? form.group_uuids : []
    })
    emit('saved', saved)
  } catch {
    error.value = t('automation.saveError')
  } finally {
    saving.value = false
  }
}

onMounted(loadCatalog)
</script>

<style scoped>
.automation-legend {
  @apply mb-3 w-full border-b border-line pb-2 text-sm font-semibold text-theme;
}
.automation-field {
  @apply grid min-w-0 gap-1.5 text-sm font-medium text-theme;
}
.automation-control {
  @apply w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm font-normal text-theme focus:border-primary-500 focus:outline-none;
}
.automation-choices {
  @apply space-y-2 rounded-lg border border-line p-3 text-sm text-theme;
}
.automation-choices label {
  @apply flex items-center gap-2;
}
.automation-create-step {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  color: var(--sl-text-secondary);
  font-size: 0.8125rem;
  line-height: 1.25rem;
}
.automation-step-number {
  display: grid;
  width: 1.5rem;
  height: 1.5rem;
  flex: none;
  place-items: center;
  border: 1px solid var(--sl-border-default);
  border-radius: 50%;
}
.automation-create-step[aria-current='step'] {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.automation-create-step[aria-current='step'] .automation-step-number {
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
@media (max-width: 820px) {
  .automation-control {
    @apply min-h-11 min-w-0 text-base;
  }
  .automation-choices label,
  .automation-schedule-toggle {
    @apply min-h-11 cursor-pointer;
    overflow-wrap: anywhere;
  }
  .automation-choices input,
  .automation-schedule-toggle input {
    @apply size-4 cursor-pointer;
  }
  .automation-channel-link {
    @apply inline-flex min-h-11 items-center;
  }
}
@media (max-width: 520px) {
  .automation-create-step {
    flex-direction: column;
    gap: 0.25rem;
    text-align: center;
    line-height: 1rem;
    overflow-wrap: anywhere;
  }
}
</style>
