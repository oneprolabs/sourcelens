<template>
  <section class="usage-attempt-history" :aria-busy="loading">
    <div v-if="record.result === 'transferred'" class="usage-transfer-banner">
      <RefreshCw :size="16" aria-hidden="true" />
      <p>
        <strong>{{
          t(
            selected?.reason === 'empty_response'
              ? 'llm.usage.emptyTransfer'
              : 'llm.usage.transferTitle'
          )
        }}</strong>
        <span
          v-if="predecessor && predecessor.model !== record.model"
          class="usage-transfer-models"
        >
          {{ predecessor.model }} → {{ record.model }}
        </span>
        <span v-else class="usage-transfer-models">{{ record.model }}</span>
      </p>
    </div>

    <h3 class="usage-attempt-heading">{{ t('llm.usage.attemptChain') }}</h3>
    <p v-if="history?.primary_skipped" class="usage-attempt-note">
      {{ t('llm.usage.primarySkipped') }}
    </p>
    <p
      v-if="loading || failed || history?.incomplete"
      class="usage-attempt-note"
      role="status"
    >
      {{
        t(
          loading
            ? 'llm.usage.attemptsLoading'
            : failed
              ? 'llm.usage.attemptsUnavailable'
              : 'llm.usage.attemptsIncomplete'
        )
      }}
    </p>
    <ol v-if="attempts.length" class="usage-attempts">
      <li v-for="attempt in attempts" :key="attempt.id">
        <span class="usage-attempt-icon" :class="outcome(attempt)">
          <Check
            v-if="outcome(attempt) === 'succeeded'"
            :size="12"
            aria-hidden="true"
          />
          <X v-else :size="12" aria-hidden="true" />
        </span>
        <div>
          <b>{{ attempt.model || '–' }}</b>
          <span class="usage-attempt-caption">
            {{ t(`llm.usage.${outcome(attempt)}`) }}
            <template v-if="attempt.retry">
              · {{ t('llm.usage.providerRetry') }}</template
            >
            <template v-if="attempt.latency_sec != null">
              · {{ formatLatency(attempt.latency_sec) }}</template
            >
          </span>
        </div>
      </li>
    </ol>
  </section>
</template>

<script setup>
import { Check, RefreshCw, X } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { llmAdminApi } from '@/admin/api'

const props = defineProps({
  record: { type: Object, required: true },
  formatLatency: { type: Function, required: true }
})
const { t } = useI18n()
const loading = ref(true)
const failed = ref(false)
const history = ref(null)
const attempts = computed(() => history.value?.attempts || [])
const selected = computed(() =>
  attempts.value.find((attempt) => attempt.id === props.record.id)
)
const predecessor = computed(() =>
  attempts.value.reduce(
    (last, attempt) =>
      attempt.index === selected.value?.index - 1 && !attempt.retry
        ? attempt
        : last,
    null
  )
)

function outcome(attempt) {
  if (attempt.empty_response) return 'emptyResponse'
  return attempt.success ? 'succeeded' : 'failed'
}

onMounted(async () => {
  try {
    history.value = await llmAdminApi.getUsageAttempts(props.record.id)
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.usage-attempt-history {
  --transfer-accent: #c27a0a;
  --transfer-text: #8a5400;
  --transfer-bg: #fff4de;
  --attempt-good: #16855a;
  --attempt-good-bg: #e6f7ef;
  --attempt-bad: #b74230;
  --attempt-bad-bg: #fdeceb;
}

:global(:root[data-theme='dark']) .usage-attempt-history {
  --transfer-accent: #efb04c;
  --transfer-text: #efb04c;
  --transfer-bg: rgb(239 176 76 / 14%);
  --attempt-good: #49d39a;
  --attempt-good-bg: rgb(73 211 154 / 14%);
  --attempt-bad: #f2806f;
  --attempt-bad-bg: rgb(242 128 111 / 14%);
}

.usage-transfer-banner {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  margin-bottom: 14px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--transfer-accent) 22%, transparent);
  border-radius: 8px;
  background: var(--transfer-bg);
  color: var(--transfer-text);
  font-size: 12.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.usage-transfer-banner svg {
  flex: none;
  margin-top: 2px;
}
.usage-transfer-banner strong {
  margin-inline-end: 6px;
  font-weight: 600;
}
.usage-transfer-models {
  font-family: ui-monospace, monospace;
}
.usage-attempt-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-muted);
  font:
    600 10px/1 ui-monospace,
    monospace;
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.usage-attempt-heading::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.usage-attempts li {
  position: relative;
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr);
  gap: 10px;
  padding-bottom: 14px;
  overflow-wrap: anywhere;
}
.usage-attempts li:not(:last-child)::before {
  position: absolute;
  inset-block: 22px 0;
  inset-inline-start: 10.5px;
  width: 1px;
  background: var(--sl-border-strong);
  content: '';
}
.usage-attempt-icon {
  display: grid;
  width: 22px;
  height: 22px;
  place-items: center;
  border-radius: 50%;
  background: var(--attempt-bad-bg);
  color: var(--attempt-bad);
}
.usage-attempt-icon.succeeded {
  background: var(--attempt-good-bg);
  color: var(--attempt-good);
}
.usage-attempts b {
  display: block;
  color: var(--sl-text-primary);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.6;
}
.usage-attempt-caption,
.usage-attempt-note {
  display: block;
  color: var(--sl-text-secondary);
  font-size: 11.5px;
  line-height: 1.5;
}
</style>
