<template>
  <BaseDrawer
    :show="show"
    :title="t('alertManagement.events.detailsTitle')"
    :subtitle="event?.uuid || ''"
    width="5xl"
    panel-class="alert-event-drawer"
    @close="emit('close')"
  >
    <template #actions>
      <BaseButton
        variant="ghost"
        size="sm"
        :loading="loading"
        :title="t('common.refresh')"
        :aria-label="t('common.refresh')"
        @click="emit('refresh')"
        ><RefreshCw class="h-4 w-4" aria-hidden="true"
      /></BaseButton>
    </template>
    <p
      v-if="error"
      role="alert"
      class="mb-4 rounded-lg border border-danger-200 bg-danger-50 p-3 text-sm text-danger-700"
    >
      {{ error }}
    </p>
    <BaseLoading v-if="loading && !event" />
    <div
      v-if="event"
      class="alert-event-detail min-w-0 text-sm text-theme-secondary"
      :aria-busy="loading"
    >
      <section v-if="diagnosisState" class="event-detail-section">
        <h3>{{ t('alertManagement.diagnosis.title') }}</h3>
        <div class="event-diagnosis-notice">
          <LoaderCircle
            class="event-diagnosis-spinner"
            :size="16"
            aria-hidden="true"
          />
          <span>
            {{ alertDiagnosisStatusLabel(diagnosisState, t) }}
            · {{ t('alertManagement.diagnosis.fallbackHint') }}
          </span>
        </div>
      </section>
      <section v-if="event.subject === 'run'" class="event-detail-section">
        <h3>
          {{ t('alertManagement.events.question') }}
        </h3>
        <p class="event-detail-content whitespace-pre-wrap break-words">
          {{ event.detail?.question || '–' }}
        </p>
      </section>
      <section v-if="event.subject === 'message'" class="event-detail-section">
        <h3 class="break-words">
          {{
            event.detail?.title || t('alertManagement.events.messageContent')
          }}
        </h3>
        <p class="whitespace-pre-wrap break-words">
          {{ event.detail?.body || '–' }}
        </p>
      </section>
      <section
        v-if="event.detail?.error || event.error_message"
        class="event-detail-section"
      >
        <h3>
          {{ t('alertManagement.events.errorInfo') }}
        </h3>
        <p class="event-detail-content whitespace-pre-wrap break-words">
          {{
            alertEventErrorMessage(
              event.detail?.error || event.error_message,
              t
            )
          }}
        </p>
      </section>
      <dl
        v-if="metrics.length"
        class="event-metrics grid grid-cols-2 gap-4 rounded-lg border border-line p-4"
      >
        <div v-for="metric in metrics" :key="metric.label" class="min-w-0">
          <dt class="text-xs leading-4 text-theme-muted">{{ metric.label }}</dt>
          <dd class="mt-1 break-words font-medium text-theme">
            {{ n(metric.value) }}
          </dd>
        </div>
      </dl>
      <section class="event-detail-section">
        <h3>
          {{ t('alertManagement.unified.deliveryDetails') }}
        </h3>
        <p v-if="!event.deliveries?.length" class="text-theme-muted">
          {{ t('alertManagement.events.noDeliveries') }}
        </p>
        <article
          v-for="{ delivery, diagnosisResult } in deliveries"
          :key="delivery.uuid"
          class="event-delivery"
        >
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div class="min-w-0 flex-1">
              <h4 class="break-words font-medium text-theme">
                {{
                  delivery.destination?.name ||
                  notificationTargetLabel(delivery.destination?.channel_type, t)
                }}
              </h4>
              <p class="mt-1 text-xs leading-4 text-theme-muted">
                {{
                  notificationTargetLabel(delivery.destination?.channel_type, t)
                }}
                ·
                {{
                  t('alertManagement.unified.attempts', {
                    count: delivery.attempts
                  })
                }}<span v-if="delivery.phase === 'diagnosis'">
                  · {{ t('alertManagement.diagnosis.supplement') }}</span
                >
              </p>
            </div>
            <AlertStatusBadge
              :status="delivery.status"
              class="event-delivery-status"
              :class="`is-${publicAlertStatus(delivery.status)}`"
            />
          </div>
          <p
            v-if="delivery.destination?.recipients?.length"
            class="break-words"
          >
            {{ delivery.destination.recipients.join(', ') }}
          </p>
          <p v-if="delivery.sent_at" class="text-xs leading-4 text-theme-muted">
            {{ t('alertManagement.events.sentAt') }} ·
            {{ formatDate(delivery.sent_at) }}
          </p>
          <p
            v-else-if="
              delivery.status === 'pending' && delivery.next_attempt_at
            "
            class="text-xs leading-4 text-theme-muted"
          >
            {{ t('alertManagement.events.nextAttemptAt') }} ·
            {{ formatDate(delivery.next_attempt_at) }}
          </p>
          <p
            v-if="delivery.error_message"
            class="whitespace-pre-wrap break-words text-danger-700"
          >
            {{ alertDeliveryErrorMessage(delivery, t) }}
          </p>
          <div
            v-if="delivery.diagnosis"
            class="space-y-2 border-t border-line pt-3"
          >
            <h4 class="font-medium text-theme">
              {{ t('alertManagement.diagnosis.title')
              }}<span class="ml-2 text-xs font-normal text-theme-muted">{{
                alertDiagnosisStatusLabel(delivery.diagnosis.status, t)
              }}</span>
            </h4>
            <p
              v-if="diagnosisResult?.summary"
              class="whitespace-pre-wrap break-words"
            >
              {{ diagnosisResult.summary }}
            </p>
            <p
              v-if="diagnosisResult?.root_cause?.description"
              class="whitespace-pre-wrap break-words"
            >
              {{ diagnosisResult.root_cause.description }}
            </p>
            <ul
              v-if="diagnosisResult?.recommendations?.length"
              class="list-disc space-y-1 pl-5"
            >
              <li
                v-for="(item, index) in diagnosisResult.recommendations"
                :key="index"
                class="whitespace-pre-wrap break-words"
              >
                {{ item.action }}
              </li>
            </ul>
            <p
              v-if="delivery.diagnosis.error_code"
              class="text-xs leading-4 text-theme-muted"
            >
              {{ t('alertManagement.diagnosis.fallbackHint') }}
            </p>
          </div>
        </article>
      </section>
      <section class="event-detail-section event-overview">
        <h3>{{ t('alertManagement.events.eventInfo') }}</h3>
        <div class="space-y-4">
          <div class="flex flex-wrap items-center gap-2">
            <AlertStatusBadge
              :status="displayStatus"
              :compact="displayStatus === 'diagnosing'"
            /><span class="text-xs leading-4 text-theme-muted">{{
              alertSubjectLabel(event.subject, t)
            }}</span>
          </div>
          <dl class="grid gap-4 sm:grid-cols-2">
            <div v-for="field in overview" :key="field.label" class="min-w-0">
              <dt class="text-xs leading-4 text-theme-muted">
                {{ field.label }}
              </dt>
              <dd class="mt-1 whitespace-pre-wrap break-words">
                {{ field.value }}
              </dd>
            </div>
          </dl>
          <p
            v-if="matchedEvents.length"
            class="break-words text-xs leading-4 text-theme-muted"
          >
            {{ matchedEvents.join(' · ') }}
          </p>
        </div>
      </section>
    </div>
    <template #footer>
      <div class="flex flex-wrap gap-2">
        <BaseButton
          v-if="event?.deliveries?.some((item) => item.status === 'failed')"
          variant="outline"
          :loading="retrying"
          class="whitespace-nowrap"
          @click="emit('retry')"
          >{{ t('alertManagement.unified.retry') }}</BaseButton
        >
        <BaseButton
          v-if="event?.run_uuid"
          class="whitespace-nowrap"
          @click="
            router.push({
              name: 'LensRunObservation',
              query: { run: event.run_uuid }
            })
          "
          ><ExternalLink class="h-4 w-4" aria-hidden="true" />{{
            t('alertManagement.events.viewRun')
          }}</BaseButton
        >
        <BaseButton variant="outline" @click="emit('close')">{{
          t('common.close')
        }}</BaseButton>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { ExternalLink, LoaderCircle, RefreshCw } from '@lucide/vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import { notificationTargetLabel } from '@/admin/utils/notificationTargets'
import AlertStatusBadge from './AlertStatusBadge.vue'
import {
  alertDiagnosisResult,
  alertDiagnosisStatusLabel,
  alertDeliveryErrorMessage,
  alertEventErrorMessage,
  alertEventTypeLabel,
  alertMetricValue,
  alertSubjectLabel,
  publicAlertStatus
} from './alertOptions'

const props = defineProps({
  show: Boolean,
  event: { type: Object, default: null },
  loading: Boolean,
  error: { type: String, default: '' },
  retrying: Boolean
})
const emit = defineEmits(['close', 'refresh', 'retry'])
const { n, t } = useI18n()
const router = useRouter()
const deliveries = computed(() =>
  (props.event?.deliveries || []).map((delivery) => ({
    delivery,
    diagnosisResult: alertDiagnosisResult(delivery.diagnosis)
  }))
)
const displayStatus = computed(() =>
  props.event?.has_diagnosing &&
  ['pending', 'dispatched'].includes(props.event.status)
    ? 'diagnosing'
    : props.event?.status
)
const diagnosisState = computed(() => {
  const waiting = (props.event?.deliveries || []).filter(
    (item) => item.status === 'diagnosing'
  )
  if (waiting.some((item) => item.diagnosis?.status === 'running'))
    return 'running'
  return waiting.some((item) => item.diagnosis?.status === 'pending')
    ? 'pending'
    : ''
})
function formatDate(value) {
  return value ? new Date(value).toLocaleString() : '–'
}
const matchedEvents = computed(() => {
  const codes = props.event?.detail?.matched_events
  return Array.isArray(codes)
    ? codes.map((value) => alertEventTypeLabel(value, t, '')).filter(Boolean)
    : []
})
const overview = computed(() => {
  const event = props.event
  if (!event) return []
  const detail = event.detail || {}
  const fields = [
    { label: t('alertManagement.events.rule'), value: event.rule_name || '–' },
    {
      label: t('alertManagement.unified.resourceScope'),
      value:
        detail.assistant_name || detail.datasource_name || detail.topic || '–'
    },
    {
      label: t('alertManagement.events.createdAt'),
      value: formatDate(detail.occurred_at || event.created_at)
    }
  ]
  if (event.subject === 'run') {
    fields.push({
      label: t('alertManagement.events.startedAt'),
      value: formatDate(detail.started_at)
    })
    const username = detail.username || ''
    const name = detail.user_display_name || username || '–'
    fields.push({
      label: t('alertManagement.events.user'),
      value: username && name !== username ? `${name} (${username})` : name
    })
  }
  return fields
})
const metrics = computed(() =>
  [
    ['total_tokens', 'events.tokens'],
    ['rounds', 'events.rounds'],
    ['duration_seconds', 'events.duration'],
    ['failed_files', 'events.failedFiles'],
    ['token_threshold', 'rules.tokenThreshold'],
    ['rounds_threshold', 'rules.roundsThreshold'],
    ['duration_threshold', 'unified.durationThreshold']
  ]
    .map(([key, label]) => ({
      label: t(`alertManagement.${label}`),
      value: alertMetricValue(props.event?.detail?.[key])
    }))
    .filter(({ value }) => value !== null)
)
</script>

<style scoped>
:global(:root:has(.layout-admin) [data-drawer-panel].alert-event-drawer) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}
:global(.alert-event-drawer [data-drawer-header]) {
  min-height: 68px;
  padding: 10px 18px;
}
:global(.alert-event-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.alert-event-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
:global(.alert-event-drawer [data-drawer-footer] [data-ui-button]) {
  border-radius: 8px;
}
.alert-event-detail {
  line-height: 1.5;
}
.event-detail-section,
.event-metrics {
  margin-top: 16px;
}
.event-detail-section:first-child,
.event-metrics:first-child {
  margin-top: 0;
}
.event-detail-section > h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 10px;
  font-weight: 600;
  line-height: 10px;
}
.event-detail-section > h3::after {
  flex: 1;
  border-top: 1px solid var(--sl-border-default);
  content: '';
}
.event-detail-content {
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--sl-bg-hover);
  font-size: 12.5px;
  line-height: 1.65;
}
.event-diagnosis-notice {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--sl-brand-strong) 35%, transparent);
  border-radius: 8px;
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  line-height: 1.55;
}
.event-diagnosis-spinner {
  flex: none;
  margin-top: 2px;
  animation: event-diagnosis-spin 1.2s linear infinite;
}
@keyframes event-diagnosis-spin {
  to {
    transform: rotate(360deg);
  }
}
.event-delivery {
  padding: 8px 0;
  border-bottom: 1px solid var(--sl-border-default);
}
.event-delivery:last-child {
  border-bottom: 0;
}
.event-delivery > p,
.event-delivery > div + div {
  margin-top: 8px;
}
.event-delivery-status {
  padding: 0;
  color: var(--sl-text-muted);
  background: transparent;
}
.event-delivery-status::before {
  width: 7px;
  height: 7px;
  margin-right: 6px;
  border-radius: 50%;
  background: #999ca5;
  content: '';
}
.event-delivery-status.is-sent::before {
  background: #1fa56f;
}
.event-delivery-status.is-failed::before {
  background: #d4503f;
}
.event-delivery-status.is-pending::before,
.event-delivery-status.is-diagnosing::before,
.event-delivery-status.is-dispatched::before {
  background: #7f98f8;
}
@media (prefers-reduced-motion: reduce) {
  .event-diagnosis-spinner {
    animation: none;
  }
}
</style>
