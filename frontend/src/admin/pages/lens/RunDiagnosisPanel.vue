<template>
  <div class="diagnosis-panel">
    <div class="space-y-4">
      <BaseLoading v-if="loading && !latest" />

      <div
        v-else-if="loadError"
        class="diagnosis-banner"
        data-tone="danger"
        role="alert"
      >
        <AlertTriangle :size="16" aria-hidden="true" />
        <div>
          <p>{{ loadError }}</p>
          <BaseButton class="mt-2" variant="outline" size="sm" @click="load()">
            {{ t('lensRuns.retry') }}
          </BaseButton>
        </div>
      </div>

      <section
        v-else-if="!latest"
        class="diagnosis-empty"
        data-testid="diagnosis-empty"
      >
        <span class="diagnosis-empty-icon">
          <Sparkles :size="18" aria-hidden="true" />
        </span>
        <div data-testid="diagnosis-empty-content">
          <h3 class="diagnosis-empty-title">
            {{ t('lensRuns.diagnosisEmptyTitle') }}
          </h3>
          <p class="diagnosis-empty-description">
            {{ t('lensRuns.diagnosisEmptyDescription') }}
          </p>
          <p
            v-if="!readonly && !canGenerate"
            class="mt-1 text-xs text-amber-700"
          >
            {{ t('lensRuns.diagnosisTerminalOnly') }}
          </p>
        </div>
        <BaseButton
          v-if="!readonly"
          size="sm"
          :disabled="!canGenerate"
          :loading="generating"
          @click="generate"
        >
          {{ t('lensRuns.generateDiagnosis') }}
        </BaseButton>
      </section>

      <template v-else>
        <section
          v-if="isPending"
          class="runtime-progress-live rounded-xl border p-4"
          aria-live="polite"
        >
          <div class="flex items-center justify-between gap-3">
            <div class="flex min-w-0 items-baseline gap-2">
              <span class="runtime-card-title text-sm">{{ runningTitle }}</span>
              <span class="runtime-progress-summary-text">
                {{ elapsedText }}
              </span>
            </div>
            <BaseButton
              v-if="!readonly && isStalePending"
              variant="outline"
              size="sm"
              :disabled="!canGenerate"
              :loading="generating"
              @click="generate"
            >
              {{ t('lensRuns.retryDiagnosis') }}
            </BaseButton>
          </div>
          <div class="mt-2 space-y-0.5">
            <div
              v-for="(stage, index) in diagnosisStages"
              :key="stage"
              class="runtime-plan-step"
            >
              <span
                class="runtime-plan-status"
                :class="stepStatusClass(index)"
                aria-hidden="true"
              >
                {{ stepStatusIcon(index) }}
              </span>
              <span :class="stepLabelClass(index)">
                {{ stageLabel(stage) }}
              </span>
            </div>
          </div>
          <p v-if="progressDetail" class="mt-2 text-xs text-slate-500">
            {{ progressDetail }}
          </p>
        </section>

        <section
          v-else-if="latest.status === 'failed'"
          class="rounded-xl border border-red-200 bg-red-50 p-5"
          role="alert"
        >
          <div class="flex items-start gap-3">
            <AlertTriangle
              :size="20"
              class="mt-0.5 text-red-600"
              aria-hidden="true"
            />
            <div class="flex-1">
              <h3 class="text-sm font-semibold text-red-900">
                {{ t('lensRuns.diagnosisFailed') }}
              </h3>
              <p class="mt-1 text-xs text-red-700">
                {{ diagnosisErrorLabel }}
              </p>
              <BaseButton
                v-if="!readonly"
                class="mt-3"
                variant="outline"
                size="sm"
                :disabled="!canGenerate"
                :loading="generating"
                @click="generate"
              >
                {{ t('lensRuns.retryDiagnosis') }}
              </BaseButton>
            </div>
          </div>
        </section>

        <template v-else-if="latest.status === 'completed'">
          <section
            class="diagnosis-banner"
            data-testid="diagnosis-summary"
            :data-tone="hasSevereFinding ? 'danger' : 'neutral'"
          >
            <AlertTriangle
              v-if="hasSevereFinding"
              :size="16"
              aria-hidden="true"
            />
            <FileSearch v-else :size="16" aria-hidden="true" />
            <div>
              <h3>{{ t('lensRuns.diagnosisSummary') }}</h3>
              <p>{{ latest.result.summary }}</p>
            </div>
          </section>
          <section
            v-if="latest.result.root_cause || latest.result.events?.length"
            class="diagnosis-section"
            data-testid="diagnosis-root-cause"
          >
            <h3 class="diagnosis-section-heading">
              {{ t('lensRuns.diagnosisConclusion') }}
            </h3>
            <p v-if="latest.result.root_cause" class="diagnosis-conclusion">
              <strong>{{ latest.result.root_cause.title }}</strong>
              {{ ' ' + latest.result.root_cause.description }}
            </p>
            <p v-else class="diagnosis-conclusion">
              <strong>{{ t('lensRuns.noRootCauseTitle') }}</strong>
              {{ ' ' + t('lensRuns.noRootCauseDescription') }}
            </p>
          </section>
          <section
            v-if="latest.result.root_cause?.evidence_refs?.length"
            class="diagnosis-section diagnosis-evidence"
          >
            <h3 class="diagnosis-section-heading">
              {{ t('lensRuns.diagnosisEvidence') }}
            </h3>
            <EvidenceLinks
              :refs="latest.result.root_cause.evidence_refs"
              stacked
              @navigate="navigateToEvidence"
            />
          </section>
          <div class="diagnosis-metadata">
            <span :class="severityClass(latest.result.severity)">
              {{ severityLabel(latest.result.severity) }}
            </span>
            <span>{{ confidenceText(latest.result.confidence) }}</span>
            <span>
              {{ t('lensRuns.evidenceSnapshot') }}
              <code>{{ shortHash(latest.evidence_hash) }}</code>
            </span>
          </div>

          <!-- Timeline: what happened during the Run -->
          <section v-if="latest.result.events?.length" class="diagnosis-card">
            <h3 class="text-sm font-semibold text-gray-900">
              {{ t('lensRuns.timelineTitle') }}
            </h3>
            <ol class="mt-4">
              <li
                v-for="(event, index) in latest.result.events"
                :key="`event-${index}`"
                class="relative flex gap-3 pb-5 last:pb-0"
              >
                <span
                  v-if="index < latest.result.events.length - 1"
                  class="absolute bottom-0 left-3 top-6 w-px bg-gray-200"
                />
                <span
                  class="timeline-node"
                  :class="eventNodeClass(event.status)"
                  aria-hidden="true"
                >
                  {{ eventNodeIcon(event.status) }}
                </span>
                <div class="min-w-0 flex-1">
                  <div class="flex flex-wrap items-center gap-2">
                    <p class="text-sm font-medium text-gray-900">
                      {{ event.title }}
                    </p>
                    <span
                      class="rounded-full px-2 py-0.5 text-xs font-semibold"
                      :class="eventStatusClass(event.status)"
                    >
                      {{ eventStatusLabel(event.status) }}
                    </span>
                  </div>
                  <p
                    v-if="event.description"
                    class="mt-1 whitespace-pre-wrap break-words text-xs leading-5 text-gray-600"
                  >
                    {{ event.description }}
                  </p>
                  <EvidenceLinks
                    :refs="event.evidence_refs"
                    @navigate="navigateToEvidence"
                  />
                </div>
              </li>
            </ol>
          </section>

          <!-- Fallback for diagnoses created before the timeline schema -->
          <section
            v-if="
              !latest.result.events?.length && latest.result.findings?.length
            "
            class="diagnosis-card"
          >
            <h3 class="text-sm font-semibold text-gray-900">
              {{ t('lensRuns.findings') }}
            </h3>
            <div class="mt-4 space-y-4">
              <article
                v-for="(finding, index) in latest.result.findings"
                :key="`finding-${index}`"
                class="rounded-lg border border-gray-100 bg-gray-50/40 p-4"
              >
                <div class="flex items-center gap-2">
                  <span :class="kindClass(finding.kind)">
                    {{ kindLabel(finding.kind) }}
                  </span>
                  <span class="text-xs text-gray-400">
                    {{ confidenceText(finding.confidence) }}
                  </span>
                </div>
                <h4 class="mt-2.5 text-sm font-semibold text-gray-900">
                  {{ finding.title }}
                </h4>
                <p
                  class="mt-1.5 whitespace-pre-wrap break-words text-sm leading-6 text-gray-600"
                >
                  {{ finding.statement }}
                </p>
                <EvidenceLinks
                  :refs="finding.evidence_refs"
                  @navigate="navigateToEvidence"
                />
              </article>
            </div>
          </section>

          <section
            v-if="latest.result.recommendations?.length"
            class="rounded-xl border border-emerald-200 bg-emerald-50/50 p-5"
          >
            <h3 class="text-sm font-semibold text-emerald-900">
              {{ t('lensRuns.recommendations') }}
            </h3>
            <div class="mt-3 space-y-3">
              <article
                v-for="(item, index) in latest.result.recommendations"
                :key="`recommendation-${index}`"
              >
                <p class="text-sm font-medium text-emerald-900">
                  {{ item.title }}
                </p>
                <p
                  class="mt-1 whitespace-pre-wrap text-sm leading-6 text-emerald-800"
                >
                  {{ item.action }}
                </p>
                <EvidenceLinks
                  :refs="item.evidence_refs"
                  @navigate="navigateToEvidence"
                />
              </article>
            </div>
          </section>

          <section
            v-if="latest.result.unknowns?.length"
            class="rounded-xl border border-amber-200 bg-amber-50/50 p-5"
          >
            <h3
              class="flex items-center gap-2 text-sm font-semibold text-amber-900"
            >
              <HelpCircle :size="16" aria-hidden="true" />
              {{ t('lensRuns.unknowns') }}
            </h3>
            <ul class="mt-3 space-y-2 text-sm leading-6 text-amber-900">
              <li
                v-for="(item, index) in latest.result.unknowns"
                :key="`unknown-${index}`"
              >
                {{ item.statement }}
                <EvidenceLinks
                  :refs="item.evidence_refs"
                  @navigate="navigateToEvidence"
                />
              </li>
            </ul>
          </section>

          <!-- Deterministic evidence checks -->
          <section v-if="deterministicChecks.length" class="diagnosis-card">
            <h3 class="text-sm font-semibold text-gray-900">
              {{ t('lensRuns.deterministicChecks') }}
            </h3>
            <div class="mt-3 space-y-3">
              <article
                v-for="finding in deterministicChecks"
                :key="finding.key"
                class="rounded-lg bg-gray-50 p-3"
              >
                <div class="flex items-start gap-2">
                  <CheckCircle2
                    :size="16"
                    class="mt-0.5 shrink-0 text-green-600"
                    aria-hidden="true"
                  />
                  <div class="min-w-0">
                    <p class="text-sm font-medium text-gray-900">
                      {{ finding.title }}
                    </p>
                    <p class="mt-1 text-sm leading-6 text-gray-600">
                      {{ finding.statement }}
                    </p>
                    <EvidenceLinks
                      :refs="finding.evidence_refs"
                      @navigate="navigateToEvidence"
                    />
                  </div>
                </div>
              </article>
            </div>
          </section>

          <section
            v-if="latest.turns?.length"
            class="diagnosis-card"
            aria-live="polite"
          >
            <h3 class="text-sm font-semibold text-gray-900">
              {{ t('lensRuns.followUpConversation') }}
            </h3>
            <div class="mt-4 space-y-4">
              <article v-for="turn in latest.turns" :key="turn.uuid">
                <p
                  class="ml-auto max-w-[85%] rounded-xl bg-primary-600 px-4 py-3 text-sm text-white"
                >
                  {{ turn.question }}
                </p>
                <div
                  class="mt-2 max-w-[90%] rounded-xl bg-gray-100 px-4 py-3 text-sm leading-6 text-gray-700"
                >
                  <span v-if="turn.status === 'completed'">
                    {{ turn.answer }}
                  </span>
                  <span
                    v-else-if="turn.status === 'failed'"
                    class="text-red-700"
                  >
                    {{
                      diagnosisFailureLabel(
                        turn.error_code,
                        'lensRuns.followUpFailed'
                      )
                    }}
                  </span>
                  <span v-else class="text-gray-500">
                    {{ t('lensRuns.followUpRunning') }}
                  </span>
                  <EvidenceLinks
                    :refs="turn.evidence_refs"
                    @navigate="navigateToEvidence"
                  />
                </div>
              </article>
            </div>
          </section>
        </template>
      </template>
    </div>

    <p
      v-if="actionError"
      class="diagnosis-banner"
      data-tone="danger"
      role="alert"
    >
      {{ actionError }}
    </p>

    <form
      v-if="!readonly && canGenerate && latest?.status === 'completed'"
      class="diagnosis-card mt-4"
      data-testid="diagnosis-follow-up"
      @submit.prevent="submitFollowUp"
    >
      <label
        for="run-diagnosis-question"
        class="text-xs font-medium text-gray-700"
      >
        {{ t('lensRuns.askAboutRun') }}
      </label>
      <div class="mt-2 flex gap-2">
        <input
          id="run-diagnosis-question"
          v-model="question"
          maxlength="2000"
          class="min-w-0 flex-1 rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-100"
          :placeholder="t('lensRuns.askAboutRunPlaceholder')"
          :disabled="submitting"
        />
        <BaseButton
          type="submit"
          :disabled="!question.trim()"
          :loading="submitting"
          :aria-label="t('lensRuns.sendFollowUp')"
        >
          <Send :size="16" aria-hidden="true" />
          <span class="sr-only">{{ t('lensRuns.sendFollowUp') }}</span>
        </BaseButton>
      </div>
      <p class="mt-2 text-xs text-gray-500">
        {{ t('lensRuns.followUpBoundary') }}
      </p>
    </form>
  </div>
</template>

<script setup>
import {
  AlertTriangle,
  CheckCircle2,
  FileSearch,
  HelpCircle,
  Send,
  Sparkles
} from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  createAdminRunDiagnosticTurn,
  generateAdminRunDiagnosis,
  getAdminRunDiagnostics
} from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { lensRequestErrorCode } from '@/utils/lensNodeErrors'
import { failureCode, runFailureMessage } from '@/utils/runFailureMessages'

import EvidenceLinks from './RunDiagnosisEvidenceLinks.vue'

const props = defineProps({
  runUuid: { type: String, required: true },
  active: { type: Boolean, default: false },
  canGenerate: { type: Boolean, default: true },
  readonly: { type: Boolean, default: false }
})
const emit = defineEmits(['navigate'])
const { t, n } = useI18n()

const diagnostics = ref([])
const loading = ref(false)
const generating = ref(false)
const submitting = ref(false)
const loadFailure = ref(null)
const actionFailure = ref(null)
const loadError = computed(() =>
  loadFailure.value === null
    ? ''
    : diagnosisFailureLabel(loadFailure.value, 'lensRuns.diagnosisLoadFailed')
)
const actionError = computed(() =>
  actionFailure.value === null
    ? ''
    : diagnosisFailureLabel(
        actionFailure.value.code,
        actionFailure.value.fallback
      )
)
const question = ref('')
let pollTimer = null
let requestVersion = 0

const latest = computed(() => diagnostics.value[0] || null)
const deterministicChecks = computed(() => {
  const checks = latest.value?.deterministic_checks
  if (!checks) return []
  const stateKeys = new Map([
    ['done', 'statusDone'],
    ['failed', 'statusFailed'],
    ['cancelled', 'statusCancelled']
  ])
  const outcomeKeys = new Map([
    ['completed', 'statusDone'],
    ['partial', 'statusPartial'],
    ['blocked', 'statusBlocked']
  ])
  const label = (key) =>
    key ? t(`lensRuns.${key}`) : t('common.status.unknown')
  const prefix = 'lensRuns.diagnosisChecks'
  const findings = [
    {
      key: 'terminal',
      title: t(`${prefix}.terminal`),
      statement: t(`${prefix}.terminalDescription`, {
        status: label(stateKeys.get(checks.run_status)),
        outcome: label(outcomeKeys.get(checks.run_outcome))
      }),
      evidence_refs: ['E-RUN']
    }
  ]
  if (checks.negative_feedback === true) {
    findings.push({
      key: 'feedback',
      title: t(`${prefix}.feedback`),
      statement: t(`${prefix}.feedbackDescription`),
      evidence_refs: ['E-RESPONSE']
    })
  }
  if (
    Array.isArray(checks.missing_evidence) &&
    checks.missing_evidence.length
  ) {
    const missing = checks.missing_evidence.map((item) =>
      ['runtime_snapshot', 'model_usage'].includes(item) ? item : 'unknown'
    )
    findings.push({
      key: 'missing',
      title: t(`${prefix}.missing`),
      statement: [...new Set(missing)]
        .map((key) => t(`${prefix}.${key}`))
        .join(' · ')
    })
  }
  return findings
})
const hasSevereFinding = computed(() =>
  ['high', 'critical'].includes(latest.value?.result?.severity)
)
const isPending = computed(() =>
  ['queued', 'running'].includes(latest.value?.status)
)
const isStalePending = computed(() => {
  if (!isPending.value) return false
  const start = latest.value?.started_at || latest.value?.created_at
  if (!start) return false
  return Date.now() - new Date(start).getTime() > 10 * 60 * 1000
})

const diagnosisStages = [
  'queued',
  'deterministic_checks',
  'model_analysis',
  'validating'
]
const stageIndex = computed(() => {
  const idx = diagnosisStages.indexOf(latest.value?.progress?.stage)
  return idx === -1 ? 0 : idx
})
const runningTitle = computed(() =>
  t(
    `lensRuns.diagnosisStageTitles.${diagnosisStages[stageIndex.value]}`,
    t('lensRuns.diagnosisRunning')
  )
)
const progressDetail = computed(() => {
  const progress = latest.value?.progress || {}
  const count = progress.deterministic_findings_count
  if (
    progress.stage === 'model_analysis' &&
    Number.isSafeInteger(count) &&
    count >= 0
  ) {
    return t('lensRuns.diagnosisModelAnalysisDetail', {
      n: n(count)
    })
  }
  return ''
})
const elapsedSeconds = ref(null)
const elapsedText = computed(() =>
  elapsedSeconds.value === null
    ? ''
    : t('lensRuns.diagnosisElapsed', { n: n(elapsedSeconds.value) })
)
let elapsedTimer = null

function stageLabel(stage) {
  return t(`lensRuns.diagnosisStages.${stage}`)
}

function stepStatusClass(index) {
  if (index < stageIndex.value) return 'is-completed'
  if (index === stageIndex.value) return 'is-in_progress'
  return ''
}

function stepStatusIcon(index) {
  if (index < stageIndex.value) return '✓'
  if (index === stageIndex.value) return '●'
  return '○'
}

function stepLabelClass(index) {
  if (index < stageIndex.value) return 'text-xs font-medium text-slate-600'
  if (index === stageIndex.value) return 'text-xs font-semibold text-slate-800'
  return 'text-xs text-slate-400'
}

function updateElapsed() {
  const start = latest.value?.started_at || latest.value?.created_at
  if (!start) {
    elapsedSeconds.value = null
    return
  }
  const seconds = Math.floor((Date.now() - new Date(start).getTime()) / 1000)
  elapsedSeconds.value = Number.isFinite(seconds) ? Math.max(0, seconds) : null
}

function startElapsed() {
  stopElapsed()
  updateElapsed()
  elapsedTimer = window.setInterval(updateElapsed, 1000)
}

function stopElapsed() {
  if (elapsedTimer !== null) {
    window.clearInterval(elapsedTimer)
    elapsedTimer = null
  }
  elapsedSeconds.value = null
}
const hasPendingTurn = computed(() =>
  (latest.value?.turns || []).some((turn) =>
    ['queued', 'running'].includes(turn.status)
  )
)
const diagnosisErrorLabel = computed(() =>
  diagnosisFailureLabel(
    latest.value?.error_code,
    'lensRuns.diagnosisFailedDescription'
  )
)

function diagnosisFailureLabel(error, fallback) {
  const code = failureCode(error)
  if (
    [
      'MODEL_RESPONSE_INVALID',
      'INVALID_EVIDENCE_REFERENCE',
      'MODEL_CALL_FAILED'
    ].includes(code)
  ) {
    return t(`lensRuns.diagnosisErrors.${code}`)
  }
  return runFailureMessage(error, t, t(fallback))
}

async function load({ quiet = false } = {}) {
  if (!props.runUuid) return
  const version = ++requestVersion
  if (!quiet) loading.value = true
  try {
    const result = await getAdminRunDiagnostics(props.runUuid)
    if (version === requestVersion) {
      diagnostics.value = result
      loadFailure.value = null
    }
  } catch (error) {
    if (!quiet && version === requestVersion) {
      loadFailure.value = lensRequestErrorCode(error)
    }
  } finally {
    if (version === requestVersion) loading.value = false
  }
  if (version === requestVersion) schedulePoll()
}

async function generate() {
  if (
    props.readonly ||
    !props.runUuid ||
    !props.canGenerate ||
    generating.value
  )
    return
  const version = ++requestVersion
  generating.value = true
  actionFailure.value = null
  try {
    const diagnostic = await generateAdminRunDiagnosis(props.runUuid)
    if (version === requestVersion) {
      diagnostics.value = [
        diagnostic,
        ...diagnostics.value.filter((item) => item.uuid !== diagnostic.uuid)
      ]
    }
  } catch (error) {
    if (version === requestVersion) {
      actionFailure.value = {
        code: lensRequestErrorCode(error),
        fallback: 'lensRuns.diagnosisFailedDescription'
      }
    }
  } finally {
    if (version === requestVersion) generating.value = false
  }
  if (version === requestVersion) schedulePoll()
}

async function submitFollowUp() {
  const value = question.value.trim()
  if (
    props.readonly ||
    !props.canGenerate ||
    !value ||
    !latest.value ||
    submitting.value
  )
    return
  const version = ++requestVersion
  submitting.value = true
  actionFailure.value = null
  try {
    const turn = await createAdminRunDiagnosticTurn(
      props.runUuid,
      latest.value.uuid,
      value
    )
    if (version === requestVersion) {
      latest.value.turns = [
        ...(latest.value.turns || []).filter((item) => item.uuid !== turn.uuid),
        turn
      ]
      question.value = ''
    }
  } catch (error) {
    if (version === requestVersion) {
      actionFailure.value = {
        code: lensRequestErrorCode(error),
        fallback: 'lensRuns.followUpFailed'
      }
    }
  } finally {
    if (version === requestVersion) submitting.value = false
  }
  if (version === requestVersion) schedulePoll()
}

function schedulePoll() {
  clearPoll()
  if (!props.active || (!isPending.value && !hasPendingTurn.value)) return
  pollTimer = window.setTimeout(() => load({ quiet: true }), 1500)
}

function clearPoll() {
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer)
    pollTimer = null
  }
}

function navigateToEvidence(evidenceRef) {
  emit('navigate', evidenceRef)
}

function shortHash(value) {
  return value ? value.slice(0, 12) : '-'
}

function confidenceText(value) {
  const confidence = Number(value)
  if (!Number.isFinite(confidence)) return t('lensRuns.confidenceUnknown')
  return t('lensRuns.confidence', { value: Math.round(confidence * 100) })
}

function severityLabel(value) {
  return Object.hasOwn(SEVERITY_CLASSES, value)
    ? t(`lensRuns.severity.${value}`)
    : t('common.status.unknown')
}

function kindLabel(value) {
  return ['fact', 'hypothesis'].includes(value)
    ? t(`lensRuns.findingKind.${value}`)
    : t('common.status.unknown')
}

const SEVERITY_CLASSES = {
  low: 'bg-green-100 text-green-800',
  medium: 'bg-amber-100 text-amber-800',
  high: 'bg-orange-100 text-orange-800',
  critical: 'bg-red-100 text-red-800'
}

function severityClass(value) {
  const base = 'rounded-full px-2.5 py-1 text-xs font-semibold'
  const tone = Object.hasOwn(SEVERITY_CLASSES, value)
    ? SEVERITY_CLASSES[value]
    : 'bg-gray-100 text-gray-700'
  return `${base} ${tone}`
}

function kindClass(value) {
  const base = 'rounded-full px-2 py-0.5 text-xs font-semibold'
  return value === 'fact'
    ? `${base} bg-blue-100 text-blue-800`
    : `${base} bg-purple-100 text-purple-800`
}

const EVENT_STATUS_STYLES = {
  ok: {
    icon: '✓',
    node: 'bg-green-100 text-green-700 border-green-300',
    pill: 'bg-green-100 text-green-800'
  },
  failed: {
    icon: '✕',
    node: 'bg-red-100 text-red-700 border-red-300',
    pill: 'bg-red-100 text-red-800'
  },
  recovered: {
    icon: '↻',
    node: 'bg-amber-100 text-amber-700 border-amber-300',
    pill: 'bg-amber-100 text-amber-800'
  },
  unknown: {
    icon: '?',
    node: 'bg-gray-100 text-gray-500 border-gray-300',
    pill: 'bg-gray-100 text-gray-600'
  }
}

function eventStatusLabel(status) {
  const key = Object.hasOwn(EVENT_STATUS_STYLES, status) ? status : 'unknown'
  return t(`lensRuns.timelineEventStatus.${key}`)
}

function eventNodeClass(status) {
  return `timeline-node ${EVENT_STATUS_STYLES[status]?.node || EVENT_STATUS_STYLES.unknown.node}`
}

function eventNodeIcon(status) {
  return EVENT_STATUS_STYLES[status]?.icon || '?'
}

function eventStatusClass(status) {
  return EVENT_STATUS_STYLES[status]?.pill || EVENT_STATUS_STYLES.unknown.pill
}

watch(
  () => [props.runUuid, props.active],
  ([runUuid, active], previous) => {
    const previousRunUuid = previous?.[0]
    if (runUuid !== previousRunUuid) {
      requestVersion += 1
      diagnostics.value = []
      question.value = ''
      loadFailure.value = null
      actionFailure.value = null
    }
    if (active && runUuid) load()
    else clearPoll()
  },
  { immediate: true }
)

watch(
  () => [latest.value?.status, latest.value?.progress],
  () => {
    if (isPending.value) startElapsed()
    else stopElapsed()
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  clearPoll()
  stopElapsed()
})

defineExpose({ generate, load })
</script>

<style scoped>
.diagnosis-panel {
  overflow-wrap: anywhere;
  @apply space-y-4;
}
.diagnosis-card {
  @apply rounded-lg border border-gray-200 bg-white p-4;
}
.diagnosis-banner {
  --notice-color: var(--sl-text-secondary);
  --notice-border: var(--sl-border-default);
  --notice-bg: rgb(var(--sl-bg-selected-rgb));

  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid var(--notice-border);
  border-radius: 8px;
  color: var(--notice-color);
  background: var(--notice-bg);
  font-size: 12.5px;
  line-height: 1.55;
}
.diagnosis-banner[data-tone='danger'] {
  --notice-color: #9e3327;
  --notice-border: rgb(212 80 63 / 22%);
  --notice-bg: #fdeceb;
}
:root[data-theme='dark'] .diagnosis-banner[data-tone='danger'] {
  --notice-color: #f2806f;
  --notice-border: rgb(242 128 111 / 22%);
  --notice-bg: rgb(242 128 111 / 14%);
}
.diagnosis-banner > svg {
  flex: none;
  margin-top: 2px;
}
.diagnosis-banner > div {
  min-width: 0;
}
.diagnosis-banner h3 {
  font-weight: 600;
}
.diagnosis-banner p {
  white-space: pre-wrap;
}
.diagnosis-section {
  display: grid;
  gap: 10px;
}
.diagnosis-section-heading {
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
.diagnosis-section-heading::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.diagnosis-conclusion {
  padding: 12px 14px;
  border-radius: 8px;
  color: var(--sl-text-secondary);
  background: rgb(var(--sl-bg-selected-rgb));
  font-size: 12.5px;
  line-height: 1.65;
  white-space: pre-line;
}
.diagnosis-conclusion strong {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.diagnosis-metadata {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  color: var(--sl-text-muted);
  font-size: 11.5px;
}
.diagnosis-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 28px 16px;
  color: var(--sl-text-primary);
  text-align: center;
}
.diagnosis-empty-icon {
  display: grid;
  width: 38px;
  height: 38px;
  place-items: center;
  border-radius: 10px;
  color: var(--sl-brand-strong);
  background: var(--sl-brand-soft);
}
.diagnosis-empty-title {
  font-size: 14px;
  font-weight: 600;
}
.diagnosis-empty-description {
  margin-top: 4px;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.55;
}
@media (pointer: coarse) {
  .diagnosis-empty button,
  .diagnosis-banner button {
    min-height: 44px;
  }
}
/* Mirrors the chat runtime-progress visual language from Chat.vue so the
   diagnosis progress stays consistent with the user Q&A experience. */
.runtime-progress-live {
  border-color: #d8dce8;
  background: #f8f9fc;
}
.runtime-card-title {
  color: #334155;
  font-weight: 600;
}
.runtime-progress-summary-text {
  min-width: 0;
  color: #64748b;
  font-size: 0.72rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.runtime-plan-step {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  padding: 0.18rem 0;
}
.runtime-plan-status {
  display: inline-flex;
  width: 1rem;
  height: 1rem;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  margin-top: 0.08rem;
  color: #8b8378;
  font-size: 0.75rem;
  font-weight: 700;
  line-height: 1;
}
.runtime-plan-status.is-in_progress {
  width: 0.85rem;
  height: 0.85rem;
  margin: 0.15rem 0.075rem 0;
  border: 2px solid #ead7b4;
  border-top-color: #b7791f;
  border-radius: 9999px;
  color: transparent;
  font-size: 0;
  animation: spin 0.75s linear infinite;
}
.runtime-plan-status.is-completed {
  color: #3f7a5c;
}
.runtime-plan-status.is-failed {
  color: #b64949;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.timeline-node {
  display: inline-flex;
  width: 1.5rem;
  height: 1.5rem;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  margin-top: 0.1rem;
  border: 1px solid;
  border-radius: 9999px;
  font-size: 0.7rem;
  font-weight: 700;
  line-height: 1;
}
</style>
