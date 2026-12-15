<template>
  <AdminLayout>
    <header class="admin-page-heading admin-page-heading--wrap-actions">
      <div class="admin-heading-copy">
        <h1>{{ t('automation.title') }}</h1>
        <p>{{ t('automation.description') }}</p>
      </div>
      <BaseButton v-if="canWrite" @click="open('create')">
        <Plus :size="14" aria-hidden="true" /> {{ t('automation.create') }}
      </BaseButton>
    </header>

    <section class="rounded-xl border border-line bg-surface">
      <form class="flex flex-wrap gap-2 px-4 py-3" @submit.prevent="search">
        <input
          v-model="query"
          type="search"
          class="automation-control w-full sm:max-w-xs"
          :aria-label="t('automation.search')"
          :placeholder="t('automation.search')"
        />
        <BaseSelect
          v-model="stateFilter"
          size="sm"
          :full-width="false"
          :aria-label="t('automation.status')"
          @change="search"
        >
          <option value="">{{ t('automation.allStates') }}</option>
          <option value="enabled">{{ t('automation.enabled') }}</option>
          <option value="paused">{{ t('automation.paused') }}</option>
        </BaseSelect>
        <BaseButton type="submit" size="sm" variant="outline">{{
          t('common.search')
        }}</BaseButton>
      </form>

      <div v-if="picked.length" class="flex items-center gap-2 px-4 pb-3">
        <BaseButton
          size="sm"
          variant="outline"
          :disabled="busy"
          @click="changeEnabled(picked, true)"
        >
          {{ t('automation.enableSelected') }}
        </BaseButton>
        <BaseButton
          size="sm"
          variant="outline"
          :disabled="busy"
          @click="changeEnabled(picked, false)"
        >
          {{ t('automation.pauseSelected') }}
        </BaseButton>
      </div>
      <p v-if="actionError" class="px-4 pb-3 text-red-700" role="alert">
        {{ t('automation.actionError') }}
      </p>
      <p
        v-if="loading"
        role="status"
        class="border-t border-line p-6 text-theme-muted"
      >
        {{ t('common.loading') }}
      </p>
      <div
        v-else-if="failed"
        role="alert"
        class="flex items-center gap-3 border-t border-line p-6"
      >
        {{ t('automation.loadError') }}
        <BaseButton variant="outline" size="sm" @click="load">{{
          t('automation.retry')
        }}</BaseButton>
      </div>
      <p
        v-else-if="!rows.length"
        class="border-t border-line p-6 text-theme-muted"
      >
        {{ t(searchTerm ? 'automation.noMatches' : 'automation.empty') }}
      </p>
      <div v-else class="overflow-x-auto">
        <table class="w-full min-w-[720px] text-left text-sm">
          <thead
            class="border-y border-line bg-surface-sunken text-theme-muted"
          >
            <tr>
              <th v-if="canWrite" scope="col" class="px-4">
                <input
                  type="checkbox"
                  :aria-label="t('automation.selectPage')"
                  :checked="
                    rows.length > 0 &&
                    rows.every((row) => picked.includes(row.uuid))
                  "
                  @change="
                    picked = $event.target.checked
                      ? rows.map((row) => row.uuid)
                      : []
                  "
                />
              </th>
              <th
                v-for="field in columns"
                :key="field"
                scope="col"
                class="px-4 py-3 font-medium"
              >
                {{ t(`automation.${field}`) }}
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-line">
            <tr
              v-for="row in rows"
              :key="row.uuid"
              class="hover:bg-surface-sunken"
            >
              <td v-if="canWrite" class="px-4">
                <input
                  v-model="picked"
                  type="checkbox"
                  :value="row.uuid"
                  :aria-label="row.name"
                />
              </td>
              <td class="px-4 py-3">
                <button
                  type="button"
                  class="text-left font-medium text-primary-600 hover:underline"
                  @click="open('view', row)"
                >
                  {{ row.name }}
                </button>
              </td>
              <td class="px-4 py-3">{{ row.assistant?.name || '—' }}</td>
              <td class="px-4 py-3">{{ audienceLabel(row) }}</td>
              <td class="px-4 py-3">{{ scheduleLabel(row.schedule) }}</td>
              <td class="px-4 py-3">
                <span class="rounded-full bg-surface-sunken px-2 py-1">{{
                  statusLabel(row)
                }}</span>
              </td>
              <td class="px-4 py-3 whitespace-nowrap">
                {{ taskTime(row, row.next_run_at) }}
              </td>
              <td class="px-4 py-3">
                <button
                  v-if="row.latest_scheduled"
                  type="button"
                  class="text-primary-600 hover:underline"
                  @click="open('view', row, 'runs')"
                >
                  {{ runLabel(row.latest_scheduled) }} ·
                  {{ taskTime(row, row.latest_scheduled.scheduled_at) }}
                </button>
                <span v-else>{{ t('automation.neverRun') }}</span>
              </td>
              <td class="px-4 py-3">
                <BaseButton
                  v-if="canWrite"
                  variant="outline"
                  size="sm"
                  :disabled="busy"
                  @click="changeEnabled([row.uuid], !row.enabled)"
                >
                  {{
                    t(row.enabled ? 'automation.pause' : 'automation.enable')
                  }}
                </BaseButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <PaginationBar
        v-if="!loading && !failed && rows.length"
        prototype
        numbered
        :current-page="page"
        :page-size="pageSize"
        :total="total"
        @update:current-page="goToPage"
        @update:page-size="resize"
      />
    </section>

    <BaseDrawer
      :show="mode === 'view'"
      :title="selected?.name"
      :subtitle="t('automation.title')"
      width="3xl"
      @close="close"
    >
      <template v-if="canWrite" #actions>
        <BaseButton variant="outline" size="sm" :disabled="busy" @click="trial">
          {{ t('automation.trial') }}
        </BaseButton>
        <BaseButton
          variant="outline"
          size="sm"
          @click="open('edit', selected)"
          >{{ t('common.edit') }}</BaseButton
        >
      </template>
      <template #tabs>
        <div
          class="flex gap-5 border-b border-line px-6"
          role="group"
          :aria-label="t('automation.details')"
        >
          <button
            v-for="section in ['overview', 'runs']"
            :key="section"
            type="button"
            :aria-pressed="tab === section"
            class="border-b-2 py-3 text-sm"
            :class="
              tab === section
                ? 'border-primary-600 text-primary-600'
                : 'border-transparent text-theme-muted'
            "
            @click="setTab(section)"
          >
            {{ t(`automation.${section}`) }}
          </button>
        </div>
      </template>
      <template v-if="selected">
        <dl v-if="tab === 'overview'" class="grid gap-5 text-sm sm:grid-cols-2">
          <div
            v-for="[field, value] in details"
            :key="field"
            :class="{ 'sm:col-span-2': field === 'instruction' }"
          >
            <dt class="mb-1 text-theme-muted">
              {{ t(`automation.${field}`) }}
            </dt>
            <dd class="whitespace-pre-wrap break-words">{{ value }}</dd>
          </div>
        </dl>
        <section v-else class="space-y-3 text-sm">
          <BaseButton
            variant="outline"
            size="sm"
            :disabled="historyLoading"
            @click="loadHistory()"
          >
            {{ t('automation.refresh') }}
          </BaseButton>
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
              <div class="flex flex-wrap items-center gap-x-4 gap-y-1">
                <strong
                  >{{ t(`automation.runKinds.${entry.kind}`) }} ·
                  {{ runLabel(entry) }}</strong
                >
                <span class="text-theme-muted">{{
                  taskTime(selected, entry.scheduled_at || entry.created_at)
                }}</span>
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
                class="text-primary-600 underline"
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
    </BaseDrawer>

    <AutomationEditor
      v-if="mode === 'create' || mode === 'edit'"
      :task="selected"
      @close="selected ? (mode = 'view') : close()"
      @saved="onSaved"
    />
  </AdminLayout>
</template>

<script setup>
import { Plus } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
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
import PaginationBar from '@/components/ui/PaginationBar.vue'
import { useUserStore } from '@/store/user'

import AutomationEditor from './AutomationEditor.vue'

const { t, locale } = useI18n()
const userStore = useUserStore()
const canWrite = computed(() => userStore.delegation?.mode !== 'readonly')
const columns = [
  'name',
  'assistant',
  'audience',
  'schedule',
  'status',
  'nextRun',
  'latestRun',
  'actions'
]
const picked = ref([])
const stateFilter = ref('')
const busy = ref(false)
const actionError = ref(false)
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
  return task.audience === 'group' && names.length
    ? `${label} · ${names.join(', ')}`
    : label
}

function scheduleLabel(schedule) {
  const rate =
    schedule.frequency === 'weekly'
      ? t(`automation.days.d${schedule.weekday}`)
      : t(`automation.frequencies.${schedule.frequency}`)
  const time =
    schedule.mode === 'hourly'
      ? t('automation.hourlySummary', schedule)
      : schedule.time
  return `${rate} · ${time} (${schedule.time_zone})`
}

const details = computed(() => [
  ['assistant', selected.value?.assistant?.name || '—'],
  ['status', statusLabel(selected.value)],
  ['nextRun', taskTime(selected.value, selected.value.next_run_at)],
  ['audience', audienceLabel(selected.value)],
  ['schedule', scheduleLabel(selected.value.schedule)],
  [
    'channels',
    selected.value.channels.map(({ name }) => name).join(', ') || '—'
  ],
  [
    'notifyRule',
    selected.value.channels.length
      ? t(`automation.rules.${selected.value.notify_rule}`)
      : '—'
  ],
  ['instruction', selected.value.instruction]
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
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: task.schedule.time_zone,
    dateStyle: 'short',
    timeStyle: 'short'
  }).format(new Date(value))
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

function retryDelivery(uuid) {
  const task = selected.value.uuid
  return action(async () => {
    await retryAutomationDelivery(task, uuid)
    if (selected.value?.uuid === task) await loadHistory()
  })
}

function close() {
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
.automation-control {
  @apply rounded-lg border border-line bg-surface px-3 py-2 text-sm text-theme focus:border-primary-500 focus:outline-none;
}
</style>
