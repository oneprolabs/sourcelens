<template>
  <section class="admin-metric-definitions tenant-overview-metrics">
    <header>
      <div>
        <h2 id="tenant-metric-title">
          {{ t('platformOverview.metrics.title') }}
        </h2>
        <p>{{ t('tenantOverview.metrics.subtitle') }}</p>
      </div>
    </header>
    <table role="table" aria-labelledby="tenant-metric-title">
      <thead role="rowgroup">
        <tr role="row">
          <th
            v-for="column in columns"
            :key="column"
            scope="col"
            role="columnheader"
          >
            {{ t(`platformOverview.metrics.${column}`) }}
          </th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        <tr v-for="metric in metrics" :key="metric.key" role="row">
          <th scope="row" role="rowheader">{{ t(metric.label) }}</th>
          <td role="cell">
            {{ t(`tenantOverview.metrics.${metric.key}.definition`) }}
          </td>
          <td class="admin-metric-source" role="cell">
            {{ t(`tenantOverview.metrics.${metric.key}.source`) }}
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
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const columns = ['metric', 'definition', 'source', 'status']
const metrics = [
  { key: 'members', label: 'tenantOverview.members' },
  { key: 'assistants', label: 'tenantSetup.assistant' },
  { key: 'sources', label: 'tenantSetup.datasource' },
  { key: 'questions', label: 'tenantOverview.questions' },
  { key: 'sourceHealth', label: 'tenantOverview.sourceHealth' }
]
</script>

<style scoped>
.tenant-overview-metrics tbody th {
  font-weight: 700;
}
.tenant-overview-metrics .admin-metric-status {
  display: inline-flex;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}
@media (max-width: 820px) {
  .tenant-overview-metrics .admin-metric-status {
    font-size: 12px;
  }
}
</style>
