<template>
  <component :is="embedded ? 'div' : AdminLayout" :class="{ hidden: embedded }">
    <div class="assistants-page">
      <header class="admin-page-heading admin-page-heading--wrap-actions">
        <div class="admin-heading-copy">
          <h1>
            {{ t('lensAdmin.pages.assistants.title')
            }}<span v-if="activeCount" class="admin-heading-count">{{
              activeCount
            }}</span>
          </h1>
          <p>{{ t('lensAdmin.pages.assistants.description') }}</p>
        </div>
        <BaseButton
          v-if="!showArchived"
          :disabled="readonly"
          @click="startCreate()"
        >
          <Plus :size="14" aria-hidden="true" />{{
            t('lensAdmin.pages.assistants.action')
          }}
        </BaseButton>
      </header>
      <div v-if="isEmptyDirectory" class="assistant-empty" role="status">
        <span class="assistant-empty-icon">
          <svg
            width="22"
            height="22"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <rect x="5" y="8" width="14" height="11" rx="3" />
            <path d="M12 4v4M9 13h.01M15 13h.01" />
          </svg>
        </span>
        <h2>{{ t('lensAdmin.pages.assistants.emptyDirectory') }}</h2>
        <p>{{ t('lensAdmin.pages.assistants.emptyDirectoryHint') }}</p>
        <BaseButton :disabled="readonly" @click="startCreate()">
          <Plus :size="14" aria-hidden="true" />{{
            t('lensAdmin.pages.assistants.action')
          }}
        </BaseButton>
      </div>
      <ListResultState
        v-else-if="listError && assistants.length === 0"
        error
        :error-message="listError"
        @retry="load"
      />
      <section v-else class="assistant-list-panel">
        <div
          v-if="attentionCount && !showArchived"
          class="assistant-risk-banner"
        >
          <span>{{
            t('lensAdmin.managementChecks.affected', { count: attentionCount })
          }}</span>
          <BaseButton
            v-for="field in affectedModelFields"
            :key="field"
            variant="outline"
            size="sm"
            :disabled="loading || readonly"
            @click="replaceAffectedModels(field)"
            >{{
              t('lensAdmin.managementChecks.replaceSlot', {
                slot: t(`lensAdmin.managementChecks.${field}`)
              })
            }}</BaseButton
          >
        </div>

        <div class="assistant-view-toolbar">
          <div
            class="assistant-status-tabs"
            role="group"
            :aria-label="t('lensAdmin.pages.assistants.viewSelector')"
          >
            <button
              type="button"
              :aria-pressed="
                !showArchived && !attentionOnly && !enablementFilter
              "
              @click="switchArchiveView(false)"
            >
              {{ t('lensAdmin.enablement.all') }}
              <small>{{ activeCount }}</small>
            </button>
            <button
              v-for="value in ['enabled', 'disabled']"
              :key="value"
              type="button"
              :aria-pressed="enablementFilter === value"
              @click="showEnablementView(value)"
            >
              {{ t(`lensAdmin.enablement.${value}`) }}
              <small>{{
                value === 'enabled' ? enabledCount : disabledCount
              }}</small>
            </button>
            <button
              type="button"
              :aria-pressed="attentionOnly"
              @click="showAttention"
            >
              {{ t('lensAdmin.managementChecks.attention') }}
              <small>{{ attentionCount }}</small>
            </button>
            <button
              type="button"
              :aria-pressed="showArchived"
              @click="switchArchiveView(true)"
            >
              {{ t('lensAdmin.pages.assistants.archived') }}
              <small>{{ archivedCount }}</small>
            </button>
          </div>
          <div class="assistant-toolbar-search-tools">
            <label class="admin-toolbar-search assistant-list-search">
              <Search :size="14" aria-hidden="true" />
              <input
                v-model="searchQuery"
                type="search"
                :aria-label="t('lensAdmin.pages.assistants.searchLabel')"
                :placeholder="t('lensAdmin.pages.assistants.searchPlaceholder')"
                autocomplete="off"
                @input="resetPage"
              />
            </label>
            <BaseButton
              class="assistant-toolbar-icon"
              variant="ghost"
              size="sm"
              :aria-label="t('lensAdmin.assistantList.filters')"
              :title="t('lensAdmin.assistantList.filters')"
              :aria-expanded="showFilters"
              @click="showFilters = !showFilters"
            >
              <SlidersHorizontal :size="14" aria-hidden="true" />
            </BaseButton>
            <BaseButton
              class="assistant-toolbar-icon"
              variant="ghost"
              size="sm"
              :aria-label="t('common.refresh')"
              :title="t('common.refresh')"
              :loading="loading"
              @click="load"
            >
              <RefreshCw v-if="!loading" :size="14" aria-hidden="true" />
            </BaseButton>
          </div>
          <div class="assistant-toolbar-actions">
            <BaseButton variant="outline" size="sm" @click="showBatchTable">{{
              t('lensAdmin.assistantList.batchTable')
            }}</BaseButton>
            <div class="assistant-view-toggle">
              <button
                type="button"
                :aria-label="t('lensAdmin.assistantList.cardView')"
                :aria-pressed="listView === 'cards'"
                @click="listView = 'cards'"
              >
                <Layers :size="15" aria-hidden="true" />
              </button>
              <button
                type="button"
                :aria-label="t('lensAdmin.assistantList.tableView')"
                :aria-pressed="listView === 'table'"
                @click="listView = 'table'"
              >
                <List :size="15" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
        <div
          v-if="showFilters"
          class="assistant-toolbar assistant-extra-filters"
        >
          <div class="filter-control">
            <span>{{ t('lensAdmin.pages.assistants.typeLabel') }}</span>
            <BaseSelect
              v-model="typeFilter"
              size="md"
              :aria-label="t('lensAdmin.pages.assistants.typeLabel')"
              @change="resetPage"
            >
              <option value="">
                {{ t('lensAdmin.pages.assistants.allTypes') }}
              </option>
              <option value="general_chat">
                {{ assistantTypeLabel('general_chat') }}
              </option>
              <option value="knowledge_qa">
                {{ assistantTypeLabel('knowledge_qa') }}
              </option>
              <option value="code_analysis">
                {{ assistantTypeLabel('code_analysis') }}
              </option>
              <option value="smart">
                {{ t('lensAdmin.routingModes.smart') }}
              </option>
            </BaseSelect>
          </div>
          <div class="filter-control">
            <span>{{ t('lensAdmin.pages.assistants.visibilityLabel') }}</span>
            <BaseSelect
              v-model="visibilityFilter"
              size="md"
              :aria-label="t('lensAdmin.pages.assistants.visibilityLabel')"
              @change="resetPage"
            >
              <option value="">
                {{ t('lensAdmin.pages.assistants.allVisibility') }}
              </option>
              <option value="private">
                {{ t('lensAdmin.visibility.private') }}
              </option>
              <option value="tenant">
                {{ t('lensAdmin.visibility.tenant') }}
              </option>
              <option value="public">
                {{ t('lensAdmin.visibility.public') }}
              </option>
            </BaseSelect>
          </div>
          <div class="filter-control">
            <span>{{ t('lensAdmin.managementChecks.modelFilter') }}</span>
            <BaseSelect
              v-model="modelFilter"
              :aria-label="t('lensAdmin.managementChecks.modelFilter')"
              @change="resetPage"
            >
              <option value="">
                {{ t('lensAdmin.managementChecks.allModels') }}
              </option>
              <option
                v-for="model in listModels"
                :key="model.uuid"
                :value="model.uuid"
              >
                {{ model.name }}
              </option>
            </BaseSelect>
          </div>
          <div v-if="showNodeDetails" class="filter-control">
            <span>{{ t('lensAdmin.managementChecks.nodeFilter') }}</span>
            <BaseSelect
              v-model="nodeFilter"
              :aria-label="t('lensAdmin.managementChecks.nodeFilter')"
              @change="resetPage"
            >
              <option value="">
                {{ t('lensAdmin.managementChecks.allNodes') }}
              </option>
              <option value="automatic">
                {{ t('lensAdmin.assistantPresentation.automaticNode') }}
              </option>
              <option
                v-for="node in listNodes"
                :key="node.uuid"
                :value="node.uuid"
              >
                {{ node.name }}
              </option>
            </BaseSelect>
          </div>
          <BaseButton
            v-if="hasFilters"
            variant="ghost"
            size="sm"
            @click="clearFilters"
          >
            {{ t('lensAdmin.pages.assistants.resetFilters') }}
          </BaseButton>
        </div>

        <div
          v-if="selectedAssistantUuids.length"
          class="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3"
        >
          <span class="text-sm">{{
            t('lensAdmin.bulkVisibility.selection', {
              count: selectedAssistantUuids.length
            })
          }}</span>
          <BaseButton
            v-for="enabled in showArchived ? [] : [true, false]"
            :key="String(enabled)"
            variant="outline"
            size="sm"
            :disabled="loading || readonly"
            @click="openEnablement(enabled)"
            >{{
              t(`lensAdmin.enablement.${enabled ? 'enable' : 'disable'}`)
            }}</BaseButton
          >
          <BaseButton
            variant="outline"
            size="sm"
            :disabled="loading || readonly"
            v-if="!showArchived"
            @click="openVisibilityBatch"
            >{{ t('lensAdmin.bulkVisibility.title') }}</BaseButton
          >
          <BaseButton
            v-if="!showArchived"
            variant="outline"
            size="sm"
            :disabled="loading || readonly"
            @click="openModelReplacement"
            >{{ t('lensAdmin.modelReplacement.title') }}</BaseButton
          >
          <BaseButton
            variant="danger-outline"
            size="sm"
            :disabled="loading || readonly"
            @click="openDeletion()"
          >
            {{ t('lensAdmin.deletion.title') }}
          </BaseButton>
        </div>
        <p v-if="listError" role="alert" class="px-5 pt-4 text-sm text-red-700">
          {{ listError }}
        </p>

        <div class="assistant-list-body">
          <BaseLoading v-if="loading && assistants.length === 0" />
          <div
            v-else-if="!listError && viewRows.length === 0"
            class="empty-state"
          >
            <Bot :size="28" aria-hidden="true" />
            <h2>
              {{
                t(
                  attentionOnly
                    ? 'lensAdmin.managementChecks.noIssues'
                    : showArchived
                      ? 'lensAdmin.pages.assistants.emptyArchived'
                      : enablementFilter
                        ? `lensAdmin.enablement.empty${enablementFilter === 'enabled' ? 'Enabled' : 'Disabled'}`
                        : 'lensAdmin.pages.assistants.emptyActive'
                )
              }}
            </h2>
            <p v-if="!attentionOnly">
              {{ t('lensAdmin.pages.assistants.emptyHint') }}
            </p>
          </div>

          <ListResultState
            v-else-if="filteredAssistants.length === 0"
            :query="searchQuery"
            @clear="clearFilters"
          />

          <template v-else-if="listView === 'cards'">
            <div ref="cardGrid" class="assistant-summary-grid">
              <AssistantSummaryCard
                v-for="row in visibleCards"
                :key="row.uuid"
                :assistant="row"
                :state="assistantState(row)"
                :model-name="assistantModelName(row)"
                :node-name="lensNodeName(row)"
                :issue-label="
                  row.management_checks?.issues?.[0]
                    ? checkIssueLabel(row.management_checks.issues[0])
                    : ''
                "
                @open="openDetails"
              />
            </div>
            <div v-if="remainingCardCount" class="assistant-card-continuation">
              <BaseButton variant="outline" @click="showAllCards">
                {{
                  t('lensAdmin.assistantList.showMoreCards', {
                    count: formatNumber(remainingCardCount)
                  })
                }}
              </BaseButton>
            </div>
          </template>
          <div v-else class="assistants-table-wrap admin-list-panel">
            <table
              class="assistants-table w-full table-fixed divide-y divide-line"
            >
              <colgroup>
                <col style="width: 44px" />
                <col />
                <col style="width: 130px" />
                <col style="width: 115px" />
                <col style="width: 140px" />
                <col style="width: 130px" />
                <col style="width: 110px" />
                <col style="width: 100px" />
                <col style="width: 44px" />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col" class="table-head">
                    <input
                      type="checkbox"
                      :checked="allPageSelected"
                      :indeterminate="somePageSelected && !allPageSelected"
                      :aria-label="t('lensAdmin.modelReplacement.selectPage')"
                      @change="togglePageSelection($event.target.checked)"
                    />
                  </th>
                  <th
                    scope="col"
                    v-for="column in activeColumns"
                    :key="column"
                    class="table-head"
                  >
                    {{ column }}
                  </th>
                  <th scope="col" class="table-head">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                <tr
                  v-for="row in pagedAssistants"
                  :key="row.uuid"
                  class="transition-colors hover:bg-line-soft"
                >
                  <td class="table-cell">
                    <input
                      v-model="selectedAssistantUuids"
                      type="checkbox"
                      :value="row.uuid"
                      :aria-label="
                        t('lensAdmin.modelReplacement.selectAssistant', {
                          name: row.name
                        })
                      "
                    />
                  </td>
                  <td class="table-cell assistant-name-cell">
                    <div class="assistant-name-row">
                      <span
                        class="assistant-glyph"
                        :class="{
                          'assistant-glyph-smart':
                            (row.mode || row.routing_mode) === 'smart'
                        }"
                      >
                        <component
                          :is="assistantIcon(row)"
                          :size="18"
                          aria-hidden="true"
                        />
                      </span>
                      <div class="min-w-0">
                        <button
                          type="button"
                          class="assistant-name-action block max-w-full truncate text-left"
                          @click="openDetails(row)"
                        >
                          {{ row.name }}
                        </button>
                        <div
                          class="assistant-slug mt-1 font-mono text-xs text-ink-400"
                          :title="row.slug"
                        >
                          {{ row.slug }}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td
                    class="table-cell"
                    :data-label="t('lensAdmin.columns.status')"
                  >
                    <span
                      class="assistant-state"
                      :data-tone="assistantState(row).tone"
                      >{{ assistantState(row).label }}</span
                    >
                    <p
                      v-for="issue in row.management_checks?.issues || []"
                      :key="`${issue.code}-${issue.field}`"
                      class="assistant-table-issue"
                    >
                      {{ checkIssueLabel(issue) }}
                    </p>
                  </td>
                  <td
                    class="table-cell"
                    :data-label="t('lensAdmin.columns.visibility')"
                  >
                    <span
                      class="assistant-visibility"
                      :data-visibility="assistantVisibility(row.visibility)"
                      >{{ assistantVisibilityLabel(row.visibility, t) }}</span
                    >
                  </td>
                  <td
                    class="table-cell"
                    :data-label="t('lensAdmin.assistantList.model')"
                  >
                    <span
                      class="assistant-table-model"
                      :title="assistantModelName(row)"
                      >{{ assistantModelName(row) }}</span
                    >
                  </td>
                  <td
                    class="table-cell text-ink-600"
                    :data-label="t('lensAdmin.columns.dataAndTools')"
                  >
                    <div
                      data-testid="assistant-tool-counts"
                      class="flex items-center gap-2"
                    >
                      <span
                        class="data-tool-count"
                        :aria-label="`${t('lensAdmin.columns.datasource')} ${(row.datasource_bindings || []).length}`"
                      >
                        <Database :size="16" aria-hidden="true" />
                        <span>{{
                          (row.datasource_bindings || []).length
                        }}</span>
                      </span>
                      <span
                        class="data-tool-count"
                        :title="skillCountLabel(row)"
                        :aria-label="skillCountLabel(row)"
                      >
                        <BookOpen :size="16" aria-hidden="true" />
                        <span>{{ row.skill_summary?.enabled || 0 }}</span>
                      </span>
                      <span
                        class="data-tool-count"
                        :title="mcpCountLabel(row)"
                        :aria-label="mcpCountLabel(row)"
                      >
                        <Server :size="16" aria-hidden="true" />
                        <span>{{ row.mcp_summary?.enabled || 0 }}</span>
                      </span>
                    </div>
                  </td>
                  <td
                    class="table-cell assistant-table-number"
                    :data-label="t('lensAdmin.assistantList.questions')"
                  >
                    {{ formatNumber(row.management_checks?.questions_30d) }}
                  </td>
                  <td
                    class="table-cell assistant-table-updated"
                    :data-label="t('lensAdmin.columns.updatedAt')"
                  >
                    {{ formatDate(row.updated_at) }}
                  </td>
                  <td class="table-cell assistant-actions-cell">
                    <RowActionMenu
                      :label="`${t('common.moreActions')} · ${row.name}`"
                      :actions="assistantActions(row)"
                      @select="handleAssistantAction($event, row)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <PaginationBar
            prototype
            v-if="listView === 'table' && !loading && filteredAssistants.length"
            v-model:page-size="pageSize"
            :current-page="currentPage"
            :total="filteredAssistants.length"
            @page-size-change="handlePageSizeChange"
            @prev="goPrevPage"
            @next="goNextPage"
          />
        </div>
      </section>
    </div>

    <AssistantDetailDrawer
      :key="assistantIdentity()"
      :show="Boolean(detailAssistant)"
      :assistant="detailAssistant"
      :busy="Boolean(actionUuid)"
      :lensnode-name="lensNodeName(detailAssistant)"
      :state="detailAssistant ? assistantState(detailAssistant) : null"
      :model-names="detailAssistant?.management_checks?.models || {}"
      :node-state="detailNodeState"
      :assistant-type="
        (detailAssistant?.mode || detailAssistant?.routing_mode) === 'smart'
          ? t('lensAdmin.routingModes.smart')
          : assistantTypeLabel(detailAssistant?.capability)
      "
      @close="closeDetails"
      @copy-share="copyShareUrl"
      @edit="startEditFromDetail"
      @associate-datasources="editDatasourcesFromDetail"
      @replace-model="replaceDetailModel"
      @restore="restore"
      @runtime-updated="runtimeUpdated"
      @enablement="openEnablement"
    />

    <AssistantDeletionModal
      v-if="deletionBatch.length"
      :assistants="deletionBatch"
      @close="deletionBatch = []"
      @updated="deletionFinished"
    />

    <AssistantEnablementModal
      v-if="enablementBatch.length"
      :assistants="enablementBatch"
      :enabled="enablementTarget"
      @close="enablementBatch = []"
      @updated="enablementFinished"
    />

    <AssistantVisibilityModal
      v-if="visibilityBatch.length"
      :assistants="visibilityBatch"
      @close="visibilityBatch = []"
      @updated="visibilityBatchFinished"
    />

    <!-- Assistant Drawer (create wizard + edit) -->
    <AssistantModelReplacementModal
      v-if="showModelReplacement"
      :assistants="replacementAssistants"
      :selected-uuids="
        detailReplacementUuid ? [detailReplacementUuid] : selectedAssistantUuids
      "
      :initial-field="replacementInitialField"
      @close="closeModelReplacement"
      @updated="modelReplacementFinished"
      @refresh="load"
    />
    <AssistantFormDrawer
      :show="showDrawer"
      :embedded="embedded"
      :mode="mode"
      :form="form"
      :initial-step="editorInitialStep"
      :assistants="collaborationAssistants"
      :skills="skills"
      :environment-variable-sets="environmentVariableSets"
      :mcps="mcps"
      :plugin-connections="pluginConnections"
      :runtime-connections="runtimeConnections"
      :runtime-connections-error="runtimeConnectionsError"
      @retry-runtime-connections="loadFormResources"
      :plugin-manifests="pluginManifests"
      :plugin-icon-urls="pluginIconUrls"
      :llm-config-options="llmConfigOptions"
      :decision-catalog="decisionCatalog"
      :datasource-options="datasourceOptions"
      :form-resources-loading="formResourcesLoading"
      :can-create-resources="canCreateResources"
      :resource-catalogs="resourceCatalogs"
      :resource-editor-kind="resourceEditor?.kind"
      :resource-editor-open="resourceEditorOpen"
      :resource-handoff="resourceHandoff"
      :resource-pending-kinds="Object.keys(pendingResources)"
      @create-resource="openResourceEditor"
      @refresh-resource="retryResourceCatalog"
      @model-settings-opened="refreshModelsOnReturn = true"
      :saving="saving"
      :continue-label="continueLabel"
      :form-error="formError"
      @close="!saving && closeDrawer()"
      @save="save"
    />

    <component
      :is="resourceEditor.component"
      v-if="resourceEditor?.component"
      embedded
      from-assistant
      v-on="resourceEditor.listeners"
    />

    <UnsavedChangesDialog
      :show="discardConfirmOpen"
      @discard="confirmDiscardDrawer"
      @keep="discardConfirmOpen = false"
    />

    <ConfirmDeleteModal
      :show="Boolean(archiveConfirmRow)"
      :title="t('lensAdmin.assistantDetail.archiveTitle')"
      :message="
        t('lensAdmin.assistantDetail.archiveMessage', {
          name: archiveConfirmRow?.name || ''
        })
      "
      :confirm-text="t('lensAdmin.pages.assistants.archive')"
      :loading="
        Boolean(archiveConfirmRow && actionUuid === archiveConfirmRow.uuid)
      "
      icon-type="warning"
      variant="primary"
      @confirm="archive(archiveConfirmRow)"
      @cancel="closeArchiveConfirmation"
    />
  </component>
</template>

<script setup>
import {
  Bot,
  BookOpen,
  Code2,
  MessageCircle,
  Database,
  Plus,
  RefreshCw,
  Layers,
  List,
  SlidersHorizontal,
  Search,
  Server,
  UsersRound
} from '@lucide/vue'
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import apiClient from '@/api/index'
import { llmAdminApi } from '@/admin/api/llmAdmin'
import { copyToClipboard } from '@/utils/clipboard'
import { lensConfigurationErrorMessage } from '@/utils/lensConfigurationErrors'
import { assistantChatUrl } from '@/utils/lens'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  archiveAssistant,
  createAssistant,
  getAssistant,
  getDataSource,
  getPluginIcon,
  getPluginManifest,
  listAssistants,
  listAssistantRuntimeConnections,
  listDataSources,
  listDataSourceItems,
  listConnections,
  listPublicConfig,
  listLensNodes,
  listMcpServers,
  listEnvironmentVariableSets,
  listPlugins,
  listSkills,
  restoreAssistant,
  updateAssistant
} from '@/api/lens'
import { useToast } from '@/composables/useToast'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import ConfirmDeleteModal from '@/components/ui/ConfirmDeleteModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import UnsavedChangesDialog from '@/components/ui/UnsavedChangesDialog.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import AssistantSummaryCard from './AssistantSummaryCard.vue'
import ListResultState from './components/ListResultState.vue'

import { useUserStore } from '@/store/user'
import { isPlatformAdmin } from '@/utils/platformAccess'
import { createLatestRequestRunner } from './assistantAccessSelectors'
import {
  assistantManagementIssue,
  assistantVisibility,
  assistantVisibilityLabel
} from './assistantDetails'
import AssistantVisibilityModal from './AssistantVisibilityModal.vue'
import AssistantEnablementModal from './AssistantEnablementModal.vue'
import AssistantDeletionModal from './AssistantDeletionModal.vue'
import AssistantDetailDrawer from './AssistantDetailDrawer.vue'
import AssistantModelReplacementModal from './AssistantModelReplacementModal.vue'
import AssistantFormDrawer from './AssistantFormDrawerDirectEnvironment.vue'
import { buildWorkspaceGuidePayload } from './assistantWorkspaceGuide'
import {
  buildMcpEnvironmentBinding,
  buildSkillEnvironmentBinding
} from './assistantEnvironment'
import {
  formatAssistantType,
  listToText,
  normalizeList,
  splitList
} from './adminHelpers'

const props = defineProps({
  embedded: Boolean,
  continueLabel: { type: String, default: '' }
})
const emit = defineEmits(['saved', 'close'])

const { t, locale } = useI18n()
const { showSuccess, showError } = useToast()
const route = useRoute()
const router = useRouter()

const userStore = useUserStore()
const showNodeDetails = computed(() => isPlatformAdmin(userStore.userInfo))
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const canCreateResources = computed(
  () =>
    mode.value === 'create' &&
    !readonly.value &&
    (Boolean(userStore.delegation) ||
      (userStore.userInfo?.tenant_role === 'tenant_admin' &&
        !isPlatformAdmin(userStore.userInfo)))
)
const attentionOnly = ref(false)
const enablementFilter = ref('')
const enablementBatch = ref([])
const enablementTarget = ref(false)
const visibilityBatch = ref([])
const modelFilter = ref('')
const nodeFilter = ref('')
watch(showNodeDetails, (visible) => {
  if (!visible) {
    nodeFilter.value = ''
    resetPage()
  }
})
const listError = ref('')
const listLoaded = ref(false)
const listRequests = createLatestRequestRunner()
const detailRequests = createLatestRequestRunner()
const loading = ref(false)
const saving = ref(false)
const showDrawer = ref(false)
const mode = ref('create')
const editorInitialStep = ref('basic')
const form = ref({})
const formError = ref('')
const formBaseline = ref('')
const discardConfirmOpen = ref(false)
const showArchived = ref(false)
const archiveConfirmRow = ref(null)
const actionUuid = ref('')
const detailAssistant = ref(null)

const assistants = ref([])
const isEmptyDirectory = computed(
  () =>
    listLoaded.value &&
    !loading.value &&
    !listError.value &&
    assistants.value.length === 0
)
const selectedAssistantUuids = ref([])
const deletionBatch = ref([])
const showModelReplacement = ref(false)
const detailReplacementUuid = ref('')
const replacementInitialField = ref('agent_model_ref')
const replacementAssistants = computed(() =>
  detailReplacementUuid.value
    ? assistants.value.filter(
        ({ uuid }) => uuid === detailReplacementUuid.value
      )
    : assistants.value
)
const currentPage = ref(1)
const pageSize = ref(20)
const searchQuery = ref('')
const listView = ref('cards')
const initialCardCount = 12
const cardGrid = ref(null)
const cardsExpanded = ref(false)
const showFilters = ref(false)
const typeFilter = ref('')
const visibilityFilter = ref('')
const lensnodes = ref([])
const skills = ref([])
const environmentVariableSets = ref([])
const mcps = ref([])
const pluginConnections = ref([])
const runtimeConnections = ref([])
const runtimeConnectionsError = ref(false)
const requestedConnectionRef = ref('')
const pluginManifests = ref({})
const pluginIconUrls = ref({})
const globalSettings = ref([])
const llmConfigOptions = ref([])
const modelRefreshRequests = createLatestRequestRunner()
let refreshModelsOnReturn = false
const decisionCatalog = ref({ decisions: [] })
const datasourceOptions = ref([])
const collaborationAssistants = ref([])
const formResourcesLoading = ref(false)
const resourceEditor = shallowRef(null)
const resourceEditorOpen = ref(false)
const resourceHandoff = shallowRef(null)
const pendingResources = shallowRef({})
const resourceCatalogs = ref({})
const resourceEditors = {
  skills: () => import('./Skills.vue'),
  mcp: () => import('./Mcp.vue'),
  knowledge: () => import('./DataSources.vue')
}
const resourceRequests = Object.fromEntries(
  Object.keys(resourceEditors).map((kind) => [
    kind,
    createLatestRequestRunner()
  ])
)
let formResourcesPromise = null
let formResourcesLoaded = false
let globalSettingsPromise = null

const activeColumns = computed(() => [
  t('lensAdmin.pages.assistants.title'),
  t('lensAdmin.columns.status'),
  t('lensAdmin.columns.visibility'),
  t('lensAdmin.assistantList.model'),
  t('lensAdmin.columns.dataAndTools'),
  t('lensAdmin.assistantList.questions'),
  t('lensAdmin.columns.updatedAt')
])

function showBatchTable() {
  listView.value = 'table'
}

function assistantState(row) {
  if (row.status === 'archived')
    return { label: t('lensAdmin.pages.assistants.archived'), tone: 'muted' }
  if (row.is_enabled === false)
    return { label: t('lensAdmin.enablement.disabled'), tone: 'muted' }
  const issues = row.management_checks?.issues || []
  if (issues.some((issue) => issue.code === 'model_unavailable'))
    return {
      label: t('lensAdmin.assistantList.modelUnavailable'),
      tone: 'danger'
    }
  if (issues.length)
    return { label: t('lensAdmin.assistantList.incomplete'), tone: 'warning' }
  return { label: t('lensAdmin.enablement.enabled'), tone: 'success' }
}

function assistantModelName(row) {
  if (row.runtime_model_mode === 'instance_managed') {
    return t('lensAdmin.assistantRuntime.subscriptionSource')
  }
  const modelRef = row.agent_model_ref || row.runtime_connection_default_model_ref
  return (
    row.management_checks?.models?.[modelRef] ||
    (modelRef
      ? t('lensAdmin.managementChecks.unavailableModel', {
          ref: modelRef.slice(0, 8)
        })
      : row.runtime_connection_ref &&
          !row.management_checks?.issues?.some(
            (issue) => issue.code === 'model_missing'
          )
        ? t('lensAdmin.assistantRuntime.defaultModel')
        : '—')
  )
}

function formatNumber(value) {
  return Number.isFinite(value)
    ? new Intl.NumberFormat(locale.value).format(value)
    : '—'
}

function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : date.toLocaleDateString(locale.value)
}

function assistantActions(row) {
  const blocked = loading.value || readonly.value
  return [
    ...(row.status === 'active'
      ? [
          { key: 'edit', label: t('common.edit'), disabled: blocked },
          {
            key: 'replace',
            label: t('lensAdmin.modelReplacement.title'),
            disabled: blocked
          },
          {
            key: 'enablement',
            label: t(
              `lensAdmin.enablement.${row.is_enabled === false ? 'enable' : 'disable'}`
            ),
            disabled: blocked
          },
          {
            key: 'archive',
            label: t('lensAdmin.pages.assistants.archive'),
            disabled: blocked
          }
        ]
      : [
          {
            key: 'restore',
            label: t('lensAdmin.pages.assistants.restore'),
            disabled: blocked || actionUuid.value === row.uuid
          }
        ]),
    {
      key: 'delete',
      label: t('lensAdmin.deletion.title'),
      variant: 'danger',
      disabled: blocked
    }
  ]
}

function handleAssistantAction(action, row) {
  if (loading.value || readonly.value) return
  if (action === 'edit') startEdit(row)
  else if (action === 'replace') {
    selectedAssistantUuids.value = [row.uuid]
    openModelReplacement()
  } else if (action === 'enablement')
    openEnablement(row.is_enabled === false, row)
  else if (action === 'archive') requestArchive(row)
  else if (action === 'restore') restore(row)
  else if (action === 'delete') openDeletion(row)
}

const activeRows = computed(() =>
  assistants.value.filter((row) => !row.status || row.status === 'active')
)
const archivedRows = computed(() =>
  assistants.value.filter((row) => row.status === 'archived')
)
const activeCount = computed(() => activeRows.value.length)
const enabledCount = computed(
  () => activeRows.value.filter((row) => row.is_enabled !== false).length
)
const disabledCount = computed(() => activeCount.value - enabledCount.value)
const archivedCount = computed(() => archivedRows.value.length)
const attentionRows = computed(() =>
  activeRows.value.filter((row) => row.management_checks?.issues?.length)
)
const attentionCount = computed(() => attentionRows.value.length)
const modelAttentionRows = computed(() =>
  attentionRows.value.filter((row) =>
    row.management_checks.issues.some((issue) => issue.field !== 'lensnode')
  )
)
const viewRows = computed(() =>
  showArchived.value
    ? archivedRows.value
    : attentionOnly.value
      ? attentionRows.value
      : activeRows.value.filter(
          (row) =>
            !enablementFilter.value ||
            (row.is_enabled === false ? 'disabled' : 'enabled') ===
              enablementFilter.value
        )
)
const modelFields = [
  'agent_model_ref',
  'decision_model_ref',
  'multimodal_model_ref'
]
const affectedModelFields = computed(() =>
  modelFields.filter((field) =>
    modelAttentionRows.value.some((row) =>
      row.management_checks.issues.some((issue) => issue.field === field)
    )
  )
)
const listModels = computed(() => [
  ...new Map(
    assistants.value.flatMap((row) =>
      modelFields
        .filter((field) => row[field])
        .map((field) => [
          row[field],
          {
            uuid: row[field],
            name:
              row.management_checks?.models?.[row[field]] ||
              t('lensAdmin.managementChecks.unavailableModel', {
                ref: row[field].slice(0, 8)
              })
          }
        ])
    )
  ).values()
])
const listNodes = computed(() => [
  ...new Map(
    assistants.value
      .filter((row) => assistantNodeRef(row))
      .map((row) => [assistantNodeRef(row), { uuid: assistantNodeRef(row), name: lensNodeName(row) }])
  ).values()
])
const hasFilters = computed(() =>
  Boolean(
    searchQuery.value ||
      typeFilter.value ||
      visibilityFilter.value ||
      modelFilter.value ||
      nodeFilter.value
  )
)
const filteredAssistants = computed(() => {
  const query = searchQuery.value.trim().toLowerCase()
  return viewRows.value.filter((row) => {
    const modeValue = row.mode || row.routing_mode || 'direct'
    const matchesQuery =
      !query ||
      [row.name, row.slug, row.description]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
        .includes(query)
    const matchesType =
      !typeFilter.value ||
      (typeFilter.value === 'smart'
        ? modeValue === 'smart'
        : modeValue !== 'smart' && row.capability === typeFilter.value)
    const matchesVisibility =
      !visibilityFilter.value || row.visibility === visibilityFilter.value
    const matchesModel =
      !modelFilter.value ||
      modelFields.some((field) => row[field] === modelFilter.value)
    const matchesNode =
      !nodeFilter.value || (assistantNodeRef(row) || 'automatic') === nodeFilter.value
    return (
      matchesQuery &&
      matchesType &&
      matchesVisibility &&
      matchesModel &&
      matchesNode
    )
  })
})
const visibleCards = computed(() =>
  cardsExpanded.value
    ? filteredAssistants.value
    : filteredAssistants.value.slice(0, initialCardCount)
)
const remainingCardCount = computed(
  () => filteredAssistants.value.length - visibleCards.value.length
)
const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredAssistants.value.length / pageSize.value))
)
const pagedAssistants = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredAssistants.value.slice(start, start + pageSize.value)
})
const allPageSelected = computed(
  () =>
    pagedAssistants.value.length > 0 &&
    pagedAssistants.value.every((row) =>
      selectedAssistantUuids.value.includes(row.uuid)
    )
)
const somePageSelected = computed(() =>
  pagedAssistants.value.some((row) =>
    selectedAssistantUuids.value.includes(row.uuid)
  )
)

function togglePageSelection(checked) {
  const pageUuids = pagedAssistants.value.map((row) => row.uuid)
  selectedAssistantUuids.value = checked
    ? [...new Set([...selectedAssistantUuids.value, ...pageUuids])]
    : selectedAssistantUuids.value.filter((uuid) => !pageUuids.includes(uuid))
}

async function modelReplacementFinished() {
  const affectedDetailUuid = detailReplacementUuid.value
  closeModelReplacement()
  if (affectedDetailUuid) {
    if (detailAssistant.value?.uuid === affectedDetailUuid)
      await openDetails(detailAssistant.value)
  } else {
    selectedAssistantUuids.value = []
  }
  await load()
}

function resetPage() {
  currentPage.value = 1
  cardsExpanded.value = false
  selectedAssistantUuids.value = []
}

async function showAllCards() {
  if (!remainingCardCount.value) return
  cardsExpanded.value = true
  await nextTick()
  cardGrid.value?.children[initialCardCount]?.focus()
}

function clearFilters() {
  searchQuery.value = ''
  typeFilter.value = ''
  visibilityFilter.value = ''
  modelFilter.value = ''
  nodeFilter.value = ''
  resetPage()
}

function handlePageSizeChange() {
  currentPage.value = 1
}

function goPrevPage() {
  if (currentPage.value <= 1) return
  currentPage.value -= 1
}

function goNextPage() {
  if (currentPage.value >= totalPages.value) return
  currentPage.value += 1
}

function assistantNodeRef(row) {
  return row?.runtime_connection_node || row?.lensnode
}

function lensNodeName(value) {
  if (value?.runtime_model_mode === 'instance_managed') return t('lensAdmin.assistantRuntime.subscriptionNode')
  const uuid = typeof value === 'object' ? assistantNodeRef(value) : value
  if (!showNodeDetails.value) {
    return t(
      uuid
        ? 'lensAdmin.assistantPresentation.assignedEnvironment'
        : 'lensAdmin.assistantPresentation.automaticNode'
    )
  }
  const name = value?.runtime_connection_node_name || value?.lensnode_name
  if (name) return name
  const found = lensnodes.value.find((lensnode) => lensnode.uuid === uuid)
  return (
    found?.name ||
    (uuid
      ? t('lensAdmin.assistantPresentation.nodeUnavailable')
      : t('lensAdmin.assistantPresentation.automaticNode'))
  )
}

function assistantIcon(row) {
  if ((row.mode || row.routing_mode) === 'smart') return UsersRound
  return (
    {
      general_chat: MessageCircle,
      knowledge_qa: BookOpen,
      code_analysis: Code2
    }[row.capability] || Bot
  )
}

function assistantTypeLabel(value) {
  return formatAssistantType(value, t)
}

function shareUrl(row) {
  return assistantChatUrl(row.slug, globalSettings.value)
}

function skillCountLabel(row) {
  return t('lensAdmin.assistantDetail.skillCount', {
    count: row.skill_summary?.enabled || 0
  })
}

function mcpCountLabel(row) {
  return t('lensAdmin.assistantDetail.mcpCount', {
    count: row.mcp_summary?.enabled || 0
  })
}

async function copyShareUrl(row) {
  await loadGlobalSettings()
  if (await copyToClipboard(shareUrl(row))) {
    showSuccess(t('lens.share.copied'))
  } else {
    showError(t('lens.share.copyFailed'))
  }
}

async function load() {
  loading.value = true
  listError.value = ''
  const result = await listRequests.run(() =>
    listAssistants({ managed: true, archived: 'all' })
  )
  if (!result.current) return
  loading.value = false
  if (result.error) {
    listError.value = t('lensAdmin.messages.loadFailed')
    showError(listError.value)
    return
  }
  assistants.value = normalizeList(result.value)
  listLoaded.value = true
  collaborationAssistants.value = activeRows.value.filter(
    (row) => row.is_enabled !== false
  )
  selectedAssistantUuids.value = []
}

function checkIssueLabel(issue) {
  return assistantManagementIssue(issue, t).label
}

function showAttention() {
  enablementFilter.value = ''
  showArchived.value = false
  attentionOnly.value = true
  clearFilters()
}

function replaceAffectedModels(field) {
  if (readonly.value) return
  replacementInitialField.value = field
  selectedAssistantUuids.value = modelAttentionRows.value
    .filter((row) =>
      row.management_checks.issues.some((issue) => issue.field === field)
    )
    .map((row) => row.uuid)
  showModelReplacement.value = true
}

function openModelReplacement() {
  replacementInitialField.value = 'agent_model_ref'
  showModelReplacement.value = true
}

function closeModelReplacement() {
  showModelReplacement.value = false
  detailReplacementUuid.value = ''
}

function replaceDetailModel(field) {
  if (readonly.value || !detailAssistant.value) return
  detailReplacementUuid.value = detailAssistant.value.uuid
  replacementInitialField.value = field
  showModelReplacement.value = true
}

function showEnablementView(value) {
  switchArchiveView(false)
  enablementFilter.value = value
}

function openDeletion(row = null) {
  if (readonly.value || loading.value) return
  deletionBatch.value = (
    row
      ? [row]
      : assistants.value.filter((item) =>
          selectedAssistantUuids.value.includes(item.uuid)
        )
  ).map((item) => ({ ...item }))
}

async function deletionFinished() {
  detailAssistant.value = null
  await load()
}

function openEnablement(enabled, row = null) {
  if (readonly.value || loading.value) return
  enablementTarget.value = enabled
  enablementBatch.value = (
    row
      ? [row]
      : activeRows.value.filter((item) =>
          selectedAssistantUuids.value.includes(item.uuid)
        )
  ).map((item) => ({ ...item }))
}

async function enablementFinished() {
  await load()
  if (detailAssistant.value) {
    await openDetails(detailAssistant.value)
  }
}

function openVisibilityBatch() {
  if (readonly.value || loading.value) return
  visibilityBatch.value = activeRows.value
    .filter((row) => selectedAssistantUuids.value.includes(row.uuid))
    .map((row) => ({ ...row }))
}

async function visibilityBatchFinished() {
  visibilityBatch.value = []
  selectedAssistantUuids.value = []
  await load()
}

async function loadGlobalSettings() {
  if (globalSettings.value.length) return
  if (!globalSettingsPromise) {
    globalSettingsPromise = listPublicConfig()
      .then((rows) => {
        globalSettings.value = normalizeList(rows)
      })
      .finally(() => {
        globalSettingsPromise = null
      })
  }
  await globalSettingsPromise
}

function resolveRuntimeConnectionRef(preferred = '') {
  const rows = runtimeConnections.value
  if (preferred && rows.some(({ ref }) => ref === preferred)) return preferred
  return rows.find((item) => item.default)?.ref || ''
}

async function loadFormResources() {
  if (formResourcesPromise) {
    await formResourcesPromise
    return
  }
  formResourcesLoading.value = true
  runtimeConnectionsError.value = false
  const catalogs = Promise.all(
    Object.keys(resourceEditors).map((kind) => refreshResourceCatalog(kind))
  )
  const runtimeCatalog = listAssistantRuntimeConnections()
    .then((rows) => {
      runtimeConnections.value = normalizeList(rows)
      if (mode.value !== 'create') return
      if (requestedConnectionRef.value) {
        form.value.runtime_connection_ref = resolveRuntimeConnectionRef(requestedConnectionRef.value)
        requestedConnectionRef.value = ''
      } else if (!form.value.runtime_connection_ref) {
        form.value.runtime_connection_ref = resolveRuntimeConnectionRef()
      }
    })
    .catch(() => {
      runtimeConnections.value = []
      runtimeConnectionsError.value = true
    })
  const setup = formResourcesLoaded
    ? Promise.resolve()
    : Promise.all([
        listLensNodes(),
        listAssistants({ managed: true }),
        listEnvironmentVariableSets(),
        listConnections({ status: 'active' }),
        listPlugins(),
        llmAdminApi
          .getLLMConfigAll({ scope: 'global', model_type: 'all' })
          .catch(() => []),
        apiClient
          .get('/lens/admin/decision-catalog/')
          .then((response) => response.data?.data || response.data)
      ]).then(
        ([
          lensnodeRows,
          collaborationRows,
          environmentVariableSetRows,
          connectionRows,
          installedPlugins,
          llmRows,
          decisionRows
        ]) => {
          lensnodes.value = normalizeList(lensnodeRows)
          collaborationAssistants.value = normalizeList(collaborationRows)
          environmentVariableSets.value = normalizeList(
            environmentVariableSetRows
          )
          pluginConnections.value = normalizeList(connectionRows)
          llmConfigOptions.value = normalizeList(llmRows)
          decisionCatalog.value = decisionRows
          const plugins = normalizeList(installedPlugins)
          return Promise.all([
            Promise.all(plugins.map((plugin) => getPluginManifest(plugin.key))),
            loadPluginIcons(plugins)
          ]).then(([manifests]) => {
            formResourcesLoaded = true
            pluginManifests.value = Object.fromEntries(
              manifests.map((manifest) => [manifest.key, manifest])
            )
          })
        }
      )
  formResourcesPromise = Promise.allSettled([setup, catalogs, runtimeCatalog])
    .then(([result]) => {
      if (result.status === 'rejected') throw result.reason
    })
    .finally(() => {
      formResourcesPromise = null
      formResourcesLoading.value = false
    })
  await formResourcesPromise
}

async function refreshModelsAfterSettings() {
  if (!showDrawer.value || !refreshModelsOnReturn) return
  refreshModelsOnReturn = false
  const draft = form.value
  const result = await modelRefreshRequests.run(async () => {
    await formResourcesPromise?.catch(() => {})
    return llmAdminApi.getLLMConfigAll({
      scope: 'global',
      model_type: 'all'
    })
  })
  if (!result.current || !showDrawer.value || form.value !== draft) return
  if (result.error) refreshModelsOnReturn = true
  else llmConfigOptions.value = normalizeList(result.value)
}

async function loadResourceCatalog(kind, ids) {
  if (kind === 'knowledge') {
    const sources = normalizeList(await listDataSources({ page_size: 1000 }))
    const listed = new Set(sources.map(({ uuid }) => uuid))
    const missing = [...new Set(ids)].filter((uuid) => !listed.has(uuid))
    const extra = await Promise.all(
      missing.map((uuid) =>
        getDataSource(uuid).catch((error) => {
          if (error?.response?.status === 404) return null
          throw error
        })
      )
    )
    const rows = await Promise.all(
      [...sources, ...extra.filter(Boolean)].map(async (source) => ({
        ...source,
        items:
          source.status === 'active'
            ? await listDataSourceItems(source.uuid)
            : []
      }))
    )
    return { rows, hasEntries: rows.length > 0 }
  }

  const isSkill = kind === 'skills'
  const list = isSkill ? listSkills : listMcpServers
  const params = isSkill ? { compact: true } : {}
  const rows = normalizeList(await list({ ...params, usable: true }))
  const hasEntries =
    rows.length > 0 || normalizeList(await list(params)).length > 0
  return { rows, hasEntries }
}

async function refreshResourceCatalog(kind, ids = []) {
  const previous = resourceCatalogs.value[kind]
  resourceCatalogs.value[kind] = { ...previous, status: 'loading' }
  const result = await resourceRequests[kind].run(() =>
    loadResourceCatalog(kind, ids)
  )
  if (!result.current) return false
  if (result.error) {
    resourceCatalogs.value[kind] = {
      ...previous,
      status: [401, 403].includes(result.error?.response?.status)
        ? 'forbidden'
        : 'error'
    }
    return false
  }
  const { rows, hasEntries } = result.value
  const target = { knowledge: datasourceOptions, skills, mcp: mcps }[kind]
  target.value = rows
  resourceCatalogs.value[kind] = { status: 'ready', hasEntries }
  return true
}

function resetResourceFlow() {
  resourceEditor.value = null
  resourceEditorOpen.value = false
  pendingResources.value = {}
  resourceHandoff.value = null
}

async function openResourceEditor(kind) {
  if (
    !canCreateResources.value ||
    !showDrawer.value ||
    form.value.mode === 'smart' ||
    saving.value ||
    resourceEditor.value ||
    resourceCatalogs.value[kind]?.status !== 'ready' ||
    pendingResources.value[kind] ||
    !Object.hasOwn(resourceEditors, kind)
  )
    return
  const entry = { kind }
  const current = () => resourceEditor.value?.listeners === entry.listeners
  function close() {
    if (!current()) return
    resourceEditorOpen.value = false
    resourceEditor.value = null
    resourceHandoff.value = { kind, ids: [] }
  }
  entry.listeners = {
    opened: () => {
      if (current()) resourceEditorOpen.value = true
    },
    close,
    'open-failed': () => {
      if (!current()) return
      close()
      showError(t('lensAdmin.messages.loadFailed'))
    },
    saved: ({ createdUuids = [] } = {}) => {
      if (!current()) return
      close()
      pendingResources.value = {
        ...pendingResources.value,
        [kind]: {
          ids: createdUuids,
          draft: form.value,
          capability: form.value.capability
        }
      }
      void retryResourceCatalog(kind)
    }
  }
  resourceEditor.value = entry
  try {
    const { default: component } = await resourceEditors[kind]()
    if (current()) resourceEditor.value = { ...entry, component }
  } catch {
    entry.listeners['open-failed']()
  }
}

async function retryResourceCatalog(kind) {
  const pending = pendingResources.value[kind]
  if (resourceCatalogs.value[kind]?.status === 'loading') return
  const ids = pending?.ids || []
  const relevantIds =
    kind === 'knowledge'
      ? [
          ...ids,
          ...(form.value.datasource_bindings || []).map(
            ({ datasource_uuid }) => datasource_uuid
          )
        ]
      : ids
  if (!(await refreshResourceCatalog(kind, relevantIds))) return
  if (
    !pending ||
    pendingResources.value[kind] !== pending ||
    form.value !== pending.draft
  )
    return
  const remaining = { ...pendingResources.value }
  delete remaining[kind]
  pendingResources.value = remaining
  if (
    showDrawer.value &&
    canCreateResources.value &&
    pending.capability === form.value.capability
  ) {
    resourceHandoff.value = { kind, ids: pending.ids }
  }
}

async function loadPluginIcons(plugins) {
  revokePluginIconUrls()
  const entries = await Promise.all(
    plugins.map(async (plugin) => {
      if (!plugin.icon_url) return [plugin.key, '']
      try {
        const blob = await getPluginIcon(plugin.key)
        return [plugin.key, URL.createObjectURL(blob)]
      } catch {
        return [plugin.key, '']
      }
    })
  )
  pluginIconUrls.value = Object.fromEntries(entries)
}

function revokePluginIconUrls() {
  Object.values(pluginIconUrls.value).forEach((url) => {
    if (url) URL.revokeObjectURL(url)
  })
  pluginIconUrls.value = {}
}

function switchArchiveView(archived) {
  enablementFilter.value = ''
  showArchived.value = archived
  attentionOnly.value = false
  archiveConfirmRow.value = null
  detailAssistant.value = null
  clearFilters()
}

async function startCreate() {
  resetResourceFlow()
  detailAssistant.value = null
  mode.value = 'create'
  editorInitialStep.value = 'basic'
  formError.value = ''
  form.value = defaultForm()
  formBaseline.value = serializeForm(form.value)
  showDrawer.value = true
  loadFormResources().catch(() => {
    showError(t('lensAdmin.messages.loadFailed'))
  })
}

async function startEdit(row) {
  const assistant = await getAssistant(row.uuid)
  openAssistantEditor(assistant)
}

function openAssistantEditor(assistant, step = 'basic') {
  resetResourceFlow()
  mode.value = 'edit'
  editorInitialStep.value = step
  formError.value = ''
  form.value = formFromRow(assistant)
  formBaseline.value = serializeForm(form.value)
  showDrawer.value = true
  loadFormResources().catch(() => {
    showError(t('lensAdmin.messages.loadFailed'))
  })
}

async function openDetails(row) {
  const params = row.status === 'archived' ? { archived: true } : undefined
  const result = await detailRequests.run(() => getAssistant(row.uuid, params))
  if (!result.current) return
  if (result.error) {
    showError(t('lensAdmin.messages.loadFailed'))
  } else {
    detailAssistant.value = result.value
  }
}

function closeDetails() {
  detailRequests.invalidate()
  detailAssistant.value = null
}

const detailNodeState = computed(() => {
  if (!detailAssistant.value?.lensnode) return ''
  const issues = detailAssistant.value.management_checks?.issues
  if (!issues) return ''
  return issues.some((issue) => issue.field === 'lensnode')
    ? 'unavailable'
    : 'online'
})

function runtimeUpdated(assistant, saved) {
  if (detailAssistant.value?.uuid !== assistant.uuid) return
  detailAssistant.value = assistant
  if (saved) showSuccess(t('lensAdmin.messages.saveSuccess'))
  load()
}

function assistantIdentity() {
  return JSON.stringify([
    userStore.userInfo?.id,
    userStore.userInfo?.tenant?.uuid,
    userStore.userInfo?.tenant_role,
    userStore.delegation || null
  ])
}

watch(
  assistantIdentity,
  () => {
    if (detailReplacementUuid.value) closeModelReplacement()
    closeDetails()
  },
  { flush: 'sync' }
)

function startEditFromDetail(row) {
  closeDetails()
  startEdit(row)
}

async function editDatasourcesFromDetail(assistant) {
  const result = await detailRequests.run(() => getAssistant(assistant.uuid))
  if (!result.current || detailAssistant.value !== assistant || readonly.value)
    return
  if (result.error) {
    showError(t('lensAdmin.messages.loadFailed'))
    return
  }
  closeDetails()
  await nextTick()
  openAssistantEditor(result.value, 'execution')
}

function selectedVisionModelIsEligible(modelRef) {
  if (!modelRef) return true
  const config = llmConfigOptions.value.find((item) => item.uuid === modelRef)
  if (!config || config.is_active === false) return false
  const declared = config.config?.supports_vision ?? config.config?.vision
  return (
    config.vision_capability === 'supported' ||
    config.supports_vision === true ||
    declared === true ||
    config.capabilities?.includes?.('vision')
  )
}

function requestArchive(row) {
  archiveConfirmRow.value = row
}

function closeArchiveConfirmation() {
  if (actionUuid.value) return
  archiveConfirmRow.value = null
}

function closeDrawer() {
  if (
    !saving.value &&
    showDrawer.value &&
    serializeForm(form.value) !== formBaseline.value
  ) {
    discardConfirmOpen.value = true
    return
  }
  discardDrawer()
}

async function confirmDiscardDrawer() {
  discardConfirmOpen.value = false
  await nextTick()
  discardDrawer()
}

function discardDrawer() {
  resetResourceFlow()
  discardConfirmOpen.value = false
  showDrawer.value = false
  form.value = {}
  formError.value = ''
  formBaseline.value = ''
}

function serializeForm(value) {
  return JSON.stringify(value, (_, item) => {
    if (item && typeof item === 'object' && !Array.isArray(item)) {
      return Object.keys(item)
        .sort()
        .reduce((result, key) => {
          result[key] = item[key]
          return result
        }, {})
    }
    return item
  })
}

function defaultForm() {
  return {
    name: '',
    description: '',
    capability: '',
    slug: '',
    lensnode_uuid: '',
    datasource_bindings: [],
    runtime_connection_ref: resolveRuntimeConnectionRef(requestedConnectionRef.value),
    runtime_connection_name: '',
    runtime_model_mode: 'platform_managed',
    subscription_model_id: '',
    agent_model_ref: '',
    decision_model_ref: '',
    decision_auto: true,
    decision_gates: {},
    decision_analyses: {},
    execution_max_tokens: 0,
    execution_max_agent_turns: 0,
    max_concurrency: 5,
    multimodal_model_ref: '',
    exclude_extensions_text: '.lock,.pyc,.sqlite3',
    exclude_dirs_text: '.git,.venv,__pycache__,node_modules,dist,build',
    workspace_guide_overview: '',
    pre_prompt: '',
    post_prompt: '',
    skill_uuids: [],
    skill_environment_set_uuids: {},
    skill_environment_drafts: {},
    mcp_uuids: [],
    mcp_environment_set_uuids: {},
    mcp_environment_drafts: {},
    plugin_bindings: [],
    visibility: 'private',
    access_group_ids: [],
    access_user_ids: [],
    access_grant_options: [],
    settings: { datasource_routing: 'selected' },
    public_share_policy: 'inherit',
    enable_citations: true,
    enable_codegraph: true,
    status: 'active',
    mode: 'direct',
    collaboration_member_uuids: []
  }
}

function workspaceGuideSkillUuids() {
  return new Set(
    skills.value.filter((s) => s.kind === 'workspace_guide').map((s) => s.uuid)
  )
}

function formFromRow(row) {
  const wgUuids = workspaceGuideSkillUuids()
  return {
    uuid: row.uuid,
    name: row.name || '',
    description: row.description || '',
    capability: row.capability || 'general_chat',
    mode: row.mode || row.routing_mode || 'direct',
    collaboration_member_uuids: (row.collaboration_members || [])
      .map((member) => member.uuid)
      .filter(Boolean),
    slug: row.slug || '',
    lensnode_uuid: row.lensnode?.uuid || row.lensnode || '',
    datasource_bindings: Array.isArray(row.datasource_bindings)
      ? row.datasource_bindings
      : [],
    agent_model_ref: row.agent_model_ref || '',
    runtime_connection_ref: row.runtime_connection_ref || '',
    runtime_connection_name: row.runtime_connection_name || '',
    runtime_model_mode: row.runtime_model_mode || 'platform_managed',
    subscription_model_id: row.subscription_model_id || '',
    decision_model_ref: row.decision_model_ref || '',
    decision_auto: row.decision_auto !== false,
    decision_gates: structuredClone(row.decision_gates || {}),
    decision_analyses: structuredClone(row.decision_analyses || {}),
    execution_max_tokens: row.settings?.execution_budget?.max_tokens || 0,
    execution_max_agent_turns:
      row.settings?.execution_budget?.max_agent_turns || 0,
    max_concurrency: row.max_concurrency ?? 5,
    multimodal_model_ref: row.multimodal_model_ref || '',
    exclude_extensions_text: listToText(
      row.settings?.retrieval_policy?.exclude_extensions || [
        '.lock',
        '.pyc',
        '.sqlite3'
      ]
    ),
    exclude_dirs_text: listToText(
      row.settings?.retrieval_policy?.exclude_dirs || [
        '.git',
        '.venv',
        '__pycache__',
        'node_modules',
        'dist',
        'build'
      ]
    ),
    workspace_guide_overview: row.workspace_guide?.content || '',
    pre_prompt: row.settings?.pre_prompt || '',
    post_prompt: row.settings?.post_prompt || '',
    skill_uuids: (row.skill_bindings || [])
      .map((b) => b.skill?.uuid || b.skill_uuid)
      .filter((u) => u && !wgUuids.has(u)),
    skill_environment_set_uuids: Object.fromEntries(
      (row.skill_bindings || [])
        .filter((binding) => binding.environment_variable_set_uuid)
        .map((binding) => [
          binding.skill_uuid,
          binding.environment_variable_set_uuid
        ])
    ),
    skill_environment_drafts: {},
    mcp_uuids: (row.mcp_bindings || [])
      .map((b) => b.mcp_server?.uuid || b.mcp_uuid)
      .filter(Boolean),
    mcp_environment_set_uuids: Object.fromEntries(
      (row.mcp_bindings || [])
        .filter((binding) => binding.environment_variable_set_uuid)
        .map((binding) => [
          binding.mcp_uuid,
          binding.environment_variable_set_uuid
        ])
    ),
    mcp_environment_drafts: {},
    plugin_bindings: (row.plugin_bindings || []).map((binding) => ({
      connection_uuid: binding.connection_uuid,
      enabled: binding.enabled !== false,
      decision_gates: { ...(binding.decision_gates || {}) },
      decision_analyses: { ...(binding.decision_analyses || {}) },
      decision_auto: binding.decision_auto !== false
    })),
    visibility: row.visibility || 'private',
    access_group_ids: (row.access_grants || [])
      .filter((g) => g.type === 'group')
      .map((g) => g.id),
    access_user_ids: (row.access_grants || [])
      .filter((g) => g.type === 'user')
      .map((g) => g.id),
    access_grant_options: row.access_grants || [],
    settings: { ...(row.settings || {}), datasource_routing: 'selected' },
    public_share_policy: row.settings?.public_share?.policy || 'inherit',
    enable_citations: row.settings?.features?.citations !== false,
    enable_codegraph: row.settings?.features?.codegraph !== false,
    status: row.status || 'active'
  }
}

async function save(advance = false) {
  if (saving.value) return
  saving.value = true
  formError.value = ''
  try {
    if (!selectedVisionModelIsEligible(form.value.multimodal_model_ref)) {
      formError.value = t('lensAdmin.messages.invalidVisionModel')
      showError(formError.value)
      return
    }
    const payload = buildPayload()
    const uuid = form.value.uuid
    await saveByMode(uuid, payload, createAssistant, updateAssistant)
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    emit('saved', { advance })
    closeDrawer()
    await load()
  } catch (error) {
    formError.value = lensConfigurationErrorMessage(
      error,
      t,
      t('lensAdmin.messages.saveFailed')
    )
    showError(formError.value)
  } finally {
    saving.value = false
  }
}

async function saveByMode(uuid, payload, createFn, updateFn) {
  if (mode.value === 'create') {
    return createFn(payload)
  } else {
    return updateFn(uuid, payload)
  }
}

function buildPayload() {
  const personal = form.value.runtime_connection_ref && form.value.runtime_model_mode === 'instance_managed'
  const guideContent = (form.value.workspace_guide_overview || '').trim()
  return {
    name: form.value.name,
    description: form.value.description?.trim() || '',
    capability: form.value.capability || 'general_chat',
    mode: form.value.mode || 'direct',
    ...(form.value.mode === 'smart'
      ? {
          collaboration_member_uuids: [
            ...(form.value.collaboration_member_uuids || [])
          ]
        }
      : {}),
    slug: form.value.slug?.trim() || '',
    ...(form.value.lensnode_uuid
      ? { lensnode_uuid: form.value.lensnode_uuid }
      : {}),
    datasource_bindings:
      form.value.mode === 'smart' ? [] : form.value.datasource_bindings || [],
    ...(!personal && { agent_model_ref: form.value.agent_model_ref || null }),
    ...(form.value.runtime_connection_ref && { runtime_connection_ref: form.value.runtime_connection_ref }),
    ...(personal && { subscription_model_id: form.value.subscription_model_id || '' }),
    ...(!personal && { decision_model_ref: form.value.decision_model_ref || null }),
    decision_auto: form.value.decision_auto !== false,
    decision_gates: form.value.decision_gates || {},
    decision_analyses: form.value.decision_analyses || {},
    ...(mode.value === 'edit'
      ? { max_concurrency: Number(form.value.max_concurrency) || 5 }
      : {}),
    ...(!personal && { multimodal_model_ref: form.value.multimodal_model_ref || null }),
    settings: buildAssistantSettings(personal),
    workspace_guide: {
      ...buildWorkspaceGuidePayload({ content: guideContent })
    },
    skill_bindings: (form.value.skill_uuids || []).map((uuid) => {
      const skill = skills.value.find((item) => item.uuid === uuid) || {
        uuid,
        definition: {}
      }
      return buildSkillEnvironmentBinding(
        skill,
        form.value.skill_environment_set_uuids?.[uuid],
        form.value.skill_environment_drafts?.[uuid]
      )
    }),
    mcp_bindings: (form.value.mcp_uuids || []).map((uuid) => {
      const mcp = mcps.value.find((item) => item.uuid === uuid) || {
        uuid,
        environment: []
      }
      return buildMcpEnvironmentBinding(
        mcp,
        form.value.mcp_environment_set_uuids?.[uuid],
        form.value.mcp_environment_drafts?.[uuid]
      )
    }),
    plugin_bindings:
      form.value.mode === 'direct'
        ? (form.value.plugin_bindings || []).map((binding) => ({
            connection_uuid: binding.connection_uuid,
            enabled: binding.enabled !== false,
            decision_gates: { ...(binding.decision_gates || {}) },
            decision_analyses: { ...(binding.decision_analyses || {}) },
            decision_auto: binding.decision_auto !== false
          }))
        : [],
    visibility: form.value.visibility || 'private',
    ...(!userStore.delegation ? { access_grants: buildAccessGrants() } : {}),
    status: form.value.status || 'active'
  }
}

function buildAccessGrants() {
  if (form.value.visibility !== 'private') {
    return []
  }
  return [
    ...(form.value.access_group_ids || []).map((id) => ({
      type: 'group',
      id
    })),
    ...(form.value.access_user_ids || []).map((id) => ({
      type: 'user',
      id
    }))
  ]
}

function buildAssistantSettings(personal) {
  const settings = { ...(form.value.settings || {}) }
  settings.datasource_routing = 'selected'
  settings.retrieval_policy = {
    exclude_extensions: splitList(form.value.exclude_extensions_text),
    exclude_dirs: splitList(form.value.exclude_dirs_text)
  }
  if (form.value.pre_prompt?.trim()) {
    settings.pre_prompt = form.value.pre_prompt.trim()
  } else {
    delete settings.pre_prompt
  }
  if (form.value.post_prompt?.trim()) {
    settings.post_prompt = form.value.post_prompt.trim()
  } else {
    delete settings.post_prompt
  }
  const features = { ...(settings.features || {}) }
  features.codegraph = !!form.value.enable_codegraph
  if (
    form.value.mode === 'direct' &&
    ['knowledge_qa', 'code_analysis'].includes(form.value.capability)
  ) {
    features.citations = form.value.enable_citations !== false
  }
  settings.features = features
  if (
    form.value.public_share_policy &&
    form.value.public_share_policy !== 'inherit'
  ) {
    settings.public_share = { policy: form.value.public_share_policy }
  } else {
    delete settings.public_share
  }
  if (!personal) {
    settings.execution_budget = {
      max_tokens: executionBudgetValue(form.value.execution_max_tokens),
      max_agent_turns: executionBudgetValue(form.value.execution_max_agent_turns)
    }
  }
  return settings
}

function executionBudgetValue(value) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed) || parsed < 0) return 0
  return Math.min(Math.floor(parsed), 2147483647)
}

async function archive(row) {
  if (!row) return
  actionUuid.value = row.uuid
  try {
    await archiveAssistant(row.uuid)
    showSuccess(t('lensAdmin.messages.archiveSuccess'))
    archiveConfirmRow.value = null
    await load()
  } catch (error) {
    showError(t('lensAdmin.messages.archiveFailed'))
  } finally {
    actionUuid.value = ''
  }
}

async function restore(row) {
  actionUuid.value = row.uuid
  try {
    await restoreAssistant(row.uuid)
    showSuccess(t('lensAdmin.messages.restoreSuccess'))
    await load()
    if (detailAssistant.value?.uuid === row.uuid) {
      detailAssistant.value = await getAssistant(row.uuid)
    }
  } catch (error) {
    showError(t('lensAdmin.messages.restoreFailed'))
  } finally {
    actionUuid.value = ''
  }
}

watch(showDrawer, (visible, previous) => {
  if (!visible) refreshModelsOnReturn = false
  if (props.embedded && previous && !visible) emit('close')
})
onMounted(async () => {
  window.addEventListener('focus', refreshModelsAfterSettings)
  await load()
  if (props.embedded) {
    await startCreate()
    return
  }
  if (route.query.create === '1') {
    const connection = typeof route.query.connection === 'string' ? route.query.connection : ''
    await router.replace({
      path: route.path,
      query: { ...route.query, create: undefined, connection: undefined },
      hash: route.hash
    })
    if (!readonly.value && !listError.value) {
      requestedConnectionRef.value = connection
      await startCreate()
    }
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('focus', refreshModelsAfterSettings)
  modelRefreshRequests.invalidate()
  Object.values(resourceRequests).forEach((requests) => requests.invalidate())
  resetResourceFlow()
  listRequests.invalidate()
  detailRequests.invalidate()
  revokePluginIconUrls()
})
</script>

<style scoped>
.assistants-page {
  color: var(--sl-text-primary);
}
.assistants-page > .admin-page-heading {
  margin-bottom: 12px;
}

.assistant-list-body:has(.assistant-summary-grid) {
  padding-bottom: 32px;
}

.assistant-card-continuation {
  margin-top: 12px;
  text-align: center;
}

.assistant-card-continuation button[data-ui-button] {
  height: 36px;
  padding: 0 18px;
  border-color: var(--sl-border-strong);
  border-radius: 999px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 12.5px;
  font-weight: 600;
  letter-spacing: normal;
  line-height: 1;
}

.assistant-card-continuation button[data-ui-button]:hover {
  background: var(--sl-bg-hover);
}

@media (max-width: 820px), (pointer: coarse) {
  .assistant-card-continuation button[data-ui-button] {
    height: 44px;
  }
}

@media (max-width: 820px) {
  .assistant-list-body:has(.assistant-summary-grid) {
    padding-bottom: 28px;
  }
}

.assistant-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.assistant-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.assistant-empty h2 {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.4;
}
.assistant-empty p {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.assistant-empty > button {
  margin-top: 4px;
}
@media (min-width: 768px) {
  .assistant-empty > button {
    padding-right: 18px;
    padding-left: 18px;
  }
}

.filter-control {
  display: grid;
  min-width: 9.5rem;
  gap: 0.375rem;
  color: var(--sl-text-muted);
  font-size: 0.75rem;
}

.empty-state {
  display: grid;
  justify-items: center;
  gap: 0.5rem;
  padding: 3.5rem 1.5rem;
  text-align: center;
}

.empty-state > svg {
  margin-bottom: 0.5rem;
  color: var(--sl-text-subtle);
}

.empty-state h2 {
  color: var(--sl-text-secondary);
  font-size: 1.125rem;
  font-weight: 600;
}

.empty-state p {
  color: var(--sl-text-muted);
  font-size: 0.875rem;
}

.assistant-name-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  min-width: 0;
}

.assistant-glyph {
  display: grid;
  width: 2.25rem;
  height: 2.25rem;
  flex: none;
  place-items: center;
  border: 1px solid transparent;
  border-radius: 0.5rem;
  background: #eaf0ff;
  color: #6384f4;
}

.assistant-glyph-smart {
  border-color: transparent;
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}

.data-tool-count {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  border-radius: 0.375rem;
  padding: 0.25rem 0.4rem;
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--sl-text-secondary);
}

.assistants-table-wrap {
  max-width: 100%;
}

.table-head {
  @apply border-b border-line px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-ink-500;
}

.table-cell {
  @apply px-4 py-3 align-top text-sm text-ink-700;
}

.assistant-name-cell {
  max-width: 0;
  overflow: hidden;
}

.assistant-slug {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.assistant-actions-cell {
  overflow: hidden;
  white-space: nowrap;
}

.assistant-name-action {
  @apply font-medium text-ink-900 transition-colors;
  @apply hover:text-primary-700 hover:underline;
}
.assistants-table {
  min-width: 64rem;
}

@media (max-width: 820px) {
  .assistant-toolbar {
    align-items: stretch;
  }
  .filter-control {
    min-width: 0;
    max-width: none;
    flex: 1 1 100%;
  }
  .assistants-table {
    display: block;
    min-width: 0;
  }
  .assistants-table colgroup,
  .assistants-table thead {
    display: none;
  }
  .assistants-table tbody {
    display: block;
  }
  .assistants-table tr {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 44px;
    padding: 14px;
    gap: 10px 8px;
  }
  .assistants-table .table-cell {
    display: flex;
    align-items: center;
    justify-content: space-between;
    grid-column: 1 / -1;
    min-width: 0;
    height: auto;
    padding: 0;
    border: 0;
  }
  .assistants-table .table-cell::before {
    content: attr(data-label);
    flex: none;
    color: var(--sl-text-subtle);
    font-size: 12px;
  }
  .assistants-table .table-cell:first-child {
    grid-column: 2;
    grid-row: 1;
    justify-self: end;
    align-self: start;
  }
  .assistants-table .assistant-name-cell {
    grid-column: 1;
    grid-row: 1;
    max-width: none;
    justify-content: start;
    padding-bottom: 6px;
  }
  .assistants-table .assistant-name-action {
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .assistants-table .assistant-actions-cell {
    grid-column: 2;
    justify-self: end;
  }
}
</style>
