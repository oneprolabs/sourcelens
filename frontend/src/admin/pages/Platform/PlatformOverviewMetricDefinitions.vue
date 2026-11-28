<template>
  <section
    v-if="rows.length"
    class="metric-definitions admin-metric-definitions"
  >
    <header>
      <h2 id="platform-metric-title">
        {{ t('platformOverview.metrics.title') }}
      </h2>
      <p>{{ t('platformOverview.metrics.subtitle') }}</p>
    </header>
    <table role="table" aria-labelledby="platform-metric-title">
      <thead role="rowgroup">
        <tr role="row">
          <th scope="col" role="columnheader">
            {{ t('platformOverview.metrics.metric') }}
          </th>
          <th scope="col" role="columnheader">
            {{ t('platformOverview.metrics.definition') }}
          </th>
          <th scope="col" role="columnheader">
            {{ t('platformOverview.metrics.source') }}
          </th>
          <th scope="col" role="columnheader">
            {{ t('platformOverview.metrics.status') }}
          </th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        <tr v-for="row in rows" :key="row.key" role="row">
          <th scope="row" role="rowheader">
            {{ t(`platformOverview.metrics.${row.key}.name`) }}
          </th>
          <td role="cell">
            {{ t(`platformOverview.metrics.${row.key}.definition`) }}
          </td>
          <td class="admin-metric-source" role="cell">
            {{ t(`platformOverview.metrics.${row.key}.source`) }}
          </td>
          <td role="cell">
            <span class="admin-metric-status">
              {{ t('platformOverview.metrics.included') }}
            </span>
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
