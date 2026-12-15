<template>
  <div class="reports-workspace bg-surface text-theme">
    <aside class="report-sidebar border-line bg-surface">
      <RouterLink :to="{ name: 'Dashboard' }" class="block py-2">
        <BrandLogo variant="wordmark" />
      </RouterLink>
      <WorkspaceMode reports />
      <input
        v-model.trim="search"
        class="filter-search"
        type="search"
        :placeholder="t('reportCalendar.search')"
        :aria-label="t('reportCalendar.search')"
      />
      <div class="flex flex-wrap gap-2 py-2 text-xs">
        <button type="button" @click="selectMatches(false)">
          {{ t('reportCalendar.all') }}
        </button>
        <button type="button" @click="selectMatches(true)">
          {{ t('reportCalendar.invert') }}
        </button>
        <button type="button" @click="selected = []">
          {{ t('reportCalendar.clear') }}
        </button>
      </div>
      <div class="filter-items">
        <label
          v-for="task in matchedTasks"
          :key="task.uuid"
          class="flex items-start gap-2 py-1.5 text-sm"
        >
          <input
            v-model="selected"
            type="checkbox"
            :value="task.uuid"
            :style="{ accentColor: reportColor(task.uuid) }"
            class="mt-1"
          />
          <span class="break-words">{{ task.name }}</span>
        </label>
        <p
          v-if="!matchedTasks.length && !loading"
          class="py-3 text-sm text-theme-muted"
        >
          {{ t('reportCalendar.noTasks') }}
        </p>
      </div>
    </aside>
    <main class="calendar-main">
      <header class="calendar-heading">
        <h1 class="text-xl font-semibold">{{ t('reportCalendar.title') }}</h1>
        <div class="flex items-center gap-2">
          <BaseButton
            variant="outline"
            size="sm"
            :aria-label="t('reportCalendar.previous')"
            :disabled="loading || !month"
            @click="move(-1)"
          >
            <ChevronLeft :size="16" aria-hidden="true" />
          </BaseButton>
          <span
            class="min-w-28 text-center text-sm font-medium"
            aria-live="polite"
            >{{ monthLabel }}</span
          >
          <BaseButton
            variant="outline"
            size="sm"
            :aria-label="t('reportCalendar.next')"
            :disabled="loading || !month"
            @click="move(1)"
          >
            <ChevronRight :size="16" aria-hidden="true" />
          </BaseButton>
        </div>
      </header>
      <p v-if="error" role="alert" class="mt-4 text-red-700">
        {{ t('reportCalendar.error') }}
        <button type="button" class="underline" @click="load()">
          {{ t('reportCalendar.retry') }}
        </button>
      </p>
      <p v-if="loading" role="status" class="py-2 text-sm text-theme-muted">
        {{ t('common.loading') }}
      </p>
      <div v-if="month" class="calendar-scroll">
        <div class="calendar-grid border-line" :aria-label="monthLabel">
          <div
            v-for="label in weekdays"
            :key="label"
            class="weekday bg-surface-sunken"
          >
            {{ label }}
          </div>
          <div
            v-for="day in days"
            :key="day.date"
            class="day-cell"
            :class="!day.inMonth && 'bg-surface-sunken text-theme-muted'"
          >
            <button
              v-if="day.inMonth"
              type="button"
              class="day-number"
              :aria-label="t('reportCalendar.openDay', { date: day.date })"
              @click="openDay(day.date)"
            >
              {{ day.day }}
            </button>
            <span v-else class="day-number opacity-55">{{ day.day }}</span>
            <button
              v-for="report in (byDate[day.date] || []).slice(0, 2)"
              v-show="day.inMonth"
              :key="report.uuid"
              type="button"
              class="report-entry"
              :style="{ '--report-color': reportColor(report.task_uuid) }"
              :title="`${reportTime(report)} · ${report.title}`"
              @click="openReport(report.uuid)"
            >
              <time :datetime="report.scheduled_at">{{
                reportTime(report)
              }}</time>
              <span class="truncate">{{ report.title }}</span>
            </button>
            <button
              v-if="day.inMonth && (byDate[day.date]?.length || 0) > 2"
              type="button"
              class="more"
              @click="openDay(day.date)"
            >
              {{
                t('reportCalendar.more', { count: byDate[day.date].length - 2 })
              }}
            </button>
          </div>
        </div>
      </div>
    </main>
    <BaseDrawer
      :show="!!openDate || !!detailId"
      :title="detail?.title || openDate || t('reportCalendar.reports')"
      :subtitle="
        detail
          ? `${dateInZone(detail.scheduled_at, zone)} · ${reportTime(detail)}`
          : undefined
      "
      @close="closeDrawer"
    >
      <template v-if="detailId">
        <button
          v-if="openDate"
          type="button"
          class="mb-4 text-primary-600"
          @click="closeReport"
        >
          {{ t('reportCalendar.backToDay') }}
        </button>
        <p v-if="detailError" role="alert" class="text-sm text-red-700">
          {{ t('reportCalendar.unavailable') }}
        </p>
        <p v-else-if="!detail" role="status">{{ t('common.loading') }}</p>
        <template v-else>
          <p class="whitespace-pre-wrap break-words text-sm">
            {{ detail.summary }}
          </p>
          <div class="mt-6 flex flex-wrap gap-2">
            <BaseButton
              variant="outline"
              :disabled="artifactBusy"
              @click="preview"
              >{{ t('reportCalendar.preview') }}</BaseButton
            >
            <details>
              <summary class="download-label">
                {{ t('reportCalendar.download') }}
              </summary>
              <div class="mt-1 flex gap-2">
                <BaseButton
                  v-for="format in ['html', 'md']"
                  :key="format"
                  size="sm"
                  variant="outline"
                  :disabled="artifactBusy"
                  @click="download(format)"
                  >{{ format === 'html' ? 'HTML' : 'Markdown' }}</BaseButton
                >
              </div>
            </details>
          </div>
        </template>
      </template>
      <template v-else>
        <p v-if="!byDate[openDate]?.length" class="text-sm text-theme-muted">
          {{ t('reportCalendar.emptyDay') }}
        </p>
        <button
          v-for="report in [...(byDate[openDate] || [])].reverse()"
          :key="report.uuid"
          type="button"
          class="report-entry day-entry"
          :style="{ '--report-color': reportColor(report.task_uuid) }"
          @click="openReport(report.uuid)"
        >
          <time>{{ reportTime(report) }}</time
          ><span>{{ report.title }}</span>
        </button>
      </template>
    </BaseDrawer>
    <BaseModal
      :show="!!previewHtml"
      :title="detail?.title || t('reportCalendar.preview')"
      max-width="4xl"
      @close="previewHtml = ''"
    >
      <iframe
        v-if="previewHtml"
        :srcdoc="previewHtml"
        sandbox
        class="h-[65vh] w-full bg-white"
        tabindex="-1"
        :title="t('reportCalendar.preview')"
      />
    </BaseModal>
  </div>
</template>

<script setup>
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import {
  fetchReportArtifact,
  getAutomationReport,
  listAutomationReports
} from '@/api/automations'
import BrandLogo from '@/components/layout/BrandLogo.vue'
import WorkspaceMode from '@/components/lens/WorkspaceMode.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import {
  calendarDays,
  dateInZone,
  reportColor,
  shiftMonth
} from '@/utils/reportCalendar'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const loading = ref(false)
const error = ref(false)
const zone = ref('UTC')
const month = ref('')
let requestedMonth
const tasks = ref([])
const rows = ref([])
const selected = ref([])
const search = ref('')
const openDate = ref('')
const detailId = ref('')
const detail = ref(null)
const detailError = ref(false)
const artifactBusy = ref(false)
const previewHtml = ref('')
const days = computed(() => calendarDays(month.value))
const matchedTasks = computed(() =>
  tasks.value.filter((task) =>
    task.name.toLocaleLowerCase().includes(search.value.toLocaleLowerCase())
  )
)
const monthLabel = computed(() =>
  month.value
    ? new Intl.DateTimeFormat(locale.value, {
        timeZone: 'UTC',
        year: 'numeric',
        month: 'long'
      }).format(new Date(`${month.value}-01T00:00:00Z`))
    : ''
)
const weekdays = computed(() =>
  Array.from({ length: 7 }, (_, i) =>
    new Intl.DateTimeFormat(locale.value, {
      weekday: 'short',
      timeZone: 'UTC'
    }).format(new Date(Date.UTC(2024, 0, i + 1)))
  )
)
const byDate = computed(() => {
  const visible = new Set(selected.value)
  const days = {}
  for (const row of rows.value) {
    if (!visible.has(row.task_uuid)) continue
    const date = dateInZone(row.scheduled_at, zone.value)
    ;(days[date] ??= []).push(row)
  }
  return days
})

function reportTime(report) {
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: zone.value,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23'
  }).format(new Date(report.scheduled_at))
}

async function load(target = requestedMonth) {
  requestedMonth = target
  loading.value = true
  error.value = false
  try {
    const data = await listAutomationReports(target)
    const oldTasks = new Set(tasks.value.map(({ uuid }) => uuid))
    const oldSelected = new Set(selected.value)
    tasks.value = data.tasks
    selected.value = data.tasks
      .map(({ uuid }) => uuid)
      .filter((uuid) => !oldTasks.has(uuid) || oldSelected.has(uuid))
    month.value = data.month
    zone.value = data.time_zone
    rows.value = data.reports
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

function move(delta) {
  load(shiftMonth(month.value, delta))
}

function selectMatches(invert) {
  const retained = new Set(selected.value)
  for (const { uuid } of matchedTasks.value) {
    if (invert && retained.has(uuid)) retained.delete(uuid)
    else retained.add(uuid)
  }
  selected.value = [...retained]
}

function openDay(date) {
  openDate.value = date
  closeReport()
}

async function openReport(uuid) {
  detail.value = null
  detailError.value = false
  detailId.value = uuid
  try {
    const result = await getAutomationReport(uuid)
    if (detailId.value === uuid) detail.value = result
  } catch {
    if (detailId.value === uuid) detailError.value = true
  }
}

function closeReport() {
  detailId.value = ''
  detail.value = null
  detailError.value = false
  previewHtml.value = ''
  if (route.query.report) {
    const query = { ...route.query }
    delete query.report
    router.replace({ query })
  }
}

function closeDrawer() {
  openDate.value = ''
  closeReport()
}

async function artifact(format, isDownload) {
  const uuid = detailId.value
  artifactBusy.value = true
  try {
    const data = await fetchReportArtifact(uuid, format, isDownload)
    return detailId.value === uuid ? data : null
  } catch {
    if (detailId.value === uuid) detailError.value = true
    return null
  } finally {
    artifactBusy.value = false
  }
}

async function preview() {
  previewHtml.value = (await artifact('html', false)) || ''
}

async function download(format) {
  const uuid = detailId.value
  const data = await artifact(format, true)
  if (!data) return
  const url = URL.createObjectURL(data)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `report-${uuid}.${format}`
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

onMounted(() => {
  load()
  if (typeof route.query.report === 'string') openReport(route.query.report)
})
</script>

<style scoped>
.reports-workspace {
  display: grid;
  grid-template-columns: 250px minmax(0, 1fr);
  min-height: 100dvh;
}
.report-sidebar {
  border-inline-end-width: 1px;
  padding: 16px;
  min-width: 0;
}
.filter-search {
  @apply w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm;
}
.filter-items {
  max-height: 70vh;
  overflow-y: auto;
}
.calendar-main {
  padding: clamp(14px, 3vw, 40px);
  min-width: 0;
}
.calendar-heading {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}
.calendar-scroll {
  overflow: auto;
}
.calendar-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  border-width: 1px 0 0 1px;
  min-width: 630px;
}
.weekday,
.day-cell {
  @apply border-b border-r border-line;
  padding: 6px;
}
.weekday {
  font-size: 0.8rem;
  text-align: center;
}
.day-cell {
  height: 113px;
  min-width: 0;
}
.day-number {
  font-size: 0.8rem;
  display: inline-block;
  padding: 0 4px;
}
button.day-number:hover,
.more:hover {
  text-decoration: underline;
}
.report-entry {
  @apply w-full rounded bg-surface-sunken text-left;
  display: flex;
  align-items: center;
  gap: 5px;
  border-inline-start: 3px solid var(--report-color);
  padding: 2px 4px;
  margin-top: 3px;
  font-size: 0.75rem;
}
.report-entry:hover {
  @apply bg-surface-sunken;
  text-decoration: underline;
}
.report-entry time {
  font-variant-numeric: tabular-nums;
}
.day-entry {
  padding: 8px;
  margin-bottom: 6px;
  font-size: 0.875rem;
}
.more {
  @apply text-theme-muted;
  font-size: 0.75rem;
  padding: 2px 4px;
}
.download-label {
  @apply cursor-pointer rounded-md border border-line px-4 py-2 text-sm;
}
@media (max-width: 720px) {
  .reports-workspace {
    grid-template-columns: minmax(0, 1fr);
  }
  .report-sidebar {
    border-inline-end-width: 0;
    @apply border-b;
  }
  .filter-items {
    max-height: 150px;
  }
}
</style>
