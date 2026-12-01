<template>
  <AdminLayout>
    <div class="admin-list-page env-variables-page">
      <header class="admin-page-heading admin-page-heading--wrap-actions">
        <div class="admin-heading-copy">
          <h1
            ref="pageTitle"
            tabindex="-1"
            :aria-describedby="totalPages > 1 ? 'env-page-position' : undefined"
          >
            {{ t('lensAdmin.pages.environmentVariables.title') }}
            <span
              v-if="!loading && !loadError && rows.length"
              class="admin-heading-count"
              >{{ rows.length }}</span
            >
          </h1>
          <span v-if="totalPages > 1" id="env-page-position" class="sr-only">
            {{
              t('common.pagination.page', {
                current: n(currentPage),
                total: n(totalPages)
              })
            }}
          </span>
          <p>{{ t('lensAdmin.pages.environmentVariables.description') }}</p>
        </div>
        <BaseButton size="sm" :disabled="readonly" @click="startCreate">
          <Plus :size="14" aria-hidden="true" />
          {{ t('lensAdmin.pages.environmentVariables.action') }}
        </BaseButton>
      </header>
      <section ref="listPanel" class="admin-list-panel">
        <div
          v-if="!loading && !loadError && rows.length"
          class="admin-list-toolbar env-toolbar"
        >
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('lensAdmin.columns.status')"
            @focusin="revealFocusedStatus"
          >
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              :aria-pressed="statusFilter === tab.value"
              @click="statusFilter = tab.value"
            >
              {{ tab.label }} <small>{{ tab.count }}</small>
            </button>
          </div>
          <label class="admin-toolbar-search">
            <Search :size="14" aria-hidden="true" />
            <input
              ref="searchInput"
              v-model="searchQuery"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="
                t('lensAdmin.environmentVariables.searchPlaceholder')
              "
            />
          </label>
          <button
            v-if="searchQuery.trim() || statusFilter !== 'all'"
            type="button"
            class="env-reset-filters"
            :aria-label="t('management.memberClearFilters')"
            @click="resetFilters"
          >
            {{ t('catalog.clearAll') }}
          </button>
        </div>
        <div class="env-content">
          <span v-if="loading && loadError" class="sr-only" role="status">
            {{ t('common.loading') }}
          </span>
          <div
            v-if="loading && !loadError"
            class="env-list-skeleton"
            role="status"
          >
            <span class="sr-only">{{ t('common.loading') }}</span>
            <div
              v-for="index in 7"
              :key="index"
              class="env-skeleton-row"
              aria-hidden="true"
            >
              <span class="env-skeleton-block size-[30px] rounded-md" />
              <span class="grid gap-1.5">
                <span class="env-skeleton-block h-3 w-3/5" />
                <span class="env-skeleton-block h-[9px] w-[35%]" />
              </span>
              <span class="env-skeleton-block h-3.5" />
              <span class="env-skeleton-block h-3.5" />
            </div>
          </div>
          <ListResultState
            v-else-if="loadError"
            class="env-list-error"
            error
            :error-message="t('lensAdmin.environmentVariables.loadError')"
          >
            <template #retry-action>
              <BaseButton
                size="sm"
                class="env-retry"
                :aria-disabled="loading"
                @click="retryList"
              >
                <RefreshCw
                  :size="14"
                  :class="{ 'motion-safe:animate-spin': loading }"
                  aria-hidden="true"
                />
                {{ t('common.tryAgain') }}
              </BaseButton>
            </template>
          </ListResultState>
          <div v-else-if="rows.length === 0" class="env-empty">
            <span class="env-empty-icon"
              ><KeyRound :size="22" aria-hidden="true"
            /></span>
            <h2>{{ t('lensAdmin.environmentVariables.emptyTitle') }}</h2>
            <p>{{ t('lensAdmin.environmentVariables.emptyHint') }}</p>
            <BaseButton size="sm" :disabled="readonly" @click="startCreate">
              <Plus :size="14" aria-hidden="true" />
              {{ t('lensAdmin.pages.environmentVariables.action') }}
            </BaseButton>
          </div>
          <ListResultState
            v-else-if="filteredRows.length === 0"
            :query="searchQuery"
            @clear="resetFilters"
          />
          <div
            v-else
            class="env-list relative overflow-x-auto bg-surface"
            data-testid="environment-variables-list"
          >
            <table class="env-table w-full table-fixed divide-y divide-line">
              <colgroup>
                <col class="env-name-col" />
                <col />
                <col class="env-assistants-col" />
                <col class="env-status-col" />
                <col class="env-updated-col" />
                <col class="env-actions-col" />
              </colgroup>
              <thead class="bg-surface-sunken">
                <tr>
                  <th
                    v-for="(column, index) in activeColumns"
                    :key="column"
                    class="table-head"
                    :title="compactColumnLabels[index] ? column : undefined"
                  >
                    <input
                      v-if="index === 0"
                      type="checkbox"
                      class="env-checkbox"
                      :aria-label="
                        t('lensAdmin.environmentVariables.selectPage')
                      "
                      :checked="allPageSelected"
                      :indeterminate="somePageSelected && !allPageSelected"
                      @change="togglePageSelection($event.target.checked)"
                    />
                    <span
                      v-if="compactColumnLabels[index]"
                      class="env-column-short"
                      aria-hidden="true"
                    >
                      {{ compactColumnLabels[index] }}
                    </span>
                    <span
                      :class="{ 'env-column-full': compactColumnLabels[index] }"
                      >{{ column }}</span
                    >
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                <tr
                  v-for="row in pagedRows"
                  :key="row.uuid"
                  :data-environment-set="row.uuid"
                  class="transition-colors hover:bg-line-soft"
                  :class="{ 'env-selected': selectedUuids.includes(row.uuid) }"
                  @click="openRow(row)"
                >
                  <td class="table-cell" :data-label="activeColumns[0]">
                    <div class="env-identity">
                      <input
                        v-model="selectedUuids"
                        type="checkbox"
                        class="env-checkbox"
                        :value="row.uuid"
                        @click.stop
                        :aria-label="
                          t('lensAdmin.environmentVariables.selectSet', {
                            name: row.name
                          })
                        "
                      />
                      <span class="env-icon"
                        ><KeyRound aria-hidden="true"
                      /></span>
                      <div class="min-w-0">
                        <button
                          type="button"
                          class="env-name block max-w-full truncate text-left text-ink-900 hover:underline"
                          :title="row.name"
                          @click.stop="openRow(row)"
                        >
                          {{ row.name }}
                        </button>
                        <div class="env-key-count font-mono text-ink-500">
                          {{
                            t('lensAdmin.environmentVariables.keyCount', {
                              count: row.keys?.length || 0
                            })
                          }}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td
                    class="table-cell env-keys-cell"
                    :data-label="activeColumns[1]"
                  >
                    <div v-if="row.keys?.length" class="flex flex-wrap gap-1.5">
                      <span
                        v-for="key in row.keys"
                        :key="key"
                        class="env-key inline-flex max-w-full items-center font-mono"
                        :title="key"
                      >
                        <span class="truncate">{{ key }}</span>
                      </span>
                    </div>
                    <span v-else class="text-xs text-ink-400">{{
                      emptyValue
                    }}</span>
                  </td>
                  <td class="table-cell" :data-label="activeColumns[2]">
                    <span
                      v-if="environmentAssistantCount(row)"
                      :title="row.usages.map(usageTitle).join('\n')"
                    >
                      {{
                        t('lensAdmin.environmentVariables.assistantCount', {
                          count: environmentAssistantCount(row)
                        })
                      }}
                    </span>
                    <span v-else class="text-xs text-ink-400">{{
                      emptyValue
                    }}</span>
                  </td>
                  <td class="table-cell" :data-label="activeColumns[3]">
                    <span class="env-status">
                      <span
                        class="env-status-dot"
                        :class="{ 'is-enabled': row.enabled }"
                        aria-hidden="true"
                      />
                      {{
                        t(
                          row.enabled
                            ? 'lensAdmin.environmentVariables.enabled'
                            : 'lensAdmin.environmentVariables.disabled'
                        )
                      }}
                    </span>
                  </td>
                  <td
                    class="table-cell"
                    :data-label="activeColumns[4]"
                    :title="formatDate(row.updated_at)"
                  >
                    {{ relativeDate(row.updated_at) }}
                  </td>
                  <td
                    class="table-cell env-actions-cell"
                    :data-label="activeColumns[5]"
                    @click.stop
                  >
                    <div class="flex justify-end">
                      <button
                        v-if="readonly"
                        type="button"
                        class="env-view-action inline-flex shrink-0 items-center justify-center rounded-md border border-transparent text-ink-500 transition-colors hover:border-line hover:bg-line-soft hover:text-ink-900 focus:outline-none focus:ring-2 focus:ring-brand-500/30"
                        :aria-label="
                          t('lensAdmin.environmentVariables.viewAction', {
                            name: row.name
                          })
                        "
                        :title="
                          t('lensAdmin.environmentVariables.viewAction', {
                            name: row.name
                          })
                        "
                        @click="openView(row)"
                      >
                        <EyeIcon class="h-4 w-4" />
                      </button>
                      <RowActionMenu
                        v-else
                        :actions="rowActions"
                        icon-anchor
                        mobile-sheet
                        @select="
                          (action, trigger) =>
                            handleRowAction(row, action, trigger)
                        "
                      />
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <PaginationBar
            v-if="!loading && !loadError"
            prototype
            numbered
            class="env-pagination"
            :class="{
              'env-pagination-centered':
                totalPages > 1 && totalPages <= 3 && !selectedUuids.length
            }"
            :current-page="currentPage"
            :page-size="pageSize"
            :total="filteredRows.length"
            @update:current-page="changePage"
            @update:page-size="changePageSize"
          >
            <template #summary>
              <span v-if="selectedUuids.length">
                ·
                {{
                  t('lensAdmin.environmentVariables.selected', {
                    count: selectedUuids.length
                  })
                }}</span
              >
            </template>
          </PaginationBar>
        </div>
      </section>

      <BaseDrawer
        :show="showDrawer"
        :title="drawerTitle"
        :subtitle="drawerSubtitle"
        width="5xl"
        panel-class="platform-summary-drawer environment-set-drawer"
        @close="closeDrawer"
      >
        <form
          id="environment-set-form"
          class="env-set-form"
          novalidate
          @input="formFailure = null"
          @submit.prevent="save"
        >
          <div class="env-security-note">
            <LockKeyhole :size="16" aria-hidden="true" />
            <span>{{ t('lensAdmin.environmentVariables.securityHint') }}</span>
          </div>
          <div class="env-set-fields">
            <FormRow
              :label="t('lensAdmin.fields.name')"
              for-id="env-set-name"
              required
            >
              <input
                id="env-set-name"
                v-model="form.name"
                class="form-input"
                required
              />
            </FormRow>
            <FormRow
              :label="t('lensAdmin.fields.description')"
              for-id="env-set-description"
            >
              <input
                id="env-set-description"
                v-model="form.description"
                class="form-input"
              />
            </FormRow>
          </div>
          <section
            class="env-form-values"
            :aria-label="t('lensAdmin.environmentVariables.values')"
          >
            <h3>{{ t('lensAdmin.environmentVariables.values') }}</h3>
            <div
              v-for="(item, index) in form.values"
              :key="index"
              class="env-value-row"
            >
              <span
                v-if="item.existing"
                class="env-existing-key"
                :title="item.key"
                >{{ item.key }}</span
              >
              <input
                v-else
                v-model.trim="item.key"
                class="form-input font-mono"
                :pattern="SHELL_ENVIRONMENT_NAME_PATTERN"
                :placeholder="t('lensAdmin.skills.environmentKey')"
                :aria-label="t('lensAdmin.skills.environmentKey')"
                required
              />
              <input
                :value="
                  hasRevealedValue(item)
                    ? editRevealedValues.get(item.key)
                    : item.value
                "
                class="form-input font-mono"
                :type="hasRevealedValue(item) ? 'text' : 'password'"
                autocomplete="new-password"
                :readonly="item.existing && !item.modified"
                :placeholder="
                  item.existing && !item.modified
                    ? '••••••••'
                    : t('lensAdmin.environmentVariables.value')
                "
                :aria-label="t('lensAdmin.environmentVariables.value')"
                @input="item.value = $event.target.value"
              />
              <BaseButton
                v-if="item.existing && !item.modified"
                class="env-value-replace"
                size="sm"
                variant="outline"
                @click="replaceValue(item, $event)"
              >
                {{ t('lensAdmin.environmentVariables.replaceValue') }}
              </BaseButton>
              <BaseButton
                size="sm"
                variant="ghost"
                :aria-label="t('common.delete')"
                @click="removeValue(index)"
              >
                <Trash2 :size="13" aria-hidden="true" />
              </BaseButton>
            </div>
            <div class="env-value-actions">
              <BaseButton size="sm" variant="outline" @click="addValue">
                <Plus :size="14" aria-hidden="true" />
                {{ t('lensAdmin.environmentVariables.addValue') }}
              </BaseButton>
              <BaseButton
                v-if="mode === 'edit' && form.originalKeys.length"
                size="sm"
                variant="outline"
                :aria-busy="editRevealLoading"
                :aria-disabled="editRevealLoading"
                @click="toggleEditReveal"
              >
                <LoaderCircle
                  v-if="editRevealLoading"
                  class="motion-safe:animate-spin"
                  :size="14"
                  aria-hidden="true"
                />
                <EyeIcon v-else :size="14" aria-hidden="true" />
                {{
                  t(
                    editRevealedValues
                      ? 'lensAdmin.environmentVariables.hideValues'
                      : 'lensAdmin.environmentVariables.revealAction'
                  )
                }}
              </BaseButton>
            </div>
            <p
              v-if="editRevealFailed"
              class="text-sm text-danger-700"
              role="alert"
            >
              {{ t('lensAdmin.environmentVariables.revealFailed') }}
            </p>
          </section>
          <section v-if="editUsages.length" class="env-form-values">
            <h3>{{ t('lensAdmin.environmentVariables.usedByAssistants') }}</h3>
            <div
              v-for="usage in editUsages"
              :key="usage.assistantUuid"
              class="env-usage-row"
            >
              <div class="env-usage-assistant">
                <span class="env-usage-icon"
                  ><Bot :size="16" aria-hidden="true"
                /></span>
                <span>{{ usage.assistantName }}</span>
              </div>
              <span
                class="env-usage-type"
                :title="usage.resources.join(' · ')"
                >{{ usage.resources.join(' · ') }}</span
              >
            </div>
          </section>
          <BooleanRow v-model="form.enabled" />
          <p v-if="formError" class="text-sm text-danger-700" role="alert">
            {{ formError }}
          </p>
        </form>
        <template #footer>
          <div class="env-edit-footer flex items-center gap-2">
            <BaseButton
              form="environment-set-form"
              type="submit"
              :loading="saving"
            >
              {{ t('common.save') }}
            </BaseButton>
            <BaseButton variant="outline" @click="closeDrawer">
              {{ t('common.cancel') }}
            </BaseButton>
            <BaseButton
              v-if="mode === 'edit' && editTarget"
              class="ml-auto"
              variant="outline"
              @click="requestDelete(editTarget)"
            >
              <Trash2 :size="13" aria-hidden="true" />
              {{ t('common.delete') }}
            </BaseButton>
          </div>
        </template>
      </BaseDrawer>

      <BaseModal
        :show="!!deleteTarget"
        :title="
          t(
            deleteBlocked
              ? 'lensAdmin.environmentVariables.deleteBlockedTitle'
              : 'lensAdmin.environmentVariables.deleteTitle',
            { name: deleteTarget?.name }
          )
        "
        :icon="deleteBlocked ? LockKeyhole : Trash2"
        :icon-type="deleteBlocked ? 'warning' : 'error'"
        :close-on-backdrop="!deleting"
        description-id="environment-delete-description"
        confirmation
        @close="closeDelete"
      >
        <p id="environment-delete-description" class="confirmation-description">
          {{
            deleteBlocked
              ? t('lensAdmin.environmentVariables.deleteBlocked', {
                  count: environmentAssistantCount(deleteTarget)
                })
              : t('lensAdmin.environmentVariables.deleteMessage')
          }}
        </p>
        <details v-if="deleteBlocked" class="env-delete-references">
          <summary tabindex="0">
            {{ t('lensAdmin.environmentVariables.deleteReferences') }}
          </summary>
          <ul>
            <li v-for="usage in deleteTarget.usages" :key="usageKey(usage)">
              {{ usageTitle(usage) }}
            </li>
          </ul>
        </details>
        <p v-if="deleteError" class="mt-3 text-sm text-danger-700" role="alert">
          {{ deleteError }}
        </p>
        <template #footer>
          <BaseButton v-if="deleteBlocked" @click="closeDelete">
            {{ t('lensAdmin.environmentVariables.deleteAcknowledge') }}
          </BaseButton>
          <template v-else>
            <BaseButton
              variant="outline"
              :disabled="deleting"
              @click="closeDelete"
            >
              {{ t('common.cancel') }}
            </BaseButton>
            <BaseButton
              ref="deleteButton"
              variant="danger"
              :loading="deleting"
              @click="confirmDelete"
            >
              {{ t('common.delete') }}
            </BaseButton>
          </template>
        </template>
      </BaseModal>

      <BaseDrawer
        :show="!!viewTarget"
        :title="t('lensAdmin.environmentVariables.viewTitle')"
        :subtitle="viewTarget?.name || ''"
        panel-class="environment-view-drawer"
        @close="closeView"
      >
        <template v-if="viewTarget">
          <div class="space-y-6">
            <section>
              <dl class="grid grid-cols-1 gap-4">
                <div v-if="viewTarget.description">
                  <dt
                    class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-600"
                  >
                    {{ t('lensAdmin.fields.description') }}
                  </dt>
                  <dd class="break-words text-sm font-medium text-ink-900">
                    {{ viewTarget.description }}
                  </dd>
                </div>
                <div>
                  <dt
                    class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-600"
                  >
                    {{ t('lensAdmin.fields.status') }}
                  </dt>
                  <dd>
                    <StatusBadge
                      :status="viewTarget.enabled ? 'enabled' : 'disabled'"
                    />
                  </dd>
                </div>
              </dl>
            </section>

            <section class="border-t border-line pt-6">
              <div class="mb-3 flex items-center justify-between gap-3">
                <h3 class="text-sm font-semibold text-ink-900">
                  {{ t('lensAdmin.environmentVariables.values') }}
                </h3>
                <BaseButton
                  size="sm"
                  variant="outline"
                  :disabled="readonly"
                  :aria-busy="viewLoading"
                  :aria-disabled="readonly || viewLoading"
                  @click="toggleViewReveal"
                >
                  {{
                    viewRevealed
                      ? t('lensAdmin.environmentVariables.hideValues')
                      : t('lensAdmin.environmentVariables.revealValues')
                  }}
                </BaseButton>
              </div>
              <p
                v-if="viewRevealFailed"
                class="mb-3 text-sm text-danger-700"
                role="alert"
              >
                {{ t('lensAdmin.environmentVariables.revealFailed') }}
              </p>
              <div
                v-if="!viewValues.length"
                class="rounded-md border border-line bg-surface-sunken p-4 text-sm text-ink-400"
              >
                {{ t('lensAdmin.environmentVariables.noValues') }}
              </div>
              <div v-else class="overflow-hidden rounded-lg border border-line">
                <div
                  v-for="item in viewValues"
                  :key="item.key"
                  class="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] gap-3 border-b border-line px-4 py-3 text-sm last:border-b-0"
                >
                  <span
                    class="min-w-0 truncate font-mono text-xs font-medium text-ink-700"
                  >
                    {{ item.key }}
                  </span>
                  <span
                    class="min-w-0 truncate font-mono text-xs text-ink-500"
                    :class="viewRevealed ? '' : 'select-none tracking-widest'"
                  >
                    {{ viewRevealed ? item.value : '••••••••' }}
                  </span>
                </div>
              </div>
            </section>

            <section class="border-t border-line pt-6">
              <h3 class="mb-3 text-sm font-semibold text-ink-900">
                {{ t('lensAdmin.environmentVariables.usages') }}
              </h3>
              <div
                v-if="viewTarget.usages?.length"
                class="flex flex-wrap gap-1.5"
              >
                <span
                  v-for="usage in viewTarget.usages"
                  :key="usageKey(usage)"
                  class="inline-flex max-w-64 items-center gap-1 rounded-md border border-line bg-surface-sunken px-2 py-1 text-xs text-ink-600"
                  :title="usageTitle(usage)"
                >
                  <span class="font-medium text-ink-700">
                    {{ usageTypeLabel(usage.type) }}
                  </span>
                  <span aria-hidden="true">·</span>
                  <span class="truncate">{{ usage.resource_name }}</span>
                  <span v-if="usage.assistant_name" aria-hidden="true">·</span>
                  <span
                    v-if="usage.assistant_name"
                    class="truncate text-ink-400"
                  >
                    {{ usage.assistant_name }}
                  </span>
                </span>
              </div>
              <p v-else class="text-sm text-ink-400">{{ emptyValue }}</p>
            </section>
          </div>
        </template>
      </BaseDrawer>
    </div>
  </AdminLayout>
</template>

<script setup>
import {
  Bot,
  Eye as EyeIcon,
  KeyRound,
  LoaderCircle,
  LockKeyhole,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  createEnvironmentVariableSet,
  deleteEnvironmentVariableSet,
  listEnvironmentVariableSets,
  revealEnvironmentVariableSet,
  updateEnvironmentVariableSet
} from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import ListResultState from './components/ListResultState.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import { lensConfigurationErrorMessage } from '@/utils/lensConfigurationErrors'
import { formatRelativeDate } from '@/utils/timezone'

import BooleanRow from './components/BooleanRow.vue'
import FormRow from './components/FormRow.vue'
import { EMPTY_VALUE as emptyValue, normalizeList } from './adminHelpers'
import { SHELL_ENVIRONMENT_NAME_PATTERN } from './skillEnvironment'
import { createLatestRequestRunner } from './assistantAccessSelectors'
import {
  environmentAssistantCount,
  environmentSetCounts,
  environmentSetPayload,
  environmentUsagesByAssistant,
  filterEnvironmentSets
} from './environmentVariableHelpers'

const { n, t } = useI18n()
const { showSuccess, showInfo } = useToast()
const userStore = useUserStore()
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const listRequests = createLatestRequestRunner()
const revealRequests = createLatestRequestRunner()
const editRequests = createLatestRequestRunner()
const editRevealLoading = ref(false)
const editRevealedValues = ref(null)
const editRevealFailed = ref(false)
const listPanel = ref(null)
const searchInput = ref(null)
const pageTitle = ref(null)
const rows = ref([])
const loading = ref(false)
const loadError = ref(false)
const statusFilter = ref('all')
const saving = ref(false)
const deleting = ref(false)
const showDrawer = ref(false)
const mode = ref('create')
const form = ref(defaultForm())
const formFailure = ref(null)
const formError = computed(() => {
  if (!formFailure.value) return ''
  if (typeof formFailure.value === 'string') return t(formFailure.value)
  return lensConfigurationErrorMessage(
    formFailure.value,
    t,
    t('lensAdmin.messages.saveFailed')
  )
})
const staleEdit = ref(false)
const editTarget = ref(null)
const deleteTarget = ref(null)
const deleteFailure = ref(null)
const deleteError = computed(() =>
  deleteFailure.value
    ? lensConfigurationErrorMessage(
        deleteFailure.value,
        t,
        t('lensAdmin.messages.deleteFailed')
      )
    : ''
)
const deleteButton = ref(null)
const deleteBlocked = computed(() =>
  Boolean(deleteTarget.value?.usages?.length)
)
const viewTarget = ref(null)
const viewValues = ref([])
const viewLoading = ref(false)
const viewRevealed = ref(false)
const viewRevealFailed = ref(false)
const selectedUuids = ref([])
const searchQuery = ref('')
const currentPage = ref(1)
const pageSize = ref(20)

const drawerTitle = computed(() =>
  mode.value === 'create'
    ? t('lensAdmin.environmentVariables.createTitle')
    : editTarget.value?.name || t('lensAdmin.environmentVariables.editTitle')
)
const drawerSubtitle = computed(() =>
  mode.value === 'create'
    ? t('lensAdmin.environmentVariables.drawerSubtitle')
    : t('lensAdmin.environmentVariables.usedBy', {
        count: environmentAssistantCount(editTarget.value || {})
      })
)
const editUsages = computed(() =>
  environmentUsagesByAssistant(editTarget.value?.usages || [])
)
const rowActions = computed(() => [
  { key: 'edit', label: t('common.edit'), icon: Pencil },
  {
    key: 'reveal',
    label: t('lensAdmin.environmentVariables.revealAction'),
    icon: EyeIcon
  },
  {
    key: 'delete',
    label: t('common.delete'),
    icon: Trash2,
    variant: 'danger',
    divider: true
  }
])

const activeColumns = computed(() => [
  t('lensAdmin.environmentVariables.setColumn'),
  t('lensAdmin.environmentVariables.keysColumn'),
  t('lensAdmin.environmentVariables.assistantsColumn'),
  t('lensAdmin.columns.status'),
  t('lensAdmin.skills.updatedAt'),
  t('lensAdmin.columns.actions')
])

const compactColumnLabels = computed(() => ({
  1: t('lensAdmin.environmentVariables.keysColumnShort'),
  2: t('lensAdmin.environmentVariables.assistantsColumnShort')
}))

const statusTabs = computed(() => {
  const counts = environmentSetCounts(rows.value)
  return [
    { value: 'all', label: t('common.all'), count: counts.all },
    {
      value: 'enabled',
      label: t('lensAdmin.environmentVariables.enabled'),
      count: counts.enabled
    },
    {
      value: 'unused',
      label: t('lensAdmin.environmentVariables.unused'),
      count: counts.unused
    },
    {
      value: 'disabled',
      label: t('lensAdmin.environmentVariables.disabled'),
      count: counts.disabled
    }
  ]
})

const filteredRows = computed(() =>
  filterEnvironmentSets(rows.value, statusFilter.value, searchQuery.value)
)

const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredRows.value.length / pageSize.value))
)

const pagedRows = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredRows.value.slice(start, start + pageSize.value)
})

const allPageSelected = computed(
  () =>
    pagedRows.value.length > 0 &&
    pagedRows.value.every((row) => selectedUuids.value.includes(row.uuid))
)
const somePageSelected = computed(() =>
  pagedRows.value.some((row) => selectedUuids.value.includes(row.uuid))
)

function togglePageSelection(checked) {
  const pageUuids = pagedRows.value.map((row) => row.uuid)
  selectedUuids.value = checked
    ? [...new Set([...selectedUuids.value, ...pageUuids])]
    : selectedUuids.value.filter((uuid) => !pageUuids.includes(uuid))
}

function defaultForm() {
  return {
    uuid: '',
    name: '',
    description: '',
    values: [],
    originalKeys: [],
    updatedAt: '',
    enabled: true
  }
}

async function focusPageStart() {
  await nextTick()
  const scroll = listPanel.value?.closest('.admin-main')
  if (scroll) scroll.scrollTop = 0
  pageTitle.value?.focus({ preventScroll: true })
}

function changePage(page) {
  if (page < 1 || page > totalPages.value || page === currentPage.value) return
  currentPage.value = page
  return focusPageStart()
}

function changePageSize(size) {
  pageSize.value = size
  currentPage.value = 1
  return focusPageStart()
}

async function load({ retry = false } = {}) {
  loading.value = true
  if (!retry) loadError.value = false
  const result = await listRequests.run(listEnvironmentVariableSets)
  if (!result.current) return false
  loading.value = false
  if (result.error) {
    rows.value = []
    loadError.value = true
  } else {
    loadError.value = false
    rows.value = normalizeList(result.value)
    currentPage.value = Math.min(currentPage.value, totalPages.value)
    const available = new Set(rows.value.map((row) => row.uuid))
    selectedUuids.value = selectedUuids.value.filter((uuid) =>
      available.has(uuid)
    )
  }
  return true
}

async function retryList() {
  if (loading.value || !(await load({ retry: true }))) return
  await nextTick()
  if (document.activeElement !== document.body) return
  const nextFocus =
    searchInput.value ||
    listPanel.value?.querySelector(
      '.env-retry, .env-empty button:not(:disabled)'
    ) ||
    pageTitle.value
  nextFocus?.focus()
}

function clearFilters() {
  searchQuery.value = ''
  statusFilter.value = 'all'
}

function resetFilters() {
  clearFilters()
  searchInput.value?.focus()
}

function revealFocusedStatus(event) {
  if (event.target.matches(':focus-visible')) {
    event.target.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }
}

function formatDate(value) {
  if (!value) return emptyValue
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? emptyValue
    : new Intl.DateTimeFormat(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      }).format(date)
}

function relativeDate(value) {
  if (!value) return emptyValue
  const timestamp = new Date(value).getTime()
  if (!Number.isFinite(timestamp) || timestamp > Date.now())
    return formatDate(value)
  return formatRelativeDate(value, t)
}

function startCreate() {
  if (readonly.value) return
  clearEditReveal()
  mode.value = 'create'
  editTarget.value = null
  form.value = defaultForm()
  formFailure.value = null
  staleEdit.value = false
  showDrawer.value = true
}

function openRow(row) {
  if (readonly.value) openView(row)
  else startEdit(row)
}

function handleRowAction(row, action, trigger) {
  if (readonly.value) return
  trigger?.focus()
  if (action === 'delete') {
    requestDelete(row)
    return
  }
  if (action === 'edit' || action === 'reveal') {
    startEdit(row)
    if (action === 'reveal') toggleEditReveal()
  }
}

function startEdit(row) {
  if (readonly.value) return
  clearEditReveal()
  mode.value = 'edit'
  editTarget.value = row
  formFailure.value = null
  staleEdit.value = false
  form.value = {
    uuid: row.uuid,
    name: row.name || '',
    description: row.description || '',
    values: (row.keys || []).map((key) => ({
      key,
      value: '',
      existing: true,
      modified: false
    })),
    originalKeys: [...(row.keys || [])],
    updatedAt: row.updated_at,
    enabled: row.enabled !== false
  }
  showDrawer.value = true
}

async function replaceValue(item, event) {
  const row = event.currentTarget.closest('.env-value-row')
  editRevealedValues.value?.delete(item.key)
  item.value = ''
  item.modified = true
  await nextTick()
  row?.querySelector('input')?.focus()
}

function hasRevealedValue(item) {
  return (
    item.existing && !item.modified && editRevealedValues.value?.has(item.key)
  )
}

function clearEditReveal() {
  editRequests.invalidate()
  editRevealLoading.value = false
  editRevealedValues.value = null
  editRevealFailed.value = false
}

async function toggleEditReveal() {
  if (
    readonly.value ||
    editRevealLoading.value ||
    !showDrawer.value ||
    mode.value !== 'edit'
  )
    return
  editRevealFailed.value = false
  if (editRevealedValues.value) {
    editRevealedValues.value = null
    return
  }
  editRevealLoading.value = true
  const result = await editRequests.run(() =>
    revealEnvironmentVariableSet(form.value.uuid)
  )
  if (!result.current) return
  editRevealLoading.value = false
  if (result.error) {
    editRevealFailed.value = true
    return
  }
  const values = new Map(
    (result.value.values || []).map((item) => [item.key, item.value])
  )
  editRevealedValues.value = new Map(
    form.value.values
      .filter((item) => item.existing && !item.modified && values.has(item.key))
      .map((item) => [item.key, values.get(item.key)])
  )
  showInfo(t('lensAdmin.environmentVariables.revealAudited'))
}

function closeDrawer() {
  clearEditReveal()
  showDrawer.value = false
  editTarget.value = null
  form.value = defaultForm()
  formFailure.value = null
  if (staleEdit.value) {
    staleEdit.value = false
    load()
  }
}

function addValue() {
  form.value.values.push({
    key: '',
    value: '',
    existing: false,
    modified: true
  })
}

function removeValue(index) {
  editRevealedValues.value?.delete(form.value.values[index].key)
  form.value.values.splice(index, 1)
}

function openView(row) {
  revealRequests.invalidate()
  viewTarget.value = row
  viewRevealed.value = false
  viewLoading.value = false
  viewRevealFailed.value = false
  viewValues.value = (row.keys || []).map((key) => ({ key, value: '' }))
}

function closeView() {
  revealRequests.invalidate()
  viewTarget.value = null
  viewValues.value = []
  viewLoading.value = false
  viewRevealed.value = false
  viewRevealFailed.value = false
}

async function toggleViewReveal() {
  if (readonly.value || viewLoading.value || !viewTarget.value) return
  viewRevealFailed.value = false
  if (viewRevealed.value) {
    viewValues.value = (viewTarget.value.keys || []).map((key) => ({
      key,
      value: ''
    }))
    viewRevealed.value = false
    return
  }
  viewLoading.value = true
  const result = await revealRequests.run(() =>
    revealEnvironmentVariableSet(viewTarget.value.uuid)
  )
  if (!result.current) return
  viewLoading.value = false
  if (result.error) {
    viewRevealFailed.value = true
    return
  }
  viewValues.value = (result.value.values || []).map((item) => ({ ...item }))
  viewRevealed.value = true
  showInfo(t('lensAdmin.environmentVariables.revealAudited'))
}

function usageTypeLabel(type) {
  return type === 'mcp'
    ? t('lensAdmin.environmentVariables.mcpUsage')
    : t('lensAdmin.environmentVariables.skillUsage')
}

function usageKey(usage) {
  return `${usage.type}:${usage.resource_uuid}:${usage.assistant_uuid}`
}

function usageTitle(usage) {
  const assistant = usage.assistant_name
    ? ` · ${t('lensAdmin.environmentVariables.assistantUsage', {
        name: usage.assistant_name
      })}`
    : ''
  return `${usageTypeLabel(usage.type)} · ${usage.resource_name}${assistant}`
}

function currentIdentity() {
  return JSON.stringify([
    userStore.userInfo?.id,
    userStore.userInfo?.tenant?.uuid,
    userStore.delegation || null
  ])
}

async function save() {
  if (readonly.value) return
  const names = form.value.values.map((item) => item.key.trim())
  if (names.some((name) => !name) || new Set(names).size !== names.length) {
    formFailure.value = 'lensAdmin.environmentVariables.invalidNames'
    return
  }
  const identity = currentIdentity()
  saving.value = true
  formFailure.value = null
  try {
    if (mode.value === 'create') {
      await createEnvironmentVariableSet(
        environmentSetPayload(form.value, mode.value)
      )
    } else {
      await updateEnvironmentVariableSet(
        form.value.uuid,
        environmentSetPayload(form.value, mode.value)
      )
    }
    if (identity !== currentIdentity()) return
    const uuid = editTarget.value?.uuid
    const rowSelector = uuid && `[data-environment-set="${CSS.escape(uuid)}"]`
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    closeDrawer()
    await nextTick()
    // BaseDrawer restores the trigger on the tick after it processes the close.
    await nextTick()
    const active = document.activeElement
    const focusSelector = active?.matches('.row-action-trigger')
      ? '.row-action-trigger'
      : '.env-identity button'
    const restoreRowFocus =
      rowSelector && active?.matches(`${rowSelector} ${focusSelector}`)
    await load()
    await nextTick()
    if (restoreRowFocus && document.activeElement === document.body) {
      listPanel.value?.querySelector(`${rowSelector} ${focusSelector}`)?.focus()
    }
  } catch (error) {
    if (identity === currentIdentity()) {
      const data = error.response?.data
      const details =
        data?.data && typeof data.data === 'object' ? data.data : data
      if (details?.expected_updated_at || details?.expectedUpdatedAt) {
        staleEdit.value = true
        formFailure.value = 'lensAdmin.environmentVariables.staleEdit'
      } else {
        formFailure.value = error
      }
    }
  } finally {
    saving.value = false
  }
}

function requestDelete(row) {
  if (readonly.value) return
  deleteFailure.value = null
  deleteTarget.value = row
}

function closeDelete() {
  if (!deleting.value) deleteTarget.value = null
}

async function confirmDelete() {
  const row = deleteTarget.value
  if (readonly.value || !row?.uuid || row.usages?.length || deleting.value) {
    return
  }
  deleting.value = true
  deleteFailure.value = null
  const identity = currentIdentity()
  try {
    await deleteEnvironmentVariableSet(row.uuid)
    if (identity !== currentIdentity()) return
    showSuccess(t('lensAdmin.messages.deleteSuccess'))
    deleteTarget.value = null
    if (showDrawer.value && form.value.uuid === row.uuid) closeDrawer()
    await load()
    await nextTick()
    if (
      identity === currentIdentity() &&
      document.activeElement === document.body
    ) {
      const fallback = searchInput.value || pageTitle.value
      fallback?.focus()
    }
  } catch (error) {
    if (identity === currentIdentity()) {
      deleteFailure.value = error
    }
  } finally {
    deleting.value = false
    if (deleteFailure.value) {
      await nextTick()
      if (document.activeElement === document.body)
        deleteButton.value?.$el.focus()
    }
  }
}

watch([searchQuery, statusFilter], () => {
  currentPage.value = 1
  selectedUuids.value = []
})
watch(
  currentIdentity,
  () => {
    listRequests.invalidate()
    closeView()
    closeDrawer()
    deleteTarget.value = null
    deleteFailure.value = null
    rows.value = []
    selectedUuids.value = []
    clearFilters()
    load()
  },
  { flush: 'sync' }
)
onMounted(load)
onBeforeUnmount(() => {
  listRequests.invalidate()
  revealRequests.invalidate()
  editRequests.invalidate()
})
</script>

<style scoped>
:global(
  :root:has(.layout-admin)
    [aria-describedby='environment-delete-description']
    [data-modal-panel]
) {
  border-radius: 14px;
}
:global(
  [aria-describedby='environment-delete-description'] .modal-confirmation-title
) {
  overflow-wrap: anywhere;
}
.env-delete-references {
  margin-top: 9px;
  color: var(--sl-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.env-delete-references summary {
  width: fit-content;
  color: var(--sl-text-primary);
  cursor: pointer;
}
.env-delete-references ul {
  margin-top: 6px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--sl-bg-sunken);
  overflow-wrap: anywhere;
}
.env-delete-references li + li {
  margin-top: 4px;
}
@media (max-width: 820px), (pointer: coarse) {
  .env-delete-references summary {
    min-height: 44px;
    align-content: center;
  }
}

:global(.environment-view-drawer [data-drawer-header] p) {
  white-space: normal;
  overflow-wrap: anywhere;
}
:global(.environment-set-drawer [data-drawer-header] > button) {
  border-radius: 10px;
  color: var(--sl-text-muted);
}
:global(.environment-set-drawer [data-drawer-header] > div > p) {
  color: var(--sl-text-muted);
}
.env-set-form,
.env-set-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}
.env-set-fields {
  gap: 14px;
}
.env-set-fields :deep(label) {
  margin-bottom: 6px;
  color: var(--sl-text-secondary);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
:global(:root:has(.layout-admin) .environment-set-drawer .form-input) {
  min-width: 0;
  height: 34px;
  padding: 0 10px;
  line-height: 1;
}
.env-security-note {
  --env-notice-ink: #3b78d8;

  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--env-notice-ink) 22%, transparent);
  border-radius: 8px;
  background: #e8f0fd;
  color: #285fae;
  font-size: 12.5px;
  line-height: 1.55;
}
.env-security-note svg {
  flex: none;
  margin-top: 2px;
}
.env-security-note span {
  min-width: 0;
  flex: 1;
}
:global(:root[data-theme='dark'] .environment-set-drawer .env-security-note) {
  --env-notice-ink: #7fb0f5;

  background: rgb(127 176 245 / 14%);
  color: var(--env-notice-ink);
}
.env-form-values {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
}
.env-form-values h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-muted);
  font-family: var(--sl-font-mono, monospace);
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.env-form-values h3::after {
  content: '';
  flex: 1;
  border-top: 1px solid var(--sl-border-default);
}
.env-value-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.env-value-row + .env-value-actions {
  margin-top: 10px;
}
:global(
  :root:has(.layout-admin) .environment-set-drawer .env-value-actions button
),
:global(
  :root:has(.layout-admin) .environment-set-drawer .env-value-row button
) {
  border-radius: 8px;
  font-size: 11.5px;
  line-height: 1.25;
}
:global(
  :root:has(.layout-admin)
    .environment-set-drawer
    button[data-variant='outline']:not(:hover)
) {
  border-color: var(--sl-border-strong);
  background-color: var(--sl-bg-surface);
}
:global(
  :root:has(.layout-admin)
    .environment-set-drawer
    .env-value-row
    input[readonly]
) {
  background-color: var(--sl-bg-surface) !important;
  color: var(--sl-text-primary) !important;
}
.env-existing-key {
  color: var(--sl-text-primary);
  font-family: var(--sl-font-mono, monospace);
  font-size: 12.5px;
  font-weight: 700;
  line-height: 17px;
  overflow-wrap: anywhere;
}
.env-table tbody tr {
  cursor: pointer;
}
.env-value-row {
  --env-key-width: minmax(0, 170px);
  --env-value-width: minmax(0, 1fr);
  --env-remove-width: 28px;

  display: grid;
  grid-template-columns: var(--env-key-width) var(--env-value-width) auto var(
      --env-remove-width
    );
  gap: 10px;
  align-items: center;
  padding-block: 8px;
  border-top: 1px solid var(--sl-border-soft);
}
.env-value-row:not(:has(.env-value-replace)) {
  grid-template-columns: var(--env-key-width) var(--env-value-width) var(
      --env-remove-width
    );
}
:global(:root:has(.layout-admin) .environment-set-drawer .env-value-row input) {
  font-size: 12px;
}
:global(
  :root:has(.layout-admin)
    .environment-set-drawer
    .env-value-row
    > button:last-child
) {
  padding: 0;
}
.env-value-row button svg,
.env-value-actions button svg,
.env-edit-footer button svg {
  flex: none;
}
@media (not (any-pointer: coarse)) {
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-value-actions button
  ),
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-value-row button
  ) {
    height: 28px;
    min-width: 0;
    min-height: 28px;
    gap: 6px;
    padding: 0 10px;
  }
}
@media (max-width: 820px) and (not (any-pointer: coarse)) {
  :global(.environment-set-drawer [data-drawer-header] > button) {
    min-width: 30px;
    min-height: 30px;
    margin-block: 0;
  }
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-value-row .form-input
  ) {
    height: 42px;
  }
}
@media (any-pointer: coarse) {
  .env-value-row {
    --env-remove-width: 44px;

    padding-block: 7px;
  }
  .env-value-row + .env-value-actions {
    margin-block: 2px -8px;
  }
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-value-row .form-input
  ) {
    height: 44px;
  }
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-value-row button
  ),
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-value-actions button
  ) {
    min-width: 44px;
    min-height: 44px;
  }
}
.env-usage-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-block: 8px;
  border-bottom: 1px solid var(--sl-border-soft);
  font-size: 12.5px;
}
.env-usage-row:last-child {
  border-bottom: 0;
}
.env-usage-assistant {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.env-usage-assistant > span:last-child {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.env-usage-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex: none;
  place-items: center;
  border-radius: 7px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
}
.env-usage-type {
  max-width: 50%;
  overflow: hidden;
  padding: 2px 7px;
  border-radius: 5px;
  background: var(--sl-bg-hover);
  color: var(--sl-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (any-pointer: coarse) {
  :global(.environment-set-drawer [data-drawer-header] > button) {
    min-width: 44px;
    min-height: 44px;
    margin-block: -3px;
  }
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-set-fields .form-input
  ),
  :global(
    :root:has(.layout-admin)
      .environment-set-drawer
      [data-drawer-footer]
      [data-ui-button]
  ) {
    min-height: 44px;
  }
}
@media (min-width: 821px) and (any-pointer: coarse) {
  :global(.environment-set-drawer [data-drawer-footer]) {
    padding-block: 7px;
  }
}
@media (max-width: 600px) {
  .env-value-row {
    --env-value-width: minmax(76px, 1fr);
  }
}
@media (max-width: 369px) {
  .env-value-row {
    gap: 6px;
  }
}
@media (max-width: 820px) {
  .env-usage-icon {
    width: 30px;
    height: 30px;
  }
}

.env-variables-page:has(.env-pagination) {
  padding-bottom: 32px;
}
.env-skeleton-row {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) 80px 60px;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sl-border-soft);
}
.env-skeleton-block {
  border-radius: 4px;
  background: linear-gradient(
      90deg,
      rgb(var(--sl-bg-selected-rgb)) 25%,
      var(--sl-bg-hover) 50%,
      rgb(var(--sl-bg-selected-rgb)) 75%
    )
    0 0 / 200% 100%;
}
.env-skeleton-row > .env-skeleton-block:first-child {
  border-radius: 6px;
}
@media (prefers-reduced-motion: no-preference) {
  .env-skeleton-block {
    animation: env-skeleton-shimmer 1.3s linear infinite;
  }
  @keyframes env-skeleton-shimmer {
    to {
      background-position: -200% 0;
    }
  }
}
.env-retry[aria-disabled='true'] {
  cursor: wait;
}
.env-content :deep(.env-pagination) {
  padding-block: 9px;
}
@media (max-width: 820px) {
  .env-variables-page:has(.env-pagination) {
    padding-bottom: 28px;
  }
  .env-content :deep(.env-pagination) {
    padding-block: 2px;
  }
}
@media (390px <= width <= 820px) and (pointer: fine) {
  .env-content :deep(.env-pagination-centered) {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto auto minmax(0, 1fr);
  }
  .env-content :deep(.env-pagination-centered > span) {
    grid-column: 2;
  }
  .env-content :deep(.env-pagination-centered > .admin-pagination-controls) {
    justify-self: end;
  }
}
@media (any-pointer: coarse) {
  .env-content :deep(.env-pagination .admin-page-button) {
    min-width: 44px;
    height: 44px;
  }
}
@media (max-width: 420px) and (any-pointer: coarse) {
  .env-content :deep(.env-pagination:has(> nav)) {
    display: grid;
    grid-template-columns: auto auto;
    justify-content: center;
    column-gap: 10px;
  }
  .env-content :deep(.env-pagination > nav) {
    grid-row: 1;
    grid-column: 1 / -1;
  }
  .env-content :deep(.env-pagination nav:not(.admin-page-nav-wide) button) {
    display: inline-flex;
  }
}
.env-toolbar .admin-status-tabs {
  gap: 2px;
  max-width: 100%;
  overflow-x: auto;
  scrollbar-width: none;
  background: rgb(var(--sl-bg-selected-rgb));
}
.env-toolbar .admin-status-tabs button {
  display: flex;
  flex: none;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding-inline: 12px;
  font-size: 12px;
  line-height: 1;
}
.env-toolbar .admin-status-tabs small {
  margin-inline-start: 0;
  color: var(--sl-text-muted);
  font:
    500 10px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.env-toolbar .admin-status-tabs button[aria-pressed='true'] small {
  color: var(--sl-brand-strong);
}
:global(
  :root[data-theme='dark']
    .env-toolbar
    .admin-status-tabs
    button[aria-pressed='true']
) {
  background: var(--sl-bg-raised);
  box-shadow: none;
}
.env-toolbar .admin-toolbar-search {
  gap: 7px;
  min-width: 0;
  padding-inline: 14px;
}
.env-toolbar .admin-toolbar-search > svg {
  flex: none;
  opacity: 0.6;
}
.env-toolbar .admin-toolbar-search input[type='search'] {
  padding-inline: 2px;
  line-height: 1;
}
.env-reset-filters {
  height: 28px;
  padding-inline: 9px;
  border-radius: 6px;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
}
.env-reset-filters:hover {
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}
.env-toolbar button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
@media (min-width: 821px) {
  .env-toolbar .admin-toolbar-search {
    flex-basis: 200px;
  }
}
@media (max-width: 820px) {
  .env-toolbar .admin-toolbar-search {
    height: 36px;
  }

  @supports not (reading-flow: flex-visual) {
    .env-toolbar > :is(.admin-toolbar-search, .admin-status-tabs) {
      order: 0;
    }
  }
}
@media (pointer: coarse) {
  .env-toolbar
    :is(.admin-toolbar-search, .admin-status-tabs button, .env-reset-filters) {
    min-height: 44px;
  }
  .env-toolbar .admin-status-tabs {
    padding-block: 0;
  }
}
@media (max-width: 820px) and (pointer: coarse) {
  .env-toolbar {
    row-gap: 4px;
    padding-block: 5px;
  }
}
.env-key {
  height: 26px;
  padding-inline: 10px;
  border-radius: 6px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-secondary);
  font-size: 13px;
}
.env-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--sl-text-secondary);
  white-space: nowrap;
}
.env-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sl-text-subtle);
}
.env-status-dot.is-enabled {
  background: #49a773;
}
.env-checkbox {
  width: 16px;
  height: 16px;
  flex: none;
  vertical-align: middle;
  accent-color: var(--sl-accent);
}
.env-selected {
  background: rgb(var(--sl-bg-selected-rgb));
}
.env-identity {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.env-name {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.3;
}
.env-key-count {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.2;
}
.env-icon {
  display: grid;
  width: 34px;
  height: 34px;
  flex: none;
  place-items: center;
  border-radius: 8px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
}
.env-icon svg {
  width: 17px;
  height: 17px;
}
.env-view-action {
  width: var(--sl-dropdown-height);
  height: var(--sl-dropdown-height);
}
.env-actions-cell :deep(.row-action-trigger svg) {
  width: 15px;
  height: 15px;
}
.env-empty {
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.env-empty h2 {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
  color: var(--sl-text-primary);
}
.env-empty p {
  max-width: 46ch;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--sl-text-muted);
}
.env-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
}
.env-empty button,
.env-retry {
  height: 36px;
  margin-top: 4px;
  padding-inline: 18px;
  border-radius: 999px;
  font-size: 12.5px;
}
.env-retry {
  position: relative;
  gap: 6px;
}
@media (pointer: coarse) {
  .env-empty button {
    height: 44px;
  }
}
@media (width < 821px), (hover: none), (any-pointer: coarse) {
  .env-retry::after {
    position: absolute;
    inset: -5px 0;
    content: '';
  }
}

.form-input {
  @apply w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20;
}

.table-head {
  @apply border-b border-line px-4 py-3 text-left font-medium text-ink-500;
  font-size: 13px;
}

.table-cell {
  @apply px-4 py-3 align-top text-sm text-ink-700;
}

.env-column-short {
  display: none;
}

@media (min-width: 821px) {
  .env-list {
    container: env-list / inline-size;
  }

  .env-table {
    min-width: 0;
    --env-assistants-width: 126px;
    --env-status-width: 116px;
    --env-updated-width: 116px;
    --env-actions-width: 76px;
    --env-name-inset: 52px;
    --env-keys-gap: 16px;
    --env-name-share: 0.444444;
    --env-flexible-width: calc(
      100cqw - var(--env-assistants-width) - var(--env-status-width) -
        var(--env-updated-width) - var(--env-actions-width) -
        var(--env-name-inset) - var(--env-keys-gap)
    );
  }

  .env-name-col {
    width: calc(
      var(--env-name-inset) + var(--env-flexible-width) * var(--env-name-share)
    );
  }

  .env-assistants-col {
    width: var(--env-assistants-width);
  }

  .env-status-col {
    width: var(--env-status-width);
  }

  .env-updated-col {
    width: var(--env-updated-width);
  }

  .env-actions-col {
    width: var(--env-actions-width);
  }

  .env-table .table-head {
    height: 40px;
    padding-block: 3px;
  }

  .env-table .table-cell {
    height: 56px;
    padding-block: 8px;
    vertical-align: middle;
    font-size: 13px;
  }

  .env-table .table-head:last-child > span {
    @apply sr-only;
  }

  .env-table td.env-actions-cell {
    /* Keep the icon centered at the same inset with either hit target size. */
    padding: 5px calc(30px - var(--sl-dropdown-height) / 2) 6px 0;
  }

  .env-table .env-keys-cell {
    padding-inline-end: 0;
  }

  .env-identity .env-checkbox {
    margin-inline-end: 6px;
  }

  .table-head .env-checkbox {
    margin-inline-end: 16px;
  }

  .env-name {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    overflow-wrap: anywhere;
    white-space: normal;
  }
}

@container env-list (max-width: 900px) {
  .env-name {
    -webkit-line-clamp: 3;
  }
}

@container env-list (max-width: 840px) {
  .env-identity {
    gap: 6px;
  }

  .env-icon {
    width: 26px;
    height: 26px;
  }

  .env-identity .env-checkbox {
    margin-inline-end: 0;
  }
}

@container env-list (max-width: 760px) {
  .env-table {
    --env-assistants-width: 82px;
    --env-status-width: 76px;
    --env-updated-width: 74px;
    --env-actions-width: 54px;
    --env-name-inset: 0px;
    --env-keys-gap: 0px;
    --env-name-share: 0.52;
  }

  .env-table .table-head,
  .env-table .table-cell {
    padding-inline: 8px;
    overflow-wrap: anywhere;
  }

  .env-table .env-keys-cell {
    padding-inline-end: 8px;
  }

  .table-head .env-checkbox {
    margin-inline-end: 0;
  }

  .env-status {
    white-space: normal;
  }

  .env-status-dot {
    flex: none;
  }

  .env-column-full {
    @apply sr-only;
  }

  .env-column-short {
    display: inline;
    text-transform: none;
  }
}

@container env-list (max-width: 560px) {
  .env-table {
    --env-assistants-width: 58px;
    --env-status-width: 74px;
    --env-updated-width: 68px;
    --env-actions-width: 52px;
    --env-name-share: 0.58;
  }

  .env-table .table-head,
  .env-table .table-cell {
    padding-inline: 6px;
  }

  .env-key {
    padding-inline: 6px;
  }

  .env-icon {
    display: none;
  }
}

@media (min-width: 821px) {
  .env-table .table-cell:first-child {
    padding-inline-end: 0;
  }
}

@media (max-width: 820px) {
  :global(
    :root:has(.layout-admin) .environment-set-drawer .env-set-fields .form-input
  ) {
    height: 42px;
    font-size: 15px;
  }

  .env-edit-footer > button {
    flex: 1 1 0;
    min-width: 0;
    min-height: 44px;
    margin-inline-start: 0;
    padding-inline: 7px;
    white-space: normal;
    line-height: 1.25;
  }

  .env-list {
    @apply border-0 bg-transparent;
  }

  .env-table,
  .env-table tbody {
    display: block;
    width: 100%;
  }

  .env-table {
    min-width: 100% !important;
    table-layout: auto;
  }

  .env-table colgroup {
    display: none;
  }

  .env-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
  }

  .env-table tbody {
    @apply divide-y-0;
  }

  .env-table tbody tr {
    position: relative;
    display: block;
    padding: 12px 14px 4px;
    border-bottom: 1px solid var(--sl-border-default);
  }

  .env-table .table-cell {
    display: grid;
    grid-template-columns: minmax(0, 76px) minmax(0, 1fr);
    align-items: baseline;
    gap: 10px;
    height: auto;
    border-bottom: 0;
    padding: 3px 0;
    font-size: 12.5px;
    line-height: 1.4;
  }

  .env-table .table-cell::before {
    content: attr(data-label);
    @apply font-medium text-ink-500;
    font-size: 11px;
    line-height: 1.5;
  }

  .env-table .table-cell:first-child {
    display: block;
    padding: 3px 30px 6px 0;
  }

  .env-table .env-keys-cell {
    display: none;
  }

  .env-table .table-cell:first-child::before,
  .env-table .table-cell:last-child::before {
    content: none;
  }

  .env-identity .env-checkbox {
    position: absolute;
    top: 14px;
    right: 14px;
  }

  .env-identity {
    gap: 10px;
  }

  .env-icon {
    width: 30px;
    height: 30px;
  }

  .env-icon svg {
    width: 15px;
    height: 15px;
  }

  .env-name {
    font-size: 13px;
  }

  .env-key-count {
    margin-top: 2px;
    font-size: 10.5px;
  }

  .env-table .table-cell:nth-last-child(2) {
    padding-right: 48px;
  }

  .env-table .env-actions-cell {
    display: block;
    margin: -2px -8px 0 0;
    padding: 0;
  }
}
</style>
