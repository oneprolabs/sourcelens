<template>
  <AdminLayout>
    <div ref="tenantPage" class="admin-list-page tenant-page">
      <header class="admin-page-heading tenant-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('management.platformTenantsTitle') }}
            <span
              v-if="!loading && !error && tenants.length"
              class="admin-heading-count"
              >{{ tenants.length }}</span
            >
          </h1>
          <p>{{ t('management.platformTenantsSubtitle') }}</p>
        </div>
        <BaseButton class="tenant-create-button" @click="showCreate = true"
          ><Plus :size="14" aria-hidden="true" />{{
            t('management.createTenant.title')
          }}</BaseButton
        >
      </header>

      <div class="tenant-list-data-note">
        <Info :size="16" :stroke-width="1.8" aria-hidden="true" />
        <p class="tenant-list-note-copy">
          <strong>{{ t('management.platformTenantsDataLabel') }}</strong>
          {{ t('management.platformTenantsDataNote') }}
        </p>
      </div>

      <section class="admin-list-panel" :class="{ 'tenant-load-error': error }">
        <div
          v-if="!error && (loading || tenants.length || hasFilters)"
          class="admin-list-toolbar tenant-toolbar"
        >
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('management.memberStatus')"
          >
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              :aria-pressed="statusFilter === tab.value"
              @click="setStatus(tab.value)"
            >
              {{ tab.label }} <small>{{ tab.count }}</small>
            </button>
          </div>
          <div class="admin-toolbar-search platform-list-search">
            <Search :size="14" aria-hidden="true" />
            <input
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('management.platformTenantSearch')"
              @input="onSearchInput"
            />
            <button
              v-if="searchInput"
              type="button"
              class="platform-list-search-clear"
              :aria-label="t('lensAdmin.datasourceSearch.clear')"
              @click="clearSearch"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
          <BaseButton
            v-if="hasFilters || searchInput"
            type="button"
            size="sm"
            variant="ghost"
            @click="clearFilters"
          >
            {{ t('management.memberClearFilters') }}
          </BaseButton>
        </div>

        <div
          v-if="!loading && !error && selectedIds.length"
          class="tenant-bulk-bar"
          role="region"
          :aria-label="t('common.bulkActions')"
        >
          <span class="tenant-bulk-count">
            <button
              type="button"
              :aria-label="t('common.clearSelection')"
              @click="selectedIds = []"
            >
              <X :size="14" aria-hidden="true" />
            </button>
            {{
              t('management.tenantBulk.selected', { count: selectedIds.length })
            }}
          </span>
          <span class="tenant-bulk-divider" aria-hidden="true"></span>
          <button
            type="button"
            :disabled="selectedIds.length > 1000"
            @click="openBulk('activate')"
          >
            <Play :size="13" aria-hidden="true" />{{ t('catalog.enable') }}
          </button>
          <button
            type="button"
            class="is-danger"
            :disabled="selectedIds.length > 1000"
            @click="openBulk('suspend')"
          >
            <Ban :size="13" aria-hidden="true" />{{ t('catalog.disable') }}
          </button>
        </div>
        <p
          v-if="selectedIds.length > 1000"
          class="tenant-bulk-limit"
          role="status"
        >
          {{ t('management.tenantBulk.limit') }}
        </p>

        <BaseLoading v-if="loading" />
        <ListResultState
          v-else-if="error"
          error
          :error-message="error"
          @retry="fetchTenants"
        />
        <template v-else>
          <div
            v-if="filteredTenants.length"
            class="tenant-table-wrap"
            role="region"
            :aria-label="t('management.platformTenantsTitle')"
            tabindex="0"
          >
            <table class="tenant-table">
              <colgroup>
                <col class="tenant-check-col" />
                <col />
                <col class="tenant-status-col" />
                <col class="tenant-number-col" />
                <col class="tenant-resource-col" />
                <col class="tenant-runs-col" />
                <col class="tenant-node-col" />
                <col class="tenant-date-col" />
                <col class="tenant-action-col" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">
                    <input
                      type="checkbox"
                      :aria-label="t('management.tenantBulk.selectPage')"
                      :checked="allSelected"
                      :indeterminate="someSelected && !allSelected"
                      @change="selectPage($event.target.checked)"
                    />
                  </th>
                  <th scope="col">{{ t('management.platformTenant') }}</th>
                  <th scope="col">{{ t('management.memberStatus') }}</th>
                  <th scope="col">{{ t('management.groupMembers') }}</th>
                  <th scope="col">
                    {{ t('management.platformAssistants') }} /
                    {{ t('management.platformDatasources') }}
                  </th>
                  <th scope="col">{{ t('management.platformRuns7d') }}</th>
                  <th scope="col">{{ t('management.tenantVisibleNodes') }}</th>
                  <th scope="col">{{ t('management.platformLastActive') }}</th>
                  <th scope="col">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="tenant in visibleTenants"
                  :key="tenant.uuid"
                  :data-tenant-id="tenant.uuid"
                  :class="{ 'is-selected': selectedIds.includes(tenant.uuid) }"
                  @click="handleAction('summary', tenant)"
                >
                  <td class="tenant-check" @click.stop>
                    <label>
                      <input
                        v-model="selectedIds"
                        type="checkbox"
                        :value="tenant.uuid"
                        :aria-label="
                          t('management.tenantBulk.selectTenant', {
                            name: tenant.name
                          })
                        "
                      />
                    </label>
                  </td>
                  <td data-label="">
                    <button
                      type="button"
                      class="tenant-identity-button"
                      :aria-label="
                        t('management.tenantViewSummary') + ' — ' + tenant.name
                      "
                      @click.stop="handleAction('summary', tenant)"
                    >
                      <span class="tenant-identity">
                        <span class="tenant-avatar" aria-hidden="true">{{
                          tenantInitial(tenant)
                        }}</span>
                        <span class="tenant-name">
                          <strong :title="tenant.name">{{
                            tenant.name
                          }}</strong>
                          <small
                            :title="tenantAdminEmails(tenant) || tenant.slug"
                            >{{
                              tenantAdminEmails(tenant) || tenant.slug
                            }}</small
                          >
                        </span>
                      </span>
                    </button>
                  </td>
                  <td :data-label="t('management.memberStatus')">
                    <span
                      class="tenant-status"
                      :class="'is-' + publicTenantStatus(tenant.status)"
                    >
                      {{ tenantStatusLabel(tenant.status, t) }}
                    </span>
                  </td>
                  <td
                    :data-label="t('management.groupMembers')"
                    class="tenant-number"
                  >
                    {{ tenant.member_count }}
                  </td>
                  <td
                    :data-label="
                      t('management.platformAssistants') +
                      ' / ' +
                      t('management.platformDatasources')
                    "
                    class="tenant-number tenant-mobile-hidden"
                  >
                    {{ tenant.assistant_count }} / {{ tenant.datasource_count }}
                  </td>
                  <td
                    :data-label="t('management.platformRuns7d')"
                    class="tenant-number"
                  >
                    {{ n(tenant.run_count_7d) }}
                  </td>
                  <td
                    :data-label="t('management.tenantVisibleNodes')"
                    class="tenant-number tenant-mobile-hidden"
                  >
                    {{ tenant.shared_node_count ?? '—' }}
                  </td>
                  <td
                    :data-label="t('management.platformLastActive')"
                    class="tenant-last-active"
                  >
                    {{
                      tenant.last_active_at
                        ? formatRelativeTime(tenant.last_active_at, locale)
                        : '—'
                    }}
                  </td>
                  <td class="tenant-actions" @click.stop>
                    <RowActionMenu
                      icon-anchor
                      :label="t('common.moreActions') + ' — ' + tenant.name"
                      :actions="[
                        {
                          key: 'enter',
                          label: t('management.enterTenant'),
                          icon: Shield,
                          disabled:
                            !!startingTenantId ||
                            !['active', 'pending'].includes(tenant.status),
                          loading: startingTenantId === tenant.uuid
                        },
                        {
                          key: 'summary',
                          label: t('management.tenantViewSummary'),
                          icon: Eye
                        },
                        ...(tenant.status === 'pending'
                          ? [
                              {
                                key: 'resend',
                                label: t('management.createTenant.resend'),
                                icon: Mail,
                                disabled: !!resendingTenantId,
                                loading: resendingTenantId === tenant.uuid
                              }
                            ]
                          : []),
                        ...(['active', 'suspended'].includes(tenant.status)
                          ? [
                              {
                                key: 'status',
                                label: t(
                                  tenant.status === 'active'
                                    ? 'catalog.disable'
                                    : 'catalog.enable'
                                ),
                                icon: tenant.status === 'active' ? Ban : Play,
                                divider: true,
                                variant:
                                  tenant.status === 'active' ? 'danger' : ''
                              }
                            ]
                          : [])
                      ]"
                      @select="
                        (action, trigger) =>
                          handleAction(action, tenant, trigger)
                      "
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else-if="hasFilters" class="tenant-empty" role="status">
            <span class="tenant-empty-icon" aria-hidden="true"
              ><Search :size="22"
            /></span>
            <strong>{{ t('management.memberNoResults') }}</strong>
            <p>
              {{
                searchInput.trim()
                  ? t('management.tenantNoResultsSearch', {
                      query: searchInput.trim()
                    })
                  : t('management.tenantNoResultsDescription')
              }}
            </p>
            <BaseButton size="sm" variant="ghost" @click="clearFilters">{{
              t('management.memberClearFilters')
            }}</BaseButton>
          </div>
          <div v-else class="tenant-empty" role="status">
            <span class="tenant-empty-icon" aria-hidden="true"
              ><Layers :size="22"
            /></span>
            <strong>{{ t('management.platformTenantsEmpty') }}</strong>
            <p>{{ t('management.platformTenantsEmptyDescription') }}</p>
            <BaseButton @click="showCreate = true">
              <Plus :size="14" aria-hidden="true" />
              {{ t('management.createTenant.title') }}
            </BaseButton>
          </div>
          <PaginationBar
            v-if="filteredTenants.length"
            class="tenant-pagination"
            prototype
            numbered
            :current-page="page"
            :page-size="pageSize"
            :total="filteredTenants.length"
            @update:page-size="setPageSize"
            @update:current-page="page = $event"
          />
        </template>
      </section>

      <TenantSummaryDrawer
        :tenant="selectedTenant"
        :starting-tenant-id="startingTenantId"
        @close="selectedTenant = null"
        @enter="enterTenant"
      />
      <TenantCreateDrawer
        :show="showCreate"
        @close="showCreate = false"
        @created="handleCreated"
      />
      <TenantSuspendDialog
        :show="confirmSuspensionByName"
        :name="singleStatusTenant?.name"
        :loading="bulkLoading"
        @confirm="submitBulk"
        @cancel="closeStatusConfirmation"
      />
      <ConfirmDeleteModal
        :show="!!bulkAction && !confirmSuspensionByName"
        :title="
          singleStatusTenant
            ? t('management.tenantBulk.singleTitle', {
                action: bulkActionLabel,
                name: singleStatusTenant.name
              })
            : t('management.tenantBulk.confirmTitle', {
                action: bulkActionLabel,
                count: bulkSelection.length
              })
        "
        :message="
          singleStatusTenant
            ? bulkAction === 'activate'
              ? t('management.tenantBulk.activateMessage')
              : ''
            : t('management.tenantBulk.confirmMessage')
        "
        :warning="
          bulkAction === 'suspend'
            ? t('management.tenantBulk.suspendWarning')
            : ''
        "
        :confirm-text="bulkActionLabel"
        :variant="bulkAction === 'suspend' ? 'danger' : 'primary'"
        :icon-type="bulkAction === 'suspend' ? 'warning' : 'success'"
        :loading="bulkLoading"
        @confirm="submitBulk"
        @cancel="closeStatusConfirmation"
      />
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  Ban,
  Eye,
  Info,
  Layers,
  Mail,
  Play,
  Plus,
  Search,
  Shield,
  X
} from '@lucide/vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  publicTenantStatus,
  tenantStatusLabel
} from '@/admin/utils/tenantStatus'
import { useRoute } from 'vue-router'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  getPlatformTenants,
  resendPlatformTenantInvitation,
  updatePlatformTenantStatuses
} from '@/api/platform'
import { useToast } from '@/composables/useToast'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import ConfirmDeleteModal from '@/components/ui/ConfirmDeleteModal.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import { formatRelativeTime } from '@/utils/timezone'
import { useEnterTenant } from './useEnterTenant'
import TenantSummaryDrawer from './TenantSummaryDrawer.vue'
import TenantCreateDrawer from './TenantCreateDrawer.vue'
import TenantSuspendDialog from './TenantSuspendDialog.vue'

const { t, n, locale } = useI18n()
const { showSuccess, showError } = useToast()
const { enterTenant, startingTenantId } = useEnterTenant()
const tenantPage = ref(null)
const tenants = ref([])
const loading = ref(false)
const error = ref('')
const searchInput = ref('')
const initialStatus = useRoute().query.status
const statusFilter = ref(
  ['active', 'pending', 'suspended'].includes(initialStatus)
    ? initialStatus
    : ''
)
const page = ref(1)
const pageSize = ref(20)
const selectedTenant = ref(null)
const showCreate = ref(false)
const resendingTenantId = ref(null)
const selectedIds = ref([])
const bulkAction = ref('')
const bulkSelection = ref([])
const bulkLoading = ref(false)
const singleStatusTenant = ref(null)
const confirmSuspensionByName = computed(
  () => bulkAction.value === 'suspend' && !!singleStatusTenant.value
)
const bulkActionLabel = computed(() =>
  t(bulkAction.value === 'activate' ? 'catalog.enable' : 'catalog.disable')
)
const hasFilters = computed(
  () => !!searchInput.value.trim() || !!statusFilter.value
)
async function handleAction(action, tenant, trigger) {
  if (action === 'enter') return enterTenant(tenant.uuid)
  if (action === 'resend') return resendInvitation(tenant)
  if (action === 'status') return openSingleStatus(tenant, trigger)
  if (action === 'summary') {
    await nextTick()
    selectedTenant.value = tenant
  }
}

async function resendInvitation(tenant) {
  if (resendingTenantId.value) return
  resendingTenantId.value = tenant.uuid
  try {
    const result = await resendPlatformTenantInvitation(tenant.uuid)
    if (result.invitation_delivered)
      showSuccess(t('management.createTenant.sent'))
    else showError(t('management.createTenant.resendFailed'))
  } catch {
    showError(t('management.createTenant.resendFailed'))
  } finally {
    resendingTenantId.value = null
  }
}

async function handleCreated(result, setupMode) {
  showCreate.value = false
  const options = { placement: 'bottom' }
  if (result.invitation_delivered)
    showSuccess(t('management.createTenant.created'), undefined, options)
  else
    showError(t('management.createTenant.deliveryFailed'), undefined, options)
  await fetchTenants()
  if (setupMode === 'proxy') await enterTenant(result.tenant?.uuid)
}

const statusTabs = computed(() => [
  { value: '', label: t('common.all'), count: tenants.value.length },
  ...['active', 'pending', 'suspended'].map((value) => ({
    value,
    label: tenantStatusLabel(value, t),
    count: tenants.value.filter((tenant) => tenant.status === value).length
  }))
])
function tenantAdminEmails(tenant) {
  return (tenant.admin_emails || []).join(', ')
}

const filteredTenants = computed(() => {
  const query = searchInput.value.trim().toLocaleLowerCase()
  return tenants.value.filter(
    (tenant) =>
      (!statusFilter.value || tenant.status === statusFilter.value) &&
      (!query ||
        [tenant.name, tenant.slug, ...(tenant.admin_emails || [])].some(
          (value) => (value || '').toLocaleLowerCase().includes(query)
        ))
  )
})
const visibleTenants = computed(() =>
  filteredTenants.value.slice(
    (page.value - 1) * pageSize.value,
    page.value * pageSize.value
  )
)
const allSelected = computed(
  () =>
    visibleTenants.value.length > 0 &&
    visibleTenants.value.every((tenant) =>
      selectedIds.value.includes(tenant.uuid)
    )
)
const someSelected = computed(() =>
  visibleTenants.value.some((tenant) => selectedIds.value.includes(tenant.uuid))
)

function selectPage(checked) {
  const ids = new Set(visibleTenants.value.map((tenant) => tenant.uuid))
  selectedIds.value = checked
    ? [...new Set([...selectedIds.value, ...ids])]
    : selectedIds.value.filter((id) => !ids.has(id))
}

function openBulk(action) {
  if (selectedIds.value.length > 1000) return
  singleStatusTenant.value = null
  bulkSelection.value = tenants.value
    .filter((tenant) => selectedIds.value.includes(tenant.uuid))
    .map(({ uuid, status, updated_at }) => ({ uuid, status, updated_at }))
  if (bulkSelection.value.length) bulkAction.value = action
}

function openSingleStatus(tenant, trigger) {
  if (!['active', 'suspended'].includes(tenant.status)) return
  if (tenant.status === 'active') trigger?.focus({ preventScroll: true })
  singleStatusTenant.value = { uuid: tenant.uuid, name: tenant.name }
  bulkSelection.value = [
    { uuid: tenant.uuid, status: tenant.status, updated_at: tenant.updated_at }
  ]
  bulkAction.value = tenant.status === 'active' ? 'suspend' : 'activate'
}

function closeStatusConfirmation() {
  bulkAction.value = ''
  singleStatusTenant.value = null
}

function clearSubmittedSelection() {
  const submitted = new Set(bulkSelection.value.map((tenant) => tenant.uuid))
  selectedIds.value = singleStatusTenant.value
    ? selectedIds.value.filter((id) => !submitted.has(id))
    : []
}

async function restoreStatusFocus(tenantId) {
  await nextTick()
  const root = tenantPage.value
  if (!root || root.ownerDocument.activeElement !== root.ownerDocument.body)
    return

  const target =
    root.querySelector(
      `[data-tenant-id="${CSS.escape(tenantId)}"] .row-action-trigger`
    ) ||
    root.querySelector('.admin-status-tabs [aria-pressed="true"]') ||
    root.querySelector('.tenant-load-error [data-ui-button]')
  target?.focus()
}

async function submitBulk() {
  if (bulkLoading.value || !bulkAction.value) return
  const tenantId = singleStatusTenant.value?.uuid
  bulkLoading.value = true
  try {
    const result = await updatePlatformTenantStatuses({
      action: bulkAction.value,
      tenants: bulkSelection.value
    })
    showSuccess(t('management.tenantBulk.result', result))
  } catch (err) {
    showError(
      t(
        err?.response?.status === 409
          ? 'management.tenantBulk.changed'
          : 'management.tenantBulk.failed'
      )
    )
  } finally {
    clearSubmittedSelection()
    closeStatusConfirmation()
    await fetchTenants()
    bulkLoading.value = false
    if (tenantId && tenantPage.value) await restoreStatusFocus(tenantId)
  }
}

function setStatus(value) {
  statusFilter.value = value
  page.value = 1
  selectedIds.value = []
}

function onSearchInput() {
  page.value = 1
  selectedIds.value = []
}

function clearSearch() {
  searchInput.value = ''
  page.value = 1
  selectedIds.value = []
}

function clearFilters() {
  clearSearch()
  setStatus('')
}

function setPageSize(value) {
  pageSize.value = value
  page.value = 1
}

function tenantInitial(tenant) {
  return (tenant.name || tenant.slug || 'T').trim().charAt(0).toUpperCase()
}

async function fetchTenants() {
  if (loading.value) return
  loading.value = true
  try {
    const data = await getPlatformTenants()
    tenants.value = data?.results || []
    error.value = ''
  } catch (err) {
    error.value = t('management.platformTenantsLoadFailed')
  } finally {
    loading.value = false
  }
}

onMounted(fetchTenants)
</script>

<style scoped>
.tenant-page-heading {
  flex-wrap: wrap;
}
.tenant-page-heading h1 {
  display: block;
}
.tenant-page-heading .admin-heading-count {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  white-space: nowrap;
}
.tenant-page-heading > .tenant-create-button {
  flex: none;
  gap: 6px;
  margin-inline-start: auto;
  border: 1px solid transparent;
  line-height: 1;
}
.tenant-list-data-note {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(194 122 10 / 22%);
  border-radius: 14px;
  background: #fff4de;
  color: #9a6410;
  font-size: 12.5px;
  line-height: 1.55;
}
.tenant-list-data-note > svg {
  flex: none;
  margin-top: 2px;
}
.tenant-list-note-copy {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.tenant-list-note-copy strong {
  font-weight: 600;
}
:global([data-theme='dark'] .tenant-list-data-note) {
  border-color: rgb(239 176 76 / 22%);
  background: rgb(239 176 76 / 14%);
  color: #edbd69;
}
.tenant-toolbar {
  gap: 8px;
}
.tenant-page > .admin-list-panel {
  container: tenant-list / inline-size;
}
.tenant-page .tenant-pagination {
  padding-block: 9px;
}
@media (max-width: 820px) {
  .tenant-page .tenant-pagination {
    padding-block: 2px;
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .tenant-pagination :deep(.admin-page-button),
  .tenant-pagination :deep(button[role='combobox']) {
    min-width: 44px;
    min-height: 44px;
  }
}
.tenant-pagination :deep(.admin-page-button:focus) {
  display: inline-flex;
}
@media (any-pointer: coarse), (hover: none) {
  @container tenant-list (max-width: 645px) {
    .tenant-pagination :deep(.admin-page-distant:not(:focus)),
    .tenant-pagination :deep(.admin-page-ellipsis) {
      display: none;
    }
  }
}
@container tenant-list (max-width: 560px) {
  .tenant-pagination {
    column-gap: 4px;
  }
  .tenant-pagination:has(.admin-page-ellipsis, .admin-page-nav > :nth-child(9))
    :deep(.admin-page-distant:not(:focus)),
  .tenant-pagination:has(.admin-page-ellipsis) :deep(.admin-page-ellipsis) {
    display: none;
  }
}
@media (min-width: 821px) {
  @container tenant-list (440px <= width <= 560px) {
    .tenant-pagination {
      flex-wrap: nowrap;
    }
    .tenant-pagination :deep(.admin-page-nav) {
      flex: none;
    }
  }
}
@container tenant-list (max-width: 400px) {
  .tenant-pagination:has(.admin-page-nav) {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 8px;
  }
  .tenant-pagination:has(.admin-page-nav) > :deep(span:first-child) {
    grid-column: 1 / -1;
    text-align: center;
  }
}
@container tenant-list (max-width: 320px) {
  .tenant-pagination
    :deep(
      .admin-page-button:not(:first-child, :last-child, [aria-current], :focus)
    ) {
    display: none;
  }
}
.tenant-toolbar .admin-toolbar-search {
  gap: 7px;
  padding-inline: 14px;
}
.tenant-toolbar .admin-toolbar-search > svg {
  flex: none;
}
.tenant-toolbar .admin-toolbar-search input[type='search'] {
  padding-inline: 0;
}
.tenant-toolbar .admin-status-tabs {
  gap: 2px;
}
.tenant-toolbar .admin-status-tabs button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  line-height: 1;
}
.tenant-toolbar .admin-status-tabs small {
  margin-left: 0;
  font:
    500 10px / 1 'JetBrains Mono',
    ui-monospace,
    monospace;
  color: var(--sl-text-subtle);
}
.tenant-toolbar .admin-status-tabs button[aria-pressed='true'] small {
  color: var(--sl-brand-strong);
}
:global(:root[data-theme='dark'] .tenant-toolbar .admin-status-tabs) {
  background: rgb(var(--sl-bg-selected-rgb));
}
:global(
  :root[data-theme='dark']
    .tenant-toolbar
    .admin-status-tabs
    button[aria-pressed='true']
) {
  background: var(--sl-bg-raised);
  box-shadow: none;
}
.tenant-bulk-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--sl-border-default);
  background: var(--sl-brand-soft);
}
.tenant-bulk-count {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
}
.tenant-bulk-count button {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 8px;
}
.tenant-bulk-divider {
  width: 1px;
  height: 18px;
  background: var(--sl-brand-strong);
}
.tenant-bulk-bar > button {
  display: inline-flex;
  height: 28px;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
}
.tenant-bulk-bar > button.is-danger {
  border-color: #d4503f;
  color: #d4503f;
}
.tenant-bulk-bar button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
.tenant-bulk-bar button:focus-visible {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}

.tenant-table-wrap {
  overflow-x: auto;
}

.tenant-table {
  --tenant-check-width: 44px;

  width: 100%;
  min-width: 1000px;
  table-layout: fixed;
}

.tenant-table th,
.tenant-table td {
  padding: 8px;
  text-align: left;
  vertical-align: middle;
}

.tenant-table th:first-child,
.tenant-table td:first-child {
  padding-left: 16px;
}
.tenant-check-col {
  width: var(--tenant-check-width);
}
.tenant-check input,
.tenant-table th input {
  width: 18px;
  height: 18px;
  accent-color: var(--sl-brand-strong);
}
.tenant-bulk-limit {
  padding: 0 16px 8px;
  color: var(--sl-text-muted);
  font-size: 12px;
}
.tenant-table tbody tr.is-selected {
  background: var(--sl-brand-soft);
}

.tenant-table th {
  height: 40px;
  border-bottom: 1px solid var(--sl-border-default);
  color: var(--sl-text-muted);
  font-size: 13px;
  font-weight: 500;
}

.tenant-table td {
  height: 56px;
  border-bottom: 1px solid var(--sl-border-soft);
  font-size: 13px;
}

.tenant-table tbody tr:last-child td {
  border-bottom: 0;
}

.tenant-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.tenant-table tbody tr {
  cursor: pointer;
}

.tenant-status-col {
  width: 116px;
}
.tenant-number-col {
  width: 96px;
}
.tenant-node-col {
  width: 116px;
}
.tenant-resource-col {
  width: 126px;
}
.tenant-runs-col {
  width: 126px;
}
.tenant-date-col {
  width: 116px;
}
.tenant-action-col {
  width: 60px;
}

.tenant-identity {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.tenant-identity-button {
  display: block;
  width: 100%;
  padding: 0;
  color: inherit;
  text-align: left;
}
.tenant-identity-button:focus-visible {
  border-radius: 6px;
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
.tenant-identity-button:hover .tenant-name strong {
  color: var(--sl-brand-strong);
}

.tenant-avatar {
  display: grid;
  flex: 0 0 34px;
  height: 34px;
  place-items: center;
  border-radius: 8px;
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
  font-weight: 600;
}

.tenant-name {
  display: flex;
  min-width: 0;
  flex-direction: column;
}

.tenant-name strong,
.tenant-name small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tenant-name strong {
  overflow-wrap: anywhere;
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
  white-space: normal;
}

.tenant-name small,
.tenant-number,
.tenant-last-active {
  color: var(--sl-text-muted);
  font:
    12px/1.4 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.tenant-name small {
  color: var(--sl-text-subtle);
}

.tenant-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
}

.tenant-status::before {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #8d9099;
  content: '';
}

.tenant-status.is-active::before {
  background: #18a76b;
}
.tenant-status.is-pending::before {
  background: #d28a0b;
}
.tenant-status.is-suspended::before {
  background: #8d9099;
}
.tenant-actions {
  text-align: right !important;
}
@media (width > 820px) and (hover: hover) and (not (any-pointer: coarse)) {
  .tenant-actions :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 0.12s;
  }
  .tenant-table tr:hover :deep(.row-action-menu),
  .tenant-table tr:focus-within :deep(.row-action-menu),
  .tenant-actions :deep(.row-action-menu-open) {
    opacity: 1;
  }
  .tenant-actions :deep(.row-action-trigger) {
    position: relative;
    inset-inline-end: 5px;
  }
}

.tenant-load-error {
  border-radius: 16px;
}
.tenant-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
@media (min-width: 821px) {
  .tenant-table-wrap {
    container: tenant-table / inline-size;
  }
  .tenant-table thead tr,
  .tenant-table tbody tr {
    background-color: var(--sl-bg-surface);
  }
  .tenant-table :is(th, td):is(:first-child, :nth-child(2), :last-child) {
    position: sticky;
    z-index: 1;
    background-color: inherit;
  }
  .tenant-table :is(th, td):first-child {
    inset-inline-start: 0;
  }
  .tenant-table :is(th, td):nth-child(2) {
    inset-inline-start: var(--tenant-check-width);
  }
  .tenant-table :is(th, td):last-child {
    inset-inline-end: 0;
  }
  .tenant-table td {
    font-size: 14px;
  }
  .tenant-name {
    gap: 3px;
  }
  .tenant-name strong {
    display: -webkit-box;
    font-size: 14px;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
  }
  .tenant-name small {
    line-height: 1.2;
  }
  .tenant-table td.tenant-last-active {
    font-family: inherit;
    font-size: 13px;
  }
  .tenant-status::before {
    flex: none;
  }
  .tenant-number {
    font-size: 13px;
  }
}

@container tenant-table (width < 808px) {
  .tenant-table :is(th, td):nth-child(2) {
    box-shadow: 1px 0 var(--sl-border-soft);
  }
  .tenant-table :is(th, td):last-child {
    box-shadow: -1px 0 var(--sl-border-soft);
  }
  .tenant-actions :deep(.row-action-menu) {
    opacity: 1;
  }
}

@media (min-width: 821px) and (max-width: 1350px) {
  .tenant-table {
    /* The 808px table fits at 1156px with the sidebar open. */
    --tenant-column-growth: clamp(0px, calc((100vw - 1156px) / 194), 1px);
    --tenant-check-width: calc(40px + 4 * var(--tenant-column-growth));

    min-width: 808px;
  }
  .tenant-status-col,
  .tenant-node-col,
  .tenant-date-col {
    width: calc(92px + 24 * var(--tenant-column-growth));
  }
  .tenant-number-col {
    width: calc(68px + 28 * var(--tenant-column-growth));
  }
  .tenant-resource-col {
    width: calc(104px + 22 * var(--tenant-column-growth));
  }
  .tenant-runs-col {
    width: calc(100px + 26 * var(--tenant-column-growth));
  }
  .tenant-action-col {
    width: max(
      calc(48px + 12 * var(--tenant-column-growth)),
      calc(var(--sl-dropdown-height) + 14px)
    );
  }
  .tenant-table th,
  .tenant-table td {
    overflow-wrap: anywhere;
  }
}

.tenant-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 56px 20px;
  color: var(--sl-text-primary);
  text-align: center;
}
.tenant-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: var(--sl-bg-hover);
  color: var(--sl-text-subtle);
}
.tenant-empty strong {
  margin-top: 12px;
  font-size: 14px;
  font-weight: 600;
}
.tenant-empty p {
  max-width: 360px;
  margin: 10px 0 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.7;
}
.tenant-empty button {
  margin-top: 16px;
}

@media (max-width: 820px) {
  .tenant-page-heading {
    gap: 10px;
  }
  .tenant-page-heading p {
    margin-top: 2px;
  }
  .tenant-page > .admin-list-panel {
    box-shadow:
      0 1px 2px rgb(23 24 28 / 3%),
      0 4px 16px rgb(23 24 28 / 4%);
  }
  :global([data-theme='dark'] .tenant-page > .admin-list-panel) {
    box-shadow:
      0 1px 2px rgb(0 0 0 / 30%),
      0 4px 16px rgb(0 0 0 / 18%);
  }
  .tenant-toolbar {
    row-gap: 4px;
    padding-block: 8px;
  }
  .tenant-toolbar .admin-status-tabs {
    flex-wrap: wrap;
    column-gap: 1px;
    overflow: visible;
  }
  .tenant-toolbar .admin-status-tabs button {
    padding-inline: 8px;
  }
  .tenant-check {
    position: absolute;
    inset-block-start: 1px;
    inset-inline-end: 14px;
    z-index: 1;
  }
  .tenant-check label {
    display: flex;
    width: 44px;
    height: 44px;
    align-items: center;
    justify-content: flex-end;
    cursor: pointer;
  }
  .tenant-identity-button {
    width: calc(100% - 44px);
  }
  .tenant-identity {
    gap: 10px;
  }
  .tenant-avatar {
    height: 30px;
    flex-basis: 30px;
    font-size: 15px;
    font-weight: 700;
    line-height: normal;
  }
  .tenant-name {
    gap: 2px;
  }
  .tenant-name small {
    font-size: 10.5px;
    line-height: 1.2;
  }
  .tenant-table {
    display: block;
    min-width: 0;
  }

  .tenant-table colgroup,
  .tenant-table thead {
    display: none;
  }

  .tenant-table tbody,
  .tenant-table tr,
  .tenant-table td {
    display: block;
  }

  .tenant-table tr {
    position: relative;
    padding: 12px 14px 5px;
    border-bottom: 1px solid var(--sl-border-default);
  }
  .tenant-table tbody tr.is-selected {
    background: var(--sl-brand-soft);
    box-shadow: inset 2px 0 var(--sl-accent);
  }

  .tenant-table td,
  .tenant-table td:first-child {
    height: auto;
    padding: 3px 0;
    border: 0;
  }
  .tenant-table td.tenant-check {
    padding: 0;
  }
  .tenant-table td[data-label=''] {
    padding-bottom: 6px;
  }

  .tenant-table td[data-label]:not([data-label=''], .tenant-mobile-hidden) {
    display: flex;
    min-height: 22.5px;
    align-items: baseline;
    gap: 10px;
    line-height: 16.5px;
  }
  .tenant-table td.tenant-last-active {
    min-height: 23px;
    font-family: inherit;
    font-size: 12px;
  }
  .tenant-table td.tenant-number {
    font-size: 11.5px;
  }
  .tenant-status {
    font-size: 12px;
    font-weight: 500;
    line-height: 1;
  }
  .tenant-status::before {
    flex: none;
  }

  .tenant-table td[data-label]:not([data-label=''])::before {
    min-width: 76px;
    max-width: 50%;
    flex-shrink: 0;
    color: var(--sl-text-subtle);
    content: attr(data-label);
    font-family: var(--admin-font-family);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
    overflow-wrap: anywhere;
  }

  .tenant-table .tenant-actions {
    display: flex;
    justify-content: flex-end;
    padding: 0;
  }
  .tenant-table .tenant-mobile-hidden {
    display: none;
  }
}
</style>
