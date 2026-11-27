<template>
  <section v-if="rows.length" class="metric-definitions">
    <header>
      <h2>{{ t('platformOverview.metrics.title') }}</h2>
      <p>{{ t('platformOverview.metrics.subtitle') }}</p>
    </header>
    <table>
      <thead>
        <tr>
          <th scope="col">{{ t('platformOverview.metrics.metric') }}</th>
          <th scope="col">{{ t('platformOverview.metrics.definition') }}</th>
          <th scope="col">{{ t('platformOverview.metrics.source') }}</th>
          <th scope="col">{{ t('platformOverview.metrics.status') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.key">
          <th scope="row">
            {{ t(`platformOverview.metrics.${row.key}.name`) }}
          </th>
          <td>{{ t(`platformOverview.metrics.${row.key}.definition`) }}</td>
          <td class="metric-source">
            {{ t(`platformOverview.metrics.${row.key}.source`) }}
          </td>
          <td class="metric-status">
            <span aria-hidden="true"></span
            >{{ t('platformOverview.metrics.included') }}
          </td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({ overview: { type: Object, required: true } })
const { t } = useI18n()
const definitions = [
  {
    key: 'tenants',
    fields: [
      'tenant_count',
      'active_tenant_count',
      'pending_tenant_count',
      'suspended_tenant_count'
    ]
  },
  { key: 'questions', fields: ['run_count_7d', 'question_series_30d'] },
  { key: 'ranking', fields: ['top_tenants_7d'] },
  { key: 'tokens', fields: ['tokens_7d', 'model_usage_7d'] },
  { key: 'costs', fields: ['costs_7d', 'unpriced_calls_7d'] },
  { key: 'nodes', fields: ['node_online_count', 'node_total_count'] },
  { key: 'attention', fields: ['attention'] }
]
const rows = computed(() =>
  definitions.filter(
    (row) =>
      row.fields.every((field) => props.overview[field] != null) &&
      (row.key !== 'attention' ||
        [
          'offline_node_count',
          'notification_failure_count_7d',
          'stale_pending_tenant_count'
        ].every((field) => props.overview.attention[field] != null))
  )
)
</script>

<style scoped>
.metric-definitions {
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.metric-definitions header {
  padding: 12px 16px;
  border-bottom: 1px solid var(--sl-border-default);
}
.metric-definitions h2 {
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
}
.metric-definitions header p {
  color: var(--sl-text-muted);
  font-size: 11px;
}
.metric-definitions table {
  width: calc(100% - 32px);
  margin: 0 16px 12px;
  border-collapse: collapse;
  table-layout: fixed;
  text-align: left;
}
.metric-definitions th,
.metric-definitions td {
  padding: 10px 12px 10px 0;
  border-bottom: 1px solid var(--sl-border-default);
  color: var(--sl-text-primary);
  font-size: 12px;
  line-height: 1.4;
  overflow-wrap: anywhere;
  vertical-align: top;
}
.metric-definitions thead th {
  color: var(--sl-text-muted);
  font-weight: 400;
}
.metric-definitions thead th:nth-child(1) {
  width: 25%;
}
.metric-definitions thead th:nth-child(2) {
  width: 34%;
}
.metric-definitions thead th:nth-child(3) {
  width: 31%;
}
.metric-definitions thead th:nth-child(4) {
  width: 10%;
}
.metric-definitions tbody th {
  font-weight: 600;
}
.metric-definitions .metric-source {
  color: var(--sl-text-muted);
}
.metric-status {
  white-space: nowrap;
}
.metric-status span {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 6px;
  border-radius: 50%;
  background: #1fa56f;
  vertical-align: 1px;
}
@media (max-width: 767px) {
  .metric-definitions thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
  }
  .metric-definitions tbody,
  .metric-definitions tr,
  .metric-definitions tbody th,
  .metric-definitions td {
    display: block;
  }
  .metric-definitions tr {
    padding: 10px 0;
    border-bottom: 1px solid var(--sl-border-default);
  }
  .metric-definitions tbody th,
  .metric-definitions td {
    padding: 2px 0;
    border: 0;
  }
}
</style>
