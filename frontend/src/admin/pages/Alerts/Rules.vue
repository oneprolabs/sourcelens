<template>
  <AdminLayout>
    <div class="rules-page">
      <div v-if="isPlatform" class="rules-scope">
        <Shield :size="15" aria-hidden="true" />{{
          t('alertManagement.rules.platformScopeHint')
        }}
      </div>
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('alertManagement.rules.title') }}
            <span
              v-if="ready && !error && ruleCount"
              class="admin-heading-count"
              >{{ ruleCount }}</span
            >
          </h1>
          <p>{{ t('alertManagement.rules.subtitle') }}</p>
        </div>
        <BaseButton size="sm" :disabled="!ready" @click="edit(null)"
          ><Plus :size="14" aria-hidden="true" />{{
            t('alertManagement.rules.addRule')
          }}</BaseButton
        >
      </header>
      <div
        v-if="!loading && !error && (noChannels || unavailableRuleCount)"
        class="rules-warning"
        :class="{ 'rules-warning-with-action': noChannels }"
      >
        <Send v-if="noChannels" :size="16" aria-hidden="true" />
        <TriangleAlert v-else :size="16" aria-hidden="true" />
        <span role="status">
          <template v-if="noChannels">
            <strong>{{ t('alertManagement.rules.noChannelsTitle') }}</strong
            >{{ t('alertManagement.rules.noChannelsConsequence') }}
          </template>
          <template v-else>{{
            t('alertManagement.rules.unavailableWarning', {
              count: unavailableRuleCount
            })
          }}</template>
        </span>
        <router-link
          v-if="noChannels"
          :to="channelsPath"
          class="rules-channel-link"
        >
          {{ t('alertManagement.rules.configureChannels') }}
        </router-link>
      </div>
      <p v-if="error" role="alert" class="text-sm text-danger-700">
        {{ error }}
        <button class="underline" @click="initialize">
          {{ t('common.refresh') }}
        </button>
      </p>
      <BaseLoading v-if="loading" />
      <section
        v-else-if="!rules.length && !searchApplied && !error"
        class="admin-list-panel"
      >
        <div class="rules-empty">
          <span class="rules-empty-icon"
            ><Bell :size="22" aria-hidden="true"
          /></span>
          <h2>{{ t('alertManagement.rules.noRules') }}</h2>
          <p>{{ t('alertManagement.rules.emptyDescription') }}</p>
          <BaseButton :disabled="!ready" @click="edit(null)"
            ><Plus :size="14" aria-hidden="true" />{{
              t('alertManagement.rules.addRule')
            }}</BaseButton
          >
        </div>
      </section>
      <section v-else-if="!error" class="admin-list-panel">
        <div class="admin-list-toolbar rules-toolbar">
          <label class="admin-toolbar-search"
            ><Search :size="14" aria-hidden="true" /><input
              ref="searchControl"
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('alertManagement.rules.search')"
          /></label>
          <button
            v-if="searchApplied"
            type="button"
            class="rules-clear-search"
            @click="clearSearch"
          >
            {{ t('management.memberClearFilters') }}
          </button>
        </div>
        <div
          v-if="rules.length"
          class="rules-table-wrap"
          role="region"
          :aria-label="t('alertManagement.rules.title')"
          tabindex="0"
        >
          <table class="rules-table">
            <thead>
              <tr>
                <th scope="col">{{ t('alertManagement.rules.title') }}</th>
                <th scope="col">{{ t('alertManagement.rules.events') }}</th>
                <th scope="col">{{ t('alertManagement.rules.channel') }}</th>
                <th scope="col">{{ t('alertManagement.rules.enabled') }}</th>
                <th scope="col">
                  <span class="sr-only">{{ t('common.actions') }}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="rule in rules" :key="rule.uuid">
                <td>
                  <div class="rule-identity">
                    <span class="rule-icon"
                      ><Bell :size="16" aria-hidden="true"
                    /></span>
                    <div class="rule-identity-copy">
                      <button
                        type="button"
                        class="rule-name"
                        :data-rule-uuid="rule.uuid"
                        :title="rule.name"
                        @click="edit(rule)"
                      >
                        {{ rule.name }}</button
                      ><span>{{ ruleScope(rule) }}</span>
                    </div>
                  </div>
                </td>
                <td :data-label="t('alertManagement.rules.events')">
                  <div class="rule-events">
                    <span v-for="event in rule.events" :key="event">{{
                      alertEventTypeLabel(event, t)
                    }}</span>
                  </div>
                </td>
                <td :data-label="t('alertManagement.rules.channel')">
                  <div class="rule-channels">
                    <span
                      v-for="channel in ruleChannels(rule)"
                      :key="channel.uuid"
                      :class="{
                        'rule-channel-unavailable': channel.unavailable
                      }"
                      >{{ channel.name }}</span
                    ><span
                      v-if="
                        !rule.subscriptions?.length &&
                        !rule.personal_subscription_enabled
                      "
                      >{{ t('alertManagement.rules.noChannel') }}</span
                    ><span v-if="rule.personal_subscription_enabled">{{
                      t('alertManagement.unified.allowPersonal')
                    }}</span>
                  </div>
                </td>
                <td :data-label="t('alertManagement.rules.enabled')">
                  <button
                    type="button"
                    role="switch"
                    class="rule-toggle"
                    :class="{ 'is-active': rule.enabled }"
                    :aria-label="
                      t('alertManagement.rules.enabled') + ' — ' + rule.name
                    "
                    :aria-checked="!!rule.enabled"
                    :disabled="mutating"
                    @click="toggleRule(rule)"
                  >
                    <span />
                  </button>
                </td>
                <td class="rule-actions">
                  <RowActionMenu
                    :actions="rowActions"
                    :label="t('common.moreActions') + ' — ' + rule.name"
                    mobile-sheet
                    @select="
                      (action, trigger) => handleAction(action, rule, trigger)
                    "
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="rules-empty rules-filter-empty">
          <span class="rules-empty-icon"
            ><Search :size="22" aria-hidden="true"
          /></span>
          <h2>{{ t('management.memberNoResults') }}</h2>
          <p>
            {{
              t('alertManagement.rules.noSearchResults', {
                query: searchApplied
              })
            }}
          </p>
          <BaseButton variant="outline" @click="clearSearch">
            {{ t('management.memberClearFilters') }}
          </BaseButton>
        </div>
        <PaginationBar
          v-if="total"
          prototype
          numbered
          v-model:page-size="pageSize"
          :current-page="page"
          :total="total"
          @page-size-change="changePage(1)"
          @update:current-page="changePage"
        />
      </section>
      <AlertRuleDetail
        :rule="selectedRule"
        :options="options"
        :channels="channels"
        @close="closeRuleDetail"
        @edit="editFromDetail"
      />
      <AlertRuleEditor
        :show="showEditor"
        :value="editing"
        :options="options"
        :catalog="catalog"
        @close="closeEditor"
        @saved="saved"
      />
      <BaseModal
        :show="!!deleteTarget"
        :title="t('alertManagement.rules.delete')"
        :icon="Trash2"
        description-id="alert-rule-delete-description"
        confirmation
        @close="cancelDelete"
      >
        <p
          id="alert-rule-delete-description"
          class="mb-4 text-sm text-theme-secondary"
        >
          {{ t('alertManagement.rules.confirmDelete') }}
        </p>
        <div class="flex justify-end gap-3">
          <BaseButton
            variant="outline"
            :disabled="deleting"
            @click="cancelDelete"
            >{{ t('common.cancel') }}</BaseButton
          ><BaseButton variant="danger" :loading="deleting" @click="remove">{{
            t('common.delete')
          }}</BaseButton>
        </div>
      </BaseModal>
    </div>
  </AdminLayout>
</template>
<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Bell,
  Eye,
  Pencil,
  Plus,
  Search,
  Send,
  Shield,
  Trash2,
  TriangleAlert
} from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { alertsAdminApi } from '@/admin/api'
import { collectPaginatedResults } from '@/api/pagination'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import AlertRuleEditor from './AlertRuleEditor.vue'
import AlertRuleDetail from './AlertRuleDetail.vue'
import {
  alertApiError,
  alertEventTypeLabel,
  alertSubjectLabel
} from './alertOptions'
const { t } = useI18n()
const route = useRoute()
const isPlatform = computed(() => route.meta.console === 'platform')
const channelsPath = computed(() =>
  isPlatform.value
    ? '/management/platform/notifications/channels'
    : '/management/notifier/channels'
)
const searchInput = ref('')
const searchApplied = ref('')
const searchControl = ref(null)
const mutating = ref(false)
const rowActions = computed(() => [
  { key: 'edit', label: t('common.edit'), icon: Pencil },
  { key: 'details', label: t('common.viewDetails'), icon: Eye },
  { key: 'delete', label: t('common.delete'), icon: Trash2, variant: 'danger' }
])
const channels = ref([])
const selectedRule = ref(null)
let detailReturnTarget = null
let deleteReturnTarget = null
const rules = ref([]),
  catalog = ref({}),
  options = ref({
    assistants: [],
    datasources: [],
    lensnodes: [],
    channels: [],
    users: [],
    groups: []
  })
const loading = ref(false),
  ready = ref(false),
  error = ref(''),
  showEditor = ref(false),
  editing = ref(null),
  editorReturnTarget = ref(null),
  deleteTarget = ref(null),
  deleting = ref(false)
const page = ref(1),
  pageSize = ref(20),
  total = ref(0),
  ruleCount = ref(0),
  unavailableRuleCount = ref(0)
const noChannels = computed(() => ready.value && !channels.value.length)
const choices = (rows, identity = 'uuid') =>
  rows.map((row) => ({
    value: row[identity],
    label: row.name || row.username || row.email || String(row[identity])
  }))
async function initialize() {
  loading.value = true
  error.value = ''
  try {
    const [events, scopes, channelRows] = await Promise.all([
      alertsAdminApi.getCatalog(),
      alertsAdminApi.getScopes(),
      collectPaginatedResults((page) =>
        alertsAdminApi.getChannels({ page, page_size: 100 })
      )
    ])
    catalog.value = events
    channels.value = channelRows
    options.value = {
      assistants: choices(scopes.assistants),
      datasources: choices(scopes.datasources),
      lensnodes: choices(scopes.lensnodes),
      channels: channelRows,
      users: choices(scopes.users, 'id'),
      groups: choices(scopes.groups, 'id')
    }
    ready.value = true
    await loadRules()
  } catch (err) {
    error.value = alertApiError(err, t)
  } finally {
    loading.value = false
  }
}
let listRequestId = 0
let searchTimer
async function loadRules() {
  const requestId = ++listRequestId
  try {
    const data = await alertsAdminApi.getRules({
      page: page.value,
      page_size: pageSize.value,
      search: searchApplied.value
    })
    if (requestId !== listRequestId) return
    rules.value = data.results || []
    total.value = data.count || 0
    ruleCount.value = data.rule_count ?? total.value
    unavailableRuleCount.value = data.unavailable_rule_count || 0
  } catch (err) {
    if (requestId === listRequestId) throw err
  }
}
function clearSearch() {
  searchInput.value = ''
  searchControl.value?.focus()
}
watch(searchInput, (value) => {
  clearTimeout(searchTimer)
  listRequestId++
  searchTimer = setTimeout(() => {
    searchApplied.value = value.trim()
    changePage(1)
  }, 250)
})
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  listRequestId++
})
async function changePage(value) {
  page.value = Math.max(1, value)
  try {
    await loadRules()
  } catch (err) {
    error.value = alertApiError(err, t)
  }
}
function ruleChannels(rule) {
  return [
    ...new Set((rule.subscriptions || []).map((item) => item.channel_uuid))
  ].map(
    (uuid) =>
      channels.value.find((channel) => channel.uuid === uuid) || {
        uuid,
        unavailable: true,
        name: t('alertManagement.rules.unavailableChannel')
      }
  )
}
function ruleScope(rule) {
  const resources =
    rule.subject === 'run'
      ? rule.assistants
      : ['sync', 'processing'].includes(rule.subject)
        ? rule.datasources
        : null
  const labels = []
  if (Array.isArray(resources)) {
    labels.push(
      resources.length
        ? t(
            rule.subject === 'run'
              ? 'alertManagement.rules.assistantScopeCount'
              : 'alertManagement.rules.datasourceScopeCount',
            { count: resources.length }
          )
        : t(
            rule.subject === 'run'
              ? 'alertManagement.rules.allAssistants'
              : 'alertManagement.rules.allDatasources'
          )
    )
  } else {
    labels.push(alertSubjectLabel(rule.subject, t))
  }
  if (rule.lensnodes?.length)
    labels.push(
      t('alertManagement.rules.nodeScopeCount', {
        count: rule.lensnodes.length
      })
    )
  return labels.join(' · ')
}
function handleAction(action, rule, trigger) {
  if (action === 'edit') edit(rule, trigger)
  if (action === 'details') {
    detailReturnTarget = trigger
    selectedRule.value = rule
  }
  if (action === 'delete') {
    deleteReturnTarget = trigger
    deleteTarget.value = rule
  }
}
function closeRuleDetail() {
  const uuid = selectedRule.value?.uuid
  selectedRule.value = null
  restoreRuleFocus(detailReturnTarget, uuid)
  detailReturnTarget = null
}
function editFromDetail(rule) {
  edit(rule, detailReturnTarget)
  detailReturnTarget = null
}
async function toggleRule(rule) {
  if (mutating.value) return
  mutating.value = true
  try {
    await alertsAdminApi.updateRule(rule.uuid, { enabled: !rule.enabled })
    await loadRules()
  } catch (err) {
    error.value = alertApiError(err, t, 'alertManagement.rules.saveFailed')
  } finally {
    mutating.value = false
  }
}
function edit(rule, target = document.activeElement) {
  editorReturnTarget.value = target instanceof HTMLElement ? target : null
  selectedRule.value = null
  editing.value = rule
  showEditor.value = true
}
function restoreEditorFocus() {
  restoreRuleFocus(editorReturnTarget.value, editing.value?.uuid)
  editorReturnTarget.value = null
}
function restoreRuleFocus(target, uuid) {
  nextTick(() =>
    nextTick(() => {
      if (target?.isConnected && target !== document.body) {
        target.focus()
        return
      }
      const ruleButton = uuid
        ? [...document.querySelectorAll('.rule-name[data-rule-uuid]')].find(
            (button) => button.dataset.ruleUuid === uuid
          )
        : null
      const fallback = document.querySelector('.rules-page > header button')
      ;(ruleButton || fallback)?.focus()
    })
  )
}
function closeEditor() {
  showEditor.value = false
  restoreEditorFocus()
}
async function saved() {
  showEditor.value = false
  await changePage(page.value)
  restoreEditorFocus()
}
function closeDelete() {
  restoreRuleFocus(deleteReturnTarget, deleteTarget.value?.uuid)
  deleteReturnTarget = null
  deleteTarget.value = null
}
function cancelDelete() {
  if (!deleting.value) closeDelete()
}
async function remove() {
  if (deleting.value || !deleteTarget.value) return
  deleting.value = true
  try {
    await alertsAdminApi.deleteRule(deleteTarget.value.uuid)
    await changePage(1)
    closeDelete()
  } catch (err) {
    error.value = alertApiError(err, t, 'alertManagement.rules.deleteFailed')
  } finally {
    deleting.value = false
  }
}
onMounted(initialize)
</script>

<style scoped>
.rules-page {
  container-type: inline-size;
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 12px;
}
.rules-page .admin-page-heading {
  flex-wrap: wrap;
  gap: 10px;
}
.rules-page .admin-heading-copy {
  gap: 2px 14px;
}
.rules-page .admin-heading-copy p {
  font-size: 12.5px;
}
.rules-page .admin-page-heading > button {
  flex: none;
  margin-inline-start: auto;
}
@container (max-width: 530px) {
  .rules-page .admin-heading-copy {
    flex-basis: 100%;
    min-height: 28px;
  }
}
.rules-scope {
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
:global(:root[data-theme='dark'] .rules-scope) {
  border-color: rgba(127, 176, 245, 0.3);
  color: #7fb0f5;
  background: rgba(127, 176, 245, 0.14);
}
.rules-table-wrap {
  overflow-x: auto;
}
.rules-clear-search {
  min-height: 28px;
  padding-inline: 9px;
  border-radius: 10px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
}
.rules-clear-search:hover {
  color: var(--sl-text-primary);
  background: var(--sl-bg-hover);
}
.rules-warning {
  --rule-warning-text: #c27a0a;
  --rule-warning-surface: #fff4de;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--rule-warning-text) 22%, transparent);
  border-radius: 14px;
  color: var(--rule-warning-text);
  background: var(--rule-warning-surface);
  font-size: 12.5px;
  line-height: 1.55;
}
.rules-warning > svg {
  width: 16px;
  height: 16px;
  flex: none;
  margin-top: 2px;
}
.rules-warning > span {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
}
.rules-warning-with-action {
  align-items: center;
}
.rules-warning-with-action > svg {
  margin-top: 0;
}
.rules-warning strong {
  font-weight: 600;
}
.rules-channel-link {
  display: inline-flex;
  min-height: 30px;
  flex: none;
  align-items: center;
  justify-content: center;
  padding-inline: 13px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 999px;
  color: var(--sl-text-secondary);
  background: var(--sl-bg-surface);
  font-size: 11.5px;
  font-weight: 600;
}
.rules-channel-link:hover {
  background: var(--sl-bg-hover);
}
.rules-channel-link:focus-visible {
  outline: 2px solid var(--sl-brand-strong);
  outline-offset: 2px;
}
:global(:root[data-theme='dark'] .rules-warning) {
  --rule-warning-text: #efb04c;
  --rule-warning-surface: rgb(239 176 76 / 14%);
}
.rules-table {
  width: 100%;
  min-width: 0;
  table-layout: fixed;
  border-collapse: collapse;
}
.rules-table th {
  height: 40px;
  padding: 0 16px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  text-align: left;
}
.rules-table th:nth-child(1) {
  width: 32%;
}
.rules-table th:nth-child(2) {
  width: 29%;
}
.rules-table th:nth-child(3) {
  width: auto;
}
.rules-table th:nth-child(4) {
  width: 74px;
  overflow-wrap: anywhere;
}
.rules-table th:nth-child(5) {
  width: 48px;
}
.rules-table td {
  height: 56px;
  padding: 8px 16px;
  border-top: 1px solid var(--sl-border-default);
  color: var(--sl-text-secondary);
  font-size: 12.5px;
}
.rules-table tr:hover td {
  background: var(--sl-bg-hover);
}
.rules-table td.rule-actions {
  padding-inline: 4px;
}
.rule-identity {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
}
.rule-icon {
  display: grid;
  flex: none;
  width: 34px;
  height: 34px;
  place-items: center;
  border-radius: 8px;
  color: var(--sl-brand-strong);
  background: var(--sl-brand-soft);
}
.rule-identity-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  color: var(--sl-text-muted);
  font-size: 11px;
  overflow-wrap: anywhere;
}
.rule-name {
  overflow: hidden;
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rule-name:hover {
  color: var(--sl-brand-strong);
  text-decoration: underline;
}
.rule-name:focus-visible {
  white-space: normal;
}
.rule-events,
.rule-channels {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  gap: 4px;
  overflow-wrap: anywhere;
}
.rule-events span,
.rule-channels span {
  min-width: 0;
}
.rule-events span {
  padding: 3px 7px;
  border-radius: 5px;
  color: var(--sl-brand-strong);
  background: var(--sl-brand-soft);
  font-size: 11px;
}
.rule-channel-unavailable {
  padding: 3px 7px;
  border-radius: 5px;
  color: #c65b4a;
  background: rgba(198, 91, 74, 0.12);
}
.rule-toggle {
  position: relative;
  width: 34px;
  height: 20px;
  border-radius: 20px;
  background: #dadbe1;
}
.rule-toggle.is-active {
  background: #6584f7;
}
.rule-toggle span {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: white;
  transition: transform 0.15s;
}
.rule-toggle.is-active span {
  transform: translateX(14px);
}
.rule-toggle:focus-visible {
  outline: 2px solid #6584f7;
  outline-offset: 2px;
}
.rule-toggle:disabled {
  opacity: 0.5;
}
.rule-actions {
  text-align: right;
}
.rules-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.rules-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  color: var(--sl-text-subtle);
  background: rgb(var(--sl-bg-selected-rgb));
}
.rules-empty h2 {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.rules-empty p {
  max-width: 46ch;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--sl-text-muted);
  overflow-wrap: anywhere;
}
.rules-empty button {
  min-height: 36px;
  margin-top: 4px;
  padding: 0 18px;
  border-radius: 999px;
  font-size: 12.5px;
}
@media (min-width: 821px) and (max-width: 1100px) {
  .rules-table th,
  .rules-table td {
    padding-inline: 8px;
  }
  .rule-identity {
    gap: 8px;
  }
  .rule-icon {
    width: 30px;
    height: 30px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .rules-page .admin-page-heading > button,
  .rules-clear-search,
  .rules-channel-link,
  .rules-empty button {
    min-height: 44px;
  }
  .rules-warning-with-action {
    padding-block: 7px;
  }
  .rule-toggle {
    min-width: 44px;
    min-height: 44px;
    margin-inline: -5px;
    background-clip: content-box;
    padding: 12px 5px;
  }
  .rule-toggle span {
    top: 14px;
    left: 7px;
  }
}
@media (max-width: 820px) {
  .rules-toolbar:has(.rules-clear-search) {
    row-gap: 4px;
    padding-block: 5px;
  }
  .rules-page .admin-heading-copy p {
    margin-top: 2px;
  }
  .rules-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .rules-table,
  .rules-table tbody,
  .rules-table td {
    display: block;
  }
  .rules-table tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 5px 8px;
    padding: 10px 16px;
    border-top: 1px solid var(--sl-border-default);
  }
  .rules-table tr > td:nth-child(-n + 3) {
    grid-column: 1 / -1;
  }
  .rule-icon {
    width: 30px;
    height: 30px;
  }
  .rules-table td {
    height: auto;
    min-width: 0;
    padding: 0;
    border: 0;
  }
  .rules-table td[data-label] {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .rules-table td[data-label]::before {
    flex: 0 0 70px;
    overflow-wrap: anywhere;
    color: var(--sl-text-muted);
    content: attr(data-label);
  }
  .rules-table td.rule-actions {
    padding: 0;
  }
  .rule-actions :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }
}
</style>
