<template>
  <BaseDrawer
    :show="show"
    :title="
      t(
        value?.uuid
          ? 'alertManagement.rules.editRule'
          : 'alertManagement.rules.addRule'
      )
    "
    width="5xl"
    panel-class="alert-rule-editor-drawer"
    @close="close"
  >
    <form
      id="alert-rule-form"
      class="space-y-4"
      @submit.prevent="submit"
      @invalid.capture="revealInvalidField"
    >
      <BaseInput
        v-model="form.name"
        :label="t('alertManagement.rules.name')"
        class="rule-editor-name"
        required
      />
      <fieldset class="rule-editor-subject">
        <legend>{{ t('alertManagement.unified.subject') }}</legend>
        <div class="rule-editor-subject-options">
          <label
            v-for="subject in subjectOptions"
            :key="subject"
            :class="{ 'is-selected': form.subject === subject }"
          >
            <input
              v-model="form.subject"
              type="radio"
              name="alert-subject"
              :value="subject"
              @change="resetEvents"
            />
            {{ t(`alertManagement.unified.subjects.${subject}`) }}
          </label>
        </div>
      </fieldset>
      <BaseInput
        v-if="form.subject === 'message'"
        v-model="form.topic"
        :label="t('alertManagement.messages.topic')"
        placeholder="release.ready"
        required
      />

      <fieldset class="rule-editor-events">
        <legend class="sr-only">{{ t('alertManagement.rules.events') }}</legend>
        <div class="rule-editor-event-header">
          <span aria-hidden="true">{{
            t('alertManagement.rules.events')
          }}</span>
          <div class="rule-editor-event-actions">
            <label>
              <BaseCheckbox
                :model-value="allEventsSelected"
                :indeterminate="someEventsSelected"
                :disabled="!eventOptions.length"
                @update:model-value="setAllEvents"
              />
              {{ t('common.selectAll') }}
            </label>
            <span>{{
              t('alertManagement.unified.selectedCount', {
                count: form.events.length
              })
            }}</span>
            <button
              type="button"
              :disabled="!form.events.length"
              @click="form.events = []"
            >
              {{ t('alertManagement.unified.clearSelection') }}
            </button>
          </div>
        </div>
        <div class="rule-editor-event-list">
          <div
            v-for="event in eventOptions"
            :key="event"
            class="rule-editor-event"
          >
            <label>
              <BaseCheckbox
                :model-value="form.events.includes(event)"
                @update:model-value="setEvent(event, $event)"
              />{{ alertEventTypeLabel(event, t) }}
            </label>
            <input
              v-if="thresholds[event] && form.events.includes(event)"
              v-model="form[thresholds[event].field]"
              type="number"
              min="1"
              required
              :aria-label="t(thresholds[event].label)"
              :placeholder="t(thresholds[event].label)"
              class="rule-editor-threshold"
            />
          </div>
        </div>
      </fieldset>

      <AlertResourceScope
        v-if="form.subject === 'run'"
        :key="form.subject"
        v-model="form.assistants"
        :options="options.assistants"
        :label="t('alertManagement.rules.scope')"
      />
      <AlertResourceScope
        v-else-if="form.subject !== 'message'"
        :key="form.subject"
        v-model="form.datasources"
        :options="options.datasources"
        :label="t('alertManagement.unified.datasources')"
      />

      <AlertDestinations
        v-model="form.subscriptions"
        :show="show"
        :channels="options.channels"
        :users="options.users"
        :groups="options.groups"
      />
      <fieldset
        v-if="form.subject !== 'message' && form.evaluation_mode !== 'running'"
        class="rule-editor-diagnosis"
      >
        <legend>{{ t('alertManagement.diagnosis.section') }}</legend>
        <BaseSelect
          v-model="form.diagnosis_mode"
          :label="t('alertManagement.diagnosis.mode')"
          :help="t('alertManagement.diagnosis.fallbackHint')"
          size="sm"
        >
          <option
            v-for="mode in ['direct', 'diagnose_first', 'notify_then_diagnose']"
            :key="mode"
            :value="mode"
          >
            {{ t(`alertManagement.diagnosis.modes.${mode}`) }}
          </option>
        </BaseSelect>
        <div class="rule-editor-diagnosis-grid">
          <label>
            <span>{{ t('alertManagement.diagnosis.timeout') }}</span>
            <input
              v-model="form.diagnosis_timeout_seconds"
              type="number"
              min="5"
              max="300"
              required
            />
          </label>
          <label v-if="['sync', 'processing'].includes(form.subject)">
            <span>{{ t('alertManagement.unified.cooldown') }}</span>
            <input
              v-model="form.cooldown_seconds"
              type="number"
              min="0"
              required
            />
          </label>
        </div>
      </fieldset>
      <details class="rounded-lg border border-line p-4">
        <summary
          class="cursor-pointer text-sm font-medium text-theme-secondary"
        >
          {{ t('alertManagement.unified.advancedOptions') }}
        </summary>
        <div class="mt-4 space-y-4">
          <BaseSelect
            v-if="form.subject === 'run'"
            :label="t('alertManagement.unified.evaluationMode')"
            v-model="form.evaluation_mode"
            @change="resetEvents"
          >
            <option value="terminal">
              {{ t('alertManagement.unified.terminal') }}
            </option>
            <option value="running">
              {{ t('alertManagement.unified.running') }}
            </option>
          </BaseSelect>
          <p
            v-if="form.evaluation_mode === 'running'"
            class="text-xs text-theme-muted"
          >
            {{ t('alertManagement.unified.runningHint') }}
          </p>
          <AlertScopeSelect
            v-if="form.subject !== 'message'"
            v-model="form.lensnodes"
            empty-means-all
            :options="options.lensnodes"
            :label="t('alertManagement.unified.lensnodes')"
          />
          <label
            v-if="
              form.subject !== 'message' && form.evaluation_mode !== 'running'
            "
            class="rule-editor-diagnosis-budget"
          >
            <span>{{ t('alertManagement.diagnosis.maxTokens') }}</span>
            <input
              v-model="form.diagnosis_max_tokens"
              type="number"
              min="256"
              max="8192"
              required
            />
          </label>
          <template
            v-if="
              ['run', 'message'].includes(form.subject) &&
              (emailChannels.length || form.personal_subscription_enabled)
            "
          >
            <label class="flex items-center gap-2 text-sm text-theme-secondary"
              ><BaseCheckbox v-model="form.personal_subscription_enabled" />{{
                t('alertManagement.unified.allowPersonal')
              }}</label
            >
            <BaseSelect
              v-if="form.personal_subscription_enabled"
              :label="t('alertManagement.unified.personalChannel')"
              v-model="form.personal_channel_uuid"
              required
            >
              <option value="" disabled>
                {{ t('alertManagement.rules.channelPlaceholder') }}
              </option>
              <option
                v-for="channel in emailChannels"
                :key="channel.uuid"
                :value="channel.uuid"
              >
                {{ channel.name }}
              </option>
            </BaseSelect>
          </template>
        </div>
      </details>
      <label class="flex items-center gap-2 text-sm"
        ><BaseCheckbox v-model="form.enabled" />{{
          t('alertManagement.rules.enabled')
        }}</label
      >
    </form>
    <template #footer>
      <div class="w-full">
        <p
          v-if="error"
          ref="errorMessage"
          role="alert"
          tabindex="-1"
          class="mb-2 break-words text-sm text-danger-700"
        >
          {{ error }}
        </p>
        <AdminFormActions>
          <template #primary>
            <BaseButton
              type="submit"
              form="alert-rule-form"
              :loading="saving"
              >{{ t('common.save') }}</BaseButton
            >
          </template>
          <template #cancel>
            <BaseButton
              type="button"
              variant="outline"
              :disabled="saving"
              @click="close"
              >{{ t('common.cancel') }}</BaseButton
            >
          </template>
        </AdminFormActions>
      </div>
    </template>
  </BaseDrawer>
</template>
<script setup>
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { alertsAdminApi } from '@/admin/api'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import AlertScopeSelect from './AlertScopeSelect.vue'
import AlertResourceScope from './AlertResourceScope.vue'
import AlertDestinations from './AlertDestinations.vue'
import {
  alertApiError,
  alertEventTypeLabel,
  alertRulePayload,
  createAlertRuleForm,
  defaultEventsForSubject,
  eventsForSubject,
  setAlertSelection
} from './alertOptions'
const props = defineProps({
  show: Boolean,
  value: { type: Object, default: null },
  options: { type: Object, required: true },
  catalog: { type: Object, required: true }
})
const emit = defineEmits(['close', 'saved'])
const { t, locale } = useI18n()
const form = ref({})
const subjectOptions = ['run', 'sync', 'processing', 'message']
const thresholds = {
  token_exceeded: {
    field: 'token_threshold',
    label: 'alertManagement.rules.tokenThreshold'
  },
  rounds_exceeded: {
    field: 'rounds_threshold',
    label: 'alertManagement.rules.roundsThreshold'
  },
  run_slow: {
    field: 'duration_threshold',
    label: 'alertManagement.unified.durationThreshold'
  }
}
const emailChannels = computed(() =>
  props.options.channels.filter((channel) => channel.channel_type === 'email')
)
const error = ref('')
const errorMessage = ref(null)
const saving = ref(false)
const eventOptions = computed(() =>
  eventsForSubject(
    props.catalog,
    form.value.subject,
    form.value.evaluation_mode
  )
)
const allEventsSelected = computed(
  () =>
    eventOptions.value.length > 0 &&
    eventOptions.value.every((event) => form.value.events?.includes(event))
)
const someEventsSelected = computed(
  () =>
    !allEventsSelected.value &&
    eventOptions.value.some((event) => form.value.events?.includes(event))
)
function setEvent(event, checked) {
  form.value.events = setAlertSelection(form.value.events, [event], checked)
}
function setAllEvents(checked) {
  form.value.events = setAlertSelection(
    form.value.events,
    eventOptions.value,
    checked
  )
}
watch(
  () => props.show,
  (show) => {
    if (!show) return
    form.value = createAlertRuleForm(props.value, locale.value)
    error.value = ''
  },
  { immediate: true }
)
function resetEvents() {
  if (form.value.subject !== 'run') form.value.evaluation_mode = 'terminal'
  if (
    form.value.subject === 'message' ||
    form.value.evaluation_mode === 'running'
  )
    form.value.diagnosis_mode = 'direct'
  form.value.events = form.value.events.filter((event) =>
    eventOptions.value.includes(event)
  )
  if (!form.value.events.length && form.value.evaluation_mode === 'terminal') {
    form.value.events = defaultEventsForSubject(
      form.value.subject,
      eventOptions.value
    )
  }
}
function revealInvalidField(event) {
  let details = event.target.closest('details')
  while (details) {
    details.open = true
    details = details.parentElement?.closest('details')
  }
}
function close() {
  if (!saving.value) emit('close')
}
async function showError(message) {
  error.value = message
  await nextTick()
  errorMessage.value?.focus()
}
async function submit() {
  if (saving.value) return
  if (!form.value.events.length) {
    await showError(t('alertManagement.rules.eventsRequired'))
    return
  }
  if (
    form.value.enabled &&
    !form.value.personal_subscription_enabled &&
    !form.value.subscriptions.some((item) => item.enabled && item.channel_uuid)
  ) {
    await showError(t('alertManagement.unified.destinationRequired'))
    return
  }
  saving.value = true
  error.value = ''
  try {
    const body = alertRulePayload(form.value)
    if (props.value?.uuid)
      await alertsAdminApi.updateRule(props.value.uuid, body)
    else await alertsAdminApi.createRule(body)
    emit('saved')
  } catch (err) {
    await showError(alertApiError(err, t, 'alertManagement.rules.saveFailed'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
:global(:root:has(.layout-admin) [data-drawer-panel].alert-rule-editor-drawer) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}
@media (min-width: 821px) {
  :global(
    :root:has(.layout-admin) [data-drawer-panel].alert-rule-editor-drawer
  ) {
    border-inline-start: 1px solid var(--sl-border-default);
  }
}
:global(.alert-rule-editor-drawer [data-drawer-header]) {
  min-height: 59px;
  padding: 8px 18px;
}
:global(.alert-rule-editor-drawer [data-drawer-header] > button) {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  padding: 0;
}
:global(.alert-rule-editor-drawer [data-drawer-body]) {
  padding: 16px 18px;
  scrollbar-gutter: stable;
}
:global(.alert-rule-editor-drawer [data-drawer-body]::-webkit-scrollbar) {
  width: 8px;
}
:global(.alert-rule-editor-drawer [data-drawer-body]::-webkit-scrollbar-thumb) {
  border-radius: 8px;
  background: var(--sl-border-default);
}
:global(.alert-rule-editor-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
:global(.alert-rule-editor-drawer [data-drawer-footer] [data-ui-button]) {
  height: 34px;
  padding: 0 14px;
  border-radius: 8px;
}
.rule-editor-name :deep(label) {
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.rule-editor-name :deep(label + div:not([hidden])) {
  margin-block-start: 6px;
}
.rule-editor-name :deep(input) {
  height: 34px;
  padding: 0 10px;
  font-size: 13px;
}
@media (max-width: 820px), (pointer: coarse) {
  :global(.alert-rule-editor-drawer [data-drawer-header]),
  :global(.alert-rule-editor-drawer [data-drawer-footer]) {
    padding-block: 5px;
  }
  :global(.alert-rule-editor-drawer [data-drawer-header] > button) {
    width: 44px;
    height: 44px;
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  :global(.alert-rule-editor-drawer [data-drawer-footer]) {
    padding-block: 7px;
  }
}
@media (max-width: 820px) {
  :global(.alert-rule-editor-drawer [data-drawer-header]) {
    min-height: 55px;
    padding-inline: 16px 8px;
  }
  :global(.alert-rule-editor-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.alert-rule-editor-drawer [data-drawer-footer]) {
    padding-inline: 16px;
  }
  .rule-editor-name :deep(input) {
    height: 42px;
    font-size: 15px;
  }
}
.rule-editor-diagnosis {
  display: grid;
  gap: 10px;
}
.rule-editor-diagnosis legend {
  margin-bottom: 10px;
  color: var(--sl-text-muted);
  font-size: 10px;
  font-weight: 600;
}
:deep(.rule-editor-diagnosis > div > label),
.rule-editor-diagnosis-grid label,
.rule-editor-diagnosis-budget {
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
}
:deep(.rule-editor-diagnosis > div > p) {
  color: var(--sl-text-muted);
  font-size: 11.5px;
}
:deep(.rule-editor-diagnosis > div > div > button) {
  min-height: 34px;
  padding: 0 34px 0 10px;
  font-size: 13px;
}
.rule-editor-diagnosis-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.rule-editor-diagnosis-grid label,
.rule-editor-diagnosis-budget {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.rule-editor-diagnosis-grid input,
.rule-editor-diagnosis-budget input {
  width: 100%;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  font-size: 12px;
}
.rule-editor-diagnosis-grid input:focus-visible,
.rule-editor-diagnosis-budget input:focus-visible {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 1px;
}
@media (max-width: 480px) {
  .rule-editor-diagnosis-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
.rule-editor-subject legend {
  margin-bottom: 6px;
  color: var(--sl-text-primary);
  font-size: 12px;
  font-weight: 600;
}
.rule-editor-subject-options {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
  padding: 3px;
  border-radius: 8px;
  background: var(--sl-bg-hover);
}
.rule-editor-subject-options label {
  position: relative;
  display: inline-flex;
  min-height: 30px;
  align-items: center;
  padding: 0 12px;
  border-radius: 6px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.rule-editor-subject-options label.is-selected {
  background: var(--sl-bg-surface);
  color: var(--sl-text-primary);
  box-shadow: 0 1px 3px rgb(0 0 0 / 10%);
}
.rule-editor-subject-options input {
  position: absolute;
  opacity: 0;
}
.rule-editor-subject-options label:has(input:focus-visible) {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 1px;
}
.rule-editor-event-header {
  display: flex;
  min-height: 16px;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--sl-text-muted);
  font-size: 10px;
  font-weight: 600;
}
.rule-editor-event-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  font-size: 11px;
  font-weight: 400;
}
.rule-editor-event-actions label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}
.rule-editor-event-actions button:disabled {
  opacity: 0.5;
}
.rule-editor-event-actions button:focus-visible {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
.rule-editor-event-list {
  display: grid;
  gap: 10px;
  margin-top: 10px;
}
.rule-editor-event {
  display: flex;
  min-height: 35px;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 8px 0;
  border-bottom: 1px solid var(--sl-border-default);
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
}
.rule-editor-event label {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 14px;
  cursor: pointer;
}
:deep(.rule-editor-event label > span:first-child) {
  width: 18px;
  height: 18px;
}
:deep(.rule-editor-event label > span:first-child > input) {
  width: 18px;
  height: 18px;
}
.rule-editor-threshold {
  width: 130px;
  max-width: 45%;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  color: var(--sl-text-primary);
  background: var(--sl-bg-surface);
  font-size: 12px;
  font-weight: 400;
}
.rule-editor-threshold:focus-visible {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 1px;
}
.rule-editor-event:last-child {
  border-bottom: 0;
}
:global(.rule-editor-event .pointer-events-none) {
  border-radius: 4px;
}
</style>
