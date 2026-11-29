<template>
  <AdminLayout>
    <div class="admin-list-page platform-audit-page">
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('management.platformAuditTitle') }}
            <span
              v-if="!loading && !error && totalCount"
              class="admin-heading-count"
              >{{ totalCount }}</span
            >
          </h1>
          <p>{{ t('management.platformAuditSubtitle') }}</p>
        </div>
        <BaseButton
          variant="outline"
          size="sm"
          :loading="exporting"
          :disabled="!canExport"
          @click="exportCsv"
          ><Download :size="14" aria-hidden="true" />{{
            t('common.export')
          }}</BaseButton
        >
      </header>
      <div v-if="error" class="platform-audit-load-error">
        <ListResultState error :error-message="error" @retry="fetchAudit" />
      </div>
      <section v-else class="admin-list-panel" :aria-busy="loading">
        <form
          v-if="
            loading || totalCount || rows.length || hasFilters || searchInput
          "
          class="admin-list-toolbar platform-audit-toolbar"
          @submit.prevent="applyFilters"
        >
          <div
            class="admin-toolbar-search platform-list-search platform-list-search-compact"
          >
            <Search :size="14" aria-hidden="true" /><input
              ref="searchField"
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('management.auditSearch')"
              @input="queueSearch"
              @keydown.enter.prevent="applyFilters"
            /><button
              v-if="searchInput"
              type="button"
              class="platform-list-search-clear"
              :aria-label="t('lensAdmin.datasourceSearch.clear')"
              @click="clearSearch"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
          <BaseSelect
            v-model="actionFilter"
            class="admin-filter-chip platform-audit-select"
            :class="{ 'is-set': actionFilter }"
            :full-width="false"
            :menu-min-width="260"
            :aria-label="t('management.auditType')"
            @update:model-value="applyFilters"
          >
            <template #selected="{ option }">
              <span class="admin-filter-label">
                <Plus v-if="!actionFilter" :size="12" aria-hidden="true" />
                {{ t('management.auditType')
                }}<template v-if="actionFilter">：{{ option?.label }}</template>
              </span>
            </template>
            <template #option="{ option }">
              <span class="audit-option-label">{{ option.label }}</span>
            </template>
            <option value="">{{ t('management.auditAllTypes') }}</option>
            <option value="delegation">
              {{ t('management.auditTypes.delegation') }}
            </option>
            <option value="member">
              {{ t('management.auditTypes.member') }}
            </option>
            <option value="api_key">
              {{ t('management.auditTypes.api_key') }}
            </option>
            <option value="tenant">
              {{ t('management.auditTypes.tenant') }}
            </option>
            <option value="catalog">
              {{ t('catalog.officialDirectory') }}
            </option>
            <option value="node">
              {{ t('lensAdmin.pages.lensnodes.title') }}
            </option>
            <option value="notification_channel.">
              {{ t('notificationManagement.channels.title') }}
            </option>
            <option value="notification_rule.">
              {{ t('alertManagement.rules.title') }}
            </option>
            <option value="notification_event.">
              {{ t('alertManagement.events.title') }}
            </option>
            <option value="notification_message.">
              {{ t('alertManagement.messages.title') }}
            </option>
            <option value="notification_config.">
              {{ t('notificationManagement.settings.title') }}
            </option>
            <option value="task.">
              {{ t('taskManagement.list.title') }}
            </option>
            <option value="task_config.">
              {{ t('taskManagement.settings.title') }}
            </option>
            <option value="global_setting">
              {{ t('lensAdmin.pages.settings.title') }}
            </option>
            <option value="llm_config.">{{ t('llm.config.title') }}</option>
            <option value="metering_config.">
              {{ t('llm.dataSettings.title') }}
            </option>
          </BaseSelect>
          <BaseSelect
            v-model="tenantFilter"
            class="admin-filter-chip platform-audit-select platform-audit-tenant-select"
            :class="{ 'is-set': tenantFilter }"
            :full-width="false"
            :menu-min-width="260"
            :aria-label="t('management.platformTenant')"
            :title="
              tenants.find((tenant) => tenant.uuid === tenantFilter)?.name
            "
            @update:model-value="applyFilters"
          >
            <template #selected="{ option }">
              <span class="admin-filter-label">
                <Plus v-if="!tenantFilter" :size="12" aria-hidden="true" />
                {{ t('management.platformTenant')
                }}<template v-if="tenantFilter">：{{ option?.label }}</template>
              </span>
            </template>
            <template #option="{ option }">
              <span class="audit-option-label">{{ option.label }}</span>
            </template>
            <option value="">{{ t('management.auditAllTenants') }}</option>
            <option
              v-for="tenant in tenants"
              :key="tenant.uuid"
              :value="tenant.uuid"
            >
              {{ tenant.name }}
            </option>
          </BaseSelect>
          <BaseSelect
            v-model="resultFilter"
            class="admin-filter-chip platform-audit-select"
            :class="{ 'is-set': resultFilter }"
            :full-width="false"
            :menu-min-width="152"
            :aria-label="t('management.auditResult')"
            @update:model-value="applyFilters"
          >
            <template #selected="{ option }">
              <span class="admin-filter-label">
                <Plus v-if="!resultFilter" :size="12" aria-hidden="true" />
                {{ t('management.auditResult')
                }}<template v-if="resultFilter">：{{ option?.label }}</template>
              </span>
            </template>
            <option value="">{{ t('management.auditAllResults') }}</option>
            <option value="success">{{ t('management.auditSuccess') }}</option>
            <option value="denied">{{ t('management.auditDenied') }}</option>
            <option value="failed">{{ t('management.auditFailed') }}</option>
          </BaseSelect>
          <BaseButton
            v-if="hasFilters || searchInput"
            size="sm"
            type="button"
            variant="ghost"
            @click="resetFilters"
            >{{ t('management.memberClearFilters') }}</BaseButton
          >
        </form>
        <BaseLoading v-if="loading && !rows.length" />
        <template v-else>
          <div
            v-if="rows.length"
            class="platform-audit-table-wrap"
            role="region"
            :aria-label="t('management.platformAuditTitle')"
            tabindex="0"
          >
            <table class="platform-audit-table">
              <colgroup>
                <col class="audit-time-column" />
                <col class="audit-type-column" />
                <col />
                <col class="audit-tenant-column" />
                <col class="audit-actor-column audit-narrow-hidden" />
                <col class="audit-result-column" />
                <col class="audit-actions-column" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">{{ t('management.auditTime') }}</th>
                  <th scope="col">{{ t('management.auditType') }}</th>
                  <th scope="col">{{ t('management.auditAction') }}</th>
                  <th scope="col">{{ t('management.platformTenant') }}</th>
                  <th scope="col" class="audit-narrow-hidden">
                    {{ t('management.auditActor') }}
                  </th>
                  <th scope="col">{{ t('management.auditResult') }}</th>
                  <th scope="col">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in rows"
                  :key="row.uuid"
                  @click="openDetail(row)"
                >
                  <td
                    :data-label="t('management.auditTime')"
                    :title="formatDate(row.created_at)"
                  >
                    {{ formatAuditTableDate(row.created_at) }}
                  </td>
                  <td :data-label="t('management.auditType')">
                    <span
                      class="audit-type"
                      :class="'is-' + auditType(row.action)"
                      :title="auditTypeLabel(row.action)"
                      >{{ auditTypeLabel(row.action) }}</span
                    >
                  </td>
                  <td
                    :data-label="t('management.auditAction')"
                    class="audit-action"
                  >
                    <button
                      type="button"
                      class="audit-detail-button"
                      :aria-label="
                        t('management.auditViewDetail') +
                        ' — ' +
                        actionLabel(row.action) +
                        ' — ' +
                        formatDate(row.created_at)
                      "
                      @click.stop="openDetail(row)"
                    >
                      <span class="audit-action-name">{{
                        actionLabel(row.action)
                      }}</span>
                      <small class="audit-resource" :title="resourceLabel(row)">
                        {{ resourceLabel(row) }}
                      </small>
                    </button>
                  </td>
                  <td
                    :data-label="t('management.platformTenant')"
                    class="audit-mobile-hidden audit-context"
                    :title="row.tenant?.name"
                  >
                    {{ row.tenant?.name || '—' }}
                  </td>
                  <td
                    :data-label="t('management.auditActor')"
                    class="audit-mobile-hidden audit-narrow-hidden audit-context audit-actor"
                    :title="row.actor"
                  >
                    {{ row.actor }}
                  </td>
                  <td
                    :data-label="t('management.auditResult')"
                    class="audit-result-cell"
                  >
                    <span
                      class="audit-result"
                      :class="resultClass(row.result)"
                      >{{ resultLabel(row.result) }}</span
                    >
                  </td>
                  <td class="audit-actions" @click.stop>
                    <RowActionMenu
                      compact
                      mobile-sheet
                      prototype-desktop
                      :label="
                        t('common.moreActions') +
                        ' — ' +
                        actionLabel(row.action) +
                        ' — ' +
                        formatDate(row.created_at)
                      "
                      :actions="[
                        {
                          key: 'detail',
                          label: t('management.auditViewDetail'),
                          icon: Eye
                        }
                      ]"
                      @select="openDetail(row)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div
            v-else-if="hasFilters"
            class="platform-audit-empty"
            role="status"
          >
            <span class="platform-audit-empty-icon" aria-hidden="true"
              ><Search :size="22"
            /></span>
            <strong>{{ t('management.memberNoResults') }}</strong>
            <p>
              {{
                search
                  ? t('management.auditNoResultsSearch', { query: search })
                  : t('management.auditNoResults')
              }}
            </p>
            <BaseButton size="sm" variant="outline" @click="resetFilters">
              {{ t('management.memberClearFilters') }}
            </BaseButton>
          </div>
          <div v-else class="platform-audit-empty" role="status">
            <span class="platform-audit-empty-icon" aria-hidden="true"
              ><List :size="22"
            /></span>
            <strong>{{ t('management.auditNoRecords') }}</strong>
            <p>{{ t('management.auditEmptyDescription') }}</p>
          </div>
          <PaginationBar
            v-if="totalCount"
            prototype
            numbered
            v-model:page-size="pageSize"
            :current-page="currentPage"
            :total="totalCount"
            @page-size-change="handlePageSizeChange"
            @update:current-page="goToPage"
          />
        </template>
      </section>
      <BaseDrawer
        :show="!!selected"
        :title="selected ? actionLabel(selected.action) : ''"
        :subtitle="selected ? formatDate(selected.created_at) : ''"
        width="5xl"
        panel-class="platform-audit-drawer"
        @close="selected = null"
      >
        <div v-if="selected" class="audit-detail">
          <h3>{{ t('management.auditRecord') }}</h3>
          <dl>
            <div>
              <dt>{{ t('management.auditType') }}</dt>
              <dd>{{ auditTypeLabel(selected.action) }}</dd>
            </div>
            <div>
              <dt>{{ t('management.auditAction') }}</dt>
              <dd>{{ actionLabel(selected.action) }}</dd>
            </div>
            <div>
              <dt>{{ t('management.auditResource') }}</dt>
              <dd>{{ resourceLabel(selected) }}</dd>
            </div>
            <div>
              <dt>{{ t('management.platformTenant') }}</dt>
              <dd>{{ selected.tenant?.name || '—' }}</dd>
            </div>
            <div>
              <dt>{{ t('management.auditActor') }}</dt>
              <dd>{{ selected.actor || '—' }}</dd>
            </div>
            <div>
              <dt>{{ t('management.auditIp') }}</dt>
              <dd>{{ selected.ip_address || '—' }}</dd>
            </div>
            <div>
              <dt>{{ t('management.auditResult') }}</dt>
              <dd>{{ resultLabel(selected.result) }}</dd>
            </div>
            <div v-if="selected.request_id">
              <dt>{{ t('management.auditRequestId') }}</dt>
              <dd>{{ selected.request_id }}</dd>
            </div>
            <div v-if="selected.delegation_id">
              <dt>{{ t('management.auditDelegationId') }}</dt>
              <dd>{{ selected.delegation_id }}</dd>
            </div>
          </dl>
        </div>
        <template #footer
          ><BaseButton variant="outline" size="sm" @click="selected = null">{{
            t('common.close')
          }}</BaseButton></template
        >
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>

<script setup>
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { Download, Eye, List, Plus, Search, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import { useToast } from '@/composables/useToast'
import {
  exportPlatformAudit,
  getPlatformAudit,
  getPlatformTenants
} from '@/api/platform'

const { t } = useI18n()
const { showError } = useToast()
const rows = ref([])
const tenants = ref([])
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
const loaded = ref(false)
const totalCount = ref(0)
const currentPage = ref(1)
const pageSize = ref(20)
const searchField = ref(null)
const searchInput = ref('')
const search = ref('')
const actionFilter = ref('')
const tenantFilter = ref('')
const resultFilter = ref('')
const selected = ref(null)

async function openDetail(row) {
  await nextTick()
  selected.value = row
}

const hasFilters = computed(
  () =>
    !!search.value ||
    !!actionFilter.value ||
    !!tenantFilter.value ||
    !!resultFilter.value
)
const canExport = computed(
  () =>
    loaded.value &&
    !loading.value &&
    !exporting.value &&
    !error.value &&
    searchInput.value.trim() === search.value
)

function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString()
}

function formatAuditTableDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  const twoDigits = (part) => String(part).padStart(2, '0')
  return `${date.getFullYear()}-${twoDigits(date.getMonth() + 1)}-${twoDigits(date.getDate())} ${twoDigits(date.getHours())}:${twoDigits(date.getMinutes())}`
}

function actionLabel(action) {
  return t(
    `management.auditActions.${String(action || '').replaceAll('.', '_')}`,
    action
  )
}

function auditType(action) {
  const value = String(action || '')
  if (value === 'delegation.start' || value === 'delegation.end')
    return 'delegation'
  if (value === 'delegation.operation') return 'delegated'
  if (value.startsWith('api_key.force_')) return 'force'
  for (const key of [
    'tenant',
    'member',
    'api_key',
    'catalog',
    'node',
    'global_setting'
  ]) {
    if (value.startsWith(`${key}.`)) return key
  }
  return 'other'
}

function auditTypeLabel(action) {
  const type = auditType(action)
  if (action === 'delegation.start' || action === 'delegation.end')
    return actionLabel(action)
  return type === 'other'
    ? String(action || '—')
    : t(`management.auditTypes.${type}`)
}

function resourceLabel(row) {
  return [row.resource_type, row.resource_id].filter(Boolean).join(' · ') || '—'
}

function resultLabel(result) {
  if (result === 'denied') return t('management.auditDenied')
  if (result === 'failed') return t('management.auditFailed')
  if (result === 'success') return t('management.auditSuccess')
  return result || '—'
}

function resultClass(result) {
  if (result === 'denied' || result === 'failed') return 'is-failed'
  return result === 'success' ? 'is-success' : ''
}

let requestId = 0
let exportRequestId = 0
let exportFiltersKey
let searchTimer

function auditFilters() {
  const params = {}
  if (search.value) params.search = search.value
  if (actionFilter.value) params.action = actionFilter.value
  if (tenantFilter.value) params.tenant = tenantFilter.value
  if (resultFilter.value) params.result = resultFilter.value
  return params
}

async function fetchAudit() {
  const id = ++requestId
  const filters = auditFilters()
  if (exporting.value && JSON.stringify(filters) !== exportFiltersKey) {
    exportRequestId++
    exporting.value = false
  }
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value,
      ...filters
    }
    const data = await getPlatformAudit(params)
    if (id !== requestId) return
    rows.value = data?.results || []
    totalCount.value = data?.count || 0
    loaded.value = true
    error.value = ''
  } catch (err) {
    if (id !== requestId) return
    error.value =
      err?.response?.data?.detail || t('management.platformAuditLoadFailed')
  } finally {
    if (id === requestId) loading.value = false
  }
}

async function fetchTenants() {
  try {
    const data = await getPlatformTenants()
    tenants.value = data?.results || []
  } catch {
    tenants.value = []
  }
}

function queueSearch() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(applyFilters, 250)
}

function applyFilters() {
  clearTimeout(searchTimer)
  search.value = searchInput.value.trim()
  currentPage.value = 1
  fetchAudit()
}

function clearSearch() {
  searchInput.value = ''
  applyFilters()
  searchField.value?.focus()
}

function resetFilters() {
  clearTimeout(searchTimer)
  searchInput.value = ''
  search.value = ''
  actionFilter.value = ''
  tenantFilter.value = ''
  resultFilter.value = ''
  currentPage.value = 1
  fetchAudit()
  searchField.value?.focus()
}

function goToPage(page) {
  if (loading.value || page === currentPage.value) return
  currentPage.value = page
  fetchAudit()
}

function handlePageSizeChange() {
  currentPage.value = 1
  fetchAudit()
}

async function exportCsv() {
  if (!canExport.value) return
  const id = ++exportRequestId
  const filters = auditFilters()
  exportFiltersKey = JSON.stringify(filters)
  const isCurrent = () =>
    id === exportRequestId && searchInput.value.trim() === search.value
  exporting.value = true
  try {
    const blob = await exportPlatformAudit(filters)
    if (!isCurrent()) return
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'platform-audit.csv'
    link.click()
    URL.revokeObjectURL(url)
  } catch {
    if (isCurrent()) showError(t('llm.usage.exportFailed'))
  } finally {
    if (id === exportRequestId) exporting.value = false
  }
}

onMounted(() => {
  fetchTenants()
  fetchAudit()
})
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  requestId++
  exportRequestId++
})
</script>

<style scoped>
.platform-audit-page .admin-page-heading {
  flex-wrap: wrap;
}
.platform-audit-page .admin-page-heading h1 {
  display: block;
}
.platform-audit-page .admin-heading-count {
  font-family: var(--sl-font-mono, monospace);
  white-space: nowrap;
}
.platform-audit-page .admin-page-heading > button {
  flex: none;
  gap: 6px;
  margin-inline-start: auto;
  line-height: 1;
}
.platform-audit-toolbar .admin-toolbar-search {
  gap: 7px;
  padding-inline: 14px;
}
.platform-audit-toolbar .admin-toolbar-search > svg {
  flex: none;
}
.platform-audit-toolbar .admin-toolbar-search input {
  padding-inline: 0;
}
.audit-option-label {
  overflow-wrap: anywhere;
}
.platform-audit-select {
  max-width: 100%;
}
.platform-audit-select :deep(.admin-filter-label) {
  display: inline;
}
.platform-audit-select :deep(.admin-filter-label svg) {
  display: inline-block;
  margin-inline-end: 4px;
}
:global(:root:has(.layout-admin) [data-drawer-panel].platform-audit-drawer) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}
:global(.platform-audit-drawer [data-drawer-header]) {
  min-height: 68px;
  padding: 10px 18px;
}
:global(.platform-audit-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.platform-audit-drawer [data-drawer-footer]) {
  padding: 13px 18px;
  background: var(--sl-bg-surface);
}
:global(.platform-audit-drawer [data-drawer-footer] [data-ui-button]) {
  border-radius: 8px;
}
.platform-audit-table-wrap {
  max-width: 100%;
  overflow-x: auto;
}
.platform-audit-table {
  width: 100%;
  min-width: 0;
  border-collapse: collapse;
  table-layout: fixed;
}
.audit-time-column,
.audit-type-column,
.audit-tenant-column {
  width: 126px;
}
.audit-actor-column {
  width: 136px;
}
.audit-result-column {
  width: 96px;
}
.audit-actions-column {
  width: 76px;
}
.platform-audit-table th {
  height: 40px;
  padding: 0 0 0 16px;
  text-align: left;
  background: var(--sl-bg-surface);
  color: #6b7280;
  font-size: 13px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.platform-audit-table td {
  height: 56px;
  padding: 8px 8px 8px 16px;
  border-top: 1px solid #f0f0f2;
  color: #4b5563;
  font-size: 14px;
  overflow-wrap: anywhere;
}
@media (min-width: 821px) {
  .platform-audit-table td:first-child {
    color: var(--sl-text-muted);
    font-size: 13px;
    line-height: 20.3px;
  }
  .platform-audit-table :is(th, td):last-child {
    padding-inline: 0 13px;
  }
}
.platform-audit-table td.audit-actor {
  font-family: ui-monospace, monospace;
  font-size: 12px;
}
.platform-audit-table td.audit-context,
.platform-audit-table .audit-resource {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.platform-audit-table tbody tr:hover {
  background: #fafafe;
}
.platform-audit-table tbody tr {
  cursor: pointer;
}
.platform-audit-table td.audit-action {
  color: #171923;
  font-weight: 600;
}
.audit-detail-button {
  display: block;
  max-width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  line-height: 1.35;
  text-align: inherit;
}
.audit-detail-button:focus-visible {
  border-radius: 6px;
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
.audit-detail-button:hover {
  color: var(--sl-brand-strong);
}
.audit-action-name {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.platform-audit-table .audit-resource {
  display: block;
  margin-top: 2px;
  color: #9ca3af;
  font-size: 12px;
  font-weight: 400;
  overflow-wrap: anywhere;
}
@media (min-width: 821px) {
  .audit-detail-button {
    line-height: 1.3;
  }
  .platform-audit-table .audit-resource {
    margin-top: 3px;
    font-family: var(--sl-font-mono, monospace);
    line-height: 1.2;
  }
}
.audit-type {
  display: -webkit-inline-box;
  overflow: hidden;
  max-width: 100%;
  padding: 3px 8px;
  border-radius: 6px;
  background: #f0f0f2;
  color: #5d6270;
  font-size: 12px;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.audit-type.is-delegation,
.audit-type.is-delegated {
  color: #526ee6;
  background: #edf0ff;
}
.audit-type.is-force {
  color: #c75543;
  background: #fff0ed;
}
.audit-type.is-tenant {
  color: #a67421;
  background: #fff5e3;
}
.audit-actions {
  text-align: right;
}
.audit-actions :deep(.row-action-menu) {
  vertical-align: middle;
}
@media (hover: hover) and (min-width: 821px) {
  .audit-actions :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 0.12s;
  }
  .platform-audit-table tr:hover :deep(.row-action-menu),
  .platform-audit-table tr:focus-within :deep(.row-action-menu),
  .audit-actions :deep(.row-action-menu-open) {
    opacity: 1;
  }
}
.audit-detail h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #9ca3af;
  font-size: 12px;
}
.audit-detail {
  max-width: 824px;
}
.audit-detail h3::after {
  content: '';
  flex: 1;
  height: 1px;
  background: #e5e7eb;
}
.audit-detail dl {
  margin-top: 12px;
}
.audit-detail dl > div {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  gap: 12px;
  padding: 5px 0;
  font-size: 13px;
  line-height: 18px;
}
.audit-detail dt {
  color: #6b7280;
}
.audit-detail dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.audit-result {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}
.audit-result::before {
  content: '';
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--sl-text-muted);
}
.audit-result.is-success::before {
  background: #1fa56f;
}
.audit-result.is-failed::before {
  background: #c43b42;
}
:global(:root[data-theme='dark'] .platform-audit-table th) {
  background: var(--sl-bg-surface);
  color: var(--sl-text-muted);
}
:global(:root[data-theme='dark'] .platform-audit-table td),
:global(:root[data-theme='dark'] .platform-audit-table tr) {
  border-color: var(--sl-border-default);
  color: var(--sl-text-secondary);
}
@media (min-width: 821px) {
  :global(:root[data-theme='dark'] .platform-audit-table td:first-child) {
    color: var(--sl-text-muted);
  }
}
:global(:root[data-theme='dark'] .platform-audit-table tbody tr:hover) {
  background: var(--sl-bg-hover);
}
:global(:root[data-theme='dark'] .platform-audit-table td.audit-action) {
  color: var(--sl-text-primary);
}
:global(:root[data-theme='dark'] .audit-type) {
  color: var(--sl-text-secondary);
  background: var(--sl-bg-selected);
}
:global(:root[data-theme='dark'] .audit-type.is-delegation),
:global(:root[data-theme='dark'] .audit-type.is-delegated) {
  color: #aebdfb;
  background: rgba(132, 157, 247, 0.15);
}
:global(:root[data-theme='dark'] .audit-type.is-force) {
  color: #f2806f;
  background: rgba(242, 128, 111, 0.14);
}
:global(:root[data-theme='dark'] .audit-type.is-tenant) {
  color: #efb04c;
  background: rgba(239, 176, 76, 0.14);
}
:global(:root[data-theme='dark'] .audit-result.is-success::before) {
  background: #49d39a;
}
:global(:root[data-theme='dark'] .audit-result.is-failed::before) {
  background: #f2806f;
}
:global(:root[data-theme='dark'] .audit-detail h3::after) {
  background: var(--sl-border-default);
}
:global(:root[data-theme='dark'] .audit-detail dt),
:global(:root[data-theme='dark'] .platform-audit-table td::before) {
  color: var(--sl-text-muted);
}
.platform-audit-load-error {
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.platform-audit-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
.platform-audit-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 56px 20px;
  color: var(--sl-text-primary);
  text-align: center;
}
.platform-audit-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: var(--sl-bg-hover);
  color: var(--sl-text-subtle);
}
.platform-audit-empty strong {
  margin-top: 12px;
  font-size: 14px;
  font-weight: 600;
}
.platform-audit-empty p {
  max-width: 360px;
  margin: 10px 0 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.7;
}
.platform-audit-empty button {
  margin-top: 16px;
}
@media (min-width: 1151px) {
  .platform-audit-table td {
    padding-block: 7px;
  }
  .platform-audit-table td:first-child {
    padding-inline-end: 0;
  }
}
@media (min-width: 821px) and (max-width: 1150px) {
  .platform-audit-table :is(th, td) {
    padding-inline: 8px;
  }
  .audit-time-column {
    width: 18%;
  }
  .audit-type-column {
    width: 16%;
  }
  .audit-tenant-column,
  .audit-actor-column {
    width: 15%;
  }
  .audit-result-column {
    width: 12%;
  }
  .audit-actions-column {
    width: 56px;
  }
  .platform-audit-table :is(th, td):last-child {
    padding-inline-end: 8px;
  }
  .audit-type {
    padding-inline: 5px;
  }
  .platform-audit-toolbar .admin-toolbar-search {
    flex: 1 1 132px;
    min-width: 0;
  }
  .platform-audit-select {
    min-width: 0;
  }
}
@media (min-width: 821px) and (max-width: 1000px) {
  .platform-audit-table .audit-narrow-hidden {
    display: none;
  }
}
@media (max-width: 820px) {
  .platform-audit-page .admin-page-heading {
    gap: 10px;
  }
  .platform-audit-page .admin-page-heading p {
    margin-top: 2px;
  }
  :global(.platform-audit-drawer [data-drawer-header]) {
    min-height: 64px;
    padding: 9px 12px;
  }
  :global(.platform-audit-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.platform-audit-drawer [data-drawer-footer]) {
    padding: 5px 12px;
  }
  :global(.platform-audit-drawer [data-drawer-header] button),
  :global(.platform-audit-drawer [data-drawer-footer] [data-ui-button]) {
    min-width: 44px;
    min-height: 44px;
  }
  .audit-detail dl > div {
    grid-template-columns: 88px minmax(0, 1fr);
  }
  .platform-audit-toolbar {
    display: grid;
    grid-template-columns: minmax(0, 0.85fr) minmax(0, 1.2fr) minmax(0, 1fr);
    gap: 4px 6px;
    padding-block: 8px;
  }
  .platform-audit-toolbar .admin-toolbar-search,
  .platform-audit-toolbar > [data-ui-button] {
    grid-column: 1 / -1;
    min-width: 0;
  }
  .platform-audit-toolbar > [data-ui-button] {
    justify-self: start;
  }
  .platform-audit-select {
    min-width: 0;
  }
  .platform-audit-select :deep(button[role='combobox']) {
    padding-inline: 7px 22px;
  }
  .platform-audit-select :deep(button[role='combobox'] > span) {
    display: -webkit-box;
    white-space: normal;
    overflow-wrap: anywhere;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
  }
  .platform-audit-select :deep(button[role='combobox'] > svg) {
    right: 5px;
    width: 14px;
  }
  .platform-audit-select :deep(.admin-filter-label svg) {
    display: none;
  }
  .platform-audit-table colgroup {
    display: none;
  }
  .platform-audit-table thead {
    display: none;
  }
  .platform-audit-table tbody {
    display: block;
  }
  .platform-audit-table tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 44px;
    padding: 16px 14px;
    border-top: 1px solid #f0f0f2;
  }
  .platform-audit-table td,
  .platform-audit-table td:first-child,
  .platform-audit-table td:last-child {
    height: auto;
    min-width: 0;
    padding: 3px 0;
    border: 0;
    display: flex;
    grid-column: 1 / -1;
    align-items: baseline;
    gap: 10px;
    font-size: 12.5px;
    text-align: left;
  }
  .platform-audit-table td[data-label]::before {
    content: attr(data-label);
    flex: 0 0 76px;
    color: #6b7280;
    font-size: 11px;
    font-weight: 400;
    text-align: left;
  }
  .platform-audit-table td:first-child {
    padding-bottom: 5px;
  }
  .platform-audit-table td:first-child::before {
    display: none;
  }
  .platform-audit-table .audit-detail-button {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .platform-audit-table td.audit-mobile-hidden {
    display: none;
  }
  .platform-audit-table td.audit-result-cell {
    grid-column: 1;
    align-items: center;
  }
  .audit-result {
    font-size: 12px;
  }
  .platform-audit-table td.audit-actions {
    grid-column: 2;
    justify-content: flex-end;
    padding: 0;
  }
}
@media (min-width: 360px) and (max-width: 820px) {
  .platform-audit-toolbar {
    grid-template-columns: repeat(3, 90px) minmax(0, 1fr);
    column-gap: 8px;
  }
  .platform-audit-toolbar:has(.platform-audit-tenant-select.is-set) {
    grid-template-columns: 90px clamp(90px, 100% - 204px, 220px) 90px minmax(
        0,
        1fr
      );
  }
}
</style>
