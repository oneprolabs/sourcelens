<template>
  <AdminLayout>
    <section class="admin-list-page" :aria-label="t('automation.title')">
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('automation.title') }}
            <span v-if="!loading && !failed" class="admin-heading-count">{{
              total
            }}</span>
          </h1>
          <p>{{ t('automation.description') }}</p>
        </div>
        <BaseButton v-if="canWrite" @click="open('create')">
          <Plus :size="14" aria-hidden="true" /> {{ t('automation.create') }}
        </BaseButton>
      </header>

      <div class="admin-list-panel">
        <form
          class="admin-list-toolbar automation-list-toolbar"
          @submit.prevent="search"
        >
          <div class="admin-toolbar-search platform-list-search">
            <Search :size="14" aria-hidden="true" />
            <input
              ref="searchField"
              v-model.trim="query"
              type="search"
              :aria-label="t('automation.search')"
              :placeholder="t('automation.search')"
            />
            <button
              v-if="query"
              type="button"
              class="platform-list-search-clear"
              :aria-label="t('lensAdmin.datasourceSearch.clear')"
              @click="clearSearch"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
          <BaseSelect
            v-model="stateFilter"
            class="admin-filter-chip"
            :class="{ 'is-set': stateFilter }"
            :full-width="false"
            filter-menu
            :aria-label="t('automation.status')"
            @update:model-value="search"
          >
            <template #selected="{ option }">
              <span class="admin-filter-label">
                <Plus v-if="!stateFilter" :size="12" aria-hidden="true" />
                {{ option?.label }}
              </span>
            </template>
            <option value="">{{ t('automation.allStates') }}</option>
            <option value="enabled">{{ t('automation.enabled') }}</option>
            <option value="paused">{{ t('automation.paused') }}</option>
          </BaseSelect>
        </form>
        <div
          v-if="canWrite && picked.length"
          class="admin-bulk-toolbar admin-record-bulk-toolbar"
        >
          <div class="admin-record-bulk-count">
            <BaseButton
              variant="ghost"
              class="admin-record-bulk-clear"
              :aria-label="t('common.clearSelection')"
              :title="t('common.clearSelection')"
              @click="picked = []"
            >
              <X :size="14" aria-hidden="true" />
            </BaseButton>
            <span role="status">{{
              t('common.selectedCount', { count: picked.length })
            }}</span>
          </div>
          <span class="admin-record-bulk-separator" aria-hidden="true" />
          <BaseButton
            variant="outline"
            :disabled="busy"
            @click="changeEnabled(picked, true)"
          >
            <Play :size="13" aria-hidden="true" />
            {{ t('automation.enableSelected') }}
          </BaseButton>
          <BaseButton
            variant="outline"
            :disabled="busy"
            @click="changeEnabled(picked, false)"
          >
            <Pause :size="13" aria-hidden="true" />
            {{ t('automation.pauseSelected') }}
          </BaseButton>
        </div>
        <p
          v-if="actionError && mode !== 'view'"
          class="px-4 pb-3 text-red-700"
          role="alert"
        >
          {{ t('automation.actionError') }}
        </p>
        <p v-if="loading" role="status" class="p-6 text-theme-muted">
          {{ t('common.loading') }}
        </p>
        <div
          v-else-if="failed"
          role="alert"
          class="flex flex-wrap items-center gap-3 p-6"
        >
          {{ t('automation.loadError') }}
          <BaseButton variant="outline" size="sm" @click="load">{{
            t('automation.retry')
          }}</BaseButton>
        </div>
        <p v-else-if="!rows.length" class="p-6 text-theme-muted">
          {{ t(searchTerm ? 'automation.noMatches' : 'automation.empty') }}
        </p>
        <div v-else-if="!isMobile" class="admin-list-table">
          <table class="automation-task-table w-full divide-y divide-line">
            <colgroup v-if="canWrite">
              <col class="w-11" />
              <col :span="columns.length" />
            </colgroup>
            <thead>
              <tr>
                <th v-if="canWrite" scope="col">
                  <input
                    type="checkbox"
                    class="admin-record-checkbox"
                    :aria-label="t('automation.selectPage')"
                    :checked="picked.length === rows.length"
                    :indeterminate="
                      picked.length > 0 && picked.length < rows.length
                    "
                    @change="selectPage($event.target.checked)"
                  />
                </th>
                <th v-for="field in columns" :key="field" scope="col">
                  {{ t(`automation.${field}`) }}
                </th>
              </tr>
            </thead>
            <tbody class="divide-y divide-line bg-surface">
              <tr
                v-for="row in rows"
                :key="row.uuid"
                :class="{ selected: picked.includes(row.uuid) }"
              >
                <td v-if="canWrite">
                  <input
                    type="checkbox"
                    class="admin-record-checkbox"
                    :checked="picked.includes(row.uuid)"
                    :aria-label="t('common.selectRow', { name: row.name })"
                    @change="toggleSelected(row.uuid, $event.target.checked)"
                  />
                </td>
                <th scope="row" class="automation-task-name">
                  <button
                    type="button"
                    aria-haspopup="dialog"
                    @click="open('view', row)"
                  >
                    {{ row.name }}
                  </button>
                </th>
                <td>{{ row.assistant?.name || '—' }}</td>
                <td>{{ audienceLabel(row) }}</td>
                <td>{{ scheduleLabel(row.schedule) }}</td>
                <td>
                  <button
                    v-if="canWrite"
                    type="button"
                    role="switch"
                    class="automation-plan-switch"
                    :aria-label="
                      t('automation.scheduleSwitch', { name: row.name })
                    "
                    :aria-checked="row.enabled"
                    :disabled="busy"
                    @click="changeEnabled([row.uuid], !row.enabled)"
                  >
                    <span class="automation-switch-track" aria-hidden="true" />
                    {{ statusLabel(row) }}
                  </button>
                  <span v-else>{{ statusLabel(row) }}</span>
                </td>
                <td class="tabular-nums">
                  {{ taskTime(row, row.next_run_at) }}
                </td>
                <td>
                  <button
                    v-if="row.latest_scheduled"
                    type="button"
                    class="automation-latest-run"
                    aria-haspopup="dialog"
                    :aria-label="
                      t('automation.openHistory', { name: row.name })
                    "
                    @click="open('view', row, 'runs')"
                  >
                    <span
                      class="automation-run-status"
                      :data-status="row.latest_scheduled.state.status"
                    >
                      {{ runLabel(row.latest_scheduled) }}
                    </span>
                    <span class="automation-run-time tabular-nums">
                      {{ taskTime(row, row.latest_scheduled.scheduled_at) }}
                    </span>
                  </button>
                  <span v-else class="text-theme-muted">{{
                    t('automation.neverRun')
                  }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="admin-list-table">
          <div class="admin-record-mobile-list automation-cards">
            <label
              v-if="canWrite"
              class="flex min-h-11 cursor-pointer items-center gap-3 text-sm font-medium text-ink-700"
            >
              <input
                type="checkbox"
                class="admin-record-checkbox"
                :checked="picked.length === rows.length"
                :indeterminate="
                  picked.length > 0 && picked.length < rows.length
                "
                @change="selectPage($event.target.checked)"
              />
              {{ t('automation.selectPage') }}
            </label>
            <ul role="list">
              <li
                v-for="row in rows"
                :key="row.uuid"
                class="automation-card"
                :class="{ 'is-selected': picked.includes(row.uuid) }"
              >
                <div class="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    class="admin-group-card-heading automation-card-heading"
                    aria-haspopup="dialog"
                    @click="open('view', row)"
                  >
                    <span class="admin-group-thumb" aria-hidden="true">
                      <CalendarClock :size="18" />
                    </span>
                    <strong class="min-w-0 [overflow-wrap:anywhere]">{{
                      row.name
                    }}</strong>
                  </button>
                  <button
                    v-if="canWrite"
                    type="button"
                    role="switch"
                    class="automation-plan-switch"
                    :aria-label="
                      t('automation.scheduleSwitch', { name: row.name })
                    "
                    :aria-checked="row.enabled"
                    :disabled="busy"
                    @click="changeEnabled([row.uuid], !row.enabled)"
                  >
                    <span class="automation-switch-track" aria-hidden="true" />
                    {{ statusLabel(row) }}
                  </button>
                  <span v-else class="automation-card-status">{{
                    statusLabel(row)
                  }}</span>
                </div>
                <dl>
                  <div
                    v-for="[field, value] in cardFields(row)"
                    :key="field"
                    class="admin-group-card-meta"
                  >
                    <dt>{{ t(`automation.${field}`) }}</dt>
                    <dd class="min-w-0 [overflow-wrap:anywhere]">
                      {{ value }}
                    </dd>
                  </div>
                </dl>
                <div class="automation-card-actions">
                  <label v-if="canWrite" class="automation-card-check">
                    <input
                      type="checkbox"
                      class="admin-record-checkbox"
                      :checked="picked.includes(row.uuid)"
                      :aria-label="t('common.selectRow', { name: row.name })"
                      @change="toggleSelected(row.uuid, $event.target.checked)"
                    />
                  </label>
                  <button
                    v-if="row.latest_scheduled"
                    type="button"
                    class="automation-latest-run"
                    aria-haspopup="dialog"
                    :aria-label="
                      t('automation.openHistory', { name: row.name })
                    "
                    @click="open('view', row, 'runs')"
                  >
                    <span
                      class="automation-run-status"
                      :data-status="row.latest_scheduled.state.status"
                      >{{ runLabel(row.latest_scheduled) }}</span
                    >
                    <span class="automation-run-time tabular-nums">
                      {{ taskTime(row, row.latest_scheduled.scheduled_at) }}
                    </span>
                    <ChevronRight :size="14" aria-hidden="true" />
                  </button>
                  <span v-else class="text-theme-muted">{{
                    t('automation.neverRun')
                  }}</span>
                </div>
              </li>
            </ul>
          </div>
        </div>
        <PaginationBar
          v-if="!loading && !failed"
          prototype
          numbered
          class="admin-list-pagination"
          :current-page="page"
          :page-size="pageSize"
          :total="total"
          @update:current-page="goToPage"
          @update:page-size="resize"
        />
      </div>
    </section>

    <BaseDrawer
      :show="mode === 'view'"
      :title="selected?.name"
      :subtitle="
        selected
          ? `${selected.assistant?.name || '—'} · ${statusLabel(selected)}`
          : ''
      "
      width="5xl"
      panel-class="admin-record-drawer"
      @close="close"
    >
      <template #tabs>
        <div
          class="admin-record-tabs"
          role="group"
          :aria-label="t('automation.details')"
        >
          <button
            v-for="section in ['overview', 'runs']"
            :key="section"
            type="button"
            :aria-pressed="tab === section"
            @click="setTab(section)"
          >
            {{ t(`automation.${section}`) }}
          </button>
        </div>
      </template>
      <template v-if="selected">
        <p v-if="actionError" class="mb-3 text-sm text-red-700" role="alert">
          {{ t('automation.actionError') }}
        </p>
        <section v-if="tab === 'overview'" class="automation-overview">
          <h2 class="break-words text-base font-semibold">
            {{ t('automation.configuration') }}
          </h2>
          <p class="mt-1 text-sm text-theme-secondary">
            {{ scheduleLabel(selected.schedule) }} ·
            {{ selected.schedule.time_zone }}
          </p>
          <dl class="automation-task-meta my-4 text-sm">
            <div v-for="[field, value] in details" :key="field">
              <dt>{{ t(`automation.${field}`) }}</dt>
              <dd class="break-words">{{ value }}</dd>
            </div>
          </dl>
          <p
            class="whitespace-pre-wrap break-words rounded-lg border border-line p-3 text-sm leading-relaxed"
          >
            {{ selected.instruction }}
          </p>
        </section>
        <section v-else class="space-y-3 text-sm">
          <div class="flex flex-wrap gap-2">
            <BaseButton
              variant="outline"
              size="sm"
              :disabled="historyLoading"
              @click="loadHistory()"
            >
              {{ t('automation.refresh') }}
            </BaseButton>
            <BaseButton
              v-if="canWrite"
              size="sm"
              :disabled="busy"
              @click="openBackfill()"
            >
              {{ t('automation.backfill') }}
            </BaseButton>
          </div>
          <form
            v-if="canWrite && backfillOpen"
            class="space-y-3 rounded-lg border border-line p-3"
            @submit.prevent="submitBackfill"
          >
            <p v-if="backfillEntry">
              {{ t('automation.backfillSlot') }}:
              {{ taskTime(selected, backfillEntry.scheduled_at) }}
            </p>
            <label v-else class="flex flex-wrap items-center gap-2">
              <span
                >{{ t('automation.backfillSlot') }} ({{
                  selected.schedule.time_zone
                }})</span
              >
              <input
                v-model="backfillTime"
                type="datetime-local"
                required
                class="rounded-md border border-line bg-panel px-2 py-1"
              />
            </label>
            <p class="text-theme-muted">{{ t('automation.backfillHint') }}</p>
            <p v-if="backfillError" class="text-danger-600" role="alert">
              {{ backfillError }}
            </p>
            <div class="flex gap-2">
              <BaseButton size="sm" type="submit" :disabled="busy">
                {{ t('automation.backfill') }}
              </BaseButton>
              <BaseButton
                size="sm"
                variant="outline"
                :disabled="busy"
                @click="backfillOpen = false"
              >
                {{ t('common.cancel') }}
              </BaseButton>
            </div>
          </form>
          <p v-if="historyLoading" role="status">{{ t('common.loading') }}</p>
          <p v-else-if="historyError || actionError" role="alert">
            {{ t('automation.actionError') }}
          </p>
          <p v-else-if="!history.length" class="text-theme-muted">
            {{ t('automation.neverRun') }}
          </p>
          <ul v-else class="divide-y divide-line rounded-lg border border-line">
            <li
              v-for="entry in history"
              :key="entry.uuid"
              class="space-y-1 px-4 py-3"
            >
              <div
                class="automation-history-meta flex flex-wrap items-center gap-x-4 gap-y-1"
              >
                <strong
                  >{{ t(`automation.runKinds.${entry.kind}`) }} ·
                  {{ runLabel(entry) }}</strong
                >
                <span class="text-theme-muted">{{
                  taskTime(selected, entry.scheduled_at || entry.created_at)
                }}</span>
                <BaseButton
                  v-if="canWrite && entry.can_backfill"
                  variant="outline"
                  size="sm"
                  :disabled="busy"
                  @click="openBackfill(entry)"
                >
                  {{ t('automation.backfill') }}
                </BaseButton>
                <BaseButton
                  v-if="canWrite && entry.can_delete"
                  class="ml-auto"
                  variant="danger-outline"
                  size="sm"
                  :disabled="busy"
                  @click="askDeleteRun(entry)"
                >
                  {{ t('automation.deleteRun') }}
                </BaseButton>
              </div>
              <p v-if="entry.state.reason" class="text-theme-muted">
                {{
                  t(
                    `automation.reasons.${entry.state.reason}`,
                    t('automation.runProblem')
                  )
                }}
              </p>
              <RouterLink
                v-if="entry.run_uuid"
                class="automation-run-link text-primary-600 underline"
                :to="{
                  name: 'LensRunObservation',
                  query: { run: entry.run_uuid }
                }"
              >
                {{ t('automation.viewRun') }}
              </RouterLink>
              <p v-if="entry.summary" class="whitespace-pre-wrap break-words">
                {{ entry.summary }}
              </p>
              <ul
                v-if="entry.deliveries?.length"
                class="space-y-1 pt-1 text-theme-muted"
              >
                <li
                  v-for="delivery in entry.deliveries"
                  :key="delivery.uuid"
                  class="flex flex-wrap items-center gap-2"
                >
                  {{ delivery.channel_name }} ·
                  {{ t(`automation.deliveryStates.${delivery.status}`) }}
                  <span v-if="delivery.reason"
                    >({{
                      t(
                        `automation.deliveryReasons.${delivery.reason}`,
                        delivery.reason
                      )
                    }})</span
                  >
                  <BaseButton
                    v-if="canWrite && delivery.status === 'failed'"
                    variant="outline"
                    size="sm"
                    :disabled="busy"
                    @click="retryDelivery(delivery.uuid)"
                    >{{ t('automation.retry') }}</BaseButton
                  >
                </li>
              </ul>
            </li>
          </ul>
          <PaginationBar
            v-if="historyTotal > 20"
            :current-page="historyPage"
            :page-size="20"
            :total="historyTotal"
            @update:current-page="loadHistory"
          />
        </section>
      </template>
      <template v-if="canWrite && selected" #footer>
        <div class="admin-record-actions">
          <BaseButton size="sm" @click="open('edit', selected)">
            {{ t('common.edit') }}
          </BaseButton>
          <template v-if="tab === 'overview'">
            <BaseButton
              size="sm"
              variant="outline"
              :disabled="busy"
              @click="trial"
            >
              {{ t('automation.trial') }}
            </BaseButton>
            <BaseButton
              size="sm"
              variant="outline"
              :disabled="busy"
              @click="changeEnabled([selected.uuid], !selected.enabled)"
            >
              {{
                t(selected.enabled ? 'automation.pause' : 'automation.enable')
              }}
            </BaseButton>
          </template>
        </div>
      </template>
    </BaseDrawer>

    <AutomationEditor
      v-if="mode === 'create' || mode === 'edit'"
      :task="selected"
      @close="selected ? (mode = 'view') : close()"
      @saved="onSaved"
    />
    <ConfirmDeleteModal
      :show="canWrite && Boolean(deleteRunTarget)"
      :title="t('automation.deleteRunTitle')"
      :message="t('automation.deleteRunMessage')"
      :name="deleteRunTarget?.label"
      :loading="deletingRun"
      @confirm="confirmDeleteRun"
      @cancel="clearDeleteRun"
    >
      <p v-if="deleteRunError" class="text-sm text-danger-600" role="alert">
        {{ t(`automation.${deleteRunError}`) }}
      </p>
    </ConfirmDeleteModal>
  </AdminLayout>
</template>

<script setup>
import {
  CalendarClock,
  ChevronRight,
  Pause,
  Play,
  Plus,
  Search,
  X
} from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  backfillAutomation,
  deleteAutomationRun,
  getAutomationTask,
  listAutomationRuns,
  listAutomationTasks,
  retryAutomationDelivery,
  setAutomationsEnabled,
  trialAutomation
} from '@/api/automations'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import ConfirmDeleteModal from '@/components/ui/ConfirmDeleteModal.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { useUserStore } from '@/store/user'

import AutomationEditor from './AutomationEditor.vue'

const { t, locale } = useI18n()
const userStore = useUserStore()
const canWrite = computed(() => userStore.delegation?.mode !== 'readonly')
const { isMobile } = useIsMobile(821)
const columns = [
  'name',
  'assistant',
  'audience',
  'schedule',
  'planStatus',
  'nextRun',
  'latestRun'
]
const picked = ref([])
const stateFilter = ref('')
const busy = ref(false)
const actionError = ref(false)
const backfillOpen = ref(false)
const backfillEntry = ref(null)
const backfillTime = ref('')
const backfillError = ref('')
const deleteRunTarget = ref(null)
const deletingRun = ref(false)
const deleteRunError = ref('')
const history = ref([])
const historyPage = ref(1)
const historyTotal = ref(0)
const historyLoading = ref(false)
const historyError = ref(false)
let historyRequest = 0
const rows = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const searchField = ref(null)
const query = ref('')
const searchTerm = ref('')
const loading = ref(false)
const failed = ref(false)
const mode = ref('')
const selected = ref(null)
const tab = ref('overview')
let request = 0

function audienceLabel(task) {
  const label = t(`automation.audiences.${task.audience}`)
  const names = task.groups.map(({ name }) => name)
  const separator = locale.value === 'zh-CN' ? '、' : ', '
  return task.audience === 'group' && names.length
    ? `${label} · ${names.join(separator)}`
    : label
}

function scheduleLabel(schedule) {
  const rate =
    schedule.frequency === 'weekly'
      ? t('automation.weeklyDay', {
          day: t(`automation.days.d${schedule.weekday}`)
        })
      : t(`automation.frequencies.${schedule.frequency}`)
  const time =
    schedule.mode === 'hourly'
      ? t('automation.hourlySummary', schedule)
      : schedule.time
  return `${rate} ${time}`
}

const details = computed(() => [
  ['assistant', selected.value?.assistant?.name || '—'],
  ['audience', audienceLabel(selected.value)],
  ['nextRun', taskTime(selected.value, selected.value.next_run_at)],
  [
    'channels',
    selected.value.channels.map(({ name }) => name).join(', ') || '—'
  ],
  [
    'notifyRule',
    selected.value.channels.length
      ? t(`automation.rules.${selected.value.notify_rule}`)
      : '—'
  ]
])

async function load() {
  const id = ++request
  loading.value = true
  failed.value = false
  try {
    const result = await listAutomationTasks({
      page: page.value,
      page_size: pageSize.value,
      state: stateFilter.value,
      search: searchTerm.value
    })
    if (id !== request) return
    rows.value = result.results
    total.value = result.count
  } catch {
    if (id === request) failed.value = true
  } finally {
    if (id === request) loading.value = false
  }
}

function search() {
  searchTerm.value = query.value
  goToPage(1)
}

function clearSearch() {
  query.value = ''
  search()
  searchField.value?.focus()
}

watch(query, (_, __, onCleanup) => {
  const timer = setTimeout(() => {
    if (query.value !== searchTerm.value) search()
  }, 250)
  onCleanup(() => clearTimeout(timer))
})

function toggleSelected(uuid, checked) {
  picked.value = checked
    ? [...picked.value, uuid]
    : picked.value.filter((id) => id !== uuid)
}

function selectPage(checked) {
  picked.value = checked ? rows.value.map((row) => row.uuid) : []
}

function cardFields(row) {
  return [
    ['assistant', row.assistant?.name || '—'],
    ['schedule', scheduleLabel(row.schedule)],
    ['nextRun', taskTime(row, row.next_run_at)],
    ['audience', audienceLabel(row)]
  ]
}

function goToPage(number) {
  picked.value = []
  page.value = number
  load()
}

function resize(size) {
  pageSize.value = size
  goToPage(1)
}

function open(next, task = null, section = 'overview') {
  clearDeleteRun()
  backfillOpen.value = false
  selected.value = task
  history.value = []
  historyTotal.value = 0
  historyRequest++
  mode.value = next
  setTab(section)
}

function statusLabel(task) {
  return t(task.enabled ? 'automation.enabled' : 'automation.paused')
}

function runLabel(entry) {
  return t(`automation.runStates.${entry.state.status}`)
}

function taskTime(task, value) {
  if (!value) return '—'
  const formatter = new Intl.DateTimeFormat(locale.value, {
    timeZone: task.schedule.time_zone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23'
  })
  if (locale.value !== 'zh-CN') return formatter.format(new Date(value))
  const parts = Object.fromEntries(
    formatter
      .formatToParts(new Date(value))
      .map(({ type, value }) => [type, value])
  )
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`
}

function setTab(section) {
  tab.value = section
  if (section === 'runs') loadHistory(1)
}

async function loadHistory(number = historyPage.value) {
  const id = ++historyRequest
  historyPage.value = number
  historyLoading.value = true
  historyError.value = false
  try {
    const result = await listAutomationRuns(selected.value.uuid, {
      page: number,
      page_size: 20
    })
    if (id !== historyRequest) return
    history.value = result.results
    historyTotal.value = result.count
  } catch {
    if (id === historyRequest) historyError.value = true
  } finally {
    if (id === historyRequest) historyLoading.value = false
  }
}

async function action(operation) {
  busy.value = true
  actionError.value = false
  try {
    await operation()
  } catch {
    actionError.value = true
  } finally {
    busy.value = false
  }
}

function changeEnabled(ids, enabled) {
  return action(async () => {
    await setAutomationsEnabled(ids, enabled)
    picked.value = []
    await load()
    if (selected.value && ids.includes(selected.value.uuid)) {
      selected.value = await getAutomationTask(selected.value.uuid)
    }
  })
}

function trial() {
  const uuid = selected.value.uuid
  return action(async () => {
    await trialAutomation(uuid)
    if (selected.value?.uuid === uuid) setTab('runs')
  })
}

function openBackfill(entry = null) {
  backfillEntry.value = entry
  backfillTime.value = ''
  backfillError.value = ''
  backfillOpen.value = true
}

async function submitBackfill() {
  if (!canWrite.value || busy.value) return
  const uuid = selected.value.uuid
  const [date, clockTime] = backfillTime.value.split('T')
  const slot = backfillEntry.value
    ? { execution_uuid: backfillEntry.value.uuid }
    : { date, clock_time: clockTime }
  busy.value = true
  actionError.value = false
  backfillError.value = ''
  try {
    await backfillAutomation(uuid, slot)
    if (selected.value?.uuid === uuid) {
      backfillOpen.value = false
      await loadHistory(1)
    }
  } catch (error) {
    if (selected.value?.uuid !== uuid) return
    const code = error.response?.data?.code
    backfillError.value = t(
      `automation.reasons.${code}`,
      t('automation.actionError')
    )
  } finally {
    busy.value = false
  }
}

function retryDelivery(uuid) {
  const task = selected.value.uuid
  return action(async () => {
    await retryAutomationDelivery(task, uuid)
    if (selected.value?.uuid === task) await loadHistory()
  })
}

function askDeleteRun(entry) {
  if (!canWrite.value || !entry.can_delete || busy.value) return
  deleteRunError.value = ''
  const task = selected.value
  const time = taskTime(task, entry.scheduled_at || entry.created_at)
  deleteRunTarget.value = {
    taskUuid: task.uuid,
    executionUuid: entry.uuid,
    label: `${task.name} · ${time}`
  }
}

function clearDeleteRun() {
  deleteRunTarget.value = null
  deleteRunError.value = ''
}

async function confirmDeleteRun() {
  if (!canWrite.value || !deleteRunTarget.value || deletingRun.value) return
  const target = deleteRunTarget.value
  deletingRun.value = true
  deleteRunError.value = ''
  try {
    await deleteAutomationRun(target.taskUuid, target.executionUuid)
    if (deleteRunTarget.value === target) clearDeleteRun()
    await Promise.all([
      load(),
      selected.value?.uuid === target.taskUuid && tab.value === 'runs'
        ? loadHistory(
            Math.max(1, historyPage.value - Number(history.value.length === 1))
          )
        : undefined
    ])
  } catch (error) {
    if (deleteRunTarget.value !== target) return
    deleteRunError.value =
      error.response?.data?.code === 'AUTOMATION_DELETE_ACTIVE'
        ? 'deleteRunActive'
        : 'deleteRunError'
  } finally {
    deletingRun.value = false
  }
}

function close() {
  actionError.value = false
  open('')
}

function onSaved(task) {
  const created = mode.value === 'create'
  open('view', task)
  if (created) {
    query.value = ''
    search()
  } else {
    load()
  }
}

onMounted(load)
</script>

<style scoped>
.automation-overview {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  padding: 1rem;
}
.admin-list-panel .automation-task-table {
  min-width: 680px;
}
.automation-task-table :is(th, td) {
  overflow-wrap: anywhere;
}
.automation-task-table tbody .automation-task-name {
  color: var(--sl-text-primary);
  font-weight: 600;
}
.automation-task-name button {
  text-align: start;
}
.automation-task-name button:hover,
.automation-latest-run:hover {
  text-decoration: underline;
}
.automation-task-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.automation-task-table tbody tr.selected > * {
  background: var(--sl-brand-soft);
}
.automation-task-table tbody tr.selected > :first-child {
  box-shadow: inset 2px 0 var(--sl-accent);
}
.automation-plan-switch {
  display: inline-flex;
  min-height: 32px;
  align-items: center;
  gap: 0.4rem;
  color: var(--sl-text-secondary);
  white-space: nowrap;
}
.automation-switch-track {
  position: relative;
  flex: none;
  width: 24px;
  height: 14px;
  border-radius: 999px;
  background: var(--sl-border-strong);
}
.automation-switch-track::before {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: white;
  content: '';
}
.automation-plan-switch[aria-checked='true'] .automation-switch-track {
  background: var(--sl-brand-strong);
}
.automation-plan-switch[aria-checked='true'] .automation-switch-track::before {
  transform: translateX(10px);
}
.automation-plan-switch:disabled {
  opacity: 0.5;
}
.automation-task-table button.automation-latest-run {
  display: grid;
  gap: 0.15rem;
  color: var(--sl-text-primary);
}
.automation-run-status {
  font-weight: 600;
}
.automation-run-status[data-status='failed'] {
  @apply text-danger-700;
}
.automation-run-status[data-status='skipped'],
.automation-run-time {
  color: var(--sl-text-muted);
}
.automation-run-time {
  font-size: 0.75rem;
}

.automation-task-meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(8.5rem, 1fr));
  gap: 0.75rem;
}
.automation-task-meta dt {
  margin-bottom: 0.2rem;
  font-size: 0.75rem;
  color: var(--sl-text-muted);
}
@media (max-width: 820px) {
  .automation-list-toolbar .admin-toolbar-search {
    height: 36px;
  }
  .automation-card {
    border-top: 1px solid var(--sl-border-default);
    padding: 12px 14px;
  }
  .automation-card.is-selected {
    background: var(--sl-brand-soft);
  }
  .automation-card-heading {
    flex: 1;
    min-width: 0;
    width: auto;
    min-height: 2.75rem;
    font-size: 0.875rem;
  }
  .automation-cards .automation-plan-switch,
  .automation-card-status {
    flex: none;
    font-size: 0.8125rem;
  }
  .automation-card-status {
    display: flex;
    min-height: 2.75rem;
    align-items: center;
    color: var(--sl-text-secondary);
  }
  .automation-card-check {
    display: flex;
    min-height: 2.75rem;
    align-items: center;
    gap: 0.5rem;
    cursor: pointer;
  }
  .automation-card-check {
    flex: none;
    justify-content: center;
    width: 2.75rem;
    margin-inline: -0.5rem auto;
  }
  .automation-cards .admin-group-card-meta + .admin-group-card-meta {
    padding-top: 0.25rem;
  }
  .automation-cards .admin-group-card-meta dt {
    width: 5.5rem;
    overflow-wrap: anywhere;
  }
  .automation-card-actions {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 0.75rem;
    margin-top: 0.5rem;
    border-top: 1px solid var(--sl-border-soft);
    font-size: 0.8125rem;
  }
  .automation-card-actions .automation-latest-run {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    column-gap: 0.375rem;
    text-align: end;
  }
  .automation-card-actions .automation-latest-run svg {
    grid-area: 1 / 2 / span 2;
    color: var(--sl-text-muted);
  }
  .automation-card-actions > span {
    padding-block: 0.625rem;
  }
  .automation-history-meta {
    justify-content: space-between;
    font-variant-numeric: tabular-nums;
  }
  .automation-run-link {
    display: inline-flex;
    align-items: center;
  }
}
</style>
