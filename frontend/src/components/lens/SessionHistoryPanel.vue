<template>
  <div class="history-panel">
    <div class="history-content">
      <div class="history-heading">
        <div class="history-heading-text">
          <h1>{{ t('lens.history.title') }}</h1>
          <p>{{ assistantName }} · {{ t('lens.history.private') }}</p>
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
        <div
          v-if="hasActiveFilters || (!error && (loading || rows.length))"
          class="history-filters"
        >
          <label class="history-search">
            <Search :size="14" aria-hidden="true" />
            <input
              v-model="search"
              type="search"
              :placeholder="t('lens.history.search')"
              :aria-label="t('lens.history.search')"
            />
          </label>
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
            v-if="selected.length && !loading && !error"
            type="button"
            class="history-delete"
            @click="deleteTargets = [...selected]"
          >
            <Trash2 :size="15" aria-hidden="true" />
            {{ t('lens.history.deleteSelected', { count: selected.length }) }}
          </button>
        </div>
        <div v-if="loading" class="history-state" role="status">
          {{ t('common.loading') }}
        </div>
        <div v-else-if="error" class="history-state" role="alert">
          <span class="history-state-icon history-state-icon-error">
            <AlertTriangle :size="22" aria-hidden="true" />
          </span>
          <h2>{{ t('common.loadFailed') }}</h2>
          <p>{{ t('lens.history.loadFailed') }}</p>
          <span v-if="errorStatus" class="history-error-code"
            >HTTP {{ errorStatus }}</span
          >
          <div class="history-error-actions">
            <button
              type="button"
              class="history-new history-empty-action"
              @click="load"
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
                    <input
                      type="checkbox"
                      :checked="allSelected"
                      :aria-label="t('lens.history.selectPage')"
                      @change="togglePage"
                    />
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
                <tr v-for="row in rows" :key="row.uuid">
                  <td class="check">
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
                  </td>
                  <td>
                    <button
                      type="button"
                      class="history-title"
                      :title="row.title || t('lens.chat.untitledSession')"
                      @click="$emit('open', row)"
                    >
                      <span class="history-icon"
                        ><MessageSquare :size="17" aria-hidden="true" /></span
                      ><span>{{
                        row.title || t('lens.chat.untitledSession')
                      }}</span>
                    </button>
                  </td>
                  <td>
                    {{
                      t('lens.history.messageCount', {
                        count: row.message_count
                      })
                    }}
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
                  <td :title="formatDate(row.last_activity_at)">
                    {{ formatRelativeDate(row.last_activity_at) }}
                  </td>
                  <td>
                    <RowActionMenu
                      :label="
                        t('lens.chat.sessionActions', {
                          title: row.title || t('lens.chat.untitledSession')
                        })
                      "
                      :actions="rowActions(row)"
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
            <div v-for="row in rows" :key="row.uuid" class="history-mobile-row">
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
              <button
                type="button"
                class="history-mobile-main"
                @click="$emit('open', row)"
              >
                <strong>{{
                  row.title || t('lens.chat.untitledSession')
                }}</strong>
                <span
                  >{{
                    t('lens.history.messageCount', { count: row.message_count })
                  }}
                  ·
                  {{
                    row.has_shared_qa
                      ? t('lens.history.shared')
                      : row.has_failed_runs
                        ? t('lens.history.failed')
                        : t('lens.history.normal')
                  }}
                  · {{ formatRelativeDate(row.last_activity_at) }}</span
                >
              </button>
              <RowActionMenu
                mobile-sheet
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
          </div>
          <PaginationBar
            v-if="total > 0"
            prototype
            :current-page="page"
            :page-size="pageSize"
            :total="total"
            :page-size-options="[10, 20, 50, 100]"
            @prev="changePage(-1)"
            @next="changePage(1)"
            @update:page-size="changePageSize"
          />
        </template>
      </div>
    </div>
    <BaseModal
      :show="deleteTargets.length > 0"
      :title="t('lens.history.confirmTitle')"
      :icon="Trash2"
      :description-id="deleteDescriptionId"
      :close-on-backdrop="!deleting"
      confirmation
      @close="cancelDelete"
    >
      <p :id="deleteDescriptionId" class="confirmation-description">
        {{ t('lens.history.confirmDelete', { count: deleteTargets.length }) }}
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
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  AlertTriangle,
  Clock,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Share2,
  Trash2
} from '@lucide/vue'
import { deleteSession, listSessionHistory } from '@/api/lens'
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
const selected = ref([])
const search = ref('')
const timeRange = ref('all')
const statusFilter = ref('all')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(false)
const error = ref(false)
const errorStatus = ref(null)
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
async function load() {
  const request = ++generation
  loading.value = true
  error.value = false
  errorStatus.value = null
  selected.value = []
  try {
    const result = await listSessionHistory(
      props.assistantSlug,
      filterOptions()
    )
    if (request !== generation) return
    rows.value = result.results || []
    total.value = result.count || 0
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
    if (request === generation) loading.value = false
  }
}
function togglePage() {
  selected.value = allSelected.value ? [] : rows.value.map((row) => row.uuid)
}
function clearFilters() {
  search.value = ''
  timeRange.value = 'all'
  statusFilter.value = 'all'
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
function changePage(delta) {
  page.value += delta
  load()
}
function changePageSize(size) {
  pageSize.value = Number(size)
  page.value = 1
  load()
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
  await load()
}
watch(search, () => {
  clearTimeout(timer)
  generation += 1
  page.value = 1
  timer = setTimeout(load, 250)
})
watch([timeRange, statusFilter, () => props.assistantSlug], () => {
  clearTimeout(timer)
  page.value = 1
  load()
})
watch(() => props.shareRevision, load)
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
  --history-line: #e8e8ec;
  --history-line-strong: #dcdce1;
  --history-hover: #f1f1f4;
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
  --history-line: #2e3036;
  --history-line-strong: #3a3c44;
  --history-hover: #26272c;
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
@media (min-width: 821px) {
  .history-card-error {
    border-radius: 16px;
  }
}
.history-filters {
  flex-wrap: wrap;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--history-line);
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
  border-color: var(--sl-accent);
  background: var(--history-surface);
}
.history-search svg {
  flex: none;
  opacity: 0.6;
}
.history-search input {
  min-width: 0;
  width: 100%;
  background: transparent !important;
  outline: none;
  color: var(--history-ink);
  font-size: 12.5px;
}
.history-table input[type='checkbox'],
.history-mobile input[type='checkbox'] {
  width: 16px !important;
  height: 16px !important;
  appearance: none !important;
  border: 1px solid var(--history-line-strong) !important;
  border-radius: 4px;
  background: var(--history-surface) !important;
}
.history-table input[type='checkbox'] {
  width: 18px !important;
  height: 18px !important;
}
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
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft) !important;
  color: var(--sl-brand-strong) !important;
  font-weight: 600;
}
.history-delete {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: #c84335;
  font-size: 12px;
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
  background: var(--history-hover);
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
  line-height: 1.4;
}
.history-state p {
  max-width: 46ch;
  font-size: 12.5px;
  line-height: 1.65;
}
.history-empty-action {
  min-height: 36px;
  margin-top: 4px;
  padding: 0 18px;
  border: 1px solid var(--history-line-strong);
  border-radius: 999px;
  background: var(--history-surface);
  color: var(--history-ink);
  font-size: 12.5px;
  font-weight: 600;
}
.history-error-actions {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px;
}
.history-error-code {
  color: var(--history-muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
  line-height: 1;
}
.history-empty-action.history-new {
  border-color: transparent;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  color: white;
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
.history-table th {
  height: 40px;
  border-bottom: 1px solid var(--history-line);
  font-weight: 500;
}
.history-table td {
  height: 56px;
  border-top: 1px solid var(--history-hover);
}
.history-table th:not(.check),
.history-table td:not(.check) {
  padding: 0 8px;
  overflow-wrap: anywhere;
}
.history-table .check {
  padding-left: 16px;
}
.history-table td:last-child {
  padding-right: 16px;
  text-align: right;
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
  line-height: 1.45;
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
  background: var(--history-hover);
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
@media (hover: hover) and (pointer: fine) {
  .history-table
    tr:not(:hover):not(:focus-within)
    :deep(.row-action-menu:not(.row-action-menu-open)) {
    opacity: 0;
  }
}
.history-mobile {
  display: none;
}
@media (max-width: 820px) {
  .history-empty-action {
    min-height: 44px;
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
    padding: 10px 12px;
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
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 16px;
    border-bottom: 1px solid var(--history-line);
  }
  .history-mobile-main {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
    gap: 6px;
    text-align: left;
  }
  .history-mobile-main strong {
    overflow: hidden;
    color: var(--history-ink);
    font-size: 13px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .history-mobile-main span {
    color: var(--history-muted);
    font-size: 12px;
  }
}
</style>
