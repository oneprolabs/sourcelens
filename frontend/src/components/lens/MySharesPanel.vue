<template>
  <div
    ref="resultsScroll"
    class="my-shares-scroll min-h-0 flex-1 overflow-y-auto"
  >
    <div
      class="mx-auto w-full max-w-[1560px] px-3 pb-7 pt-[14px] min-[821px]:px-8 min-[821px]:pb-8 min-[821px]:pt-4"
    >
      <div
        class="my-shares-heading mb-3 flex flex-wrap items-baseline gap-x-3.5 gap-y-1"
      >
        <h1
          ref="resultsHeading"
          class="text-[17px] font-semibold min-[821px]:text-xl"
          tabindex="-1"
          :aria-describedby="totalPages > 1 ? pageDescriptionId : undefined"
        >
          {{ t('lens.qa.mineTitle') }}
          <span v-if="shares.length" class="my-shares-count">{{
            shares.length
          }}</span>
        </h1>
        <p class="text-[13px]">
          {{ t('lens.qa.mineSubtitle') }}
        </p>
        <span v-if="totalPages > 1" :id="pageDescriptionId" class="sr-only">
          {{
            t('common.pagination.page', { current: page, total: totalPages })
          }}
        </span>
      </div>

      <div
        v-if="loadError"
        class="my-shares-state my-shares-state-card my-shares-load-error"
        :aria-busy="loading || undefined"
      >
        <div class="my-shares-error-message" role="alert">
          <span
            class="my-shares-state-icon my-shares-load-error-icon"
            aria-hidden="true"
          >
            <AlertTriangle :size="22" />
          </span>
          <h2>{{ t('common.loadFailed') }}</h2>
          <p>{{ t('lens.qa.mineLoadFailed') }}</p>
          <span v-if="errorStatus" class="my-shares-error-code"
            >HTTP {{ errorStatus }}</span
          >
        </div>
        <div class="my-shares-state-actions">
          <button
            type="button"
            class="my-shares-state-action my-shares-empty-action my-shares-retry"
            :aria-disabled="loading || undefined"
            @click="load({ retry: true, trigger: $event.currentTarget })"
          >
            <RefreshCw :size="14" aria-hidden="true" />
            {{ t('common.tryAgain') }}
          </button>
          <button
            type="button"
            class="my-shares-state-action my-shares-error-back"
            @click="goToChat"
          >
            {{ t('common.back') }}
          </button>
        </div>
      </div>

      <div
        v-else-if="loading && !shares.length"
        class="my-shares-state-card"
        role="status"
      >
        <span class="sr-only">{{ t('common.loading') }}</span>
        <div
          v-for="row in 7"
          :key="row"
          class="lens-list-skeleton-row"
          aria-hidden="true"
        >
          <span class="my-shares-skeleton my-shares-skeleton-icon"></span>
          <div>
            <span class="my-shares-skeleton my-shares-skeleton-title"></span>
            <span class="my-shares-skeleton my-shares-skeleton-meta"></span>
          </div>
          <span class="my-shares-skeleton"></span>
          <span class="my-shares-skeleton"></span>
        </div>
      </div>

      <div
        v-else-if="!shares.length"
        class="my-shares-state my-shares-state-card"
      >
        <span class="my-shares-state-icon">
          <Share2 :size="22" aria-hidden="true" />
        </span>
        <h2>{{ t('lens.qa.mineEmptyTitle') }}</h2>
        <p>{{ t('lens.qa.mineEmptyDescription') }}</p>
        <div class="my-shares-state-actions">
          <button
            type="button"
            class="my-shares-state-action my-shares-empty-action"
            @click="goToChat"
          >
            {{ t('lens.qa.goToChat') }}
          </button>
        </div>
      </div>

      <template v-else>
        <div class="my-shares-list my-shares-state-card">
          <div
            class="my-shares-toolbar flex flex-wrap items-center gap-2 border-b"
          >
            <div
              class="my-shares-tabs flex min-w-0"
              role="group"
              :aria-label="t('lens.qa.status')"
            >
              <button
                v-for="tab in filterTabs"
                :key="tab.key"
                type="button"
                :aria-pressed="filterTab === tab.key"
                @focus="revealStatusTab"
                @click="filterTab = tab.key"
              >
                {{ t(tab.label) }}
                <span
                  class="my-shares-tab-count"
                  :class="{
                    'sr-only':
                      tab.key === 'hidden' || tab.key === 'assistant_deleted'
                  }"
                  >{{ tab.count }}</span
                >
              </button>
            </div>
            <div class="my-shares-search">
              <Search :size="14" aria-hidden="true" />
              <input
                ref="searchInput"
                v-model="searchQuery"
                type="search"
                :placeholder="t('lens.qa.searchShares')"
                :aria-label="t('lens.qa.searchShares')"
              />
              <button
                v-if="searchQuery"
                type="button"
                class="my-shares-search-clear"
                :aria-label="t('lens.qa.clearSearch')"
                @click="clearSearch"
              >
                <X :size="14" aria-hidden="true" />
              </button>
            </div>
            <BaseSelect
              v-model="accessFilter"
              :aria-label="t('lens.qa.accessMode')"
              :full-width="false"
              :menu-min-width="240"
              filter-menu
              class="my-shares-filter shrink-0"
              :class="{ 'my-shares-filter-active': accessFilter }"
            >
              <template #selected="{ option }">
                <span class="my-shares-filter-label">
                  <Plus v-if="!accessFilter" :size="12" aria-hidden="true" />
                  {{ t('lens.qa.accessMode')
                  }}<template v-if="accessFilter"
                    >：{{ option?.label }}</template
                  >
                </span>
              </template>
              <option value="">{{ t('lens.qa.allAccessModes') }}</option>
              <option value="public">
                {{ t('lens.qa.accessPublic') }}
              </option>
              <option value="login">{{ t('lens.qa.accessLogin') }}</option>
            </BaseSelect>
            <BaseSelect
              v-model="listedFilter"
              :aria-label="t('lens.qa.listedState')"
              :full-width="false"
              :menu-min-width="240"
              filter-menu
              class="my-shares-filter shrink-0"
              :class="{ 'my-shares-filter-active': listedFilter }"
            >
              <template #selected="{ option }">
                <span class="my-shares-filter-label">
                  <Plus v-if="!listedFilter" :size="12" aria-hidden="true" />
                  {{ t('lens.qa.listedState')
                  }}<template v-if="listedFilter"
                    >：{{ option?.label }}</template
                  >
                </span>
              </template>
              <option value="">{{ t('lens.qa.allListed') }}</option>
              <option value="listed">{{ t('lens.qa.statusListed') }}</option>
              <option value="unlisted">
                {{ t('lens.qa.statusLinkOnly') }}
              </option>
            </BaseSelect>
            <button
              v-if="
                searchQuery.trim() ||
                filterTab !== 'all' ||
                accessFilter ||
                listedFilter
              "
              type="button"
              class="my-shares-clear-all"
              :aria-label="t('lens.history.clearFilters')"
              @click="clearFilters"
            >
              {{ t('lens.history.clearAll') }}
            </button>
          </div>

          <SelectedRowsBar
            v-if="selected.length"
            :count="selected.length"
            :disabled="bulkLoading"
            @clear="clearSelection"
            @action="bulkConfirm = true"
          >
            <Ban :size="13" aria-hidden="true" />
            {{ t('lens.qa.unshare') }}
          </SelectedRowsBar>

          <div
            v-if="filteredShares.length"
            class="my-shares-table-wrap hidden min-[821px]:block"
          >
            <table class="my-shares-table w-full table-fixed text-left text-sm">
              <colgroup>
                <col class="my-shares-col-check" />
                <col />
                <col class="my-shares-col-access" />
                <col class="my-shares-col-listing" />
                <col class="my-shares-col-status" />
                <col class="my-shares-col-views" />
                <col class="my-shares-col-date" />
                <col class="my-shares-col-actions" />
              </colgroup>
              <thead class="border-b border-line text-[13px] text-ink-500">
                <tr>
                  <th>
                    <label class="my-shares-table-select">
                      <input
                        type="checkbox"
                        :aria-label="t('lens.qa.selectPage')"
                        :checked="allPageSelected"
                        :indeterminate="somePageSelected && !allPageSelected"
                        :disabled="!selectableShares.length || bulkLoading"
                        @change="togglePage"
                      />
                      <Minus
                        v-if="somePageSelected && !allPageSelected"
                        :size="11"
                        aria-hidden="true"
                      />
                      <Check v-else :size="11" aria-hidden="true" />
                    </label>
                  </th>
                  <th>
                    {{ t('lens.qa.shareTitleLabel') }}
                  </th>
                  <th>
                    {{ t('lens.qa.accessMode') }}
                  </th>
                  <th>
                    {{ t('lens.qa.listedColumn') }}
                  </th>
                  <th>
                    {{ t('lens.qa.status') }}
                  </th>
                  <th>
                    {{ t('lens.qa.views') }}
                  </th>
                  <th>
                    {{ t('lens.qa.createdColumn') }}
                  </th>
                  <th>
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line">
                <tr
                  v-for="row in visibleShares"
                  :key="row.uuid"
                  class="h-[52px] cursor-pointer transition-colors hover:bg-surface-sunken"
                  :class="{
                    'my-shares-row-selected': selected.includes(row.uuid)
                  }"
                  @click="openDetail(row)"
                >
                  <td>
                    <label class="my-shares-table-select" @click.stop>
                      <input
                        v-model="selected"
                        type="checkbox"
                        :value="row.uuid"
                        :aria-label="
                          t('lens.qa.selectShare', { name: row.title })
                        "
                        :disabled="row.status !== 'published' || bulkLoading"
                      />
                      <Check :size="11" aria-hidden="true" />
                    </label>
                  </td>
                  <td>
                    <div class="flex min-w-0 items-center gap-3">
                      <span class="my-shares-table-icon"
                        ><Share2 :size="17" aria-hidden="true"
                      /></span>
                      <span class="min-w-0">
                        <button
                          type="button"
                          class="my-shares-table-title"
                          :title="row.title"
                          @click.stop="openDetail(row)"
                        >
                          {{ row.title }}
                        </button>
                        <span
                          class="my-shares-table-by block truncate"
                          :title="row.assistant_name"
                          >{{ row.assistant_name }}</span
                        >
                      </span>
                    </div>
                  </td>
                  <td>
                    <span
                      v-if="accessMode(row)"
                      class="my-shares-pill"
                      :class="{
                        'my-shares-pill-positive': accessMode(row) === 'public'
                      }"
                    >
                      {{ accessModeLabel(row) }}
                    </span>
                    <span v-else>—</span>
                  </td>
                  <td>
                    <span
                      class="my-shares-pill"
                      :class="{ 'my-shares-pill-positive': row.is_listed }"
                      >{{
                        row.is_listed
                          ? t('lens.qa.statusListed')
                          : t('lens.qa.statusLinkOnly')
                      }}</span
                    >
                  </td>
                  <td>
                    <span class="my-shares-status">
                      <span
                        class="my-shares-status-dot"
                        :class="statusDotClass(row)"
                        aria-hidden="true"
                      />
                      {{ listStatusLabel(row) }}
                    </span>
                  </td>
                  <td class="tabular-nums">
                    <span class="my-shares-table-views">{{
                      row.view_count
                    }}</span>
                  </td>
                  <td>
                    <time
                      v-if="row.published_at"
                      :datetime="row.published_at"
                      :title="formatDate(row.published_at, 'yyyy-MM-dd HH:mm')"
                      >{{ formatShareDate(row.published_at) }}</time
                    >
                    <span v-else>—</span>
                  </td>
                  <td class="text-right" @click.stop>
                    <RowActionMenu
                      :label="`${t('common.actions')} · ${row.title}`"
                      :actions="rowActions(row)"
                      icon-anchor
                      @select="
                        (action, trigger) =>
                          handleRowAction(action, row, trigger)
                      "
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-if="filteredShares.length" class="min-[821px]:hidden">
            <article
              v-for="row in visibleShares"
              :key="row.uuid"
              class="my-shares-card"
              :class="{ 'my-shares-row-selected': selected.includes(row.uuid) }"
            >
              <label class="my-shares-card-select">
                <input
                  v-model="selected"
                  type="checkbox"
                  :value="row.uuid"
                  :aria-label="t('lens.qa.selectShare', { name: row.title })"
                  :disabled="row.status !== 'published' || bulkLoading"
                />
                <Check :size="11" aria-hidden="true" />
              </label>
              <button
                type="button"
                class="my-shares-card-title flex min-w-0 items-center gap-2.5 pb-1.5 pt-[3px] text-left"
                @click="openDetail(row)"
              >
                <span
                  class="my-shares-card-icon flex h-[30px] w-[30px] shrink-0 items-center justify-center"
                  ><Share2 :size="15" aria-hidden="true"
                /></span>
                <span class="min-w-0">
                  <span
                    class="block truncate text-[13px] font-semibold leading-[1.3]"
                    >{{ row.title }}</span
                  >
                  <span
                    class="my-shares-card-by mt-0.5 block truncate font-mono text-[10.5px] leading-[1.2]"
                    >{{ row.assistant_name }}</span
                  >
                </span>
              </button>
              <dl class="my-shares-card-meta">
                <div>
                  <dt>{{ t('lens.qa.listedColumn') }}</dt>
                  <dd>
                    <span
                      class="my-shares-pill"
                      :class="{ 'my-shares-pill-positive': row.is_listed }"
                    >
                      {{
                        row.is_listed
                          ? t('lens.qa.statusListed')
                          : t('lens.qa.statusLinkOnly')
                      }}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>{{ t('lens.qa.status') }}</dt>
                  <dd class="my-shares-status">
                    <span
                      class="my-shares-status-dot"
                      :class="statusDotClass(row)"
                      aria-hidden="true"
                    />
                    {{ listStatusLabel(row) }}
                  </dd>
                </div>
                <div>
                  <dt>{{ t('lens.qa.createdColumn') }}</dt>
                  <dd class="my-shares-card-date">
                    <time
                      v-if="row.published_at"
                      :datetime="row.published_at"
                      :title="formatDate(row.published_at, 'yyyy-MM-dd HH:mm')"
                      >{{ formatShareDate(row.published_at) }}</time
                    >
                    <span v-else>—</span>
                  </dd>
                </div>
              </dl>
              <div class="my-shares-mobile-footer">
                <RowActionMenu
                  class="my-shares-mobile-actions"
                  :label="`${t('common.actions')} · ${row.title}`"
                  :actions="rowActions(row)"
                  mobile-sheet
                  @select="
                    (action, trigger) => handleRowAction(action, row, trigger)
                  "
                />
              </div>
            </article>
          </div>

          <div v-if="!filteredShares.length" class="my-shares-state">
            <span class="my-shares-state-icon">
              <Search :size="22" aria-hidden="true" />
            </span>
            <h2>{{ t('lens.qa.filterEmpty') }}</h2>
            <p>{{ t('lens.history.emptyFilterHint') }}</p>
            <div class="my-shares-state-actions">
              <button
                type="button"
                class="my-shares-state-action my-shares-clear-filters"
                @click="clearFilters"
              >
                {{ t('lens.history.clearFilters') }}
              </button>
            </div>
          </div>
          <PaginationBar
            v-if="filteredShares.length"
            prototype
            numbered
            class="admin-pagination-touch-layout my-shares-pagination"
            :current-page="page"
            :page-size="pageSize"
            :total="filteredShares.length"
            :page-size-options="[10, 20, 50, 100]"
            @update:page-size="setPageSize"
            @update:current-page="changePage"
          />
        </div>
      </template>
    </div>

    <BaseDrawer
      :show="drawerOpen"
      :title="t('lens.qa.detailTitle')"
      :subtitle="current?.title || ''"
      width="2xl"
      panel-class="my-shares-drawer"
      @close="closeDrawer"
    >
      <div v-if="current" class="space-y-6 pt-2">
        <section>
          <label
            class="mb-2 block text-xs font-semibold uppercase tracking-wider text-ink-600"
          >
            {{ t('lens.qa.shareTitleLabel') }}
          </label>
          <div class="flex items-center gap-2">
            <input
              v-model="editTitle"
              type="text"
              :aria-label="t('lens.qa.shareTitleLabel')"
              class="my-shares-detail-control min-w-0 flex-1 rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink-800 focus:border-primary-500 focus:outline-none"
            />
            <BaseButton
              class="my-shares-detail-control shrink-0"
              variant="primary"
              size="sm"
              :disabled="!titleDirty"
              :loading="savingTitle"
              @click="saveTitle"
            >
              {{ t('lens.qa.save') }}
            </BaseButton>
          </div>
        </section>

        <section class="space-y-1.5">
          <div class="flex flex-wrap items-center gap-2 text-xs text-ink-400">
            <span
              class="inline-flex rounded-full px-2 py-0.5 font-medium"
              :class="badgeClass(current)"
            >
              {{ statusLabel(current) }}
            </span>
            <span>
              {{ formatDate(current.published_at, 'yyyy-MM-dd HH:mm') }}
            </span>
            <span aria-hidden="true">·</span>
            <span>
              {{ t('lens.qa.viewCount', { count: current.view_count }) }}
            </span>
          </div>
          <p class="text-xs text-ink-500">{{ statusHint(current) }}</p>
        </section>

        <section>
          <label
            class="mb-2 block text-xs font-semibold uppercase tracking-wider text-ink-600"
          >
            {{ t('lens.qa.linkLabel') }}
          </label>
          <div class="flex items-center gap-2">
            <a
              v-if="isShareAvailable(current) && current.token"
              :href="qaShareUrl(current.token)"
              target="_blank"
              rel="noopener"
              class="my-shares-detail-link min-w-0 flex-1 truncate font-mono text-xs text-ink-500 no-underline transition-colors hover:text-primary-600 hover:underline"
              :title="qaShareUrl(current.token)"
            >
              {{ qaShareUrl(current.token) }}
            </a>
            <span
              v-else
              class="min-w-0 flex-1 truncate font-mono text-xs text-ink-500"
              :title="qaShareUrl(current.token)"
            >
              {{ qaShareUrl(current.token) }}
            </span>
            <button
              type="button"
              class="my-shares-detail-control my-shares-detail-copy inline-grid shrink-0 place-items-center rounded-md p-1.5 text-ink-400 transition-colors enabled:hover:bg-surface-sunken enabled:hover:text-primary-600 disabled:cursor-not-allowed disabled:opacity-50"
              :aria-label="t('lens.share.copyLink')"
              :title="t('lens.share.copyLink')"
              :disabled="!isShareAvailable(current) || !current.token"
              @click="copyLink(current)"
            >
              <Copy :size="15" :stroke-width="2" aria-hidden="true" />
            </button>
          </div>
        </section>

        <section>
          <h3 class="mb-2 text-sm font-semibold text-ink-900">
            {{ t('lens.qa.answer') }}
          </h3>
          <MarkdownRenderer :content="current.answer || ''" />
        </section>
      </div>

      <template #footer>
        <div class="flex items-center justify-between gap-2">
          <BaseButton
            class="my-shares-detail-control"
            variant="danger"
            size="sm"
            @click="requestRemove(current)"
          >
            {{ t('lens.qa.unshare') }}
          </BaseButton>
          <BaseButton
            class="my-shares-detail-control"
            variant="secondary"
            size="sm"
            @click="closeDrawer"
          >
            {{ t('lens.qa.done') }}
          </BaseButton>
        </div>
      </template>
    </BaseDrawer>

    <BaseModal
      :show="Boolean(deleteTarget) || bulkConfirm"
      :title="t(bulkConfirm ? 'lens.qa.unshare' : 'lens.qa.unshareTitle')"
      :icon="Ban"
      :description-id="unshareDescriptionId"
      :close-on-backdrop="!deleting && !bulkLoading"
      confirmation
      @close="closeUnshareConfirm"
    >
      <p :id="unshareDescriptionId" class="confirmation-description">
        {{
          bulkConfirm
            ? t('lens.qa.bulkUnshareConfirm', { count: selected.length })
            : t('lens.qa.unshareConfirm')
        }}
      </p>
      <template #footer>
        <BaseButton
          variant="outline"
          :disabled="deleting || bulkLoading"
          @click="closeUnshareConfirm"
        >
          {{ t('common.cancel') }}
        </BaseButton>
        <BaseButton
          variant="danger"
          :loading="deleting || bulkLoading"
          @click="bulkConfirm ? runBulkAction() : confirmRemove()"
        >
          {{ t('lens.qa.unshare') }}
        </BaseButton>
      </template>
    </BaseModal>
  </div>
</template>

<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  useId,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'
import {
  AlertTriangle,
  Ban,
  Check,
  Copy,
  ExternalLink,
  Minus,
  Plus,
  RefreshCw,
  Search,
  Share2,
  X
} from '@lucide/vue'

import SelectedRowsBar from '@/components/lens/SelectedRowsBar.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import { listMyShares, updateMyShare, deleteShare } from '@/api/lens'
import { copyToClipboard } from '@/utils/clipboard'
import { formatDate } from '@/utils/formatting'
import { qaShareUrl } from '@/utils/lens'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import { applyShareReviewBatch } from '@/admin/pages/lens/shareReviewBatch'

const { t } = useI18n()
const { showSuccess, showError } = useToast()
const userStore = useUserStore()
const emit = defineEmits(['go-to-chat', 'share-updated', 'share-removed'])
const unshareDescriptionId = useId()

const shares = ref([])
const loading = ref(true)
const drawerOpen = ref(false)
const current = ref(null)
const editTitle = ref('')
const deleteTarget = ref(null)
const deleting = ref(false)
const savingTitle = ref(false)
const loadError = ref(false)
const errorStatus = ref(null)
const filterTab = ref('all')
const resultsScroll = ref(null)
const resultsHeading = ref(null)
const pageDescriptionId = useId()
const searchInput = ref(null)
const searchQuery = ref('')
const accessFilter = ref('')
const listedFilter = ref('')
const page = ref(1)
const pageSize = ref(20)
const selected = ref([])
const bulkLoading = ref(false)
const bulkConfirm = ref(false)
let pageActive = true
let bulkGeneration = 0
let loadGeneration = 0

const filterTabs = computed(() => [
  { key: 'all', label: 'lens.qa.tabAll', count: shares.value.length },
  {
    key: 'published',
    label: 'lens.qa.minePublished',
    count: shares.value.filter((row) => isShareAvailable(row)).length
  },
  {
    key: 'hidden',
    label: 'lens.qa.statusHidden',
    count: shares.value.filter((row) => row.status === 'hidden').length
  },
  {
    key: 'assistant_deleted',
    label: 'lens.qa.statusAssistantDeleted',
    count: shares.value.filter((row) => isAssistantDeleted(row)).length
  }
])
const filteredShares = computed(() => {
  const term = searchQuery.value.trim().toLocaleLowerCase()
  return shares.value.filter((row) => {
    if (
      filterTab.value !== 'all' &&
      (filterTab.value === 'assistant_deleted'
        ? !isAssistantDeleted(row)
        : filterTab.value === 'published'
          ? !isShareAvailable(row)
          : row.status !== filterTab.value)
    )
      return false
    if (accessFilter.value && accessMode(row) !== accessFilter.value)
      return false
    if (listedFilter.value === 'listed' && !row.is_listed) return false
    if (listedFilter.value === 'unlisted' && row.is_listed) return false
    return (
      !term ||
      [row.title, row.assistant_name].some((value) =>
        (value || '').toLocaleLowerCase().includes(term)
      )
    )
  })
})
const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredShares.value.length / pageSize.value))
)
const visibleShares = computed(() => {
  const start = (page.value - 1) * pageSize.value
  return filteredShares.value.slice(start, start + pageSize.value)
})
const selectedRows = computed(() =>
  shares.value.filter((row) => selected.value.includes(row.uuid))
)
const selectableShares = computed(() =>
  visibleShares.value.filter((row) => row.status === 'published')
)
const allPageSelected = computed(
  () =>
    selectableShares.value.length > 0 &&
    selectableShares.value.every((row) => selected.value.includes(row.uuid))
)
const somePageSelected = computed(() =>
  selectableShares.value.some((row) => selected.value.includes(row.uuid))
)

watch(
  [filterTab, searchQuery, accessFilter, listedFilter],
  () => {
    page.value = 1
    selected.value = []
    bulkGeneration++
  },
  { flush: 'sync' }
)
watch(
  [page, pageSize],
  () => {
    selected.value = []
    bulkGeneration++
  },
  { flush: 'sync' }
)
watch(totalPages, (value) => {
  if (page.value > value) page.value = value
})

const titleDirty = computed(
  () =>
    !!current.value && editTitle.value.trim() !== (current.value.title || '')
)

function openDetail(row) {
  current.value = row
  editTitle.value = row.title || ''
  drawerOpen.value = true
}

function closeDrawer() {
  drawerOpen.value = false
}

function goToChat() {
  emit('go-to-chat')
}

function revealStatusTab(event) {
  event.currentTarget.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

function clearSearch() {
  searchQuery.value = ''
  searchInput.value?.focus()
}

function clearFilters() {
  filterTab.value = 'all'
  accessFilter.value = ''
  listedFilter.value = ''
  clearSearch()
}

function accessMode(row) {
  return ['public', 'login'].includes(row.access_policy)
    ? row.access_policy
    : ''
}

function isAssistantDeleted(row) {
  return (
    row?.status === 'published' &&
    row.availability_status === 'assistant_deleted'
  )
}

function isShareAvailable(row) {
  return row?.status === 'published' && !isAssistantDeleted(row)
}

function listStatusLabel(row) {
  if (row.status === 'hidden') return t('lens.qa.statusHidden')
  if (isAssistantDeleted(row)) return t('lens.qa.statusAssistantDeleted')
  return t('lens.qa.minePublished')
}

function statusDotClass(row) {
  if (isAssistantDeleted(row)) return 'my-shares-status-dot-missing'
  if (isShareAvailable(row)) return 'my-shares-status-dot-live'
}

function accessModeLabel(row) {
  if (!accessMode(row)) return ''
  return t(
    accessMode(row) === 'public'
      ? 'lens.qa.accessPublic'
      : 'lens.qa.accessLogin'
  )
}

async function showPageStart() {
  await nextTick()
  if (resultsScroll.value) resultsScroll.value.scrollTop = 0
  resultsHeading.value?.focus({ preventScroll: true })
}

function changePage(value) {
  if (value < 1 || value > totalPages.value || value === page.value) return
  page.value = value
  return showPageStart()
}

function setPageSize(value) {
  pageSize.value = value
  page.value = 1
  return showPageStart()
}

function togglePage() {
  selected.value = allPageSelected.value
    ? []
    : selectableShares.value.map((row) => row.uuid)
}

function clearSelection() {
  selected.value = []
  resultsHeading.value?.focus({ preventScroll: true })
}

function closeUnshareConfirm() {
  if (deleting.value || bulkLoading.value) return
  bulkConfirm.value = false
  deleteTarget.value = null
}

function bulkIdentity() {
  return JSON.stringify([
    userStore.userInfo?.id,
    userStore.userInfo?.tenant?.uuid,
    userStore.delegation || null
  ])
}

async function runBulkAction() {
  if (bulkLoading.value || !selectedRows.value.length) {
    return
  }
  const targets = selectedRows.value.filter((row) => row.status === 'published')
  if (!targets.length) return
  const generation = ++bulkGeneration
  const identity = bulkIdentity()
  bulkLoading.value = true
  const result = await applyShareReviewBatch(
    targets,
    undefined,
    deleteShare,
    () =>
      pageActive && generation === bulkGeneration && identity === bulkIdentity()
  )
  const succeeded = targets.filter((row) => result.succeeded.includes(row.uuid))
  const failed = result.failed.map(({ row }) => row)
  if (!pageActive || identity !== bulkIdentity()) {
    bulkLoading.value = false
    return
  }
  shares.value = shares.value.filter(
    (row) => !succeeded.some((item) => item.uuid === row.uuid)
  )
  page.value = Math.min(page.value, totalPages.value)
  selected.value = result.interrupted ? [] : failed.map((row) => row.uuid)
  bulkLoading.value = false
  bulkConfirm.value = false
  for (const row of succeeded) emit('share-removed', row)
  if (result.interrupted) {
    showError(t('lens.qa.batchInterrupted', { count: succeeded.length }))
  } else if (failed.length) {
    showError(
      t('lens.qa.batchPartialFailure', {
        succeeded: succeeded.length,
        failed: failed.map((row) => row.title).join(', ')
      })
    )
  } else if (succeeded.length) {
    showSuccess(t('lens.qa.batchDone', { count: succeeded.length }))
  }
}

function formatShareDate(value) {
  if (!value) return '—'
  const elapsed = Date.now() - new Date(value).getTime()
  if (!Number.isFinite(elapsed) || elapsed < 0 || elapsed >= 7 * 86400000) {
    return formatDate(value, 'yyyy-MM-dd')
  }
  if (elapsed < 60000) return t('time.justNow')
  if (elapsed < 3600000) {
    return t('time.minutesAgo', { count: Math.floor(elapsed / 60000) })
  }
  if (elapsed < 86400000) {
    return t('time.hoursAgo', { count: Math.floor(elapsed / 3600000) })
  }
  return t('time.daysAgo', { count: Math.floor(elapsed / 86400000) })
}

function rowActions(row) {
  const unavailable = !isShareAvailable(row) || !row.token
  return [
    {
      key: 'copy',
      label: t('lens.share.copyLink'),
      icon: Copy,
      disabled: unavailable
    },
    {
      key: 'preview',
      label: t('lens.qa.previewLabel'),
      icon: ExternalLink,
      disabled: unavailable
    },
    {
      key: 'unshare',
      label: t('lens.qa.unshare'),
      icon: Ban,
      variant: 'danger',
      divider: true,
      disabled: row.status !== 'published'
    }
  ]
}

function handleRowAction(action, row, trigger) {
  if (row.status !== 'published') return
  if (action !== 'unshare' && !isShareAvailable(row)) return
  if (action === 'copy') copyLink(row)
  if (action === 'preview' && row.token) {
    window.open(qaShareUrl(row.token), '_blank', 'noopener,noreferrer')
  }
  if (action === 'unshare') {
    trigger?.focus({ preventScroll: true })
    requestRemove(row)
  }
}

async function load({ retry = false, trigger } = {}) {
  if (retry && loading.value) return

  const request = ++loadGeneration
  loading.value = true
  if (!retry) {
    loadError.value = false
    errorStatus.value = null
  }
  let restoreFocus = false
  try {
    const result = await listMyShares()
    if (request !== loadGeneration) return
    restoreFocus = !!trigger && document.activeElement === trigger
    shares.value = result
    loadError.value = false
    errorStatus.value = null
  } catch (cause) {
    if (request === loadGeneration) {
      loadError.value = true
      const status = cause?.response?.status
      errorStatus.value =
        Number.isInteger(status) && status >= 100 && status <= 599
          ? status
          : null
    }
  } finally {
    if (request === loadGeneration) loading.value = false
  }
  if (restoreFocus) await showPageStart()
}

function statusLabel(row) {
  if (row.status === 'hidden') {
    return t('lens.qa.statusHidden')
  }
  if (isAssistantDeleted(row)) {
    return t('lens.qa.statusAssistantDeleted')
  }
  return row.is_listed ? t('lens.qa.statusListed') : t('lens.qa.statusLinkOnly')
}

function statusHint(row) {
  if (row.status === 'hidden') {
    return t('lens.qa.statusHiddenHint')
  }
  if (isAssistantDeleted(row)) {
    return t('lens.qa.statusAssistantDeletedHint')
  }
  return row.is_listed
    ? t('lens.qa.statusListedHint')
    : t('lens.qa.statusLinkOnlyHint')
}

function badgeClass(row) {
  if (row.status === 'hidden' || isAssistantDeleted(row)) {
    return 'bg-ink-100 text-ink-500'
  }
  return row.is_listed
    ? 'bg-success/10 text-success'
    : 'bg-primary-50 text-primary-600'
}

async function saveTitle() {
  if (!current.value || !titleDirty.value) {
    return
  }
  savingTitle.value = true
  try {
    const updated = await updateMyShare(current.value.uuid, {
      title: editTitle.value.trim()
    })
    current.value.title = updated.title
    editTitle.value = updated.title || ''
    emit('share-updated', { ...current.value, ...updated })
    showSuccess(t('lens.qa.actionDone'))
  } catch {
    showError(t('lens.qa.shareFailed'))
  } finally {
    savingTitle.value = false
  }
}

async function copyLink(row) {
  const share = row || current.value
  if (!isShareAvailable(share) || !share.token) {
    return
  }
  if (await copyToClipboard(qaShareUrl(share.token))) {
    showSuccess(t('lens.qa.copied'))
  } else {
    showError(t('lens.qa.copyFailed'))
  }
}

function requestRemove(row) {
  if (!row) return
  deleteTarget.value = row
}

async function confirmRemove() {
  const row = deleteTarget.value
  if (!row || deleting.value) return
  deleting.value = true
  try {
    await deleteShare(row.uuid)
    shares.value = shares.value.filter((item) => item.uuid !== row.uuid)
    selected.value = selected.value.filter((id) => id !== row.uuid)
    emit('share-removed', row)
    showSuccess(t('lens.qa.unshared'))
    deleteTarget.value = null
    closeDrawer()
    // Let the confirmation and drawer finish their focus restoration first.
    await nextTick()
    await nextTick()
    resultsHeading.value?.focus()
  } catch {
    showError(t('lens.qa.shareFailed'))
  } finally {
    deleting.value = false
  }
}

onMounted(load)
onBeforeUnmount(() => {
  pageActive = false
  bulkGeneration++
  loadGeneration++
})
</script>

<style scoped>
.my-shares-scroll {
  --share-state-icon: #8d9099;
  --share-state-primary: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  --share-state-shadow:
    0 1px 2px rgb(23 24 28 / 3%), 0 4px 16px rgb(23 24 28 / 4%);
  --share-card-surface: #fff;
  --share-card-title: #17181c;
  --share-card-text: #43454c;
  --share-card-muted: #6b6e77;
  --share-card-chip: #ececf0;
  --share-card-divider: #e8e8ec;
  --share-skeleton-divider: #f1f1f4;
  --share-card-border: #dcdce1;
  --share-card-hover: #f1f1f4;
  --share-card-accent: #6384f4;
  --share-card-accent-ink: #4a68d8;
  --share-card-selected: #eff3ff;
  --share-card-check: #fff;
  --share-card-success: #1fa56f;
  --share-card-listed: #146b48;
  --share-card-listed-bg: #e6f7ef;
  --share-card-missing: #d4503f;
  --share-canvas: #f3f3f5;
  --share-active: var(--share-card-surface);
  --share-placeholder: #71747e;
  background: var(--share-canvas);
  font-family:
    Inter,
    'SF Pro Text',
    -apple-system,
    BlinkMacSystemFont,
    'PingFang SC',
    'HarmonyOS Sans SC',
    'Microsoft YaHei UI',
    'Microsoft YaHei',
    'Noto Sans SC',
    system-ui,
    sans-serif;
}
:global(:root[data-theme='dark'] .my-shares-scroll) {
  --share-state-icon: #7c7f89;
  --share-state-shadow: 0 1px 2px rgb(0 0 0 / 30%), 0 4px 16px rgb(0 0 0 / 18%);
  --share-card-surface: #222328;
  --share-card-title: #ececef;
  --share-card-text: #c6c8cf;
  --share-card-muted: #9c9fa9;
  --share-card-chip: #2c2e35;
  --share-card-divider: #2e3036;
  --share-skeleton-divider: #292b31;
  --share-card-border: #3a3c44;
  --share-card-hover: #26272c;
  --share-card-accent: #849df7;
  --share-card-accent-ink: #aebdfb;
  --share-card-selected: rgb(132 157 247 / 15%);
  --share-card-check: #0f1530;
  --share-card-success: #49d39a;
  --share-card-listed: var(--share-card-success);
  --share-card-listed-bg: rgb(73 211 154 / 14%);
  --share-card-missing: #f2806f;
  --share-canvas: #1b1c20;
  --share-active: #2a2b31;
  --share-placeholder: #9c9fa9;
}
.my-shares-scroll::-webkit-scrollbar {
  width: 8px;
}
.my-shares-scroll::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: var(--share-card-border);
}
.my-shares-heading h1 {
  color: var(--share-card-title);
  line-height: 1.3;
}
.my-shares-heading p {
  color: var(--share-card-muted);
  letter-spacing: 0.07px;
}
.my-shares-pagination {
  border-color: var(--share-card-divider);
  color: var(--share-card-muted);
}
.my-shares-pagination > span :deep(strong) {
  color: var(--share-card-title);
}
.my-shares-count {
  padding: 4px 7px;
  border-radius: 5px;
  background: var(--share-card-chip);
  color: var(--share-card-muted);
  font:
    500 10.5px/1 ui-monospace,
    monospace;
}
.my-shares-state-card {
  border: 1px solid var(--share-card-divider);
  border-radius: 8px;
  background: var(--share-card-surface);
  color: var(--share-card-title);
}
.my-shares-list {
  container: my-shares-list / inline-size;
}
.my-shares-toolbar {
  padding: 12px 16px;
  border-color: var(--share-card-divider);
}
.my-shares-tabs {
  max-width: 100%;
  gap: 2px;
  padding: 3px;
  overflow-x: auto;
  border-radius: 8px;
  background: var(--share-card-chip);
  scrollbar-width: none;
}
.my-shares-tabs button {
  display: inline-flex;
  height: 28px;
  flex: none;
  align-items: center;
  gap: 5px;
  padding: 0 12px;
  border-radius: 6px;
  color: var(--share-card-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
.my-shares-tabs button[aria-pressed='true'] {
  background: var(--share-active);
  color: var(--share-card-title);
  font-weight: 600;
}
.my-shares-tab-count {
  font:
    500 10px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.my-shares-tabs button[aria-pressed='true'] .my-shares-tab-count {
  color: var(--share-card-accent-ink);
}
.my-shares-search {
  display: flex;
  min-width: 0;
  max-width: 280px;
  height: var(--sl-dropdown-height);
  flex: 1 1 200px;
  align-items: center;
  gap: 7px;
  padding: 0 14px;
  border: 1px solid var(--share-card-border);
  border-radius: 8px;
  background: var(--share-canvas);
  color: var(--share-card-title);
}
.my-shares-search:focus-within {
  border-color: var(--share-card-accent);
  background: var(--share-card-surface);
}
.my-shares-search > svg {
  flex: none;
  opacity: 0.6;
}
.my-shares-search input {
  min-width: 0;
  width: 100%;
  align-self: stretch;
  background: transparent !important;
  font-size: 12.5px;
  outline: none;
}
.my-shares-search input::-webkit-search-cancel-button {
  appearance: none;
}
.my-shares-search input::placeholder {
  color: var(--share-placeholder);
}
.my-shares-table-wrap {
  container-type: inline-size;
}
.my-shares-table {
  --share-col-unit: 0.92cqw;
}
.my-shares-col-check {
  width: clamp(36px, 4.4 * var(--share-col-unit), 44px);
}
.my-shares-col-access {
  width: clamp(62px, 11.6 * var(--share-col-unit), 116px);
}
.my-shares-col-listing {
  width: clamp(50px, 10.6 * var(--share-col-unit), 106px);
}
.my-shares-col-status {
  width: clamp(64px, 13.6 * var(--share-col-unit), 136px);
}
.my-shares-col-views {
  width: clamp(38px, 8.6 * var(--share-col-unit), 86px);
}
.my-shares-col-date {
  width: clamp(70px, 11.6 * var(--share-col-unit), 116px);
}
.my-shares-col-actions {
  width: clamp(54px, 6.8 * var(--share-col-unit), 68px);
}
@container (min-width: 840px) {
  .my-shares-table {
    --share-col-unit: 10px;
  }
  .my-shares-table th,
  .my-shares-table td {
    --share-cell-pad: 8px;
    --share-check-pad: 16px;
  }
}
.my-shares-table th,
.my-shares-table td {
  padding-inline: var(--share-cell-pad, clamp(5px, 0.75cqw, 8px));
  overflow-wrap: anywhere;
}
.my-shares-table th:first-child,
.my-shares-table td:first-child {
  padding-left: var(--share-check-pad, clamp(10px, 1.5cqw, 16px));
}
.my-shares-table td:last-child {
  padding-right: clamp(5px, 1.55cqw, 13px);
}
.my-shares-table thead {
  border-color: var(--share-card-divider);
}
.my-shares-table th {
  height: 40px;
  color: var(--share-card-muted);
  font-size: 13px;
  font-weight: 500;
  line-height: 1.2;
}
.my-shares-table td {
  height: 56px;
  padding-top: 7px;
  padding-bottom: 8px;
  color: var(--share-card-muted);
  font-size: 13px;
  line-height: 1.4;
}
.my-shares-table-select {
  position: relative;
  display: grid;
  width: 18px;
  height: 18px;
  place-items: center;
  cursor: pointer;
}
.my-shares-table-select input[type='checkbox'],
.my-shares-card-select input[type='checkbox'] {
  width: 18px !important;
  height: 18px !important;
  border: 1.5px solid var(--share-card-border) !important;
  border-radius: 4px;
  background-color: var(--share-card-surface) !important;
  color: var(--share-card-accent);
}
.my-shares-table-select input:checked,
.my-shares-table-select input:indeterminate,
.my-shares-card-select input:checked {
  border-color: var(--share-card-accent) !important;
  background-color: var(--share-card-accent) !important;
}
.my-shares-table-select svg,
.my-shares-card-select svg {
  position: absolute;
  color: var(--share-card-check);
  visibility: hidden;
  pointer-events: none;
}
.my-shares-table-select input:checked + svg,
.my-shares-table-select input:indeterminate + svg,
.my-shares-card-select input:checked + svg {
  visibility: visible;
}
.my-shares-table-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex: none;
  place-items: center;
  border-radius: 8px;
  background: var(--share-card-chip);
}
.my-shares-table-title {
  display: -webkit-box;
  max-width: 100%;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  color: var(--share-card-title);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
  letter-spacing: 0.07px;
  text-align: left;
}
.my-shares-table-title:hover {
  color: var(--share-card-accent);
}
.my-shares-table-by {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.2;
}
.my-shares-table-by,
.my-shares-table-views {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}
.my-shares-pill {
  display: inline-flex;
  min-height: 20px;
  max-width: 100%;
  align-items: center;
  padding: 3px 7px;
  border-radius: 6px;
  background: var(--share-card-chip);
  color: var(--share-card-muted);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
}
.my-shares-pill-positive {
  background: var(--share-card-listed-bg);
  color: var(--share-card-listed);
}
.my-shares-status {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 6px;
  color: var(--share-card-text);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.my-shares-status-dot {
  flex: 0 0 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--share-card-muted);
}
.my-shares-status-dot-live {
  background: var(--share-card-success);
}
.my-shares-status-dot-missing {
  background: var(--share-card-missing);
}
@container (min-width: 691px) {
  .my-shares-pill {
    min-height: 22px;
    padding-inline: 10px;
    font-size: 12px;
  }
  .my-shares-status {
    font-size: 13.5px;
  }
}
@container (max-width: 690px) {
  .my-shares-table-icon {
    display: none;
  }
}
.my-shares-table :deep(.row-action-trigger) {
  border-radius: 8px;
  color: var(--share-card-muted);
}
.my-shares-table :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
  transform: rotate(90deg);
}
@media (min-width: 821px) and ((any-pointer: coarse) or (hover: none)) {
  .my-shares-col-check {
    width: 44px;
  }
  .my-shares-table td {
    padding-block: 5px 6px;
  }
  .my-shares-table-select {
    width: 44px;
    height: 44px;
    margin-inline: -10px -16px;
    padding-inline-end: 6px;
  }
  .my-shares-table :deep(.row-action-trigger) {
    --sl-dropdown-height: 44px;
    margin-inline-end: -5px;
  }
}
@media (hover: hover) and (pointer: fine) and (not (any-pointer: coarse)) {
  .my-shares-table :deep(.row-action-menu) {
    opacity: 0;
    transition: opacity 0.12s;
  }
  .my-shares-table tr:hover :deep(.row-action-menu),
  .my-shares-table tr:focus-within :deep(.row-action-menu),
  .my-shares-table :deep(.row-action-menu-open) {
    opacity: 1;
  }
}
.my-shares-row-selected {
  background: var(--sl-brand-soft);
  box-shadow: inset 2px 0 var(--sl-accent);
}
:global(.my-shares-drawer [data-drawer-header] > button:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .my-shares-detail-control,
  :global(.my-shares-drawer [data-drawer-header] > button) {
    min-height: 44px;
  }
  .my-shares-detail-copy,
  :global(.my-shares-drawer [data-drawer-header] > button) {
    min-width: 44px;
  }
  .my-shares-detail-link {
    line-height: 44px;
  }
}
.my-shares-filter {
  max-width: 100%;
}
.my-shares-filter :deep(button[role='combobox']) {
  width: max-content;
  max-width: 100%;
  gap: 6px;
  padding: 0 14px;
  border: 1px dashed var(--share-card-border);
  border-radius: 8px;
  background: transparent !important;
  color: var(--share-card-muted) !important;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.my-shares-filter :deep(button[role='combobox']:not(:focus-visible)) {
  box-shadow: none;
}
.my-shares-filter:not(.my-shares-filter-active)
  :deep(button[role='combobox']:hover) {
  background: var(--share-card-hover) !important;
}
.my-shares-filter-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.my-shares-filter-label svg,
.my-shares-filter :deep(button[role='combobox'] > svg) {
  opacity: 0.65;
}
.my-shares-filter :deep(button[role='combobox'] > svg) {
  position: static;
  width: 12px;
  height: 12px;
  color: inherit;
  transform: none;
}
.my-shares-filter :deep(button[aria-expanded='true'] > svg) {
  transform: rotate(180deg);
}
.my-shares-filter-active :deep(button[role='combobox']) {
  border-style: solid;
  border-color: var(--share-card-accent);
  background: var(--share-card-selected) !important;
  color: var(--share-card-accent-ink) !important;
  font-weight: 600;
}
.my-shares-search-clear,
.my-shares-clear-all {
  flex: none;
  min-height: 28px;
  border-radius: 10px;
  color: var(--share-card-muted);
}
.my-shares-search-clear {
  display: grid;
  width: 28px;
  place-items: center end;
  margin-inline-end: -14px;
  padding-inline-end: 14px;
}
.my-shares-clear-all {
  padding-inline: 9px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.my-shares-search-clear:hover,
.my-shares-clear-all:hover {
  color: var(--share-card-title);
}
.my-shares-clear-all:hover {
  background: var(--share-card-hover);
}
.my-shares-search-clear:focus-visible,
.my-shares-clear-all:focus-visible {
  outline: 2px solid var(--share-card-accent);
  outline-offset: -2px;
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .my-shares-search-clear,
  .my-shares-clear-all {
    min-height: 44px;
  }
  .my-shares-search-clear {
    width: 44px;
  }
}
.my-shares-state,
.my-shares-error-message {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
}
.my-shares-state {
  padding: 56px 20px;
  text-align: center;
}
.my-shares-load-error {
  border-radius: 16px;
}
.my-shares-state-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: var(--share-card-chip);
  color: var(--share-state-icon);
}
.my-shares-load-error-icon {
  background: #fdeceb;
  color: var(--share-card-missing);
}
.my-shares-state h2 {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.my-shares-state p {
  max-width: 46ch;
  color: var(--share-card-muted);
  font-size: 12.5px;
  letter-spacing: 0.07px;
  line-height: 1.65;
}
.my-shares-error-code {
  color: var(--share-card-muted);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 11px;
  letter-spacing: 0.07px;
  line-height: 1;
}
.my-shares-state-actions {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}
.my-shares-state-action {
  position: relative;
  isolation: isolate;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 36px;
  min-width: 44px;
  padding: 0 18px;
  border: 1px solid transparent;
  border-radius: 999px;
  color: var(--share-card-text);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.my-shares-state-action::before {
  position: absolute;
  z-index: -1;
  inset: -1px;
  border: 1px solid var(--share-card-border);
  border-radius: inherit;
  background: var(--share-card-surface);
  content: '';
  pointer-events: none;
}
.my-shares-state-action:not(.my-shares-empty-action):hover::before {
  background: var(--share-card-hover);
}
.my-shares-state-action:focus-visible {
  outline: 2px solid var(--share-card-accent-ink);
  outline-offset: 2px;
}
.my-shares-state-action[aria-disabled='true'] {
  cursor: wait;
}
.my-shares-empty-action {
  color: #0f1530;
}
.my-shares-empty-action::before {
  border-color: transparent;
  background: var(--share-state-primary);
}
.my-shares-empty-action:not([aria-disabled='true']):hover::before {
  filter: brightness(1.08);
}
.my-shares-retry[aria-disabled='true']::before {
  opacity: 0.75;
}
.lens-list-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--share-skeleton-divider);
}
.my-shares-skeleton {
  display: block;
  height: 14px;
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    var(--share-card-chip) 25%,
    var(--share-card-hover) 50%,
    var(--share-card-chip) 75%
  );
  background-size: 200% 100%;
}
@media (prefers-reduced-motion: no-preference) {
  .my-shares-skeleton {
    animation: my-shares-shimmer 1.3s linear infinite;
  }
}
@keyframes my-shares-shimmer {
  to {
    background-position: -200% 0;
  }
}
.my-shares-skeleton-icon {
  height: 30px;
  border-radius: 6px;
}
.my-shares-skeleton-title {
  width: 60%;
  height: 12px;
  margin-bottom: 6px;
}
.my-shares-skeleton-meta {
  width: 35%;
  height: 9px;
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .my-shares-state {
    padding-bottom: 52px;
  }
  .my-shares-state-actions {
    margin-top: 0;
    row-gap: 0;
  }
  .my-shares-state-action {
    min-height: 44px;
  }
  .my-shares-state-action::before {
    inset-block: 3px;
  }
}
@media (max-width: 820px) {
  .my-shares-state-card {
    box-shadow: var(--share-state-shadow);
  }
  .my-shares-load-error {
    border-radius: 18px;
  }
  .my-shares-heading {
    display: block;
  }
  .my-shares-heading p {
    margin-top: 2px;
    font-size: 12.5px;
    line-height: 1.5;
  }
  .my-shares-toolbar {
    row-gap: 0;
    padding: 6px 12px;
  }
  .my-shares-tabs,
  .my-shares-search {
    margin-block: 4px;
  }
  @container my-shares-list (max-width: 333px) {
    /* The clear action wraps below the two filters at this width. */
    .my-shares-toolbar:has(.my-shares-clear-all) {
      padding-bottom: 2px;
    }
    .my-shares-toolbar:has(.my-shares-clear-all) .my-shares-tabs {
      margin-block: 2px;
    }
  }
  .my-shares-search {
    max-width: none;
    height: 36px;
    flex-basis: 100%;
  }
  @supports (reading-flow: flex-visual) {
    .my-shares-toolbar {
      reading-flow: flex-visual;
    }
    .my-shares-search {
      order: -1;
    }
  }
  .my-shares-card {
    position: relative;
    padding: 12px 14px;
    border-bottom: 1px solid var(--share-card-divider);
    background: var(--share-card-surface);
  }
  @media (hover: hover) {
    .my-shares-card:not(.my-shares-row-selected):hover {
      background: var(--share-card-hover);
    }
  }
  .my-shares-card.my-shares-row-selected {
    background:
      linear-gradient(var(--share-card-selected), var(--share-card-selected)),
      var(--share-card-surface);
    box-shadow: inset 2px 0 var(--share-card-accent);
  }
  .my-shares-card-title {
    width: calc(100% - 30px);
    color: var(--share-card-title);
  }
  .my-shares-card-by,
  .my-shares-card-icon {
    color: var(--share-card-muted);
  }
  .my-shares-card-icon {
    border-radius: 8px;
    background: var(--share-card-chip);
  }
  .my-shares-card-select {
    position: absolute;
    top: 1px;
    right: 1px;
    display: grid;
    width: 44px;
    height: 44px;
    place-items: center;
    cursor: pointer;
  }
  .my-shares-card-meta > div {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding: 3px 0;
    color: var(--share-card-text);
    font-size: 12.5px;
    line-height: 1.4;
  }
  .my-shares-card-meta dt {
    flex: 0 0 76px;
    color: var(--share-card-muted);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
  }
  .my-shares-card-meta dd {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .my-shares-card-date {
    color: var(--share-card-muted);
    font-size: 12px;
  }
  .my-shares-mobile-footer {
    display: flex;
    justify-content: flex-end;
    padding: 6px 0 3px;
  }
  .my-shares-mobile-actions {
    height: 28px;
  }
  .my-shares-mobile-actions :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
    margin: -8px;
    border-radius: 8px;
    color: var(--share-card-muted);
  }
  .my-shares-mobile-actions :deep(.row-action-trigger svg) {
    width: 15px;
    height: 15px;
    transform: rotate(90deg);
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  .my-shares-toolbar {
    min-height: 59px;
    align-content: center;
    row-gap: 0;
    padding-block: 6px;
  }
  .my-shares-tabs {
    margin-block: 4px;
  }
}
:global(:root[data-theme='dark'] .my-shares-empty-action) {
  --share-state-primary: #849df7;
}
:global(:root[data-theme='dark'] .my-shares-load-error-icon) {
  background: rgb(242 128 111 / 0.14);
}
</style>
