<template>
  <AdminLayout>
    <div class="admin-list-page platform-members-page">
      <div class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1 ref="pageHeading" tabindex="-1">
            {{ t('management.platformMembersTitle') }}
            <span v-if="counts.total" class="admin-heading-count">{{
              counts.total
            }}</span>
          </h1>
          <p>{{ t('management.platformMembersSubtitle') }}</p>
        </div>
      </div>

      <div class="platform-members-data-note">
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 11v5M12 8h.01" />
        </svg>
        <i18n-t
          keypath="management.platformMembersDataNote"
          tag="p"
          scope="global"
        >
          <template #label>
            <strong>{{ t('management.platformTenantsDataLabel') }}</strong>
          </template>
        </i18n-t>
      </div>

      <div v-if="loading" class="sr-only" role="status">
        {{ t('common.loading') }}
      </div>
      <section class="admin-list-panel">
        <form
          v-if="
            hasLoaded &&
            (loading || totalCount || rows.length || hasFilters || searchInput)
          "
          class="admin-list-toolbar platform-members-toolbar"
          @submit.prevent="applyFilters"
        >
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('management.memberStatus')"
          >
            <button
              v-for="segment in segments"
              :key="segment.value"
              type="button"
              :aria-pressed="statusFilter === segment.value"
              @click="selectStatus(segment.value)"
            >
              {{ segment.label }} <small>{{ segment.count }}</small>
            </button>
          </div>
          <div
            class="admin-toolbar-search platform-list-search platform-list-search-compact"
          >
            <Search :size="14" aria-hidden="true" />
            <input
              ref="searchField"
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('management.platformMembersSearch')"
              @input="queueSearch"
              @keydown.enter.prevent="applyFilters"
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
          <div class="platform-members-filters">
            <div class="platform-members-filter-selects">
              <BaseSelect
                v-model="tenantFilter"
                class="admin-filter-chip platform-members-select"
                :class="{ 'is-set': tenantFilter }"
                :full-width="false"
                filter-menu
                :aria-label="
                  tenantFilter
                    ? tenantFilterLabel
                    : t('management.memberTenant')
                "
                :title="tenantFilter ? tenantFilterLabel : undefined"
                @update:model-value="applyFilters"
              >
                <template #selected>
                  <span class="admin-filter-label">
                    <Plus v-if="!tenantFilter" :size="12" aria-hidden="true" />
                    <span class="truncate">{{ tenantFilterLabel }}</span>
                  </span>
                </template>
                <template #option="{ option }">
                  <span class="platform-members-tenant-option">{{
                    option.label
                  }}</span>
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
                v-model="roleFilter"
                class="admin-filter-chip platform-members-select platform-members-role-select"
                :class="{ 'is-set': roleFilter }"
                :full-width="false"
                filter-menu
                :aria-label="
                  roleFilter
                    ? roleFilterLabel
                    : t('management.memberRoleColumn')
                "
                :title="roleFilter ? roleFilterLabel : undefined"
                @update:model-value="applyFilters"
              >
                <template #selected>
                  <span class="admin-filter-label">
                    <Plus v-if="!roleFilter" :size="12" aria-hidden="true" />
                    <span class="truncate"
                      ><span
                        :class="{ 'platform-members-role-prefix': roleFilter }"
                        >{{ t('management.memberRoleColumn')
                        }}<template v-if="roleFilter">：</template></span
                      >{{ selectedRole }}</span
                    >
                  </span>
                </template>
                <option value="">{{ t('management.allRoles') }}</option>
                <option value="tenant_admin">
                  {{ t('management.memberRoleTenantAdmin') }}
                </option>
                <option value="member">{{ t('management.memberRole') }}</option>
              </BaseSelect>
            </div>
            <BaseButton
              v-if="hasFilters || searchInput"
              class="platform-members-clear"
              :aria-label="t('management.memberClearFilters')"
              :title="t('management.memberClearFilters')"
              size="sm"
              type="button"
              variant="ghost"
              @click="resetFilters"
            >
              <FilterX
                class="platform-members-clear-icon"
                :size="15"
                aria-hidden="true"
              />
              <span class="platform-members-clear-text">{{
                t('management.memberClearFilters')
              }}</span>
            </BaseButton>
          </div>
        </form>

        <div v-if="error" class="platform-members-load-error">
          <ListResultState error :error-message="t(error)">
            <template #retry-action>
              <BaseButton
                class="platform-members-retry"
                :aria-disabled="loading"
                @click="fetchMembers($event.currentTarget)"
              >
                <RefreshCw
                  :size="14"
                  :stroke-width="1.8"
                  :class="{ 'motion-safe:animate-spin': loading }"
                  aria-hidden="true"
                />
                {{ t('common.tryAgain') }}
              </BaseButton>
            </template>
          </ListResultState>
        </div>
        <div
          v-else-if="loading && !rows.length"
          class="platform-members-skeleton"
          aria-hidden="true"
        >
          <div
            v-for="row in 7"
            :key="row"
            class="platform-members-skeleton-row"
          >
            <div
              class="platform-members-skeleton-shape platform-members-skeleton-avatar"
            />
            <div>
              <div
                class="platform-members-skeleton-shape platform-members-skeleton-name"
              />
              <div
                class="platform-members-skeleton-shape platform-members-skeleton-detail"
              />
            </div>
            <div class="platform-members-skeleton-shape" />
            <div class="platform-members-skeleton-shape" />
          </div>
        </div>
        <template v-else>
          <div
            v-if="rows.length"
            class="platform-members-table-wrap"
            role="region"
            :aria-busy="loading"
            :aria-label="t('management.platformMembersTitle')"
            tabindex="0"
          >
            <table class="platform-members-table">
              <colgroup>
                <col />
                <col class="platform-members-tenant-col" />
                <col class="platform-members-role-col" />
                <col class="platform-members-status-col" />
                <col class="platform-members-keys-col" />
                <col class="platform-members-date-col" />
                <col class="platform-members-actions-col" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">
                    {{ t('management.platformMembersMember') }}
                  </th>
                  <th scope="col">{{ t('management.memberTenant') }}</th>
                  <th scope="col">{{ t('management.memberRoleColumn') }}</th>
                  <th scope="col">{{ t('management.memberStatus') }}</th>
                  <th scope="col" class="platform-members-keys-cell">
                    {{ t('management.memberApiKeys') }}
                  </th>
                  <th scope="col" class="platform-members-date-cell">
                    {{ t('management.memberLastLogin') }}
                  </th>
                  <th scope="col">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in rows"
                  :key="`${row.id}-${row.tenant.uuid}`"
                  @click="openOwnership(row)"
                >
                  <td>
                    <button
                      type="button"
                      class="platform-members-identity-button"
                      :aria-label="
                        t('management.memberViewOwnership') +
                        ' — ' +
                        (row.name || row.email || row.username)
                      "
                      @click.stop="openOwnership(row)"
                    >
                      <span class="platform-members-identity">
                        <span
                          class="platform-members-avatar"
                          aria-hidden="true"
                          >{{ initial(row) }}</span
                        >
                        <span class="platform-members-name">
                          <strong :title="row.name">{{ row.name }}</strong
                          ><small :title="row.email || row.username">{{
                            row.email || row.username
                          }}</small>
                        </span>
                      </span>
                    </button>
                  </td>
                  <td :data-label="t('management.memberTenant')">
                    <span class="platform-members-tenant-name">{{
                      row.tenant.name
                    }}</span>
                  </td>
                  <td :data-label="t('management.memberRoleColumn')">
                    <span
                      class="platform-members-role"
                      :class="{ 'is-admin': row.role === 'tenant_admin' }"
                      >{{ roleLabel(row.role) }}</span
                    >
                  </td>
                  <td :data-label="t('management.memberStatus')">
                    <span
                      class="platform-members-status"
                      :class="'is-' + row.status"
                      >{{ statusLabel(row.status) }}</span
                    >
                  </td>
                  <td
                    :data-label="t('management.memberApiKeys')"
                    class="platform-members-number platform-members-keys-cell"
                  >
                    {{
                      row.role === 'tenant_admin'
                        ? t('management.memberApiKeyCount', {
                            count: row.api_key_count
                          })
                        : '—'
                    }}
                  </td>
                  <td
                    :data-label="t('management.memberLastLogin')"
                    class="platform-members-number platform-members-date-cell"
                  >
                    <span :title="formatDate(row.last_login)">
                      {{ formatLastLogin(row.last_login) }}
                    </span>
                  </td>
                  <td class="platform-members-actions" @click.stop>
                    <RowActionMenu
                      :label="
                        t('common.moreActions') +
                        ' — ' +
                        (row.name || row.email || row.username)
                      "
                      :actions="memberActions(row)"
                      mobile-sheet
                      prototype-desktop
                      @select="(action) => handleMemberAction(action, row)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div
            v-else-if="hasFilters"
            class="platform-members-empty"
            role="status"
          >
            <span class="platform-members-empty-icon">
              <AdminNavIcon name="search" width="22" height="22" />
            </span>
            <strong>{{ t('management.memberNoResults') }}</strong>
            <p>
              {{
                search
                  ? t('management.memberNoResultsSearch', { query: search })
                  : t('management.memberNoResultsDescription')
              }}
            </p>
            <BaseButton
              class="platform-members-empty-clear"
              size="sm"
              variant="secondary"
              @click="resetFilters"
            >
              {{ t('management.memberClearFilters') }}
            </BaseButton>
          </div>
          <div v-else class="platform-members-empty" role="status">
            <span class="platform-members-empty-icon">
              <AdminNavIcon name="users" width="22" height="22" />
            </span>
            <strong>{{ t('management.platformMembersEmpty') }}</strong>
            <p>{{ t('management.platformMembersEmptyDescription') }}</p>
          </div>
          <PaginationBar
            v-if="totalCount"
            class="admin-pagination-touch-layout platform-members-pagination"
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
        :show="!!ownership"
        :title="ownership?.name || ''"
        :subtitle="ownership?.email || ownership?.username || ''"
        width="5xl"
        panel-class="platform-summary-drawer platform-member-drawer"
        @close="ownership = null"
      >
        <template #close-icon>
          <AdminNavIcon name="close" width="16" height="16" />
        </template>
        <div v-if="ownership" class="platform-member-ownership">
          <p class="platform-member-ownership-hint">
            <AdminNavIcon name="lock" width="16" height="16" />
            <i18n-t
              keypath="management.memberOwnershipHint"
              tag="span"
              scope="global"
            >
              <template #summary>
                <strong>{{ t('management.memberOwnershipSummary') }}</strong>
              </template>
            </i18n-t>
          </p>
          <section>
            <h3>{{ t('management.memberOwnershipSection') }}</h3>
            <dl>
              <div>
                <dt>{{ t('management.memberTenant') }}</dt>
                <dd>
                  <strong>{{ ownership.tenant.name }}</strong>
                </dd>
              </div>
              <div>
                <dt>{{ t('management.memberRoleColumn') }}</dt>
                <dd>{{ roleLabel(ownership.role) }}</dd>
              </div>
              <div>
                <dt>{{ t('management.memberStatus') }}</dt>
                <dd>
                  <span
                    class="platform-member-status-dot"
                    :class="`is-${ownership.status}`"
                    aria-hidden="true"
                  />
                  {{ statusLabel(ownership.status) }}
                </dd>
              </div>
              <div>
                <dt>{{ t('management.memberLastLogin') }}</dt>
                <dd>
                  {{
                    ownership.last_login
                      ? formatDate(ownership.last_login)
                      : t('management.memberNeverLogin')
                  }}
                </dd>
              </div>
              <div v-if="ownership.role === 'tenant_admin'">
                <dt>{{ t('management.memberApiKeys') }}</dt>
                <dd>
                  {{
                    t('management.memberApiKeyCount', {
                      count: ownership.api_key_count
                    })
                  }}
                </dd>
              </div>
            </dl>
          </section>
        </div>
        <template #footer>
          <div class="platform-summary-actions">
            <BaseButton
              size="sm"
              variant="primary"
              :loading="startingTenantId === ownership.tenant.uuid"
              :disabled="loading || !!error || !!startingTenantId"
              @click="enterCurrentTenant(ownership.tenant.uuid)"
            >
              <AdminNavIcon name="shield" width="14" height="14" />
              {{ t('management.enterTenant') }}
            </BaseButton>
            <BaseButton
              class="platform-member-footer-close"
              variant="outline"
              size="sm"
              @click="ownership = null"
            >
              {{ t('common.close') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  Eye,
  FilterX,
  KeyRound,
  Plus,
  RefreshCw,
  Search,
  Shield,
  X
} from '@lucide/vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import AdminNavIcon from '@/admin/layout/AdminNavIcon.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import { apiKeyLastUsedLabel, dateTimeLabel } from '@/admin/utils/apiKeyTime'
import { getPlatformMembers, getPlatformTenants } from '@/api/platform'
import { useEnterTenant } from './useEnterTenant'

const { t, locale } = useI18n()
const router = useRouter()
const { enterTenant, startingTenantId } = useEnterTenant()

const rows = ref([])
const tenants = ref([])
const loading = ref(true)
const hasLoaded = ref(false)
const error = ref('')
const totalCount = ref(0)
const counts = ref({ active: 0, invited: 0, disabled: 0 })
const currentPage = ref(1)
const pageSize = ref(20)
const pageHeading = ref(null)
const searchField = ref(null)
const searchInput = ref('')
const search = ref('')
const tenantFilter = ref('')
const roleFilter = ref('')
const statusFilter = ref('')

const ownership = ref(null)
let membersRequest = 0
let searchTimer

const hasFilters = computed(
  () =>
    !!search.value ||
    !!tenantFilter.value ||
    !!roleFilter.value ||
    !!statusFilter.value
)

const tenantFilterLabel = computed(() => {
  const label = t('management.platformTenant')
  const name = tenants.value.find(
    (tenant) => tenant.uuid === tenantFilter.value
  )?.name
  return name ? `${label}：${name}` : label
})

const selectedRole = computed(() =>
  roleFilter.value ? roleLabel(roleFilter.value) : ''
)
const roleFilterLabel = computed(() => {
  const label = t('management.memberRoleColumn')
  return selectedRole.value ? `${label}：${selectedRole.value}` : label
})

const segments = computed(() => [
  {
    value: '',
    label: t('management.allStatuses'),
    count: counts.value.total || 0
  },
  {
    value: 'active',
    label: t('management.tenantActive'),
    count: counts.value.active || 0
  },
  {
    value: 'invited',
    label: t('management.memberStatusInvited'),
    count: counts.value.invited || 0
  },
  {
    value: 'disabled',
    label: t('management.tenantSuspended'),
    count: counts.value.disabled || 0
  }
])

function initial(row) {
  return (row.name || row.username || 'M').trim().charAt(0).toUpperCase()
}

function roleLabel(role) {
  return role === 'tenant_admin'
    ? t('management.memberRoleTenantAdmin')
    : t('management.memberRole')
}

function statusLabel(status) {
  if (status === 'disabled') return t('management.tenantSuspended')
  if (status === 'invited') return t('management.memberStatusInvited')
  return t('management.tenantActive')
}

function formatDate(value) {
  return dateTimeLabel(value, locale.value)
}

function formatLastLogin(value) {
  return value
    ? apiKeyLastUsedLabel(value, t, Date.now(), locale.value)
    : t('management.memberNeverLogin')
}

async function fetchMembers(retryButton = null) {
  if (retryButton && loading.value) return
  const request = ++membersRequest
  const hadDirectory = hasLoaded.value
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value
    }
    if (search.value) params.search = search.value
    if (tenantFilter.value) params.tenant = tenantFilter.value
    if (roleFilter.value) params.role = roleFilter.value
    if (statusFilter.value) params.status = statusFilter.value
    const data = await getPlatformMembers(params)
    if (request !== membersRequest) return
    const restoreRetryFocus =
      retryButton && document.activeElement === retryButton
    rows.value = data?.results || []
    totalCount.value = data?.count || 0
    const segmentCounts = data?.counts || {}
    counts.value = {
      active: segmentCounts.active || 0,
      invited: segmentCounts.invited || 0,
      disabled: segmentCounts.disabled || 0,
      total:
        (segmentCounts.active || 0) +
        (segmentCounts.invited || 0) +
        (segmentCounts.disabled || 0)
    }
    error.value = ''
    hasLoaded.value = true
    if (restoreRetryFocus) {
      nextTick(() => {
        if (
          request !== membersRequest ||
          ![retryButton, document.body].includes(document.activeElement)
        )
          return
        const target = (hadDirectory && searchField.value) || pageHeading.value
        target?.focus()
      })
    }
  } catch (err) {
    if (request !== membersRequest) return
    error.value = 'management.platformMembersLoadFailed'
  } finally {
    if (request === membersRequest) loading.value = false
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
  fetchMembers()
}

function selectStatus(value) {
  statusFilter.value = value
  applyFilters()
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
  tenantFilter.value = ''
  roleFilter.value = ''
  statusFilter.value = ''
  currentPage.value = 1
  fetchMembers()
  nextTick(() => searchField.value?.focus())
}

function goToPage(page) {
  if (page === currentPage.value) return
  currentPage.value = page
  fetchMembers()
}

function handlePageSizeChange() {
  currentPage.value = 1
  fetchMembers()
}

function openOwnership(row) {
  nextTick(() => {
    ownership.value = row
  })
}

function memberActions(row) {
  const actions = [
    {
      key: 'enter',
      label: t('management.enterTenant'),
      icon: Shield,
      disabled: loading.value || !!startingTenantId.value,
      loading: startingTenantId.value === row.tenant.uuid
    },
    {
      key: 'ownership',
      label: t('management.memberViewOwnership'),
      icon: Eye
    }
  ]
  if (row.role === 'tenant_admin') {
    actions.push({
      key: 'api-keys',
      label: t('management.memberViewCreatedApiKeys'),
      icon: KeyRound
    })
  }
  return actions
}

function handleMemberAction(action, row) {
  if (action === 'enter') enterCurrentTenant(row.tenant.uuid)
  if (action === 'ownership') openOwnership(row)
  if (action === 'api-keys' && row.role === 'tenant_admin') {
    return router.push({
      name: 'ManagementPlatformApiKeys',
      query: { tenant: row.tenant.uuid, created_by: row.username }
    })
  }
}

function enterCurrentTenant(tenantId) {
  if (!loading.value && !error.value) enterTenant(tenantId)
}

onMounted(() => {
  fetchTenants()
  fetchMembers()
})
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  membersRequest += 1
})
</script>

<style scoped>
.platform-member-ownership {
  --platform-member-active-dot: #1fa56f;
  --platform-member-invited-dot: #c27a0a;
  --platform-member-hint-icon: #3b78d8;

  display: grid;
  gap: 16px;
}
.platform-member-ownership-hint {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(59 120 216 / 22%);
  border-radius: 8px;
  background: #e8f0fd;
  color: #265aaf;
  font-size: 12.5px;
  line-height: 1.55;
}
.platform-member-ownership-hint svg {
  flex: none;
  margin-top: 2px;
  color: var(--platform-member-hint-icon);
}
.platform-member-ownership-hint span {
  min-width: 0;
  overflow-wrap: anywhere;
}
.platform-member-ownership-hint strong {
  font-weight: 600;
}
.platform-member-ownership section h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 10px;
  margin: 0;
  padding: 0;
  color: var(--sl-text-subtle);
  font-family: var(--sl-font-mono, monospace);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.09em;
  line-height: 10px;
  text-transform: uppercase;
}
.platform-member-ownership section h3::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.platform-member-ownership dl {
  display: grid;
  align-items: baseline;
  grid-template-columns: 110px minmax(0, 1fr);
  column-gap: 12px;
  row-gap: 9px;
  margin: 24px 0 14px;
}
.platform-member-ownership dl > div {
  display: contents;
}
.platform-member-ownership dt {
  overflow-wrap: anywhere;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
}
.platform-member-ownership dd {
  min-width: 0;
  overflow-wrap: anywhere;
  color: var(--sl-text-primary);
  font-size: 12.5px;
  line-height: 1.5;
}
.platform-member-status-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 6px;
  border-radius: 999px;
  background: var(--platform-member-active-dot);
}
.platform-member-status-dot.is-invited {
  background: var(--platform-member-invited-dot);
}
.platform-member-status-dot.is-disabled {
  background: var(--sl-text-subtle);
}
:global([data-theme='dark'] .platform-member-ownership) {
  --platform-member-active-dot: #49d39a;
  --platform-member-invited-dot: #efb04c;
  --platform-member-hint-icon: #7fb0f5;
}
:global([data-theme='dark'] .platform-member-ownership-hint) {
  border-color: rgb(127 176 245 / 22%);
  background: rgb(127 176 245 / 14%);
  color: #7fb0f5;
}
.platform-member-footer-close {
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
}
@media (hover: hover) {
  .platform-member-footer-close:hover {
    border-color: var(--sl-border-strong);
    background: var(--sl-bg-hover);
  }
}
:global(.platform-member-drawer [data-drawer-header] button) {
  color: var(--sl-text-muted);
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  :global(.platform-member-drawer [data-drawer-header] button) {
    width: 44px;
    height: 44px;
    margin-block: -7px;
    margin-inline: 3px -7px;
  }
}
@media (min-width: 821px) and ((any-pointer: coarse) or (hover: none)) {
  :global(.platform-member-drawer [data-drawer-footer]) {
    padding-block: 7px;
  }
  :global(
    :root:has(.layout-admin)
      .platform-member-drawer
      [data-drawer-footer]
      [data-ui-button]
  ) {
    min-width: 44px;
    min-height: 44px;
  }
}
@media (max-width: 820px) {
  .platform-member-ownership dl {
    grid-template-columns: 88px minmax(0, 1fr);
  }
}
</style>

<style scoped>
.platform-members-page {
  min-width: 0;
}
.platform-members-page .admin-page-heading {
  min-height: 0;
}
.platform-members-page .admin-page-heading h1 {
  display: block;
}
.platform-members-page .admin-heading-count {
  font-family: var(--sl-font-mono, monospace);
  white-space: nowrap;
}
.platform-members-data-note {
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
.platform-members-data-note > svg {
  flex: none;
  margin-top: 2px;
  color: #c27a0a;
}
.platform-members-data-note p {
  min-width: 0;
  overflow-wrap: anywhere;
}
.platform-members-data-note strong {
  font-weight: 600;
}
:global([data-theme='dark'] .platform-members-data-note) {
  border-color: rgb(239 176 76 / 22%);
  background: rgb(239 176 76 / 14%);
  color: #edbd69;
}
:global([data-theme='dark'] .platform-members-data-note > svg) {
  color: #efb04c;
}
.platform-members-pagination {
  row-gap: 4px;
}
@media (max-width: 820px) {
  .platform-members-pagination {
    padding-block: 2px;
  }
}
@media (max-width: 360px) {
  .platform-members-pagination {
    padding-inline: 8px;
  }
}
@media (max-width: 360px) and (any-pointer: coarse) {
  .platform-members-pagination.admin-pagination-numbered {
    column-gap: 2px;
    padding-inline: 0;
  }
  .platform-members-pagination :deep(.admin-page-nav) {
    gap: 0;
  }
}
.platform-members-toolbar .admin-toolbar-search {
  gap: 7px;
  padding-inline: 14px;
}
.platform-members-toolbar .admin-toolbar-search > svg {
  flex: none;
}
.platform-members-toolbar .admin-toolbar-search input {
  padding-inline: 0;
}
.platform-members-toolbar .admin-status-tabs {
  gap: 2px;
}
.platform-members-toolbar .admin-status-tabs button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  line-height: 1;
}
.platform-members-toolbar .admin-status-tabs small {
  margin-left: 0;
  color: var(--sl-text-subtle);
  font: 500 10px / 1 var(--sl-font-mono, monospace);
}
.platform-members-toolbar .admin-status-tabs button[aria-pressed='true'] small {
  color: var(--sl-brand-strong);
}
.platform-members-select {
  max-width: 100%;
}
.platform-members-filters,
.platform-members-filter-selects {
  display: contents;
}
.platform-members-select .admin-filter-label {
  max-width: 100%;
}
.platform-members-select .admin-filter-label svg {
  flex: none;
}
.platform-members-clear-icon {
  display: none;
}
.platform-members-select:not(.is-set) :deep(button[role='combobox']) {
  width: 100%;
  font-size: 12px;
}
.platform-members-tenant-option,
.platform-members-tenant-name {
  min-width: 0;
  overflow-wrap: anywhere;
}
.platform-members-tenant-name {
  color: var(--sl-text-primary);
  font-weight: 600;
  line-height: 1.3;
}
.platform-members-table-wrap {
  container-type: inline-size;
  overflow-x: auto;
}
.platform-members-table {
  width: 100%;
  min-width: 0;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
}
.platform-members-table th {
  height: 40px;
  padding: 0 0 0 16px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  text-align: left;
}
.platform-members-table td {
  height: 56px;
  padding: 8px 0 8px 16px;
  border-top: 1px solid var(--sl-border-default);
  color: var(--sl-text-secondary);
  font-size: 12.5px;
}
.platform-members-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.platform-members-table tbody tr {
  cursor: pointer;
}
.platform-members-tenant-col {
  width: 146px;
}
.platform-members-role-col {
  width: 116px;
}
.platform-members-status-col {
  width: 106px;
}
.platform-members-keys-col {
  width: 126px;
}
.platform-members-date-col {
  width: 116px;
}
.platform-members-actions-col {
  width: 76px;
}
.platform-members-identity {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
}
.platform-members-identity-button {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
}
.platform-members-identity-button:focus-visible {
  border-radius: 6px;
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
.platform-members-identity-button:hover .platform-members-name strong {
  color: var(--sl-brand-strong);
}
.platform-members-avatar {
  display: grid;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 50%;
  background: linear-gradient(135deg, #8aa5fa, #6384f4);
  color: white;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
}
.platform-members-name {
  display: grid;
  min-width: 0;
  gap: 3px;
}
.platform-members-name strong,
.platform-members-name small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.platform-members-name strong {
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
}
.platform-members-name small {
  color: var(--sl-text-subtle);
  font: 12px / 1.2 var(--sl-font-mono, monospace);
}
.platform-members-role {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  padding: 3px 10px;
  border-radius: 6px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
  overflow-wrap: anywhere;
}
.platform-members-role.is-admin {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.platform-members-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  line-height: 1;
  overflow-wrap: anywhere;
}
.platform-members-status::before {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--sl-success);
  content: '';
}
.platform-members-status.is-invited::before {
  background: #c27a0a;
}
.platform-members-status.is-disabled::before {
  background: var(--sl-text-muted);
}
.platform-members-number {
  font-family: monospace;
}
.platform-members-actions {
  text-align: center;
}
.platform-members-actions :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
  stroke-width: 1.8;
  transform: rotate(90deg);
}
@media (hover: hover) and (min-width: 821px) {
  .platform-members-actions :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 0.12s;
  }
  .platform-members-table tr:hover :deep(.row-action-menu),
  .platform-members-table tr:focus-within :deep(.row-action-menu),
  .platform-members-actions :deep(.row-action-menu-open) {
    opacity: 1;
  }
}
@media (min-width: 821px) {
  .platform-members-table tr {
    background-color: var(--sl-bg-surface);
  }
  .platform-members-table :is(th, td):is(:first-child, :last-child) {
    position: sticky;
    z-index: 1;
    background-color: inherit;
  }
  .platform-members-table :is(th, td):first-child {
    inset-inline-start: 0;
  }
  .platform-members-table :is(th, td):last-child {
    inset-inline-end: 0;
  }
  .platform-members-table td {
    font-size: 14.5px;
  }
  .platform-members-name strong {
    font-size: 14px;
  }
  .platform-members-status {
    font-size: 13.5px;
  }
  @container (width < 910px) {
    .platform-members-table :is(th, td) {
      padding-inline: 12px 4px;
      overflow-wrap: anywhere;
    }
    .platform-members-tenant-col {
      width: clamp(98px, 17cqi, 120px);
    }
    .platform-members-role-col {
      width: 108px;
    }
    .platform-members-status-col {
      width: clamp(80px, 12cqi, 88px);
    }
    .platform-members-keys-col {
      width: 100px;
    }
    .platform-members-date-col {
      width: 104px;
    }
    .platform-members-actions-col {
      width: 56px;
    }
    .platform-members-table .platform-members-actions {
      padding-inline: 0;
    }
    .platform-members-identity {
      gap: 8px;
    }
    .platform-members-role {
      padding-inline: 6px;
    }
  }
  @container (width < 720px) {
    .platform-members-keys-col,
    .platform-members-keys-cell {
      display: none;
    }
  }
  @container (width < 580px) {
    .platform-members-date-col,
    .platform-members-date-cell {
      display: none;
    }
  }
}
.platform-members-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
.platform-members-load-error .platform-members-retry[data-variant='primary'] {
  height: 36px;
  gap: 6px;
  padding-inline: 18px;
  color: #0f1530;
}
.platform-members-retry[aria-disabled='true'] {
  cursor: wait;
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .platform-members-retry {
    position: relative;
  }
  .platform-members-retry::after {
    position: absolute;
    inset: -5px 0;
    content: '';
  }
}
.platform-members-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) minmax(0, 80px) minmax(0, 60px);
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
}
.platform-members-skeleton-shape {
  height: 14px;
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    rgb(var(--sl-bg-selected-rgb)) 25%,
    var(--sl-bg-hover) 50%,
    rgb(var(--sl-bg-selected-rgb)) 75%
  );
  background-size: 200% 100%;
}
.platform-members-skeleton-avatar {
  height: 30px;
  border-radius: 6px;
}
.platform-members-skeleton-name {
  width: 60%;
  height: 12px;
  margin-bottom: 6px;
}
.platform-members-skeleton-detail {
  width: 35%;
  height: 9px;
}
@media (max-width: 820px) {
  .admin-list-panel:has(> .platform-members-skeleton:first-child) {
    overflow: hidden;
  }
  .admin-list-panel:has(
    > .platform-members-skeleton:first-child,
    > .platform-members-empty
  ) {
    box-shadow:
      0 1px 2px rgb(23 24 28 / 3%),
      0 4px 16px rgb(23 24 28 / 4%);
  }
  :global(
    :root[data-theme='dark']
      .admin-list-panel:has(
        > .platform-members-skeleton:first-child,
        > .platform-members-empty
      )
  ) {
    box-shadow:
      0 1px 2px rgb(0 0 0 / 30%),
      0 4px 16px rgb(0 0 0 / 18%);
  }
}
@media (prefers-reduced-motion: no-preference) {
  .platform-members-skeleton-shape {
    animation: platform-members-shimmer 1.3s linear infinite;
  }
}
@keyframes platform-members-shimmer {
  to {
    background-position: -200% 0;
  }
}
.platform-members-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  color: var(--sl-text-primary);
  text-align: center;
}
.platform-members-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.platform-members-empty strong {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.platform-members-empty p {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.platform-members-empty-clear {
  height: 36px;
  min-width: 44px;
  margin-top: 4px;
  padding: 0 18px;
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  line-height: 1;
  letter-spacing: normal;
}
.platform-members-empty-clear:focus-visible {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
@media (hover: hover) {
  .platform-members-empty-clear:hover {
    border-color: var(--sl-border-strong);
    background: var(--sl-bg-hover);
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .platform-members-empty-clear {
    position: relative;
  }
  .platform-members-empty-clear::after {
    position: absolute;
    inset: -5px 0;
    content: '';
  }
}
@media (max-width: 820px) {
  .platform-members-page .admin-page-heading p {
    margin-top: 2px;
  }
  .platform-members-toolbar {
    row-gap: 4px;
    padding-block: 8px;
  }
  .platform-members-toolbar .admin-status-tabs {
    flex-wrap: wrap;
    column-gap: 1px;
    overflow: visible;
  }
  .platform-members-toolbar .admin-status-tabs button {
    padding-inline: 8px;
  }
  .platform-members-filters:has(> .platform-members-clear) {
    display: flex;
    max-width: 100%;
    align-items: center;
    gap: 8px;
  }
  .platform-members-filters:has(> .platform-members-clear)
    .platform-members-select {
    min-width: min(90px, 35%);
    max-width: 210px;
  }
  .platform-members-filters .platform-members-role-select.is-set {
    min-width: min(128px, 42%);
  }
  .platform-members-role-prefix {
    display: none;
  }
  .platform-members-clear {
    width: 44px;
    height: 44px;
    flex: 0 0 44px;
    padding: 0;
  }
  .platform-members-clear-icon {
    display: block;
  }
  .platform-members-clear-text {
    display: none;
  }
  .platform-members-table colgroup,
  .platform-members-table thead {
    display: none;
  }
  .platform-members-table tbody,
  .platform-members-table tr {
    display: block;
  }
  .platform-members-table tr {
    padding: 12px 14px;
    border-bottom: 1px solid var(--sl-border-default);
  }
  .platform-members-table {
    --platform-members-active-dot: #1fa56f;
    --platform-members-invited-dot: #c27a0a;
  }
  :global(:root[data-theme='dark'] .platform-members-table) {
    --platform-members-active-dot: #49d39a;
    --platform-members-invited-dot: #efb04c;
  }
  .platform-members-table td,
  .platform-members-table td:first-child,
  .platform-members-table td:last-child {
    display: flex;
    min-height: 0;
    height: auto;
    align-items: baseline;
    gap: 10px;
    padding: 3px 0;
    border: 0;
    font-size: 12.5px;
    text-align: left;
  }
  .platform-members-table td[data-label]::before {
    color: var(--sl-text-muted);
    content: attr(data-label);
    flex: 0 0 76px;
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
    overflow-wrap: anywhere;
    text-align: left;
  }
  .platform-members-table td:first-child {
    justify-content: flex-start;
    padding-block: 3px 6px;
    text-align: left;
  }
  .platform-members-identity {
    gap: 10px;
  }
  .platform-members-avatar {
    color: var(--sl-on-accent);
  }
  .platform-members-name {
    row-gap: 2px;
  }
  .platform-members-name strong,
  .platform-members-name small {
    overflow: visible;
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .platform-members-name small {
    font-family: 'JetBrains Mono', ui-monospace, monospace;
    font-size: 10.5px;
  }
  .platform-members-tenant-name {
    font-size: 13px;
  }
  .platform-members-role {
    min-height: 20px;
    padding: 2px 9px;
    font-size: 11px;
    line-height: 1;
  }
  :global(
    :root[data-theme='dark']
      .platform-members-table
      .platform-members-role.is-admin
  ) {
    color: var(--sl-accent);
  }
  .platform-members-status {
    font-size: 12px;
  }
  .platform-members-status::before {
    background: var(--platform-members-active-dot);
  }
  .platform-members-status.is-invited::before {
    background: var(--platform-members-invited-dot);
  }
  .platform-members-status.is-disabled::before {
    background: var(--sl-text-subtle);
  }
  .platform-members-table
    td:is(.platform-members-keys-cell, .platform-members-date-cell) {
    display: none;
  }
  .platform-members-actions {
    justify-content: flex-end !important;
    padding: 0 !important;
  }
  .platform-members-actions :deep(.row-action-menu) {
    margin-block: -2px -5px;
    margin-inline-end: -8px;
  }
  .platform-members-actions :deep(.row-action-trigger svg circle) {
    r: 1.2px;
  }
}
@media (max-width: 820px) and (pointer: coarse) {
  .platform-members-toolbar {
    padding-block: 6px 2px;
  }
}
@media (min-width: 821px) and ((any-pointer: coarse) or (hover: none)) {
  .platform-members-pagination.admin-pagination-numbered {
    padding-block: 4px;
  }
  .platform-members-pagination :deep(.admin-page-button) {
    min-width: 44px;
    height: 44px;
  }
  .platform-members-toolbar {
    padding-block: 7px;
  }
  .platform-members-toolbar .admin-status-tabs {
    min-width: min(333px, 100%);
    justify-content: space-between;
  }
  .platform-members-filter-selects {
    display: flex;
    min-width: 0;
    max-width: 100%;
    gap: 8px;
  }
  /* Keep the 44px target inside the toolbar's 28px clear row and its spacing. */
  .platform-members-clear {
    min-width: 44px;
    height: 44px;
    margin-block: -8px;
    padding-block: 8px;
    background-clip: content-box;
  }
}
@media (max-width: 359px) {
  .platform-members-toolbar .admin-status-tabs button {
    padding-inline: 4px;
  }
}
</style>
