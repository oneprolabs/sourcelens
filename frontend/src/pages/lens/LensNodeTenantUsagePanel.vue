<template>
  <section class="tenant-usage" data-testid="lensnode-tenant-usage-panel">
    <h3>{{ t('lensAdmin.detail.tenantUsageTitle') }}</h3>
    <div v-if="loading" class="space-y-2" aria-busy="true">
      <div
        v-for="item in 4"
        :key="item"
        class="h-10 animate-pulse rounded-lg bg-surface-sunken"
      />
    </div>
    <div
      v-else-if="error"
      class="rounded-lg border border-danger-200 bg-danger-50 px-3 py-3 text-sm text-danger-700"
    >
      <p>{{ t('lensAdmin.detail.tenantUsageLoadFailed') }}</p>
      <BaseButton class="mt-2" variant="outline" size="sm" @click="load">
        {{ t('common.retry') }}
      </BaseButton>
    </div>
    <p v-else-if="kind === 'pending' || !rows.length" class="detail-empty">
      {{ t('lensAdmin.detail.tenantUsageEmpty') }}
    </p>
    <template v-else>
      <div class="tenant-usage-table-wrap">
        <table class="tenant-usage-table" role="table">
          <thead role="rowgroup">
            <tr role="row">
              <th role="columnheader">
                {{ t('lensAdmin.detail.tenantColumn') }}
              </th>
              <th role="columnheader">
                {{ t('lensAdmin.detail.assistantColumn') }}
              </th>
              <th role="columnheader">
                {{ t('lensAdmin.detail.workloadColumn') }}
              </th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            <tr v-for="tenant in rows" :key="tenant.uuid" role="row">
              <td role="cell" :title="tenant.name">{{ tenant.name }}</td>
              <td role="cell">{{ tenant.assistant_count }}</td>
              <td role="cell">
                {{ tenant.active_run_count }} / {{ tenant.queued_run_count }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div
        v-if="totalPages > 1"
        class="flex items-center justify-between gap-3 text-xs text-ink-500"
      >
        <span>{{
          t('common.pagination.page', { current: page, total: totalPages })
        }}</span>
        <div class="flex gap-1">
          <BaseButton
            variant="ghost"
            size="sm"
            :disabled="page <= 1"
            @click="changePage(page - 1)"
          >
            {{ t('common.pagination.previous') }}
          </BaseButton>
          <BaseButton
            variant="ghost"
            size="sm"
            :disabled="page >= totalPages"
            @click="changePage(page + 1)"
          >
            {{ t('common.pagination.next') }}
          </BaseButton>
        </div>
      </div>
      <p class="tenant-usage-hint">
        {{ t('lensAdmin.detail.tenantUsagePrivacy') }}
      </p>
    </template>
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getLensNodeUsage } from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'

const props = defineProps({ node: { type: Object, required: true } })
const emit = defineEmits(['count'])
const { t } = useI18n()
const loading = ref(false)
const error = ref(false)
const kind = ref('shared')
const rows = ref([])
const total = ref(0)
const page = ref(1)
let requestVersion = 0
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / 20)))

async function load() {
  const version = ++requestVersion
  loading.value = true
  error.value = false
  try {
    const payload = await getLensNodeUsage(props.node.uuid, page.value)
    if (version !== requestVersion) return
    kind.value = payload?.kind || 'shared'
    rows.value = payload?.results || []
    total.value = Number(payload?.count || 0)
    emit('count', total.value)
  } catch (err) {
    if (version === requestVersion) {
      if (page.value > 1 && err?.response?.status === 404) {
        page.value = 1
        return await load()
      }
      error.value = true
      rows.value = []
      total.value = 0
      emit('count', null)
    }
  } finally {
    if (version === requestVersion) loading.value = false
  }
}

function changePage(nextPage) {
  if (nextPage < 1 || nextPage > totalPages.value || nextPage === page.value)
    return
  page.value = nextPage
  load()
}

watch(
  () => props.node.uuid,
  () => {
    page.value = 1
    load()
  }
)
onMounted(load)
onUnmounted(() => {
  requestVersion += 1
})
</script>

<style scoped>
.tenant-usage {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.tenant-usage h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 1;
  text-transform: uppercase;
}
.tenant-usage h3::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.tenant-usage-table-wrap {
  min-width: 0;
}
.tenant-usage-table,
.tenant-usage-table thead,
.tenant-usage-table tbody {
  display: grid;
  gap: 10px;
}
.tenant-usage-table {
  width: 100%;
  font-size: 12.5px;
  line-height: 1.4;
}
.tenant-usage-table tr {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
  padding: 10px 0;
}
.tenant-usage-table tbody tr {
  border-top: 1px solid var(--sl-border-soft);
}
.tenant-usage-table th {
  padding: 0;
  color: var(--sl-text-muted);
  font-weight: 400;
  text-align: left;
  overflow-wrap: anywhere;
}
.tenant-usage-table td {
  min-width: 0;
  padding: 0;
  font-weight: 400;
  overflow-wrap: anywhere;
}
.tenant-usage-table td:first-child {
  color: var(--sl-text-primary);
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.4;
}
.tenant-usage-table td:not(:first-child) {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 11.5px;
  color: var(--sl-text-muted);
  line-height: 1.4;
}
@media (min-width: 821px) {
  .tenant-usage-table td:not(:first-child) {
    font-size: 13px;
  }
}
.tenant-usage-hint {
  margin-top: 8px;
  color: var(--sl-text-subtle);
  font-size: 11.5px;
  line-height: 1.5;
}
.detail-empty {
  @apply rounded-lg border border-line bg-surface-sunken px-3 py-4 text-sm text-ink-500;
}
</style>
