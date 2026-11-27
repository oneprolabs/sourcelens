<template>
  <div
    v-if="summary && (summary.expiring_soon || summary.unused)"
    class="api-key-risk-summary"
    role="status"
  >
    <Clock3 :size="16" aria-hidden="true" />
    <div>
      <p v-if="summary.expiring_soon">
        {{
          t('management.apiKeyInsights.expiringSummary', {
            count: summary.expiring_soon
          })
        }}
      </p>
      <p v-if="summary.unused">
        {{
          t('management.apiKeyInsights.unusedSummary', {
            count: summary.unused
          })
        }}
      </p>
      <p>{{ t('management.apiKeyInsights.riskAdvice') }}</p>
    </div>
  </div>
</template>

<script setup>
import { Clock3 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

defineProps({ summary: { type: Object, default: null } })
const { t } = useI18n()
</script>

<style scoped>
.api-key-risk-summary {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(194 122 10 / 22%);
  border-radius: 14px;
  background: #fff4de;
  color: #c27a0a;
  font-size: 12.5px;
  line-height: 1.55;
}

.api-key-risk-summary > svg {
  flex-shrink: 0;
  margin-top: 2px;
}

.api-key-risk-summary p {
  display: inline;
  margin: 0;
}

.api-key-risk-summary p + p {
  margin-left: 4px;
}

.api-key-risk-summary p:not(:last-child) {
  font-weight: 600;
}

:global(:root[data-theme='dark'] .api-key-risk-summary) {
  border-color: rgb(239 176 76 / 30%);
  background: rgb(239 176 76 / 12%);
  color: #efb04c;
}
</style>
