<template>
  <BaseDrawer
    show
    :title="msg('title')"
    :subtitle="task.name"
    width="6xl"
    :close-on-backdrop="false"
    @close="requestClose"
  >
    <p v-if="!data && loading" role="status">{{ t('common.loading') }}</p>
    <p v-if="error" class="mb-4 text-sm text-danger-600" role="alert">
      {{ error }}
    </p>
    <p v-if="notice" class="mb-4 text-sm text-theme-secondary" role="status">
      {{ notice }}
    </p>
    <BaseButton v-if="!data && !loading" variant="outline" @click="load()">
      {{ t('automation.retry') }}
    </BaseButton>
    <div v-if="data" class="space-y-6 text-sm">
      <section class="space-y-3" aria-labelledby="tuning-evidence">
        <h3 id="tuning-evidence" class="text-base font-semibold">
          {{ msg('evidence') }}
        </h3>
        <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span class="font-medium">{{
            runStatus(data.source.evidence.status)
          }}</span>
          <span>{{
            msg('attachmentCount', { count: data.source.evidence.attachments })
          }}</span>
          <span :title="data.source.reference_time">
            {{
              data.source.reference_time
                ? formatTime(data.source.reference_time)
                : msg('unknown')
            }}
          </span>
          <RouterLink
            class="text-primary-600 underline"
            :to="runLink(data.source.run_uuid)"
            target="_blank"
          >
            {{ t('automation.viewRun') }}
          </RouterLink>
          <RouterLink
            v-if="data.source.report_uuid"
            class="text-primary-600 underline"
            target="_blank"
            :to="{
              name: 'LensReports',
              query: { report: data.source.report_uuid }
            }"
          >
            {{ msg('report') }}
          </RouterLink>
        </div>
        <p
          v-if="data.source.evidence.termination.assessment?.coverage"
          class="text-theme-secondary"
        >
          {{ msg('coverage') }}:
          {{ coverage(data.source.evidence.termination.assessment.coverage) }}
        </p>
        <details class="rounded-lg border border-line p-3">
          <summary class="cursor-pointer font-medium">
            {{ msg('historicalConfig') }}
          </summary>
          <dl class="mt-3 space-y-3">
            <div>
              <dt class="font-medium">{{ msg('historicalInstruction') }}</dt>
              <dd class="mt-1 whitespace-pre-wrap [overflow-wrap:anywhere]">
                {{ data.source.instruction }}
              </dd>
            </div>
            <div>
              <dt class="font-medium">{{ msg('workspace') }}</dt>
              <dd class="mt-1 whitespace-pre-wrap [overflow-wrap:anywhere]">
                {{
                  data.source.workspace_guide === null
                    ? msg('unknown')
                    : data.source.workspace_guide || msg('none')
                }}
              </dd>
            </div>
            <div>
              <dt class="font-medium">{{ msg('skills') }}</dt>
              <dd class="mt-1 [overflow-wrap:anywhere]">
                {{
                  data.source.evidence.skill_count === null
                    ? msg('unknown')
                    : data.source.skills
                        .map((skill) =>
                          [skill.name, skill.version]
                            .filter(Boolean)
                            .join(' · ')
                        )
                        .join(', ') || msg('none')
                }}
              </dd>
            </div>
          </dl>
        </details>
      </section>

      <section
        v-if="canWrite"
        class="space-y-3 border-t border-line pt-5"
        aria-labelledby="tuning-review"
      >
        <h3 id="tuning-review" class="text-base font-semibold">
          {{ msg('review') }}
        </h3>
        <p class="text-theme-secondary">{{ msg('analysisScope') }}</p>
        <div class="flex flex-wrap items-end gap-2">
          <label class="min-w-48 flex-1">
            <span class="mb-1 block">{{ msg('focus') }}</span>
            <input
              v-model="focus"
              type="text"
              maxlength="500"
              class="w-full rounded-md border border-line bg-surface px-3 py-2"
              :disabled="busy"
            />
          </label>
          <BaseButton variant="outline" :disabled="busy" @click="analyze">
            {{ msg(operation === 'analyze' ? 'analyzing' : 'analyze') }}
          </BaseButton>
        </div>
        <dl v-if="review" class="grid gap-2 md:grid-cols-3">
          <div
            v-for="[label, key] in findings"
            :key="key"
            class="rounded-md border border-line p-3"
          >
            <dt class="font-semibold">{{ msg(label) }}</dt>
            <dd class="mt-1 whitespace-pre-wrap [overflow-wrap:anywhere]">
              {{ review[key] }}
            </dd>
          </div>
        </dl>
        <template v-if="review">
          <BaseButton
            v-if="review.instruction"
            variant="outline"
            :disabled="busy"
            @click="draft = review.instruction"
          >
            {{ msg('useSuggestion') }}
          </BaseButton>
          <p v-else class="text-theme-secondary">{{ msg('noSuggestion') }}</p>
        </template>
      </section>

      <section
        class="space-y-3 border-t border-line pt-5"
        aria-labelledby="tuning-draft"
      >
        <h3 id="tuning-draft" class="text-base font-semibold">
          {{ msg('draft') }}
        </h3>
        <div class="grid gap-3 md:grid-cols-2">
          <div class="min-w-0">
            <p class="mb-1 font-medium">{{ msg('currentInstruction') }}</p>
            <pre
              class="max-h-72 overflow-auto whitespace-pre-wrap rounded-md border border-line bg-surface-sunken p-3 font-sans [overflow-wrap:anywhere]"
              >{{ data.instruction }}</pre
            >
          </div>
          <label v-if="canWrite" class="min-w-0">
            <span class="mb-1 block font-medium">{{
              msg('candidateInstruction')
            }}</span>
            <textarea
              v-model="draft"
              maxlength="20000"
              rows="7"
              class="w-full rounded-md border border-line bg-surface p-3"
              :disabled="busy"
            />
          </label>
        </div>
      </section>

      <section
        class="space-y-3 border-t border-line pt-5"
        aria-labelledby="tuning-trials"
      >
        <h3 id="tuning-trials" class="text-base font-semibold">
          {{ msg('trials') }}
        </h3>
        <p class="text-theme-secondary">
          {{
            msg(data.source.reference_time ? 'trialScope' : 'referenceMissing')
          }}
        </p>
        <div class="grid gap-3 md:grid-cols-2">
          <article
            v-for="variant in variants"
            :key="variant"
            class="min-w-0 space-y-2 rounded-lg border border-line p-3"
          >
            <h4 class="font-medium">{{ msg(variant) }}</h4>
            <template v-if="data.trials[variant]">
              <p class="font-medium" aria-live="polite">
                {{ runStatus(data.trials[variant].status) }}
                <span
                  v-if="trialIsPrevious(variant)"
                  class="font-normal text-theme-muted"
                  >· {{ msg('differentDraft') }}</span
                >
              </p>
              <p
                v-if="data.trials[variant].reason"
                class="text-theme-secondary"
              >
                {{
                  t(
                    `automation.reasons.${data.trials[variant].reason}`,
                    t('automation.runProblem')
                  )
                }}
              </p>
              <p
                v-if="data.trials[variant].evidence"
                class="text-theme-secondary"
              >
                {{
                  msg('attachmentCount', {
                    count: data.trials[variant].evidence.attachments
                  })
                }}
                · {{ msg('coverage') }}:
                {{
                  coverage(
                    data.trials[variant].evidence.termination.assessment
                      ?.coverage
                  )
                }}
              </p>
              <p
                v-if="data.trials[variant].summary"
                class="max-h-40 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]"
              >
                {{ data.trials[variant].summary }}
              </p>
              <RouterLink
                v-if="data.trials[variant].run_uuid"
                class="block text-primary-600 underline"
                :to="runLink(data.trials[variant].run_uuid)"
                target="_blank"
              >
                {{ t('automation.viewRun') }}
              </RouterLink>
            </template>
            <p v-else class="text-theme-muted">{{ msg('notTested') }}</p>
            <BaseButton
              v-if="canWrite"
              variant="outline"
              size="sm"
              :disabled="!canTest(variant)"
              @click="runTrial(variant)"
            >
              {{
                msg(variant === 'baseline' ? 'testBaseline' : 'testCandidate')
              }}
            </BaseButton>
          </article>
        </div>
      </section>

      <section
        class="space-y-3 border-t border-line pt-5"
        aria-labelledby="tuning-versions"
      >
        <h3 id="tuning-versions" class="text-base font-semibold">
          {{ msg('versions') }}
        </h3>
        <p v-if="!data.revisions.length" class="text-theme-muted">
          {{ msg('noVersions') }}
        </p>
        <ul v-else class="divide-y divide-line rounded-lg border border-line">
          <li
            v-for="revision in data.revisions"
            :key="revision.uuid"
            class="p-3"
          >
            <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
              <strong>{{
                msg(revision.is_rollback ? 'restored' : 'applied')
              }}</strong>
              <span class="text-theme-secondary"
                >{{ formatTime(revision.created_at) }} ·
                {{ revision.actor || '—' }}</span
              >
              <BaseButton
                v-if="canWrite && revision.before !== data.instruction"
                class="ml-auto"
                variant="outline"
                size="sm"
                :disabled="busy"
                @click="confirmation = { operation: 'restore', revision }"
              >
                {{ msg('restore') }}
              </BaseButton>
            </div>
            <details class="mt-2">
              <summary class="cursor-pointer">
                {{ msg('inspectChange') }}
              </summary>
              <dl class="mt-3 grid gap-3 md:grid-cols-2">
                <div class="min-w-0">
                  <dt class="font-medium">{{ msg('before') }}</dt>
                  <dd class="whitespace-pre-wrap [overflow-wrap:anywhere]">
                    {{ revision.before }}
                  </dd>
                </div>
                <div class="min-w-0">
                  <dt class="font-medium">{{ msg('after') }}</dt>
                  <dd class="whitespace-pre-wrap [overflow-wrap:anywhere]">
                    {{ revision.after }}
                  </dd>
                </div>
              </dl>
            </details>
            <div class="mt-2 flex flex-wrap gap-3">
              <RouterLink
                v-if="revision.baseline_run_uuid"
                class="text-primary-600 underline"
                :to="runLink(revision.baseline_run_uuid)"
                target="_blank"
                >{{ msg('baseline') }}</RouterLink
              >
              <RouterLink
                v-if="revision.candidate_run_uuid"
                class="text-primary-600 underline"
                :to="runLink(revision.candidate_run_uuid)"
                target="_blank"
                >{{ msg('candidate') }}</RouterLink
              >
            </div>
          </li>
        </ul>
      </section>
    </div>
    <template #footer>
      <div class="flex flex-wrap items-center gap-2">
        <BaseButton
          v-if="canWrite"
          :disabled="!canApply"
          @click="confirmation = { operation: 'apply' }"
        >
          {{ msg('apply') }}
        </BaseButton>
        <BaseButton
          variant="outline"
          :disabled="busy || loading"
          @click="load()"
        >
          {{ t('automation.refresh') }}
        </BaseButton>
        <BaseButton variant="ghost" :disabled="busy" @click="requestClose">
          {{ msg('back') }}
        </BaseButton>
      </div>
    </template>
  </BaseDrawer>

  <BaseModal
    v-if="confirmation"
    show
    confirmation
    :title="msg(confirmation.operation)"
    @close="confirmation = null"
  >
    <p>{{ msg(`${confirmation.operation}Confirm`) }}</p>
    <p
      v-if="confirmation.revision"
      class="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-md bg-surface-sunken p-3 [overflow-wrap:anywhere]"
    >
      {{ confirmation.revision.before }}
    </p>
    <template #footer>
      <BaseButton @click="confirmAction">{{
        msg(confirmation.operation)
      }}</BaseButton>
      <BaseButton
        variant="outline"
        data-modal-initial-focus
        @click="confirmation = null"
      >
        {{ t('common.cancel') }}
      </BaseButton>
    </template>
  </BaseModal>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { actOnAutomationTuning, getAutomationTuning } from '@/api/automations'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseModal from '@/components/ui/BaseModal.vue'

const props = defineProps({
  task: { type: Object, required: true },
  execution: { type: Object, required: true },
  canWrite: { type: Boolean, required: true }
})
const emit = defineEmits(['close', 'changed'])
const { t, te, locale } = useI18n()
const msg = (key, params) => t(`automation.tuning.${key}`, params || {})
const runStatus = (status) => t(`automation.runStates.${status}`)
const coverage = (value) => msg(`coverageStates.${value || 'unknown'}`)
const runLink = (uuid) => ({ name: 'LensRunObservation', query: { run: uuid } })
const formatTime = (value) =>
  new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: props.task.schedule.time_zone
  }).format(new Date(value))

const variants = ['baseline', 'candidate']
const findings = [
  ['currentInstruction', 'instruction_review'],
  ['workspace', 'workspace_review'],
  ['skills', 'skill_review']
]
const data = ref(null)
const loading = ref(false)
const operation = ref('')
const draft = ref('')
const focus = ref('')
const review = ref(null)
const error = ref('')
const notice = ref('')
const confirmation = ref(null)
const busy = computed(() => Boolean(operation.value))
const trialRunning = computed(() =>
  variants.some((variant) => data.value?.trials[variant]?.finished === false)
)
const draftChanged = computed(
  () => Boolean(data.value) && draft.value.trim() !== data.value.instruction
)
const controller = new AbortController()
let timer

function trialIsPrevious(variant) {
  const trial = data.value?.trials[variant]
  return (
    trial &&
    (trial.base !== data.value.base ||
      (variant === 'candidate' && trial.instruction !== draft.value.trim()))
  )
}

function canTest(variant) {
  return (
    data.value?.source.reference_time &&
    !busy.value &&
    !loading.value &&
    !trialRunning.value &&
    (variant === 'baseline' || (draft.value.trim() && draftChanged.value))
  )
}

const canApply = computed(() => {
  const trials = data.value?.trials
  return (
    !busy.value &&
    !loading.value &&
    !trialRunning.value &&
    draftChanged.value &&
    trials?.candidate?.usable &&
    trials?.baseline?.finished &&
    trials.baseline.run_uuid &&
    !trialIsPrevious('baseline') &&
    !trialIsPrevious('candidate')
  )
})

function showError(problem) {
  const reason = problem?.response?.data?.reason
  const key = `automation.tuning.errors.${reason}`
  error.value = te(key) ? t(key) : msg('error')
}

function scheduleRefresh() {
  clearTimeout(timer)
  if (trialRunning.value && !controller.signal.aborted) {
    timer = setTimeout(() => load({ quiet: true }), 2500)
  }
}

async function load({ reset = false, quiet = false } = {}) {
  if (loading.value) return
  if (!quiet) {
    loading.value = true
    error.value = ''
  }
  try {
    const next = await getAutomationTuning(
      props.task.uuid,
      props.execution.uuid,
      controller.signal
    )
    const baseChanged = data.value && data.value.base !== next.base
    if (!data.value || reset || (baseChanged && !draftChanged.value)) {
      draft.value =
        next.trials.candidate?.base === next.base
          ? next.trials.candidate.instruction
          : next.instruction
    }
    if (reset || baseChanged) {
      review.value = null
    }
    data.value = next
  } catch (problem) {
    if (!controller.signal.aborted) showError(problem)
  } finally {
    loading.value = false
    scheduleRefresh()
  }
}

async function act(name, fields = {}) {
  if (!data.value || busy.value) return
  error.value = ''
  notice.value = ''
  operation.value = name
  try {
    return await actOnAutomationTuning(
      props.task.uuid,
      props.execution.uuid,
      {
        operation: name,
        base: data.value.base,
        ...fields
      },
      controller.signal
    )
  } catch (problem) {
    if (!controller.signal.aborted) showError(problem)
  } finally {
    operation.value = ''
  }
}

async function analyze() {
  const base = data.value?.base
  const response = await act('analyze', { focus: focus.value })
  if (response && data.value.base === base) review.value = response
}

async function runTrial(variant) {
  const response = await act(
    variant,
    variant === 'candidate' ? { instruction: draft.value } : {}
  )
  if (response) {
    data.value.trials[variant] = response
    scheduleRefresh()
  }
}

function requestClose() {
  if (busy.value) return
  if (
    props.canWrite &&
    draftChanged.value &&
    trialIsPrevious('candidate') !== false
  ) {
    confirmation.value = { operation: 'discard' }
  } else {
    emit('close')
  }
}

async function confirmAction() {
  const { operation: name, revision } = confirmation.value
  confirmation.value = null
  if (name === 'discard') {
    emit('close')
    return
  }
  if (name === 'apply' && !canApply.value) return
  const fields =
    name === 'restore'
      ? { restore_uuid: revision.uuid }
      : {
          baseline_uuid: data.value.trials.baseline.uuid,
          trial_uuid: data.value.trials.candidate.uuid
        }
  const response = await act(name, fields)
  if (response) {
    notice.value = msg(name === 'restore' ? 'restoredNotice' : 'appliedNotice')
    emit('changed')
    await load({ reset: true })
  }
}

onMounted(() => load())
onBeforeUnmount(() => {
  controller.abort()
  clearTimeout(timer)
})
</script>
