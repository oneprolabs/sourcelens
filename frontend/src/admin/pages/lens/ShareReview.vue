<template>
  <AdminLayout>
    <div class="share-review-page flex max-w-full flex-col">
      <div class="admin-page-heading share-review-heading">
        <div class="admin-heading-copy">
          <h1 class="admin-page-title">
            {{ t('lens.qa.adminTitle') }}
            <span
              v-if="!loading && !loadError && statusCounts.all"
              class="admin-heading-count"
              >{{ statusCounts.all }}</span
            >
          </h1>
          <p class="admin-page-subtitle">{{ t('lens.qa.adminSubtitle') }}</p>
        </div>
        <button
          ref="refreshButton"
          class="share-review-refresh"
          data-variant="ghost"
          type="button"
          :aria-label="t('common.refresh')"
          :title="t('common.refresh')"
          :aria-disabled="loading"
          @click="!loading && load()"
        >
          <RefreshCw :size="15" aria-hidden="true" />
        </button>
      </div>
      <div v-if="showListContext" class="share-review-notice" role="note">
        <Info :size="16" :stroke-width="1.8" aria-hidden="true" />
        <i18n-t keypath="lens.qa.noticeDescription" tag="div" scope="global">
          <template #title>
            <strong>{{ t('lens.qa.noticeTitle') }}</strong>
          </template>
        </i18n-t>
      </div>
      <section class="admin-list-panel">
        <div
          v-if="showListContext && !hasKnownEmptyList"
          class="admin-list-toolbar admin-list-toolbar-compact-touch"
        >
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('lens.qa.status')"
          >
            <button
              v-for="tab in tabs"
              :key="tab.key"
              type="button"
              :aria-pressed="activeTab === tab.key"
              @focus="
                $event.currentTarget.scrollIntoView({
                  block: 'nearest',
                  inline: 'nearest'
                })
              "
              @click="setTab(tab.key)"
            >
              {{ tab.label }}
              <small v-if="statusCounts[tab.key] !== undefined">{{
                statusCounts[tab.key]
              }}</small>
            </button>
          </div>
          <div class="admin-toolbar-search platform-list-search">
            <Search :size="14" aria-hidden="true" />
            <input
              ref="searchInput"
              v-model="searchQuery"
              type="search"
              :placeholder="t('lens.qa.searchPlaceholder')"
              :aria-label="t('common.search')"
              @input="scheduleSearch"
            />
            <button
              v-if="searchQuery"
              type="button"
              class="platform-list-search-clear"
              :aria-label="t('lensAdmin.datasourceSearch.clear')"
              @click="clearSearch"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
          <BaseSelect
            v-model="assistantFilter"
            class="admin-filter-chip"
            :class="{ 'is-set': assistantFilter }"
            :aria-label="t('lens.qa.assistant')"
            :full-width="false"
            :menu-min-width="240"
            filter-menu
            @change="filterAssistant"
          >
            <template #selected="{ option }">
              <span v-if="!assistantFilter" class="admin-filter-label">
                <Plus :size="12" aria-hidden="true" />
                {{ t('lens.qa.assistant') }}
              </span>
              <template v-else>{{ option?.label }}</template>
            </template>
            <option value="">{{ t('lens.qa.allAssistants') }}</option>
            <option
              v-for="assistant in assistants"
              :key="assistant.slug"
              :value="assistant.slug"
            >
              {{ assistant.name || assistant.slug }}
            </option>
          </BaseSelect>
          <BaseButton
            v-if="hasFilters"
            class="share-review-clear-filters"
            variant="ghost"
            size="sm"
            @click="resetFilters"
          >
            {{ t('management.memberClearFilters') }}
          </BaseButton>
        </div>

        <div ref="reviewContent" class="share-review-content">
          <div
            v-if="selectedRows.length"
            class="share-review-bulk"
            role="region"
            :aria-label="t('common.bulkActions')"
          >
            <div class="share-review-bulk-count">
              <button
                type="button"
                class="share-review-bulk-clear"
                :aria-label="t('common.clearSelection')"
                @click="cancelBulkSelection"
              >
                <X :size="15" aria-hidden="true" />
              </button>
              <span role="status">{{
                t('lens.qa.reviewBulkSelected', {
                  count: n(selectedRows.length)
                })
              }}</span>
            </div>
            <span class="share-review-bulk-divider" aria-hidden="true"></span>
            <button
              type="button"
              class="share-review-bulk-button"
              :disabled="moderationUnavailable || !canBulkApprove"
              @click="runBulkAction('approve')"
            >
              <span
                ><Check :size="13" aria-hidden="true" />{{
                  t('lens.qa.approve')
                }}</span
              >
            </button>
            <button
              type="button"
              class="share-review-bulk-button is-danger"
              :disabled="moderationUnavailable || !bulkHideCount"
              @click="bulkHideOpen = true"
            >
              <span
                ><Ban :size="13" aria-hidden="true" />{{
                  t('lens.qa.hide')
                }}</span
              >
            </button>
          </div>
          <div v-if="loadError" class="share-review-load-error">
            <CatalogRetryState
              :loading="loading"
              :error-message="t('lens.qa.reviewLoadFailed')"
              @retry="retryList"
            />
          </div>
          <ListLoadingState v-else-if="loading" class="share-review-loading" />
          <div
            v-else-if="!rows.length"
            class="share-review-empty"
            role="status"
          >
            <span class="share-review-empty-icon" aria-hidden="true">
              <svg
                width="22"
                height="22"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <template v-if="hasNoShares">
                  <circle cx="18" cy="5" r="2.5" />
                  <circle cx="6" cy="12" r="2.5" />
                  <circle cx="18" cy="19" r="2.5" />
                  <path d="m8.2 10.8 7.6-4.6M8.2 13.2l7.6 4.6" />
                </template>
                <template v-else>
                  <circle cx="11" cy="11" r="7" />
                  <path d="m20 20-3.5-3.5" />
                </template>
              </svg>
            </span>
            <h2 ref="emptyHeading" tabindex="-1">
              {{
                hasNoShares
                  ? t('lens.qa.reviewEmptyTitle')
                  : t('management.memberNoResults')
              }}
            </h2>
            <p>
              {{
                hasNoShares
                  ? t('lens.qa.reviewEmptyDescription')
                  : searchQuery.trim()
                    ? t('alertManagement.events.noResultsSearch', {
                        query: searchQuery.trim()
                      })
                    : t('alertManagement.events.noResults')
              }}
            </p>
            <div v-if="!hasNoShares" class="share-review-empty-actions">
              <BaseButton
                class="share-review-empty-action"
                variant="outline"
                size="sm"
                @click="resetFilters"
              >
                {{ t('management.memberClearFilters') }}
              </BaseButton>
            </div>
          </div>

          <div v-else class="share-review-table-wrap bg-surface">
            <div class="share-review-mobile-list">
              <article
                v-for="row in rows"
                :key="`mobile-${row.uuid}`"
                class="share-review-mobile-card"
              >
                <div class="share-review-mobile-heading">
                  <label class="share-review-mobile-select">
                    <input
                      type="checkbox"
                      class="share-review-select"
                      :aria-label="t('common.selectRow', { name: row.title })"
                      :checked="selectedIds.has(row.uuid)"
                      :disabled="!!bulkLoadingKey"
                      @change="setRowSelected(row, $event.target.checked)"
                    />
                  </label>
                  <span class="share-review-icon" aria-hidden="true">
                    <Share2 :size="15" />
                  </span>
                  <div class="share-review-mobile-copy">
                    <button
                      type="button"
                      class="share-review-mobile-title"
                      @click="openDetail(row)"
                    >
                      {{ row.title }}
                    </button>
                    <p class="share-review-mobile-snippet">
                      {{ row.answer_snippet }}
                    </p>
                  </div>
                </div>
                <div class="share-review-mobile-meta">
                  <div>
                    <span>{{ t('lens.qa.status') }}</span>
                    <span
                      class="share-review-status"
                      :class="`share-review-status-${reviewStatus(row)}`"
                      >{{ t(`lens.qa.tab${reviewStatus(row)}`) }}</span
                    >
                  </div>
                  <div>
                    <span>{{ t('lens.qa.publishedAt') }}</span>
                    <time
                      :datetime="row.published_at"
                      :title="formatDate(row.published_at, 'yyyy-MM-dd HH:mm')"
                      >{{
                        formatRelativeTime(row.published_at, locale) || '—'
                      }}</time
                    >
                  </div>
                </div>
                <div class="share-review-mobile-footer">
                  <span>{{ row.assistant_name }}</span>
                  <div class="share-review-mobile-actions">
                    <RowActionMenu
                      :label="`${t('common.moreActions')} — ${row.title}`"
                      :actions="rowActions(row)"
                      @select="
                        (key, trigger) => handleAction(row, key, trigger)
                      "
                    />
                  </div>
                </div>
              </article>
            </div>
            <table class="w-full table-fixed">
              <colgroup>
                <col class="share-review-check-col" />
                <col class="share-review-title-col" />
                <col class="share-review-assistant" />
                <col class="share-review-publisher" />
                <col class="share-review-status-col" />
                <col class="share-review-views" />
                <col class="share-review-date-col" />
                <col class="share-review-action-col" />
              </colgroup>
              <thead>
                <tr>
                  <th class="table-head share-review-checkbox">
                    <input
                      ref="desktopSelectAll"
                      type="checkbox"
                      class="share-review-select"
                      :aria-label="t('common.selectAll')"
                      :checked="allSelected"
                      :indeterminate="someSelected"
                      :disabled="!!bulkLoadingKey"
                      @change="setAllSelected($event.target.checked)"
                    />
                  </th>
                  <th class="table-head">
                    {{ t('lens.qa.reviewQuestionColumn') }}
                  </th>
                  <th class="table-head share-review-assistant">
                    {{ t('lens.qa.assistant') }}
                  </th>
                  <th class="table-head share-review-publisher">
                    {{ t('lens.qa.publishedBy') }}
                  </th>
                  <th class="table-head">{{ t('lens.qa.status') }}</th>
                  <th class="table-head share-review-views">
                    {{ t('lens.qa.views') }}
                  </th>
                  <th class="table-head">{{ t('lens.qa.publishedAt') }}</th>
                  <th class="table-head text-right">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody class="bg-surface">
                <tr
                  v-for="row in rows"
                  :key="row.uuid"
                  class="cursor-pointer transition-colors"
                  @click="openDetail(row)"
                >
                  <td class="table-cell share-review-checkbox" @click.stop>
                    <input
                      type="checkbox"
                      class="share-review-select"
                      :aria-label="t('common.selectRow', { name: row.title })"
                      :checked="selectedIds.has(row.uuid)"
                      :disabled="!!bulkLoadingKey"
                      @change="setRowSelected(row, $event.target.checked)"
                    />
                  </td>
                  <td class="table-cell share-review-title-cell">
                    <div class="share-review-title-content">
                      <span class="share-review-icon" aria-hidden="true">
                        <Share2 :size="17" />
                      </span>
                      <div class="share-review-desktop-copy">
                        <button
                          type="button"
                          class="share-review-desktop-title"
                          :title="row.title"
                          @click.stop="openDetail(row)"
                        >
                          {{ row.title }}
                        </button>
                        <div
                          class="share-review-truncate share-review-desktop-snippet"
                          :title="row.answer_snippet"
                        >
                          {{ row.answer_snippet }}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td class="table-cell share-review-assistant text-ink-600">
                    <div class="share-review-assistant-copy">
                      <span
                        class="share-review-visibility"
                        :data-visibility="
                          assistantVisibility(row.assistant_visibility ?? null)
                        "
                        :title="
                          assistantVisibilityDescription(
                            row.assistant_visibility
                          )
                        "
                      >
                        {{
                          assistantVisibilityLabel(
                            row.assistant_visibility ?? null,
                            t
                          )
                        }}
                      </span>
                      <span
                        class="share-review-truncate min-w-0"
                        :title="row.assistant_name"
                      >
                        {{ row.assistant_name }}
                      </span>
                    </div>
                  </td>
                  <td class="table-cell share-review-publisher text-ink-600">
                    <span
                      class="share-review-truncate"
                      :title="row.published_by"
                    >
                      {{ row.published_by }}
                    </span>
                  </td>
                  <td class="table-cell">
                    <span
                      class="share-review-status"
                      :class="`share-review-status-${reviewStatus(row)}`"
                      >{{ t(`lens.qa.tab${reviewStatus(row)}`) }}</span
                    >
                  </td>
                  <td class="table-cell share-review-views text-ink-500">
                    {{ row.view_count }}
                  </td>
                  <td class="table-cell text-ink-500">
                    <time
                      :datetime="row.published_at"
                      :title="formatDate(row.published_at, 'yyyy-MM-dd HH:mm')"
                      >{{
                        formatRelativeTime(row.published_at, locale) || '—'
                      }}</time
                    >
                  </td>
                  <td class="table-cell share-review-actions-cell" @click.stop>
                    <RowActionMenu
                      :label="`${t('common.moreActions')} — ${row.title}`"
                      :actions="rowActions(row)"
                      @select="
                        (key, trigger) => handleAction(row, key, trigger)
                      "
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <PaginationBar
            v-if="!loading && !loadError && totalCount"
            class="share-review-pagination"
            :class="{
              'has-summary-details': hasFilters || selectedRows.length
            }"
            prototype
            numbered
            :page-size="pageSize"
            :current-page="currentPage"
            :total="totalCount"
            @update:page-size="changePageSize"
            @update:current-page="goToPage"
          >
            <template #summary>
              <template v-if="hasFilters && statusCounts.all > totalCount">
                {{
                  t('lens.qa.reviewFilteredFrom', {
                    total: n(statusCounts.all)
                  })
                }}
              </template>
              <i18n-t
                v-if="selectedRows.length"
                keypath="lens.qa.reviewPageSelection"
                scope="global"
              >
                <template #count
                  ><strong class="share-review-selected-count">{{
                    n(selectedRows.length)
                  }}</strong></template
                >
              </i18n-t>
            </template>
          </PaginationBar>
        </div>
      </section>

      <BaseDrawer
        :show="drawerOpen"
        :title="t('lens.qa.detailTitle')"
        :subtitle="detail?.title || ''"
        width="5xl"
        panel-class="share-review-drawer"
        @close="closeDetail"
      >
        <BaseLoading v-if="detailLoading" />
        <div
          v-else-if="detailError"
          role="alert"
          class="space-y-3 py-6 text-sm text-danger-700"
        >
          <p>{{ t('lens.qa.detailFailed') }}</p>
          <BaseButton variant="outline" size="sm" @click="loadDetail">{{
            t('common.tryAgain')
          }}</BaseButton>
        </div>
        <div v-else-if="detail" class="share-review-detail">
          <div
            class="share-review-detail-notice"
            :data-status="reviewStatus(detail)"
            role="status"
          >
            <Info :size="16" aria-hidden="true" />
            <i18n-t
              :keypath="`lens.qa.reviewDetail${reviewStatus(detail)}`"
              tag="span"
            >
              <template #status>
                <strong>{{
                  t(
                    detail.status === 'hidden'
                      ? 'lens.qa.tabHidden'
                      : detail.is_listed
                        ? 'lens.qa.tabListed'
                        : 'lens.qa.reviewDetailPendingLead'
                  )
                }}</strong>
              </template>
              <template #assistant>{{ detail.assistant_name || '-' }}</template>
            </i18n-t>
          </div>
          <section class="share-review-detail-group">
            <h3>{{ t('lens.qa.basicInfo') }}</h3>
            <dl class="share-review-detail-kv">
              <dt>{{ t('lens.qa.assistant') }}</dt>
              <dd>
                {{ detail.assistant_name || '-'
                }}<template v-if="detail.assistant_visibility">
                  ·
                  {{ assistantVisibilityLabel(detail.assistant_visibility, t) }}
                </template>
              </dd>
              <dt>{{ t('lens.qa.publishedBy') }}</dt>
              <dd>{{ detail.published_by || '-' }}</dd>
              <dt>{{ t('lens.qa.publishedAt') }}</dt>
              <dd>{{ formatDate(detail.published_at, 'yyyy-MM-dd HH:mm') }}</dd>
              <dt>{{ t('lens.qa.views') }}</dt>
              <dd>{{ detail.view_count }}</dd>
            </dl>
          </section>
          <section class="share-review-detail-group">
            <h3>{{ t('lens.qa.question') }}</h3>
            <div class="share-review-question-bubble">
              {{ detail.question || '-' }}
            </div>
          </section>
          <section class="share-review-detail-group">
            <h3>{{ t('lens.qa.answer') }}</h3>
            <div class="share-review-answer-row">
              <span class="share-review-answer-avatar" aria-hidden="true">
                <Bot :size="16" />
              </span>
              <div class="share-review-answer-bubble">
                <MarkdownRenderer :content="detail.answer || ''" />
              </div>
            </div>
          </section>
        </div>

        <template v-if="detail" #footer>
          <div class="share-review-detail-footer">
            <BaseButton
              v-if="!detail.is_listed && detail.status === 'published'"
              variant="primary"
              size="sm"
              :loading="actionLoading"
              :disabled="moderationUnavailable"
              @click="apply(detail, { is_listed: true })"
            >
              <Check v-if="!actionLoading" :size="14" aria-hidden="true" />
              {{ t('lens.qa.approve') }}
            </BaseButton>
            <BaseButton
              v-if="detail.is_listed && detail.status === 'published'"
              variant="outline"
              size="sm"
              :loading="actionLoading"
              :disabled="moderationUnavailable"
              class="share-review-footer-accent"
              @click="apply(detail, { is_listed: false })"
            >
              {{ t('lens.qa.unlist') }}
            </BaseButton>
            <BaseButton
              v-if="detail.status === 'published'"
              variant="outline"
              size="sm"
              :loading="actionLoading"
              :disabled="moderationUnavailable"
              @click="requestHide(detail, $event.currentTarget)"
            >
              {{ t('lens.qa.hide') }}
            </BaseButton>
            <BaseButton
              v-if="detail.status === 'hidden'"
              variant="outline"
              size="sm"
              :loading="actionLoading"
              :disabled="moderationUnavailable"
              class="share-review-footer-accent"
              @click="apply(detail, { status: 'published' })"
            >
              <RotateCcw v-if="!actionLoading" :size="14" aria-hidden="true" />
              {{ t('lens.qa.restore') }}
            </BaseButton>
            <BaseButton variant="outline" size="sm" @click="closeDetail">
              {{ t('common.close') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>

      <BaseModal
        :show="!!hideTarget || bulkHideOpen"
        :title="
          bulkHideOpen
            ? t('lens.qa.reviewBulkHideTitle', bulkHideCount)
            : t('lens.qa.reviewHideTitle')
        "
        :icon="Ban"
        icon-type="error"
        description-id="share-review-hide-description"
        confirmation
        @close="closeHideConfirmation"
      >
        <p id="share-review-hide-description" class="confirmation-description">
          {{
            t(
              bulkHideOpen
                ? 'lens.qa.reviewBulkHideDescription'
                : 'lens.qa.reviewHideDescription'
            )
          }}
        </p>
        <template #footer>
          <BaseButton variant="outline" @click="closeHideConfirmation">
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            variant="danger"
            :disabled="moderationUnavailable"
            @click="confirmHide"
          >
            {{ t('lens.qa.hide') }}
          </BaseButton>
        </template>
      </BaseModal>
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  Ban,
  Bot,
  Check,
  Info,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Share2,
  X
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import CatalogRetryState from '@/pages/lens/components/CatalogRetryState.vue'
import ListLoadingState from '@/pages/lens/components/ListLoadingState.vue'
import { getAdminShare, listAdminShares, updateAdminShare } from '@/api/lens'
import { formatDate } from '@/utils/formatting'
import { qaShareUrl } from '@/utils/lens'
import { formatRelativeTime } from '@/utils/timezone'
import { useUserStore } from '@/store/user'
import { useToast } from '@/composables/useToast'
import { useTableSelection } from '@/composables/useTableSelection'
import {
  assistantVisibility,
  assistantVisibilityLabel
} from '@/pages/lens/assistantDetails'

import { applyShareReviewBatch } from './shareReviewBatch'

const { t, n, locale } = useI18n()
const { showSuccess, showError } = useToast()

const TAB_PARAMS = {
  all: {},
  pending: { listed: 'false', status: 'published' },
  listed: { listed: 'true', status: 'published' },
  hidden: { status: 'hidden' }
}
const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const rows = ref([])
const totalCount = ref(0)
const loading = ref(true)
const hasLoadedList = ref(false)
const activeTab = computed(() => {
  const tab = route.query.tab
  return typeof tab === 'string' && Object.hasOwn(TAB_PARAMS, tab) ? tab : 'all'
})
const searchQuery = ref('')
const searchInput = ref(null)
const emptyHeading = ref(null)
const reviewContent = ref(null)
const desktopSelectAll = ref(null)
const assistantFilter = ref('')
const assistants = ref([])
const statusCounts = ref({})
let searchTimer
const currentPage = ref(1)
const pageSize = ref(20)
const drawerOpen = ref(false)
const refreshButton = ref(null)
const hideTarget = ref(null)
const selectedUuid = ref(null)
const detail = ref(null)
const detailLoading = ref(false)
const detailError = ref(false)
const actionLoading = ref(false)
const loadError = ref(false)
const bulkLoadingKey = ref('')
const moderationUnavailable = computed(
  () => readonly.value || actionLoading.value || !!bulkLoadingKey.value
)
let listRequest = 0
let paginationRetry = null
let detailRequest = 0
let bulkGeneration = 0
let pageActive = true

const {
  allSelected,
  clearSelection,
  selectedIds,
  selectedRows,
  setAllSelected,
  setRowSelected,
  someSelected
} = useTableSelection(rows, (row) => row.uuid)

const canBulkApprove = computed(() =>
  selectedRows.value.some((row) => row.status === 'published' && !row.is_listed)
)
const bulkHideOpen = ref(false)
const bulkHideCount = computed(
  () => selectedRows.value.filter((row) => row.status === 'published').length
)
watch(bulkHideCount, (count) => {
  if (!count) bulkHideOpen.value = false
})

const tabs = computed(() => [
  { key: 'all', label: t('lens.qa.tabAll') },
  { key: 'pending', label: t('lens.qa.tabPending') },
  { key: 'listed', label: t('lens.qa.tabListed') },
  { key: 'hidden', label: t('lens.qa.tabHidden') }
])

const totalPages = computed(() =>
  Math.max(1, Math.ceil(totalCount.value / pageSize.value))
)

const hasFilters = computed(
  () =>
    activeTab.value !== 'all' ||
    !!searchQuery.value.trim() ||
    !!assistantFilter.value
)

const hasKnownEmptyList = computed(
  () =>
    hasLoadedList.value &&
    !hasFilters.value &&
    (statusCounts.value.all ?? totalCount.value) === 0
)

const hasNoShares = computed(
  () => hasKnownEmptyList.value && !loading.value && !loadError.value
)

const showListContext = computed(() => hasLoadedList.value || hasFilters.value)

function changePageSize(size) {
  if (loading.value || size === pageSize.value) return
  pageSize.value = size
  currentPage.value = 1
  return loadPage('[role="combobox"]')
}

function goToPage(page) {
  if (
    loading.value ||
    page < 1 ||
    page > totalPages.value ||
    page === currentPage.value
  ) {
    return
  }
  currentPage.value = page
  return loadPage('[aria-current="page"]')
}

function retryList() {
  if (loading.value) return
  return paginationRetry?.request === listRequest
    ? loadPage(paginationRetry.control)
    : loadPage()
}

async function loadPage(control) {
  const active = document.activeElement
  const restoreFocus = active?.closest(
    '.share-review-pagination, .share-review-load-error'
  )
  const pending = load()
  const request = listRequest
  await pending
  await nextTick()
  if (!pageActive || request !== listRequest) return

  paginationRetry = loadError.value && control ? { request, control } : null
  if (
    !restoreFocus ||
    (document.activeElement !== active &&
      document.activeElement !== document.body)
  ) {
    return
  }
  const selector = loadError.value
    ? '.share-review-load-error button'
    : control && `.share-review-pagination ${control}`
  const target =
    (selector && reviewContent.value?.querySelector(selector)) ||
    searchInput.value ||
    emptyHeading.value ||
    refreshButton.value
  target?.focus()
}

function extractRows(data) {
  if (Array.isArray(data)) {
    return data
  }
  return data?.results || []
}

async function load() {
  bulkGeneration++
  clearSelection()
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = null
  const request = ++listRequest
  const searchWasFocused =
    searchInput.value?.ownerDocument?.activeElement === searchInput.value
  loading.value = true
  try {
    const data = await listAdminShares({
      ...TAB_PARAMS[activeTab.value],
      search: searchQuery.value.trim(),
      assistant: assistantFilter.value,
      page: currentPage.value,
      page_size: pageSize.value
    })
    if (request !== listRequest) return
    rows.value = extractRows(data)
    statusCounts.value = data?.status_counts || {}
    assistants.value = data?.assistants || []
    totalCount.value = Array.isArray(data)
      ? data.length
      : Number(data?.count ?? rows.value.length)
    hasLoadedList.value = true
    loadError.value = false
  } catch {
    if (request !== listRequest) return
    loadError.value = true
  } finally {
    if (request === listRequest) loading.value = false
  }
  if (!searchWasFocused || !hasNoShares.value) return
  await nextTick()
  if (
    pageActive &&
    request === listRequest &&
    document.activeElement === document.body
  ) {
    emptyHeading.value?.focus()
  }
}

function setTab(key) {
  if (key === activeTab.value) return
  return router.replace({
    query: { ...route.query, tab: key === 'all' ? undefined : key }
  })
}

watch(activeTab, () => {
  currentPage.value = 1
  load()
})

function scheduleSearch() {
  clearTimeout(searchTimer)
  bulkGeneration++
  clearSelection()
  listRequest++
  loading.value = true
  searchTimer = setTimeout(() => {
    currentPage.value = 1
    load()
  }, 250)
}

function filterAssistant() {
  currentPage.value = 1
  load()
}

function clearSearch() {
  searchQuery.value = ''
  currentPage.value = 1
  searchInput.value?.focus()
  load()
}

function resetFilters() {
  searchQuery.value = ''
  assistantFilter.value = ''
  searchInput.value?.focus()
  if (activeTab.value !== 'all') return setTab('all')
  currentPage.value = 1
  load()
}

function reviewStatus(row) {
  return row.status === 'hidden'
    ? 'Hidden'
    : row.is_listed
      ? 'Listed'
      : 'Pending'
}

function assistantVisibilityDescription(visibility) {
  const key = assistantVisibility(visibility ?? null)
  return key === 'unknown'
    ? assistantVisibilityLabel(key, t)
    : t(`lensAdmin.visibility.${key}Desc`)
}

function rowActions(row) {
  const actions = [{ key: 'detail', label: t('lens.qa.viewDetail') }]
  if (row.status === 'published')
    actions.push({ key: 'preview', label: t('lens.qa.preview') })
  if (row.status === 'published') {
    actions.push({
      key: row.is_listed ? 'unlist' : 'approve',
      label: t(row.is_listed ? 'lens.qa.unlist' : 'lens.qa.approve'),
      disabled: moderationUnavailable.value
    })
    actions.push({
      key: 'hide',
      label: t('lens.qa.hide'),
      variant: 'danger',
      disabled: moderationUnavailable.value
    })
  } else {
    actions.push({
      key: 'restore',
      label: t('lens.qa.restore'),
      disabled: moderationUnavailable.value
    })
  }
  return actions
}

function handleAction(row, key, trigger) {
  if (key === 'detail') {
    trigger?.focus()
    return openDetail(row)
  }
  if (key === 'preview')
    return window.open(qaShareUrl(row.token), '_blank', 'noopener')
  if (key === 'hide') return requestHide(row, trigger)
  const payload = {
    approve: { is_listed: true },
    unlist: { is_listed: false },
    restore: { status: 'published' }
  }[key]
  if (payload) apply(row, payload)
}

function requestHide(row, trigger) {
  if (
    moderationUnavailable.value ||
    hideTarget.value ||
    row.status !== 'published'
  )
    return
  trigger?.focus()
  hideTarget.value = row
}

function closeHideConfirmation() {
  hideTarget.value = null
  bulkHideOpen.value = false
}

function focusAfterHide() {
  if (!pageActive || typeof document === 'undefined') return
  const current = document.activeElement
  if (
    current !== document.body &&
    !current?.closest('[aria-describedby="share-review-hide-description"]')
  )
    return
  const fallback = drawerOpen.value
    ? document.querySelector('.share-review-drawer [data-drawer-header] button')
    : refreshButton.value
  fallback?.focus()
}

async function confirmHide() {
  if (bulkHideOpen.value) {
    return runBulkAction('hide')
  }
  const row = hideTarget.value
  if (!row || moderationUnavailable.value) return
  closeHideConfirmation()
  const saving = apply(row, { status: 'hidden' })
  await nextTick()
  focusAfterHide()
  await saving
  await nextTick()
  focusAfterHide()
}

async function openDetail(row) {
  selectedUuid.value = row.uuid
  drawerOpen.value = true
  detail.value = null
  await loadDetail()
}

function closeDetail() {
  detailRequest++
  drawerOpen.value = false
  selectedUuid.value = null
  detail.value = null
}

async function loadDetail() {
  if (!selectedUuid.value) return
  const request = ++detailRequest
  const uuid = selectedUuid.value
  detailLoading.value = true
  detailError.value = false
  try {
    const data = await getAdminShare(uuid)
    if (request !== detailRequest || selectedUuid.value !== uuid) return
    detail.value = data
  } catch {
    if (request !== detailRequest) return
    detail.value = null
    detailError.value = true
    showError(t('lens.qa.detailFailed'))
  } finally {
    if (request === detailRequest) detailLoading.value = false
  }
}

async function apply(row, payload) {
  if (moderationUnavailable.value) return
  actionLoading.value = true
  try {
    await updateAdminShare(row.uuid, {
      ...payload,
      expected_updated_at: row.updated_at
    })
    showSuccess(t('lens.qa.actionDone'))
    await load()
    if (drawerOpen.value && selectedUuid.value === row.uuid) {
      await loadDetail()
    }
  } catch (error) {
    showError(
      t(
        error?.response?.status === 409
          ? 'lens.qa.reviewConflict'
          : 'lens.qa.shareFailed'
      )
    )
  } finally {
    actionLoading.value = false
  }
}

function reviewIdentity() {
  return JSON.stringify([
    userStore.userInfo?.id,
    userStore.userInfo?.tenant?.uuid,
    userStore.userInfo?.tenant_role,
    userStore.delegation || null
  ])
}

watch(reviewIdentity, closeHideConfirmation)

async function cancelBulkSelection() {
  bulkGeneration++
  clearSelection()
  await nextTick()
  focusReviewSelection()
}

function focusReviewSelection() {
  const current = document.activeElement
  if (
    !pageActive ||
    (current !== document.body &&
      (hideTarget.value ||
        bulkHideOpen.value ||
        !current?.closest(
          '[aria-describedby="share-review-hide-description"]'
        )))
  ) {
    return
  }
  const target = desktopSelectAll.value?.getClientRects().length
    ? desktopSelectAll.value
    : reviewContent.value?.querySelector('.share-review-mobile-select input')
  target?.focus()
}

async function runBulkAction(action) {
  if (readonly.value || bulkLoadingKey.value || actionLoading.value) return
  const targets = selectedRows.value.filter(
    (row) => row.status === 'published' && (action === 'hide' || !row.is_listed)
  )
  if (!targets.length || !['approve', 'hide'].includes(action)) return
  const shouldRestoreFocus = !!document.activeElement?.closest(
    '.share-review-bulk, [aria-describedby="share-review-hide-description"]'
  )
  const identity = reviewIdentity()
  const generation = ++bulkGeneration
  const payload =
    action === 'approve' ? { is_listed: true } : { status: 'hidden' }
  bulkHideOpen.value = false
  bulkLoadingKey.value = action
  try {
    const result = await applyShareReviewBatch(
      targets,
      payload,
      updateAdminShare,
      () =>
        pageActive &&
        generation === bulkGeneration &&
        identity === reviewIdentity()
    )
    if (!pageActive || identity !== reviewIdentity()) return
    if (result.interrupted) {
      showError(
        t('lens.qa.batchInterrupted', { count: result.succeeded.length })
      )
    } else if (result.failed.length) {
      showError(
        t('lens.qa.batchPartialFailure', {
          succeeded: result.succeeded.length,
          failed: result.failed.map(({ row }) => row.title).join(', ')
        })
      )
    } else {
      showSuccess(t('lens.qa.batchDone', { count: result.succeeded.length }))
    }
    await load()
  } finally {
    bulkLoadingKey.value = ''
    if (shouldRestoreFocus) {
      await nextTick()
      focusReviewSelection()
    }
  }
}

onMounted(load)
onBeforeUnmount(() => {
  pageActive = false
  bulkGeneration++
  clearTimeout(searchTimer)
  listRequest++
  detailRequest++
})
</script>

<style scoped>
.share-review-heading {
  position: relative;
  min-height: 0;
  margin-bottom: 12px;
  padding-right: 40px;
}

.share-review-heading .admin-page-subtitle {
  margin: 0;
}

.share-review-refresh {
  position: absolute;
  inset: 0 0 auto auto;
  display: grid;
  width: 32px;
  height: 28px;
  place-items: center;
  padding: 0;
  border-radius: 8px;
  color: var(--sl-text-muted);
}

.share-review-refresh:hover,
.share-review-refresh:focus-visible {
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}

.share-review-refresh[aria-disabled='true'] {
  opacity: 0.55;
}

@media (821px <= width <= 950px) {
  .share-review-heading {
    padding-right: 32px;
  }

  .share-review-heading .admin-heading-copy {
    column-gap: 12px;
  }

  .share-review-refresh {
    width: 28px;
  }
}

@media (any-pointer: coarse), (hover: none) {
  .share-review-heading {
    padding-right: 52px;
  }

  .share-review-refresh {
    top: -9px;
    min-width: 44px;
    min-height: 44px;
  }
}

.share-review-notice {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  margin: 0 0 12px;
  padding: 10px 14px;
  border: 1px solid rgba(59, 120, 216, 0.22);
  border-radius: 14px;
  background: #e8f0fd;
  color: #275da9;
  font-size: 12.5px;
  line-height: 1.55;
}

.share-review-notice strong {
  font-weight: 600;
}

.share-review-notice > div {
  min-width: 0;
  flex: 1;
}

.share-review-notice svg {
  flex: 0 0 16px;
  margin-top: 2px;
}

.share-review-page .admin-toolbar-search {
  flex-basis: 200px;
  margin: 0;
}

.share-review-page .admin-status-tabs {
  gap: 2px;
}

.share-review-page .admin-status-tabs button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  line-height: 1;
}

.share-review-page .admin-status-tabs small {
  margin: 0;
  font:
    500 10px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.share-review-page .admin-filter-chip {
  max-width: 100%;
}

.share-review-clear-filters {
  height: 28px;
  padding: 0 9px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}

.share-review-bulk {
  --review-bulk-danger: #b83f30;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--sl-border-default);
  background: var(--sl-brand-soft);
}

:global(:root[data-theme='dark'] .share-review-bulk) {
  --review-bulk-danger: #f2806f;
}

.share-review-bulk-count {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}

.share-review-bulk-divider {
  flex: 0 0 1px;
  height: 18px;
  background: var(--sl-accent);
  opacity: 0.25;
}

.share-review-bulk-clear,
.share-review-bulk-button {
  display: grid;
  height: 28px;
  place-items: center;
  border-radius: 8px;
}

.share-review-bulk-clear {
  width: 28px;
  color: var(--sl-text-muted);
}

.share-review-bulk-button span {
  display: inline-flex;
  min-width: 100%;
  height: 28px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-strong);
  border-radius: inherit;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}

.share-review-bulk-button.is-danger span {
  border-color: var(--review-bulk-danger);
  color: var(--review-bulk-danger);
}

.share-review-bulk-button svg {
  opacity: 0.75;
}

.share-review-bulk-clear:hover,
.share-review-bulk-button:hover:not(:disabled) span {
  background: var(--sl-bg-hover);
}

.share-review-bulk-button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.share-review-bulk button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 1px;
}

@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .share-review-bulk {
    row-gap: 0;
    padding-block: 2px;
  }

  .share-review-bulk button {
    min-width: 44px;
    height: 44px;
  }

  .share-review-bulk-clear {
    margin-inline: -8px;
  }
}

@media (max-width: 820px) {
  .share-review-bulk {
    padding: 0 14px;
  }
}

:global(:root:has(.layout-admin) .share-review-drawer[data-drawer-panel]) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}

:global(.share-review-drawer [data-drawer-header]) {
  align-items: flex-start;
  padding: 14px 18px;
}

:global(.share-review-drawer [data-drawer-header] h2) {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.3;
}

:global(.share-review-drawer [data-drawer-header] p) {
  display: -webkit-box;
  margin: 4px 0 0;
  color: var(--sl-text-muted);
  font-family: var(--sl-font-mono, monospace);
  font-size: 11px;
  line-height: 1.3;
  white-space: normal;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

:global(.share-review-drawer [data-drawer-header] button) {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  margin-inline-start: 10px;
  padding: 0;
  border-radius: 10px;
  color: var(--sl-text-muted);
}

:global(.share-review-drawer [data-drawer-header] button svg) {
  width: 16px;
  height: 16px;
}

:global(.share-review-drawer [data-drawer-header] button:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}

:global(.share-review-drawer [data-drawer-body]) {
  padding: 16px 18px;
}

:global(.share-review-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}

:global(
  :root:has(.layout-admin)
    .share-review-drawer
    [data-drawer-footer]
    [data-ui-button]
) {
  height: 34px;
  min-height: 34px;
  gap: 6px;
  padding: 0 14px;
  border-radius: 8px;
  line-height: 1;
}

.share-review-detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.share-review-detail-notice {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgba(59, 120, 216, 0.22);
  border-radius: 8px;
  background: #e8f0fd;
  color: #245cad;
  font-size: 12.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.share-review-detail-notice[data-status='Listed'] {
  border-color: rgba(31, 165, 111, 0.22);
  background: #e6f7ef;
  color: #166447;
}

:global(:root[data-theme='dark'] .share-review-notice),
:global(:root[data-theme='dark'] .share-review-detail-notice) {
  border-color: rgba(127, 176, 245, 0.22);
  background: rgba(127, 176, 245, 0.14);
  color: #7fb0f5;
}

:global(
  :root[data-theme='dark'] .share-review-detail-notice[data-status='Listed']
) {
  border-color: rgba(73, 211, 154, 0.22);
  background: rgba(73, 211, 154, 0.14);
  color: #73dfb2;
}

.share-review-detail-notice svg {
  flex-shrink: 0;
  margin-top: 2px;
}

.share-review-detail-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.share-review-detail-group h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-muted);
  font: 600 10px/1 var(--sl-font-mono, monospace);
  letter-spacing: 0.09em;
  text-transform: uppercase;
}

.share-review-detail-group h3::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}

.share-review-detail-kv {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 9px 12px;
  margin-block: 14px;
  color: var(--sl-text-primary);
}

.share-review-detail-kv dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.share-review-detail-kv dd {
  min-width: 0;
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.share-review-question-bubble {
  width: fit-content;
  max-width: 80%;
  margin-left: auto;
  padding: 10px 14px;
  border: 1px solid transparent;
  border-radius: 20px 20px 6px;
  background: var(--sl-brand-soft);
  color: var(--sl-text-primary);
  font-size: 13.5px;
  line-height: 1.8;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.share-review-answer-row {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}

.share-review-answer-avatar {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: var(--sl-accent);
  color: #fff;
}

.share-review-answer-bubble {
  min-width: 0;
  flex: 1;
  padding: 2px 4px;
  border: 1px solid transparent;
  overflow-wrap: anywhere;
}

.share-review-answer-bubble :deep(.markdown-content) {
  font-size: 15px;
  line-height: 1.9;
}

.share-review-answer-bubble :deep(.markdown-content h1),
.share-review-answer-bubble :deep(.markdown-content h2),
.share-review-answer-bubble :deep(.markdown-content h3) {
  font-size: 17px;
  line-height: 1.4;
}

.share-review-detail-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.share-review-detail-footer > :last-child {
  margin-left: auto;
}

.share-review-detail-footer .share-review-footer-accent {
  color: var(--sl-brand-strong);
}

@media (min-width: 821px) {
  :global(.share-review-drawer[data-drawer-panel]) {
    border-inline-start: 1px solid var(--sl-border-default);
  }
}

.share-review-content {
  min-width: 0;
}
.share-review-pagination.admin-pagination-numbered {
  padding-block: 9px;
}
.share-review-selected-count {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.share-review-pagination :deep(.admin-page-button),
.share-review-pagination :deep(.admin-page-ellipsis) {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}
@media (any-pointer: coarse), (hover: none) {
  .share-review-pagination :deep(.admin-page-button) {
    min-width: 44px;
    height: 44px;
  }
}
@media (max-width: 820px) {
  .share-review-pagination.admin-pagination-numbered {
    padding-block: 2px;
  }
}
@media (390px <= width <= 820px) and (hover: hover) and (not (any-pointer: coarse)) {
  .share-review-pagination:not(.has-summary-details):has(> nav):not(
      :has(> nav > :nth-child(7))
    ) {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto minmax(max-content, 1fr);
    column-gap: 10px;
    padding-inline: 6px;
  }
  .share-review-pagination > :deep(span:first-child) {
    grid-column: 2;
  }
  .share-review-pagination > :deep(.admin-pagination-controls) {
    justify-self: end;
  }
}
.share-review-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  color: var(--sl-text-muted);
  text-align: center;
}
.share-review-empty-icon {
  display: inline-flex;
  width: 44px;
  height: 44px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.share-review-empty h2 {
  margin: 0;
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.share-review-empty p {
  max-width: 46ch;
  margin: 0;
  overflow-wrap: anywhere;
  font-size: 12.5px;
  line-height: 1.65;
}
.share-review-empty-actions {
  display: flex;
  margin-top: 4px;
}
.share-review-empty-action {
  position: relative;
  height: 36px;
  padding: 0 18px;
  border-color: var(--sl-border-strong);
  border-radius: 999px;
  background: var(--sl-bg-surface);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.share-review-empty-action:hover {
  background: var(--sl-bg-hover);
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .share-review-empty-action::after {
    position: absolute;
    inset: -4px 0;
    content: '';
  }
}
@media (any-pointer: coarse), (hover: none) {
  .share-review-clear-filters {
    min-height: 44px;
  }
}
.share-review-mobile-list {
  display: none;
}
.share-review-table-wrap {
  container-type: inline-size;
}

.share-review-table-wrap table {
  --review-status-listed: #1fa56f;
  --review-status-pending: #c27a0a;
  --review-status-hidden: #d4503f;
  min-width: 0;
  border-collapse: separate;
  border-spacing: 0;
}

:global(:root[data-theme='dark'] .share-review-table-wrap table) {
  --review-status-listed: #49d39a;
  --review-status-pending: #efb04c;
  --review-status-hidden: #f2806f;
}

.share-review-check-col {
  width: 52px;
}

.share-review-title-col {
  width: calc((100cqw - 562px) * 2 / 3 + 16px);
}

col.share-review-publisher {
  width: 106px;
}

.share-review-status-col,
.share-review-date-col {
  width: 116px;
}

col.share-review-views {
  width: 80px;
}

.share-review-action-col {
  width: 60px;
}

.table-head,
.table-cell {
  padding-inline: 0 16px;
  overflow-wrap: anywhere;
}

.table-head {
  height: 40px;
  border-bottom: 1px solid var(--sl-border-default);
  color: var(--sl-text-muted);
  font-size: 13px;
  font-weight: 500;
  text-align: left;
}

.table-cell {
  height: 56px;
  padding-block: 8px;
  border-bottom: 1px solid var(--sl-border-soft);
  font-size: 13px;
  vertical-align: middle;
}

tbody tr:last-child .table-cell {
  border-bottom: 0;
}

.share-review-table-wrap tbody tr:hover {
  background: var(--sl-bg-hover);
}

.share-review-table-wrap tbody tr:has(.share-review-select:checked) {
  background: var(--sl-brand-soft);
}

tbody tr:has(.share-review-select:checked) .share-review-checkbox {
  box-shadow: inset 2px 0 var(--sl-accent);
}

:is(.table-head, .table-cell).share-review-views {
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.table-cell.share-review-views {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}

.table-cell.share-review-actions-cell {
  padding-inline-end: calc(30px - var(--sl-dropdown-height) / 2);
  text-align: right;
}

.share-review-checkbox {
  padding-left: 16px;
}
.share-review-select {
  width: 16px;
  height: 16px;
  flex: 0 0 16px;
  appearance: auto;
  accent-color: var(--sl-accent);
  cursor: pointer;
}
.share-review-title-content {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.share-review-desktop-copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 3px;
}

.share-review-desktop-title {
  display: -webkit-box;
  overflow: hidden;
  overflow-wrap: anywhere;
  text-align: left;
  color: var(--sl-text-primary);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.share-review-desktop-snippet {
  color: var(--sl-text-muted);
  font:
    400 12px/1.2 'JetBrains Mono',
    ui-monospace,
    monospace;
}

.share-review-icon {
  display: inline-flex;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #ececf0;
  color: var(--sl-text-muted);
}

:global(:root[data-theme='dark'] .share-review-icon) {
  background: #2c2e35;
}

.share-review-visibility {
  display: block;
  height: 22px;
  max-width: 100%;
  flex-shrink: 0;
  overflow: hidden;
  padding-inline: 10px;
  border-radius: 6px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 500;
  line-height: 22px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.share-review-visibility[data-visibility='tenant'],
.share-review-visibility[data-visibility='public'] {
  background: #e6f7ef;
  color: #166447;
}

:global(
  :root[data-theme='dark'] .share-review-visibility[data-visibility='tenant']
),
:global(
  :root[data-theme='dark'] .share-review-visibility[data-visibility='public']
) {
  background: rgba(73, 211, 154, 0.14);
  color: #49d39a;
}

.share-review-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--sl-text-secondary);
}

.share-review-status::before {
  width: 6px;
  height: 6px;
  flex: 0 0 6px;
  border-radius: 999px;
  background: var(--sl-text-muted);
  content: '';
}

.share-review-status-Listed::before {
  background: #18a66b;
}
.share-review-status-Pending::before {
  background: #c88719;
}
.share-review-status-Hidden::before {
  background: #8d94a3;
}

table .share-review-status {
  gap: 6px;
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}

table .share-review-status::before {
  width: 7px;
  height: 7px;
  flex-basis: 7px;
}

table .share-review-status-Listed::before {
  background: var(--review-status-listed);
}

table .share-review-status-Pending::before {
  background: var(--review-status-pending);
}

table .share-review-status-Hidden::before {
  background: var(--review-status-hidden);
}

.table-cell:is(
  .share-review-title-cell,
  .share-review-assistant,
  .share-review-publisher
) {
  max-width: 0;
}

.share-review-assistant-copy {
  display: flex;
  min-width: 0;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  font-size: 14px;
  line-height: 1.45;
}

.share-review-truncate {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.share-review-actions-cell {
  overflow: visible;
  white-space: nowrap;
}

.share-review-table-wrap :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
  stroke-width: 1.7;
  transform: rotate(90deg);
}

@media (max-width: 820px) {
  :global(.share-review-drawer [data-drawer-header]) {
    padding: 12px;
  }

  :global(.share-review-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }

  :global(.share-review-drawer [data-drawer-footer]) {
    padding: 10px 12px;
  }

  .share-review-detail-kv {
    grid-template-columns: 88px minmax(0, 1fr);
  }

  .share-review-question-bubble {
    max-width: 92%;
    padding: 9px 12px;
    font-size: 14px;
  }

  .share-review-answer-avatar {
    width: 24px;
    height: 24px;
    flex-basis: 24px;
  }

  .share-review-answer-avatar svg {
    width: 15px;
    height: 15px;
  }

  :global(
    :root:has(.layout-admin)
      .share-review-drawer
      [data-drawer-footer]
      [data-ui-button]
  ) {
    height: auto;
    flex: 1;
    padding: 4px 6px;
    line-height: 1.2;
  }

  .share-review-detail-footer > :last-child {
    margin-left: 8px;
  }
}

@media (pointer: coarse) {
  :global(.share-review-drawer [data-drawer-header] button) {
    width: 44px;
    height: 44px;
  }

  :global(
    :root:has(.layout-admin)
      .share-review-drawer
      [data-drawer-footer]
      [data-ui-button]
  ) {
    min-width: 44px;
    min-height: 44px;
  }
}

@container (width < 744px) {
  .share-review-title-col {
    width: calc((100cqw - 456px) * 2 / 3 + 16px);
  }

  .share-review-publisher {
    display: none;
  }
}

@container (width < 628px) {
  .share-review-title-col {
    width: 25%;
  }

  .share-review-views {
    display: none;
  }
}

@container (width < 595px) {
  .share-review-title-col {
    width: auto;
  }

  .share-review-assistant {
    display: none;
  }
}

@media (max-width: 820px) {
  .share-review-heading {
    padding-right: 0;
  }

  .share-review-heading h1 {
    width: 100%;
    padding-right: 48px;
  }

  .share-review-heading .admin-heading-copy {
    display: flex;
    width: 100%;
    row-gap: 2px;
  }

  .share-review-heading .admin-page-subtitle {
    min-width: 0;
  }

  .share-review-refresh {
    top: -14px;
    width: 40px;
    height: 38px;
  }

  .share-review-table-wrap table {
    display: none;
  }

  .share-review-mobile-list {
    display: block;
  }

  .share-review-mobile-card {
    position: relative;
    padding: 12px 14px;
    border-bottom: 1px solid var(--sl-border-soft);
  }

  .share-review-mobile-card:has(.share-review-select:checked) {
    background: var(--sl-brand-soft);
    box-shadow: inset 2px 0 var(--sl-accent);
  }

  .share-review-mobile-heading {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 3px 30px 0 0;
  }

  .share-review-mobile-heading .share-review-icon {
    width: 30px;
    height: 30px;
    flex-basis: 30px;
  }

  .share-review-mobile-select {
    position: absolute;
    top: 1px;
    right: 0;
    display: flex;
    width: 44px;
    height: 44px;
    padding-right: 2px;
    align-items: center;
    justify-content: center;
  }

  .share-review-mobile-select .share-review-select {
    width: 18px;
    flex-basis: 18px;
  }

  .share-review-mobile-actions :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }

  .share-review-mobile-copy {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
  }

  .share-review-mobile-title {
    display: block;
    min-width: 0;
    max-width: 100%;
    text-align: left;
    overflow-wrap: anywhere;
    color: var(--sl-text-primary);
    font-size: 13px;
    font-weight: 600;
    line-height: 1.3;
  }

  .share-review-mobile-snippet {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--sl-text-muted);
    font-family: 'JetBrains Mono', ui-monospace, monospace;
    font-size: 10.5px;
    line-height: 1.2;
  }

  .share-review-mobile-meta {
    margin-top: 6px;
  }

  .share-review-mobile-meta,
  .share-review-mobile-footer {
    color: var(--sl-text-muted);
    font-size: 12px;
    line-height: 1.4;
    overflow-wrap: anywhere;
  }

  .share-review-mobile-meta > div {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding-block: 3px;
  }

  .share-review-mobile-meta > div > :first-child {
    flex: 0 0 76px;
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
  }

  .share-review-mobile-meta .share-review-status {
    gap: 6px;
    font-weight: 500;
    line-height: 1;
  }

  .share-review-mobile-meta .share-review-status::before {
    width: 7px;
    height: 7px;
    flex-basis: 7px;
  }

  .share-review-mobile-footer {
    display: flex;
    min-height: 37px;
    align-items: center;
    padding: 6px 44px 3px 0;
  }

  .share-review-mobile-actions {
    position: absolute;
    right: 6px;
    bottom: 7px;
    display: flex;
    justify-content: flex-end;
  }

  .share-review-page .admin-status-tabs {
    scrollbar-width: none;
  }

  .share-review-page .admin-status-tabs button {
    height: 28px;
    padding-inline: 12px;
  }

  .share-review-page .admin-toolbar-search {
    flex-basis: 100%;
    height: 36px;
  }

  .share-review-page .platform-list-search-clear {
    width: 32px;
    height: 32px;
    flex-basis: 32px;
  }

  .share-review-page .admin-filter-chip :deep(button[role='combobox']) {
    isolation: isolate;
    border-color: transparent;
    background: transparent;
  }

  .share-review-page .admin-filter-chip :deep(button[role='combobox']::before) {
    position: absolute;
    z-index: -1;
    inset: 3px -1px;
    border: 1px dashed var(--sl-border-strong);
    border-radius: 8px;
    pointer-events: none;
    content: '';
  }

  .share-review-page
    .admin-filter-chip.is-set
    :deep(button[role='combobox']::before) {
    border: 1px solid var(--sl-accent);
    background: var(--sl-brand-soft);
  }

  .share-review-page .admin-filter-chip :deep(button:focus-visible::before) {
    outline: 2px solid var(--sl-accent);
    outline-offset: 1px;
  }
}

@media (max-width: 820px) and (hover: hover) and (not (any-pointer: coarse)) {
  .share-review-page .admin-filter-chip {
    margin-block: -4px;
  }
}

@media (max-width: 820px) and ((any-pointer: coarse) or (hover: none)) {
  .share-review-heading h1 {
    min-height: 28px;
  }
}

@media (max-width: 820px) and (pointer: coarse) {
  .share-review-page .admin-toolbar-search,
  .share-review-page .platform-list-search-clear,
  .share-review-page .admin-status-tabs button {
    min-height: 44px;
  }

  .share-review-page .platform-list-search-clear {
    min-width: 44px;
  }
}
@media (max-width: 390px) and (pointer: coarse) {
  .share-review-page .admin-status-tabs button {
    padding-inline: 8px;
  }
}
</style>
