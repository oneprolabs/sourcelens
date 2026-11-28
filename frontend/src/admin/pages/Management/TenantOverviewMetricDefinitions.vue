<template>
  <section class="tenant-overview-panel tenant-overview-metrics">
    <header class="tenant-panel-heading">
      <div>
        <h2 id="tenant-metric-title">
          {{ t('platformOverview.metrics.title') }}
        </h2>
        <p>{{ t('tenantOverview.metrics.subtitle') }}</p>
      </div>
    </header>
    <div class="tenant-metric-body">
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
            <td class="tenant-metric-source" role="cell">
              {{ t(`tenantOverview.metrics.${metric.key}.source`) }}
            </td>
            <td class="tenant-metric-status" role="cell">
              {{ t('platformOverview.metrics.included') }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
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
.tenant-overview-metrics {
  background: var(--sl-bg-surface);
}
.tenant-metric-body {
  padding: 4px 16px 14px;
}
.tenant-metric-body table {
  width: 100%;
  text-align: start;
}
.tenant-metric-body table,
.tenant-metric-body thead,
.tenant-metric-body tbody {
  display: block;
}
.tenant-metric-body tr {
  display: grid;
  grid-template-columns: minmax(0, 13fr) minmax(0, 18fr) minmax(0, 16fr) 110px;
  align-items: center;
  gap: 14px;
  padding: 9px 0;
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.tenant-metric-body thead tr {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.375;
}
.tenant-metric-body tbody tr {
  border-top: 1px solid var(--sl-border-default);
}
.tenant-metric-body th,
.tenant-metric-body td {
  padding: 0;
  text-align: start;
}
.tenant-metric-body th {
  font-weight: 600;
}
.tenant-metric-source {
  color: var(--sl-text-muted);
}
.tenant-metric-status::before {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-inline-end: 5px;
  border-radius: 50%;
  background: var(--sl-success);
  vertical-align: 1px;
  content: '';
}
@media (max-width: 820px) {
  .tenant-metric-body thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
  .tenant-metric-body tr {
    grid-template-columns: minmax(0, 1fr);
    gap: 4px;
  }
  .tenant-metric-body tbody tr:first-child {
    border-top: 0;
  }
}
</style>
