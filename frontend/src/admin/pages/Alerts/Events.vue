<template>
  <AdminLayout>
    <div class="events-page">
      <div v-if="isPlatform" class="events-scope">
        <Shield :size="15" aria-hidden="true" />{{
          t('alertManagement.events.platformScopeHint')
        }}
      </div>
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('alertManagement.events.title') }}
            <span
              v-if="counts && counts.total && !error"
              class="admin-heading-count"
              >{{ counts.total }}</span
            >
          </h1>
          <p>{{ t('alertManagement.events.subtitle') }}</p>
        </div>
        <BaseButton
          variant="ghost"
          size="sm"
          :loading="loading"
          :title="t('common.refresh')"
          :aria-label="t('common.refresh')"
          @click="error ? initialize() : load(page)"
          ><RefreshCw :size="15" aria-hidden="true" /><span class="sr-only">{{
            t('common.refresh')
          }}</span></BaseButton
        >
      </header>
      <BaseLoading v-if="loading && (!counts || error)" />
      <div v-else-if="error" class="admin-list-panel alerts-load-error">
        <ListResultState error :error-message="error" @retry="initialize" />
      </div>
      <div
        v-else-if="!events.length && !hasFilters && !loading"
        class="events-empty"
      >
        <span><Bell :size="18" aria-hidden="true" /></span>
        <h2>{{ t('alertManagement.events.noEvents') }}</h2>
        <p>{{ t('alertManagement.events.emptyDescription') }}</p>
        <router-link :to="rulesPath" class="events-empty-link">{{
          t('alertManagement.events.configureSubscriptions')
        }}</router-link>
      </div>
      <section v-else class="admin-list-panel" :aria-busy="loading">
        <div class="admin-list-toolbar events-toolbar">
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('alertManagement.events.status')"
          >
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              :aria-pressed="status === tab.value"
              @click="setStatus(tab.value)"
            >
              {{ tab.label }}
              <small v-if="counts">{{ counts[tab.count] }}</small>
            </button>
          </div>
          <div class="events-search-row">
            <label class="admin-toolbar-search"
              ><Search :size="14" aria-hidden="true" /><input
                ref="searchControl"
                v-model="searchInput"
                type="search"
                :aria-label="t('common.search')"
                :placeholder="t('alertManagement.events.search')"
            /></label>
            <BaseSelect
              v-model="subject"
              class="admin-filter-chip events-source-filter"
              :class="{ 'is-set': subject }"
              :aria-label="sourceFilterLabel"
              :title="sourceFilterLabel"
              :full-width="false"
              filter-menu
              @change="resetFilters"
            >
              <template #selected>
                <Layers3
                  class="events-source-icon"
                  :size="16"
                  aria-hidden="true"
                />
                <Plus
                  v-if="!subject"
                  class="events-source-copy"
                  :size="12"
                  :stroke-width="1.8"
                  aria-hidden="true"
                />
                <span class="events-source-copy truncate">{{
                  sourceFilterLabel
                }}</span>
              </template>
              <option value="">
                {{ t('alertManagement.unified.allResources') }}
              </option>
              <option
                v-for="value in subjectOptions"
                :key="value"
                :value="value"
              >
                {{ alertSubjectLabel(value, t) }}
              </option>
            </BaseSelect>
          </div>
          <BaseSelect
            v-model="eventType"
            class="admin-filter-chip"
            :class="{ 'is-set': eventType }"
            :aria-label="t('alertManagement.events.eventType')"
            :full-width="false"
            filter-menu
            @change="load(1)"
          >
            <template #selected="{ option }">
              <Plus
                v-if="!eventType"
                :size="12"
                :stroke-width="1.8"
                aria-hidden="true"
              />
              {{
                eventType
                  ? t('alertManagement.events.filterSelection', {
                      label: t('alertManagement.events.eventType'),
                      value: option?.label
                    })
                  : t('alertManagement.events.eventType')
              }}
            </template>
            <option value="">
              {{ t('alertManagement.events.allEvents') }}
            </option>
            <option v-for="value in eventOptions" :key="value" :value="value">
              {{ alertEventTypeLabel(value, t) }}
            </option>
          </BaseSelect>
          <BaseSelect
            v-model="assistant"
            class="admin-filter-chip"
            :class="{ 'is-set': assistant }"
            :aria-label="t('alertManagement.events.assistant')"
            :full-width="false"
            filter-menu
            :disabled="assistantsLoading || !!assistantsError"
            @change="load(1)"
          >
            <template #selected="{ option }">
              <Plus
                v-if="!assistant"
                :size="12"
                :stroke-width="1.8"
                aria-hidden="true"
              />
              <span class="truncate">{{
                assistant
                  ? t('alertManagement.events.filterSelection', {
                      label: t('alertManagement.events.assistant'),
                      value: option?.label
                    })
                  : t('alertManagement.events.assistant')
              }}</span>
            </template>
            <template #option="{ option }">
              <span class="break-words">{{ option.label }}</span>
            </template>
            <option value="">
              {{ t('alertManagement.rules.allAssistants') }}
            </option>
            <option
              v-for="item in assistants"
              :key="item.uuid"
              :value="item.uuid"
            >
              {{ item.name }}
            </option>
          </BaseSelect>
          <button
            v-if="assistantsError"
            type="button"
            class="events-assistant-retry"
            @click="loadAssistants"
          >
            {{ t('alertManagement.events.assistantLoadFailed') }} ·
            {{ t('alertManagement.events.assistantRetry') }}
          </button>
        </div>
        <div
          v-if="events.length"
          class="events-table-wrap"
          role="region"
          :aria-label="t('alertManagement.events.title')"
          tabindex="0"
        >
          <table class="events-table" role="table">
            <thead role="rowgroup">
              <tr role="row">
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.rules.events') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.events.resourceUser') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.events.status') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.events.createdAt') }}
                </th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              <tr v-for="row in events" :key="row.uuid" role="row">
                <td role="cell">
                  <button
                    type="button"
                    class="event-title"
                    :title="alertEventTitle(row, t)"
                    @click="openDetail(row)"
                  >
                    <span>{{ alertEventTypeLabel(row.event_type, t) }}</span>
                    <span class="event-secondary">{{
                      alertEventTitle(row, t)
                    }}</span>
                  </button>
                </td>
                <td role="cell">
                  <div class="event-resource">
                    <span>{{
                      row.detail?.assistant_name ||
                      row.detail?.datasource_name ||
                      row.detail?.topic ||
                      '–'
                    }}</span
                    ><span>{{ alertEventSource(row, t) }}</span>
                  </div>
                </td>
                <td role="cell">
                  <span
                    class="event-status"
                    :class="'is-' + publicAlertStatus(displayStatus(row))"
                    >{{ alertStatusLabel(displayStatus(row), t, true) }}</span
                  >
                </td>
                <td role="cell">
                  <time
                    :datetime="row.detail?.occurred_at || row.created_at"
                    :title="
                      formatAbsolute(row.detail?.occurred_at || row.created_at)
                    "
                    >{{
                      formatRelativeTime(
                        row.detail?.occurred_at || row.created_at,
                        locale
                      )
                    }}</time
                  >
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <BaseLoading v-else-if="loading" />
        <div
          v-if="!events.length && !loading && !error"
          class="events-filter-empty"
          role="status"
        >
          <span><Search :size="22" aria-hidden="true" /></span>
          <strong>{{ t('management.memberNoResults') }}</strong>
          <p>
            {{
              searchApplied
                ? t('alertManagement.events.noResultsSearch', {
                    query: searchApplied
                  })
                : t('alertManagement.events.noResults')
            }}
          </p>
          <BaseButton variant="outline" size="sm" @click="clearFilters">
            {{ t('management.memberClearFilters') }}
          </BaseButton>
        </div>
        <PaginationBar
          v-if="total && events.length"
          prototype
          numbered
          v-model:page-size="pageSize"
          :current-page="page"
          :total="total"
          @page-size-change="load(1)"
          @update:current-page="load"
        />
      </section>
      <AlertEventDetail
        :show="!!selectedUuid"
        :event="detail"
        :loading="detailLoading"
        :error="detailError"
        :retrying="!!retrying"
        @close="closeDetail"
        @refresh="fetchDetail"
        @retry="retry(detail)"
      />
    </div>
  </AdminLayout>
</template>
<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Bell, Layers3, Plus, RefreshCw, Search, Shield } from '@lucide/vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { alertsAdminApi } from '@/admin/api'
import { formatRelativeTime } from '@/utils/timezone'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import AlertEventDetail from './AlertEventDetail.vue'
import {
  alertApiError,
  alertEventSource,
  alertEventTitle,
  alertEventTypeLabel,
  alertStatusLabel,
  alertSubjectLabel,
  normalizeAlertSubject,
  publicAlertStatus
} from './alertOptions'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const isPlatform = computed(() => route.meta.console === 'platform')
const rulesPath = computed(() =>
  isPlatform.value
    ? '/management/platform/notifications/rules'
    : '/management/alerts/rules'
)
const counts = ref(null)
const status = ref('')
const searchControl = ref(null)
const searchInput = ref('')
const searchApplied = ref('')
const hasFilters = computed(
  () =>
    !!(
      status.value ||
      searchApplied.value ||
      subject.value ||
      eventType.value ||
      assistant.value ||
      route.query.source_uuid
    )
)
const statusTabs = computed(() => [
  { value: '', count: 'total', label: t('common.all') },
  ...['sent', 'failed', 'partial', 'diagnosing'].map((value) => ({
    value,
    count: value,
    label: t(`alertManagement.events.compactStatuses.${value}`)
  }))
])
const events = ref([]),
  catalog = ref({}),
  subject = ref(normalizeAlertSubject(route.query.subject)),
  eventType = ref(''),
  assistant = ref(''),
  assistants = ref([]),
  assistantsLoading = ref(false),
  assistantsError = ref(false),
  loading = ref(false),
  error = ref(''),
  retrying = ref('')
const page = ref(1),
  pageSize = ref(20),
  total = ref(0)
const selectedUuid = ref(''),
  detail = ref(null),
  detailLoading = ref(false),
  detailError = ref('')
let loadRequestId = 0,
  detailRequestId = 0,
  assistantsRequestId = 0
const subjectOptions = computed(() =>
  Object.keys(catalog.value).filter(normalizeAlertSubject)
)
const eventOptions = computed(() =>
  subject.value
    ? catalog.value[subject.value] || []
    : [...new Set(subjectOptions.value.flatMap((key) => catalog.value[key]))]
)
const sourceFilterLabel = computed(() => {
  const label = t('alertManagement.unified.subject')
  if (!subject.value) return label
  return t('alertManagement.events.filterSelection', {
    label,
    value: alertSubjectLabel(subject.value, t)
  })
})

function displayStatus(row) {
  return row.has_diagnosing && ['pending', 'dispatched'].includes(row.status)
    ? 'diagnosing'
    : row.status
}
function formatAbsolute(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString()
}
function setStatus(value) {
  status.value = value
  load(1)
}
let searchTimer
watch(
  searchInput,
  (value) => {
    clearTimeout(searchTimer)
    loadRequestId++
    searchTimer = setTimeout(() => {
      searchApplied.value = value.trim()
      load(1)
    }, 250)
  },
  { flush: 'sync' }
)
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  loadRequestId++
  detailRequestId++
  assistantsRequestId++
})
async function load(value = 1) {
  const requestId = ++loadRequestId
  page.value = Math.max(1, value)
  loading.value = true
  try {
    const data = await alertsAdminApi.getEvents({
      page: page.value,
      page_size: pageSize.value,
      subject: subject.value,
      event_type: eventType.value,
      assistant_uuid: assistant.value || undefined,
      status: status.value,
      search: searchApplied.value,
      source_uuid: route.query.source_uuid || undefined
    })
    if (requestId !== loadRequestId) return
    events.value = data.results || []
    total.value = data.count || 0
    counts.value = data.status_counts || null
    error.value = ''
  } catch (err) {
    if (requestId === loadRequestId) error.value = alertApiError(err, t)
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}
function openDetail(row) {
  selectedUuid.value = row.uuid
  detail.value = row
  void fetchDetail()
}
function closeDetail() {
  selectedUuid.value = ''
  detail.value = null
}
async function fetchDetail() {
  const uuid = selectedUuid.value
  if (!uuid) return
  const requestId = ++detailRequestId
  detailLoading.value = true
  detailError.value = ''
  try {
    const data = await alertsAdminApi.getEvent(uuid)
    if (selectedUuid.value !== uuid || requestId !== detailRequestId) return
    detail.value = data
    events.value = events.value.map((row) => (row.uuid === uuid ? data : row))
  } catch (err) {
    if (selectedUuid.value === uuid && requestId === detailRequestId)
      detailError.value = alertApiError(err, t)
  } finally {
    if (selectedUuid.value === uuid && requestId === detailRequestId)
      detailLoading.value = false
  }
}
function resetFilters() {
  eventType.value = ''
  load(1)
}
function clearFilters() {
  searchControl.value?.focus()
  status.value = ''
  subject.value = ''
  eventType.value = ''
  assistant.value = ''
  searchInput.value = ''
  searchApplied.value = ''
  clearTimeout(searchTimer)
  if (route.query.subject || route.query.source_uuid) {
    const query = { ...route.query }
    delete query.subject
    delete query.source_uuid
    router.replace({ query })
  } else {
    load(1)
  }
}
async function retry(row) {
  if (!row || retrying.value) return
  retrying.value = row.uuid
  detailError.value = ''
  try {
    await alertsAdminApi.retryEvent(row.uuid)
    await load(page.value)
    if (selectedUuid.value === row.uuid) await fetchDetail()
  } catch (err) {
    if (selectedUuid.value === row.uuid)
      detailError.value = alertApiError(
        err,
        t,
        'alertManagement.events.retryFailed'
      )
  } finally {
    retrying.value = ''
  }
}
watch(
  () => route.query,
  () => {
    subject.value = normalizeAlertSubject(route.query.subject)
    load(1)
  }
)
watch(isPlatform, () => {
  assistant.value = ''
  assistants.value = []
  events.value = []
  counts.value = null
  closeDetail()
  void loadAssistants()
  void load(1)
})
async function loadAssistants() {
  const requestId = ++assistantsRequestId
  assistantsLoading.value = true
  assistantsError.value = false
  try {
    const scopes = await alertsAdminApi.getScopes()
    if (requestId === assistantsRequestId)
      assistants.value = scopes.assistants || []
  } catch {
    if (requestId === assistantsRequestId) assistantsError.value = true
  } finally {
    if (requestId === assistantsRequestId) assistantsLoading.value = false
  }
}
async function initialize() {
  const requestId = ++loadRequestId
  loading.value = true
  try {
    const data = await alertsAdminApi.getCatalog()
    if (requestId !== loadRequestId) return
    catalog.value = data
    await load(page.value)
  } catch (err) {
    if (requestId === loadRequestId) error.value = alertApiError(err, t)
  } finally {
    if (requestId === loadRequestId) loading.value = false
  }
}
onMounted(() => {
  void loadAssistants()
  void initialize()
})
</script>

<style scoped>
.events-page {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.alerts-load-error {
  border-radius: 16px;
}
.alerts-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
.events-page .admin-page-heading {
  position: relative;
  min-height: 26px;
  padding-right: 48px;
}
.events-page .admin-page-heading > button {
  position: absolute;
  top: 50%;
  right: 0;
  width: 36px;
  padding: 0;
  transform: translateY(-50%);
}
.events-scope {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  border: 1px solid #c5d7ff;
  border-radius: 14px;
  color: #386fe8;
  background: #eaf2ff;
  font-size: 12px;
}
:global(:root[data-theme='dark'] .events-scope) {
  border-color: rgba(127, 176, 245, 0.3);
  color: #7fb0f5;
  background: rgba(127, 176, 245, 0.14);
}
.events-toolbar {
  container-type: inline-size;
  --events-status-fill: #ececf0;
}
:global(:root[data-theme='dark'] .events-toolbar) {
  --events-status-fill: #2a2b31;
}
.events-search-row {
  display: contents;
}
.events-toolbar .admin-status-tabs {
  min-width: 0;
  max-width: 100%;
  flex-wrap: wrap;
  overflow: visible;
}
.events-toolbar .admin-toolbar-search {
  flex-basis: 160px;
  min-width: min(140px, 100%);
}
.events-toolbar :deep(.admin-filter-chip) {
  max-width: min(100%, 280px);
}
.events-source-icon {
  display: none;
}
.events-toolbar :deep(.admin-filter-chip button[role='combobox']) {
  gap: 6px;
  padding: 0 14px;
  font-size: 12px;
  line-height: 12px;
}
.events-toolbar :deep(.admin-filter-chip button[role='combobox'] > span) {
  display: inline-flex;
  flex: 0 1 auto;
  align-items: center;
  gap: 6px;
}
.events-toolbar :deep(.admin-filter-chip button[role='combobox'] > svg) {
  position: static;
  width: 12px;
  height: 12px;
  flex: none;
  transform: none;
}
.events-toolbar :deep(.admin-filter-chip button[aria-expanded='true'] > svg) {
  transform: rotate(180deg);
}
.events-assistant-retry {
  color: var(--sl-brand-strong);
  font-size: 12px;
  text-decoration: underline;
}
.events-table-wrap {
  overflow-x: auto;
}
.admin-list-panel .events-table {
  display: block;
  width: 100%;
  min-width: 0;
  border-collapse: collapse;
}
.events-table thead,
.events-table tbody {
  display: block;
}
.events-table tr {
  display: grid;
  grid-template-columns: minmax(0, 5fr) minmax(0, 3fr) 110px 100px;
  align-items: center;
  gap: 16px;
  padding: 0 16px;
}
.events-table tbody tr {
  box-sizing: border-box;
  min-height: 56px;
  border-top: 1px solid var(--sl-border-default);
}
.events-table th {
  padding: 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  text-align: left;
}
.events-table thead tr {
  height: 40px;
}
.events-table td {
  min-width: 0;
  height: auto;
  padding: 8px 0;
  color: var(--sl-text-muted);
  font-size: 12px;
}
.events-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.event-title {
  display: block;
  width: 100%;
  max-width: 100%;
  text-align: left;
  color: var(--sl-text-primary);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.3;
}
.event-title > span {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.event-title:hover {
  color: var(--sl-brand-strong);
  text-decoration: underline;
}
.event-secondary {
  margin-top: 3px;
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  font-weight: 400;
  line-height: 1.2;
}
.event-resource {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
  font-size: 13px;
  line-height: 1.4;
}
.event-resource span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.event-resource span + span {
  color: var(--sl-text-subtle);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 12px;
  line-height: 1.2;
}
.event-status {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 6px;
  overflow-wrap: anywhere;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.2;
}
.event-status::before {
  display: inline-block;
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: #999ca5;
  content: '';
}
.events-table time {
  font-size: 13px;
  line-height: 1.4;
}
.event-status.is-sent::before {
  background: #1fa56f;
}
.event-status.is-failed::before {
  background: #d4503f;
}
.event-status.is-partial::before {
  background: #c27a0a;
}
.event-status.is-diagnosing::before,
.event-status.is-pending::before,
.event-status.is-dispatched::before {
  background: #7f98f8;
}
.events-filter-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 56px 20px;
  color: var(--sl-text-primary);
  text-align: center;
}
.events-filter-empty > span {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  color: var(--sl-text-subtle);
  background: var(--sl-bg-hover);
}
.events-filter-empty strong {
  margin-top: 12px;
  font-size: 14px;
  font-weight: 600;
}
.events-filter-empty p {
  max-width: 360px;
  margin: 10px 0 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.7;
}
.events-filter-empty button {
  margin-top: 16px;
}
.events-empty {
  display: flex;
  min-height: 294px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 32px;
  text-align: center;
  border: 1px solid var(--sl-border-default);
  border-radius: 16px;
  background: var(--sl-bg-surface);
}
.events-empty > span {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  color: var(--sl-text-muted);
  background: var(--sl-bg-canvas);
}
.events-empty h2 {
  font-size: 14px;
  font-weight: 600;
}
.events-empty p {
  max-width: 360px;
  font-size: 12px;
  color: var(--sl-text-muted);
}
.events-empty-link {
  display: inline-flex;
  min-height: 36px;
  align-items: center;
  justify-content: center;
  padding: 0 16px;
  border-radius: 18px;
  color: #fff;
  background: #6384f4;
  font-size: 12px;
  font-weight: 600;
}
.events-empty-link:hover {
  background: #4a68d8;
}
:global(:root[data-theme='dark'] .events-empty-link) {
  color: #0f1530;
  background: #849df7;
}
@container (max-width: 530px) {
  .events-toolbar :deep(.events-source-filter) {
    width: var(--sl-dropdown-height);
    min-width: var(--sl-dropdown-height);
  }
  .events-source-filter :deep(button[role='combobox']) {
    justify-content: center;
    padding: 0;
  }
  .events-source-icon {
    display: block;
  }
  .events-source-copy,
  .events-source-filter :deep(button[role='combobox'] > svg) {
    display: none;
  }
}
@media (821px <= width <= 1050px) {
  .events-table th,
  .events-table time,
  .event-title > span:first-child {
    overflow-wrap: anywhere;
    white-space: normal;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .events-page .admin-page-heading > button {
    width: 44px;
    height: 44px;
  }
  .events-toolbar .admin-toolbar-search {
    height: 44px;
  }
  .events-toolbar .admin-status-tabs button {
    height: 44px;
    padding-inline: 8px;
  }
  .event-title {
    min-height: 44px;
  }
  .events-empty-link,
  .events-filter-empty button {
    min-height: 44px;
  }
}
@media (max-width: 820px) {
  .events-toolbar {
    row-gap: 0;
    padding-block: 6px;
  }
  .events-search-row {
    position: relative;
    display: flex;
    flex: 1 0 100%;
    order: -2;
    min-width: 0;
    align-items: center;
  }
  .events-search-row::before {
    position: absolute;
    inset: 4px 0;
    border: 1px solid var(--sl-border-strong);
    border-radius: 8px;
    background: var(--sl-bg-canvas);
    pointer-events: none;
    content: '';
  }
  .events-search-row:has(.admin-toolbar-search:focus-within)::before {
    border-color: var(--sl-accent);
    background: var(--sl-bg-surface);
  }
  .events-toolbar .admin-toolbar-search {
    flex: 1 1 0;
    order: 0;
    min-width: 0;
    padding-inline: 15px 8px;
    border: 0;
    background: transparent;
  }
  .events-toolbar .admin-toolbar-search:focus-within {
    outline: 2px solid var(--sl-accent);
    outline-offset: -4px;
  }
  .events-toolbar :deep(.events-source-filter button[role='combobox']) {
    isolation: isolate;
    border-color: transparent;
    background: transparent;
  }
  .events-toolbar :deep(.events-source-filter button[role='combobox']::before) {
    position: absolute;
    z-index: -1;
    inset: 5px 5px 5px 0;
    border-inline-start: 1px solid var(--sl-border-strong);
    pointer-events: none;
    content: '';
  }
  .events-toolbar :deep(.events-source-filter.is-set button::before),
  .events-toolbar
    :deep(.events-source-filter button[aria-expanded='true']::before) {
    border: 0;
    border-radius: 6px;
    background: var(--sl-brand-soft);
  }
  .events-toolbar .admin-toolbar-search > svg {
    flex-shrink: 0;
  }
  .events-toolbar .admin-toolbar-search input {
    padding-inline-start: 7px;
  }
  .events-toolbar .admin-status-tabs {
    position: relative;
    isolation: isolate;
    row-gap: 4px;
    padding-block: 0;
    background: none;
  }
  .events-toolbar .admin-status-tabs::before {
    position: absolute;
    z-index: -1;
    inset: 5px 0;
    border-radius: inherit;
    background: var(--events-status-fill);
    pointer-events: none;
    content: '';
  }
  .events-toolbar .admin-status-tabs button {
    position: relative;
    isolation: isolate;
    min-width: 44px;
  }
  .events-toolbar .admin-status-tabs button[aria-pressed='true'] {
    background: transparent;
    box-shadow: none;
  }
  .events-toolbar .admin-status-tabs button[aria-pressed='true']::before {
    position: absolute;
    z-index: -1;
    inset: 8px 0;
    border-radius: inherit;
    background: var(--sl-bg-surface);
    box-shadow: 0 1px 2px rgb(23 24 28 / 12%);
    pointer-events: none;
    content: '';
  }
  .events-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .events-table,
  .events-table tbody {
    display: block;
  }
  .events-table tbody tr {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 12px;
    padding: 10px 16px 12px;
    border-top: 1px solid var(--sl-border-default);
  }
  .events-table td {
    padding: 0;
    border: 0;
  }
  .events-table td:nth-child(-n + 2) {
    grid-column: 1 / -1;
  }
  .event-resource {
    flex-direction: row;
    flex-wrap: wrap;
    gap: 3px 8px;
    color: var(--sl-text-muted);
  }
  .event-resource span {
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .event-resource span + span {
    align-self: center;
  }
  .events-table td:last-child {
    text-align: right;
  }
}
</style>
