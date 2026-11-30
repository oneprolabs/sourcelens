<template>
  <AdminLayout>
    <div class="admin-list-page lensnode-page">
      <header class="admin-page-heading lensnode-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('lensAdmin.pages.lensnodes.title') }}
            <span
              v-if="!loadError && totalFleetNodes"
              class="admin-heading-count"
              >{{ totalFleetNodes }}</span
            >
          </h1>
          <p>{{ t('lensAdmin.pages.lensnodes.description') }}</p>
        </div>
        <div class="lensnode-heading-actions">
          <BaseButton
            class="lensnode-heading-refresh"
            variant="outline"
            size="sm"
            :loading="loading"
            :aria-label="loading ? t('common.loading') : t('common.refresh')"
            :title="t('common.refresh')"
            @click="load"
          >
            <RefreshCw v-if="!loading" :size="14" aria-hidden="true" />
          </BaseButton>
          <BaseButton variant="primary" size="sm" @click="startCreate"
            ><Plus :size="14" :stroke-width="1.8" aria-hidden="true" />{{
              t('lensAdmin.pages.lensnodes.action')
            }}</BaseButton
          >
        </div>
      </header>

      <section v-if="sharedUnhealthyCount > 0" class="lensnode-health-alert">
        <WifiOff :size="16" aria-hidden="true" />
        <p role="status">
          <strong>{{
            t('lensAdmin.pages.lensnodes.sharedUnhealthyTitle', {
              count: sharedUnhealthyCount
            })
          }}</strong
          >{{
            t('lensAdmin.pages.lensnodes.sharedUnhealthyDetails', {
              tenants: sharedUnhealthyTenants,
              assistants: sharedUnhealthyAssistants
            })
          }}
        </p>
        <button
          type="button"
          :aria-pressed="statusFilter === 'shared_unhealthy'"
          @click="toggleSharedUnhealthy"
        >
          {{ t('lensAdmin.pages.lensnodes.showUnhealthy') }}
        </button>
      </section>

      <section
        class="admin-list-panel"
        :class="{ 'lensnode-error-panel': loadError }"
        :aria-busy="loading"
      >
        <form
          v-if="
            !loadError &&
            (totalFleetNodes ||
              totalLensNodes ||
              search ||
              searchInput ||
              statusFilter ||
              visibilityFilter)
          "
          class="admin-list-toolbar admin-list-toolbar-compact-touch lensnode-toolbar"
          @submit.prevent="applySearch"
        >
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('lensAdmin.columns.status')"
          >
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              :aria-pressed="statusFilter === tab.value"
              @focus="
                $event.currentTarget.scrollIntoView({
                  block: 'nearest',
                  inline: 'nearest'
                })
              "
              @click="selectStatus(tab.value)"
            >
              {{ tab.label }}
              <small v-if="tab.count != null">{{ tab.count }}</small>
            </button>
          </div>
          <div class="admin-toolbar-search platform-list-search">
            <Search :size="14" aria-hidden="true" />
            <input
              ref="searchField"
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('lensAdmin.pages.lensnodes.search')"
              @input="queueSearch"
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
          <div class="lensnode-filter-actions">
            <BaseSelect
              id="lensnode-visibility-filter"
              v-model="visibilityFilter"
              class="admin-filter-chip"
              :class="{ 'is-set': visibilityFilter }"
              :full-width="false"
              :menu-min-width="238"
              aria-labelledby="lensnode-visibility-filter-label"
              @update:model-value="applySearch"
            >
              <template #selected="{ option }">
                <span class="admin-filter-label">
                  <Plus
                    v-if="!visibilityFilter"
                    :size="12"
                    aria-hidden="true"
                  />
                  <span
                    id="lensnode-visibility-filter-label"
                    class="admin-filter-label-text"
                  >
                    {{ t('lensAdmin.pages.lensnodes.visibility')
                    }}<template v-if="visibilityFilter"
                      >：{{ option?.label }}</template
                    >
                  </span>
                </span>
              </template>
              <template #option="{ option }">
                <span class="lensnode-filter-option">{{ option.label }}</span>
              </template>
              <option value="">
                {{ t('lensAdmin.pages.lensnodes.visibilityAll') }}
              </option>
              <option value="all">
                {{ t('lensAdmin.pages.lensnodes.visibilityAllTenants') }}
              </option>
              <option value="blacklist">
                {{ t('lensAdmin.pages.lensnodes.visibilityBlacklist') }}…
              </option>
              <option value="whitelist">
                {{ t('lensAdmin.pages.lensnodes.visibilityWhitelist') }}
              </option>
              <option value="partial">
                {{ t('lensAdmin.pages.lensnodes.visibilityPartial') }}
              </option>
              <option value="none">
                {{ t('lensAdmin.pages.lensnodes.visibilityNone') }}
              </option>
              <option value="private">
                {{ t('lensAdmin.pages.lensnodes.visibilityPrivate') }}
              </option>
              <option value="unapproved">
                {{ t('lensAdmin.pages.lensnodes.visibilityUnapproved') }}
              </option>
            </BaseSelect>
            <button
              v-if="searchInput || search || statusFilter || visibilityFilter"
              type="button"
              class="lensnode-clear-filters"
              :aria-label="t('catalog.clearAll')"
              :title="t('catalog.clearAll')"
              @click="resetFilters"
            >
              <X :size="16" aria-hidden="true" />
              <span>{{ t('catalog.clearAll') }}</span>
            </button>
          </div>
        </form>
        <BaseLoading v-if="loading && !lensnodes.length" />
        <ListResultState
          v-else-if="loadError"
          error
          :error-message="t('lensAdmin.pages.lensnodes.loadFailed')"
          @retry="load"
        >
          <template #retry-icon
            ><RefreshCw :size="14" aria-hidden="true"
          /></template>
        </ListResultState>
        <div
          v-else-if="
            !lensnodes.length &&
            !search &&
            !statusFilter &&
            !visibilityFilter &&
            !totalLensNodes
          "
          class="lensnode-empty"
          role="status"
        >
          <span class="lensnode-empty-icon">
            <svg
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z" />
            </svg>
          </span>
          <strong>{{ t('lensAdmin.pages.lensnodes.emptyTitle') }}</strong>
          <p>{{ t('lensAdmin.pages.lensnodes.emptyDescription') }}</p>
          <BaseButton @click="startCreate">
            <Plus :size="14" aria-hidden="true" />
            {{ t('lensAdmin.pages.lensnodes.action') }}
          </BaseButton>
        </div>
        <ListResultState
          v-else-if="!lensnodes.length && !totalLensNodes"
          class="lensnode-filter-empty"
          :query="search"
          @clear="resetFilters"
        >
          <template #empty-icon>
            <svg
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-3.5-3.5" />
            </svg>
          </template>
        </ListResultState>
        <template v-else>
          <div
            class="lensnode-table-wrap"
            role="region"
            :aria-label="t('lensAdmin.pages.lensnodes.title')"
            tabindex="0"
          >
            <table class="lensnode-table">
              <colgroup>
                <col />
                <col class="lensnode-status-col" />
                <col class="lensnode-visibility-col" />
                <col class="lensnode-assistant-col" />
                <col class="lensnode-workload-col" />
                <col class="lensnode-concurrency-col" />
                <col class="lensnode-version-col" />
                <col class="lensnode-action-col" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">{{ t('lensAdmin.columns.lensnode') }}</th>
                  <th scope="col">
                    {{ t('lensAdmin.columns.runtimeStatus') }}
                  </th>
                  <th scope="col">
                    {{ t('lensAdmin.pages.lensnodes.visibility') }}
                  </th>
                  <th scope="col">
                    {{ t('lensAdmin.pages.lensnodes.inUse') }}
                  </th>
                  <th scope="col">{{ t('lensAdmin.columns.workload') }}</th>
                  <th scope="col">
                    {{ t('lensAdmin.columns.tenantConcurrency') }}
                  </th>
                  <th scope="col">{{ t('lensAdmin.columns.version') }}</th>
                  <th scope="col">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in lensnodes"
                  :key="row.uuid"
                  @click="openDetail(row)"
                >
                  <td class="lensnode-identity-cell">
                    <div class="lensnode-identity">
                      <span class="lensnode-icon"
                        ><svg
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="1.8"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                          aria-hidden="true"
                        >
                          <path
                            d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z"
                          />
                        </svg>
                      </span>
                      <div class="lensnode-identity-text">
                        <button
                          type="button"
                          class="lensnode-name"
                          :title="row.name"
                          @click.stop="openDetail(row)"
                        >
                          {{ row.name }}
                        </button>
                        <small
                          v-if="row.owner_tenant_name"
                          class="lensnode-owner text-theme-muted"
                          :title="row.owner_tenant_name"
                          >{{ row.owner_tenant_name }}</small
                        >
                      </div>
                    </div>
                  </td>
                  <td
                    class="lensnode-runtime-cell"
                    :data-label="t('lensAdmin.pages.lensnodes.cardStatus')"
                  >
                    <div class="lensnode-status-cell">
                      <span
                        class="lensnode-status"
                        :class="statusClass(row.status)"
                        >{{ nodeStatusLabel(row.status) }}</span
                      >
                      <small
                        v-if="
                          ['pending', 'rejected'].includes(
                            row.enrollment_status
                          )
                        "
                        class="lensnode-enrollment"
                        >{{
                          t(
                            `tenantSetup.nodeSelection.${row.enrollment_status}`
                          )
                        }}</small
                      >
                    </div>
                  </td>
                  <td
                    class="lensnode-scope-cell"
                    :data-label="t('lensAdmin.pages.lensnodes.visibility')"
                  >
                    <span
                      v-if="row.visibility?.kind === 'shared'"
                      class="lensnode-visibility-summary"
                      :title="t('lensAdmin.pages.lensnodes.grantHint')"
                    >
                      <span
                        class="lensnode-visibility"
                        :class="
                          row.visibility.policy_mode === 'whitelist'
                            ? 'is-whitelist'
                            : row.visibility.policy_mode === 'blacklist' &&
                                row.visibility.listed_tenant_count
                              ? 'is-blacklist'
                              : 'is-shared'
                        "
                      >
                        <template
                          v-if="row.visibility.policy_mode === 'whitelist'"
                        >
                          {{
                            t('lensAdmin.pages.lensnodes.visibilityWhitelist')
                          }}
                        </template>
                        <template
                          v-else-if="
                            row.visibility.policy_mode === 'blacklist' &&
                            row.visibility.listed_tenant_count
                          "
                        >
                          {{
                            t('lensAdmin.pages.lensnodes.visibilityBlacklist')
                          }}
                        </template>
                        <template
                          v-else-if="row.visibility.policy_mode === 'blacklist'"
                        >
                          {{
                            t('lensAdmin.pages.lensnodes.visibilityAllShared')
                          }}
                        </template>
                        <template v-else>
                          {{
                            t('lensAdmin.pages.lensnodes.grantedTenants', {
                              count: row.visibility.tenant_count
                            })
                          }}
                        </template>
                      </span>
                      <span
                        v-if="
                          row.visibility.policy_mode === 'whitelist' ||
                          (row.visibility.policy_mode === 'blacklist' &&
                            row.visibility.listed_tenant_count)
                        "
                        class="lensnode-visibility-count"
                        >{{
                          t('lensAdmin.pages.lensnodes.visibilityTenantCount', {
                            count: row.visibility.listed_tenant_count
                          })
                        }}</span
                      >
                    </span>
                    <span
                      v-else-if="row.visibility?.kind === 'private'"
                      class="lensnode-visibility is-private"
                      >{{
                        t('lensAdmin.pages.lensnodes.privateTenant', {
                          name: row.visibility.tenant_name
                        })
                      }}</span
                    >
                    <span v-else-if="row.visibility?.kind === 'pending'">
                      {{ t('lensAdmin.detail.visibilityDenied') }}
                    </span>
                    <span v-else>{{ EMPTY_VALUE }}</span>
                  </td>
                  <td
                    class="lensnode-metric lensnode-assistants-cell"
                    :data-label="t('lensAdmin.pages.lensnodes.inUse')"
                  >
                    <span
                      class="lensnode-assistant-count"
                      :title="
                        t('lensAdmin.pages.lensnodes.activeAssistantsHint')
                      "
                      >{{
                        row.active_assistant_count == null
                          ? EMPTY_VALUE
                          : t('lensAdmin.pages.lensnodes.assistantCount', {
                              count: row.active_assistant_count
                            })
                      }}</span
                    >
                  </td>
                  <td
                    class="lensnode-metric lensnode-workload-cell"
                    :data-label="t('lensAdmin.pages.lensnodes.cardWorkload')"
                  >
                    <span class="lensnode-workload">
                      {{ formatOperationMetric(row.active_run_count) }} /
                      {{ formatOperationMetric(row.queued_run_count) }}
                      <small
                        v-if="
                          hasOperationMetric(row.awaiting_resume_count) &&
                          Number(row.awaiting_resume_count) > 0
                        "
                        >{{
                          t('lensAdmin.fleet.awaitingResumeCount', {
                            count: row.awaiting_resume_count
                          })
                        }}</small
                      >
                      <small
                        v-if="
                          !hasOperationMetric(row.active_run_count) &&
                          !hasOperationMetric(row.queued_run_count)
                        "
                        >{{ t('lensAdmin.fleet.workloadUnavailable') }}</small
                      >
                    </span>
                  </td>
                  <td
                    class="lensnode-metric lensnode-concurrency-cell"
                    :data-label="t('lensAdmin.pages.lensnodes.cardConcurrency')"
                  >
                    <span class="lensnode-concurrency-limit">
                      {{
                        row.tenant_concurrency_limit === null
                          ? t('lensAdmin.tenantConcurrency.unlimited')
                          : Number.isInteger(row.tenant_concurrency_limit) &&
                              row.tenant_concurrency_limit >= 1
                            ? t('lensAdmin.tenantConcurrency.atMost', {
                                count: row.tenant_concurrency_limit
                              })
                            : EMPTY_VALUE
                      }}
                    </span>
                  </td>
                  <td
                    :data-label="t('lensAdmin.pages.lensnodes.cardVersion')"
                    class="lensnode-version-cell whitespace-nowrap text-ink-600"
                  >
                    <div class="lensnode-version-values">
                      <span
                        class="lensnode-version"
                        :title="row.agent_version || EMPTY_VALUE"
                        ><span class="sr-only">{{
                          t('lensAdmin.table.runtimeVersion')
                        }}</span>
                        {{ row.agent_version || EMPTY_VALUE }}</span
                      >
                      <small
                        class="lensnode-version"
                        :title="row.protocol_version || EMPTY_VALUE"
                        ><span class="min-[821px]:sr-only">{{
                          t('lensAdmin.table.protocolVersion')
                        }}</span>
                        {{ row.protocol_version || EMPTY_VALUE }}</small
                      >
                    </div>
                  </td>
                  <td class="lensnode-actions" @click.stop>
                    <RowActionMenu
                      compact
                      mobile-sheet
                      prototype-desktop
                      :label="t('common.moreActions') + ' — ' + row.name"
                      :actions="[
                        {
                          key: 'detail',
                          label: t('lensAdmin.detail.title'),
                          icon: Eye
                        },
                        ...(row.enrollment_status === 'approved' &&
                        row.visibility?.kind === 'shared'
                          ? [
                              {
                                key: 'visibility',
                                label: t(
                                  'lensAdmin.pages.lensnodes.setVisibility'
                                ),
                                icon: Shield
                              }
                            ]
                          : []),
                        ...(row.enrollment_status === 'pending'
                          ? [
                              {
                                key: 'approve',
                                label: t('tenantSetup.nodeSelection.approve'),
                                icon: Check
                              },
                              {
                                key: 'reject',
                                label: t('tenantSetup.nodeSelection.reject'),
                                icon: XCircle,
                                variant: 'danger'
                              }
                            ]
                          : []),
                        { key: 'edit', label: t('common.edit'), icon: Pencil },
                        {
                          key: 'reissue',
                          label: t('lensAdmin.detail.reissue'),
                          icon: KeyRound
                        },
                        {
                          key: 'revoke',
                          label: t('lensAdmin.actions.revokeToken'),
                          icon: Ban,
                          divider: true,
                          variant: 'danger'
                        },
                        {
                          key: 'delete',
                          label: t('common.delete'),
                          icon: Trash2,
                          variant: 'danger'
                        }
                      ]"
                      @select="(action) => handleRowAction(row, action)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <PaginationBar
            v-if="totalLensNodes"
            prototype
            numbered
            v-model:page-size="pageSize"
            :current-page="currentPage"
            :total="totalLensNodes"
            @page-size-change="handlePageSizeChange"
            @update:current-page="goToPage"
          />
        </template>
      </section>

      <!-- LensNode create / edit (name + onboarding compose) -->
      <LensNodeFormDrawer
        :show="showLensNodeDrawer"
        :mode="mode"
        :node="editingLensNode"
        :settings="globalSettings"
        @close="closeLensNodeDrawer"
        @done="load"
      />

      <!-- LensNode Detail Drawer (info + lazy directory tree) -->
      <LensNodeDetailDrawer
        :show="showDetailDrawer"
        :node="detailNode"
        :initial-tab="detailInitialTab"
        :policy-refresh-version="policyRefreshVersion"
        @close="closeDetail"
        @save-started="trackPolicySave"
      />

      <!-- Re-issue credential drawer (shows fresh compose) -->
      <BaseDrawer
        :show="showReissueDrawer"
        :title="t('lensAdmin.detail.reissue')"
        :subtitle="reissueNode?.name || ''"
        @close="closeReissue"
      >
        <LensNodeComposePanel
          v-if="reissueNode"
          :compose-text="reissueComposeText"
          :missing-labels="reissueMissingLabels"
        />
      </BaseDrawer>

      <!-- Delete node confirmation -->
      <BaseModal
        :show="!!deleteTarget"
        :title="t('lensAdmin.deleteConfirm.title')"
        @close="deleteTarget = null"
      >
        <p class="text-sm text-ink-600">
          {{
            t('lensAdmin.deleteConfirm.message', {
              name: deleteTarget?.name
            })
          }}
        </p>
        <template #footer>
          <div class="flex flex-row-reverse gap-2">
            <BaseButton variant="danger" @click="confirmDeleteNode">
              {{ t('common.delete') }}
            </BaseButton>
            <BaseButton variant="outline" @click="deleteTarget = null">
              {{ t('common.cancel') }}
            </BaseButton>
          </div>
        </template>
      </BaseModal>
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  Ban,
  Check,
  Eye,
  KeyRound,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Shield,
  Trash2,
  WifiOff,
  X,
  XCircle
} from '@lucide/vue'
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  formatOperationMetric,
  hasOperationMetric,
  resolveFleetSummary
} from '@/admin/utils/operationsSummary'
import { runRequestFailureMessage } from '@/utils/runFailureMessages'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  approveLensNode,
  deleteLensNode,
  issueLensNodeToken,
  listGlobalSettings,
  listLensNodePage,
  rejectLensNode,
  revokeLensNodeToken
} from '@/api/lens'
import { useToast } from '@/composables/useToast'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import LensNodeComposePanel from './LensNodeComposePanel.vue'
import LensNodeDetailDrawer from './LensNodeDetailDrawer.vue'
import LensNodeFormDrawer from './LensNodeFormDrawer.vue'
import ListResultState from './components/ListResultState.vue'
import {
  EMPTY_VALUE,
  buildLensNodeCompose,
  lensNodeComposeSettings,
  normalizeList
} from './adminHelpers'

const { t } = useI18n()
const { showSuccess, showError } = useToast()

const lensnodes = ref([])
const totalLensNodes = ref(0)
const fleetSummaryData = ref({})
const currentPage = ref(1)
const pageSize = ref(20)
const globalSettings = ref([])
const loading = ref(false)
const loadError = ref(false)
const mode = ref('create')
const showLensNodeDrawer = ref(false)
const editingLensNode = ref(null)
const showDetailDrawer = ref(false)
const detailNode = ref(null)
const detailInitialTab = ref('overview')
const policyRefreshVersion = ref(0)
const searchInput = ref('')
const searchField = ref(null)
const search = ref('')
const statusFilter = ref('')
const visibilityFilter = ref('')
let requestVersion = 0
let pageActive = true
let searchTimer
const deleteTarget = ref(null)
const showReissueDrawer = ref(false)
const reissueNode = ref(null)
const reissueToken = ref('')

const statusTabs = computed(() => [
  { value: '', label: t('common.all'), count: totalFleetNodes.value },
  ...['online', 'offline', 'unresponsive', 'draining'].map((value) => ({
    value,
    label: nodeStatusLabel(value),
    count: fleetSummaryData.value[value]
  }))
])

function nodeStatusLabel(status) {
  return ['online', 'offline', 'unresponsive', 'draining'].includes(status)
    ? t(`lensAdmin.pages.lensnodes.status.${status}`)
    : EMPTY_VALUE
}

function statusClass(status) {
  return ['online', 'offline', 'unresponsive', 'draining'].includes(status)
    ? `is-${status}`
    : 'is-unknown'
}

function applySearch() {
  clearTimeout(searchTimer)
  search.value = searchInput.value.trim()
  currentPage.value = 1
  load()
}

function queueSearch() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(applySearch, 250)
}

function clearSearch() {
  searchInput.value = ''
  applySearch()
  searchField.value?.focus()
}

function selectStatus(value) {
  statusFilter.value = value
  applySearch()
}

function toggleSharedUnhealthy() {
  if (statusFilter.value === 'shared_unhealthy') {
    selectStatus('')
    return
  }
  clearTimeout(searchTimer)
  searchInput.value = ''
  search.value = ''
  statusFilter.value = 'shared_unhealthy'
  visibilityFilter.value = ''
  currentPage.value = 1
  load()
}

function resetFilters() {
  clearTimeout(searchTimer)
  searchInput.value = ''
  search.value = ''
  statusFilter.value = ''
  visibilityFilter.value = ''
  currentPage.value = 1
  load()
  searchField.value?.focus()
}

async function handleRowAction(row, action) {
  await nextTick()
  if (action === 'detail') openDetail(row)
  else if (action === 'visibility') openDetail(row, 'visibility')
  else if (action === 'edit') startEdit(row)
  else if (action === 'reissue') reissue(row)
  else if (action === 'revoke') revokeCredential(row)
  else if (action === 'delete') deleteTarget.value = row
  else if (action === 'approve') approve(row)
  else if (action === 'reject') reject(row)
}

const healthSummary = computed(() => [
  {
    label: t('lensAdmin.fleet.online'),
    value: fleetSummaryData.value.online,
    dotClass: 'bg-success-500'
  },
  {
    label: t('lensAdmin.fleet.offline'),
    value: fleetSummaryData.value.offline,
    dotClass: 'bg-ink-400'
  },
  {
    label: t('lensAdmin.fleet.unresponsive'),
    value: fleetSummaryData.value.unresponsive,
    dotClass: 'bg-danger-500'
  },
  {
    label: t('lensAdmin.fleet.draining'),
    value: fleetSummaryData.value.draining,
    dotClass: 'bg-warning-500'
  }
])

const totalFleetNodes = computed(() => {
  if (loadError.value) return null
  const values = healthSummary.value.map((item) => item.value)
  return values.every((value) => hasOperationMetric(value))
    ? values.reduce((total, value) => total + Number(value), 0)
    : search.value || statusFilter.value || visibilityFilter.value
      ? null
      : totalLensNodes.value
})

const sharedUnhealthyCount = computed(() =>
  hasOperationMetric(fleetSummaryData.value.shared_unhealthy)
    ? Number(fleetSummaryData.value.shared_unhealthy)
    : 0
)
const sharedUnhealthyTenants = computed(() =>
  formatOperationMetric(fleetSummaryData.value.shared_unhealthy_tenants)
)
const sharedUnhealthyAssistants = computed(() =>
  formatOperationMetric(fleetSummaryData.value.shared_unhealthy_assistants)
)

function handlePageSizeChange() {
  currentPage.value = 1
  load()
}

function goToPage(page) {
  if (loading.value || page === currentPage.value) return
  currentPage.value = page
  load()
}

const composeConfig = computed(() =>
  lensNodeComposeSettings(globalSettings.value)
)

const reissueComposeText = computed(() =>
  buildLensNodeCompose({
    name: reissueNode.value?.name,
    token: reissueToken.value,
    ...composeConfig.value
  })
)

const reissueMissingLabels = computed(() =>
  composeConfig.value.serverUrl
    ? []
    : [t('lensAdmin.settings.publicBaseUrlTitle')]
)

async function load() {
  const version = ++requestVersion
  const requestedPage = currentPage.value
  const nodeListFailure = Symbol('nodeListFailure')
  loading.value = true
  loadError.value = false
  try {
    const [lensnodeRows, settingRows] = await Promise.all([
      listLensNodePage({
        page: requestedPage,
        page_size: pageSize.value,
        ...(search.value ? { search: search.value } : {}),
        ...(statusFilter.value ? { status: statusFilter.value } : {}),
        ...(visibilityFilter.value
          ? { visibility: visibilityFilter.value }
          : {})
      }).catch((error) => {
        throw { [nodeListFailure]: error }
      }),
      listGlobalSettings()
    ])
    if (version !== requestVersion) return
    lensnodes.value = normalizeList(lensnodeRows)
    const total = lensnodeRows?.count ?? lensnodes.value.length
    totalLensNodes.value = Number(total)
    fleetSummaryData.value = resolveFleetSummary(
      search.value || statusFilter.value || visibilityFilter.value
        ? { ...lensnodeRows, total: -1, count: -1 }
        : lensnodeRows
    )
    Object.assign(fleetSummaryData.value, {
      shared_unhealthy: lensnodeRows?.fleet_summary?.shared_unhealthy,
      shared_unhealthy_tenants:
        lensnodeRows?.fleet_summary?.shared_unhealthy_tenants,
      shared_unhealthy_assistants:
        lensnodeRows?.fleet_summary?.shared_unhealthy_assistants
    })
    globalSettings.value = normalizeList(settingRows)
  } catch (error) {
    if (version === requestVersion) {
      const listError = error?.[nodeListFailure]
      if (requestedPage > 1 && listError?.response?.status === 404) {
        currentPage.value = 1
        return await load()
      }
      loadError.value = true
      lensnodes.value = []
      fleetSummaryData.value = {}
      showError(
        runRequestFailureMessage(
          listError ?? error,
          t,
          t('lensAdmin.messages.loadFailed')
        )
      )
    }
  } finally {
    if (version === requestVersion) loading.value = false
  }
}

function startCreate() {
  mode.value = 'create'
  editingLensNode.value = null
  showLensNodeDrawer.value = true
}

function startEdit(row) {
  mode.value = 'edit'
  editingLensNode.value = row
  showLensNodeDrawer.value = true
}

function closeLensNodeDrawer() {
  showLensNodeDrawer.value = false
  editingLensNode.value = null
}

function openDetail(row, initialTab = 'overview') {
  detailInitialTab.value = initialTab
  detailNode.value = row
  showDetailDrawer.value = true
}

function closeDetail() {
  showDetailDrawer.value = false
  detailNode.value = null
}

async function refreshAfterPolicySave() {
  const nodeUuid = detailNode.value?.uuid
  await load()
  if (detailNode.value?.uuid === nodeUuid) {
    detailNode.value =
      lensnodes.value.find((node) => node.uuid === nodeUuid) || detailNode.value
  }
}

function trackPolicySave(pendingSave) {
  const nodeUuid = detailNode.value?.uuid
  pendingSave.then(
    () => {
      if (!pageActive) return
      if (nodeUuid && detailNode.value?.uuid === nodeUuid) {
        policyRefreshVersion.value += 1
      }
      refreshAfterPolicySave()
    },
    () => {}
  )
}

function confirmDeleteNode() {
  const row = deleteTarget.value
  deleteTarget.value = null
  if (row) {
    remove(row)
  }
}

function closeReissue() {
  showReissueDrawer.value = false
  reissueNode.value = null
  reissueToken.value = ''
}

async function reissue(row) {
  if (row.enrollment_status !== 'approved') {
    showError(t('lensAdmin.messages.approveBeforeToken'))
    return
  }
  try {
    const result = await issueLensNodeToken(row.uuid)
    reissueToken.value = result?.token || result?.auth_token || ''
    reissueNode.value = row
    showReissueDrawer.value = true
    await load()
  } catch (error) {
    showError(
      runRequestFailureMessage(
        error,
        t,
        t('lensAdmin.messages.tokenIssueFailed')
      )
    )
  }
}

async function revokeCredential(row) {
  try {
    await revokeLensNodeToken(row.uuid)
    showSuccess(t('lensAdmin.messages.tokenRevoked'))
    await load()
  } catch (error) {
    showError(
      runRequestFailureMessage(
        error,
        t,
        t('lensAdmin.messages.tokenRevokeFailed')
      )
    )
  }
}

async function remove(row) {
  try {
    await deleteLensNode(row.uuid)
    showSuccess(t('lensAdmin.messages.deleteSuccess'))
    await load()
  } catch (error) {
    showError(
      runRequestFailureMessage(error, t, t('lensAdmin.messages.deleteFailed'))
    )
  }
}

async function approve(row) {
  try {
    await approveLensNode(row.uuid)
    showSuccess(t('lensAdmin.messages.approveSuccess'))
    await load()
  } catch (error) {
    showError(
      runRequestFailureMessage(error, t, t('lensAdmin.messages.approveFailed'))
    )
  }
}

async function reject(row) {
  try {
    await rejectLensNode(row.uuid)
    showSuccess(t('lensAdmin.messages.rejectSuccess'))
    await load()
  } catch (error) {
    showError(
      runRequestFailureMessage(error, t, t('lensAdmin.messages.rejectFailed'))
    )
  }
}

onMounted(load)
onUnmounted(() => {
  pageActive = false
  clearTimeout(searchTimer)
  requestVersion++
})
</script>

<style scoped>
.lensnode-page {
  min-width: 0;
}
.lensnode-heading {
  flex-wrap: wrap;
}
.lensnode-heading h1 {
  display: block;
}
.lensnode-heading .admin-heading-count {
  font-family: var(--sl-font-mono, monospace);
  white-space: nowrap;
}
.lensnode-heading-actions {
  display: flex;
  max-width: 100%;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-inline-start: auto;
}
.lensnode-heading-actions > button {
  position: relative;
  height: 36px;
  gap: 6px;
  padding: 0 18px;
  line-height: 1;
}
.lensnode-heading-actions > .lensnode-heading-refresh {
  width: 36px;
  min-width: 0;
  flex: none;
  padding: 0;
}
.lensnode-heading-refresh > svg {
  margin: 0;
}
.lensnode-health-alert {
  --node-alert-color: #d4503f;
  display: flex;
  min-height: 52px;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--node-alert-color) 22%, transparent);
  border-radius: 14px;
  background: #fdeceb;
  color: var(--node-alert-color);
}
:global(:root[data-theme='dark'] .lensnode-health-alert) {
  --node-alert-color: #f2806f;
  background: rgb(242 128 111 / 14%);
}
.lensnode-health-alert > svg {
  flex-shrink: 0;
}
.lensnode-health-alert p {
  min-width: 0;
  flex: 1;
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
}
.lensnode-health-alert strong {
  font-weight: 600;
}
.lensnode-health-alert button {
  position: relative;
  flex-shrink: 0;
  max-width: calc(100% - 26px);
  min-height: 30px;
  margin-inline-start: auto;
  padding: 0 13px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 999px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1;
  overflow-wrap: anywhere;
}
.lensnode-health-alert button:hover {
  background: var(--sl-bg-hover);
}
.lensnode-health-alert button[aria-pressed='true'] {
  border-color: currentColor;
  color: var(--node-alert-color);
}
.lensnode-health-alert button:focus-visible,
.lensnode-clear-filters:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.lensnode-table-wrap {
  max-width: 100%;
  overflow-x: auto;
  container-type: inline-size;
}
.lensnode-table {
  width: 100%;
  min-width: 960px;
  table-layout: fixed;
  border-collapse: collapse;
}
.lensnode-table th {
  height: 40px;
  padding: 0 16px;
  color: var(--sl-text-muted);
  font-size: 13px;
  font-weight: 500;
  line-height: 13px;
  text-align: left;
}
.lensnode-table td {
  height: 56px;
  padding: 8px 16px;
  border-top: 1px solid var(--sl-border-default);
  color: var(--sl-text-secondary);
  font-size: 14px;
  line-height: 20.3px;
}
.lensnode-table tr:hover td {
  background: var(--sl-bg-hover);
}
.lensnode-table tbody tr {
  cursor: pointer;
}
.lensnode-status-col {
  width: 142px;
}
.lensnode-visibility-col {
  width: 186px;
}
.lensnode-assistant-col {
  width: 126px;
}
.lensnode-workload-col {
  width: 126px;
}
.lensnode-concurrency-col {
  width: 116px;
}
.lensnode-version-col {
  width: 106px;
}
.lensnode-action-col {
  width: 60px;
}
.lensnode-identity {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
}
.lensnode-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 8px;
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.lensnode-icon svg {
  width: 17px;
  height: 17px;
}
.lensnode-identity-text {
  display: grid;
  min-width: 0;
  line-height: 1.4;
}
.lensnode-name {
  min-width: 0;
  overflow: hidden;
  color: var(--sl-text-primary);
  font-size: 14px;
  font-weight: 600;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.lensnode-owner {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.lensnode-name:hover {
  color: var(--sl-brand-strong);
  text-decoration: underline;
}
.lensnode-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  line-height: 1.25;
}
.lensnode-status-cell {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}
.lensnode-enrollment {
  color: var(--sl-text-muted);
  font-size: 11px;
  line-height: 1.4;
}
.lensnode-status::before {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--sl-text-muted);
  content: '';
}
.lensnode-status.is-online::before {
  background: var(--sl-success);
}
.lensnode-status.is-unknown::before {
  display: none;
}
.lensnode-status.is-offline::before,
.lensnode-status.is-unresponsive::before {
  background: var(--lensnode-offline-dot, #d4503f);
}
.lensnode-status.is-draining::before {
  background: #c27a0a;
}
.lensnode-visibility {
  display: inline-block;
  max-width: 100%;
  padding: 3px 8px;
  border-radius: 6px;
  overflow-wrap: anywhere;
  font-size: 11px;
  line-height: 1.4;
}
.lensnode-visibility-summary {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
}
.lensnode-visibility-summary .lensnode-visibility {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.lensnode-visibility-count {
  color: var(--sl-text-muted);
  font-size: 13px;
}
.lensnode-visibility.is-whitelist {
  background: #eff3ff;
  color: #6384f4;
}
.lensnode-visibility.is-blacklist {
  background: #fff4de;
  color: #c27a0a;
}
:global(:root[data-theme='dark'] .lensnode-visibility.is-whitelist) {
  background: rgb(132 157 247 / 15%);
  color: #849df7;
}
:global(:root[data-theme='dark'] .lensnode-visibility.is-blacklist) {
  background: rgb(239 176 76 / 14%);
  color: #efb04c;
}
.lensnode-visibility.is-shared {
  background: #e6f7ef;
  color: #1fa56f;
}
:global(:root[data-theme='dark'] .lensnode-visibility.is-shared) {
  background: rgb(73 211 154 / 14%);
  color: #49d39a;
}
.lensnode-visibility.is-private {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.lensnode-toolbar .admin-status-tabs {
  min-width: 0;
  max-width: 100%;
  gap: 2px;
  overflow-x: auto;
  scrollbar-width: none;
}
.lensnode-toolbar .admin-status-tabs button {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 5px;
  padding-inline: 8px;
  font-size: 12px;
  line-height: 1;
}
.lensnode-toolbar .admin-status-tabs button:focus-visible {
  outline-offset: -2px;
}
.lensnode-toolbar .admin-status-tabs small {
  margin: 0;
  color: var(--sl-text-muted);
  font: 500 10px / 1 var(--sl-font-mono, monospace);
}
.lensnode-toolbar .admin-status-tabs button[aria-pressed='true'] small {
  color: var(--sl-brand-strong);
}
.lensnode-toolbar .admin-toolbar-search {
  gap: 7px;
  padding: 0 14px;
  color: var(--sl-text-primary);
}
.lensnode-toolbar .admin-toolbar-search > svg {
  flex-shrink: 0;
  opacity: 0.6;
}
.lensnode-toolbar .admin-toolbar-search input[type='search'] {
  padding-inline: 0;
  line-height: 1;
}
.lensnode-toolbar .admin-toolbar-search input::placeholder {
  color: var(--sl-text-subtle);
}
.lensnode-toolbar .admin-filter-chip {
  min-width: 0;
  max-width: 100%;
}
.lensnode-toolbar .admin-filter-label {
  max-width: 100%;
}
.lensnode-toolbar .admin-filter-label > svg {
  flex-shrink: 0;
}
.lensnode-toolbar .admin-filter-label-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.lensnode-filter-option {
  overflow-wrap: anywhere;
}
.lensnode-filter-empty :deep(.catalog-list-state-icon) {
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.lensnode-filter-empty :deep(button[data-variant='outline']) {
  border-color: var(--sl-border-strong);
}
.lensnode-workload {
  font-family: monospace;
  text-align: left;
}
.lensnode-assistant-count {
  color: var(--sl-text-muted);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 13px;
}
.lensnode-workload small,
.lensnode-version {
  display: block;
  font: 11px/1.5 monospace;
  color: var(--sl-text-muted);
}
.lensnode-actions {
  text-align: right;
}
.lensnode-actions :deep(.row-action-menu) {
  vertical-align: middle;
}
.lensnode-actions :deep(.row-action-trigger > svg) {
  width: 15px;
  height: 15px;
  transform: rotate(90deg);
}
@media (min-width: 821px) {
  .lensnode-table :is(th, td) {
    overflow-wrap: anywhere;
  }
  .lensnode-version {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .lensnode-table :is(thead, tbody) tr {
    background: var(--sl-bg-surface);
  }
  .lensnode-table tbody tr:hover {
    background: var(--sl-bg-hover);
  }
  .lensnode-table :is(th, td):is(:first-child, :last-child) {
    position: sticky;
    z-index: 1;
    background: inherit;
  }
  .lensnode-table :is(th, td):first-child {
    inset-inline-start: 0;
  }
  .lensnode-table :is(th, td):last-child {
    inset-inline-end: 0;
    padding-inline: 0 8px;
  }
  @container (width < 960px) {
    .lensnode-table {
      min-width: 820px;
    }
    .lensnode-table :is(th, td) {
      padding-inline: 8px;
    }
    .lensnode-status-col,
    .lensnode-assistant-col,
    .lensnode-workload-col,
    .lensnode-concurrency-col {
      width: 98px;
    }
    .lensnode-visibility-col {
      width: 138px;
    }
    .lensnode-version-col {
      width: 90px;
    }
  }
}
.lensnode-clear-filters {
  display: inline-flex;
  height: 28px;
  align-items: center;
  justify-content: center;
  padding: 0 9px;
  border-radius: 10px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.lensnode-filter-actions {
  display: contents;
}
.lensnode-clear-filters > svg {
  display: none;
}
.lensnode-clear-filters:hover {
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}
.lensnode-empty {
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.lensnode-error-panel {
  border-radius: 16px;
}
.lensnode-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.lensnode-empty strong {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.lensnode-empty p {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.lensnode-empty > button {
  margin-top: 4px;
}
@media (max-width: 820px), (pointer: coarse) {
  .lensnode-health-alert button::after {
    position: absolute;
    inset: -8px 0;
    border-radius: inherit;
    content: '';
  }
  .lensnode-filter-actions {
    display: flex;
    min-width: 0;
    max-width: 100%;
    align-items: center;
    gap: 8px;
  }
  .lensnode-clear-filters {
    width: 44px;
    height: 44px;
    flex: 0 0 44px;
    padding: 0;
  }
  .lensnode-clear-filters > svg {
    display: block;
  }
  .lensnode-clear-filters > span {
    display: none;
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  .lensnode-heading-actions > button::after {
    position: absolute;
    inset: -5px -1px;
    border-radius: inherit;
    content: '';
  }
  .lensnode-heading-actions > .lensnode-heading-refresh::after {
    inset-inline: -5px;
  }
}
@media (max-width: 820px) {
  .lensnode-heading {
    gap: 10px;
  }
  .lensnode-heading p {
    margin-top: 2px;
  }
  .lensnode-filter-empty :deep(button[data-variant='outline']) {
    min-height: 44px;
  }
  .lensnode-heading-actions {
    width: 100%;
  }
  .lensnode-heading-actions > button {
    height: 40px;
  }
  .lensnode-heading-actions > button::after {
    position: absolute;
    inset: -3px -1px;
    border-radius: inherit;
    content: '';
  }
  .lensnode-heading-actions > .lensnode-heading-refresh {
    width: 44px;
  }
  .lensnode-heading-actions > button[data-variant='primary'] {
    flex: 1 1 auto;
  }
  .lensnode-toolbar {
    gap: 4px 8px;
    padding-block: 8px;
  }
  .lensnode-toolbar .admin-status-tabs {
    flex: 0 1 auto;
  }
  .lensnode-toolbar .admin-status-tabs button {
    height: 28px;
    padding-inline: 6px;
  }
  .lensnode-toolbar .admin-toolbar-search {
    height: 36px;
  }
  .lensnode-toolbar .platform-list-search-clear {
    flex-basis: 34px;
    width: 34px;
    height: 34px;
  }
  .lensnode-health-alert {
    flex-wrap: wrap;
    row-gap: 6px;
  }
  .lensnode-health-alert p {
    flex-basis: min(11.5em, 100% - 26px);
  }
  .lensnode-table {
    min-width: 0;
  }
  .lensnode-table colgroup,
  .lensnode-table thead {
    display: none;
  }
  .lensnode-table tbody {
    display: block;
  }
  .lensnode-table tr {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr)) 44px;
    grid-template-areas:
      'identity identity identity identity'
      'runtime runtime runtime runtime'
      'scope scope scope scope'
      'version version version version'
      'assistants workload concurrency actions'
      'assistants workload concurrency actions';
    column-gap: 8px;
    padding: 11px 14px;
    border-top: 1px solid var(--sl-border-default);
  }
  .lensnode-table td {
    display: flex;
    min-width: 0;
    height: auto;
    align-items: baseline;
    gap: 10px;
    padding: 3px 0;
    border: 0;
    font-size: 12.5px;
    line-height: 1.4;
    text-align: left;
  }
  .lensnode-identity-cell {
    grid-area: identity;
  }
  .lensnode-runtime-cell {
    grid-area: runtime;
  }
  .lensnode-scope-cell {
    grid-area: scope;
  }
  .lensnode-version-cell {
    grid-area: version;
  }
  .lensnode-assistants-cell {
    grid-area: assistants;
  }
  .lensnode-workload-cell {
    grid-area: workload;
  }
  .lensnode-concurrency-cell {
    grid-area: concurrency;
  }
  .lensnode-actions {
    grid-area: actions;
  }
  .lensnode-table td.lensnode-metric {
    display: grid;
    grid-template-rows: subgrid;
    gap: 0;
    overflow-wrap: anywhere;
  }
  .lensnode-table .lensnode-assistant-count {
    font: inherit;
    font-variant-numeric: tabular-nums;
  }
  .lensnode-table td[data-label]:not(.lensnode-metric) {
    display: grid;
    grid-template-columns: 76px minmax(0, 1fr);
  }
  .lensnode-table td.whitespace-nowrap {
    white-space: normal;
  }
  .lensnode-version-values {
    display: flex;
    min-width: 0;
    align-items: baseline;
    flex-wrap: wrap;
    column-gap: 8px;
  }
  .lensnode-table .lensnode-version {
    min-width: 0;
    font-size: 11.5px;
    line-height: 1.4;
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .lensnode-table td[data-label]::before {
    color: var(--sl-text-muted);
    content: attr(data-label);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
    text-align: left;
  }
  .lensnode-table .lensnode-identity-cell {
    padding-bottom: 6px;
  }
  .lensnode-identity {
    gap: 10px;
  }
  .lensnode-icon {
    width: 30px;
    height: 30px;
  }
  .lensnode-icon svg {
    width: 14px;
    height: 14px;
  }
  .lensnode-name {
    font-size: 13px;
    line-height: 1.3;
  }
  .lensnode-name,
  .lensnode-owner {
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .lensnode-status-cell {
    flex-direction: row;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 3px 8px;
  }
  .lensnode-status {
    font-size: 12px;
    font-weight: 500;
    line-height: 1;
  }
  :global(:root[data-theme='dark'] .lensnode-table) {
    --lensnode-offline-dot: #f2806f;
  }
  .lensnode-visibility-summary .lensnode-visibility {
    min-height: 20px;
    padding-inline: 9px;
    font-size: 11px;
  }
  .lensnode-table td.lensnode-actions {
    align-items: center;
    justify-content: flex-end;
    padding: 0;
  }
}
@media (max-width: 820px) and (pointer: coarse) {
  .lensnode-toolbar .admin-toolbar-search {
    height: 44px;
  }
  .lensnode-toolbar .platform-list-search-clear {
    flex-basis: 44px;
    width: 44px;
    height: 44px;
  }
}
</style>

<style src="./lensNodeDrawer.css"></style>
