<template>
  <AdminLayout>
    <div class="admin-list-page platform-api-keys-page">
      <div class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('management.platformApiKeysTitle') }}
            <span
              v-if="!loading && !error && statusCounts.all > 0"
              class="admin-heading-count"
              >{{ statusCounts.all }}</span
            >
          </h1>
          <p>{{ t('management.platformApiKeysSubtitle') }}</p>
        </div>
      </div>

      <div class="platform-api-keys-notice" role="note">
        <Info :size="14" aria-hidden="true" />
        {{ t('management.platformApiKeysNotice') }}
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
              <small v-if="segment.count != null">{{ segment.count }}</small>
            </button>
          </div>
          <div class="admin-toolbar-search platform-list-search">
            <Search :size="14" aria-hidden="true" />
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
          <BaseSelect
            v-model="tenantFilter"
            class="admin-filter-chip platform-api-keys-select"
            :class="{ 'is-set': tenantFilter }"
            :full-width="false"
            :aria-label="t('management.memberTenant')"
          >
            <template #selected="{ option }">
              <span class="admin-filter-label">
                <Plus v-if="!tenantFilter" :size="12" aria-hidden="true" />
                {{ t('management.memberTenant')
                }}<template v-if="tenantFilter">：{{ option?.label }}</template>
              </span>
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
            type="button"
            size="sm"
            variant="ghost"
            @click="resetFilters"
          >
            {{ t('management.memberClearFilters') }}
          </BaseButton>
        </form>

        <label v-if="rows.length" class="platform-api-keys-select-page">
          <input
            type="checkbox"
            :checked="allSelected"
            :indeterminate="selectedKeys.length > 0 && !allSelected"
            :disabled="loading || mutating || !!bulkAction"
            @change="selectPage($event.target.checked)"
          />
          {{ t('management.apiKeyBulk.selectPage') }}
        </label>

        <div v-if="selectedKeys.length" class="platform-api-keys-bulk">
          <span>{{
            t('management.apiKeyBulk.selected', { count: selectedKeys.length })
          }}</span>
          <BaseButton
            v-for="action in ['disable', 'revoke']"
            :key="action"
            size="sm"
            :variant="action === 'revoke' ? 'danger' : 'outline'"
            :disabled="loading || mutating || !!bulkAction"
            @click="openBulk(action)"
            >{{ t(`management.apiKeyBulk.${action}`) }}</BaseButton
          >
        </div>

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
                <col class="platform-api-keys-date-col" />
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
                      <span class="platform-api-keys-icon"
                        ><KeyRound :size="15" aria-hidden="true"
                      /></span>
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
                      :class="'is-' + row.status"
                      >{{ statusLabel(row.status) }}</span
                    >
                  </td>
                  <td class="platform-api-keys-actions" @click.stop>
                    <RowActionMenu
                      :label="t('common.moreActions') + ' — ' + row.name"
                      :actions="[
                        { key: 'detail', label: t('management.apiKeyDetail') },
                        ...(row.raw_status === 'active'
                          ? [
                              {
                                key: 'disable',
                                label: t('management.apiKeyForceDisable'),
                                disabled: loading || mutating || !!bulkAction
                              }
                            ]
                          : []),
                        ...(row.status !== 'revoked'
                          ? [
                              {
                                key: 'revoke',
                                label: t('management.apiKeyForceRevoke'),
                                variant: 'danger',
                                disabled: loading || mutating || !!bulkAction
                              }
                            ]
                          : [])
                      ]"
                      @select="
                        (action) =>
                          action === 'detail'
                            ? openDetail(row)
                            : forceAction(row, action)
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
            v-if="!loading && totalCount"
            prototype
            v-model:page-size="pageSize"
            :current-page="currentPage"
            :total="totalCount"
            @page-size-change="handlePageSizeChange"
            @prev="goPrevPage"
            @next="goNextPage"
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

      <BaseDrawer
        :show="!!detail"
        :title="detail?.name || ''"
        :subtitle="detail ? maskedKey(detail) : ''"
        width="5xl"
        panel-class="platform-api-key-drawer"
        @close="detail = null"
      >
        <template #tabs>
          <div class="platform-api-key-section-heading">
            <h2>{{ t('management.apiKeyInsights.basic') }}</h2>
          </div>
        </template>
        <dl v-if="detail" class="platform-api-key-detail">
          <div>
            <dt>{{ t('management.memberStatus') }}</dt>
            <dd>
              <span
                class="platform-api-key-status-dot"
                :class="`is-${detail.status}`"
              />{{ statusLabel(detail.status) }}
            </dd>
          </div>
          <div>
            <dt>{{ t('management.apiKeyIdentifier') }}</dt>
            <dd>{{ maskedKey(detail) }}</dd>
          </div>
          <div>
            <dt>{{ t('management.memberTenant') }}</dt>
            <dd>{{ detail.tenant.name }}</dd>
          </div>
          <div>
            <dt>{{ t('management.apiKeyCreator') }}</dt>
            <dd>{{ detail.created_by || '—' }}</dd>
          </div>
          <div>
            <dt>{{ t('management.apiKeyCreatedAt') }}</dt>
            <dd>
              {{
                detail.created_at
                  ? new Date(detail.created_at).toLocaleString()
                  : '—'
              }}
            </dd>
          </div>
          <div>
            <dt>{{ t('management.apiKeyExpiry') }}</dt>
            <dd :title="dateTimeLabel(detail.expires_at)">
              {{ expiryLabel(detail) }}
            </dd>
          </div>
          <div>
            <dt>{{ t('management.apiKeyScope') }}</dt>
            <dd>
              {{
                detail.scope === 'all'
                  ? t('management.apiKeyAllAssistants')
                  : t('management.apiKeySelectedAssistants', {
                      count: detail.assistant_uuids.length
                    })
              }}
            </dd>
          </div>
          <div>
            <dt>{{ t('management.apiKeyLastUsed') }}</dt>
            <dd :title="dateTimeLabel(detail.last_used_at)">
              {{ lastUsedLabel(detail.last_used_at) }}
            </dd>
          </div>
          <div>
            <dt>
              {{ t('management.apiKeyInsights.calls7d') }}
            </dt>
            <dd>{{ countLabel(detail.calls_7d) }}</dd>
          </div>
        </dl>
        <section v-if="detail" class="platform-api-key-scope">
          <h3>{{ t('management.apiKeyScope') }}</h3>
          <p v-if="detail.scope === 'all'">
            {{ t('management.apiKeyAllAssistants') }} ·
            {{ t('management.apiKeyAllAssistantsHint') }}
          </p>
          <p v-else>
            {{
              t('management.apiKeySelectedAssistants', {
                count: detail.assistant_uuids.length
              })
            }}
          </p>
        </section>
        <template #footer>
          <div class="flex justify-end gap-2">
            <BaseButton variant="outline" size="sm" @click="detail = null">
              {{ t('common.close') }}
            </BaseButton>
            <BaseButton
              v-if="detail && detail.raw_status === 'active'"
              :disabled="loading || !!error || mutating || !!bulkAction"
              variant="outline"
              size="sm"
              @click="forceAction(detail, 'disable')"
            >
              {{ t('management.apiKeyForceDisable') }}
            </BaseButton>
            <BaseButton
              v-if="detail && detail.status !== 'revoked'"
              :disabled="loading || !!error || mutating || !!bulkAction"
              variant="danger"
              size="sm"
              @click="forceAction(detail, 'revoke')"
            >
              {{ t('management.apiKeyForceRevoke') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>

<script setup>
import { Info, KeyRound, Plus, Search, X } from '@lucide/vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import ApiKeyBulkModal from '../Management/ApiKeyBulkModal.vue'
import ApiKeyRiskSummary from '../Management/ApiKeyRiskSummary.vue'
import ApiKeyNotices from './ApiKeyNotices.vue'
import {
  apiKeyExpiryLabel,
  apiKeyLastUsedLabel,
  dateTimeLabel
} from '@/admin/utils/apiKeyTime'
import {
  getPlatformApiKeys,
  getPlatformTenants,
  platformApiKeyAction
} from '@/api/platform'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const { showSuccess, showError } = useToast()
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
    bulkAction.value ||
    !['disable', 'revoke'].includes(action)
  )
    return
  bulkSelection.value = rows.value
    .filter((row) => selectedKeys.value.includes(row.uuid))
    .map((row) => ({ ...row }))
  if (bulkSelection.value.length) bulkAction.value = action
}

function closeBulk(refresh = false) {
  bulkAction.value = ''
  bulkSelection.value = []
  if (refresh) fetchKeys()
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
  if (status === 'disabled') return t('management.apiKeyDisabled')
  if (status === 'revoked') return t('management.apiKeyRevoked')
  if (status === 'expired') return t('management.apiKeyExpired')
  if (status === 'active') return t('management.apiKeyActive')
  return status || '—'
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
  summary.value = null
  statusCounts.value = {}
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
    error.value =
      err?.response?.data?.detail || t('management.apiKeyLoadFailed')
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

function resetFilters() {
  searchInput.value = ''
  statusFilter.value = ''
  clearTimeout(searchTimer)
  if (tenantFilter.value || creatorFilter.value) return updateScope('', '')
  applyFilters()
}

function goPrevPage() {
  if (currentPage.value <= 1) return
  currentPage.value -= 1
  fetchKeys()
}

function goNextPage() {
  if (currentPage.value * pageSize.value >= totalCount.value) return
  currentPage.value += 1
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

async function forceAction(row, action) {
  if (
    mutating.value ||
    loading.value ||
    error.value ||
    bulkAction.value ||
    !['disable', 'revoke'].includes(action)
  )
    return
  const labels = {
    disable: t('management.apiKeyForceDisableConfirm', { name: row.name }),
    revoke: t('management.apiKeyForceRevokeConfirm', { name: row.name })
  }
  if (!window.confirm(labels[action])) return
  mutating.value = true
  try {
    const data = await platformApiKeyAction(row.uuid, action)
    if (data?.notification) storeNotices([data.notification])
    detail.value = null
    showSuccess(t('management.apiKeyForceDone'))
    await fetchKeys()
  } catch (err) {
    showError(err?.response?.data?.detail || t('management.apiKeyForceFailed'))
  } finally {
    mutating.value = false
  }
}

watch([tenantFilter, creatorFilter], applyFilters)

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
:global(:root:has(.layout-admin) [data-drawer-panel].platform-api-key-drawer) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}
:global(.platform-api-key-drawer [data-drawer-header]) {
  min-height: 68px;
  padding: 10px 18px;
}
:global(.platform-api-key-drawer [data-drawer-body]) {
  padding: 30px 18px 16px;
}
:global(.platform-api-key-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
:global(.platform-api-key-drawer [data-drawer-footer] [data-ui-button]) {
  border-radius: 8px;
}
.platform-api-key-section-heading {
  height: 39px;
  padding: 0 18px;
  border-bottom: 1px solid var(--sl-border-default);
}
.platform-api-key-section-heading h2 {
  display: inline-flex;
  height: 38px;
  align-items: center;
  border-bottom: 2px solid var(--sl-accent);
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
}
.platform-api-key-detail {
  display: grid;
  max-width: 824px;
  margin: 0;
  grid-template-columns: 110px minmax(0, 1fr);
  column-gap: 12px;
  row-gap: 9px;
}
.platform-api-key-detail > div {
  display: contents;
}
.platform-api-key-detail dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 18px;
}
.platform-api-key-detail dd {
  min-width: 0;
  color: var(--sl-text-primary);
  font-size: 12.5px;
  font-weight: 500;
  line-height: 18.75px;
  overflow-wrap: anywhere;
}
.platform-api-key-scope {
  margin-top: 30px;
}
.platform-api-key-scope h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-subtle);
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
}
.platform-api-key-scope h3::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.platform-api-key-scope p {
  color: var(--sl-text-secondary);
  font-size: 12.5px;
  line-height: 1.5;
}
.platform-api-key-status-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 6px;
  border-radius: 50%;
  background: var(--sl-text-muted);
}
.platform-api-key-status-dot.is-active {
  background: var(--sl-success);
}
.platform-api-key-status-dot.is-expired {
  background: #c27a0a;
}
.platform-api-key-status-dot.is-revoked {
  background: #d4503f;
}
@media (max-width: 820px) {
  .platform-api-key-detail {
    grid-template-columns: 96px minmax(0, 1fr);
  }
}
.platform-api-keys-notice {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid #f1d5a2;
  border-radius: 12px;
  background: #fdf4df;
  color: #bd7b22;
  font-size: 12px;
  line-height: 1.5;
}
.platform-api-keys-notice > svg {
  flex-shrink: 0;
  margin-top: 1px;
}
:global(:root[data-theme='dark'] .platform-api-keys-notice) {
  border-color: rgba(239, 176, 76, 0.3);
  background: rgba(239, 176, 76, 0.12);
  color: #efb04c;
}
.platform-api-keys-select {
  max-width: 100%;
}
.platform-api-keys-bulk {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--sl-border-default);
  background: var(--sl-bg-canvas);
  color: var(--sl-text-secondary);
  font-size: 12px;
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
  height: 36px;
  padding: 0 12px;
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 600;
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
.platform-api-keys-date-col {
  width: 12%;
}
.platform-api-keys-calls-col {
  width: 9%;
}
.platform-api-keys-status-col {
  width: 10%;
}
.platform-api-keys-action-col {
  width: 48px;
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
  background: var(--sl-bg-canvas);
  color: var(--sl-text-muted);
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
  font: 10.5px/1.2 monospace;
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
  background: var(--sl-success);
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
  .platform-api-keys-date-col {
    width: 17%;
  }
  .platform-api-keys-calls-col {
    width: 10%;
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
  min-height: 34px;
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
  .platform-api-keys-toolbar {
    padding-block: 7px;
    row-gap: 6px;
  }
  .platform-api-keys-creator-filter {
    min-height: 44px;
  }
  .platform-api-keys-select-page {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 16px;
    color: var(--sl-text-secondary);
    font-size: 12px;
  }
  .platform-api-keys-select-page input {
    width: 16px;
    height: 16px;
    accent-color: var(--sl-brand-strong);
  }
  .platform-api-keys-toolbar .admin-status-tabs {
    max-width: 100%;
    overflow-x: auto;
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
    padding: 10px 14px;
    border-top: 1px solid var(--sl-border-default);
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
  .platform-api-keys-cell-name {
    overflow: visible;
    white-space: normal;
  }
  .platform-api-keys-table td[data-label]::before {
    width: 76px;
    flex: none;
    color: var(--sl-text-muted);
    content: attr(data-label);
    font-size: 11px;
    font-weight: 500;
    text-align: left;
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
    padding: 0 30px 6px 0;
    text-align: left;
  }
  .platform-api-keys-table td.platform-api-keys-actions {
    justify-content: flex-end;
    padding-block: 0;
  }
}
</style>
