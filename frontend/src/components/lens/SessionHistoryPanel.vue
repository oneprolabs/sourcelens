<template>
  <div ref="panel" class="history-panel">
    <div class="history-content">
      <div class="history-heading">
        <div class="history-heading-text">
          <h1
            ref="heading"
            tabindex="-1"
            :aria-describedby="totalPages > 1 ? pageDescriptionId : undefined"
          >
            {{ t('lens.history.title') }}
          </h1>
          <p>{{ assistantName }} · {{ t('lens.history.private') }}</p>
          <span v-if="totalPages > 1" :id="pageDescriptionId" class="sr-only">
            {{
              t('common.pagination.page', { current: page, total: totalPages })
            }}
          </span>
        </div>
        <button
          type="button"
          class="history-new"
          :disabled="disabled"
          @click="$emit('new-chat')"
        >
          <Plus :size="14" aria-hidden="true" /> {{ t('lens.history.newChat') }}
        </button>
      </div>
      <div class="history-card" :class="{ 'history-card-error': error }">
        <div v-if="hasActiveFilters || hasHistory" class="history-filters">
          <div class="history-search">
            <Search :size="14" aria-hidden="true" />
            <input
              ref="searchInput"
              v-model="search"
              type="search"
              :placeholder="t('lens.history.search')"
              :aria-label="t('lens.history.search')"
            />
            <button
              v-if="search"
              type="button"
              class="history-search-clear"
              :aria-label="t('lens.history.clearSearch')"
              @click="clearSearch"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
          <BaseSelect
            v-model="timeRange"
            :full-width="false"
            :menu-min-width="240"
            filter-menu
            class="history-select"
            :class="{ 'history-select-active': timeRange !== 'all' }"
            :aria-label="t('lens.history.time')"
          >
            <template #selected="{ option }">
              <span class="history-filter-label">
                <Plus
                  v-if="timeRange === 'all'"
                  :size="12"
                  aria-hidden="true"
                />
                {{ t('lens.history.time')
                }}<template v-if="timeRange !== 'all'"
                  >：{{ option?.label }}</template
                >
              </span>
            </template>
            <option value="all">{{ t('lens.history.allTime') }}</option>
            <option value="today">{{ t('lens.history.today') }}</option>
            <option value="week">{{ t('lens.history.week') }}</option>
            <option value="older">{{ t('lens.history.older') }}</option>
          </BaseSelect>
          <BaseSelect
            v-model="statusFilter"
            :full-width="false"
            :menu-min-width="240"
            filter-menu
            class="history-select"
            :class="{ 'history-select-active': statusFilter !== 'all' }"
            :aria-label="t('lens.history.status')"
          >
            <template #selected="{ option }">
              <span class="history-filter-label">
                <Plus
                  v-if="statusFilter === 'all'"
                  :size="12"
                  aria-hidden="true"
                />
                {{ t('lens.history.status')
                }}<template v-if="statusFilter !== 'all'"
                  >：{{ option?.label }}</template
                >
              </span>
            </template>
            <option value="all">{{ t('lens.history.allStatus') }}</option>
            <option value="normal">{{ t('lens.history.normal') }}</option>
            <option value="failed">{{ t('lens.history.failed') }}</option>
          </BaseSelect>
          <button
            v-if="hasActiveFilters"
            type="button"
            class="history-clear-all"
            :aria-label="t('lens.history.clearFilters')"
            @click="clearFilters"
          >
            {{ t('lens.history.clearAll') }}
          </button>
        </div>
        <SelectedRowsBar
          v-if="selected.length && !loading && !error"
          :count="selected.length"
          :disabled="deleting"
          @clear="clearSelection"
          @action="deleteTargets = [...selected]"
        >
          <Trash2 :size="13" aria-hidden="true" />
          {{ t('common.delete') }}
        </SelectedRowsBar>
        <div v-if="error" class="history-state" role="alert">
          <span class="history-state-icon history-state-icon-error">
            <AlertTriangle :size="22" aria-hidden="true" />
          </span>
          <h2>{{ t('common.loadFailed') }}</h2>
          <p>{{ t('lens.history.loadFailed') }}</p>
          <span v-if="errorStatus" class="history-error-code"
            >HTTP {{ errorStatus }}</span
          >
          <div class="history-state-actions">
            <button
              ref="retryButton"
              type="button"
              class="history-new history-empty-action"
              :aria-busy="loading || undefined"
              :aria-disabled="loading || undefined"
              @click="load({ retry: true })"
            >
              <RefreshCw :size="14" aria-hidden="true" />
              {{ t('common.tryAgain') }}
            </button>
            <button
              type="button"
              class="history-empty-action"
              @click="$emit('back')"
            >
              {{ t('common.back') }}
            </button>
          </div>
        </div>
        <div v-else-if="loading" role="status">
          <span class="sr-only">{{ t('common.loading') }}</span>
          <div
            v-for="row in 7"
            :key="row"
            class="history-skeleton-row"
            aria-hidden="true"
          >
            <span class="history-skeleton history-skeleton-icon"></span>
            <div>
              <span class="history-skeleton history-skeleton-title"></span>
              <span class="history-skeleton history-skeleton-meta"></span>
            </div>
            <span class="history-skeleton"></span>
            <span class="history-skeleton"></span>
          </div>
        </div>
        <div v-else-if="!rows.length" class="history-state">
          <span class="history-state-icon">
            <Search v-if="hasActiveFilters" :size="22" aria-hidden="true" />
            <Clock v-else :size="22" aria-hidden="true" />
          </span>
          <h2>
            {{
              t(
                hasActiveFilters
                  ? 'lens.history.empty'
                  : 'lens.history.noHistory'
              )
            }}
          </h2>
          <p>
            {{
              t(
                hasActiveFilters
                  ? 'lens.history.emptyFilterHint'
                  : 'lens.history.noHistoryHint'
              )
            }}
          </p>
          <div class="history-state-actions">
            <button
              v-if="hasActiveFilters"
              type="button"
              class="history-empty-action"
              @click="clearFilters"
            >
              {{ t('lens.history.clearFilters') }}
            </button>
            <button
              v-else
              type="button"
              class="history-new history-empty-action"
              :disabled="disabled"
              @click="$emit('new-chat')"
            >
              {{ t('lens.history.startConversation') }}
            </button>
          </div>
        </div>
        <template v-else>
          <div class="history-table-wrap">
            <table class="history-table">
              <colgroup>
                <col class="history-col-check" />
                <col />
                <col class="history-col-count" />
                <col class="history-col-status" />
                <col class="history-col-updated" />
                <col class="history-col-actions" />
              </colgroup>
              <thead>
                <tr>
                  <th class="check">
                    <label class="history-table-select">
                      <input
                        type="checkbox"
                        :checked="allSelected"
                        :indeterminate="selected.length > 0 && !allSelected"
                        :aria-label="t('lens.history.selectPage')"
                        @change="togglePage"
                      />
                    </label>
                  </th>
                  <th>{{ t('lens.history.conversation') }}</th>
                  <th>{{ t('lens.history.messages') }}</th>
                  <th>{{ t('lens.history.status') }}</th>
                  <th>{{ t('lens.history.updated') }}</th>
                  <th>
                    <span class="sr-only">{{ t('common.moreActions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in rows"
                  :key="row.uuid"
                  :class="{
                    'history-row-selected': selected.includes(row.uuid)
                  }"
                >
                  <td class="check">
                    <label class="history-table-select">
                      <input
                        v-model="selected"
                        type="checkbox"
                        :value="row.uuid"
                        :aria-label="
                          t('lens.history.selectConversation', {
                            title: row.title || t('lens.chat.untitledSession')
                          })
                        "
                      />
                    </label>
                  </td>
                  <td>
                    <button
                      type="button"
                      class="history-title"
                      :title="row.title || t('lens.chat.untitledSession')"
                      @click="$emit('open', row)"
                    >
                      <span class="history-icon" aria-hidden="true">
                        <svg
                          width="17"
                          height="17"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="1.8"
                          stroke-linejoin="round"
                        >
                          <path d="M4 5h16v11H9l-5 4z" />
                        </svg>
                      </span>
                      <span>{{
                        row.title || t('lens.chat.untitledSession')
                      }}</span>
                    </button>
                  </td>
                  <td>
                    <span class="history-message-count tabular-nums">{{
                      t('lens.history.messageCount', {
                        count: row.message_count
                      })
                    }}</span>
                  </td>
                  <td>
                    <span v-if="row.has_shared_qa" class="history-shared">{{
                      t('lens.history.shared')
                    }}</span
                    ><span
                      v-else-if="row.has_failed_runs"
                      class="history-failed"
                      >{{ t('lens.history.failed') }}</span
                    ><span v-else>—</span>
                  </td>
                  <td>
                    <time
                      v-if="row.last_activity_at"
                      :datetime="row.last_activity_at"
                      :title="formatDate(row.last_activity_at)"
                      >{{ formatRelativeDate(row.last_activity_at) }}</time
                    >
                    <span v-else>—</span>
                  </td>
                  <td>
                    <RowActionMenu
                      :label="
                        t('lens.chat.sessionActions', {
                          title: row.title || t('lens.chat.untitledSession')
                        })
                      "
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
          <div class="history-mobile">
            <article
              v-for="row in rows"
              :key="row.uuid"
              class="history-mobile-row"
              :class="{ 'history-row-selected': selected.includes(row.uuid) }"
            >
              <button
                type="button"
                class="history-mobile-main"
                :title="row.title || t('lens.chat.untitledSession')"
                @click="$emit('open', row)"
              >
                <span class="history-icon" aria-hidden="true">
                  <svg
                    width="15"
                    height="15"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.8"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  >
                    <path d="M4 5h16v11H9l-5 4z" />
                  </svg>
                </span>
                <strong>{{
                  row.title || t('lens.chat.untitledSession')
                }}</strong>
              </button>
              <label class="history-mobile-select">
                <input
                  v-model="selected"
                  type="checkbox"
                  :value="row.uuid"
                  :aria-label="
                    t('lens.history.selectConversation', {
                      title: row.title || t('lens.chat.untitledSession')
                    })
                  "
                />
              </label>
              <dl class="history-mobile-meta">
                <div>
                  <dt>{{ t('lens.history.messages') }}</dt>
                  <dd>
                    <span class="history-message-count tabular-nums">{{
                      t('lens.history.messageCount', {
                        count: row.message_count
                      })
                    }}</span>
                    <span v-if="row.has_shared_qa || row.has_failed_runs">
                      ·
                      {{
                        t(
                          row.has_shared_qa
                            ? 'lens.history.shared'
                            : 'lens.history.failed'
                        )
                      }}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>{{ t('lens.history.updated') }}</dt>
                  <dd>
                    <time
                      v-if="row.last_activity_at"
                      :datetime="row.last_activity_at"
                      :title="formatDate(row.last_activity_at)"
                    >
                      {{ formatRelativeDate(row.last_activity_at) }}
                    </time>
                    <span v-else>—</span>
                  </dd>
                </div>
              </dl>
              <div class="history-mobile-footer">
                <RowActionMenu
                  :label="
                    t('lens.chat.sessionActions', {
                      title: row.title || t('lens.chat.untitledSession')
                    })
                  "
                  :actions="rowActions(row)"
                  @select="
                    (action, trigger) => handleRowAction(action, row, trigger)
                  "
                />
              </div>
            </article>
          </div>
          <PaginationBar
            v-if="total > 0"
            prototype
            numbered
            class="admin-pagination-touch-layout history-pagination"
            :current-page="page"
            :page-size="pageSize"
            :total="total"
            :page-size-options="[10, 20, 50, 100]"
            @update:current-page="changePage"
            @update:page-size="changePageSize"
          />
        </template>
      </div>
    </div>
    <BaseModal
      :show="deleteTargets.length > 0"
      :title="t('lens.history.confirmTitle', deleteTargets.length)"
      :icon="Trash2"
      :description-id="deleteDescriptionId"
      :close-on-backdrop="!deleting"
      confirmation
      @close="cancelDelete"
    >
      <p :id="deleteDescriptionId" class="confirmation-description">
        {{ t('lens.history.confirmDelete', deleteTargets.length) }}
      </p>
      <template #footer>
        <BaseButton
          variant="outline"
          :disabled="deleting"
          @click="cancelDelete"
        >
          {{ t('common.cancel') }}
        </BaseButton>
        <BaseButton
          variant="danger"
          :loading="deleting"
          @click="deleteSelected"
        >
          {{ t('common.delete') }}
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
  Clock,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Share2,
  Trash2,
  X
} from '@lucide/vue'
import { deleteSession, listSessionHistory } from '@/api/lens'
import SelectedRowsBar from '@/components/lens/SelectedRowsBar.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import { useToast } from '@/composables/useToast'

const props = defineProps({
  assistantSlug: { type: String, required: true },
  assistantName: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  shareRevision: { type: Number, default: 0 }
})
const emit = defineEmits(['open', 'share', 'new-chat', 'deleted', 'back'])
const { t, locale } = useI18n()
const { showError } = useToast()
const rows = ref([])
const hasHistory = ref(false)
const selected = ref([])
const search = ref('')
const searchInput = ref(null)
const timeRange = ref('all')
const statusFilter = ref('all')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const panel = ref(null)
const heading = ref(null)
const pageDescriptionId = useId()
const totalPages = computed(() =>
  Math.max(1, Math.ceil(total.value / pageSize.value))
)
const loading = ref(false)
const error = ref(false)
const errorStatus = ref(null)
const retryButton = ref(null)
const deleteDescriptionId = useId()
const deleteTargets = ref([])
const deleting = ref(false)
const hasActiveFilters = computed(
  () =>
    !!search.value.trim() ||
    timeRange.value !== 'all' ||
    statusFilter.value !== 'all'
)
const allSelected = computed(
  () =>
    rows.value.length > 0 &&
    rows.value.every((row) => selected.value.includes(row.uuid))
)
let generation = 0
let timer

function filterOptions() {
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const week = new Date(now.getTime() - 7 * 86400000)
  return {
    search: search.value.trim(),
    failed:
      statusFilter.value === 'all'
        ? undefined
        : statusFilter.value === 'failed',
    updatedAfter:
      timeRange.value === 'today'
        ? today.toISOString()
        : timeRange.value === 'week'
          ? week.toISOString()
          : undefined,
    updatedBefore: timeRange.value === 'older' ? week.toISOString() : undefined,
    page: page.value,
    pageSize: pageSize.value
  }
}
async function load({ focusPage = false, retry = false } = {}) {
  if (retry && loading.value) return
  clearTimeout(timer)
  const request = ++generation
  const filtered = hasActiveFilters.value
  let focusAfterRetry = false
  loading.value = true
  if (!retry) {
    error.value = false
    errorStatus.value = null
  }
  selected.value = []
  try {
    const result = await listSessionHistory(
      props.assistantSlug,
      filterOptions()
    )
    if (request !== generation) return
    rows.value = result.results || []
    total.value = result.count || 0
    const foundHistory = total.value > 0 || rows.value.length > 0
    if (!filtered || foundHistory) hasHistory.value = foundHistory
    focusAfterRetry = retry && retryButton.value?.matches(':focus')
    error.value = false
    errorStatus.value = null
    selected.value = []
  } catch (cause) {
    if (request === generation) {
      error.value = true
      const status = cause?.response?.status
      errorStatus.value =
        Number.isInteger(status) && status >= 100 && status <= 599
          ? status
          : null
    }
  } finally {
    if (request === generation) {
      const searchFocused = searchInput.value?.matches(':focus')
      loading.value = false
      if (focusPage || focusAfterRetry || searchFocused) {
        await nextTick()
        if (
          request === generation &&
          (focusPage || focusAfterRetry || !searchInput.value)
        ) {
          focusResults()
        }
      }
    }
  }
}
function focusResults() {
  if (panel.value) panel.value.scrollTop = 0
  heading.value?.focus({ preventScroll: true })
}
function clearSelection() {
  selected.value = []
  heading.value?.focus({ preventScroll: true })
}
function togglePage() {
  selected.value = allSelected.value ? [] : rows.value.map((row) => row.uuid)
}
function clearSearch() {
  search.value = ''
  searchInput.value?.focus()
}
function clearFilters() {
  timeRange.value = 'all'
  statusFilter.value = 'all'
  clearSearch()
}
function rowActions(row) {
  return [
    {
      key: 'open',
      label: t('lens.history.continueConversation'),
      icon: MessageSquare
    },
    {
      key: 'share',
      label: t('common.share'),
      icon: Share2,
      disabled: !row.has_shareable_answer,
      disabledReason: !row.has_shareable_answer
        ? t('lens.chat.shareUnavailable')
        : ''
    },
    {
      key: 'delete',
      label: t('common.delete'),
      icon: Trash2,
      variant: 'danger',
      divider: true
    }
  ]
}
function handleRowAction(action, row, trigger) {
  if (action === 'open') emit('open', row)
  else if (action === 'share') emit('share', row)
  else if (action === 'delete') {
    trigger?.focus({ preventScroll: true })
    requestDelete(row)
  }
}
function requestDelete(row) {
  deleteTargets.value = [row.uuid]
}
function cancelDelete() {
  if (!deleting.value) deleteTargets.value = []
}
function changePage(value) {
  if (value < 1 || value > totalPages.value || value === page.value) return
  page.value = value
  return load({ focusPage: true })
}
function changePageSize(size) {
  pageSize.value = Number(size)
  page.value = 1
  return load({ focusPage: true })
}
function formatDate(value) {
  return value && Number.isFinite(new Date(value).getTime())
    ? new Intl.DateTimeFormat(locale.value, {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit'
      }).format(new Date(value))
    : '—'
}
function formatRelativeDate(value) {
  if (!value) return '—'
  const elapsed = Date.now() - new Date(value).getTime()
  if (!Number.isFinite(elapsed) || elapsed < 0 || elapsed >= 7 * 86400000) {
    return formatDate(value)
  }
  const unit =
    elapsed < 3600000 ? 'minute' : elapsed < 86400000 ? 'hour' : 'day'
  const divisor =
    unit === 'minute' ? 60000 : unit === 'hour' ? 3600000 : 86400000
  const count = Math.max(1, Math.floor(elapsed / divisor))
  return new Intl.RelativeTimeFormat(locale.value, {
    numeric: 'always'
  }).format(-count, unit)
}
async function deleteSelected() {
  if (deleting.value || !deleteTargets.value.length) return
  const targets = deleteTargets.value
  deleting.value = true
  const results = await Promise.allSettled(
    targets.map((uuid) => deleteSession(uuid))
  )
  const deleted = targets.filter(
    (_, index) => results[index].status === 'fulfilled'
  )
  deleting.value = false
  deleteTargets.value = []
  if (deleted.length) emit('deleted', deleted)
  if (results.some((result) => result.status === 'rejected')) {
    const pendingExecution = results.some(
      (result) =>
        result.status === 'rejected' &&
        (result.reason?.response?.data?.code === 'SESSION_PENDING_EXECUTION' ||
          result.reason?.response?.data?.detail?.code ===
            'SESSION_PENDING_EXECUTION')
    )
    showError(
      t(
        pendingExecution
          ? 'lens.history.deletePendingExecution'
          : 'lens.history.deleteFailed'
      )
    )
  }
  if (rows.value.length === deleted.length && page.value > 1) page.value -= 1
  await load({ focusPage: true })
}
watch(
  [search, timeRange, statusFilter, () => props.assistantSlug],
  (
    [query, time, status, slug],
    [, previousTime, previousStatus, previousSlug]
  ) => {
    clearTimeout(timer)
    page.value = 1
    if (slug !== previousSlug) {
      hasHistory.value = false
      rows.value = []
      total.value = 0
    }
    if (
      query.trim() &&
      time === previousTime &&
      status === previousStatus &&
      slug === previousSlug
    ) {
      generation += 1
      timer = setTimeout(load, 250)
    } else {
      load()
    }
  }
)
watch(
  () => props.shareRevision,
  () => load()
)
onMounted(load)
onBeforeUnmount(() => {
  generation += 1
  clearTimeout(timer)
})
</script>

<style scoped>
.history-panel {
  --history-canvas: #f3f3f5;
  --history-surface: #fff;
  --history-ink: #17181c;
  --history-muted: #6b6e77;
  --history-action-ink: #43454c;
  --history-line: #e8e8ec;
  --history-line-soft: #f1f1f4;
  --history-line-strong: #dcdce1;
  --history-hover: #f1f1f4;
  --history-chip: #ececf0;
  --history-accent: #6384f4;
  --history-accent-ink: #4a68d8;
  --history-accent-soft: #eff3ff;
  --history-danger: #d4503f;
  --history-danger-soft: #fdeceb;
  flex: 1;
  min-height: 0;
  overflow: auto;
  background: var(--history-canvas);
  color: var(--history-ink);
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
  letter-spacing: 0.07px;
}
:global(:root[data-theme='dark'] .history-panel) {
  --history-canvas: #1b1c20;
  --history-surface: #222328;
  --history-ink: #ececef;
  --history-muted: #9c9fa9;
  --history-action-ink: #c6c8cf;
  --history-line: #2e3036;
  --history-line-soft: #292b31;
  --history-line-strong: #3a3c44;
  --history-hover: #26272c;
  --history-chip: #2c2e35;
  --history-accent: #849df7;
  --history-accent-ink: #aebdfb;
  --history-accent-soft: rgb(132 157 247 / 15%);
  --history-danger: #f2806f;
  --history-danger-soft: rgb(242 128 111 / 14%);
}
.history-panel::-webkit-scrollbar {
  width: 8px;
}
.history-panel::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: var(--history-line-strong);
}
.history-content {
  max-width: 1560px;
  margin: auto;
  padding: 16px 32px 32px;
}
.history-heading,
.history-heading-text,
.history-filters {
  display: flex;
  align-items: center;
}
.history-heading {
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.history-heading-text {
  min-width: 0;
  align-items: baseline;
  gap: 4px 14px;
  flex-wrap: wrap;
}
.history-heading h1 {
  font-size: 20px;
  font-weight: 600;
  line-height: 1.3;
  letter-spacing: 0;
}
.history-heading p {
  font-size: 13px;
  line-height: 1.5;
  color: var(--history-muted);
  overflow-wrap: anywhere;
}
.history-new {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 36px;
  padding: 0 18px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  box-shadow: 0 1px 2px rgb(99 132 244 / 25%);
  color: white;
  font-size: 12.5px;
  font-weight: 600;
  letter-spacing: 0;
  line-height: 1;
  white-space: nowrap;
}
.history-new:disabled {
  opacity: 0.5;
}
.history-card {
  overflow: hidden;
  border: 1px solid var(--history-line);
  border-radius: 8px;
  background: var(--history-surface);
}
.history-card-error {
  border-radius: 16px;
}
.history-filters {
  flex-wrap: wrap;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--history-line);
}
@media (min-width: 821px) and ((any-pointer: coarse) or (hover: none)) {
  .history-filters {
    padding-block: 7px;
  }
}
.history-search {
  display: flex;
  min-width: 0;
  flex: 1 1 200px;
  align-items: center;
  gap: 7px;
  max-width: 280px;
  height: var(--sl-dropdown-height);
  padding: 0 14px;
  border: 1px solid var(--history-line-strong);
  border-radius: 8px;
  background: var(--history-canvas);
}
.history-search:focus-within {
  border-color: var(--history-accent);
  background: var(--history-surface);
}
.history-search > svg {
  flex: none;
  opacity: 0.6;
}
.history-search input {
  min-width: 0;
  width: 100%;
  align-self: stretch;
  background: transparent !important;
  outline: none;
  color: var(--history-ink);
  font-size: 12.5px;
}
.history-search input::-webkit-search-cancel-button {
  appearance: none;
}
.history-search-clear,
.history-clear-all {
  flex: none;
  min-height: 28px;
  border-radius: 10px;
  color: var(--history-muted);
}
.history-search-clear {
  display: grid;
  width: 28px;
  place-items: center end;
  margin-inline-end: -14px;
  padding-inline-end: 14px;
}
.history-clear-all {
  padding-inline: 9px;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0;
  line-height: 1;
}
.history-search-clear:hover,
.history-clear-all:hover {
  color: var(--history-ink);
}
.history-clear-all:hover {
  background: var(--history-hover);
}
.history-search-clear:focus-visible,
.history-clear-all:focus-visible {
  outline: 2px solid var(--history-accent);
  outline-offset: -2px;
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .history-search-clear,
  .history-clear-all {
    min-height: 44px;
  }
  .history-search-clear {
    width: 44px;
  }
}
.history-table input[type='checkbox'],
.history-mobile input[type='checkbox'] {
  width: 18px !important;
  height: 18px !important;
  appearance: none !important;
  border: 1.5px solid var(--history-line-strong) !important;
  border-radius: 4px;
  background: var(--history-surface) !important;
}
.history-table input[type='checkbox']:indeterminate,
.history-table input[type='checkbox']:checked,
.history-mobile input[type='checkbox']:checked {
  position: relative;
  background: #7388ed !important;
  border-color: #7388ed !important;
}
.history-table input[type='checkbox']:checked::after,
.history-mobile input[type='checkbox']:checked::after {
  content: '';
  position: absolute;
  top: 2px;
  left: 5px;
  width: 4px;
  height: 8px;
  border: solid white;
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}
.history-table input[type='checkbox']:indeterminate::after {
  content: '';
  position: absolute;
  inset: 7px 3px auto;
  height: 2px;
  background: white;
}
.history-select :deep(button[role='combobox']) {
  width: max-content;
  gap: 6px;
  padding: 0 14px;
  border: 1px dashed var(--history-line-strong);
  border-radius: 8px;
  background: transparent !important;
  color: var(--history-muted) !important;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0;
  line-height: 1;
}
.history-select :deep(button[role='combobox']:not(:focus-visible)) {
  box-shadow: none;
}
.history-select:not(.history-select-active)
  :deep(button[role='combobox']:hover) {
  background: var(--history-hover) !important;
}
.history-filter-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.history-filter-label svg {
  opacity: 0.65;
}
.history-select :deep(button[role='combobox'] > svg) {
  position: static;
  width: 12px;
  height: 12px;
  opacity: 0.65;
  color: inherit;
  transform: none;
}
.history-select :deep(button[aria-expanded='true'] > svg) {
  transform: rotate(180deg);
}
.history-select-active :deep(button[role='combobox']) {
  border-style: solid;
  border-color: var(--history-accent);
  background: var(--history-accent-soft) !important;
  color: var(--history-accent-ink) !important;
  font-weight: 600;
}
.history-row-selected {
  background: var(--sl-brand-soft);
  box-shadow: inset 2px 0 var(--sl-accent);
}
.history-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--history-line-soft);
}
.history-skeleton {
  display: block;
  height: 14px;
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    var(--history-chip) 25%,
    var(--history-hover) 50%,
    var(--history-chip) 75%
  );
  background-size: 200% 100%;
}
@media (prefers-reduced-motion: no-preference) {
  .history-skeleton {
    animation: history-shimmer 1.3s linear infinite;
  }
}
@keyframes history-shimmer {
  to {
    background-position: -200% 0;
  }
}
.history-skeleton-icon {
  height: 30px;
  border-radius: 6px;
}
.history-skeleton-title {
  width: 60%;
  height: 12px;
  margin-bottom: 6px;
}
.history-skeleton-meta {
  width: 35%;
  height: 9px;
}
.history-state {
  display: flex;
  min-height: 180px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 11px;
  padding: 56px 20px;
  color: var(--history-muted);
  text-align: center;
}
.history-state-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: var(--history-chip);
  color: var(--history-muted);
}
.history-state-icon-error {
  background: var(--history-danger-soft);
  color: var(--history-danger);
}
.history-state h2 {
  color: var(--history-ink);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.history-state p {
  max-width: 46ch;
  font-size: 12.5px;
  line-height: 1.65;
}
.history-empty-action {
  min-height: 36px;
  padding: 0 18px;
  border: 1px solid var(--history-line-strong);
  border-radius: 999px;
  background: var(--history-surface);
  color: var(--history-action-ink);
  font-size: 12.5px;
  font-weight: 600;
  letter-spacing: normal;
  line-height: 1;
}
.history-empty-action:not(.history-new):hover {
  background: var(--history-hover);
}
.history-empty-action[aria-disabled='true'] {
  cursor: wait;
}
.history-state-actions {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}
.history-error-code {
  color: var(--history-muted);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 11px;
  letter-spacing: normal;
  line-height: 1;
}
.history-empty-action.history-new {
  border-color: transparent;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  color: #0f1530;
}
:global(:root[data-theme='dark'] .history-new) {
  background: #849df7;
  box-shadow: none;
  color: #0f1530;
}
.history-table-wrap {
  container-type: inline-size;
}
.history-table {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  font-size: 13px;
  color: var(--history-muted);
  text-align: left;
}
.history-col-check {
  width: 44px;
}
.history-col-count {
  width: clamp(64px, 8cqw, 86px);
}
.history-col-status {
  width: clamp(78px, 12cqw, 126px);
}
.history-col-updated {
  width: clamp(96px, 12cqw, 126px);
}
.history-col-actions {
  width: 68px;
}
@container (min-width: 660px) {
  .history-col-count {
    width: 86px;
  }
  .history-col-status,
  .history-col-updated {
    width: 126px;
  }
}
@container (max-width: 520px) {
  .history-table .history-icon {
    display: none;
  }
}
.history-table th {
  height: 40px;
  border-bottom: 1px solid var(--history-line);
  font-weight: 500;
}
.history-table td {
  height: 56px;
  padding-bottom: 1px;
  border-top: 1px solid var(--history-hover);
}
.history-table th:not(.check),
.history-table td:not(.check) {
  padding-inline: 8px;
  overflow-wrap: anywhere;
}
.history-table .check {
  padding-left: 16px;
}
.history-table-select {
  display: grid;
  width: 18px;
  height: 18px;
  place-items: center;
  cursor: pointer;
}
.history-table td:last-child {
  padding-right: 13px;
  text-align: right;
}
.history-message-count {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}
.history-table input,
.history-mobile input {
  accent-color: #7388ed;
}
.history-title {
  display: flex;
  align-items: center;
  gap: 12px;
  max-width: 100%;
  text-align: left;
  color: var(--history-ink);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
}
.history-title > span:last-child {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  min-width: 0;
  overflow: hidden;
}
.history-icon {
  display: flex;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: var(--history-chip);
  color: var(--history-muted);
}
.history-failed {
  background: var(--history-danger-soft);
  color: var(--history-danger);
}
.history-shared,
.history-failed {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  padding: 3px clamp(4px, 1cqw, 10px);
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
}
.history-shared {
  background: #eff3ff;
  color: #4a68d8;
}
:global(:root[data-theme='dark'] .history-shared) {
  background: rgb(132 157 247 / 0.15);
  color: #aebdfb;
}
.history-table :deep(.row-action-trigger) {
  border-radius: 8px;
  color: var(--history-muted);
}
.history-table :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
  transform: rotate(90deg);
}
@media (min-width: 821px) and ((any-pointer: coarse) or (hover: none)) {
  .history-table-select {
    width: 44px;
    height: 44px;
    margin-inline-start: -16px;
    padding-inline-start: 6px;
  }
  .history-table :deep(.row-action-trigger) {
    --sl-dropdown-height: 44px;
    margin-inline-end: -5px;
  }
}
@media (hover: hover) and (pointer: fine) and (not (any-pointer: coarse)) {
  .history-table
    tr:not(:hover):not(:focus-within)
    :deep(.row-action-menu:not(.row-action-menu-open)) {
    opacity: 0;
  }
}
.history-mobile {
  display: none;
}
.history-pagination {
  border-color: var(--history-line);
  color: var(--history-muted);
}
.history-pagination > span :deep(strong) {
  color: var(--history-ink);
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .history-state {
    padding-bottom: 52px;
  }
  .history-state-actions {
    margin-top: 0;
  }
  .history-empty-action {
    min-height: 44px;
  }
}
@media (max-width: 820px) {
  .history-card-error {
    border-radius: 18px;
  }
  .history-content {
    padding: 14px 12px 28px;
  }
  .history-heading {
    align-items: flex-start;
    flex-wrap: wrap;
    gap: 10px;
  }
  .history-heading-text {
    gap: 2px;
    align-items: flex-start;
    flex-direction: column;
  }
  .history-heading h1 {
    font-size: 17px;
  }
  .history-heading p {
    font-size: 12.5px;
  }
  .history-heading > .history-new {
    width: 100%;
    justify-content: center;
    height: 40px;
  }
  .history-filters {
    row-gap: 4px;
    padding: 10px 12px 6px;
  }
  .history-search {
    flex-basis: 100%;
    max-width: none;
    height: 36px;
  }
  .history-table-wrap {
    display: none;
  }
  .history-mobile {
    display: block;
  }
  .history-mobile-row {
    position: relative;
    padding: 12px 14px;
    border-bottom: 1px solid var(--history-line);
  }
  .history-mobile-row.history-row-selected {
    background: var(--history-accent-soft);
    box-shadow: inset 2px 0 var(--history-accent);
  }
  .history-mobile-main {
    display: flex;
    width: calc(100% - 31px);
    min-width: 0;
    min-height: 44px;
    margin-top: -5px;
    align-items: center;
    gap: 10px;
    padding-block: 8px 6px;
    text-align: left;
  }
  .history-mobile-main .history-icon {
    width: 30px;
    height: 30px;
  }
  .history-mobile-main strong {
    display: -webkit-box;
    min-width: 0;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    color: var(--history-ink);
    font-size: 13px;
    font-weight: 600;
    line-height: 1.3;
    overflow-wrap: anywhere;
  }
  .history-mobile-select {
    position: absolute;
    top: 1px;
    right: 1px;
    display: grid;
    width: 44px;
    height: 44px;
    place-items: center;
    cursor: pointer;
  }
  .history-mobile-meta > div {
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding-block: 3px;
  }
  .history-mobile-meta dt {
    flex: 0 0 76px;
    color: var(--history-muted);
    font-size: 11px;
    font-weight: 500;
    line-height: 1.5;
  }
  .history-mobile-meta dd {
    display: flex;
    min-width: 0;
    flex-wrap: wrap;
    align-items: baseline;
    column-gap: 4px;
    color: var(--history-muted);
    font-size: 11.5px;
    line-height: 1.4;
    overflow-wrap: anywhere;
  }
  .history-mobile-meta time {
    font-size: 12px;
  }
  .history-mobile-footer {
    display: flex;
    height: 37px;
    justify-content: flex-end;
    padding-top: 6px;
  }
  .history-mobile-footer :deep(.row-action-menu) {
    height: 28px;
  }
  .history-mobile-footer :deep(.row-action-trigger) {
    margin: -8px;
    color: var(--history-muted);
  }
  .history-mobile-footer :deep(.row-action-trigger svg) {
    width: 15px;
    height: 15px;
    stroke-width: 1.8;
    transform: rotate(90deg);
  }
  .history-mobile-footer :deep(.row-action-trigger circle) {
    r: 1.2px;
  }
}
</style>
