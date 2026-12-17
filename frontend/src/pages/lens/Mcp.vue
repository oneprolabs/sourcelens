<template>
  <component :is="embedded ? 'div' : AdminLayout" :class="{ hidden: embedded }">
    <div
      class="flex max-w-full flex-col gap-4 py-4"
      :class="{ 'official-catalogs': officialCatalog }"
    >
      <template v-if="officialCatalog">
        <header class="admin-page-heading">
          <div class="admin-heading-copy">
            <h1 ref="catalogHeading" tabindex="-1">
              {{ t('catalog.officialMcp') }}
              <span
                v-if="!loading && !catalogLoadError && mcps.length"
                class="admin-heading-count"
                >{{ mcps.length }}</span
              >
            </h1>
            <p>{{ t('catalog.officialCatalogDescription') }}</p>
          </div>
          <div class="official-catalog-heading-actions">
            <BaseButton
              variant="outline"
              size="sm"
              :loading="loading"
              @click="load()"
              >{{ t('common.refresh') }}</BaseButton
            >
            <BaseButton variant="primary" size="sm" @click="startCreate">
              <Plus :size="14" aria-hidden="true" />
              {{ t('lensAdmin.pages.mcp.action') }}
            </BaseButton>
          </div>
        </header>
        <section class="admin-list-panel">
          <div
            v-if="!loading && !catalogLoadError && mcps.length"
            class="admin-list-toolbar official-catalog-toolbar"
          >
            <div
              class="admin-status-tabs"
              role="group"
              :aria-label="t('lensAdmin.columns.status')"
            >
              <button
                v-for="tab in officialStatusTabs"
                :key="tab.value"
                type="button"
                :aria-pressed="statusFilter === tab.value"
                @click="statusFilter = tab.value"
              >
                {{ tab.label }}
                <small v-if="!catalogLoadError">{{ tab.count }}</small>
              </button>
            </div>
            <div
              class="admin-toolbar-search platform-list-search platform-list-search-compact"
            >
              <Search :size="14" aria-hidden="true" />
              <input
                ref="catalogSearchInput"
                v-model="searchQuery"
                type="search"
                :aria-label="t('common.search')"
                :placeholder="t('catalog.mcpSearch')"
              />
              <button
                v-if="searchQuery"
                type="button"
                class="platform-list-search-clear"
                :aria-label="t('lensAdmin.datasourceSearch.clear')"
                @click="clearCatalogSearch"
              >
                <X :size="14" aria-hidden="true" />
              </button>
            </div>
            <button
              v-if="searchQuery || statusFilter !== 'all'"
              type="button"
              class="official-catalog-clear"
              @click="clearCatalogFilters"
            >
              {{ t('catalog.clearAll') }}
            </button>
          </div>
          <label
            v-if="!loading && !catalogLoadError && filteredMcps.length"
            class="official-catalog-mobile-select"
          >
            <BaseCheckbox
              :model-value="allPageSelected"
              :indeterminate="somePageSelected && !allPageSelected"
              :disabled="pageDisabled && !somePageSelected"
              :aria-label="
                t(
                  pageDisabled && somePageSelected && !allPageSelected
                    ? 'catalog.publication.clearPage'
                    : 'catalog.publication.selectPage'
                )
              "
              @update:model-value="togglePage"
            />
            {{ t('catalog.publication.selectPage') }}
          </label>
          <CatalogPublicationBar
            kind="mcp"
            :selected="selected"
            @clear="clearCatalogPublication"
            @completed="publicationCompleted"
          />
          <CatalogRetryState
            v-if="catalogLoadError"
            :loading="loading"
            @retry="load"
          />
          <ListLoadingState v-else-if="loading" class="catalog-list-loading" />
          <div v-else-if="!mcps.length" class="official-catalog-empty">
            <span class="official-catalog-empty-icon"
              ><Plug :size="20" aria-hidden="true"
            /></span>
            <h2>{{ t('catalog.noOfficialMcp') }}</h2>
            <p>{{ t('catalog.noOfficialResourceHint') }}</p>
            <BaseButton variant="primary" size="sm" @click="startCreate">
              <Plus :size="14" aria-hidden="true" />
              {{ t('lensAdmin.pages.mcp.action') }}
            </BaseButton>
          </div>
          <ListResultState
            v-else-if="!filteredMcps.length"
            :query="searchQuery"
            @clear="clearCatalogFilters"
          />
          <template v-else>
            <div
              class="official-catalog-table-wrap"
              role="region"
              :aria-label="t('catalog.officialMcp')"
              tabindex="0"
            >
              <table class="official-catalog-table">
                <thead>
                  <tr>
                    <th scope="col">
                      <span class="official-catalog-header-selection"
                        ><BaseCheckbox
                          :model-value="allPageSelected"
                          :indeterminate="somePageSelected && !allPageSelected"
                          :disabled="pageDisabled && !somePageSelected"
                          :aria-label="
                            t(
                              pageDisabled &&
                                somePageSelected &&
                                !allPageSelected
                                ? 'catalog.publication.clearPage'
                                : 'catalog.publication.selectPage'
                            )
                          "
                          :title="
                            pageDisabled && !somePageSelected
                              ? t('catalog.publication.limit')
                              : ''
                          "
                          @update:model-value="togglePage"
                        />
                        MCP Server</span
                      >
                    </th>
                    <th scope="col">{{ t('lensAdmin.skills.version') }}</th>
                    <th scope="col">{{ t('lensAdmin.columns.status') }}</th>
                    <th scope="col">
                      {{ t('catalog.environment') }}
                    </th>
                    <th scope="col">{{ t('catalog.tenantCount') }}</th>
                    <th scope="col">{{ t('catalog.assistantCount') }}</th>
                    <th scope="col">{{ t('lensAdmin.skills.updatedAt') }}</th>
                    <th scope="col">
                      <span class="sr-only">{{ t('common.actions') }}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="row in pagedMcps"
                    :key="row.uuid"
                    @click="openDetail(row)"
                  >
                    <td>
                      <div class="official-catalog-identity">
                        <label
                          class="official-catalog-row-selection"
                          @click.stop
                        >
                          <BaseCheckbox
                            :model-value="isSelected(row)"
                            :disabled="
                              selected.length >= 100 && !isSelected(row)
                            "
                            :aria-label="
                              t('catalog.publication.selectRow', {
                                name: row.name
                              })
                            "
                            @update:model-value="toggleRow(row, $event)"
                          />
                        </label>
                        <CatalogTile
                          class="official-catalog-icon"
                          :name="row.name"
                        />
                        <div class="min-w-0">
                          <button
                            type="button"
                            class="official-catalog-name"
                            @click.stop="openDetail(row)"
                          >
                            {{ row.name }}
                          </button>
                          <div
                            class="official-catalog-subtitle"
                            :title="mcpTarget(row)"
                          >
                            {{ row.transport }} · {{ mcpTarget(row) }}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td :data-label="t('lensAdmin.skills.version')">
                      {{ row.version || emptyValue }}
                    </td>
                    <td :data-label="t('lensAdmin.columns.status')">
                      <span
                        class="official-catalog-status"
                        :class="{ 'is-enabled': row.enabled }"
                        >{{
                          t(
                            row.enabled
                              ? 'catalog.published'
                              : 'catalog.unpublished'
                          )
                        }}</span
                      >
                    </td>
                    <td :data-label="t('catalog.environment')">
                      <CatalogEnvironment
                        :declarations="
                          Array.isArray(row.environment) ? row.environment : []
                        "
                      />
                    </td>
                    <td :data-label="t('catalog.tenantCount')">
                      {{ row.enabled_tenant_count ?? '—' }}
                    </td>
                    <td :data-label="t('catalog.assistantCount')">
                      {{ row.bound_count ?? '—' }}
                    </td>
                    <td :data-label="t('lensAdmin.skills.updatedAt')">
                      {{ formatDate(row.updated_at) }}
                    </td>
                    <td class="official-catalog-actions" @click.stop>
                      <RowActions
                        :row="row"
                        :label="t('common.moreActions') + ' — ' + row.name"
                        prototype
                        @edit="startEdit"
                        @delete="remove"
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <PaginationBar
              v-if="filteredMcps.length"
              prototype
              v-model:page-size="pageSize"
              :current-page="currentPage"
              :total="filteredMcps.length"
              @page-size-change="handlePageSizeChange"
              @prev="goPrevPage"
              @next="goNextPage"
            />
          </template>
        </section>
      </template>
      <section
        v-else
        class="overflow-hidden rounded-lg border border-line bg-surface shadow-sm"
      >
        <div
          class="flex flex-col gap-4 border-b border-line px-5 py-4 lg:flex-row lg:items-start lg:justify-between"
        >
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <h1 class="text-xl font-semibold text-ink-900">
                {{
                  officialCatalog
                    ? t('catalog.officialMcp')
                    : t('catalog.privateMcp')
                }}
              </h1>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <BaseButton
              variant="outline"
              size="sm"
              :loading="loading"
              @click="load()"
            >
              {{ t('common.refresh') }}
            </BaseButton>
            <BaseButton variant="primary" size="sm" @click="startCreate">
              {{ t('lensAdmin.pages.mcp.action') }}
            </BaseButton>
          </div>
        </div>

        <div class="px-5 py-4">
          <BaseLoading v-if="loading && mcps.length === 0" />

          <div
            v-else-if="mcps.length === 0"
            class="rounded-lg border border-line bg-surface-sunken py-16 text-center"
          >
            <p class="text-sm font-medium text-ink-500">
              {{ t('common.noData') }}
            </p>
          </div>

          <div
            v-else
            class="relative overflow-x-auto rounded-lg border border-line bg-surface"
          >
            <table class="min-w-full divide-y divide-line">
              <thead class="bg-surface-sunken">
                <tr>
                  <th
                    v-for="column in columns"
                    :key="column"
                    class="table-head"
                  >
                    {{ column }}
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                <tr
                  v-for="row in pagedMcps"
                  :key="row.uuid"
                  class="transition-colors hover:bg-line-soft"
                >
                  <td class="table-cell font-medium text-ink-900">
                    {{ row.name }}
                  </td>
                  <td class="table-cell font-mono text-ink-500">
                    {{ row.transport }}
                  </td>
                  <td class="table-cell font-mono text-ink-500">
                    {{ mcpTarget(row) }}
                  </td>
                  <td class="table-cell">
                    <StatusBadge
                      :status="row.enabled ? 'enabled' : 'disabled'"
                    />
                  </td>
                  <td
                    v-if="officialCatalog"
                    class="table-cell text-xs text-ink-500"
                  >
                    <p>
                      {{
                        t('catalog.enabledTenants', {
                          count: row.enabled_tenant_count || 0
                        })
                      }}
                    </p>
                    <p>
                      {{
                        t('catalog.boundCount', { count: row.bound_count || 0 })
                      }}
                    </p>
                  </td>
                  <td class="table-cell">
                    <RowActions :row="row" @edit="startEdit" @delete="remove" />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <PaginationBar
            v-if="!loading"
            v-model:page-size="pageSize"
            :current-page="currentPage"
            :total="mcps.length"
            @page-size-change="handlePageSizeChange"
            @prev="goPrevPage"
            @next="goNextPage"
          />
        </div>
      </section>

      <BaseDrawer
        :show="showDetail"
        :title="detailRow?.name || t('catalog.officialMcp')"
        :subtitle="detailSubtitle"
        width="5xl"
        panel-class="official-catalog-drawer"
        @close="closeDetail"
      >
        <template #tabs>
          <div
            class="official-catalog-detail-tabs"
            role="tablist"
            :aria-label="t('catalog.officialMcp')"
          >
            <button
              v-for="tab in detailTabs"
              :id="`mcp-detail-tab-${tab.key}`"
              :key="tab.key"
              type="button"
              role="tab"
              :aria-selected="detailTab === tab.key"
              :aria-controls="`mcp-detail-panel-${tab.key}`"
              :tabindex="detailTab === tab.key ? 0 : -1"
              @click="detailTab = tab.key"
              @keydown="navigateDetailTabs"
            >
              {{ tab.label
              }}<span v-if="tab.count !== null">{{ tab.count }}</span>
            </button>
          </div>
        </template>
        <template v-if="detailRow">
          <section
            v-show="detailTab === 'overview'"
            id="mcp-detail-panel-overview"
            role="tabpanel"
            aria-labelledby="mcp-detail-tab-overview"
          >
            <dl
              class="official-catalog-detail-summary official-catalog-overview-summary"
            >
              <div>
                <dt>{{ t('catalog.detailType') }}</dt>
                <dd>MCP Server</dd>
              </div>
              <div>
                <dt>{{ t('catalog.detailIdentifier') }}</dt>
                <dd class="break-all font-mono">{{ detailRow.name }}</dd>
              </div>
              <div>
                <dt>{{ t('lensAdmin.columns.status') }}</dt>
                <dd>
                  <span
                    class="official-catalog-status"
                    :class="{ 'is-enabled': detailRow.enabled }"
                    >{{
                      t(
                        detailRow.enabled
                          ? 'catalog.published'
                          : 'catalog.unpublished'
                      )
                    }}</span
                  >
                </dd>
              </div>
              <div>
                <dt>{{ t('lensAdmin.skills.version') }}</dt>
                <dd class="break-all font-mono">
                  {{ detailRow.version || emptyValue }}
                </dd>
              </div>
              <div>
                <dt>{{ t('catalog.detailUsage') }}</dt>
                <dd>
                  {{ detailRow.enabled_tenant_count ?? emptyValue }} /
                  {{ detailRow.bound_count ?? emptyValue }}
                </dd>
              </div>
            </dl>
          </section>
          <section
            v-show="detailTab === 'environment'"
            id="mcp-detail-panel-environment"
            role="tabpanel"
            aria-labelledby="mcp-detail-tab-environment"
            tabindex="0"
          >
            <CatalogConfigurationDetails
              :fields="detailEnvironment"
              :help-text="t('lensAdmin.mcp.environmentVariablesHelp')"
              :empty-text="t('catalog.noEnvironmentVariables')"
              editable
              @edit="editEnvironmentFromDetail"
            />
          </section>
          <section
            v-show="detailTab === 'version'"
            id="mcp-detail-panel-version"
            role="tabpanel"
            aria-labelledby="mcp-detail-tab-version"
            tabindex="0"
          >
            <div class="mcp-current-version">
              <h3 id="mcp-current-version-title">
                {{ t('catalog.currentVersion') }}
              </h3>
              <table aria-labelledby="mcp-current-version-title">
                <colgroup>
                  <col class="mcp-version-column" />
                  <col />
                  <col class="mcp-version-date-column" />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">{{ t('lensAdmin.skills.version') }}</th>
                    <th scope="col">{{ t('catalog.versionDescription') }}</th>
                    <th scope="col">{{ t('lensAdmin.skills.updatedAt') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>
                      <strong>{{ detailRow.version || emptyValue }}</strong>
                    </td>
                    <td>
                      {{
                        t(
                          detailRow.version
                            ? 'catalog.mcpVersionSource'
                            : 'catalog.mcpVersionEmpty'
                        )
                      }}
                      <span v-if="detailRow.version" class="mcp-version-badge">
                        {{ t('catalog.versionCurrentBadge') }}
                      </span>
                    </td>
                    <td>{{ formatDate(detailRow.updated_at) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <dl class="official-catalog-detail-summary mt-4">
              <div>
                <dt>{{ t('lensAdmin.skills.uuid') }}</dt>
                <dd class="break-all font-mono">{{ detailRow.uuid }}</dd>
              </div>
            </dl>
          </section>
          <section
            v-show="detailTab === 'enabled'"
            id="mcp-detail-panel-enabled"
            role="tabpanel"
            aria-labelledby="mcp-detail-tab-enabled"
          >
            <dl class="official-catalog-detail-summary">
              <div>
                <dt>{{ t('catalog.tenantCount') }}</dt>
                <dd>{{ detailRow.enabled_tenant_count ?? emptyValue }}</dd>
              </div>
              <div>
                <dt>{{ t('catalog.assistantCount') }}</dt>
                <dd>{{ detailRow.bound_count ?? emptyValue }}</dd>
              </div>
            </dl>
          </section>
        </template>
        <template #footer>
          <BaseButton variant="outline" @click="closeDetail">{{
            t('common.close')
          }}</BaseButton>
          <BaseButton
            v-if="detailRow"
            variant="outline"
            @click="editFromDetail"
          >
            {{
              t(
                detailTab === 'version'
                  ? 'catalog.editMcpVersion'
                  : 'common.edit'
              )
            }}
          </BaseButton>
        </template>
      </BaseDrawer>

      <component
        :is="embedded ? BaseDrawer : BaseModal"
        :show="showModal"
        :title="modalTitle"
        @close="closeModal"
      >
        <form id="mcp-form" @submit.prevent="save">
          <p v-if="fromAssistant" class="mb-4 text-sm text-ink-600">
            {{ t('lensAdmin.creation.resourceRetention') }}
          </p>
          <fieldset v-if="mode === 'version'" :disabled="saving">
            <FormRow
              :label="t('lensAdmin.skills.version')"
              for-id="mcp-version-input"
            >
              <input
                id="mcp-version-input"
                ref="versionEditor"
                v-model.trim="form.version"
                class="form-input"
                maxlength="64"
              />
            </FormRow>
          </fieldset>
          <fieldset v-else :disabled="saving" class="min-w-0 space-y-4">
            <FormRow :label="t('lensAdmin.fields.name')">
              <input v-model="form.name" class="form-input" required />
            </FormRow>
            <div class="grid gap-4 md:grid-cols-2">
              <FormRow :label="t('lensAdmin.fields.transport')">
                <BaseSelect v-model="form.transport">
                  <option value="url">url</option>
                  <option value="stdio">stdio</option>
                  <option v-if="!officialCatalog" value="plugin">plugin</option>
                </BaseSelect>
              </FormRow>
              <FormRow
                v-if="form.transport !== 'plugin'"
                :label="t('lensAdmin.fields.endpoint')"
              >
                <input v-model="form.endpoint" class="form-input" />
              </FormRow>
            </div>
            <template v-if="form.transport === 'plugin'">
              <FormRow :label="t('lensAdmin.mcp.pluginConnection')">
                <BaseSelect
                  :model-value="form.connection_uuid"
                  @update:model-value="handleConnectionChange"
                >
                  <option value="">
                    {{ t('lensAdmin.mcp.selectConnection') }}
                  </option>
                  <option
                    v-for="connection in pluginConnections"
                    :key="connection.uuid"
                    :value="connection.uuid"
                  >
                    {{ connection.name }} · {{ connection.plugin_key }}
                  </option>
                </BaseSelect>
              </FormRow>
              <FormRow :label="t('lensAdmin.mcp.pluginTools')">
                <div class="space-y-2 rounded-lg border border-line p-3">
                  <label
                    v-for="tool in pluginTools"
                    :key="tool.key"
                    class="flex items-start gap-2 text-sm text-ink-700"
                  >
                    <input
                      type="checkbox"
                      class="mt-1"
                      :checked="form.tools.includes(tool.key)"
                      @change="togglePluginTool(tool.key)"
                    />
                    <span>
                      <span class="font-medium text-ink-900">{{
                        tool.key
                      }}</span>
                      <span class="mt-0.5 block text-xs text-ink-500">
                        {{ tool.description }}
                      </span>
                    </span>
                  </label>
                  <p v-if="!pluginTools.length" class="text-xs text-ink-500">
                    {{ t('lensAdmin.mcp.noPluginTools') }}
                  </p>
                </div>
                <p class="mt-2 text-xs leading-5 text-ink-500">
                  {{ t('lensAdmin.mcp.pluginAdapterHint') }}
                </p>
              </FormRow>
            </template>
            <template v-else>
              <FormRow :label="t('lensAdmin.fields.config')">
                <KeyValueEditor
                  v-model="form.config_rows"
                  :key-label="t('lensAdmin.fields.configKey')"
                  :value-label="t('lensAdmin.fields.configValue')"
                  :mask-sensitive-values="true"
                  :configured-label="t('lensAdmin.mcp.secretConfigured')"
                />
                <p class="mt-2 text-xs leading-5 text-ink-500">
                  {{ t('lensAdmin.mcp.sensitiveConfigHint') }}
                </p>
              </FormRow>
              <div ref="environmentEditor">
                <SkillEnvironmentEditor
                  v-model="form.environment"
                  :empty-text="t('catalog.noEnvironmentVariables')"
                  :help-text="t('lensAdmin.mcp.environmentVariablesHelp')"
                />
              </div>
              <p class="text-xs leading-5 text-ink-500">
                {{
                  t('lensAdmin.mcp.environmentPlaceholderHint', {
                    placeholder: '${VARIABLE_NAME}'
                  })
                }}
              </p>
            </template>
            <BooleanRow v-model="form.enabled" />
          </fieldset>
          <p v-if="formError" role="alert" class="mt-4 text-sm text-danger-700">
            {{ formError }}
          </p>
        </form>
        <template #footer>
          <AdminFormActions>
            <template #primary>
              <BaseButton
                :loading="saving"
                variant="primary"
                type="submit"
                form="mcp-form"
              >
                {{ t('common.save') }}
              </BaseButton>
            </template>
            <template #cancel>
              <BaseButton
                variant="outline"
                :disabled="saving"
                @click="closeModal"
              >
                {{ t('common.cancel') }}
              </BaseButton>
            </template>
          </AdminFormActions>
        </template>
      </component>
    </div>
  </component>
</template>

<script setup>
import { Plug, Plus, Search, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  createMcpServer,
  deleteMcpServer,
  getPluginManifest,
  listConnections,
  listMcpServers,
  listPlugins,
  updateMcpServer
} from '@/api/lens'
import { useToast } from '@/composables/useToast'
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import { lensConfigurationErrorMessage } from '@/utils/lensConfigurationErrors'

import BooleanRow from './components/BooleanRow.vue'
import CatalogEnvironment from './components/CatalogEnvironment.vue'
import CatalogConfigurationDetails from './components/CatalogConfigurationDetails.vue'
import CatalogPublicationBar from './components/CatalogPublicationBar.vue'
import CatalogRetryState from './components/CatalogRetryState.vue'
import ListLoadingState from './components/ListLoadingState.vue'
import ListResultState from './components/ListResultState.vue'
import CatalogTile from './components/CatalogTile.vue'
import FormRow from './components/FormRow.vue'
import KeyValueEditor from './components/KeyValueEditor.vue'
import RowActions from './components/RowActions.vue'
import SkillEnvironmentEditor from './components/SkillEnvironmentEditor.vue'
import { EMPTY_VALUE as emptyValue, normalizeList } from './adminHelpers'
import { useCatalogSelection } from './catalogSelection'
import {
  buildMcpEnvironment,
  mcpConfigToRows,
  mcpEnvironmentForm,
  mcpRowsToConfig
} from './mcpConfig'

const props = defineProps({
  embedded: Boolean,
  fromAssistant: Boolean,
  initialMcpUuid: { type: String, default: '' }
})
const emit = defineEmits(['saved', 'close', 'opened'])
const { t, locale } = useI18n()
const route = useRoute()
const officialCatalog = computed(() => route.meta.catalogMode === 'official')
const { showSuccess, showError } = useToast()

const mcps = ref([])
const connections = ref([])
const pluginManifests = ref({})
const currentPage = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const catalogLoadError = ref(false)
const catalogHeading = ref(null)
const searchQuery = ref('')
const catalogSearchInput = ref(null)
const statusFilter = ref('all')
const saving = ref(false)
const showModal = ref(false)
const showDetail = ref(false)
const detailRow = ref(null)
const environmentEditor = ref(null)
const versionEditor = ref(null)
const detailTab = ref('overview')
const detailEnvironment = computed(() =>
  Array.isArray(detailRow.value?.environment)
    ? detailRow.value.environment.filter((item) => item?.name)
    : []
)
const detailTabs = computed(() => [
  { key: 'overview', label: t('catalog.detailOverview'), count: null },
  {
    key: 'environment',
    label: t('catalog.detailEnvironment'),
    count: detailEnvironment.value.length
  },
  { key: 'version', label: t('catalog.detailVersion'), count: null },
  {
    key: 'enabled',
    label: t('catalog.detailEnabled'),
    count: detailRow.value?.enabled_tenant_count ?? null
  }
])
const detailSubtitle = computed(() =>
  detailRow.value
    ? `${t('catalog.officialMcp')} · ${detailRow.value.version || emptyValue} · ${t(detailRow.value.enabled ? 'catalog.published' : 'catalog.unpublished')}`
    : ''
)

async function navigateDetailTabs(event) {
  const keys = detailTabs.value.map((tab) => tab.key)
  const index = keys.indexOf(detailTab.value)
  let next
  if (event.key === 'ArrowRight') next = (index + 1) % keys.length
  else if (event.key === 'ArrowLeft')
    next = (index + keys.length - 1) % keys.length
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = keys.length - 1
  else return
  event.preventDefault()
  detailTab.value = keys[next]
  const button =
    event.currentTarget.parentElement.querySelectorAll('[role="tab"]')[next]
  await nextTick()
  button?.focus({ preventScroll: true })
  button?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

function openDetail(row) {
  detailRow.value = row
  detailTab.value = 'overview'
  showDetail.value = true
}

function closeDetail() {
  showDetail.value = false
  detailRow.value = null
}

async function editFromDetail() {
  const row = detailRow.value
  const editVersion = officialCatalog.value && detailTab.value === 'version'
  closeDetail()
  if (!row) return
  await nextTick()
  if (editVersion) {
    mode.value = 'version'
    formError.value = ''
    form.value = { uuid: row.uuid, version: row.version || '' }
    showModal.value = true
    await nextTick()
    await nextTick()
    versionEditor.value?.focus()
  } else {
    startEdit(row)
  }
}

async function editEnvironmentFromDetail() {
  await editFromDetail()
  await nextTick()
  await nextTick()
  environmentEditor.value?.querySelector('button')?.focus()
}
const mode = ref('create')
const form = ref({})
const formError = ref('')
const officialStatusTabs = computed(() => [
  { value: 'all', label: t('common.all'), count: mcps.value.length },
  {
    value: 'enabled',
    label: t('catalog.published'),
    count: mcps.value.filter((row) => row.enabled).length
  },
  {
    value: 'disabled',
    label: t('catalog.unpublished'),
    count: mcps.value.filter((row) => !row.enabled).length
  }
])

const filteredMcps = computed(() => {
  if (!officialCatalog.value) return mcps.value
  const query = searchQuery.value.trim().toLowerCase()
  return mcps.value.filter(
    (row) =>
      (!query ||
        String(row.name || '')
          .toLowerCase()
          .includes(query)) &&
      (statusFilter.value === 'all' ||
        (statusFilter.value === 'enabled' ? row.enabled : !row.enabled))
  )
})
watch([searchQuery, statusFilter], () => {
  currentPage.value = 1
})

function clearCatalogFilters() {
  searchQuery.value = ''
  statusFilter.value = 'all'
  currentPage.value = 1
  catalogSearchInput.value?.focus()
}

function clearCatalogSearch() {
  searchQuery.value = ''
  catalogSearchInput.value?.focus()
}

function formatDate(value) {
  const date = new Date(value)
  if (!value || Number.isNaN(date.getTime())) return emptyValue
  return new Intl.DateTimeFormat(locale.value, {
    year: 'numeric',
    month: 'short',
    day: 'numeric'
  }).format(date)
}

const pluginConnections = computed(() =>
  connections.value.filter((connection) => {
    const tools = pluginManifests.value[connection.plugin_key]?.tools
    return (
      connection.status === 'active' &&
      Array.isArray(tools) &&
      tools.some((tool) => tool.exposure !== 'internal')
    )
  })
)
const selectedConnection = computed(() =>
  connections.value.find(
    (connection) => connection.uuid === form.value.connection_uuid
  )
)
const pluginTools = computed(() => {
  const pluginKey = selectedConnection.value?.plugin_key
  const tools = pluginManifests.value[pluginKey]?.tools || []
  return tools.filter((tool) => tool.exposure !== 'internal')
})

const columns = computed(() => [
  ...['mcpServer', 'transport', 'endpoint', 'status'].map((column) =>
    t(`lensAdmin.columns.${column}`)
  ),
  ...(officialCatalog.value ? [t('catalog.usage')] : []),
  t('lensAdmin.columns.actions')
])

const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredMcps.value.length / pageSize.value))
)
const pagedMcps = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredMcps.value.slice(start, start + pageSize.value)
})
const {
  selected,
  isSelected,
  allPageSelected,
  somePageSelected,
  pageDisabled,
  toggleRow,
  togglePage,
  clear: clearSelection
} = useCatalogSelection(pagedMcps)
function clearCatalogPublication() {
  clearSelection()
  catalogSearchInput.value?.focus()
}
async function publicationCompleted() {
  const dialog = document.activeElement?.closest('[role="dialog"]')
  clearSelection()
  await nextTick()
  if (
    document.activeElement === document.body ||
    dialog?.contains(document.activeElement)
  ) {
    catalogHeading.value?.focus()
  }
  load()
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

const modalTitle = computed(() => {
  if (mode.value === 'version') return t('catalog.editMcpVersion')
  const action =
    mode.value === 'create'
      ? t('lensAdmin.modal.create')
      : t('lensAdmin.modal.edit')
  return `${action} ${t('lensAdmin.pages.mcp.label')}`
})

function defaultForm() {
  return {
    name: '',
    transport: 'url',
    endpoint: '',
    config_rows: [],
    environment: [],
    connection_uuid: '',
    tools: [],
    enabled: true
  }
}

function formFromRow(row) {
  return {
    uuid: row.uuid,
    name: row.name || '',
    transport: row.transport || 'url',
    endpoint: row.endpoint || '',
    config_rows: mcpConfigToRows(row.config || {}),
    environment: mcpEnvironmentForm(row.environment || []),
    connection_uuid: row.connection_uuid || '',
    tools: Array.isArray(row.tools) ? [...row.tools] : [],
    enabled: row.enabled !== false
  }
}

function buildPayload() {
  if (mode.value === 'version') return { version: form.value.version.trim() }
  if (form.value.transport === 'plugin') {
    return {
      name: form.value.name,
      transport: form.value.transport,
      endpoint: '',
      config: {},
      environment: [],
      connection_uuid: form.value.connection_uuid,
      tools: form.value.tools,
      enabled: !!form.value.enabled
    }
  }
  return {
    name: form.value.name,
    transport: form.value.transport,
    endpoint: form.value.endpoint,
    config: mcpRowsToConfig(form.value.config_rows),
    environment: buildMcpEnvironment(form.value.environment),
    connection_uuid: null,
    tools: [],
    enabled: !!form.value.enabled
  }
}

let loadRequestId = 0
async function load(retryButton = null) {
  if (retryButton && loading.value) return
  const requestId = ++loadRequestId
  loading.value = true
  if (!retryButton) catalogLoadError.value = false
  formError.value = ''
  try {
    const [mcpRows, connectionRows, installedPlugins] = await Promise.all([
      listMcpServers({
        catalog: officialCatalog.value ? 'official' : 'private'
      }),
      officialCatalog.value ? [] : listConnections(),
      officialCatalog.value ? [] : listPlugins()
    ])
    const manifests = await Promise.all(
      installedPlugins.map((plugin) => getPluginManifest(plugin.key))
    )
    if (requestId !== loadRequestId) return false
    mcps.value = normalizeList(mcpRows)
    catalogLoadError.value = false
    connections.value = connectionRows
    pluginManifests.value = Object.fromEntries(
      manifests.map((manifest) => [manifest.key, manifest])
    )
    return true
  } catch {
    if (requestId === loadRequestId) {
      catalogLoadError.value = true
      showError(t('lensAdmin.messages.loadFailed'))
    }
    return false
  } finally {
    if (requestId === loadRequestId) {
      const restoreFocus =
        retryButton &&
        !catalogLoadError.value &&
        retryButton === document.activeElement
      loading.value = false
      if (restoreFocus) {
        await nextTick()
        if (requestId === loadRequestId) {
          const nextFocus = catalogSearchInput.value || catalogHeading.value
          nextFocus?.focus()
        }
      }
    }
  }
}

function handleConnectionChange(connectionUuid) {
  form.value.connection_uuid = connectionUuid
  form.value.tools = []
}

function togglePluginTool(toolKey) {
  const tools = new Set(form.value.tools)
  if (tools.has(toolKey)) tools.delete(toolKey)
  else tools.add(toolKey)
  form.value.tools = [...tools]
}

function mcpTarget(row) {
  if (row.transport !== 'plugin') return row.endpoint || emptyValue
  const connection = connections.value.find(
    (item) => item.uuid === row.connection_uuid
  )
  return connection?.name || row.connection_uuid || emptyValue
}

function startCreate() {
  mode.value = 'create'
  formError.value = ''
  form.value = defaultForm()
  showModal.value = true
  if (props.fromAssistant) emit('opened')
}

function startEdit(row) {
  mode.value = 'edit'
  formError.value = ''
  form.value = formFromRow(row)
  showModal.value = true
}

function closeModal() {
  if (saving.value) return
  showModal.value = false
  form.value = {}
  formError.value = ''
}

async function save() {
  if (saving.value) return
  const editingVersion = mode.value === 'version'
  saving.value = true
  formError.value = ''
  try {
    let created
    if (mode.value === 'create') created = await createMcpServer(buildPayload())
    else await updateMcpServer(form.value.uuid, buildPayload())
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    saving.value = false
    closeModal()
    if (props.embedded)
      emit('saved', { createdUuids: created?.uuid ? [created.uuid] : [] })
    else await load()
    if (editingVersion) {
      await nextTick()
      catalogHeading.value?.focus()
    }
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

async function remove(row) {
  try {
    await deleteMcpServer(row.uuid)
    showSuccess(t('lensAdmin.messages.deleteSuccess'))
    await load()
  } catch (error) {
    showError(
      lensConfigurationErrorMessage(
        error,
        t,
        t('lensAdmin.messages.deleteFailed')
      )
    )
  }
}

onBeforeUnmount(() => {
  loadRequestId++
})

watch(showModal, (visible, previous) => {
  if (props.embedded && previous && !visible) emit('close')
})
watch(
  officialCatalog,
  async () => {
    mcps.value = []
    currentPage.value = 1
    closeModal()
    closeDetail()
    if (props.fromAssistant) return startCreate()
    const loaded = await load()
    if (props.embedded) {
      if (!loaded) return emit('close')
      const row = mcps.value.find((item) => item.uuid === props.initialMcpUuid)
      if (props.initialMcpUuid && !row) {
        showError(t('lensAdmin.messages.loadFailed'))
        emit('close')
      } else if (row) startEdit(row)
      else startCreate()
    }
  },
  { immediate: true }
)
</script>

<style src="./officialCatalogDrawer.css"></style>
<style scoped src="./officialCatalog.css"></style>

<style scoped>
.mcp-current-version {
  display: grid;
  gap: 10px;
}
.mcp-current-version h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--sl-text-subtle);
  font:
    600 10px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.mcp-current-version h3::after {
  height: 1px;
  flex: 1;
  background: var(--sl-border-default);
  content: '';
}
.mcp-current-version table {
  width: 100%;
  margin-block: -10px;
  border-collapse: separate;
  border-spacing: 0 10px;
  table-layout: fixed;
}
.mcp-version-column {
  width: 122px;
}
.mcp-version-date-column {
  width: 90px;
}
.mcp-current-version :is(th, td) {
  padding: 10px 0;
  text-align: start;
  vertical-align: top;
  overflow-wrap: anywhere;
}
.mcp-current-version :is(th, td):not(:last-child) {
  padding-inline-end: 12px;
}
.mcp-current-version th {
  color: var(--sl-text-muted);
  font-size: 12.5px;
  font-weight: 400;
  line-height: 1.4;
}
.mcp-current-version td {
  border-block-start: 1px solid var(--sl-border-soft);
  color: var(--sl-text-primary);
  font-size: 13.5px;
  line-height: 1.4;
}
.mcp-current-version td:first-child {
  color: var(--sl-text-muted);
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 13px;
}
.mcp-current-version td:last-child {
  color: var(--sl-text-muted);
  font-size: 13px;
}
.mcp-version-badge {
  display: inline-flex;
  height: 22px;
  align-items: center;
  padding-inline: 10px;
  border-radius: 6px;
  background: #e6f7ef;
  color: #1f9d6b;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}
:global(:root[data-theme='dark'] .mcp-version-badge) {
  background: rgb(73 211 154 / 14%);
  color: #49d39a;
}
@media (max-width: 820px) {
  .mcp-version-badge {
    height: 20px;
    padding-inline: 9px;
    font-size: 11px;
  }
  .mcp-current-version td:first-child {
    font-size: 11.5px;
  }
  .mcp-current-version td:last-child {
    font-size: 12px;
  }
}
.form-input {
  @apply w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink-900 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20;
}

.table-head {
  @apply border-b border-line px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-ink-500;
}

.table-cell {
  @apply px-4 py-3 align-top text-sm text-ink-700;
}
</style>
