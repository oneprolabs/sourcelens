<template>
  <div
    class="reports-workspace bg-surface text-theme"
    :class="{ 'sidebar-collapsed': sidebarCollapsed }"
  >
    <aside v-if="!isMobile" id="report-sidebar" class="report-sidebar">
      <div class="report-sidebar-header">
        <RouterLink :to="{ name: 'Dashboard' }" class="report-brand">
          <BrandLogo :variant="sidebarCollapsed ? 'mark' : 'wordmark'" />
        </RouterLink>
        <WorkspaceMode reports :compact="sidebarCollapsed" />
      </div>
      <ReportTaskFilter
        v-if="month"
        v-show="!sidebarCollapsed"
        v-model="selected"
        v-model:search="taskSearch"
        :tasks="tasks"
        :colors="taskColors"
        class="report-task-filter"
      />
      <div class="report-sidebar-footer">
        <UserDock
          v-if="reportRouteActive"
          :collapsed="sidebarCollapsed"
          @open-my-shares="openMyShares"
        />
      </div>
    </aside>
    <main class="report-content">
      <header class="report-topbar">
        <button
          v-if="isMobile"
          type="button"
          class="report-sidebar-toggle"
          :aria-label="t('reportCalendar.tasks')"
          :aria-expanded="mobileSidebarOpen"
          aria-haspopup="dialog"
          @click="mobileSidebarOpen = true"
        >
          <PanelLeftOpen :size="20" aria-hidden="true" />
        </button>
        <button
          v-else
          type="button"
          class="report-sidebar-toggle"
          :aria-label="
            t(sidebarCollapsed ? 'common.expand' : 'common.collapse')
          "
          :aria-expanded="!sidebarCollapsed"
          aria-controls="report-sidebar"
          @click="sidebarCollapsed = !sidebarCollapsed"
        >
          <component
            :is="sidebarCollapsed ? PanelLeftOpen : PanelLeftClose"
            :size="16"
            aria-hidden="true"
          />
        </button>
        <h1 v-if="isMobile" class="text-base font-semibold">
          {{ t('reportCalendar.title') }}
        </h1>
      </header>
      <section
        class="report-calendar-view"
        :aria-label="t('reportCalendar.title')"
      >
        <div class="calendar-layout">
          <header class="calendar-heading">
            <div>
              <h1 v-if="!isMobile" class="text-2xl font-semibold">
                {{ t('reportCalendar.title') }}
              </h1>
              <p class="mt-1 text-sm text-theme-secondary">
                {{
                  t(
                    isMobile
                      ? 'reportCalendar.mobileHint'
                      : 'reportCalendar.hint'
                  )
                }}
              </p>
            </div>
            <div class="calendar-toolbar flex flex-wrap items-center gap-2">
              <BaseButton
                variant="outline"
                size="sm"
                :disabled="loading || !month"
                @click="load(null)"
              >
                {{ t('reportCalendar.currentMonth') }}
              </BaseButton>
              <div class="calendar-navigation">
                <BaseButton
                  variant="ghost"
                  size="sm"
                  :aria-label="t('reportCalendar.previous')"
                  :disabled="loading || !month"
                  @click="move(-1)"
                >
                  <ChevronLeft :size="18" aria-hidden="true" />
                </BaseButton>
                <h2
                  aria-live="polite"
                  class="calendar-month text-sm font-semibold"
                >
                  {{ monthLabel }}
                </h2>
                <BaseButton
                  variant="ghost"
                  size="sm"
                  :aria-label="t('reportCalendar.next')"
                  :disabled="loading || !month"
                  @click="move(1)"
                >
                  <ChevronRight :size="18" aria-hidden="true" />
                </BaseButton>
              </div>
            </div>
          </header>
          <p v-if="error" role="alert" class="mb-2 text-sm text-red-700">
            {{ t('reportCalendar.error') }}
            <button type="button" class="underline" @click="load()">
              {{ t('reportCalendar.retry') }}
            </button>
          </p>
          <p
            v-if="loading && !month"
            role="status"
            class="mb-2 text-sm text-theme-muted"
          >
            {{ t('common.loading') }}
          </p>
          <div v-if="month" class="calendar-scroll">
            <table class="calendar-grid" :aria-label="monthLabel">
              <thead>
                <tr>
                  <th v-for="label in weekdays" :key="label" scope="col">
                    {{ label }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="week in weeks" :key="week[0].date">
                  <td v-for="day in week" :key="day.date">
                    <div
                      v-if="day.inMonth"
                      class="calendar-day"
                      :class="{ 'calendar-day-current': day.date === today }"
                    >
                      <button
                        type="button"
                        class="calendar-date"
                        :aria-label="
                          isMobile
                            ? `${t('reportCalendar.openDay', { date: day.date })} · ${reportCount(byDate[day.date]?.length || 0)}`
                            : t('reportCalendar.openDay', { date: day.date })
                        "
                        :aria-current="day.date === today ? 'date' : undefined"
                        aria-haspopup="dialog"
                        @click="openDay(day.date)"
                      >
                        <time
                          class="calendar-day-number"
                          :datetime="day.date"
                          >{{ day.day }}</time
                        >
                        <span
                          v-if="isMobile && byDate[day.date]?.length"
                          class="calendar-date-count"
                          aria-hidden="true"
                          >{{ byDate[day.date].length }}</span
                        >
                      </button>
                      <template v-if="!isMobile">
                        <button
                          v-for="report in (byDate[day.date] || []).slice(0, 2)"
                          :key="report.uuid"
                          type="button"
                          class="calendar-entry"
                          :style="{
                            '--report-task-color': taskColors.get(
                              report.task_uuid
                            )
                          }"
                          :title="`${reportTime(report)} · ${report.title}`"
                          aria-haspopup="dialog"
                          @click="openReport(report.uuid, day.date)"
                        >
                          <time :datetime="report.scheduled_at">{{
                            reportTime(report)
                          }}</time>
                          <span class="truncate">{{ report.title }}</span>
                        </button>
                        <button
                          v-if="(byDate[day.date]?.length || 0) > 2"
                          type="button"
                          class="calendar-more"
                          aria-haspopup="dialog"
                          @click="openDay(day.date)"
                        >
                          {{
                            t('reportCalendar.more', {
                              count: byDate[day.date].length - 2
                            })
                          }}
                        </button>
                      </template>
                    </div>
                    <div v-else class="calendar-day calendar-day-adjacent">
                      <time
                        class="calendar-day-number"
                        :datetime="day.date"
                        :title="day.date"
                        >{{ day.day }}</time
                      >
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </main>
    <BaseDrawer
      v-if="reportRouteActive"
      :show="isMobile && mobileSidebarOpen"
      :title="t('reportCalendar.tasks')"
      side="left"
      panel-class="report-mobile-sidebar"
      @close="mobileSidebarOpen = false"
    >
      <template #title>
        <RouterLink :to="{ name: 'Dashboard' }" class="report-brand" autofocus>
          <BrandLogo variant="wordmark" />
        </RouterLink>
      </template>
      <template #tabs>
        <WorkspaceMode reports />
      </template>
      <ReportTaskFilter
        v-if="month"
        v-model="selected"
        v-model:search="taskSearch"
        :tasks="tasks"
        :colors="taskColors"
      />
      <template #footer>
        <div class="report-sidebar-footer">
          <UserDock is-mobile @open-my-shares="openMyShares" />
        </div>
      </template>
    </BaseDrawer>
    <BaseDrawer
      v-if="reportRouteActive"
      :show="!!openDate || !!detailId"
      :title="
        t(detailId ? 'reportCalendar.details' : 'reportCalendar.dayReports')
      "
      :subtitle="
        openDate
          ? `${openDate} · ${zoneLabel} · ${reportCount(byDate[openDate]?.length || 0)}`
          : undefined
      "
      width="3xl"
      panel-class="report-detail-drawer"
      @close="closeDrawer"
    >
      <template v-if="detailId">
        <BaseButton
          v-if="openDate"
          class="report-back mb-4"
          ref="backButton"
          size="sm"
          variant="ghost"
          @click="backToDay"
        >
          <ArrowLeft :size="16" aria-hidden="true" />
          {{ t('reportCalendar.backToDay') }}
        </BaseButton>
        <p v-if="detailError" role="alert" class="text-sm text-red-700">
          {{ t('reportCalendar.unavailable') }}
        </p>
        <p v-else-if="!detail" role="status">{{ t('common.loading') }}</p>
        <article v-else class="grid gap-4">
          <header>
            <p class="text-xs text-theme-secondary">
              {{ dateInZone(detail.scheduled_at, zone) }}
              {{ reportTime(detail) }} · {{ zone }}
            </p>
            <h2 class="mt-1 break-words text-xl font-semibold">
              {{ detail.title }}
            </h2>
          </header>
          <section
            class="grid gap-2"
            :aria-label="t('reportCalendar.artifact')"
          >
            <h3 class="text-xs font-semibold text-theme-secondary">
              {{ t('reportCalendar.artifact') }}
            </h3>
            <ul class="grid gap-2">
              <li
                v-for="{ file, icon, tone, extension } in reportFileRows"
                :key="file.uuid"
                class="report-file"
              >
                <div class="report-file-meta">
                  <span
                    class="report-file-icon"
                    :data-tone="tone"
                    aria-hidden="true"
                  >
                    <component :is="icon" :size="20" />
                  </span>
                  <div class="min-w-0">
                    <p class="break-words text-sm font-medium">
                      {{ file.filename }}
                    </p>
                    <span
                      v-if="extension"
                      class="text-xs font-medium text-theme-secondary"
                    >
                      {{ extension }}
                    </span>
                  </div>
                </div>
                <BaseButton
                  v-if="file.can_preview"
                  size="sm"
                  variant="outline"
                  :disabled="artifactBusy"
                  :aria-label="`${t('reportCalendar.preview')}: ${file.filename}`"
                  aria-haspopup="dialog"
                  @click="openPreview(file, $event)"
                >
                  {{ t('reportCalendar.preview') }}
                </BaseButton>
                <BaseButton
                  size="sm"
                  variant="outline"
                  :disabled="artifactBusy"
                  :aria-label="`${t('reportCalendar.downloadOriginal')}: ${file.filename}`"
                  @click="download(file)"
                >
                  {{ t('reportCalendar.downloadOriginal') }}
                </BaseButton>
              </li>
            </ul>
          </section>
        </article>
      </template>
      <template v-else>
        <ul v-if="byDate[openDate]?.length" ref="dayList" class="space-y-2">
          <li v-for="report in byDate[openDate]" :key="report.uuid">
            <button
              type="button"
              class="day-report"
              :data-report-id="report.uuid"
              @click="openFromDay(report.uuid)"
            >
              <span
                class="size-2 shrink-0 rounded-full"
                :style="{ backgroundColor: taskColors.get(report.task_uuid) }"
                aria-hidden="true"
              />
              <time
                class="text-sm tabular-nums text-theme-secondary"
                :datetime="report.scheduled_at"
                >{{ reportTime(report) }}</time
              >
              <span class="min-w-0 flex-1 break-words text-sm font-medium">{{
                report.title
              }}</span>
              <ChevronRight :size="16" aria-hidden="true" />
            </button>
          </li>
        </ul>
        <p v-else role="status" class="text-sm text-theme-secondary">
          {{ t('reportCalendar.emptyDay') }}
        </p>
      </template>
    </BaseDrawer>
    <FilePreviewModal
      v-if="reportRouteActive"
      :file="previewFile"
      :allow-html-source="!!previewFile && isHtmlFile(previewFile)"
      :show-html-preview-note="false"
      @close="previewIndex = -1"
      @download="download"
    >
      <template #navigation>
        <div v-if="previewFiles.length > 1" class="report-preview-navigation">
          <BaseButton
            size="sm"
            variant="outline"
            :aria-disabled="previewIndex === 0"
            @click="selectPreview(previewIndex - 1)"
          >
            <ChevronLeft :size="16" aria-hidden="true" />
            {{ t('reportCalendar.previousAttachment') }}
          </BaseButton>
          <span role="status" class="text-xs tabular-nums text-theme-secondary">
            {{
              t('reportCalendar.attachmentPosition', {
                current: previewIndex + 1,
                total: previewFiles.length
              })
            }}
          </span>
          <BaseButton
            size="sm"
            variant="outline"
            :aria-disabled="previewIndex === previewFiles.length - 1"
            @click="selectPreview(previewIndex + 1)"
          >
            {{ t('reportCalendar.nextAttachment') }}
            <ChevronRight :size="16" aria-hidden="true" />
          </BaseButton>
        </div>
      </template>
    </FilePreviewModal>
  </div>
</template>

<script setup>
import {
  ArrowLeft,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  File,
  FileArchive,
  FileBraces,
  FileCode,
  FileImage,
  FilePenLine,
  FileSpreadsheet,
  FileText,
  FileType,
  PanelLeftClose,
  PanelLeftOpen,
  Presentation
} from '@lucide/vue'
import { computed, nextTick, onActivated, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import {
  getAutomationReport,
  listAutomationReports,
  reportArtifactUrl
} from '@/api/automations'
import BrandLogo from '@/components/layout/BrandLogo.vue'
import FilePreviewModal from '@/components/lens/FilePreviewModal.vue'
import ReportTaskFilter from '@/components/lens/ReportTaskFilter.vue'
import UserDock from '@/components/lens/UserDock.vue'
import WorkspaceMode from '@/components/lens/WorkspaceMode.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import { useIsMobile } from '@/composables/useIsMobile'
import { useWorkspaceSidebar } from '@/composables/useWorkspaceSidebar'
import { fetchAuthenticatedFile } from '@/utils/authenticatedFile'
import { extensionOf } from '@/utils/filePreview'
import {
  calendarDays,
  dateInZone,
  reportTaskColors,
  shiftMonth
} from '@/utils/reportCalendar'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const reportRouteActive = computed(() => route.name === 'LensReports')
const CALENDAR_MAX_AGE_MS = 60_000
const loading = ref(false)
const error = ref(false)
const zone = ref('UTC')
const month = ref('')
let requestedMonth
let calendarLoadedAt = 0
const tasks = ref([])
const taskColors = computed(() => reportTaskColors(tasks.value))
const rows = ref([])
const selected = ref([])
const taskSearch = ref('')
const { sidebarCollapsed } = useWorkspaceSidebar()
const { isMobile } = useIsMobile(821)
const mobileSidebarOpen = ref(false)
watch(isMobile, (mobile) => {
  if (!mobile) mobileSidebarOpen.value = false
})
const openDate = ref('')
const detailId = ref('')
const detail = ref(null)
const reportFileTypes = [
  { extensions: ['html', 'htm'], icon: FileCode, tone: 'blue' },
  { extensions: ['md', 'markdown'], icon: BookOpen, tone: 'purple' },
  { extensions: ['pdf'], icon: FileType, tone: 'red' },
  {
    extensions: ['csv', 'tsv', 'xls', 'xlsx', 'ods'],
    icon: FileSpreadsheet,
    tone: 'green'
  },
  {
    extensions: ['json', 'jsonl', 'xml', 'yaml', 'yml'],
    icon: FileBraces,
    tone: 'amber'
  },
  { extensions: ['doc', 'docx', 'odt', 'rtf'], icon: FilePenLine, tone: 'blue' },
  { extensions: ['ppt', 'pptx', 'odp'], icon: Presentation, tone: 'amber' },
  {
    extensions: ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'],
    icon: FileImage,
    tone: 'purple'
  },
  { extensions: ['zip', 'tar', 'gz', '7z', 'rar'], icon: FileArchive },
  { extensions: ['txt', 'log'], icon: FileText }
]
const reportFileRows = computed(() =>
  (detail.value?.files ?? []).map((file) => {
    const extension = extensionOf(file.filename)
    const type = reportFileTypes.find((entry) =>
      entry.extensions.includes(extension)
    )
    return {
      file,
      icon: type?.icon ?? File,
      tone: type?.tone,
      extension: /^[a-z0-9]{1,8}$/.test(extension) ? extension.toUpperCase() : ''
    }
  })
)
const dayList = ref(null)
const backButton = ref(null)
const detailError = ref(false)
const artifactBusy = ref(false)
const previewIndex = ref(-1)
const previewFiles = computed(() =>
  (detail.value?.files ?? []).filter((file) => file.can_preview)
)
const previewFile = computed(() => {
  const file = previewFiles.value[previewIndex.value]
  if (!file) return null
  return {
    ...file,
    content_type: 'text/html',
    url: reportArtifactUrl(
      detailId.value,
      file.uuid,
      isHtmlFile(file) ? 'original' : 'html'
    )
  }
})
const today = computed(() => dateInZone(Date.now(), zone.value))
const zoneLabel = computed(() =>
  zone.value === 'Asia/Shanghai' ? t('reportCalendar.beijingTime') : zone.value
)
const weeks = computed(() => {
  const days = calendarDays(month.value)
  return Array.from({ length: days.length / 7 }, (_, index) =>
    days.slice(index * 7, index * 7 + 7)
  )
})
const monthLabel = computed(() => {
  if (!month.value) return ''
  if (locale.value === 'zh-CN') {
    const [year, number] = month.value.split('-')
    return `${year} 年 ${Number(number)} 月`
  }
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: 'UTC',
    year: 'numeric',
    month: 'long'
  }).format(new Date(`${month.value}-01T00:00:00Z`))
})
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
  for (const row of [...rows.value].reverse()) {
    if (!visible.has(row.task_uuid)) continue
    const date = dateInZone(row.scheduled_at, zone.value)
    ;(days[date] ??= []).push(row)
  }
  return days
})

function reportCount(count) {
  return t('reportCalendar.reportCount', { count }, count)
}

function openMyShares() {
  return router.push({ name: 'LensSmartChat', query: { panel: 'shares' } })
}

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
    const data = await listAutomationReports(target || undefined)
    const oldTasks = new Set(tasks.value.map(({ uuid }) => uuid))
    const oldSelected = new Set(selected.value)
    tasks.value = data.tasks
    selected.value = data.tasks
      .map(({ uuid }) => uuid)
      .filter((uuid) => !oldTasks.has(uuid) || oldSelected.has(uuid))
    month.value = data.month
    zone.value = data.time_zone
    rows.value = data.reports
    calendarLoadedAt = Date.now()
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

function move(delta) {
  load(shiftMonth(month.value, delta))
}

function openDay(date) {
  openDate.value = date
  closeReport()
}

async function openReport(uuid, date = openDate.value) {
  openDate.value = date
  previewIndex.value = -1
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

async function openFromDay(uuid) {
  void openReport(uuid)
  await nextTick()
  backButton.value?.$el.focus()
}

async function backToDay() {
  const id = detailId.value
  closeReport()
  await nextTick()
  const button =
    dayList.value?.querySelector(`[data-report-id="${CSS.escape(id)}"]`) ||
    dayList.value?.querySelector('button')
  button?.focus()
}

function clearReport() {
  detailId.value = ''
  detail.value = null
  detailError.value = false
  previewIndex.value = -1
}

function closeReport() {
  clearReport()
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

function isHtmlFile(file) {
  return ['html', 'htm'].includes(extensionOf(file.filename))
}

function openPreview(file, event) {
  event.currentTarget.focus()
  selectPreview(previewFiles.value.indexOf(file))
}

function selectPreview(index) {
  if (index >= 0 && index < previewFiles.value.length) {
    previewIndex.value = index
  }
}

async function download(file) {
  const uuid = detailId.value
  if (!uuid || artifactBusy.value) return
  artifactBusy.value = true
  try {
    const data = await fetchAuthenticatedFile(
      reportArtifactUrl(uuid, file.uuid, 'original')
    )
    if (detailId.value !== uuid) return
    const url = URL.createObjectURL(data)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = file.filename
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch {
    if (detailId.value === uuid) detailError.value = true
  } finally {
    artifactBusy.value = false
  }
}

watch(
  () => (reportRouteActive.value ? route.query.report : false),
  (uuid, previous) => {
    if (typeof uuid === 'string') {
      void openReport(uuid)
    } else if (uuid === false || typeof previous === 'string') {
      mobileSidebarOpen.value = false
      openDate.value = ''
      clearReport()
    }
  },
  { immediate: true }
)

onMounted(() => load())
onActivated(() => {
  if (!loading.value && Date.now() - calendarLoadedAt >= CALENDAR_MAX_AGE_MS) {
    void load()
  }
})
</script>

<style scoped>
.reports-workspace {
  display: grid;
  grid-template-columns: 282px minmax(0, 1fr);
  height: 100dvh;
  overflow: hidden;
  --report-sidebar-surface: #f3f3f5;
}
[data-theme='dark'] .reports-workspace {
  --report-sidebar-surface: #1b1c20;
}
.reports-workspace.sidebar-collapsed {
  grid-template-columns: 64px minmax(0, 1fr);
}
.report-sidebar {
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--report-sidebar-surface);
}
.sidebar-collapsed .report-sidebar {
  border-right: 1px solid var(--sl-border-default);
}
.report-sidebar-header {
  padding: 1rem 0.75rem 0;
}
.report-brand {
  display: flex;
  align-items: center;
  height: 3rem;
}
.sidebar-collapsed .report-brand {
  justify-content: center;
}
.report-task-filter {
  flex: 1;
  min-height: 0;
  margin: 0 0.75rem 0.75rem;
  overflow-y: auto;
}
.report-sidebar-footer {
  @apply mt-auto shrink-0 border-t border-transparent p-2;
}
.report-content {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}
.report-topbar {
  display: flex;
  align-items: center;
  height: 3.5rem;
  padding-inline: 0.75rem;
  flex: none;
}
.report-sidebar-toggle {
  @apply grid size-9 place-items-center rounded-md text-theme-secondary hover:bg-surface-hover;
}
.calendar-scroll {
  overflow: auto;
}

.report-calendar-view {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
.calendar-layout {
  max-width: 90rem;
  margin-inline: auto;
  padding: clamp(0.75rem, 2.25vw, 1.75rem);
}
.calendar-heading {
  display: flex;
  align-items: end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 1rem;
  margin-bottom: 1rem;
}
.calendar-navigation {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  border: 1px solid var(--sl-border-default);
  border-radius: 0.625rem;
}
.calendar-month {
  min-width: 6.75rem;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
.calendar-grid {
  --calendar-day-height: 7.75rem;
  width: 100%;
  min-width: 28rem;
  table-layout: fixed;
  border-collapse: collapse;
}
.calendar-grid :is(th, td) {
  border: 1px solid var(--sl-border-default);
}
.calendar-grid th {
  padding: 0.45rem 0;
  background: var(--sl-bg-hover);
  color: var(--sl-text-secondary);
  font-size: 0.75rem;
  font-weight: 500;
}
.calendar-grid td {
  padding: 0;
  vertical-align: top;
}
.calendar-day-adjacent {
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
}
.calendar-day {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 0.25rem;
  width: 100%;
  height: var(--calendar-day-height);
  padding: 0.4rem;
  text-align: left;
}
.calendar-date,
.calendar-more {
  min-height: 1.5rem;
  border-radius: 0.25rem;
  text-align: left;
}
.calendar-date {
  display: flex;
  align-items: flex-start;
}
.calendar-date:only-child {
  flex: 1;
}
.calendar-date:hover,
.calendar-more:hover {
  background: var(--sl-bg-hover);
}
.calendar-day button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.calendar-day-number {
  align-self: start;
  min-width: 1.35rem;
  padding: 0.125rem;
  border-radius: 0.375rem;
  text-align: center;
  font-size: 0.8125rem;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
}
.calendar-day-current .calendar-day-number {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
  font-weight: 700;
}
.calendar-entry {
  display: flex;
  gap: 0.25rem;
  align-items: center;
  min-height: 1.5rem;
  min-width: 0;
  overflow: hidden;
  border-inline-start: 2px solid
    var(--report-task-color, var(--sl-brand-strong));
  border-radius: 0.25rem;
  background: var(--sl-bg-hover);
  background: color-mix(
    in srgb,
    var(--report-task-color, var(--sl-brand-strong)) 14%,
    var(--sl-bg-surface)
  );
  color: var(--sl-text-primary);
  padding: 0.125rem 0.25rem;
  font-size: 0.6875rem;
  font-variant-numeric: tabular-nums;
  text-align: left;
}
.calendar-entry:hover {
  box-shadow: inset 0 0 0 1px var(--report-task-color, var(--sl-brand-strong));
}
.calendar-entry > :first-child {
  flex: none;
  font-weight: 600;
}
.calendar-more {
  padding-inline: 0.25rem;
  color: var(--sl-text-secondary);
  font-size: 0.6875rem;
  white-space: nowrap;
}
.day-report {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  width: 100%;
  min-height: 2.75rem;
  padding: 0.65rem 0.75rem;
  border: 1px solid var(--sl-border-default);
  border-radius: 0.625rem;
  text-align: left;
}
.day-report:hover {
  background: var(--sl-bg-hover);
}
.day-report:focus-visible {
  outline: 2px solid var(--sl-accent);
}

.report-preview-navigation {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.75rem;
  padding: 0.375rem 0.75rem;
  border-bottom: 1px solid var(--sl-border-default);
}
.report-preview-navigation [aria-disabled='true'] {
  cursor: default;
  opacity: 0.5;
}
.report-file {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  border: 1px solid var(--sl-border-default);
  border-radius: 0.75rem;
  padding: 0.875rem;
}
.report-file-meta {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 0.625rem;
  min-width: 0;
}
.report-file-icon {
  display: grid;
  flex: none;
  width: 2.25rem;
  height: 2.25rem;
  place-items: center;
  border-radius: 0.5rem;
  color: var(--report-icon-light, var(--sl-text-secondary));
  background: color-mix(in srgb, currentColor 12%, var(--sl-bg-surface));
}
:global([data-theme='dark'] .report-file-icon) {
  color: var(--report-icon-dark, var(--sl-text-secondary));
}
.report-file-icon[data-tone='blue'] {
  --report-icon-light: #1d4ed8;
  --report-icon-dark: #93c5fd;
}
.report-file-icon[data-tone='purple'] {
  --report-icon-light: #6d28d9;
  --report-icon-dark: #c4b5fd;
}
.report-file-icon[data-tone='red'] {
  --report-icon-light: #b91c1c;
  --report-icon-dark: #fca5a5;
}
.report-file-icon[data-tone='green'] {
  --report-icon-light: #047857;
  --report-icon-dark: #6ee7b7;
}
.report-file-icon[data-tone='amber'] {
  --report-icon-light: #92400e;
  --report-icon-dark: #fcd34d;
}
@media (max-width: 820px) {
  .reports-workspace,
  .reports-workspace.sidebar-collapsed {
    grid-template-columns: minmax(0, 1fr);
  }
  .report-topbar {
    gap: 0.5rem;
    padding-inline: 0.5rem;
    border-bottom: 1px solid var(--sl-border-default);
    background: var(--sl-bg-surface);
  }
  .report-sidebar-toggle {
    @apply size-11 shrink-0;
  }
  :global([data-drawer-panel].report-mobile-sidebar) {
    max-width: min(86vw, 18rem);
    background: #f3f3f5;
  }
  :global([data-theme='dark'] .report-mobile-sidebar) {
    background: #1b1c20;
  }
  :global(.report-mobile-sidebar [data-drawer-header]) {
    height: 3.5rem;
    padding: 0.375rem 0.75rem;
    border-bottom: 0;
  }
  :global(.report-detail-drawer [data-drawer-header]) {
    min-height: 3.5rem;
    padding: 0.375rem 1rem;
  }
  :global(.report-mobile-sidebar [data-drawer-header] button),
  :global(.report-detail-drawer [data-drawer-header] button) {
    @apply grid size-11 place-items-center;
  }
  :global(.report-detail-drawer [data-drawer-header] p) {
    white-space: normal;
    overflow-wrap: anywhere;
  }
  :global(.report-mobile-sidebar [data-drawer-tabs]) {
    padding-inline: 0.75rem;
    background: transparent;
  }
  :global(.report-mobile-sidebar [data-drawer-body]) {
    padding: 0 0.75rem 1rem;
  }
  :global(.report-mobile-sidebar [data-drawer-footer]) {
    padding: 0;
    border: 0;
    background: transparent;
  }
  .report-sidebar-footer {
    padding-bottom: calc(0.5rem + env(safe-area-inset-bottom));
  }
  :global(.report-detail-drawer [data-drawer-body]) {
    padding: clamp(1rem, 2.5svh, 1.5rem) 1rem
      calc(1rem + env(safe-area-inset-bottom));
  }
  .report-brand {
    height: 2.75rem;
    margin: 0;
  }
  .calendar-layout {
    padding-block-start: clamp(0.75rem, 3svh, 1.75rem);
  }
  .calendar-heading {
    gap: 0.75rem;
  }
  .calendar-toolbar button,
  .calendar-layout [role='alert'] button,
  .report-back,
  .report-file button {
    min-height: 2.75rem;
  }
  .calendar-navigation button {
    min-width: 2.75rem;
  }
  .calendar-grid {
    --calendar-day-height: clamp(4rem, 9svh, 5rem);
    min-width: 0;
  }
  .calendar-day {
    align-items: center;
    padding: 0;
  }
  .calendar-day-adjacent,
  .calendar-date {
    display: grid;
    grid-template-rows: repeat(2, 1.25rem);
    row-gap: 0.25rem;
    place-content: center;
    justify-items: center;
  }
  .calendar-date {
    width: 100%;
  }
  .calendar-day-number {
    align-self: center;
  }
  .calendar-date-count {
    min-width: 1.25rem;
    padding: 0.1rem 0.25rem;
    border-radius: 999px;
    background: var(--sl-brand-soft);
    color: var(--sl-brand-strong);
    text-align: center;
    font-size: 0.6875rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
  }
  .day-report {
    min-height: clamp(2.75rem, 6svh, 3.25rem);
  }
  .report-file-meta {
    flex-basis: 100%;
  }
  .report-file > button {
    flex: 1;
  }
  .report-preview-navigation button {
    min-height: 44px;
  }
}
@media (max-width: 360px) {
  .calendar-scroll {
    margin-inline: -0.75rem;
  }
}
</style>
