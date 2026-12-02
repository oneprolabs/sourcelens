<template>
  <AdminLayout>
    <div class="messages-page">
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('alertManagement.messages.title') }}
            <span v-if="messageCount && !error" class="admin-heading-count">{{
              messageCount
            }}</span>
          </h1>
          <p>{{ t('alertManagement.messages.description') }}</p>
        </div>
        <BaseButton @click="openPublisher"
          ><Plus :size="15" aria-hidden="true" />{{
            t('alertManagement.messages.publish')
          }}</BaseButton
        >
      </header>
      <p v-if="published" role="status" class="text-sm text-success-700">
        {{ t('alertManagement.messages.recorded') }}
      </p>
      <BaseLoading v-if="loading && (!messages.length || error)" />
      <div v-else-if="error" class="admin-list-panel alerts-load-error">
        <ListResultState error :error-message="error" @retry="load(page)" />
      </div>
      <div
        v-else-if="
          !messages.length && !searchApplied && !topicApplied && !error
        "
        class="messages-empty"
      >
        <span><Send :size="18" aria-hidden="true" /></span>
        <h2>{{ t('alertManagement.messages.empty') }}</h2>
        <p>{{ t('alertManagement.messages.emptyDescription') }}</p>
        <div class="flex gap-2">
          <BaseButton size="sm" @click="openPublisher"
            ><Plus :size="15" aria-hidden="true" />{{
              t('alertManagement.messages.publish')
            }}</BaseButton
          >
          <BaseButton
            variant="ghost"
            size="sm"
            :loading="loading"
            @click="load(1)"
            >{{ t('common.refresh') }}</BaseButton
          >
        </div>
      </div>
      <section v-else class="admin-list-panel" :aria-busy="loading">
        <div class="admin-list-toolbar messages-toolbar">
          <label class="admin-toolbar-search"
            ><Search :size="14" aria-hidden="true" /><input
              ref="searchControl"
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('alertManagement.messages.search')"
          /></label>
          <button
            ref="topicTrigger"
            type="button"
            class="message-tool-button message-topic-toggle"
            :class="{ 'is-set': topicApplied }"
            :aria-expanded="showTopic"
            aria-controls="message-topic-filter"
            :aria-label="t('alertManagement.messages.topic')"
            :aria-description="topicApplied || undefined"
            :title="topicApplied || t('alertManagement.messages.topic')"
            @click="toggleTopic"
          >
            <SlidersHorizontal :size="15" aria-hidden="true" />
          </button>
          <BaseButton
            v-if="searchInput || searchApplied || topic || topicApplied"
            class="message-tool-button"
            variant="ghost"
            size="sm"
            :aria-label="t('catalog.clearAll')"
            :title="t('catalog.clearAll')"
            @click="clearFilters"
            ><FilterX :size="15" aria-hidden="true"
          /></BaseButton>
          <BaseButton
            class="message-tool-button"
            variant="ghost"
            size="sm"
            :loading="loading"
            :aria-label="t('common.refresh')"
            :title="t('common.refresh')"
            @click="load(page)"
            ><RefreshCw :size="15" aria-hidden="true"
          /></BaseButton>
          <form
            v-show="showTopic"
            id="message-topic-filter"
            class="message-topic-filter"
            @keydown.esc.prevent="closeTopic"
            @submit.prevent="applyTopic"
          >
            <input
              ref="topicControl"
              v-model="topic"
              :aria-label="t('alertManagement.messages.topic')"
              :placeholder="t('alertManagement.messages.topic')"
            />
            <BaseButton type="submit" variant="outline" size="sm">{{
              t('common.search')
            }}</BaseButton>
          </form>
        </div>
        <div
          v-if="messages.length"
          class="messages-table-wrap"
          role="region"
          :aria-label="t('alertManagement.messages.title')"
          tabindex="0"
        >
          <table class="messages-table" role="table">
            <thead role="rowgroup">
              <tr role="row">
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.messages.messageTitle') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.messages.topic') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.messages.matching') }}
                </th>
                <th scope="col" role="columnheader">
                  {{ t('alertManagement.messages.createdAt') }}
                </th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              <tr v-for="row in messages" :key="row.uuid" role="row">
                <td role="cell">
                  <details class="message-details">
                    <summary>
                      <span class="message-icon"
                        ><Send :size="17" aria-hidden="true"
                      /></span>
                      <span class="message-summary-copy">
                        <span class="message-title" :title="row.title">{{
                          row.title
                        }}</span>
                        <span class="message-mobile-topic" :title="row.topic">{{
                          row.topic
                        }}</span>
                      </span>
                    </summary>
                    <div class="message-body">
                      <p>{{ row.body }}</p>
                      <p class="message-key">
                        {{ t('alertManagement.messages.businessKey') }}:
                        {{ row.idempotency_key }}
                      </p>
                    </div>
                  </details>
                </td>
                <td
                  class="message-topic-cell"
                  role="cell"
                  :data-label="t('alertManagement.messages.topic')"
                >
                  <span class="message-topic" :title="row.topic">{{
                    row.topic
                  }}</span>
                </td>
                <td
                  role="cell"
                  :data-label="t('alertManagement.messages.matching')"
                >
                  <span
                    class="message-status"
                    :class="{ 'is-processed': row.processed_at }"
                    >{{
                      t(
                        row.processed_at
                          ? 'alertManagement.messages.processed'
                          : 'alertManagement.messages.pending'
                      )
                    }}</span
                  ><router-link
                    class="message-link"
                    :to="{
                      path: route.path.startsWith('/management/platform/')
                        ? '/management/platform/notifications/events'
                        : '/management/alerts/events',
                      query: {
                        subject: 'message',
                        source_uuid: row.source_uuid
                      }
                    }"
                    >{{ t('alertManagement.messages.deliveries') }}</router-link
                  >
                </td>
                <td
                  role="cell"
                  :data-label="t('alertManagement.messages.createdAt')"
                >
                  <time
                    :datetime="row.created_at"
                    :title="new Date(row.created_at).toLocaleString()"
                    >{{ formatRelativeTime(row.created_at, locale) }}</time
                  >
                  <p class="message-publisher" :title="row.publisher_name">
                    {{ row.publisher_name }}
                  </p>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <ListResultState
          v-else-if="!loading"
          class="messages-filter-empty"
          :query="searchApplied"
          @clear="clearFilters"
        />
        <PaginationBar
          v-if="total"
          prototype
          v-model:page-size="pageSize"
          :current-page="page"
          :total="total"
          @page-size-change="load(1)"
          @prev="load(page - 1)"
          @next="load(page + 1)"
        />
      </section>
      <BaseDrawer
        :show="showPublisher"
        :title="t('alertManagement.messages.publish')"
        width="5xl"
        panel-class="message-publisher-drawer"
        @close="showPublisher = false"
      >
        <form
          id="alert-message-form"
          class="message-publisher-form"
          @submit.prevent="publish"
        >
          <BaseInput
            v-model="form.title"
            :label="t('alertManagement.messages.messageTitle')"
            maxlength="200"
            required
          />
          <label class="block text-sm font-medium text-theme"
            >{{ t('alertManagement.messages.body')
            }}<textarea
              v-model="form.body"
              rows="6"
              maxlength="12000"
              required
              class="mt-1 block w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-theme shadow-sm focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
            />
          </label>
          <div class="message-delivery-fields">
            <BaseInput
              v-model="form.topic"
              :label="t('alertManagement.messages.topic')"
              placeholder="release.ready"
              maxlength="120"
              required
            />
            <BaseInput
              v-model="form.idempotency_key"
              :label="t('alertManagement.messages.businessKey')"
              maxlength="160"
              required
            />
          </div>
          <p class="text-xs text-theme-muted">
            {{ t('alertManagement.messages.keyHint') }}
          </p>
          <section class="message-translations">
            <h2 class="text-sm font-semibold text-theme">
              {{ t('alertManagement.messages.otherLanguages') }}
            </h2>
            <p class="message-translation-hint">
              {{ t('alertManagement.diagnosis.translationHint') }}
            </p>
            <div
              v-for="(translation, language) in form.translations"
              :key="language"
              class="message-translation"
              role="group"
              :aria-label="translationLanguages[language]"
            >
              <div class="message-translation-heading">
                <p class="text-sm font-semibold text-theme">
                  {{ translationLanguages[language] }}
                </p>
                <BaseButton
                  type="button"
                  variant="ghost"
                  size="sm"
                  :aria-label="
                    t('alertManagement.messages.removeTranslation', {
                      language: translationLanguages[language]
                    })
                  "
                  @click="removeTranslation(language)"
                  >{{ t('common.delete') }}</BaseButton
                >
              </div>
              <BaseInput
                v-model="translation.title"
                :label="t('alertManagement.messages.messageTitle')"
                maxlength="200"
                :required="Boolean(translation.body.trim())"
              />
              <label class="block text-sm font-medium text-theme"
                >{{ t('alertManagement.messages.body') }}
                <textarea
                  v-model="translation.body"
                  rows="3"
                  maxlength="12000"
                  :required="Boolean(translation.title.trim())"
                  class="mt-1 block w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-theme shadow-sm focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
                />
              </label>
            </div>
            <div
              v-if="availableLanguages.length"
              class="message-translation-add"
            >
              <BaseSelect
                v-model="selectedTranslationLanguage"
                :aria-label="t('alertManagement.messages.translationLanguage')"
                :full-width="false"
                size="sm"
              >
                <option
                  v-for="language in availableLanguages"
                  :key="language"
                  :value="language"
                >
                  {{ translationLanguages[language] }}
                </option>
              </BaseSelect>
              <BaseButton
                type="button"
                variant="outline"
                size="sm"
                @click="addTranslation"
              >
                <Plus :size="14" aria-hidden="true" />
                {{ t('alertManagement.messages.addTranslation') }}
              </BaseButton>
            </div>
          </section>
          <p
            v-if="publishError"
            role="alert"
            class="break-words text-sm text-danger-700"
          >
            {{ publishError }}
          </p>
        </form>
        <template #footer>
          <div class="message-publisher-footer">
            <BaseButton
              type="submit"
              form="alert-message-form"
              :loading="publishing"
              >{{ t('alertManagement.messages.publish') }}</BaseButton
            ><BaseButton
              type="button"
              variant="outline"
              :disabled="publishing"
              @click="showPublisher = false"
              >{{ t('common.cancel') }}</BaseButton
            >
          </div>
        </template>
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>
<script setup>
import { useRoute } from 'vue-router'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  FilterX,
  Plus,
  RefreshCw,
  Search,
  Send,
  SlidersHorizontal
} from '@lucide/vue'
import { formatRelativeTime } from '@/utils/timezone'
import { alertsAdminApi } from '@/admin/api'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import ListResultState from '@/pages/lens/components/ListResultState.vue'
import { alertApiError, alertPublicationError } from './alertOptions'
import { generateUUID } from '@/utils/uuid'
const route = useRoute()
const { t, locale } = useI18n()
const messages = ref([]),
  topic = ref(''),
  topicApplied = ref(''),
  page = ref(1),
  pageSize = ref(20),
  total = ref(0),
  messageCount = ref(0)
const loading = ref(false),
  error = ref(''),
  showPublisher = ref(false),
  publishing = ref(false),
  publishError = ref(''),
  published = ref(false)
const form = ref({
  topic: '',
  idempotency_key: '',
  title: '',
  body: '',
  translations: {}
})
const translationLanguages = {
  'zh-CN': '简体中文',
  'en-US': 'English',
  es: 'Español'
}
const selectedTranslationLanguage = ref('zh-CN')
const availableLanguages = computed(() =>
  Object.keys(translationLanguages).filter(
    (language) => !(language in form.value.translations)
  )
)
const searchInput = ref(''),
  searchApplied = ref('')
const showTopic = ref(false),
  topicTrigger = ref(null),
  topicControl = ref(null),
  searchControl = ref(null)
let requestId = 0,
  searchTimer
watch(
  searchInput,
  (value) => {
    clearTimeout(searchTimer)
    requestId++
    searchTimer = setTimeout(() => {
      searchApplied.value = value.trim()
      load(1)
    }, 250)
  },
  { flush: 'sync' }
)
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  requestId++
})
async function load(value = 1) {
  const currentRequest = ++requestId
  page.value = Math.max(1, value)
  loading.value = true
  try {
    const data = await alertsAdminApi.getMessages({
      page: page.value,
      page_size: pageSize.value,
      search: searchApplied.value || undefined,
      topic: topicApplied.value || undefined
    })
    if (currentRequest !== requestId) return
    messages.value = data.results || []
    total.value = data.count || 0
    messageCount.value = data.message_count ?? data.count ?? 0
    error.value = ''
  } catch (err) {
    if (currentRequest === requestId) error.value = alertApiError(err, t)
  } finally {
    if (currentRequest === requestId) loading.value = false
  }
}
function applyTopic() {
  topicApplied.value = topic.value.trim()
  load(1)
}
function toggleTopic() {
  if (showTopic.value) closeTopic()
  else {
    showTopic.value = true
    nextTick(() => topicControl.value?.focus())
  }
}
function closeTopic() {
  showTopic.value = false
  topicTrigger.value?.focus()
}
function clearFilters() {
  searchInput.value = ''
  clearTimeout(searchTimer)
  searchApplied.value = ''
  topic.value = ''
  topicApplied.value = ''
  showTopic.value = false
  load(1)
  nextTick(() => searchControl.value?.focus())
}
function openPublisher() {
  form.value = {
    topic: topic.value.trim(),
    idempotency_key: generateUUID(),
    title: '',
    body: '',
    translations: {}
  }
  selectedTranslationLanguage.value = 'zh-CN'
  publishError.value = ''
  published.value = false
  showPublisher.value = true
}
function addTranslation() {
  const language = selectedTranslationLanguage.value
  if (!availableLanguages.value.includes(language)) return
  form.value.translations[language] = { title: '', body: '' }
  selectedTranslationLanguage.value = availableLanguages.value[0] || ''
}
function removeTranslation(language) {
  delete form.value.translations[language]
  if (!selectedTranslationLanguage.value) {
    selectedTranslationLanguage.value = language
  }
}
async function publish() {
  if (publishing.value) return
  publishing.value = true
  publishError.value = ''
  try {
    await alertsAdminApi.publishMessage({
      ...form.value,
      translations: Object.fromEntries(
        Object.entries(form.value.translations).filter(
          ([, value]) => value.title.trim() || value.body.trim()
        )
      )
    })
    showPublisher.value = false
    published.value = true
    searchInput.value = ''
    searchApplied.value = ''
    topic.value = form.value.topic
    topicApplied.value = form.value.topic.trim()
    await load(1)
  } catch (err) {
    publishError.value = alertPublicationError(err, t)
  } finally {
    publishing.value = false
  }
}
onMounted(load)
</script>

<style scoped>
:global(:root:has(.layout-admin) [data-drawer-panel].message-publisher-drawer) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}
:global(.message-publisher-drawer [data-drawer-header]) {
  min-height: 59px;
  padding: 14px 18px;
}
:global(.message-publisher-drawer [data-drawer-header] h2) {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
}
:global(.message-publisher-drawer [data-drawer-header] button) {
  width: 30px;
  height: 30px;
  padding: 5px;
}
:global(.message-publisher-drawer [data-drawer-header] button:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
:global(.message-publisher-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.message-publisher-drawer [data-drawer-body]::-webkit-scrollbar) {
  width: 8px;
}
:global(.message-publisher-drawer [data-drawer-body]::-webkit-scrollbar-thumb) {
  border-radius: 4px;
  background: var(--sl-border-strong);
}
:global(.message-publisher-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
:global(.message-publisher-drawer [data-drawer-footer] [data-ui-button]) {
  height: 34px;
  padding: 0 14px;
  border-radius: 8px;
}
.message-publisher-form {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 16px;
}
.message-publisher-form :deep(label) {
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.message-publisher-form :deep(.space-y-1 > :not([hidden]) ~ :not([hidden])) {
  margin-top: 6px;
}
.message-publisher-form :deep(input),
.message-publisher-form textarea {
  border-color: var(--sl-border-strong);
  border-radius: 8px;
  font-size: 13px;
  font-weight: 400;
  box-shadow: none;
}
.message-publisher-form :deep(input) {
  height: var(--sl-dropdown-height);
  padding: 0 10px;
  line-height: 1;
}
.message-publisher-form :deep(input:focus),
.message-publisher-form textarea:focus {
  border-color: var(--sl-accent);
  box-shadow: 0 0 0 2px rgba(var(--sl-accent-rgb), 0.2);
}
.message-publisher-form textarea {
  height: 110px;
  margin-top: 6px;
  padding: 9px 10px;
  line-height: 1.6;
}
.message-translation textarea {
  height: 80px;
}
.message-delivery-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.message-translations {
  min-width: 0;
}
.message-translations > h2 {
  color: var(--sl-text-muted);
  font:
    600 10px / 1 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.message-translation-hint {
  margin: 10px 0;
  padding: 12px 14px;
  border-radius: 8px;
  color: var(--sl-text-muted);
  background: var(--sl-bg-canvas);
  font-size: 12.5px;
  line-height: 1.65;
}
.message-translation {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 12px 0;
  padding: 12px 14px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
}
.message-translation-heading,
.message-translation-add {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.message-translation-heading {
  justify-content: space-between;
}
.message-translation-add :deep([role='combobox']) {
  border-color: var(--sl-border-default);
  border-radius: 8px;
  color: var(--sl-text-primary);
  background: var(--sl-bg-surface);
}
.message-translation-add :deep([data-ui-button]),
.message-translation-heading :deep([data-ui-button]) {
  border-color: var(--sl-border-default);
  color: var(--sl-text-secondary);
}
.message-translation-add :deep([data-ui-button]) {
  min-height: var(--sl-dropdown-height);
  height: var(--sl-dropdown-height);
  gap: 6px;
  padding: 0 10px;
  border-color: var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-surface);
  font-size: 11.5px;
  line-height: 1;
}
.message-publisher-footer {
  display: flex;
  width: 100%;
  gap: 8px;
}
.messages-page {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.messages-page .admin-page-heading {
  align-items: flex-start;
}
.messages-page .admin-page-heading > button {
  flex: none;
}
@media (width > 820px) {
  :global(.message-publisher-drawer[data-drawer-panel]) {
    border-inline-start: 1px solid var(--sl-border-default);
  }
  .messages-page .admin-heading-copy {
    min-height: 36px;
    align-items: center;
    flex-wrap: nowrap;
  }
  .messages-page .admin-heading-copy h1 {
    flex: none;
  }
}
@media (821px <= width <= 900px) {
  .messages-page .admin-heading-copy > p {
    line-height: 18px;
  }
}
.alerts-load-error {
  border-radius: 16px;
}
.alerts-load-error :deep(.catalog-list-state) {
  min-height: 313px;
  justify-content: center;
}
.messages-table-wrap {
  container: messages-table / inline-size;
}
.messages-toolbar .admin-toolbar-search {
  min-width: 0;
  flex: 0 1 min(280px, calc(100% - 3 * var(--sl-dropdown-height) - 24px));
  height: var(--sl-dropdown-height);
}
.messages-toolbar .message-tool-button {
  display: grid;
  width: var(--sl-dropdown-height);
  height: var(--sl-dropdown-height);
  flex: none;
  place-items: center;
  padding: 0;
  border-radius: 8px;
  color: var(--sl-text-muted);
}
.message-topic-toggle {
  position: relative;
  border: 1px dashed var(--sl-border-strong);
}
.message-topic-toggle:hover,
.message-topic-toggle[aria-expanded='true'],
.message-topic-toggle.is-set {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.message-topic-toggle.is-set::after {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--sl-accent);
  content: '';
}
.message-topic-filter {
  display: flex;
  min-width: 0;
  flex: 0 0 100%;
  align-items: center;
  gap: 8px;
}
.message-topic-filter input {
  width: 100%;
  max-width: 280px;
  min-width: 0;
  height: var(--sl-dropdown-height);
  padding: 0 10px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  color: var(--sl-text-primary);
  background: var(--sl-bg-surface);
  font-size: 12px;
}
.message-topic-filter :deep([data-ui-button]) {
  min-height: var(--sl-dropdown-height);
}
.admin-list-panel .messages-table {
  display: block;
  width: 100%;
  min-width: 0;
  border-collapse: collapse;
}
.messages-table thead,
.messages-table tbody {
  display: block;
}
.messages-table tr {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 110px 100px 100px;
  align-items: center;
  gap: 16px;
  padding: 0 16px;
}
.messages-table thead tr {
  height: 40px;
}
.messages-table tbody tr {
  box-sizing: border-box;
  min-height: 56px;
  border-top: 1px solid var(--sl-border-default);
}
.messages-table th {
  height: auto;
  padding: 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  text-align: left;
}
.messages-table td {
  min-width: 0;
  height: auto;
  padding: 8px 0;
  border: 0;
  color: var(--sl-text-muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.messages-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.message-details summary {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  list-style: none;
}
.message-details summary::-webkit-details-marker {
  display: none;
}
.message-summary-copy {
  min-width: 0;
}
.message-mobile-topic {
  display: none;
}
.message-details[open] :is(.message-title, .message-mobile-topic) {
  overflow-wrap: anywhere;
  white-space: normal;
}
.message-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex: none;
  place-items: center;
  border-radius: 8px;
  color: var(--sl-text-muted);
  background: var(--sl-bg-canvas);
}
.message-title {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: var(--sl-text-primary);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.message-body {
  padding: 10px 0 4px 46px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.message-key,
.message-publisher {
  color: var(--sl-text-subtle);
  font-size: 11px;
}
.message-topic,
.message-publisher {
  display: block;
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.message-status {
  display: block;
  color: var(--sl-text-secondary);
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1;
}
.message-status::before {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 6px;
  border-radius: 50%;
  background: #c27a0a;
  content: '';
}
.message-status.is-processed::before {
  background: #1fa56f;
}
.message-link {
  color: var(--sl-brand-strong);
  font-size: 11px;
}
.message-link:hover {
  text-decoration: underline;
}
.messages-table time {
  font-size: 13px;
  line-height: 1.4;
}
.messages-filter-empty {
  min-height: 291px;
  justify-content: center;
}
.messages-filter-empty :deep(.catalog-list-state-icon) {
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.messages-empty {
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
.messages-empty > span {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  color: var(--sl-text-muted);
  background: var(--sl-bg-canvas);
}
.messages-empty h2 {
  font-size: 14px;
  font-weight: 600;
}
.messages-empty p {
  max-width: 360px;
  color: var(--sl-text-muted);
  font-size: 12px;
}
@media (width > 820px) {
  @container messages-table (max-width: 700px) {
    .messages-table tr {
      grid-template-columns: minmax(0, 2fr) repeat(3, minmax(0, 1fr));
      gap: 10px;
    }
    .messages-table th {
      overflow-wrap: anywhere;
    }
  }
}
@media (max-width: 820px) {
  .messages-page .admin-page-heading {
    row-gap: 9px;
  }
  .messages-toolbar .admin-toolbar-search {
    flex: 1 1 80px;
  }
  .message-delivery-fields {
    grid-template-columns: 1fr;
  }
  .admin-list-panel .messages-table {
    min-width: 0;
  }
  .messages-table thead {
    display: none;
  }
  .messages-table,
  .messages-table tbody,
  .messages-table tr,
  .messages-table td {
    display: block;
  }
  .messages-table tbody tr {
    padding: 8px 14px 10px;
    border-top: 1px solid var(--sl-border-default);
  }
  .messages-table td {
    height: auto;
    padding: 2px 0;
    border: 0;
  }
  .messages-table td[data-label] {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .messages-table td[data-label]::before {
    width: 72px;
    flex: none;
    color: var(--sl-text-muted);
    content: attr(data-label);
  }
  .messages-table td.message-topic-cell {
    display: none;
  }
  .message-mobile-topic {
    display: block;
    overflow: hidden;
    color: var(--sl-text-muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .message-details summary {
    min-height: 44px;
    gap: 10px;
  }
  .message-icon {
    width: 30px;
    height: 30px;
  }
  .message-icon svg {
    width: 15px;
    height: 15px;
  }
  .message-body {
    padding-left: 40px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .messages-page .admin-page-heading > button {
    height: var(--sl-dropdown-height);
  }
  :global(.message-publisher-drawer [data-drawer-header]) {
    padding-block: 7px;
  }
  :global(.message-publisher-drawer [data-drawer-header] button) {
    width: var(--sl-dropdown-height);
    height: var(--sl-dropdown-height);
  }
  :global(.message-publisher-drawer [data-drawer-footer] [data-ui-button]) {
    height: var(--sl-dropdown-height);
  }
  .message-translation-heading :deep([data-ui-button]) {
    min-height: var(--sl-dropdown-height);
  }
}
@media (max-width: 820px) {
  :global(.message-publisher-drawer [data-drawer-header]) {
    min-height: 55px;
    padding: 5px 12px;
  }
  :global(.message-publisher-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.message-publisher-drawer [data-drawer-footer]) {
    padding: 5px 12px;
  }
}
</style>
