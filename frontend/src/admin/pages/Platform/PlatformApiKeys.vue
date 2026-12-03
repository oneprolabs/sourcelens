<template>
  <AdminLayout>
    <div class="admin-list-page platform-api-keys-page">
      <div class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('management.platformApiKeysTitle') }}
            <span
              v-if="!error && statusCounts.all > 0"
              class="admin-heading-count"
              >{{ countLabel(statusCounts.all) }}</span
            >
          </h1>
          <p>{{ t('management.platformApiKeysSubtitle') }}</p>
        </div>
      </div>

      <div class="platform-api-keys-notice" role="note">
        <Info :size="16" :stroke-width="1.8" aria-hidden="true" />
        <p>
          <strong>{{ t('management.platformTenantsDataLabel') }}</strong>
          {{ t('management.platformApiKeysNotice') }}
        </p>
      </div>
      <ApiKeyRiskSummary v-if="!error" :summary="summary" />

      <div v-if="error" class="platform-api-keys-load-error">
        <ListResultState error :error-message="error" @retry="fetchKeys" />
      </div>
      <section v-else class="admin-list-panel">
        <form
          v-if="loading || rows.length || hasFilters || searchInput"
          class="admin-list-toolbar platform-api-keys-toolbar"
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
              {{ segment.label }}
              <small v-if="segment.count != null">{{
                countLabel(segment.count)
              }}</small>
            </button>
          </div>
          <div
            class="admin-toolbar-search platform-list-search platform-list-search-compact"
          >
            <AdminNavIcon name="search" width="14" height="14" />
            <input
              ref="searchField"
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('management.platformApiKeysSearch')"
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
          <div class="platform-api-keys-scope">
            <BaseSelect
              v-model="tenantFilter"
              class="admin-filter-chip platform-api-keys-select"
              :class="{ 'is-set': tenantFilter }"
              :full-width="false"
              filter-menu
              :aria-label="t('management.memberTenant')"
            >
              <template #selected="{ option }">
                <span class="admin-filter-label">
                  <Plus v-if="!tenantFilter" :size="12" aria-hidden="true" />
                  {{ t('management.platformTenant')
                  }}<template v-if="tenantFilter"
                    >：{{ option?.label }}</template
                  >
                </span>
              </template>
              <template #option="{ option }">
                <span class="platform-api-keys-tenant-option">{{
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
            <label v-if="rows.length" class="platform-api-keys-select-page">
              <input
                type="checkbox"
                :checked="allSelected"
                :indeterminate="selectedKeys.length > 0 && !allSelected"
                :disabled="loading || mutating || !!bulkAction"
                @change="selectPage($event.target.checked)"
              />
              <span>{{ t('management.apiKeyBulk.selectPage') }}</span>
            </label>
          </div>
          <button
            v-if="creatorFilter"
            type="button"
            class="platform-api-keys-creator-filter"
            :aria-label="
              t('management.platformApiKeysClearCreator', {
                creator: creatorFilter
              })
            "
            @click="clearCreator"
          >
            <span>{{
              t('management.platformApiKeysCreator', { creator: creatorFilter })
            }}</span>
            <X :size="14" aria-hidden="true" />
          </button>
          <BaseButton
            v-if="hasFilters || searchInput"
            class="platform-api-keys-clear-filters"
            type="button"
            size="sm"
            variant="ghost"
            @click="resetFilters"
          >
            {{ t('management.memberClearFilters') }}
          </BaseButton>
        </form>

        <ApiKeyBulkToolbar
          v-if="selectedKeys.length"
          :count="selectedKeys.length"
          :disabled="loading || mutating || !!bulkAction"
          platform
          @action="openBulk"
          @clear="clearBulkSelection"
        />

        <BaseLoading v-if="loading && !rows.length" />
        <template v-else>
          <div
            v-if="rows.length"
            class="platform-api-keys-table-wrap"
            role="region"
            :aria-label="t('management.platformApiKeysTitle')"
            tabindex="0"
          >
            <table class="platform-api-keys-table">
              <colgroup>
                <col class="platform-api-keys-check-col" />
                <col />
                <col class="platform-api-keys-tenant-col" />
                <col
                  class="platform-api-keys-creator-col platform-api-keys-secondary"
                />
                <col
                  class="platform-api-keys-date-col platform-api-keys-secondary"
                />
                <col class="platform-api-keys-last-used-col" />
                <col class="platform-api-keys-calls-col" />
                <col class="platform-api-keys-status-col" />
                <col class="platform-api-keys-action-col" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">
                    <input
                      type="checkbox"
                      :aria-label="t('management.apiKeyBulk.selectPage')"
                      :checked="allSelected"
                      :indeterminate="selectedKeys.length > 0 && !allSelected"
                      :disabled="
                        loading || mutating || !!bulkAction || !rows.length
                      "
                      @change="selectPage($event.target.checked)"
                    />
                  </th>
                  <th scope="col">{{ t('management.apiKeyName') }}</th>
                  <th scope="col">{{ t('management.memberTenant') }}</th>
                  <th scope="col" class="platform-api-keys-secondary">
                    {{ t('management.apiKeyCreator') }}
                  </th>
                  <th scope="col" class="platform-api-keys-secondary">
                    {{ t('management.apiKeyExpiry') }}
                  </th>
                  <th scope="col">{{ t('management.apiKeyLastUsed') }}</th>
                  <th scope="col">
                    {{ t('management.apiKeyInsights.calls7d') }}
                  </th>
                  <th scope="col">{{ t('management.memberStatus') }}</th>
                  <th scope="col">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in rows"
                  :key="row.uuid"
                  :class="{ 'is-selected': selectedKeys.includes(row.uuid) }"
                  @click="openDetail(row)"
                >
                  <td class="platform-api-keys-check" @click.stop>
                    <label class="platform-api-keys-row-selection">
                      <input
                        v-model="selectedKeys"
                        type="checkbox"
                        :value="row.uuid"
                        :aria-label="
                          t('management.apiKeyBulk.selectKey', {
                            name: row.name
                          })
                        "
                        :disabled="loading || mutating || !!bulkAction"
                      />
                    </label>
                  </td>
                  <td class="platform-api-keys-identity-cell">
                    <div class="platform-api-keys-identity">
                      <span class="platform-api-keys-icon">
                        <svg
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="1.8"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                          aria-hidden="true"
                        >
                          <circle cx="8" cy="15" r="4" />
                          <path d="m11 12 9-9M16 7l3 3" />
                        </svg>
                      </span>
                      <div class="platform-api-keys-name">
                        <button
                          type="button"
                          :aria-label="`${t('management.apiKeyDetail')} — ${row.name}`"
                          :title="row.name"
                          @click.stop="openDetail(row)"
                        >
                          {{ row.name }}
                        </button>
                        <small>{{ maskedKey(row) }}</small>
                      </div>
                    </div>
                  </td>
                  <td :data-label="t('management.memberTenant')">
                    <span
                      class="platform-api-keys-cell-name"
                      :title="row.tenant.name"
                      >{{ row.tenant.name }}</span
                    >
                  </td>
                  <td
                    class="platform-api-keys-mobile-hidden platform-api-keys-secondary"
                    :data-label="t('management.apiKeyCreator')"
                  >
                    <span
                      class="platform-api-keys-cell-name"
                      :title="row.created_by || undefined"
                      >{{ row.created_by || '—' }}</span
                    >
                  </td>
                  <td
                    class="platform-api-keys-mobile-hidden platform-api-keys-secondary"
                    :data-label="t('management.apiKeyExpiry')"
                  >
                    <span :title="dateTimeLabel(row.expires_at)">{{
                      expiryLabel(row)
                    }}</span>
                  </td>
                  <td :data-label="t('management.apiKeyLastUsed')">
                    <span :title="dateTimeLabel(row.last_used_at)"
                      >{{
                        row.last_used_at || !row.unused
                          ? lastUsedLabel(row.last_used_at)
                          : ''
                      }}
                      <span
                        v-if="row.unused"
                        class="platform-api-keys-warning"
                        >{{
                          t(
                            `management.apiKeyInsights.${row.last_used_at ? 'longUnused' : 'neverUsed'}`
                          )
                        }}</span
                      ></span
                    >
                  </td>
                  <td
                    :data-label="t('management.apiKeyInsights.calls7d')"
                    class="platform-api-keys-number platform-api-keys-mobile-hidden"
                  >
                    {{ countLabel(row.calls_7d) }}
                  </td>
                  <td :data-label="t('management.memberStatus')">
                    <span
                      class="platform-api-keys-status"
                      :class="'is-' + publicApiKeyStatus(row.status)"
                      >{{ statusLabel(row.status) }}</span
                    >
                  </td>
                  <td class="platform-api-keys-actions" @click.stop>
                    <RowActionMenu
                      :label="t('common.moreActions') + ' — ' + row.name"
                      mobile-sheet
                      prototype-desktop
                      :actions="[
                        {
                          key: 'detail',
                          label: t('management.apiKeyDetail'),
                          icon: Eye
                        },
                        ...(row.raw_status === 'active'
                          ? [
                              {
                                key: 'disable',
                                label: t('management.apiKeyForceDisable'),
                                icon: Pause,
                                disabled: loading || mutating || !!bulkAction
                              }
                            ]
                          : []),
                        ...(row.status !== 'revoked'
                          ? [
                              {
                                key: 'revoke',
                                label: t('management.apiKeyForceRevoke'),
                                icon: Trash2,
                                divider: true,
                                variant: 'danger',
                                disabled: loading || mutating || !!bulkAction
                              }
                            ]
                          : [])
                      ]"
                      @select="
                        (action, trigger) =>
                          action === 'detail'
                            ? openDetail(row)
                            : forceAction(row, action, trigger)
                      "
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div
            v-else-if="hasFilters"
            class="platform-api-keys-empty"
            role="status"
          >
            <span class="platform-api-keys-empty-icon" aria-hidden="true"
              ><Search :size="22"
            /></span>
            <strong>{{ t('management.memberNoResults') }}</strong>
            <p>
              {{
                search
                  ? t('management.platformApiKeysNoResultsSearch', {
                      query: search
                    })
                  : t('management.platformApiKeysNoResults')
              }}
            </p>
            <BaseButton
              type="button"
              size="sm"
              variant="outline"
              @click="resetFilters"
            >
              {{ t('management.memberClearFilters') }}
            </BaseButton>
          </div>
          <div v-else class="platform-api-keys-empty" role="status">
            <span class="platform-api-keys-empty-icon" aria-hidden="true">
              <svg
                class="platform-api-keys-empty-key"
                viewBox="0 0 24 24"
                fill="none"
              >
                <circle cx="8" cy="15" r="4" />
                <path d="m11 12 9-9M16 7l3 3" />
              </svg>
            </span>
            <strong>{{ t('management.platformApiKeysEmpty') }}</strong>
            <p>{{ t('management.platformApiKeysEmptyDescription') }}</p>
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

      <ApiKeyNotices
        :key="noticeRevision"
        :notices="notices"
        @updated="notices = $event"
      />
      <ApiKeyBulkModal
        v-if="bulkAction"
        :action="bulkAction"
        :keys="bulkSelection"
        platform
        @updated="handleBulkUpdated"
        @close="closeBulk"
      />

      <ApiKeyDetailDrawer
        v-if="detail"
        :selected="detail"
        platform
        @close="detail = null"
      >
        <template #footer="{ detail: loadedKey }">
          <div class="platform-api-key-actions">
            <BaseButton variant="outline" size="sm" @click="detail = null">
              {{ t('common.close') }}
            </BaseButton>
            <BaseButton
              v-if="loadedKey?.raw_status === 'active'"
              :disabled="loading || !!error || mutating || !!bulkAction"
              variant="outline"
              size="sm"
              @click="forceAction(loadedKey, 'disable')"
            >
              {{ t('management.apiKeyForceDisable') }}
            </BaseButton>
            <BaseButton
              v-if="loadedKey && loadedKey.status !== 'revoked'"
              :disabled="loading || !!error || mutating || !!bulkAction"
              variant="danger"
              size="sm"
              class="platform-api-key-revoke"
              @click="forceAction(loadedKey, 'revoke')"
            >
              {{ t('management.apiKeyForceRevoke') }}
            </BaseButton>
          </div>
        </template>
      </ApiKeyDetailDrawer>
      <BaseModal
        :show="!!forceReview"
        :title="
          forceReview
            ? t(
                forceReview.action === 'disable'
                  ? 'management.apiKeyForceDisableConfirm'
                  : 'management.apiKeyForceRevokeConfirm',
                { name: forceReview.name }
              )
            : ''
        "
        description-id="platform-key-force-description"
        :icon="Shield"
        :close-on-backdrop="!mutating"
        confirmation
        @close="cancelForceAction"
      >
        <i18n-t
          v-if="forceReview"
          id="platform-key-force-description"
          class="confirmation-description platform-key-force-description"
          :keypath="
            forceReview.action === 'disable'
              ? 'management.apiKeyForceDisableImpact'
              : 'management.apiKeyForceRevokeImpact'
          "
          scope="global"
          tag="p"
        >
          <template #tenant>
            <strong>{{ forceReview.tenant }}</strong>
          </template>
          <template #notice>
            <strong>{{ t('management.apiKeyForceAuditNotice') }}</strong>
          </template>
        </i18n-t>
        <p v-if="forceError" class="platform-key-force-error" role="alert">
          {{ forceError }}
        </p>
        <template #footer>
          <BaseButton
            variant="outline"
            :disabled="mutating"
            @click="cancelForceAction"
          >
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            ref="forceConfirmButton"
            variant="danger"
            class="platform-key-force-confirm"
            :disabled="loading || !!error"
            :loading="mutating"
            @click="confirmForceAction"
          >
            {{
              t(
                forceReview?.action === 'disable'
                  ? 'management.apiKeyForceDisable'
                  : 'management.apiKeyForceRevoke'
              )
            }}
          </BaseButton>
        </template>
      </BaseModal>
    </div>
  </AdminLayout>
</template>

<script setup>
import { Eye, Info, Pause, Plus, Search, Shield, Trash2, X } from '@lucide/vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import AdminNavIcon from '@/admin/layout/AdminNavIcon.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import ApiKeyBulkModal from '../Management/ApiKeyBulkModal.vue'
import ApiKeyBulkToolbar from '../Management/ApiKeyBulkToolbar.vue'
import ApiKeyDetailDrawer from '../Management/ApiKeyDetailDrawer.vue'
import ApiKeyRiskSummary from '../Management/ApiKeyRiskSummary.vue'
import ApiKeyNotices from './ApiKeyNotices.vue'
import {
  apiKeyExpiryLabel,
  apiKeyLastUsedLabel,
  dateTimeLabel
} from '@/admin/utils/apiKeyTime'
import {
  apiKeyStatusLabel,
  publicApiKeyStatus
} from '@/admin/utils/apiKeyStatus'
import {
  getPlatformApiKeys,
  getPlatformTenants,
  platformApiKeyAction
} from '@/api/platform'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const { showSuccess } = useToast()
const route = useRoute()
const router = useRouter()

const rows = ref([])
const tenants = ref([])
const loading = ref(false)
const error = ref('')
const totalCount = ref(0)
const statusCounts = ref({})
const summary = ref(null)
const currentPage = ref(1)
const pageSize = ref(20)
const searchField = ref(null)
const searchInput = ref('')
const search = ref('')
const creatorFilter = computed(() => queryFilter(route.query.created_by))
const tenantFilter = computed({
  get: () => queryFilter(route.query.tenant),
  set: (tenant) => updateScope(tenant, creatorFilter.value)
})
const statusFilter = ref('')
const detail = ref(null)
const notices = ref([])
const noticeRevision = ref(0)
const mutating = ref(false)
const forceReview = ref(null)
const forceError = ref('')
const forceConfirmButton = ref(null)
const selectedKeys = ref([])
const bulkAction = ref('')
const bulkSelection = ref([])
const allSelected = computed(
  () =>
    rows.value.length > 0 &&
    rows.value.every((row) => selectedKeys.value.includes(row.uuid))
)
let requestVersion = 0
let searchTimer
let forceMenuTrigger

function selectPage(checked) {
  selectedKeys.value = checked
    ? rows.value.slice(0, 100).map((row) => row.uuid)
    : []
}

function openBulk(action) {
  if (
    loading.value ||
    error.value ||
    mutating.value ||
    forceReview.value ||
    bulkAction.value ||
    !['disable', 'revoke'].includes(action)
  )
    return
  bulkSelection.value = rows.value
    .filter((row) => selectedKeys.value.includes(row.uuid))
    .map((row) => ({ ...row }))
  if (bulkSelection.value.length) bulkAction.value = action
}

async function clearBulkSelection() {
  selectedKeys.value = []
  await nextTick()
  searchField.value?.focus()
}

async function closeBulk(refresh = false) {
  bulkAction.value = ''
  bulkSelection.value = []
  if (refresh) await fetchKeys()
  if (!selectedKeys.value.length) {
    await nextTick()
    searchField.value?.focus()
  }
}

function storeNotices(items) {
  const ids = new Set(items.map((item) => item.uuid))
  notices.value = [
    ...items,
    ...notices.value.filter((item) => !ids.has(item.uuid))
  ].slice(0, 20)
  noticeRevision.value++
}

function handleBulkUpdated(data) {
  storeNotices(data.notices || [])
  fetchKeys()
}

const hasFilters = computed(
  () =>
    !!(
      search.value ||
      tenantFilter.value ||
      creatorFilter.value ||
      statusFilter.value
    )
)

const segments = computed(() => [
  {
    value: '',
    label: t('management.statusAll'),
    count: statusCounts.value.all
  },
  {
    value: 'active',
    label: t('management.apiKeyActive'),
    count: statusCounts.value.active
  },
  {
    value: 'disabled',
    label: t('management.apiKeyDisabled'),
    count: statusCounts.value.disabled
  },
  {
    value: 'expired',
    label: t('management.apiKeyExpired'),
    count: statusCounts.value.expired
  },
  {
    value: 'revoked',
    label: t('management.apiKeyRevoked'),
    count: statusCounts.value.revoked
  }
])

function maskedKey(row) {
  return row.key_display || `${row.key_prefix || 'slk_'}••••`
}

function statusLabel(status) {
  return apiKeyStatusLabel(status, t)
}

function expiryLabel(row, now = Date.now()) {
  return apiKeyExpiryLabel(row, t, now)
}

function lastUsedLabel(value, now = Date.now()) {
  return apiKeyLastUsedLabel(value, t, now)
}

function countLabel(value) {
  return value === null || value === undefined
    ? '—'
    : Number(value).toLocaleString(locale?.value)
}

async function fetchKeys() {
  const version = ++requestVersion
  selectedKeys.value = []
  loading.value = true
  try {
    const params = {
      page: currentPage.value,
      page_size: pageSize.value
    }
    if (search.value) params.search = search.value
    if (tenantFilter.value) params.tenant = tenantFilter.value
    if (creatorFilter.value) params.created_by = creatorFilter.value
    if (statusFilter.value) params.status = statusFilter.value
    const data = await getPlatformApiKeys(params)
    if (version !== requestVersion) return
    rows.value = data?.results || []
    summary.value = data?.summary || null
    statusCounts.value = data?.status_counts || {}
    totalCount.value = data?.count || 0
    error.value = ''
  } catch (err) {
    if (version !== requestVersion) return
    error.value = t('management.apiKeyLoadFailed')
  } finally {
    if (version === requestVersion) loading.value = false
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
  fetchKeys()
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

function queryFilter(value) {
  return (Array.isArray(value) ? value[0] : value) || ''
}

function updateScope(tenant, creator) {
  return router.replace({
    query: {
      ...route.query,
      tenant: tenant || undefined,
      created_by: creator || undefined
    }
  })
}

async function clearCreator() {
  await updateScope(tenantFilter.value, '')
  await nextTick()
  searchField.value?.focus()
}

async function resetFilters() {
  searchInput.value = ''
  statusFilter.value = ''
  clearTimeout(searchTimer)
  if (tenantFilter.value || creatorFilter.value) {
    await updateScope('', '')
  } else {
    applyFilters()
  }
  await nextTick()
  searchField.value?.focus()
}

function goToPage(page) {
  if (loading.value || page === currentPage.value) return
  currentPage.value = page
  fetchKeys()
}

function handlePageSizeChange() {
  currentPage.value = 1
  fetchKeys()
}

function openDetail(row) {
  nextTick(() => {
    detail.value = row
  })
}

function forceAction(row, action, menuTrigger) {
  if (
    mutating.value ||
    loading.value ||
    error.value ||
    bulkAction.value ||
    forceReview.value ||
    !['disable', 'revoke'].includes(action)
  )
    return
  forceError.value = ''
  forceMenuTrigger = menuTrigger
  forceReview.value = {
    action,
    uuid: row.uuid,
    name: row.name,
    tenant: row.tenant?.name || '—'
  }
}

async function cancelForceAction() {
  if (mutating.value) return
  const trigger = forceMenuTrigger
  forceMenuTrigger = null
  forceReview.value = null
  await nextTick()
  if (trigger?.isConnected) trigger.focus()
}

async function confirmForceAction() {
  if (!forceReview.value || mutating.value || loading.value || error.value)
    return
  const { uuid, action } = forceReview.value
  forceError.value = ''
  mutating.value = true
  try {
    const data = await platformApiKeyAction(uuid, action)
    if (data?.notification) storeNotices([data.notification])
    const trigger = forceMenuTrigger
    forceMenuTrigger = null
    forceReview.value = null
    detail.value = null
    showSuccess(t('management.apiKeyForceDone'))
    await fetchKeys()
    await nextTick()
    if (
      typeof document !== 'undefined' &&
      document.activeElement === document.body
    ) {
      if (trigger?.isConnected) trigger.focus()
      else searchField.value?.focus()
    }
  } catch {
    forceError.value = t('management.apiKeyForceFailed')
  } finally {
    mutating.value = false
  }
  if (forceError.value) {
    await nextTick()
    forceConfirmButton.value?.$el?.focus()
  }
}

watch([tenantFilter, creatorFilter], () => {
  summary.value = null
  statusCounts.value = {}
  applyFilters()
})

onMounted(() => {
  fetchTenants()
  fetchKeys()
})
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  requestVersion++
})
</script>

<style scoped>
.platform-api-keys-page {
  min-width: 0;
}
.platform-api-keys-page .admin-page-heading {
  min-height: 26px;
}
.platform-api-keys-page .admin-page-heading h1 {
  display: block;
}
.platform-api-keys-page .admin-heading-count {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  white-space: nowrap;
}
:global(
  [aria-describedby='platform-key-force-description'] .modal-confirmation-title
),
.platform-key-force-description {
  overflow-wrap: anywhere;
}
.platform-key-force-description strong {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.platform-key-force-error {
  margin-top: 10px;
  color: #ac382b;
  font-size: 13px;
}
:global(:root[data-theme='dark'] .platform-key-force-error) {
  color: #f2806f;
}
.platform-key-force-confirm {
  line-height: 1;
}
:global(
  :root[data-theme='dark'] .platform-key-force-confirm[data-variant='danger']
) {
  border-color: transparent;
  background: #f2806f;
  color: #17181c;
}
:global(
  :root[data-theme='dark'] .platform-key-force-confirm:hover:not(:disabled)
) {
  filter: brightness(1.08);
}
.platform-api-key-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.platform-api-key-revoke {
  margin-inline-start: auto;
}
@media (max-width: 820px) {
  :global(.platform-api-key-drawer [data-drawer-header] > button) {
    position: relative;
    min-width: 30px;
    min-height: 30px;
    margin-block: 0;
  }
  :global(.platform-api-key-drawer [data-drawer-header] > button::before) {
    position: absolute;
    inset: -7px;
    content: '';
  }
  .platform-api-key-actions button {
    min-height: 44px;
    flex: 1 1 0;
    padding-inline: 8px;
    line-height: 1.2;
  }
}
.platform-api-keys-notice {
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
.platform-api-keys-notice > svg {
  flex-shrink: 0;
  margin-top: 2px;
}
.platform-api-keys-notice p {
  min-width: 0;
  overflow-wrap: anywhere;
}
.platform-api-keys-notice strong {
  font-weight: 600;
}
:global(:root[data-theme='dark'] .platform-api-keys-notice) {
  border-color: rgb(239 176 76 / 22%);
  background: rgb(239 176 76 / 14%);
  color: #edbd69;
}
.platform-api-keys-toolbar .admin-toolbar-search {
  gap: 7px;
  padding-inline: 14px;
}
.platform-api-keys-toolbar .admin-toolbar-search > svg {
  flex: none;
  color: var(--sl-text-primary);
  opacity: 0.6;
}
.platform-api-keys-toolbar .admin-toolbar-search input[type='search'] {
  padding-inline: 0;
}
.platform-api-keys-toolbar .admin-status-tabs {
  max-width: 100%;
  gap: 2px;
  overflow-x: auto;
  scroll-padding-inline: 3px;
  scrollbar-width: none;
}
.platform-api-keys-toolbar .admin-status-tabs button {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  line-height: 1;
}
.platform-api-keys-toolbar .admin-status-tabs button:focus-visible {
  outline-offset: -2px;
}
.platform-api-keys-toolbar .admin-status-tabs small {
  margin-left: 0;
  color: var(--sl-text-subtle);
  font:
    500 10px / 1 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.platform-api-keys-toolbar
  .admin-status-tabs
  button[aria-pressed='true']
  small {
  color: var(--sl-brand-strong);
}
.platform-api-keys-select {
  max-width: 100%;
}
.platform-api-keys-scope {
  display: flex;
  max-width: 100%;
  align-items: center;
  gap: 8px;
}
.platform-api-keys-select:not(.is-set) :deep(button[role='combobox']) {
  font-size: 12px;
}
.platform-api-keys-tenant-option {
  overflow-wrap: anywhere;
}
.platform-api-keys-select-page {
  display: none;
}
.platform-api-keys-table-wrap {
  overflow-x: auto;
}
.platform-api-keys-table {
  width: 100%;
  min-width: 0;
  table-layout: fixed;
  border-collapse: collapse;
}
.platform-api-keys-table th {
  height: 40px;
  padding: 0 12px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
  text-align: left;
}
.platform-api-keys-table td {
  height: 56px;
  padding: 8px 12px;
  border-top: 1px solid var(--sl-border-default);
  color: var(--sl-text-secondary);
  font-size: 12.5px;
  overflow-wrap: anywhere;
}
.platform-api-keys-table tr:hover td {
  background: var(--sl-bg-hover);
}
.platform-api-keys-table tr.is-selected td {
  background: var(--sl-brand-soft);
}
.platform-api-keys-table tr.is-selected td:first-child {
  box-shadow: inset 2px 0 var(--sl-accent);
}
.platform-api-keys-table tbody tr {
  cursor: pointer;
}
.platform-api-keys-table input[type='checkbox'] {
  width: 16px;
  height: 16px;
  accent-color: var(--sl-brand-strong);
}
.platform-api-keys-check-col {
  width: 40px;
}
.platform-api-keys-tenant-col {
  width: 12%;
}
.platform-api-keys-creator-col {
  width: 11%;
}
.platform-api-keys-date-col,
.platform-api-keys-last-used-col {
  width: 12%;
}
.platform-api-keys-calls-col {
  width: 9%;
}
.platform-api-keys-status-col {
  width: 10%;
}
.platform-api-keys-action-col {
  width: 56px;
}
.platform-api-keys-identity {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}
.platform-api-keys-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 8px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
}
.platform-api-keys-icon svg {
  width: 15px;
  height: 15px;
}
.platform-api-keys-name {
  display: grid;
  min-width: 0;
  gap: 2px;
}
.platform-api-keys-name button,
.platform-api-keys-name small,
.platform-api-keys-cell-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.platform-api-keys-cell-name {
  display: block;
}
.platform-api-keys-name button {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--sl-text-primary);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
  text-align: left;
  cursor: pointer;
}
.platform-api-keys-name small {
  color: var(--sl-text-muted);
  font:
    10.5px / 1.2 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.platform-api-keys-warning {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  padding: 3px 8px;
  border-radius: 6px;
  background: #fff4de;
  color: #c27a0a;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
}
:global(:root[data-theme='dark'] .platform-api-keys-warning) {
  background: rgb(239 176 76 / 14%);
  color: #efb04c;
}
.platform-api-keys-status {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 6px;
}
.platform-api-keys-status::before {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--sl-text-muted);
  content: '';
}
.platform-api-keys-status.is-active::before {
  background: #1fa56f;
}
.platform-api-keys-status.is-expired::before {
  background: #c27a0a;
}
.platform-api-keys-status.is-revoked::before {
  background: #d4503f;
}
:global(:root[data-theme='dark'] .platform-api-key-status-dot.is-active),
:global(:root[data-theme='dark'] .platform-api-keys-status.is-active::before) {
  background: #49d39a;
}
:global(:root[data-theme='dark'] .platform-api-key-status-dot.is-expired),
:global(:root[data-theme='dark'] .platform-api-keys-status.is-expired::before) {
  background: #efb04c;
}
:global(:root[data-theme='dark'] .platform-api-key-status-dot.is-revoked),
:global(:root[data-theme='dark'] .platform-api-keys-status.is-revoked::before) {
  background: #f2806f;
}
.platform-api-keys-number {
  font-family: monospace;
}
.platform-api-keys-actions {
  text-align: right;
}
.platform-api-keys-actions :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
  stroke-width: 1.8;
  transform: rotate(90deg);
}
.platform-api-keys-actions :deep(.row-action-trigger svg circle) {
  r: 1.2px;
}
@media (hover: hover) and (min-width: 821px) {
  .platform-api-keys-actions :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 0.12s;
  }
  .platform-api-keys-table tr:hover :deep(.row-action-menu),
  .platform-api-keys-table tr:focus-within :deep(.row-action-menu),
  .platform-api-keys-actions :deep(.row-action-menu-open) {
    opacity: 1;
  }
}
@media (min-width: 821px) {
  .platform-api-keys-table input[type='checkbox'] {
    width: 18px;
    height: 18px;
  }
  .platform-api-keys-table :is(th, td):last-child {
    padding-inline: 0 8px;
  }
}
@media (min-width: 821px) and (max-width: 1150px) {
  .platform-api-keys-table .platform-api-keys-secondary {
    display: none;
  }
  .platform-api-keys-table :is(th, td) {
    padding-inline: 8px;
  }
  .platform-api-keys-check-col {
    width: 34px;
  }
  .platform-api-keys-tenant-col {
    width: 14%;
  }
  .platform-api-keys-last-used-col {
    width: 17%;
  }
  .platform-api-keys-calls-col {
    width: 12%;
  }
  .platform-api-keys-table :is(th, td):nth-child(7) {
    padding-inline: 4px;
  }
  .platform-api-keys-status-col {
    width: 14%;
  }
  .platform-api-keys-icon {
    width: 30px;
    height: 30px;
  }
  .platform-api-keys-warning {
    padding-inline: 6px;
    font-size: 11px;
  }
  .platform-api-keys-toolbar .admin-toolbar-search {
    flex: 1 1 160px;
    min-width: 120px;
  }
  .platform-api-keys-toolbar .admin-status-tabs button {
    padding-inline: 8px;
  }
}
@media (min-width: 1360px) {
  .platform-api-keys-table :is(th, td):not(:last-child) {
    padding-inline: 16px 0;
  }
  .platform-api-keys-table td {
    font-size: 14px;
  }
  .platform-api-keys-check-col {
    width: 36px;
  }
  .platform-api-keys-tenant-col,
  .platform-api-keys-date-col {
    width: 136px;
  }
  .platform-api-keys-creator-col,
  .platform-api-keys-calls-col {
    width: 116px;
  }
  .platform-api-keys-last-used-col {
    width: 166px;
  }
  .platform-api-keys-status-col {
    width: 106px;
  }
  .platform-api-keys-identity {
    gap: 12px;
  }
  .platform-api-keys-icon svg {
    width: 17px;
    height: 17px;
  }
  .platform-api-keys-name {
    gap: 3px;
  }
  .platform-api-keys-name button {
    font-size: 14px;
  }
  .platform-api-keys-name small {
    font-size: 12px;
  }
}
.platform-api-keys-load-error {
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.platform-api-keys-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
.platform-api-keys-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 56px 20px;
  color: var(--sl-text-primary);
  text-align: center;
}
.platform-api-keys-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: var(--sl-bg-hover);
  color: var(--sl-text-subtle);
}
.platform-api-keys-empty strong {
  margin-top: 11px;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.platform-api-keys-empty p {
  max-width: 360px;
  margin: 11px 0 0;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.platform-api-keys-empty-key {
  width: 22px;
  height: 22px;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.platform-api-keys-empty button {
  margin-top: 16px;
}
.platform-api-keys-creator-filter {
  display: inline-flex;
  min-height: var(--sl-dropdown-height);
  max-width: 100%;
  align-items: center;
  gap: 8px;
  padding: 4px 10px 4px 12px;
  border: 1px solid var(--sl-accent);
  border-radius: 8px;
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
  overflow-wrap: anywhere;
  text-align: start;
}
.platform-api-keys-creator-filter svg {
  flex: none;
}
@media (max-width: 820px) {
  .platform-api-keys-page .admin-page-heading p {
    margin-top: 2px;
  }
  .platform-api-keys-toolbar {
    padding-block: 6px;
  }
  .platform-api-keys-scope:has(.platform-api-keys-select-page)
    .platform-api-keys-select.is-set {
    max-width: min(220px, 55%);
  }
  .platform-api-keys-select-page {
    display: flex;
    min-width: 44px;
    min-height: 44px;
    align-items: center;
    gap: 8px;
    padding-inline: 4px;
    color: var(--sl-text-secondary);
    font-size: 12px;
  }
  .platform-api-keys-select-page input {
    width: 16px;
    height: 16px;
    flex: none;
    accent-color: var(--sl-brand-strong);
  }
  .platform-api-keys-select-page span {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .platform-api-keys-toolbar .admin-status-tabs button {
    height: 28px;
    padding-inline: 6px;
  }
  .platform-api-keys-table colgroup,
  .platform-api-keys-table thead {
    display: none;
  }
  .platform-api-keys-table tbody,
  .platform-api-keys-table tr {
    display: block;
  }
  .platform-api-keys-table tr {
    position: relative;
    padding: 12px 14px;
    border-bottom: 1px solid var(--sl-border-default);
  }
  .platform-api-keys-table tr.is-selected {
    background: var(--sl-brand-soft);
    box-shadow: inset 2px 0 var(--sl-accent);
  }
  .platform-api-keys-table tr.is-selected td:first-child {
    box-shadow: none;
  }
  .platform-api-keys-table td {
    display: flex;
    min-height: 0;
    height: auto;
    align-items: baseline;
    gap: 10px;
    padding: 3px 0;
    border: 0;
    text-align: left;
  }
  .platform-api-keys-icon {
    width: 30px;
    height: 30px;
  }
  .platform-api-keys-name button,
  .platform-api-keys-name small,
  .platform-api-keys-cell-name {
    overflow: visible;
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .platform-api-keys-table td[data-label]::before {
    width: 76px;
    flex: none;
    color: var(--sl-text-muted);
    content: attr(data-label);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
    text-align: left;
  }
  .platform-api-keys-cell-name {
    color: var(--sl-text-muted);
    font-size: 12px;
  }
  .platform-api-keys-status {
    font-size: 12px;
    font-weight: 500;
    line-height: 1;
  }
  .platform-api-keys-table td.platform-api-keys-mobile-hidden {
    display: none;
  }
  .platform-api-keys-table td.platform-api-keys-check {
    position: absolute;
    top: 1px;
    right: 1px;
    padding: 0;
  }
  .platform-api-keys-row-selection {
    display: grid;
    width: 44px;
    height: 44px;
    place-items: center;
  }
  .platform-api-keys-row-selection input[type='checkbox'] {
    width: 18px;
    height: 18px;
  }
  .platform-api-keys-table td.platform-api-keys-identity-cell {
    justify-content: flex-start;
    padding: 3px 30px 6px 0;
    text-align: left;
  }
  .platform-api-keys-table td.platform-api-keys-actions {
    justify-content: flex-end;
    padding-block: 6px 3px;
  }
  .platform-api-keys-actions :deep(.row-action-menu) {
    margin-block: -8px;
    margin-inline-end: -8px;
  }
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .platform-api-keys-clear-filters[data-ui-button] {
    min-height: 44px;
  }
}
@media (any-pointer: coarse), (hover: none) {
  .platform-api-keys-toolbar .admin-status-tabs {
    padding-block: 0;
  }
  .platform-api-keys-toolbar .admin-status-tabs button {
    min-width: 44px;
    height: 44px;
  }
  .platform-api-keys-toolbar .admin-toolbar-search {
    min-height: 44px;
  }
}
@media (max-width: 820px) and ((any-pointer: coarse) or (hover: none)) {
  .platform-api-keys-toolbar {
    padding-block: 6px 4px;
    row-gap: 0;
  }
}
@media (min-width: 560px) and (max-width: 820px) {
  .platform-api-keys-toolbar :is(.admin-status-tabs, .platform-api-keys-scope) {
    max-width: calc(50% - 4px);
  }
}
@media (min-width: 560px) and (max-width: 820px) and ((any-pointer: coarse) or (hover: none)) {
  .platform-api-keys-toolbar {
    padding-block-end: 6px;
  }
}
@media (min-width: 821px) and ((any-pointer: coarse) or (hover: none)) {
  .platform-api-keys-toolbar {
    padding-block: 7px;
  }
}
@media (min-width: 821px) and (max-width: 960px) and ((any-pointer: coarse) or (hover: none)) {
  .platform-api-keys-toolbar {
    padding-block: 4px;
    row-gap: 4px;
  }
}
@media (max-width: 359px) {
  .platform-api-keys-toolbar .admin-status-tabs button {
    gap: 3px;
    padding-inline: 4px;
  }
}
</style>
