<template>
  <AdminLayout>
    <div
      ref="marketplaceRoot"
      class="marketplace-page"
      :class="{ 'official-catalogs': connectorOnly }"
    >
      <header class="admin-page-heading">
        <div class="catalog-header-actions">
          <BaseButton
            variant="ghost"
            size="sm"
            :loading="loading"
            :disabled="!!saving"
            :title="t('common.refresh')"
            @click="load"
            ><RefreshCw :size="15" aria-hidden="true" /><span class="sr-only">{{
              t('common.refresh')
            }}</span></BaseButton
          >
        </div>
        <div class="admin-heading-copy">
          <h1>
            {{
              t(
                connectorOnly
                  ? 'catalog.officialConnectors'
                  : 'catalog.marketplaceTitle'
              )
            }}
            <span
              v-if="connectorOnly && !loading && !error && connectorRows.length"
              class="admin-heading-count"
              >{{ connectorRows.length }}</span
            >
          </h1>
          <p>
            {{
              t(
                connectorOnly
                  ? 'catalog.connectorHint'
                  : 'catalog.marketplaceHint'
              )
            }}
          </p>
        </div>
      </header>
      <section v-if="!connectorOnly" class="catalog-capability-bar">
        <span class="catalog-capability-icon"
          ><Sparkles :size="16" aria-hidden="true"
        /></span>
        <div class="catalog-capability-copy">
          <h2>
            {{ t('catalog.capabilityTitle') }}
          </h2>
          <p>
            {{ t('catalog.capabilityHint') }}
          </p>
        </div>
        <div class="marketplace-summary">
          <i18n-t keypath="catalog.skillCount" tag="span" scope="global">
            <template #count
              ><b>{{ enabledCount('skill') }}</b></template
            >
          </i18n-t>
          <i18n-t keypath="catalog.mcpCount" tag="span" scope="global">
            <template #count
              ><b>{{ enabledCount('mcp') }}</b></template
            >
          </i18n-t>
          <router-link
            to="/management/lens/resources/connections"
            class="hover:underline"
          >
            <i18n-t keypath="catalog.connectionCount" scope="global">
              <template #count
                ><b>{{ connectionCount }}</b></template
              >
            </i18n-t>
            ›
          </router-link>
        </div>
      </section>
      <div v-if="!connectorOnly" class="catalog-tab-row">
        <div
          class="catalog-type-tabs"
          role="tablist"
          :aria-label="t('catalog.resourceType')"
        >
          <button
            v-for="tab in tabs"
            :key="tab.key"
            type="button"
            role="tab"
            :aria-selected="kind === tab.key"
            :tabindex="kind === tab.key ? 0 : -1"
            @keydown="navigateTabs($event, tab.key)"
            @click="kind = tab.key"
          >
            {{ tab.label }}
            <span class="catalog-count">{{ tab.count }}</span>
          </button>
        </div>
        <div
          v-if="kind !== 'connector'"
          class="catalog-segments"
          role="group"
          :aria-label="t('catalog.availability')"
        >
          <button
            v-for="option in ['enabled', 'discover']"
            :key="option"
            type="button"
            :aria-pressed="view === option"
            @click="selectView(option)"
          >
            {{ t(`catalog.${option}`) }}
          </button>
        </div>
      </div>
      <div
        v-if="error && !connectorOnly"
        role="alert"
        class="marketplace-load-warning"
      >
        <WifiOff :size="16" aria-hidden="true" />
        <span>{{ error }}</span>
        <BaseButton
          size="sm"
          variant="outline"
          :loading="loading"
          @click="load"
          >{{ t('common.tryAgain') }}</BaseButton
        >
      </div>
      <div
        v-if="loading && !connectorOnly"
        class="admin-list-panel"
        role="status"
      >
        <span class="sr-only">{{ t('common.loading') }}</span>
        <div
          v-for="index in 7"
          :key="index"
          class="grid grid-cols-[30px_minmax(0,1fr)] items-center gap-3.5 border-b border-line-soft px-4 py-3.5 last:border-0 motion-safe:animate-pulse sm:grid-cols-[30px_minmax(0,1fr)_80px_60px]"
          aria-hidden="true"
        >
          <span class="size-[30px] rounded-md bg-surface-hover" />
          <span class="grid gap-1.5">
            <span class="h-3 w-3/5 rounded bg-surface-hover" />
            <span class="h-[9px] w-[35%] rounded bg-surface-hover" />
          </span>
          <span class="hidden h-3.5 rounded bg-surface-hover sm:block" />
          <span class="hidden h-3.5 rounded bg-surface-hover sm:block" />
        </div>
      </div>
      <BaseLoading v-else-if="loading" />
      <section v-else-if="connectorOnly" class="admin-list-panel">
        <div
          v-if="!error && connectorRows.length"
          class="admin-list-toolbar official-catalog-toolbar"
        >
          <div class="admin-toolbar-search platform-list-search">
            <Search :size="14" aria-hidden="true" />
            <input
              ref="connectorSearchInput"
              v-model="connectorSearch"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('catalog.connectorSearch')"
            />
            <button
              v-if="connectorSearch"
              type="button"
              class="platform-list-search-clear"
              :aria-label="t('lensAdmin.datasourceSearch.clear')"
              @click="clearConnectorSearch"
            >
              <X :size="14" aria-hidden="true" />
            </button>
          </div>
          <button
            v-if="connectorSearch"
            type="button"
            class="official-catalog-clear"
            @click="clearConnectorSearch"
          >
            {{ t('catalog.clearAll') }}
          </button>
        </div>
        <ListResultState v-if="error" error @retry="load" />
        <div v-else-if="!connectorRows.length" class="official-catalog-empty">
          <span class="official-catalog-empty-icon"
            ><Plug :size="20" aria-hidden="true"
          /></span>
          <h2>{{ t('catalog.noOfficialConnector') }}</h2>
          <p>{{ t('catalog.noInstalledConnectorsHint') }}</p>
        </div>
        <ListResultState
          v-else-if="!filteredConnectors.length"
          :query="connectorSearch"
          @clear="clearConnectorSearch"
        />
        <template v-else>
          <div
            v-if="connectorManifestError"
            role="status"
            class="connector-manifest-error"
          >
            <span>{{ t('catalog.connectorFieldsLoadFailed') }}</span>
            <button type="button" @click="load">
              {{ t('common.tryAgain') }}
            </button>
          </div>
          <div
            v-if="connectorUsageError"
            role="status"
            class="connector-manifest-error"
          >
            <span>{{ t('catalog.connectorUsageLoadFailed') }}</span>
            <button type="button" @click="load">
              {{ t('common.tryAgain') }}
            </button>
          </div>
          <div
            class="official-catalog-table-wrap"
            role="region"
            :aria-label="t('catalog.connectors')"
            tabindex="0"
          >
            <table class="official-catalog-table connector-table">
              <thead>
                <tr>
                  <th scope="col">{{ t('catalog.connectors') }}</th>
                  <th scope="col">{{ t('lensAdmin.skills.version') }}</th>
                  <th scope="col">{{ t('catalog.connectionFields') }}</th>
                  <th scope="col" :title="t('catalog.configuredTenantsHint')">
                    {{ t('catalog.configuredTenants') }}
                  </th>
                  <th scope="col" :title="t('catalog.connectorAssistantsHint')">
                    {{ t('catalog.assistantCount') }}
                  </th>
                  <th scope="col">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in pagedConnectors"
                  :key="row.key"
                  @click="openDetail(row)"
                >
                  <td>
                    <div class="official-catalog-identity">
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
                        <div class="official-catalog-subtitle">
                          {{ row.key }}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td :data-label="t('lensAdmin.skills.version')">
                    {{ row.version || '—' }}
                  </td>
                  <td :data-label="t('catalog.connectionFields')">
                    <CatalogEnvironment
                      v-if="connectorManifests[row.key]"
                      :declarations="connectorFields(row.key)"
                    />
                    <span v-else>—</span>
                  </td>
                  <td
                    :data-label="t('catalog.configuredTenants')"
                    :title="t('catalog.configuredTenantsHint')"
                  >
                    {{
                      connectorUsageError
                        ? '—'
                        : (connectorUsage[row.key]?.tenant_count ?? 0)
                    }}
                  </td>
                  <td
                    :data-label="t('catalog.assistantCount')"
                    :title="t('catalog.connectorAssistantsHint')"
                  >
                    {{
                      connectorUsageError
                        ? '—'
                        : (connectorUsage[row.key]?.assistant_count ?? 0)
                    }}
                  </td>
                  <td class="official-catalog-actions" @click.stop>
                    <button
                      type="button"
                      class="connector-detail"
                      @click="openDetail(row, 'tools')"
                    >
                      {{ t('catalog.viewTools') }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <PaginationBar
            v-if="filteredConnectors.length"
            prototype
            v-model:page-size="connectorPageSize"
            :current-page="connectorPage"
            :total="filteredConnectors.length"
            @page-size-change="connectorPage = 1"
            @prev="connectorPage--"
            @next="connectorPage++"
          />
        </template>
      </section>
      <div v-else class="space-y-6" :aria-busy="loading">
        <section
          v-for="section in sections"
          :key="section.key"
          class="catalog-section"
          :aria-labelledby="`catalog-section-${section.key}`"
        >
          <header class="catalog-section-heading">
            <h2 :id="`catalog-section-${section.key}`">
              {{ section.label }}
              <span class="catalog-count">{{ section.count }}</span>
            </h2>
            <p
              v-if="section.key === 'connector'"
              class="marketplace-connector-hint"
            >
              {{ t('catalog.connectionsManagedSeparately') }}
            </p>
            <div
              v-if="
                section.key !== 'connector' ||
                (kind === 'all' && section.hasMore)
              "
              class="ml-auto flex flex-wrap gap-2"
            >
              <router-link
                v-if="
                  !connectorOnly &&
                  section.key !== 'connector' &&
                  view === 'enabled' &&
                  rows.some(
                    (row) =>
                      row.kind === section.key &&
                      !row.is_official &&
                      !row.tenant_enabled
                  )
                "
                :to="`/management/lens/resources/${section.key === 'skill' ? 'skills' : 'mcp'}`"
                class="self-center text-xs text-brand-700 hover:underline"
                >{{
                  t(
                    section.key === 'skill'
                      ? 'catalog.privateSkills'
                      : 'catalog.privateMcp'
                  )
                }}</router-link
              >
              <button
                v-if="kind === 'all' && section.hasMore"
                type="button"
                class="min-h-9 text-sm text-brand-700 hover:underline"
                @click="kind = section.key"
              >
                {{ t('catalog.viewAll') }}
              </button>
              <BaseButton
                v-if="
                  !connectorOnly &&
                  view === 'enabled' &&
                  section.key !== 'connector'
                "
                size="sm"
                variant="outline"
                :disabled="readonly || loading || !!saving"
                @click="openEditor(section.key)"
              >
                <Upload
                  v-if="section.key === 'skill'"
                  :size="14"
                  aria-hidden="true"
                />
                <Plus v-else :size="14" aria-hidden="true" />
                {{
                  t(
                    section.key === 'skill'
                      ? 'catalog.uploadSkill'
                      : 'catalog.addServer'
                  )
                }}
              </BaseButton>
              >
            </div>
          </header>
          <ul v-if="section.rows.length" class="catalog-grid">
            <li
              v-for="row in section.rows"
              :key="row.kind + row.uuid"
              class="min-w-0"
            >
              <article
                v-if="row.kind === 'connector'"
                class="catalog-row marketplace-connector-row"
              >
                <button
                  type="button"
                  class="catalog-row-open"
                  :aria-label="`${t('common.viewDetails')}: ${row.name}`"
                  @click="openDetail(row)"
                />
                <CatalogTile :name="row.name" />
                <div class="catalog-row-copy">
                  <h3>{{ row.name }}</h3>
                  <p>{{ row.description }}</p>
                </div>
                <span
                  v-if="connectionsByPlugin[row.key]"
                  class="marketplace-connector-count"
                >
                  {{
                    t('catalog.connectionCount', {
                      count: connectionsByPlugin[row.key]
                    })
                  }}
                </span>
                <button
                  type="button"
                  class="catalog-row-action"
                  :data-connector-key="row.uuid"
                  :disabled="readonly || loading || !!saving"
                  :aria-label="`${t('catalog.configureConnection')}: ${row.name}`"
                  :title="t('catalog.configureConnection')"
                  @click="openEditor('connector', row)"
                >
                  <Plus :size="16" aria-hidden="true" />
                </button>
              </article>
              <CatalogCard
                v-else
                :row="row"
                :compact="view === 'enabled'"
                :loading="saving === row.kind + row.uuid"
                :disabled="readonly || loading || !!saving"
                @detail="openDetail"
                @toggle="toggle"
                @manage="openEditor($event.kind, $event)"
              />
            </li>
          </ul>
          <div v-else class="catalog-empty catalog-empty-sm" role="status">
            <span
              class="catalog-empty-icon"
              :class="{
                'catalog-empty-icon-error': failedKinds.has(section.key)
              }"
            >
              <WifiOff
                v-if="failedKinds.has(section.key)"
                :size="22"
                aria-hidden="true"
              />
              <Plug
                v-else-if="section.key === 'mcp'"
                :size="22"
                aria-hidden="true"
              />
              <Link2
                v-else-if="section.key === 'connector'"
                :size="22"
                aria-hidden="true"
              />
              <Sparkles v-else :size="22" aria-hidden="true" />
            </span>
            <h3>
              {{
                t(
                  failedKinds.has(section.key)
                    ? 'catalog.sectionUnavailableTitle'
                    : view === 'enabled' && section.key !== 'connector'
                      ? section.key === 'skill'
                        ? 'catalog.noEnabledSkillTitle'
                        : 'catalog.noEnabledMcpTitle'
                      : 'catalog.noPublishedTitle'
                )
              }}
            </h3>
            <p>
              {{
                t(
                  failedKinds.has(section.key)
                    ? 'catalog.sectionUnavailable'
                    : view === 'enabled' && section.key !== 'connector'
                      ? 'catalog.noEnabled'
                      : 'catalog.noPublished'
                )
              }}
            </p>
          </div>
        </section>
      </div>
    </div>
    <BaseDrawer
      :show="!!detail"
      :title="detail?.name || ''"
      :subtitle="
        connectorOnly && detail?.kind === 'connector' && detail?.version
          ? `v${detail.version}`
          : ''
      "
      :panel-class="connectorOnly ? 'connector-detail-drawer' : ''"
      @close="closeDetail"
    >
      <template
        v-if="
          connectorOnly &&
          detail?.kind === 'connector' &&
          !detailLoading &&
          !detailError
        "
        #tabs
      >
        <div class="connector-detail-tabs" role="tablist">
          <button
            v-for="tab in connectorDetailTabs"
            :id="`connector-detail-tab-${tab.key}`"
            :key="tab.key"
            type="button"
            role="tab"
            :aria-selected="connectorDetailTab === tab.key"
            :aria-controls="`connector-detail-panel-${tab.key}`"
            :tabindex="connectorDetailTab === tab.key ? 0 : -1"
            @click="connectorDetailTab = tab.key"
            @keydown="navigateConnectorDetailTabs($event)"
          >
            {{ tab.label }}
            <span v-if="tab.count !== null">{{ tab.count }}</span>
          </button>
        </div>
      </template>
      <div v-if="detail" class="space-y-5">
        <BaseLoading v-if="detailLoading" />
        <div
          v-else-if="detailError"
          role="alert"
          class="marketplace-load-warning"
        >
          <WifiOff :size="16" aria-hidden="true" />
          <span>{{ detailError }}</span>
          <BaseButton
            size="sm"
            variant="outline"
            @click="openDetail(detail, connectorDetailTab)"
            >{{ t('common.tryAgain') }}</BaseButton
          >
        </div>
        <p
          v-if="detail.kind !== 'connector' && !detailLoading && !detailError"
          class="text-sm text-ink-500"
        >
          {{ t('catalog.bindingHint') }}
        </p>
        <MarkdownRenderer
          v-if="detail.kind === 'skill' && !detailLoading && !detailError"
          :content="
            detail.definition?.skill_md ||
            detail.definition?.content ||
            detail.description ||
            ''
          "
        />
        <div
          v-else-if="
            connectorOnly &&
            detail.kind === 'connector' &&
            !detailLoading &&
            !detailError
          "
          class="connector-detail-content"
        >
          <div
            v-show="connectorDetailTab === 'overview'"
            id="connector-detail-panel-overview"
            role="tabpanel"
            aria-labelledby="connector-detail-tab-overview"
          >
            <dl class="connector-detail-summary">
              <div>
                <dt>{{ t('catalog.connectorType') }}</dt>
                <dd>{{ t('catalog.connectors') }}</dd>
              </div>
              <div>
                <dt>{{ t('catalog.connectorKey') }}</dt>
                <dd>{{ detail.key || detail.uuid || '—' }}</dd>
              </div>
              <div>
                <dt>{{ t('lensAdmin.skills.version') }}</dt>
                <dd>{{ detail.version || '—' }}</dd>
              </div>
            </dl>
            <p class="connector-detail-description">{{ detail.description }}</p>
          </div>
          <div
            v-show="connectorDetailTab === 'fields'"
            id="connector-detail-panel-fields"
            role="tabpanel"
            aria-labelledby="connector-detail-tab-fields"
          >
            <div class="connector-detail-notice">
              <LockKeyhole :size="16" aria-hidden="true" />
              <span>{{ t('catalog.connectionFieldsHint') }}</span>
            </div>
            <ul
              v-if="
                Object.keys(detail.connection_schema?.properties || {}).length
              "
              class="connector-detail-fields"
            >
              <li
                v-for="(field, key) in detail.connection_schema.properties"
                :key="key"
              >
                <code>{{ field.title || key }}</code>
                <span>{{ field.description || '—' }}</span>
              </li>
            </ul>
            <p v-else class="connector-detail-empty">
              {{ t('catalog.noConnectionFields') }}
            </p>
          </div>
          <div
            v-show="connectorDetailTab === 'tools'"
            id="connector-detail-panel-tools"
            role="tabpanel"
            aria-labelledby="connector-detail-tab-tools"
          >
            <ul v-if="detail.tools?.length" class="connector-detail-tools">
              <li
                v-for="tool in detail.tools"
                :key="typeof tool === 'string' ? tool : tool.key"
              >
                <code>{{ typeof tool === 'string' ? tool : tool.key }}</code>
                <span v-if="tool.description">{{ tool.description }}</span>
              </li>
            </ul>
            <p v-else class="connector-detail-empty">
              {{ t('catalog.noTools') }}
            </p>
          </div>
        </div>
        <div
          v-else-if="!detailLoading && !detailError"
          class="space-y-3 text-sm text-ink-700"
        >
          <p class="break-words">{{ detail.description }}</p>
          <p>{{ detail.transport }}</p>
          <ul v-if="detail.tools?.length" class="divide-y divide-line">
            <li
              v-for="tool in detail.tools"
              :key="typeof tool === 'string' ? tool : tool.key"
              class="py-3"
            >
              <p class="break-all font-semibold">
                {{ typeof tool === 'string' ? tool : tool.key }}
              </p>
              <p v-if="tool.description" class="mt-1 break-words text-ink-500">
                {{ tool.description }}
              </p>
            </li>
          </ul>
          <p class="break-all">{{ detail.endpoint }}</p>
        </div>
        <div
          v-if="!detailLoading && !detailError && environment(detail).length"
        >
          <h2 class="mb-2 font-semibold text-ink-900">
            {{ t('catalog.environment') }}
          </h2>
          <ul class="space-y-2 text-sm text-ink-600">
            <li
              v-for="item in environment(detail)"
              :key="item.name"
              class="break-words"
            >
              <code>{{ item.name }}</code> {{ item.description }}
            </li>
          </ul>
        </div>
      </div>
      <template #footer>
        <BaseButton
          v-if="connectorOnly"
          variant="outline"
          size="sm"
          @click="closeDetail"
        >
          {{ t('common.close') }}
        </BaseButton>
        <BaseButton
          v-if="detail && !connectorOnly && !detailLoading && !detailError"
          :disabled="readonly || loading || !!saving"
          :loading="saving === detail.kind + detail.uuid"
          @click="
            detail.kind === 'connector'
              ? openEditor('connector', detail)
              : detail.is_official
                ? toggle(detail)
                : openEditor(detail.kind, detail)
          "
          >{{
            t(
              detail.kind === 'connector'
                ? 'catalog.configureConnection'
                : !detail.is_official
                  ? 'common.edit'
                  : detail.tenant_enabled
                    ? 'catalog.disable'
                    : 'catalog.enable'
            )
          }}</BaseButton
        >
      </template>
    </BaseDrawer>
    <component
      :is="editors[editor]"
      v-if="editor"
      :key="editor"
      embedded
      v-bind="editorProps"
      @saved="editorSaved"
      @close="editorClosed"
    />
  </AdminLayout>
</template>

<script setup>
import {
  Link2,
  LockKeyhole,
  Plug,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Upload,
  WifiOff,
  X
} from '@lucide/vue'
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  ref,
  watch
} from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  getConnectorUsage,
  getSkill,
  getPluginManifest,
  listConnections,
  listMcpServers,
  listPlugins,
  listSkills,
  setCatalogEnablement
} from '@/api/lens'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import { extractErrorMessage } from '@/utils/api'
import { localizePluginManifest } from '@/utils/pluginI18n'
import CatalogCard from './components/CatalogCard.vue'
import CatalogEnvironment from './components/CatalogEnvironment.vue'
import CatalogTile from './components/CatalogTile.vue'
import ListResultState from './components/ListResultState.vue'

const { t, te, locale } = useI18n()
const route = useRoute()
const marketplaceRoot = ref(null)
const userStore = useUserStore()
const { showError } = useToast()
const connectorOnly = computed(() => !!route.meta.connectorOnly)
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const kind = ref('all')
const view = ref('discover')
const rows = ref([])
const connectorSearch = ref('')
const connectorSearchInput = ref(null)
function clearConnectorSearch() {
  connectorSearch.value = ''
  connectorSearchInput.value?.focus()
}
const connectorManifests = ref({})
const connectorManifestError = ref(false)
const connectorUsage = ref({})
const connectorUsageError = ref(false)
function connectorFields(key) {
  const manifest = localizePluginManifest(connectorManifests.value[key], t, te)
  return Object.entries(manifest?.connection_schema?.properties || {}).map(
    ([fieldKey, field]) => ({ name: field.title || fieldKey })
  )
}
const connectorPage = ref(1)
const connectorPageSize = ref(20)
const connectorRows = computed(() =>
  rows.value.filter((row) => row.kind === 'connector')
)
const filteredConnectors = computed(() => {
  const query = connectorSearch.value.trim().toLowerCase()
  return connectorRows.value.filter((row) =>
    [row.name, row.key, row.description].some((value) =>
      String(value || '')
        .toLowerCase()
        .includes(query)
    )
  )
})
const pagedConnectors = computed(() => {
  const start = (connectorPage.value - 1) * connectorPageSize.value
  return filteredConnectors.value.slice(start, start + connectorPageSize.value)
})
watch(connectorSearch, () => {
  connectorPage.value = 1
})
watch([filteredConnectors, connectorPageSize], () => {
  const lastPage = Math.max(
    1,
    Math.ceil(filteredConnectors.value.length / connectorPageSize.value)
  )
  connectorPage.value = Math.min(connectorPage.value, lastPage)
})
const connectionCount = ref('—')
const connectionsByPlugin = ref(Object.create(null))
const failedKinds = ref(new Set())
const detail = ref(null)
const detailLoading = ref(false)
const detailError = ref('')
const connectorDetailTab = ref('overview')
const connectorDetailTabs = computed(() => [
  { key: 'overview', label: t('catalog.connectorOverview'), count: null },
  {
    key: 'fields',
    label: t('catalog.connectionFields'),
    count: Object.keys(detail.value?.connection_schema?.properties || {}).length
  },
  {
    key: 'tools',
    label: t('catalog.tools'),
    count: detail.value?.tools?.length || 0
  }
])
const loading = ref(false)
const saving = ref('')
const error = ref('')
const editor = ref('')
const editorProps = ref({})
const editors = {
  skill: defineAsyncComponent(() => import('./Skills.vue')),
  mcp: defineAsyncComponent(() => import('./Mcp.vue')),
  connector: defineAsyncComponent(() => import('./Connections.vue'))
}
const typeLabels = computed(() => ({
  skill: t('catalog.skills'),
  mcp: 'MCP Servers',
  connector: t('catalog.connectors')
}))
const visibleRows = computed(() =>
  rows.value.filter(
    (row) =>
      row.kind === 'connector' ||
      (view.value === 'enabled' ? row.tenant_enabled : row.is_official)
  )
)
const tabs = computed(() =>
  ['all', 'skill', 'mcp', 'connector'].map((key) => ({
    key,
    label: key === 'all' ? t('catalog.all') : typeLabels.value[key],
    count: (key === 'all' ? failedKinds.value.size : failedKinds.value.has(key))
      ? '—'
      : visibleRows.value.filter((row) => key === 'all' || row.kind === key)
          .length
  }))
)
const sections = computed(() =>
  (kind.value === 'all' ? ['skill', 'mcp', 'connector'] : [kind.value]).map(
    (key) => {
      const items = visibleRows.value.filter((row) => row.kind === key)
      return {
        key,
        label: typeLabels.value[key],
        count: failedKinds.value.has(key) ? '—' : items.length,
        hasMore: items.length > 6,
        rows: kind.value === 'all' ? items.slice(0, 6) : items
      }
    }
  )
)
const enabledCount = (key) =>
  failedKinds.value.has(key)
    ? '—'
    : rows.value.filter((row) => row.kind === key && row.tenant_enabled).length
const environment = (row) =>
  (row.kind === 'skill' ? row.definition?.environment : row.environment) || []

function navigateTabs(event, key) {
  const keys = tabs.value.map((tab) => tab.key)
  const index = keys.indexOf(key)
  let next
  if (event.key === 'ArrowRight') next = (index + 1) % keys.length
  else if (event.key === 'ArrowLeft')
    next = (index + keys.length - 1) % keys.length
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = keys.length - 1
  else return
  event.preventDefault()
  kind.value = keys[next]
  event.currentTarget.parentElement
    .querySelectorAll('[role="tab"]')
    [next]?.focus()
}

function navigateConnectorDetailTabs(event) {
  const keys = connectorDetailTabs.value.map((tab) => tab.key)
  const index = keys.indexOf(connectorDetailTab.value)
  let next
  if (event.key === 'ArrowRight') next = (index + 1) % keys.length
  else if (event.key === 'ArrowLeft')
    next = (index + keys.length - 1) % keys.length
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = keys.length - 1
  else return
  event.preventDefault()
  connectorDetailTab.value = keys[next]
  event.currentTarget.parentElement
    .querySelectorAll('[role="tab"]')
    [next]?.focus()
}

let loadRequestId = 0
let detailRequestId = 0
let initialized = false
function selectView(option) {
  initialized = true
  view.value = option
}
async function load() {
  if (saving.value) return
  const requestId = ++loadRequestId
  loading.value = true
  if (connectorOnly.value) {
    connectorManifests.value = {}
    connectorManifestError.value = false
    connectorUsage.value = {}
    connectorUsageError.value = false
  }
  const resources = connectorOnly.value
    ? []
    : [
        {
          kind: 'skill',
          catalog: 'official',
          fetch: () => listSkills({ compact: true, catalog: 'official' })
        },
        {
          kind: 'skill',
          catalog: 'private',
          fetch: () => listSkills({ compact: true, catalog: 'private' })
        },
        {
          kind: 'mcp',
          catalog: 'official',
          fetch: () => listMcpServers({ catalog: 'official' })
        },
        {
          kind: 'mcp',
          catalog: 'private',
          fetch: () => listMcpServers({ catalog: 'private' })
        }
      ]
  resources.push({ kind: 'connector', catalog: 'official', fetch: listPlugins })
  if (connectorOnly.value)
    resources.push({ kind: 'connector-usage', fetch: getConnectorUsage })
  if (!connectorOnly.value)
    resources.push({ kind: 'connection', fetch: listConnections })
  const results = await Promise.allSettled(
    resources.map((item) => item.fetch())
  )
  if (requestId !== loadRequestId) return
  const failures = []
  failedKinds.value = new Set()
  results.forEach((result, index) => {
    const resource = resources[index]
    if (resource.kind === 'connector-usage') {
      connectorUsageError.value = result.status === 'rejected'
      if (result.status === 'fulfilled') connectorUsage.value = result.value
      return
    }
    if (result.status === 'rejected') {
      failures.push(result.reason)
      if (resource.kind === 'connection') {
        connectionCount.value = '—'
        connectionsByPlugin.value = Object.create(null)
      } else {
        failedKinds.value.add(resource.kind)
        rows.value = rows.value.filter(
          (row) =>
            row.kind !== resource.kind || row.catalog !== resource.catalog
        )
        if (
          detail.value?.kind === resource.kind &&
          detail.value?.catalog === resource.catalog
        )
          closeDetail()
      }
      return
    }
    if (resource.kind === 'connection') {
      connectionCount.value = result.value.length
      const counts = Object.create(null)
      for (const row of result.value) {
        counts[row.plugin_key] = (counts[row.plugin_key] ?? 0) + 1
      }
      connectionsByPlugin.value = counts
      return
    }
    const incoming = result.value
      .filter(
        (row) => resource.kind !== 'connector' || row.key !== 'file_upload'
      )
      .map((row) => ({
        ...row,
        kind: resource.kind,
        catalog: resource.catalog,
        uuid: row.uuid || row.key,
        name:
          resource.kind === 'connector'
            ? localizePluginManifest(row, t, te).display_name
            : row.name,
        description:
          resource.kind === 'skill'
            ? (locale.value.startsWith('zh') &&
                row.definition?.description_zh) ||
              row.definition?.description ||
              ''
            : resource.kind === 'connector'
              ? localizePluginManifest(row, t, te).description
              : row.description || ''
      }))
    rows.value = rows.value
      .filter(
        (row) => row.kind !== resource.kind || row.catalog !== resource.catalog
      )
      .concat(incoming)
  })
  if (
    !connectorOnly.value &&
    !initialized &&
    connectionCount.value !== '—' &&
    !failedKinds.value.has('skill') &&
    !failedKinds.value.has('mcp')
  ) {
    view.value =
      connectionCount.value > 0 ||
      rows.value.some((row) => row.kind !== 'connector' && row.tenant_enabled)
        ? 'enabled'
        : 'discover'
    initialized = true
  }
  error.value = failures.length ? t('catalog.partialLoadFailed') : ''
  loading.value = false
  if (connectorOnly.value && !error.value) {
    const manifests = await Promise.allSettled(
      connectorRows.value.map((row) => getPluginManifest(row.key))
    )
    if (requestId !== loadRequestId) return
    connectorManifests.value = Object.fromEntries(
      manifests.flatMap((result) =>
        result.status === 'fulfilled' ? [[result.value.key, result.value]] : []
      )
    )
    connectorManifestError.value = manifests.some(
      (result) => result.status === 'rejected'
    )
  }
}
async function toggle(row) {
  if (
    readonly.value ||
    connectorOnly.value ||
    loading.value ||
    saving.value ||
    !row.is_official ||
    row.kind === 'connector'
  )
    return
  saving.value = row.kind + row.uuid
  try {
    const result = await setCatalogEnablement(
      row.kind,
      row.uuid,
      !row.tenant_enabled
    )
    row.tenant_enabled = result.tenant_enabled
    const listed = rows.value.find(
      (item) => item.kind === row.kind && item.uuid === row.uuid
    )
    if (listed) listed.tenant_enabled = result.tenant_enabled
    if (detail.value?.kind === row.kind && detail.value?.uuid === row.uuid)
      detail.value.tenant_enabled = result.tenant_enabled
  } catch (err) {
    showError(extractErrorMessage(err, t('lensAdmin.messages.saveFailed')))
  } finally {
    saving.value = ''
  }
}
function closeDetail() {
  detailRequestId++
  detail.value = null
  detailLoading.value = false
  detailError.value = ''
  connectorDetailTab.value = 'overview'
}
async function openDetail(row, initialTab = 'overview') {
  connectorDetailTab.value = initialTab
  const requestId = ++detailRequestId
  detail.value = row
  detailLoading.value = row.kind !== 'mcp'
  detailError.value = ''
  try {
    const data =
      row.kind === 'connector'
        ? await getPluginManifest(row.uuid)
        : row.kind === 'skill'
          ? await getSkill(row.uuid)
          : row
    if (requestId === detailRequestId)
      detail.value = {
        ...row,
        ...(row.kind === 'connector'
          ? localizePluginManifest(data, t, te)
          : data),
        kind: row.kind
      }
  } catch (err) {
    if (requestId === detailRequestId)
      detailError.value = extractErrorMessage(
        err,
        t('lensAdmin.messages.loadFailed')
      )
  } finally {
    if (requestId === detailRequestId) detailLoading.value = false
  }
}
function openEditor(key, row) {
  if (readonly.value || connectorOnly.value || loading.value || saving.value)
    return
  closeDetail()
  editorProps.value =
    key === 'connector'
      ? { initialPluginKey: row.uuid, marketplaceLayout: true }
      : key === 'skill'
        ? {
            initialSkillUuid: row?.uuid || '',
            initialCreateMethod: row ? 'manual' : 'upload'
          }
        : { initialMcpUuid: row?.uuid || '' }
  editor.value = key
}
function focusConnector(pluginKey) {
  const page = marketplaceRoot.value
  if (
    !pluginKey ||
    !page ||
    connectorOnly.value ||
    editor.value ||
    detail.value
  )
    return
  const connector = [...page.querySelectorAll('[data-connector-key]')].find(
    (button) => button.dataset.connectorKey === pluginKey
  )
  const trigger =
    connector || page.querySelector('.catalog-header-actions button')
  trigger?.focus()
}
function editorClosed(result) {
  return closeEditor(editor.value === 'connector' && !!result?.saved)
}
function editorSaved() {
  return closeEditor(true)
}
async function closeEditor(refresh) {
  const pluginKey =
    editor.value === 'connector' ? editorProps.value.initialPluginKey : ''
  editor.value = ''
  if (refresh) await load()
  if (pluginKey) {
    await nextTick()
    // Wait for the drawer's own focus restoration before selecting the row action.
    await nextTick()
    focusConnector(pluginKey)
  }
}
watch(
  connectorOnly,
  () => {
    kind.value =
      connectorOnly.value || route.query?.kind === 'connector'
        ? 'connector'
        : 'all'
    view.value = 'discover'
    initialized = false
    rows.value = []
    connectionCount.value = '—'
    connectionsByPlugin.value = Object.create(null)
    failedKinds.value = new Set()
    closeDetail()
    editor.value = ''
    load()
  },
  { immediate: true }
)
watch(
  () => route.query?.kind,
  (queryKind) => {
    if (!connectorOnly.value)
      kind.value = queryKind === 'connector' ? 'connector' : 'all'
  }
)
onBeforeUnmount(() => {
  loadRequestId++
  detailRequestId++
})
</script>

<style scoped src="./officialCatalog.css"></style>

<style scoped>
.marketplace-page:has(> .catalog-capability-bar) {
  gap: 12px;
}
.marketplace-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 14px;
  margin-left: auto;
  color: var(--sl-text-muted);
  font-size: 12.5px;
}
.marketplace-summary b {
  color: var(--sl-text-primary);
  font-size: 15px;
}
.catalog-section-heading:has(.marketplace-connector-hint) {
  justify-content: flex-start;
}
.marketplace-connector-hint {
  color: var(--sl-text-muted);
  font-size: 12.5px;
}
.marketplace-connector-count {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 5px;
  color: var(--sl-text-muted);
  font-size: 12px;
}
.marketplace-connector-count::before {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sl-brand-strong);
  content: '';
}
.marketplace-load-warning {
  --marketplace-warning-rgb: 194 122 10;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid rgb(var(--marketplace-warning-rgb) / 0.22);
  border-radius: 8px;
  background: #fff4de;
  color: rgb(var(--marketplace-warning-rgb));
  font-size: 12.5px;
  line-height: 1.55;
}
:global(:root[data-theme='dark']) .marketplace-load-warning {
  --marketplace-warning-rgb: 239 176 76;
  background: rgb(var(--marketplace-warning-rgb) / 0.14);
}
.marketplace-load-warning span {
  min-width: 0;
  flex: 1 1 14rem;
}
@media (min-width: 1024px) {
  .catalog-capability-bar {
    margin-top: -7px;
  }
  .catalog-tab-row {
    margin-top: 5px;
  }
}
@media (max-width: 820px) {
  .marketplace-page > .catalog-tab-row {
    flex-wrap: nowrap;
    gap: 8px;
    margin-top: 0;
  }
  .marketplace-page .catalog-type-tabs {
    flex-basis: 0;
  }
  .marketplace-page .catalog-segments {
    margin-bottom: 0;
  }
  .marketplace-page .catalog-segments button {
    padding-inline: 8px;
  }
  .marketplace-summary {
    align-items: center;
    margin-left: 40px;
    margin-block: -5px;
  }
}
@media (max-width: 820px), (pointer: coarse) {
  .marketplace-summary a {
    display: inline-flex;
    min-height: 44px;
    align-items: center;
    gap: 4px;
  }
  .marketplace-page :is(.catalog-type-tabs button, .catalog-segments button) {
    min-height: 44px;
  }
}
@media (min-width: 600px) and (max-width: 820px) {
  .catalog-capability-copy {
    flex-basis: auto;
  }
  .marketplace-summary {
    margin-left: auto;
  }
}
@media (max-width: 1100px) {
  .marketplace-connector-row {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
  }
  .marketplace-connector-count {
    grid-column: 2;
    grid-row: 2;
  }
  .marketplace-connector-row .catalog-row-action {
    grid-column: 3;
    grid-row: 1;
  }
}
.connector-table {
  min-width: 664px;
}
.connector-table th:nth-child(2) {
  width: clamp(84px, 11.63cqw, 126px);
}
.connector-table th:nth-child(3) {
  width: clamp(144px, 26.76cqw, 290px);
}
.connector-table th:nth-child(4) {
  width: clamp(84px, 11.63cqw, 126px);
}
.connector-table th:nth-child(5) {
  width: clamp(84px, 9.78cqw, 106px);
}
.connector-table th:nth-child(6) {
  width: clamp(124px, 17cqw, 184px);
}
@media (min-width: 821px) {
  @container (max-width: 720px) {
    .connector-table th:nth-child(2) {
      width: 72px;
    }
    .connector-table tbody td:first-child {
      padding-inline-end: 8px;
    }
  }
}
@media (max-width: 820px) {
  .connector-table {
    min-width: 0;
  }
}
.connector-table tbody tr {
  cursor: pointer;
}
.connector-manifest-error {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 16px;
  color: var(--sl-text-secondary);
  font-size: 12px;
}
.connector-manifest-error button {
  color: var(--sl-brand-strong);
}
.connector-detail {
  color: var(--sl-brand-strong);
  overflow-wrap: anywhere;
}
.connector-detail-content {
  color: var(--sl-text-secondary);
  font-size: 13px;
}
.connector-detail-tabs {
  display: flex;
  overflow-x: auto;
  gap: 18px;
  padding: 0 18px;
  border-bottom: 1px solid var(--sl-border-default);
}
.connector-detail-tabs button {
  position: relative;
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 5px;
  height: 37px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 12.5px;
  font-weight: 600;
}
.connector-detail-tabs button[aria-selected='true'] {
  color: var(--sl-brand-strong);
}
.connector-detail-tabs button[aria-selected='true']::after {
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  background: var(--sl-brand-strong);
  content: '';
}
.connector-detail-tabs span {
  padding: 0 4px;
  border-radius: 999px;
  background: var(--sl-bg-selected);
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 500;
}
.connector-detail-notice {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 16px;
  padding: 10px 14px;
  border: 1px solid rgb(59 120 216 / 22%);
  border-radius: 8px;
  background: #e8f0fd;
  color: #3b78d8;
  font-size: 12.5px;
  line-height: 1.55;
}
.connector-detail-notice svg {
  flex: none;
  margin-top: 2px;
}
:global(:root[data-theme='dark'] .connector-detail-notice) {
  border-color: rgb(127 176 245 / 22%);
  background: rgb(127 176 245 / 14%);
  color: #7fb0f5;
}
.connector-detail-empty {
  padding: 32px 0;
  color: var(--sl-text-muted);
  text-align: center;
}
.connector-detail-summary {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  gap: 9px 12px;
  margin: 14px 0 0;
}
.connector-detail-summary > div {
  display: contents;
}
.connector-detail-summary dt {
  align-self: center;
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 18px;
}
.connector-detail-summary dd {
  margin: 0;
  color: var(--sl-text-primary);
  font-weight: 400;
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 12.5px;
  line-height: 18.75px;
}
.connector-detail-description {
  margin: 20px 0 0;
  line-height: 1.7;
}
.connector-detail-content section {
  margin-top: 24px;
}
.connector-detail-content h3 {
  margin: 0 0 10px;
  color: var(--sl-text-primary);
  font-size: 13px;
  font-weight: 600;
}
.connector-detail-fields,
.connector-detail-tools {
  margin: 0;
  padding: 0;
  list-style: none;
}
.connector-detail-tools li {
  padding: 9px 0;
  border-top: 1px solid var(--sl-border-default);
}
.connector-detail-fields {
  display: grid;
  gap: 16px;
}
.connector-detail-fields li {
  padding: 13px 0;
  border-bottom: 1px solid var(--sl-border-soft);
}
.connector-detail-fields code,
.connector-detail-tools code {
  display: block;
  color: var(--sl-text-primary);
  font-weight: 600;
  overflow-wrap: anywhere;
}
.connector-detail-fields span,
.connector-detail-tools span {
  display: block;
  margin-top: 3px;
  color: var(--sl-text-muted);
  line-height: 1.6;
}
.connector-detail-fields code {
  line-height: 1.4;
}
.connector-detail-fields span {
  margin-top: 0;
  font-size: 11.6667px;
  line-height: 19.6px;
}
:global(:root:has(.layout-admin) [data-drawer-panel].connector-detail-drawer) {
  width: 100%;
  max-width: 860px;
  border-radius: 0;
}
:global(.connector-detail-drawer [data-drawer-header]) {
  min-height: 68px;
  padding: 14px 18px;
}
:global(.connector-detail-drawer [data-drawer-header] h2) {
  font-weight: 700;
  line-height: 20.8px;
}
:global(.connector-detail-drawer [data-drawer-header] p) {
  margin-top: 4px;
  color: var(--sl-text-subtle);
  font-size: 11px;
  line-height: 14.3px;
}
:global(.connector-detail-drawer [data-drawer-header] > button) {
  align-self: flex-start;
  padding: 5px;
}
:global(.connector-detail-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.connector-detail-drawer [data-drawer-footer]) {
  padding: 12px 18px;
  background: var(--sl-bg-surface);
}
@media (min-width: 768px) {
  :global(.connector-detail-drawer [data-drawer-footer] [data-ui-button]) {
    height: 34px;
    padding-right: 14px;
    padding-left: 14px;
  }
}
.connector-detail:hover {
  text-decoration: underline;
}
.catalog-empty {
  display: flex;
  align-items: center;
  flex-direction: column;
  justify-content: center;
  gap: 11px;
  text-align: center;
}
.catalog-empty-sm {
  padding: 28px 16px;
}
.catalog-empty-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.catalog-empty-icon-error {
  background: rgb(var(--sl-error-rgb, 220 38 38) / 0.1);
  color: rgb(var(--sl-error-rgb, 220 38 38));
}
.catalog-empty h3 {
  margin: 0;
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.catalog-empty p {
  max-width: 46ch;
  margin: 0;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
@media (max-width: 820px) {
  .connector-description {
    white-space: normal;
    overflow-wrap: anywhere;
  }
}
</style>
