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
          <Plus :size="15" aria-hidden="true" /> {{ t('lens.chat.newSession') }}
        </button>
      </div>
      <div class="history-card" :class="{ 'history-card-error': error }">
        <div
          v-if="hasActiveFilters || (!error && (loading || rows.length))"
          class="history-filters"
        >
          <label class="history-search">
            <Search :size="15" aria-hidden="true" />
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
                  <td class="history-title-cell">
                    <button
                      type="button"
                      class="history-title"
                      @click="$emit('open', row)"
                    >
                      <span class="history-icon"
                        ><MessageSquare :size="15" aria-hidden="true" /></span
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
      <p :id="deleteDescriptionId" class="history-confirm-description">
        {{ t('lens.history.confirmDelete', { count: deleteTargets.length }) }}
      </p>
      <template #footer
        ><div class="history-confirm-actions">
          <BaseButton
            variant="outline"
            :disabled="deleting"
            @click="cancelDelete"
            >{{ t('common.cancel') }}</BaseButton
          ><BaseButton
            variant="danger"
            :loading="deleting"
            @click="deleteSelected"
            >{{ t('common.delete') }}</BaseButton
          >
        </div></template
      >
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
.history-confirm-description {
  color: var(--sl-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}
.history-confirm-actions {
  display: flex;
  width: 100%;
  justify-content: flex-end;
  gap: 8px;
}
.history-confirm-actions :deep([data-ui-button]) {
  height: 34px;
  padding: 0 14px;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 600;
}
@media (max-width: 820px) {
  .history-confirm-actions {
    flex-direction: column-reverse;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .history-confirm-actions :deep([data-ui-button]) {
    min-height: 44px;
  }
}
.history-panel {
  flex: 1;
  min-height: 0;
  overflow: auto;
  background: var(--sl-bg-canvas);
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
  gap: 16px;
  margin-bottom: 12px;
}
.history-heading-text {
  align-items: baseline;
  gap: 4px 14px;
  flex-wrap: wrap;
}
.history-heading h1 {
  font-size: 20px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--sl-text-primary);
}
.history-heading p {
  font-size: 13px;
  color: var(--sl-text-muted);
}
.history-new {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 36px;
  padding: 0 18px;
  border-radius: 999px;
  background: linear-gradient(180deg, #7c99f8 0%, #6384f4 100%);
  color: white;
  font-size: 13px;
  white-space: nowrap;
}
.history-new:disabled {
  opacity: 0.5;
}
.history-card {
  overflow: hidden;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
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
  border-bottom: 1px solid var(--sl-border-default);
}
.history-search {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 280px;
  max-width: 100%;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-canvas);
  color: var(--sl-text-muted);
}
.history-search input {
  min-width: 0;
  width: 100%;
  background: transparent !important;
  outline: none;
  color: var(--sl-text-primary);
  font-size: 12px;
}
.history-table input[type='checkbox'],
.history-mobile input[type='checkbox'] {
  width: 16px !important;
  height: 16px !important;
  appearance: none !important;
  border: 1px solid var(--sl-form-border) !important;
  border-radius: 4px;
  background: var(--sl-form-bg) !important;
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
  height: 34px;
  padding: 0 14px;
  border: 1px dashed var(--sl-border-default);
  border-radius: 7px;
  background: var(--sl-bg-surface) !important;
  color: var(--sl-text-secondary) !important;
  font-size: 12px;
  font-weight: 500;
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
  color: var(--sl-text-muted);
  text-align: center;
}
.history-state-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-subtle);
}
.history-state-icon-error {
  background: #fdeceb;
  color: #d4503f;
}
:global(:root[data-theme='dark'] .history-state-icon-error) {
  background: rgb(242 128 111 / 0.14);
  color: #f2806f;
}
.history-state h2 {
  color: var(--sl-text-primary);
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
  border: 1px solid var(--sl-form-border);
  border-radius: 999px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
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
  color: var(--sl-text-subtle);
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
  color: #0f1530;
}
.history-table-wrap {
  overflow-x: auto;
}
.history-table {
  width: 100%;
  min-width: 620px;
  border-collapse: collapse;
  font-size: 13px;
  color: var(--sl-text-muted);
  text-align: left;
}
.history-table th {
  height: 40px;
  font-weight: 400;
}
.history-table td {
  height: 56px;
  border-top: 1px solid var(--sl-border-default);
  white-space: nowrap;
}
.history-table th:not(.check),
.history-table td:not(.check) {
  padding: 0 12px;
}
.history-table .check {
  width: 40px;
  padding-left: 16px;
}
.history-table input,
.history-mobile input {
  accent-color: #7388ed;
}
.history-title-cell {
  width: 60%;
  max-width: 420px;
}
.history-title {
  display: flex;
  align-items: center;
  gap: 12px;
  max-width: 100%;
  text-align: left;
  color: var(--sl-text-primary);
  font-weight: 600;
}
.history-title > span:last-child {
  overflow: hidden;
  text-overflow: ellipsis;
}
.history-icon {
  display: flex;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
}
.history-failed {
  padding: 4px 8px;
  border-radius: 5px;
  background: #fbece9;
  color: #bb4536;
  font-size: 12px;
}
.history-shared {
  display: inline-flex;
  height: 22px;
  align-items: center;
  padding: 0 10px;
  border-radius: 6px;
  background: #eff3ff;
  color: #4a68d8;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
:global(:root[data-theme='dark'] .history-shared) {
  background: rgb(132 157 247 / 0.15);
  color: #aebdfb;
}
.history-table :deep(.row-action-menu) {
  opacity: 0;
}
.history-table tr:hover :deep(.row-action-menu),
.history-table tr:focus-within :deep(.row-action-menu),
.history-table :deep(.row-action-menu-open) {
  opacity: 1;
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
  }
  .history-heading-text {
    gap: 3px;
    align-items: flex-start;
    flex-direction: column;
  }
  .history-heading h1 {
    font-size: 17px;
  }
  .history-heading > .history-new {
    width: 100%;
    justify-content: center;
    height: 40px;
  }
  .history-search {
    width: 100%;
    height: 40px;
  }
  .history-select :deep(button[role='combobox']) {
    height: 40px;
  }
  .history-table-wrap {
    display: none;
  }
  .history-mobile {
    display: block;
  }
  .history-mobile :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }
  .history-mobile-row {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 16px;
    border-bottom: 1px solid var(--sl-border-default);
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
    color: var(--sl-text-primary);
    font-size: 13px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .history-mobile-main span {
    color: var(--sl-text-muted);
    font-size: 12px;
  }
}
</style>
