<template>
  <component :is="embedded ? 'div' : AdminLayout" :class="{ hidden: embedded }">
    <div ref="knowledgePage" class="knowledge-page">
      <header class="admin-page-heading admin-page-heading--wrap-actions">
        <div class="admin-heading-copy">
          <h1 tabindex="-1">
            {{ t('lensAdmin.pages.datasources.title')
            }}<span
              v-if="!loading && !loadError && knowledgeTotal > 0"
              class="admin-heading-count"
              >{{ knowledgeTotal }}</span
            >
          </h1>
          <p>{{ t('lensAdmin.pages.datasources.description') }}</p>
        </div>
        <BaseButton :disabled="loading" @click="startCreate()"
          ><PlusIcon :size="14" aria-hidden="true" />{{
            t('lensAdmin.pages.datasources.action')
          }}</BaseButton
        >
      </header>
      <section v-if="!loading && !loadError" class="catalog-capability-bar">
        <span class="catalog-capability-icon"
          ><DatabaseIcon :size="16" aria-hidden="true"
        /></span>
        <div class="catalog-capability-copy">
          <h2>{{ t('lensAdmin.knowledgeList.summaryTitle') }}</h2>
          <p>{{ t('lensAdmin.knowledgeList.summaryHint') }}</p>
        </div>
        <p
          v-if="summaryUnavailable && !knowledgeSummary"
          class="catalog-capability-counts knowledge-summary-counts"
          role="status"
        >
          {{ t('lensAdmin.knowledgeList.summaryUnavailable') }}
        </p>
        <div
          v-else-if="knowledgeTotal !== null"
          class="catalog-capability-counts knowledge-summary-counts"
        >
          <span>
            <strong>{{ formatNumLocale(knowledgeTotal, locale) }}</strong>
            <span>{{ t('lensAdmin.pages.datasources.title') }}</span>
          </span>
          <span v-if="knowledgeSummary?.failed != null">
            <strong
              :class="{
                'knowledge-summary-error': knowledgeSummary.failed > 0
              }"
              >{{ formatNumLocale(knowledgeSummary.failed, locale) }}</strong
            >
            <span>{{ t('lensAdmin.knowledgeList.syncFailures') }}</span>
          </span>
        </div>
      </section>
      <div v-if="!loading && !loadError" class="catalog-tab-row">
        <div
          class="catalog-type-tabs"
          role="group"
          :aria-label="t('lensAdmin.knowledgeList.views')"
        >
          <button
            type="button"
            :aria-pressed="knowledgeView === 'mine'"
            @click="knowledgeView = 'mine'"
          >
            {{ t('lensAdmin.knowledgeList.mine')
            }}<span v-if="knowledgeTotal !== null" class="catalog-count">{{
              knowledgeTotal
            }}</span>
          </button>
          <button
            type="button"
            :aria-pressed="knowledgeView === 'catalog'"
            @click="knowledgeView = 'catalog'"
          >
            {{ t('lensAdmin.knowledgeList.sources')
            }}<span v-if="!loading && !loadError" class="catalog-count">{{
              datasourcePlugins.length
            }}</span>
          </button>
        </div>
        <router-link
          class="knowledge-manage-connections"
          to="/management/lens/resources/connections"
          >{{ t('tenantSetup.connections') }} ›</router-link
        >
      </div>
      <KnowledgeListState v-if="loading && !loadError" kind="loading" />
      <KnowledgeListState
        v-else-if="loadError"
        kind="error"
        :busy="loading"
        @action="reloadKnowledgeFromState"
      />
      <section v-else-if="knowledgeView === 'catalog'" class="catalog-section">
        <header class="catalog-section-heading">
          <h2 ref="catalogHeading" tabindex="-1">
            {{ t('lensAdmin.knowledgeList.sources')
            }}<span class="catalog-count">{{ datasourcePlugins.length }}</span>
          </h2>
          <p>{{ t('lensAdmin.knowledgeList.sourceHint') }}</p>
        </header>
        <ul class="knowledge-grid">
          <li
            v-for="plugin in catalogDatasourcePlugins"
            :key="plugin.key"
            class="knowledge-source-card"
          >
            <button
              type="button"
              class="knowledge-source-open"
              :aria-label="`${t('lensAdmin.knowledgeList.connect')}: ${formatSourceType({ plugin_key: plugin.key })}`"
              :aria-describedby="
                plugin.connectedCount > 0
                  ? `${knowledgeCountId}-${plugin.key}`
                  : undefined
              "
              :disabled="loading || saving"
              @click="startSource(plugin)"
            />
            <div class="knowledge-card-heading">
              <CatalogTile
                :name="formatSourceType({ plugin_key: plugin.key })"
                gradient
                ><component :is="knowledgeSourceIcon(plugin.key)" :size="14"
              /></CatalogTile>
              <div class="knowledge-source-copy">
                <h3>{{ formatSourceType({ plugin_key: plugin.key }) }}</h3>
                <span class="knowledge-source-label">{{
                  t('lensAdmin.knowledgeList.sourceLabel')
                }}</span>
              </div>
              <span
                v-if="plugin.connectedCount > 0"
                :id="`${knowledgeCountId}-${plugin.key}`"
                class="knowledge-source-count"
                >{{
                  t('lensAdmin.knowledgeList.sourceCount', {
                    count: formatNumLocale(plugin.connectedCount, locale)
                  })
                }}</span
              >
            </div>
            <p class="knowledge-source-description">
              {{ knowledgeSourceDescription(plugin) }}
            </p>
            <div
              v-if="knowledgeSourceContent(plugin.key)"
              class="knowledge-source-content"
            >
              <FileTextIcon :size="13" aria-hidden="true" />
              <span>{{ knowledgeSourceContent(plugin.key) }}</span>
            </div>
            <div class="knowledge-source-footer">
              <span>{{ knowledgeSourceConnectionHint(plugin.key) }}</span>
              <span class="knowledge-connect-label" aria-hidden="true"
                >＋ {{ t('lensAdmin.knowledgeList.connect') }}</span
              >
            </div>
          </li>
        </ul>
      </section>
      <KnowledgeListState
        v-else-if="!knowledgeFiltersActive && totalDataSources === 0"
        kind="empty"
        @action="openKnowledgeSources"
      />
      <section v-else class="knowledge-list-section">
        <div class="knowledge-view-toolbar">
          <p>{{ t('lensAdmin.knowledgeList.mineHint') }}</p>
          <div class="knowledge-view-actions">
            <button
              v-if="knowledgeLayout === 'cards'"
              type="button"
              class="knowledge-toolbar-action knowledge-toolbar-bulk"
              @click="knowledgeLayout = 'table'"
            >
              <span class="knowledge-toolbar-face">
                <ListIcon :size="14" aria-hidden="true" />
                {{ t('lensAdmin.knowledgeBulk.entry') }}
              </span>
            </button>
            <button
              type="button"
              class="connections-filter-toggle"
              :aria-expanded="showKnowledgeFilters"
              aria-controls="knowledge-filters"
              @click="showKnowledgeFilters = !showKnowledgeFilters"
            >
              <ListFilterIcon :size="14" aria-hidden="true" />{{
                t('common.filter')
              }}
            </button>
            <button
              v-if="knowledgeSummary?.failed || failedOnly"
              type="button"
              class="knowledge-toolbar-action knowledge-failure-filter"
              :aria-pressed="failedOnly"
              @click="toggleFailedOnly"
            >
              <span class="knowledge-toolbar-face">
                <AlertTriangleIcon :size="14" aria-hidden="true" />
                {{
                  knowledgeSummary
                    ? t('lensAdmin.knowledgeList.failedOnly', {
                        count: knowledgeSummary.failed
                      })
                    : t('lensAdmin.knowledgeList.failedOnlyUnknown')
                }}
              </span>
            </button>
            <BaseButton
              class="knowledge-toolbar-refresh"
              variant="ghost"
              size="sm"
              :loading="loading"
              :title="t('common.refresh')"
              @click="load"
              ><RefreshCwIcon :size="14" aria-hidden="true" /><span
                class="sr-only"
                >{{ t('common.refresh') }}</span
              ></BaseButton
            >
            <div
              class="knowledge-layout-switch"
              role="group"
              :aria-label="t('lensAdmin.knowledgeList.layout')"
            >
              <button
                v-for="layout in ['cards', 'table']"
                :key="layout"
                type="button"
                :aria-pressed="knowledgeLayout === layout"
                @click="knowledgeLayout = layout"
              >
                <span>{{ t(`lensAdmin.knowledgeList.${layout}`) }}</span>
              </button>
            </div>
          </div>
        </div>
        <div class="knowledge-list-body">
          <div
            v-show="showKnowledgeFilters"
            id="knowledge-filters"
            class="datasource-toolbar mb-4 flex flex-shrink-0 flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
          >
            <div
              ref="searchBoxRef"
              class="relative min-w-0 flex-1 sm:max-w-2xl"
              @focusin="openSearchPicker"
              @focusout="handleSearchFocusOut"
            >
              <div
                class="knowledge-search-input flex max-h-20 min-h-[var(--sl-dropdown-height)] min-w-0 flex-wrap items-center gap-2 overflow-y-auto rounded-md border border-line bg-surface px-3 py-1 shadow-sm transition focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-500/20"
              >
                <SearchIcon class="h-4 w-4 shrink-0 text-ink-400" />
                <span
                  v-for="(filter, index) in searchFilters"
                  :key="`${filter.key}:${filter.value}:${index}`"
                  class="inline-flex max-w-56 shrink-0 items-center gap-1 rounded-md border border-brand-200 bg-brand-50 px-2 py-1 text-xs font-medium text-brand-700"
                >
                  <span class="truncate">
                    {{ searchFilterLabel(filter) }}: {{ filter.value }}
                  </span>
                  <button
                    type="button"
                    class="text-brand-500 hover:text-brand-700"
                    :title="t('lensAdmin.datasourceSearch.removeFilter')"
                    @click.stop="removeSearchFilter(index)"
                  >
                    <XIcon class="h-3 w-3" />
                  </button>
                </span>
                <span
                  v-if="searchKey"
                  class="inline-flex max-w-md shrink-0 items-center gap-1 rounded-md border border-brand-200 bg-brand-50 px-2 py-1 text-xs font-medium text-brand-700"
                >
                  <span class="shrink-0"
                    >{{ selectedSearchOption.label }}:</span
                  >
                  <input
                    ref="searchValueInputRef"
                    v-model="searchQuery"
                    class="min-w-20 flex-1 border-0 bg-transparent p-0 text-xs font-medium text-brand-800 placeholder:text-brand-400 focus:outline-none focus:ring-0"
                    :placeholder="
                      t('lensAdmin.datasourceSearch.valuePlaceholder')
                    "
                    @keyup.enter.prevent="addSearchFilter"
                  />
                  <button
                    type="button"
                    class="shrink-0 text-brand-500 hover:text-brand-700"
                    :title="t('lensAdmin.datasourceSearch.clearField')"
                    @click.stop="clearSearchKey"
                  >
                    <XIcon class="h-3 w-3" />
                  </button>
                </span>
                <input
                  v-if="!searchKey"
                  ref="searchInputRef"
                  v-model="searchQuery"
                  class="min-w-0 flex-1 border-0 bg-transparent p-0 text-sm text-ink-900 placeholder:text-ink-400 focus:outline-none focus:ring-0"
                  :placeholder="searchInputPlaceholder"
                  type="search"
                  @keyup.enter.prevent="handleSearchEnter"
                />
                <button
                  v-if="searchQuery || searchKey"
                  type="button"
                  class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded text-ink-400 hover:bg-surface-sunken hover:text-ink-700"
                  :title="t('lensAdmin.datasourceSearch.clear')"
                  @click="clearSearch"
                >
                  <XIcon class="h-4 w-4" />
                </button>
              </div>
              <div
                v-if="searchPickerOpen"
                class="knowledge-search-picker sl-dropdown-panel absolute left-0 right-0 top-full z-20 mt-2 p-2"
              >
                <div class="px-2 pb-2 text-xs font-medium text-ink-500">
                  {{ t('lensAdmin.datasourceSearch.fieldHint') }}
                </div>
                <div v-if="!searchKey" class="flex flex-wrap gap-2">
                  <button
                    v-for="option in filteredSearchOptions"
                    :key="option.value"
                    type="button"
                    class="sl-dropdown-item sl-dropdown-list-item border px-2.5 font-medium transition"
                    :class="
                      searchKey === option.value
                        ? 'border-brand-200 bg-brand-50 text-brand-700'
                        : 'border-line bg-surface-sunken text-ink-600 hover:border-brand-200 hover:bg-brand-50 hover:text-brand-700'
                    "
                    @click="selectSearchKey(option.value)"
                  >
                    {{ option.label }}
                  </button>
                </div>
                <div v-else class="px-2 py-2 text-sm text-ink-500">
                  {{ t('lensAdmin.datasourceSearch.valueHint') }}
                </div>
              </div>
            </div>
            <div class="flex shrink-0 items-center gap-3 text-xs text-ink-500">
              <BaseSelect
                v-model="pluginFilter"
                class="knowledge-plugin-select w-44 text-sm"
                :aria-label="t('lensAdmin.datasourceSearch.pluginType')"
                @change="applyPluginFilter"
              >
                <option value="all">
                  {{ t('lensAdmin.datasourceSearch.allPlugins') }}
                </option>
                <option
                  v-for="plugin in datasourcePlugins"
                  :key="plugin.key"
                  :value="plugin.key"
                >
                  {{ pluginDisplayName(plugin, t, te) }}
                </option>
              </BaseSelect>
              <span v-if="searchFilters.length">
                {{
                  t('lensAdmin.datasourceSearch.filterCount', {
                    count: searchFilters.length
                  })
                }}
              </span>
            </div>
          </div>

          <KnowledgeListState
            v-if="dataSources.length === 0"
            kind="filtered"
            @action="reloadKnowledgeFromState($event, true)"
          />

          <div
            v-else-if="knowledgeLayout === 'table'"
            class="knowledge-table-panel"
          >
            <div
              v-if="selectedSourceIds.length"
              class="knowledge-bulkbar"
              role="group"
              :aria-label="t('lensAdmin.knowledgeBulk.entry')"
            >
              <div class="knowledge-bulk-selection">
                <button
                  type="button"
                  class="knowledge-clear-selection"
                  :disabled="bulkBusy"
                  :aria-label="t('lensAdmin.knowledgeBulk.clear')"
                  @click="clearBulkSelection"
                >
                  <XIcon :size="14" aria-hidden="true" />
                </button>
                <span>{{
                  t('lensAdmin.knowledgeBulk.selection', {
                    count: selectedSourceIds.length
                  })
                }}</span>
              </div>
              <button
                v-for="action in bulkActions"
                :key="action.key"
                type="button"
                :class="{ danger: action.key === 'delete' }"
                :disabled="loading || bulkBusy || readonly"
                @click="openBulk(action.key)"
              >
                <component :is="action.icon" :size="13" aria-hidden="true" />{{
                  t(`lensAdmin.knowledgeBulk.actions.${action.key}`)
                }}
              </button>
            </div>
            <div class="knowledge-table-wrap">
              <table class="knowledge-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th class="knowledge-select-cell" role="columnheader">
                      <label class="knowledge-select-target">
                        <input
                          ref="selectPageCheckbox"
                          type="checkbox"
                          :checked="allSourcesSelected"
                          :indeterminate="
                            selectedSourceIds.length > 0 && !allSourcesSelected
                          "
                          :disabled="loading || bulkBusy || readonly"
                          :aria-label="t('lensAdmin.knowledgeBulk.selectPage')"
                          @change="selectSourcePage($event.target.checked)"
                        />
                        <span aria-hidden="true">{{
                          t('lensAdmin.knowledgeBulk.selectPage')
                        }}</span>
                      </label>
                    </th>
                    <th role="columnheader">
                      {{ t('lensAdmin.pages.datasources.title') }}
                    </th>
                    <th role="columnheader">
                      {{ t('lensAdmin.knowledgeList.sync') }}
                    </th>
                    <th role="columnheader">
                      {{ t('lensAdmin.knowledgeList.policy') }}
                    </th>
                    <th role="columnheader">
                      {{ t('lensAdmin.knowledgeList.filesStorage') }}
                    </th>
                    <th role="columnheader">
                      {{ t('lensAdmin.table.lastSync') }}
                    </th>
                    <th role="columnheader">{{ t('common.actions') }}</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  <tr
                    v-for="row in dataSources"
                    :key="row.uuid"
                    :class="{ selected: selectedSourceIds.includes(row.uuid) }"
                    role="row"
                  >
                    <td class="knowledge-select-cell" role="cell">
                      <label class="knowledge-select-target">
                        <input
                          v-model="selectedSourceIds"
                          type="checkbox"
                          :value="row.uuid"
                          :disabled="loading || bulkBusy || readonly"
                          :aria-label="
                            t('lensAdmin.knowledgeBulk.selectRow', {
                              name: row.name
                            })
                          "
                        />
                      </label>
                    </td>
                    <td role="cell">
                      <div class="knowledge-table-source">
                        <span class="knowledge-table-icon"
                          ><component
                            :is="
                              knowledgeSourceIcon(
                                row.plugin_key || row.source_type
                              )
                            "
                            :size="16"
                            aria-hidden="true"
                        /></span>
                        <div class="min-w-0">
                          <button
                            type="button"
                            class="knowledge-table-name"
                            :data-knowledge-detail-trigger="row.uuid"
                            :aria-describedby="
                              knowledgeSyncNotes[row.uuid]
                                ? `knowledge-table-sync-note-${row.uuid}`
                                : undefined
                            "
                            :title="row.name"
                            @click="selectDataSource(row, $event)"
                          >
                            {{ row.name }}</button
                          ><small
                            >{{ formatSourceType(row) }} ·
                            {{
                              isManualUpload(row)
                                ? datasourceLensNodeName(row)
                                : dataSourceRepository(row)
                            }}</small
                          >
                        </div>
                      </div>
                    </td>
                    <td role="cell">
                      <span
                        v-if="
                          row.source_type !== 'upload' ||
                          !isDataSourceEnabled(row)
                        "
                        class="knowledge-mobile-field-label"
                        aria-hidden="true"
                        >{{ t('lensAdmin.knowledgeList.sync') }}</span
                      >
                      <div class="knowledge-table-status">
                        <span
                          v-for="tag in datasourceSyncTags(row)"
                          :key="tag.key"
                          :class="tag.class"
                          class="knowledge-sync-state"
                          :data-state="tag.key"
                          >{{ tag.label }}</span
                        >
                        <KnowledgeSyncProgress
                          v-if="dataSourceProgressPercent(row) !== null"
                          compact
                          :label="datasourceProgressStatus(row)"
                          :value="dataSourceProgressPercent(row)"
                        />
                        <p
                          v-if="knowledgeSyncNotes[row.uuid]"
                          :id="`knowledge-table-sync-note-${row.uuid}`"
                          class="knowledge-sync-note text-danger-700"
                        >
                          {{ knowledgeSyncNotes[row.uuid] }}
                        </p>
                      </div>
                    </td>
                    <td role="cell">{{ dataSourcePolicyLabel(row, t) }}</td>
                    <td role="cell">
                      — · {{ dataSourceStorageLabel(row, t) }}
                    </td>
                    <td role="cell">
                      <span
                        class="knowledge-mobile-field-label"
                        aria-hidden="true"
                        >{{ t('lensAdmin.table.lastSync') }}</span
                      >
                      <span>{{ formatDateTime(row.last_synced_at) }}</span>
                    </td>
                    <td role="cell">
                      <RowActions
                        v-if="!readonly"
                        :row="row"
                        :label="`${t('common.moreActions')}: ${row.name}`"
                        @edit="startEdit"
                        @delete="remove"
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <PaginationBar
              class="knowledge-pagination admin-pagination-touch-layout"
              prototype
              numbered
              v-model:page-size="pageSize"
              :current-page="currentPage"
              :total="totalDataSources"
              @update:current-page="changeKnowledgePage"
              @page-size-change="handlePageSizeChange"
            />
          </div>
          <div v-else class="knowledge-grid">
            <article
              v-for="row in dataSources"
              :key="row.uuid"
              class="datasource-card knowledge-card"
            >
              <button
                type="button"
                class="knowledge-source-open"
                :data-knowledge-detail-trigger="row.uuid"
                :title="row.name"
                :aria-label="`${t('common.viewDetails')}: ${row.name}`"
                :aria-describedby="
                  knowledgeSyncNotes[row.uuid]
                    ? `knowledge-sync-note-${row.uuid}`
                    : undefined
                "
                @click="selectDataSource(row, $event)"
              />
              <div class="knowledge-card-heading">
                <div class="knowledge-card-icon">
                  <component
                    :is="knowledgeSourceIcon(row.plugin_key || row.source_type)"
                    :size="14"
                    aria-hidden="true"
                  />
                </div>
                <div class="knowledge-card-copy">
                  <h2 class="line-clamp-2">{{ row.name }}</h2>
                  <p class="truncate" :title="dataSourceCardSource(row)">
                    {{ dataSourceCardSource(row) }}
                  </p>
                </div>
              </div>

              <div class="knowledge-card-status">
                <span
                  v-for="tag in datasourceSyncTags(row).slice(0, 1)"
                  :key="tag.key"
                  :class="tag.class"
                  class="knowledge-sync-state"
                  :data-state="tag.key"
                  >{{ tag.label }}</span
                >
                <KnowledgeSyncProgress
                  v-if="dataSourceProgressPercent(row) !== null"
                  :label="datasourceProgressStatus(row)"
                  :value="dataSourceProgressPercent(row)"
                />
              </div>
              <p
                v-if="knowledgeSyncNotes[row.uuid]"
                :id="`knowledge-sync-note-${row.uuid}`"
                class="knowledge-sync-note text-danger-700"
              >
                {{ knowledgeSyncNotes[row.uuid] }}
              </p>
              <div class="knowledge-card-resource">
                <FileTextIcon :size="13" aria-hidden="true" />
                <span
                  >{{ t('lensAdmin.datasourceDetail.storage.title') }} ·
                  {{ dataSourceStorageLabel(row, t) }}</span
                >
              </div>

              <div
                class="datasource-run-summary knowledge-card-footer"
                @click.stop
              >
                <div class="knowledge-card-footer-copy">
                  <p v-if="isDataSourceSyncing(row)">
                    {{ datasourceProgressLabel(row) }}
                  </p>
                  <p
                    v-else-if="completedTaskResult(row)"
                    :class="completedTaskClass(row)"
                  >
                    {{ completedTaskLabel(row) }}
                  </p>
                  <p
                    v-else-if="isSyncableSourceType(row.source_type)"
                    :title="formatDateTime(row.last_synced_at)"
                  >
                    {{ t('lensAdmin.table.lastSync') }}
                    {{
                      row.last_synced_at
                        ? formatRelativeTime(row.last_synced_at, locale) ||
                          formatDateTime(row.last_synced_at)
                        : formatDateTime(row.last_synced_at)
                    }}
                    · {{ dataSourceCardPolicyLabel(row, t) }}
                  </p>
                  <p v-else-if="row.source_type === 'managed_workspace'">
                    {{ t('lensAdmin.availability.title') }}:
                    {{ formatDateTime(row.availability_checked_at) }}
                  </p>
                  <p v-else-if="!isManualUpload(row)">
                    {{ t('lensAdmin.columns.targetPath') }}:
                    {{ row.target_path || emptyValue }}
                  </p>
                  <p v-else>{{ dataSourceCardPolicyLabel(row, t) }}</p>
                </div>
                <div class="knowledge-card-footer-actions">
                  <template v-if="isSyncableSourceType(row.source_type)">
                    <button
                      v-if="canRetryCardSync(row)"
                      type="button"
                      class="knowledge-card-retry"
                      :disabled="readonly"
                      :aria-disabled="
                        syncingSourceIds.has(row.uuid) || undefined
                      "
                      @click="sync(row)"
                    >
                      <span>{{ t('lensAdmin.actions.retrySync') }}</span>
                    </button>
                    <button
                      v-else-if="!isDataSourceSyncing(row)"
                      type="button"
                      class="knowledge-card-sync"
                      :disabled="readonly || !isDataSourceEnabled(row)"
                      @click="sync(row)"
                    >
                      <span>{{ t('lensAdmin.actions.sync') }}</span>
                    </button>
                    <BaseButton
                      v-else
                      size="sm"
                      variant="danger"
                      :title="t('lensAdmin.actions.cancelSync')"
                      :aria-label="t('lensAdmin.actions.cancelSync')"
                      @click="cancelSync(row)"
                    >
                      <span class="knowledge-card-cancel-short sm:hidden">{{
                        t('common.cancel')
                      }}</span>
                      <span
                        class="knowledge-card-cancel-long hidden sm:inline"
                        >{{ t('lensAdmin.actions.cancelSync') }}</span
                      >
                    </BaseButton>
                  </template>
                  <BaseButton
                    v-else-if="row.source_type === 'managed_workspace'"
                    size="sm"
                    variant="outline"
                    @click="refreshAvailability(row)"
                  >
                    {{ t('lensAdmin.actions.refreshAvailability') }}
                  </BaseButton>
                  <BaseButton
                    v-if="row.source_type === 'upload'"
                    size="sm"
                    variant="outline"
                    @click.stop="openUpload(row)"
                  >
                    {{ t('lensAdmin.actions.uploadFile') }}
                  </BaseButton>
                  <RowActions :row="row" @edit="startEdit" @delete="remove" />
                </div>
              </div>
            </article>
          </div>
          <PaginationBar
            v-if="knowledgeLayout !== 'table'"
            class="knowledge-pagination knowledge-card-pagination admin-pagination-touch-layout"
            prototype
            numbered
            v-model:page-size="pageSize"
            :current-page="currentPage"
            :total="totalDataSources"
            @update:current-page="changeKnowledgePage"
            @page-size-change="handlePageSizeChange"
          />
        </div>
      </section>

      <DataSourceBulkDrawer
        :show="Boolean(bulkAction)"
        :action="bulkAction || 'policy'"
        :targets="bulkTargets"
        :results="bulkResults"
        :busy="bulkBusy"
        :started="bulkStarted"
        :blocked="loading || readonly"
        @close="closeBulk"
        @confirm="runBulk"
      />

      <DataSourceFormDrawer
        :show="showDrawer"
        :embedded="embedded && !fromAssistant"
        :from-assistant="fromAssistant"
        :mode="mode"
        :form="form"
        :config="datasourceConfig"
        :lensnodes="lensnodes"
        :credentials="credentials"
        :connections="connections"
        :plugins="datasourcePlugins"
        :plugin-manifest="currentPluginManifest"
        :llm-config-options="llmConfigOptions"
        v-model:sync-interval-seconds="syncIntervalSeconds"
        v-model:sync-policy-mode="syncPolicyMode"
        v-model:sync-cron="syncCron"
        v-model:sync-timezone="syncTimezone"
        :path-result="datasourcePathResult"
        :connection-result="datasourceConnectionResult"
        :loading-resource-options="loadingPluginResourceOptions"
        :loading-more-repositories="loadingMorePluginRepositories"
        :checking-path="checkingDatasourcePath"
        :testing-connection="testingDatasourceConnection"
        :refreshing-credentials="refreshingCredentials"
        :refreshing-directories="refreshingDirectories"
        :saving="saving"
        :continue-label="continueLabel"
        inline-connections
        :skip-label="embedded ? skipLabel : ''"
        :form-error="toValue(formError)"
        :upload-files="pendingUploadFiles"
        @close="requestCloseDrawer"
        @skip="!saving && !connectionEditorOpen && emit('skip')"
        @create-connection="openConnectionEditor"
        @refresh-connections="refreshConnections"
        @save="save"
        @upload-files="handleSelectedUploadFiles"
        @remove-upload-file="removeSelectedUploadFile"
        @type-change="handleDatasourceTypeChange"
        @check-path="checkDatasourcePath"
        @test-connection="testDatasourceConnection"
        @connection-change="resetDatasourceConnectionResult"
        @refresh-credentials="refreshCredentials"
        @refresh-dirs="refreshDirectories"
        @request-resource-options="loadPluginResourceOptions"
        @load-more-repositories="loadMorePluginRepositories"
      />
      <UnsavedChangesDialog
        :show="discardConfirmOpen"
        @discard="closeDrawer"
        @keep="discardConfirmOpen = false"
      />
      <ConnectionEditor
        v-if="connectionEditorOpen"
        embedded
        :setup-layout="embedded"
        :initial-plugin-key="form.plugin_key"
        @saved="connectionSaved"
        @close="connectionEditorOpen = false"
      />
      <input
        ref="uploadFileInput"
        type="file"
        class="hidden"
        multiple
        :accept="DATASOURCE_UPLOAD_ACCEPT"
        @change="handleDirectUpload"
      />

      <DataSourceDetailDrawer
        :key="bulkIdentity()"
        :show="showDatasourceDetailDrawer"
        :datasource="selectedDataSource"
        :plugin-icon-urls="pluginIconUrls"
        :lensnodes="lensnodes"
        @settings-saved="applyDetailSettings"
        @cancel-sync="cancelSync"
        @reprocess="reprocess"
        @close="closeDataSourceDetail"
        @edit="startEdit"
        @sync="sync"
        @toggle-enabled="toggleDataSourceEnabled"
        @upload="openUpload"
      />

      <BaseModal
        :show="Boolean(reprocessConfirmRow)"
        :title="t('lensAdmin.messages.reprocessTitle')"
        icon-type="warning"
        max-width="md"
        :close-on-backdrop="!reprocessing"
        @close="closeReprocessConfirmation"
      >
        <p class="text-sm text-ink-600">
          {{ t('lensAdmin.messages.reprocessConfirm') }}
        </p>
        <p
          v-if="reprocessConfirmRow"
          class="mt-2 text-sm font-medium text-ink-900"
        >
          {{ reprocessConfirmRow.name }}
        </p>
        <template #footer>
          <BaseButton
            variant="primary"
            :loading="reprocessing"
            @click="confirmReprocess"
          >
            {{ t('lensAdmin.messages.reprocessConfirmAction') }}
          </BaseButton>
          <BaseButton
            variant="outline"
            class="mr-3"
            :disabled="reprocessing"
            @click="closeReprocessConfirmation"
          >
            {{ t('common.cancel') }}
          </BaseButton>
        </template>
      </BaseModal>
    </div>
  </component>
</template>

<script setup>
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  toValue,
  useId,
  watch
} from 'vue'
import {
  Database as DatabaseIcon,
  AlertTriangle as AlertTriangleIcon,
  FileText as FileTextIcon,
  GitBranch as GitBranchIcon,
  Upload as UploadIcon,
  List as ListIcon,
  ListFilter as ListFilterIcon,
  Plus as PlusIcon,
  RefreshCw as RefreshCwIcon,
  Pause as PauseIcon,
  Play as PlayIcon,
  SlidersHorizontal as SlidersIcon,
  Trash2 as TrashIcon,
  Search as SearchIcon,
  X as XIcon
} from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { failureCode } from '@/utils/runFailureMessages'
import {
  taskFailureMessage,
  taskProgressMessage
} from '@/utils/taskFailureMessages'

import { useRoute, useRouter } from 'vue-router'

import { createFeishuResourceValidation } from './feishuResourceValidation'
import { formatNumLocale } from '@/utils/formatting'
import { formatRelativeTime } from '@/utils/timezone'
import { DATASOURCE_UPLOAD_ACCEPT, isSupportedUploadFile } from '@/utils/lens'
import { lensRequestErrorCode } from '@/utils/lensNodeErrors'
import { llmAdminApi } from '@/admin/api/llmAdmin'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import {
  cancelDataSourceSync,
  checkLensNodeDataSourcePath,
  convertDataSource,
  createDataSource,
  deleteDataSource,
  getConnectionResources,
  getDataSource,
  getDataSourceSummary,
  getConnectionResourceCandidates,
  getPluginIcon,
  getPluginManifest,
  listCredentials,
  listConnections,
  listDataSources,
  listDataSourceSyncStatuses,
  listDataSourceSyncTasks,
  listLensNodes,
  listPlugins,
  scanLensNodeDirs,
  refreshDataSourceAvailability,
  setDataSourceEnabled,
  setDataSourceSyncPolicy,
  syncDataSource,
  testLensNodeDataSourceConnection,
  updateDataSource,
  validateConnectionDatasource,
  validatePublicDatasource,
  getDataSourceUploadLimits,
  uploadDataSourceFile,
  deleteDataSourceUpload
} from '@/api/lens'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import BaseButton from '@/components/ui/BaseButton.vue'
import UnsavedChangesDialog from '@/components/ui/UnsavedChangesDialog.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import CatalogTile from './components/CatalogTile.vue'
import KnowledgeSyncProgress from './components/KnowledgeSyncProgress.vue'
import KnowledgeListState from './components/KnowledgeListState.vue'
import { localizePluginManifest, pluginDisplayName } from '@/utils/pluginI18n'

import DataSourceDetailDrawer from './DataSourceDetailDrawer.vue'
import DataSourceBulkDrawer from './DataSourceBulkDrawer.vue'
import {
  executeDataSourceBatch,
  freezeDataSourceTargets
} from './datasourceBulk.js'
import DataSourceFormDrawer from './DataSourceFormDrawer.vue'
import RowActions from './components/RowActions.vue'
import { EMPTY_VALUE as emptyValue, normalizeList } from './adminHelpers'
import {
  dataSourceCardPolicyLabel,
  dataSourcePolicyLabel,
  dataSourceProgressPercent,
  dataSourceStorageLabel,
  dataSourceRepository,
  datasourceAccessMessage,
  datasourceAvailabilityStatus,
  datasourceOperationErrorMessage,
  datasourceUploadErrorMessage,
  isDataSourceEnabled,
  isDataSourceSyncing,
  isFileUploadDatasource,
  latestUploadTasksByFilename,
  syncTagClass,
  verifiedRepositoryPreviews
} from './datasourceHelpers'
import {
  directoryRefreshPaths,
  mergeRefreshedDirectories
} from './directoryRefresh'
import {
  collectCompletedTaskResults,
  dataSourceSyncFailureNotice,
  hasDataSourceSyncFailure,
  mergeDataSourceSyncStatuses,
  nextSyncStatusRefreshDelay
} from './dataSourceSyncRefresh'
import { buildPluginGitPathCheckConfig } from './dataSourcePathCheck'
import { useShortDateTime } from './useShortDateTime'

const props = defineProps({
  embedded: Boolean,
  fromAssistant: Boolean,
  continueLabel: { type: String, default: '' },
  skipLabel: { type: String, default: '' }
})
const emit = defineEmits([
  'saved',
  'close',
  'skip',
  'connection-saved',
  'opened',
  'open-failed'
])
const ConnectionEditor = defineAsyncComponent(() => import('./Connections.vue'))
const connectionEditorOpen = ref(false)

const { t, te, locale } = useI18n()
const { showSuccess, showError, showInfo } = useToast()
const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const selectedSourceIds = ref([])
const selectPageCheckbox = ref(null)
const bulkAction = ref('')
const bulkTargets = ref([])
const bulkResults = ref([])
const bulkBusy = ref(false)
const bulkStarted = ref(false)
let pageActive = true
const bulkActions = [
  { key: 'sync', icon: RefreshCwIcon },
  { key: 'retry', icon: RefreshCwIcon },
  { key: 'policy', icon: SlidersIcon },
  { key: 'pause', icon: PauseIcon },
  { key: 'resume', icon: PlayIcon },
  { key: 'delete', icon: TrashIcon }
]

const loading = ref(false)
const loadError = ref(false)
const saving = ref(false)
let createdUuids = []
const mode = ref('create')
const form = ref({})
const formError = ref('')
const syncingSourceIds = ref(new Set())
const showDrawer = ref(false)
const discardConfirmOpen = ref(false)
let formBaseline = ''
const showDatasourceDetailDrawer = ref(false)

const dataSources = ref([])
const knowledgeSyncNotes = computed(() =>
  Object.fromEntries(
    dataSources.value.map((row) => [
      row.uuid,
      dataSourceSyncFailureNotice(row, t)
    ])
  )
)
const allSourcesSelected = computed(
  () =>
    dataSources.value.length > 0 &&
    dataSources.value.every((row) => selectedSourceIds.value.includes(row.uuid))
)
const knowledgeView = ref('mine')
const knowledgeLayout = ref('cards')
const showKnowledgeFilters = ref(false)
let knowledgeViewInitialized = false
const totalDataSources = ref(0)
const knowledgeSummary = ref(null)
const knowledgeCountId = useId()
const summaryUnavailable = ref(false)
const knowledgeScope = computed(() =>
  JSON.stringify([
    userStore.userInfo?.id,
    userStore.userInfo?.tenant?.uuid,
    userStore.delegation?.delegation_id
  ])
)
const failedOnly = ref(false)
const currentPage = ref(1)
const pageSize = ref(20)
const searchKey = ref('')
const searchQuery = ref('')
const searchFilters = ref([])
const searchPickerOpen = ref(false)
const pluginFilter = ref('all')
const searchBoxRef = ref(null)
const searchInputRef = ref(null)
const searchValueInputRef = ref(null)
const lensnodes = ref([])
const credentials = ref([])
const connections = ref([])
const plugins = ref([])
const pluginManifests = ref({})
const pluginIconUrls = ref({})
const llmConfigOptions = ref([])
const selectedDataSource = ref(null)
const uploadTarget = ref(null)
const reprocessConfirmRow = ref(null)
const reprocessing = ref(false)
const pendingUploadFiles = ref([])
const uploadBaselineNames = ref([])
const uploadFileInput = ref(null)

const datasourceConfig = ref({})
const datasourcePathResult = ref(null)
const datasourceConnectionResult = ref(null)
const feishuValidation = createFeishuResourceValidation((result) => {
  datasourceConnectionResult.value = result
})
const loadingPluginResourceOptions = ref('')
const loadingMorePluginRepositories = ref(false)
let pluginResourceRequestId = 0
const suppressDatasourceConnectionReset = ref(false)
const datasourceConnectionBaseSignature = ref('')
let datasourceConnectionRequestId = 0
const checkingDatasourcePath = ref(false)
const testingDatasourceConnection = ref(false)
const refreshingCredentials = ref(false)
const refreshingDirectories = ref(false)
const syncIntervalSeconds = ref(86400)
const syncPolicyMode = ref('interval')
const syncCron = ref('0 2 * * *')
const syncTimezone = ref('Asia/Shanghai')
const dynamicRefreshTimer = ref(null)
const dynamicRefreshInFlight = ref(false)
const dynamicRefreshStartedAt = ref(0)
const dynamicRefreshDelay = ref(5000)
const dynamicRefreshSnapshot = ref('')
const completedTaskByUuid = ref({})
const watchedTaskIds = new Set()
const sessionStartedAt = Date.now()

const totalPages = computed(() =>
  Math.max(1, Math.ceil(totalDataSources.value / pageSize.value))
)
const knowledgeFiltersActive = computed(
  () =>
    searchFilters.value.length > 0 ||
    pluginFilter.value !== 'all' ||
    failedOnly.value
)
const knowledgeTotal = computed(() => knowledgeSummary.value?.total ?? null)

const currentPluginManifest = computed(
  () => pluginManifests.value[form.value.plugin_key] || null
)

const datasourcePlugins = computed(() =>
  plugins.value.filter(
    (plugin) =>
      plugin.datasource &&
      plugin.datasource_source_type &&
      (plugin.datasource_source_type !== 'managed_workspace' ||
        plugin.key === 'file_upload')
  )
)

const catalogDatasourcePlugins = computed(() => {
  const order = ['github', 'gitlab', 'feishu', 'file_upload']
  const rank = (key) => {
    const index = order.indexOf(key)
    return index < 0 ? order.length : index
  }
  return [...datasourcePlugins.value]
    .sort((left, right) => rank(left.key) - rank(right.key))
    .map((plugin) => ({
      ...plugin,
      connectedCount: knowledgeSummary.value?.by_plugin?.[plugin.key] ?? 0
    }))
})

const activeConnectionCounts = computed(() => {
  const counts = new Map()
  for (const connection of connections.value) {
    if (connection.status !== 'active') continue
    const key = connection.plugin_key
    counts.set(key, (counts.get(key) ?? 0) + 1)
  }
  return counts
})

function knowledgeSourceConnectionHint(key) {
  if (key === 'file_upload') return t('lensAdmin.knowledgeList.noConnection')
  const count = activeConnectionCounts.value.get(key) ?? 0
  const params = { count: formatNumLocale(count, locale.value) }
  if (['github', 'gitlab'].includes(key)) {
    return count
      ? t('lensAdmin.knowledgeList.publicConnectionAvailable', params)
      : t('lensAdmin.knowledgeList.publicConnection')
  }
  return count
    ? t('lensAdmin.datasourceWizard.sourceConnectionsAvailable', params)
    : t('lensAdmin.knowledgeList.chooseConnection')
}

function knowledgeSourceContent(key) {
  const labels = {
    github: 'codeAndDocuments',
    gitlab: 'codeAndDocuments',
    feishu: 'documentsAndSheets',
    file_upload: 'uploadedDocuments'
  }
  return labels[key] ? t(`lensAdmin.knowledgeList.${labels[key]}`) : ''
}

function knowledgeSourceDescription(plugin) {
  const key = `lensAdmin.knowledgeList.sourceDescriptions.${plugin.key}`
  return te(key) ? t(key) : localizePluginManifest(plugin, t, te).description
}

const datasourceSearchOptions = computed(() => [
  {
    value: '_all',
    label: t('lensAdmin.datasourceSearch.all')
  },
  {
    value: 'name',
    label: t('lensAdmin.columns.datasource')
  },
  {
    value: 'source_type',
    label: t('lensAdmin.datasourceSearch.sourceType')
  },
  {
    value: 'repository',
    label: t('lensAdmin.columns.repository')
  },
  {
    value: 'lensnode',
    label: t('lensAdmin.columns.lensnode')
  },
  {
    value: 'target_path',
    label: t('lensAdmin.columns.targetPath')
  },
  {
    value: 'status',
    label: t('lensAdmin.columns.status')
  },
  {
    value: 'sync_policy',
    label: t('lensAdmin.columns.policy')
  }
])

const selectedSearchOption = computed(
  () =>
    datasourceSearchOptions.value.find(
      (item) => item.value === searchKey.value
    ) || datasourceSearchOptions.value[0]
)

const filteredSearchOptions = computed(() => {
  const keyword = searchQuery.value.trim()
  if (!keyword) {
    return datasourceSearchOptions.value
  }
  const normalized = keyword.toLowerCase()
  return datasourceSearchOptions.value.filter((option) =>
    option.label.toLowerCase().includes(normalized)
  )
})

const searchInputPlaceholder = computed(() => {
  if (searchKey.value) {
    return t('lensAdmin.datasourceSearch.valuePlaceholder')
  }
  return t('lensAdmin.datasourceSearch.placeholder')
})

function handlePageSizeChange() {
  currentPage.value = 1
  void loadKnowledgePage('[role="combobox"]')
}

function changeKnowledgePage(page) {
  if (page < 1 || page > totalPages.value || page === currentPage.value) return
  currentPage.value = page
  void loadKnowledgePage('[aria-current="page"]')
}

async function loadKnowledgePage(selector) {
  const hadFocus = knowledgePage.value
    ?.querySelector('.knowledge-pagination')
    ?.contains(document.activeElement)
  const result = load()
  const requestId = loadRequestId
  await result
  if (!hadFocus || requestId !== loadRequestId || !pageActive) return
  await nextTick()
  if (requestId !== loadRequestId || document.activeElement !== document.body)
    return
  const page = knowledgePage.value
  const target =
    page?.querySelector(`.knowledge-pagination ${selector}`) ??
    page?.querySelector(
      '.knowledge-pagination [role="combobox"], .knowledge-load-error button, [data-knowledge-state="error"] button'
    )
  target?.focus()
}

function datasourceListParams() {
  const params = {
    page: currentPage.value,
    page_size: pageSize.value
  }
  if (searchFilters.value.length) {
    params.filters = JSON.stringify(searchFilters.value)
  }
  if (pluginFilter.value !== 'all') {
    params.plugin_key = pluginFilter.value
  }
  if (failedOnly.value) params.sync_failed = 'true'
  return params
}

function applyPluginFilter() {
  currentPage.value = 1
  load()
}

function applySearch() {
  currentPage.value = 1
  return load()
}

function clearKnowledgeFilters() {
  searchFilters.value = []
  pluginFilter.value = 'all'
  failedOnly.value = false
  searchKey.value = ''
  searchQuery.value = ''
  searchPickerOpen.value = false
  return applySearch()
}

async function reloadKnowledgeFromState(event, clearFilters = false) {
  if (loading.value) return
  const restoreFocus = document.activeElement === event.currentTarget
  if (clearFilters) await clearKnowledgeFilters()
  else await load()
  await nextTick()
  if (
    !loading.value &&
    restoreFocus &&
    document.activeElement === document.body
  )
    knowledgePage.value
      ?.querySelector(
        loadError.value ? '[data-knowledge-state="error"] button' : 'h1'
      )
      ?.focus()
}

async function openKnowledgeSources() {
  knowledgeView.value = 'catalog'
  await nextTick()
  catalogHeading.value?.focus()
}

function toggleFailedOnly() {
  failedOnly.value = !failedOnly.value
  applySearch()
}

function openSearchPicker() {
  searchPickerOpen.value = true
}

function handleSearchFocusOut(event) {
  const nextTarget = event.relatedTarget
  if (nextTarget && searchBoxRef.value?.contains(nextTarget)) {
    return
  }
  searchPickerOpen.value = false
}

function selectSearchKey(value) {
  searchKey.value = value
  searchQuery.value = ''
  searchPickerOpen.value = false
  nextTick(() => {
    searchValueInputRef.value?.focus()
  })
}

function clearSearchKey() {
  searchKey.value = ''
  searchPickerOpen.value = true
}

function clearSearch() {
  searchQuery.value = ''
  searchKey.value = ''
  searchPickerOpen.value = true
}

function handleSearchEnter() {
  if (!searchKey.value) {
    if (filteredSearchOptions.value.length === 1) {
      selectSearchKey(filteredSearchOptions.value[0].value)
    }
    return
  }
  addSearchFilter()
}

function addSearchFilter() {
  const value = searchQuery.value.trim()
  if (!searchKey.value || !value) {
    return
  }
  searchFilters.value = [
    ...searchFilters.value,
    {
      key: searchKey.value,
      value
    }
  ]
  searchKey.value = ''
  searchQuery.value = ''
  searchPickerOpen.value = false
  applySearch()
}

function removeSearchFilter(index) {
  searchFilters.value = searchFilters.value.filter(
    (_, itemIndex) => itemIndex !== index
  )
  applySearch()
}

function searchFilterLabel(filter) {
  const option = datasourceSearchOptions.value.find(
    (item) => item.value === filter.key
  )
  return option?.label || t('lensAdmin.datasourceSearch.all')
}

const SYNC_STATUS_REFRESH_BASE_DELAY_MS = 5000
const SYNC_STATUS_REFRESH_MAX_DURATION_MS = 5 * 60 * 1000

const formatDateTime = useShortDateTime()

const selectedDatasourceLensNode = computed(() =>
  lensnodes.value.find((node) => node.uuid === form.value.lensnode_uuid)
)

function datasourceSyncTags(row) {
  const tags = []
  if (!isDataSourceEnabled(row)) {
    tags.push({
      key: 'disabled',
      label: t('common.status.disabled'),
      class: syncTagClass('disabled')
    })
  }
  if (row.source_type === 'managed_workspace') {
    const availability = datasourceAvailabilityStatus(row.availability_status)
    tags.push({
      key: 'availability',
      label: t(`lensAdmin.availability.${availability}`),
      class: syncTagClass(availability)
    })
    return tags
  }
  if (row.source_type === 'upload') {
    return tags
  }
  if (!isDataSourceEnabled(row)) {
    return tags
  }
  if (isDataSourceSyncing(row)) {
    if (dataSourceProgressPercent(row) === null) {
      tags.push({
        key: 'running',
        label: datasourceProgressStatus(row),
        class: syncTagClass('running')
      })
    }
  } else {
    const scheduleStatus = row.sync_state?.last_status || ''
    const status =
      row.last_error && scheduleStatus !== 'running' ? 'failed' : scheduleStatus
    tags.push({
      key: 'last-status',
      label: formatDatasourceLastSyncStatus(status),
      class: syncTagClass(status || 'not_synced')
    })
  }
  return tags
}

function canRetryCardSync(row) {
  return (
    !isDataSourceSyncing(row) &&
    hasDataSourceSyncFailure(row) &&
    failureCode(row.last_error || row.sync_state?.last_error) !==
      'DATASOURCE_SYNC_CANCELLED'
  )
}

function formatDatasourceLastSyncStatus(status) {
  if (status === 'success') {
    return t('common.status.success')
  }
  if (status === 'failed') {
    return t('common.status.failed')
  }
  return t('lensAdmin.table.notSynced')
}

const knowledgePage = ref(null)
const catalogHeading = ref(null)
let detailTrigger = null
let pendingDetailFocus = ''

function selectDataSource(row, event) {
  pendingDetailFocus = ''
  detailTrigger = event.currentTarget
  selectedDataSource.value = row
  showDatasourceDetailDrawer.value = true
}

function applyDetailSettings(row) {
  if (!pageActive || !row?.uuid || row.uuid !== selectedDataSource.value?.uuid)
    return
  selectedDataSource.value = row
  dataSources.value = dataSources.value.map((source) =>
    source.uuid === row.uuid ? row : source
  )
}

function closeDataSourceDetail() {
  if (detailTrigger && !detailTrigger.isConnected) {
    pendingDetailFocus = detailTrigger.dataset.knowledgeDetailTrigger
  }
  detailTrigger = null
  showDatasourceDetailDrawer.value = false
  void restoreDetailFocus()
}

async function restoreDetailFocus() {
  if (!pendingDetailFocus || loading.value) return
  await nextTick()
  if (!pendingDetailFocus || loading.value || !pageActive) return
  const uuid = pendingDetailFocus
  pendingDetailFocus = ''
  if (showDrawer.value || showDatasourceDetailDrawer.value) return
  const active = document.activeElement
  if (active !== document.body && !active?.closest('.knowledge-detail-drawer'))
    return
  const page = knowledgePage.value
  const trigger = page?.querySelector(
    `[data-knowledge-detail-trigger="${CSS.escape(uuid)}"]`
  )
  ;(trigger || page?.querySelector('h1'))?.focus()
}

watch(loading, (isLoading) => {
  if (!isLoading) void restoreDetailFocus()
})

function formatSourceType(rowOrType) {
  const sourceType =
    typeof rowOrType === 'string' ? rowOrType : rowOrType?.source_type
  const pluginKey = typeof rowOrType === 'string' ? '' : rowOrType?.plugin_key
  if (pluginKey) {
    if (pluginKey === 'file_upload') {
      return t('lensAdmin.datasourceWizard.fileUploadTitle')
    }
    const plugin = plugins.value.find((item) => item.key === pluginKey)
    return pluginDisplayName(plugin, t, te) || pluginKey
  }
  if (isPluginSourceType(sourceType)) {
    const plugin = plugins.value.find(
      (item) => item.key === pluginKeyFromSourceType(sourceType)
    )
    return (
      pluginDisplayName(plugin, t, te) || pluginKeyFromSourceType(sourceType)
    )
  }
  if (isGitSourceType(sourceType)) {
    if (sourceType === 'github') return 'GitHub'
    if (sourceType === 'gitlab') return 'GitLab'
    return 'Git'
  }
  if (sourceType === 'feishu') {
    return t('lensAdmin.datasourceWizard.feishu')
  }
  if (sourceType === 'upload') {
    return t('lensAdmin.datasourceWizard.fileUploadTitle')
  }
  if (sourceType === 'managed_workspace') {
    return t('lensAdmin.datasourceWizard.managedWorkspace')
  }
  return sourceType || emptyValue
}

function isSyncableSourceType(sourceType) {
  return !['managed_workspace', 'upload'].includes(sourceType)
}

function isManualUpload(rowOrType) {
  const sourceType =
    typeof rowOrType === 'string' ? rowOrType : rowOrType?.source_type
  return sourceType === 'upload'
}

function datasourceLensNodeName(row) {
  return row.lensnode_name || row.lensnode?.name || lensNodeName(row.lensnode)
}

function datasourceTaskKind(row) {
  const task = row.current_sync || {}
  const module = String(task.task_module || task.module || '')
  if (module === 'lens_datasource_conversion') return 'processing'
  if (module === 'lens_datasource_upload' || isManualUpload(row)) {
    return 'upload'
  }
  return 'sync'
}

function datasourceProgressStatus(row) {
  const kind = datasourceTaskKind(row)
  if (kind === 'upload') return t('lensAdmin.upload.uploading')
  if (kind === 'processing') return t('lensAdmin.table.processingRunning')
  return t('lensAdmin.table.syncRunning')
}

function localizedTaskProgress(task, fallback = '') {
  return taskProgressMessage(task, t, fallback)
}

function formatTaskBytes(bytes) {
  const value = Number(bytes) || 0
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  if (value < 1024 * 1024 * 1024) {
    return `${(value / (1024 * 1024)).toFixed(1)} MB`
  }
  return `${(value / (1024 * 1024 * 1024)).toFixed(1)} GB`
}

function formatTaskEta(seconds) {
  if (seconds < 60) {
    return t('lensAdmin.taskProgress.eta_seconds', {
      n: Math.max(1, Math.round(seconds))
    })
  }
  if (seconds < 3600) {
    return t('lensAdmin.taskProgress.eta_minutes', {
      n: Math.round(seconds / 60)
    })
  }
  return t('lensAdmin.taskProgress.eta_hours', {
    n: Math.round(seconds / 3600)
  })
}

function uploadProgressText(task) {
  const total = Number(task?.datasource_upload_total) || 0
  if (total <= 0) return ''
  const offset = Math.min(Number(task?.datasource_upload_offset) || 0, total)
  const rawPercent = Number(task?.progress_percent)
  const percent = Number.isFinite(rawPercent)
    ? Math.round(rawPercent)
    : Math.round((offset * 100) / total)
  const params = {
    uploaded: formatTaskBytes(offset),
    total: formatTaskBytes(total),
    percent
  }
  const eta = Number(task?.upload_eta_seconds)
  if (Number.isFinite(eta) && eta > 0) {
    return t('lensAdmin.taskProgress.datasource_upload_progress_eta', {
      ...params,
      eta: formatTaskEta(eta)
    })
  }
  return t('lensAdmin.taskProgress.datasource_upload_progress', params)
}

function datasourceProgressLabel(row) {
  const task = row.current_sync || {}
  const kind = datasourceTaskKind(row)
  if (kind === 'upload') {
    const uploadProgress = uploadProgressText(task)
    if (uploadProgress) {
      return [task.filename, uploadProgress].filter(Boolean).join(' · ')
    }
  }
  const fallback = datasourceProgressStatus(row)
  const counts = task.progress_counts || {}
  const total = Number(counts.total) || 0
  const processed = Number(counts.processed) || 0
  const converted = Number(counts.converted) || 0
  const failed = Number(counts.failed) || 0
  const detail =
    kind === 'processing' && total
      ? t('lensAdmin.table.processingProgress', {
          processed,
          total,
          converted,
          failed
        })
      : ''
  const progress = localizedTaskProgress(task, fallback)
  const parts = []
  if (kind === 'upload' && task.filename) parts.push(task.filename)
  parts.push(detail || progress)
  return parts.join(' · ')
}

function applyCompletedTaskResults(statuses) {
  completedTaskByUuid.value = collectCompletedTaskResults(
    statuses,
    watchedTaskIds,
    completedTaskByUuid.value,
    sessionStartedAt
  )
}

function completedTaskResult(row) {
  return completedTaskByUuid.value[row?.uuid] || null
}

function completedTaskStatusText(task) {
  const status = String(task.status || '').toUpperCase()
  if (status === 'SUCCESS') {
    const module = String(task.task_module || task.module || '')
    if (module === 'lens_datasource_upload') {
      return localizedTaskProgress(
        task,
        t('lensAdmin.taskProgress.datasource_upload_completed')
      )
    }
    if (module === 'lens_datasource_conversion') {
      return t('lensAdmin.taskProgress.datasource_conversion_completed')
    }
    return t('lensAdmin.taskProgress.datasource_sync_completed')
  }
  if (status === 'REVOKED') {
    return t('lensAdmin.taskProgress.datasource_task_cancelled')
  }
  return taskFailureMessage(task.error, t) || t('common.status.failed')
}

function completedTaskLabel(row) {
  const task = completedTaskResult(row)
  if (!task) return ''
  const parts = []
  if (task.filename) parts.push(task.filename)
  parts.push(completedTaskStatusText(task))
  return parts.join(' · ')
}

function completedTaskClass(row) {
  const status = completedTaskResult(row)?.status
  return status === 'SUCCESS' ? 'text-success-700' : 'text-danger-700'
}

function isGitSourceType(sourceType) {
  return ['git', 'github', 'gitlab'].includes(sourceType)
}

function normalizedSourceType(sourceType) {
  if (sourceType === 'plugin:file_upload') return 'upload'
  if (isPluginSourceType(sourceType)) {
    return currentPluginManifest.value?.datasource_source_type || ''
  }
  return isGitSourceType(sourceType) ? 'git' : sourceType
}

function isPluginSourceType(sourceType) {
  return String(sourceType || '').startsWith('plugin:')
}

function pluginKeyFromSourceType(sourceType) {
  return isPluginSourceType(sourceType) ? sourceType.slice(7) : ''
}

function knowledgeSourceIcon(key) {
  if (['github', 'gitlab', 'git'].includes(key)) return GitBranchIcon
  if (key === 'feishu') return FileTextIcon
  if (['file_upload', 'upload', 'managed_workspace'].includes(key))
    return UploadIcon
  return DatabaseIcon
}

function uiSourceTypeFromRow(row) {
  if (isFileUploadDatasource(row)) return 'upload'
  if (row?.plugin_key && row?.connection) {
    return `plugin:${row.plugin_key}`
  }
  if (row?.source_type !== 'git') {
    return row?.source_type || 'feishu'
  }
  const credentialUuid = row?.credential || ''
  const credential = credentials.value.find(
    (item) => item.uuid === credentialUuid
  )
  const provider =
    credential?.provider ||
    row?.credential_provider ||
    row?.credential_detail?.provider
  if (provider === 'gitlab' || provider === 'github') {
    return provider
  }
  const repoUrl = String(
    row?.config?.organization_url || row?.config?.repo_url || ''
  )
  if (repoUrl.includes('github.com')) {
    return 'github'
  }
  if (repoUrl.includes('gitlab')) {
    return 'gitlab'
  }
  return 'github'
}

function lensNodeName(value) {
  const uuid = typeof value === 'object' ? value?.uuid : value
  const found = lensnodes.value.find((lensnode) => lensnode.uuid === uuid)
  return found?.name || uuid || emptyValue
}

function dataSourceConnection(row) {
  const connectionUuid =
    typeof row.connection === 'object' ? row.connection?.uuid : row.connection
  return connections.value.find(
    (connection) => connection.uuid === connectionUuid
  )
}

function connectionName(row) {
  if (row.connection_is_public) return ''
  return (
    row.connection_name ||
    (typeof row.connection === 'object' ? row.connection?.name : '') ||
    dataSourceConnection(row)?.name ||
    ''
  )
}

function dataSourceCardSource(row) {
  const resource = isManualUpload(row)
    ? datasourceLensNodeName(row)
    : dataSourceRepository(row)
  const detail =
    typeof resource === 'string' && resource !== emptyValue
      ? resource
      : connectionName(row)
  return [formatSourceType(row), detail].filter(Boolean).join(' · ')
}

let loadRequestId = 0
let summaryRequest = null

function isPageRequestCurrent(requestId, scope) {
  return (
    pageActive && requestId === loadRequestId && scope === knowledgeScope.value
  )
}

async function refreshKnowledgeSummary(requestId, scope, syncChanged = false) {
  if (!syncChanged && summaryRequest?.requestId === requestId) return
  const previous = summaryRequest
  const request = { requestId, controller: new AbortController() }
  summaryRequest = request
  previous?.controller.abort()
  const isCurrent = () =>
    summaryRequest === request && isPageRequestCurrent(requestId, scope)
  try {
    const summary = await getDataSourceSummary({
      signal: request.controller.signal
    })
    if (!isCurrent()) return
    knowledgeSummary.value = summary
    summaryUnavailable.value = false
  } catch {
    if (isCurrent()) summaryUnavailable.value = true
  } finally {
    if (isCurrent()) updateDynamicRefresh()
    if (summaryRequest === request) summaryRequest = null
  }
}

async function load() {
  const requestId = ++loadRequestId
  const scope = knowledgeScope.value
  selectedSourceIds.value = []
  stopDynamicRefresh()
  loading.value = true
  formError.value = ''
  void refreshKnowledgeSummary(requestId, scope)
  try {
    const [
      dataSourceRows,
      lensnodeRows,
      credentialRows,
      connectionRows,
      installedPlugins,
      llmConfigRows
    ] = await Promise.all([
      listDataSources(datasourceListParams()),
      listLensNodes(),
      listCredentials(),
      listConnections(),
      listPlugins(),
      llmAdminApi.getLLMConfigAll({ scope: 'global' }).catch(() => [])
    ])
    const nextPlugins = normalizeList(installedPlugins)
    const manifests = await Promise.all(
      nextPlugins.map((plugin) => getPluginManifest(plugin.key))
    )
    if (!isPageRequestCurrent(requestId, scope)) return
    const icons = await loadPluginIcons(nextPlugins)
    if (!isPageRequestCurrent(requestId, scope)) {
      Object.values(icons).forEach((url) => url && URL.revokeObjectURL(url))
      return
    }
    applyDataSourceRows(dataSourceRows, { selectFallback: true })
    lensnodes.value = normalizeList(lensnodeRows)
    credentials.value = normalizeList(credentialRows)
    connections.value = normalizeList(connectionRows)
    plugins.value = nextPlugins
    pluginManifests.value = Object.fromEntries(
      manifests.map((manifest) => [manifest.key, manifest])
    )
    revokePluginIconUrls()
    pluginIconUrls.value = icons
    llmConfigOptions.value = normalizeList(llmConfigRows)
    if (!knowledgeViewInitialized) {
      knowledgeView.value =
        totalDataSources.value || knowledgeFiltersActive.value
          ? 'mine'
          : 'catalog'
      knowledgeViewInitialized = true
    }
    loadError.value = false
  } catch {
    if (!isPageRequestCurrent(requestId, scope)) return
    loadError.value = true
  } finally {
    if (isPageRequestCurrent(requestId, scope)) {
      loading.value = false
      updateDynamicRefresh()
    }
  }
}

async function loadPluginIcons(installedPlugins) {
  const entries = await Promise.all(
    installedPlugins.map(async (plugin) => {
      if (!plugin.icon_url) return [plugin.key, '']
      try {
        const blob = await getPluginIcon(plugin.key)
        return [plugin.key, URL.createObjectURL(blob)]
      } catch {
        return [plugin.key, '']
      }
    })
  )
  return Object.fromEntries(entries)
}

function revokePluginIconUrls() {
  Object.values(pluginIconUrls.value).forEach((url) => {
    if (url) URL.revokeObjectURL(url)
  })
  pluginIconUrls.value = {}
}

function applyDataSourceRows(rows, options = {}) {
  const payload = rows && typeof rows === 'object' ? rows : {}
  dataSources.value = Array.isArray(payload.results)
    ? payload.results
    : normalizeList(rows)
  totalDataSources.value =
    typeof payload.count === 'number' ? payload.count : dataSources.value.length
  const selectedUuid = selectedDataSource.value?.uuid
  const existing = dataSources.value.find((row) => row.uuid === selectedUuid)
  if (existing) {
    selectedDataSource.value = existing
    return
  }
  if (options.selectFallback) {
    selectedDataSource.value = dataSources.value[0] || null
  }
}

async function refreshDataSourceRows() {
  dynamicRefreshTimer.value = null
  if (!shouldRefreshDataSources() || dynamicRefreshInFlight.value) {
    if (!shouldRefreshDataSources()) {
      stopDynamicRefresh()
    }
    return
  }
  const requestId = loadRequestId
  const scope = knowledgeScope.value
  if (!hasRunningDataSourceSync()) {
    void refreshKnowledgeSummary(requestId, scope)
    dynamicRefreshDelay.value = nextSyncStatusRefreshDelay(
      dynamicRefreshDelay.value,
      false
    )
    updateDynamicRefresh()
    return
  }
  let changed = false
  dynamicRefreshInFlight.value = true
  try {
    const statuses = await listDataSourceSyncStatuses(
      dataSources.value.map((row) => row.uuid)
    )
    if (!isPageRequestCurrent(requestId, scope)) return
    const snapshot = JSON.stringify(statuses)
    changed = snapshot !== dynamicRefreshSnapshot.value
    dynamicRefreshSnapshot.value = snapshot
    dynamicRefreshDelay.value = nextSyncStatusRefreshDelay(
      dynamicRefreshDelay.value,
      changed
    )
    dataSources.value = mergeDataSourceSyncStatuses(dataSources.value, statuses)
    applyCompletedTaskResults(statuses)
    if (
      failedOnly.value &&
      dataSources.value.some((row) => !hasDataSourceSyncFailure(row))
    ) {
      if (currentPage.value > 1) {
        const firstPage = await listDataSources({
          ...datasourceListParams(),
          page: 1,
          page_size: 1
        })
        if (!isPageRequestCurrent(requestId, scope)) return
        if (typeof firstPage.count === 'number') {
          currentPage.value = Math.min(
            currentPage.value,
            Math.max(1, Math.ceil(firstPage.count / pageSize.value))
          )
        }
      }
      await load()
      return
    }
    const selectedUuid = selectedDataSource.value?.uuid
    selectedDataSource.value =
      dataSources.value.find((row) => row.uuid === selectedUuid) ||
      selectedDataSource.value
  } catch {
    if (!isPageRequestCurrent(requestId, scope)) return
    dynamicRefreshDelay.value = nextSyncStatusRefreshDelay(
      dynamicRefreshDelay.value,
      false
    )
    // Silent refresh should not interrupt the datasource management workflow.
  } finally {
    dynamicRefreshInFlight.value = false
    if (
      isPageRequestCurrent(requestId, scope) &&
      (changed || summaryUnavailable.value)
    ) {
      void refreshKnowledgeSummary(requestId, scope, changed)
    }
    updateDynamicRefresh()
  }
}

function startDynamicRefresh() {
  if (!shouldRefreshDataSources() || document.visibilityState === 'hidden') {
    stopDynamicRefresh()
    return
  }
  if (dynamicRefreshTimer.value) {
    return
  }
  if (!dynamicRefreshStartedAt.value) {
    dynamicRefreshStartedAt.value = Date.now()
    dynamicRefreshDelay.value = SYNC_STATUS_REFRESH_BASE_DELAY_MS
    dynamicRefreshSnapshot.value = ''
  }
  if (
    Date.now() - dynamicRefreshStartedAt.value >=
    SYNC_STATUS_REFRESH_MAX_DURATION_MS
  ) {
    stopDynamicRefresh()
    return
  }
  dynamicRefreshTimer.value = window.setTimeout(
    refreshDataSourceRows,
    dynamicRefreshDelay.value
  )
}

function stopDynamicRefresh() {
  if (dynamicRefreshTimer.value) {
    window.clearTimeout(dynamicRefreshTimer.value)
    dynamicRefreshTimer.value = null
  }
  dynamicRefreshStartedAt.value = 0
  dynamicRefreshDelay.value = SYNC_STATUS_REFRESH_BASE_DELAY_MS
  dynamicRefreshSnapshot.value = ''
}

function hasRunningDataSourceSync() {
  return dataSources.value.some((row) => isDataSourceSyncing(row))
}

function isCurrentDataSourcePage() {
  return route.name === 'LensDataSources'
}

function shouldRefreshDataSources() {
  return (
    pageActive &&
    !loading.value &&
    !loadError.value &&
    isCurrentDataSourcePage() &&
    (hasRunningDataSourceSync() || summaryUnavailable.value)
  )
}

function updateDynamicRefresh() {
  if (shouldRefreshDataSources()) {
    startDynamicRefresh()
  } else {
    stopDynamicRefresh()
  }
}

function handleVisibilityChange() {
  if (document.visibilityState === 'hidden') {
    stopDynamicRefresh()
    return
  }
  updateDynamicRefresh()
}

function startSource(plugin) {
  if (loading.value || saving.value) return
  startCreate(`plugin:${plugin.key}`)
}

function startCreate(preselectedSource = '') {
  createdUuids = []
  feishuValidation.reset()
  showDatasourceDetailDrawer.value = false
  mode.value = 'create'
  formError.value = ''
  datasourceConfig.value = {}
  datasourcePathResult.value = null
  datasourceConnectionResult.value = null
  pendingUploadFiles.value = []
  uploadBaselineNames.value = []
  syncIntervalSeconds.value = 86400
  form.value = defaultForm(preselectedSource)
  formBaseline = drawerSnapshot()
  showDrawer.value = true
}

async function startEdit(row) {
  feishuValidation.reset()
  showDatasourceDetailDrawer.value = false
  mode.value = 'edit'
  formError.value = ''
  datasourceConfig.value = { ...(row.config || {}) }
  datasourcePathResult.value = null
  syncIntervalSeconds.value = row.sync_policy?.interval_seconds || 86400
  form.value = formFromRow(row)
  pendingUploadFiles.value = []
  uploadBaselineNames.value = []
  if (isFileUploadDatasource(row) && row.uuid) {
    try {
      const tasks = await listDataSourceSyncTasks(row.uuid)
      const latestFiles = latestUploadTasksByFilename(tasks)
      uploadBaselineNames.value = [...latestFiles.keys()]
      pendingUploadFiles.value = [...latestFiles.entries()].map(
        ([name, task]) => ({
          name,
          size: Number(task.metadata?.byte_size) || 0,
          lastModified: 0,
          existing: true
        })
      )
    } catch {
      // Keep the editor usable when task history is unavailable.
    }
  }
  datasourceConnectionResult.value = cachedDatasourceConnectionResult(row)
  formBaseline = drawerSnapshot()
  showDrawer.value = true
}

function drawerSnapshot() {
  return JSON.stringify({
    form: form.value,
    config: datasourceConfig.value,
    syncInterval: syncIntervalSeconds.value,
    syncMode: syncPolicyMode.value,
    cron: syncCron.value,
    timezone: syncTimezone.value,
    files: pendingUploadFiles.value.map(({ name, size, lastModified }) => [
      name,
      size,
      lastModified
    ])
  })
}

function requestCloseDrawer() {
  if (saving.value || connectionEditorOpen.value) return
  if (drawerSnapshot() !== formBaseline) {
    discardConfirmOpen.value = true
    return
  }
  closeDrawer()
}

function closeDrawer() {
  discardConfirmOpen.value = false
  createdUuids = []
  feishuValidation.reset()
  datasourceConnectionRequestId++
  testingDatasourceConnection.value = false
  showDrawer.value = false
  form.value = {}
  formError.value = ''
  datasourcePathResult.value = null
  pendingUploadFiles.value = []
  uploadBaselineNames.value = []
  datasourceConnectionResult.value = null
  resetDatasourceSyncPolicy()
}

function openConnectionEditor() {
  if (saving.value || !showDrawer.value || !form.value.plugin_key) return
  connectionEditorOpen.value = true
}

async function refreshConnections() {
  try {
    connections.value = normalizeList(await listConnections())
    return true
  } catch (error) {
    showError(t('lensAdmin.messages.loadFailed'))
    return false
  }
}

async function connectionSaved({ uuid, plugin_key: pluginKey }) {
  const draft = form.value
  const previousSelection = form.value.connection_uuid
  connectionEditorOpen.value = false
  emit('connection-saved')
  if (!(await refreshConnections())) return
  const connection = connections.value.find(
    (row) =>
      row.uuid === uuid &&
      row.plugin_key === pluginKey &&
      row.status === 'active'
  )
  if (
    !connection ||
    !showDrawer.value ||
    saving.value ||
    form.value !== draft ||
    form.value.plugin_key !== pluginKey ||
    form.value.connection_uuid !== previousSelection
  )
    return
  form.value.connection_uuid = connection.uuid
  form.value.public_endpoint = ''
  resetDatasourceConnectionResult()
  await nextTick()
  await testDatasourceConnection({ automatic: true })
}

function defaultForm(preselectedSource) {
  const defaultPluginKey = datasourcePlugins.value[0]?.key
  const setupSource = defaultPluginKey ? `plugin:${defaultPluginKey}` : 'gitlab'
  const seed = {
    name: '',
    source_type:
      preselectedSource ||
      (props.embedded && !props.fromAssistant ? setupSource : ''),
    lensnode_uuid: '',
    workspace_relative_path: '',
    target_path: '',
    credential_uuid: '',
    credential_configured: false,
    connection_uuid: '',
    plugin_key: '',
    conversion_document: true,
    conversion_document_model_ref: '',
    conversion_image: false,
    conversion_embedded_image: false,
    conversion_vision_model_ref: '',
    conversion_max_images: 100,
    conversion_max_file_size_mb: 100,
    conversion_max_pages: 500,
    conversion_pdf_extract_images: true,
    conversion_pdf_extract_images_on_text_pages: false,
    conversion_pdf_render_scanned_pages: false,
    conversion_pdf_max_pages: 30,
    conversion_pdf_max_images_per_page: 3,
    conversion_pdf_render_dpi: 144,
    conversion_pdf_min_text_chars: 30,
    conversion_pdf_min_image_area_ratio: 0.08,
    status: 'active'
  }
  handleDatasourceTypeChange(seed)
  return seed
}

function formFromRow(row) {
  const lensnodeUuid = row.lensnode?.uuid || row.lensnode || ''
  datasourceConfig.value = datasourceConfigFromRow(row)
  hydrateDatasourceSyncPolicy(row.sync_policy || {})
  return {
    uuid: row.uuid,
    name: row.name || '',
    source_type: uiSourceTypeFromRow(row),
    lensnode_uuid: lensnodeUuid,
    workspace_relative_path: workspaceRelativePath(
      row.target_path || '',
      lensnodeUuid
    ),
    target_path: row.target_path || '',
    credential_uuid: row.credential || '',
    credential_configured: !!row.credential_configured,
    connection_uuid: row.connection_is_public ? '' : row.connection || '',
    public_endpoint: row.connection_is_public ? row.connection_endpoint : '',
    plugin_key: row.plugin_key || '',
    conversion_document: row.sync_policy?.conversion?.document !== false,
    conversion_document_model_ref:
      row.sync_policy?.conversion?.document_model_ref || '',
    conversion_image: row.sync_policy?.conversion?.image === true,
    conversion_embedded_image:
      row.sync_policy?.conversion?.embedded_image === true,
    conversion_vision_model_ref:
      row.sync_policy?.conversion?.vision_model_ref || '',
    conversion_max_images:
      Number(row.sync_policy?.conversion?.max_images) || 100,
    conversion_max_file_size_mb:
      Number(row.sync_policy?.conversion?.max_file_size_mb) || 100,
    conversion_max_pages: Number(row.sync_policy?.conversion?.max_pages) || 500,
    conversion_pdf_extract_images:
      row.sync_policy?.conversion?.pdf_extract_images !== false,
    conversion_pdf_extract_images_on_text_pages:
      row.sync_policy?.conversion?.pdf_extract_images_on_text_pages === true,
    conversion_pdf_render_scanned_pages:
      row.sync_policy?.conversion?.pdf_render_scanned_pages === true,
    conversion_pdf_max_pages:
      Number(row.sync_policy?.conversion?.pdf_max_pages) || 30,
    conversion_pdf_max_images_per_page:
      Number(row.sync_policy?.conversion?.pdf_max_images_per_page) || 3,
    conversion_pdf_render_dpi:
      Number(row.sync_policy?.conversion?.pdf_render_dpi) || 144,
    conversion_pdf_min_text_chars:
      Number(row.sync_policy?.conversion?.pdf_min_text_chars) || 30,
    conversion_pdf_min_image_area_ratio:
      Number(row.sync_policy?.conversion?.pdf_min_image_area_ratio) || 0.08,
    status: row.status || 'active'
  }
}

function datasourceConfigFromRow(row) {
  if (row.plugin_key && row.connection) {
    const config = { ...(row.datasource_config || {}) }
    if (
      row.plugin_key === 'github' &&
      config.repository &&
      !Array.isArray(config.repositories)
    ) {
      config.repositories = [config.repository]
      delete config.repository
    }
    if (
      row.plugin_key === 'gitlab' &&
      config.project &&
      !Array.isArray(config.projects)
    ) {
      config.projects = [config.project]
      delete config.project
    }
    return config
  }
  if (row.source_type === 'feishu') {
    return {
      ...(row.config || {}),
      sync_mode: row.config?.sync_mode || 'drive_folder',
      doc_ids_text: (row.config?.doc_ids || []).join(','),
      recursive: row.config?.recursive !== false,
      max_depth: row.config?.max_depth || 10,
      feishu_incremental: row.config?.feishu_incremental !== false,
      feishu_delete_missing: row.config?.feishu_delete_missing === true
    }
  }
  const config = { ...(row.config || {}) }
  delete config.access_token
  if (Array.isArray(config.repositories)) {
    config.git_repositories = config.repositories.map((repo) => ({
      ...repo,
      branches: repo.branch ? [repo.branch] : [],
      branch: repo.branch || '',
      selected: true
    }))
  }
  return config
}

function cachedDatasourceConnectionResult(row) {
  if (row.plugin_key && row.connection) {
    return null
  }
  const config = datasourceConfig.value || {}
  if (row.source_type === 'git' && Array.isArray(config.git_repositories)) {
    return {
      status: 'success',
      details: {
        scope: 'organization',
        organization_url: config.organization_url || config.repo_url || '',
        repositories: config.git_repositories
      }
    }
  }
  if (row.source_type === 'git' && config.branch) {
    return {
      status: 'success',
      details: {
        branch: config.branch,
        branches: [config.branch]
      }
    }
  }
  if (row.source_type === 'feishu') {
    return {
      status: 'success',
      details: {}
    }
  }
  return null
}

function handleDatasourceTypeChange(seed = null) {
  datasourcePathResult.value = null
  datasourceConnectionResult.value = null
  resetDatasourceSyncPolicy()
  if (!seed) {
    form.value.credential_uuid = ''
    form.value.connection_uuid = ''
    form.value.public_endpoint = ''
    form.value.plugin_key = ''
  }
  const sourceType = seed?.source_type ?? form.value.source_type
  const strategy = datasourceTypeStrategies.find((item) =>
    item.matches(sourceType)
  )
  datasourceConfig.value = strategy?.config(sourceType) || {}
  strategy?.apply?.(sourceType, seed)
}

const datasourceTypeStrategies = [
  {
    matches: isPluginSourceType,
    config: (sourceType) => {
      const pluginKey = pluginKeyFromSourceType(sourceType)
      return datasourceSchemaDefaults(
        pluginManifests.value[pluginKey]?.datasource_schema
      )
    },
    apply: (sourceType, seed) => {
      const pluginKey = pluginKeyFromSourceType(sourceType)
      if (seed) seed.plugin_key = pluginKey
      else form.value.plugin_key = pluginKey
    }
  },
  {
    matches: isGitSourceType,
    config: () => ({ repo_url: '', branch: '', auth_scheme: 'token' })
  },
  {
    matches: (sourceType) => sourceType === 'feishu',
    config: () => ({
      sync_mode: 'drive_folder',
      document_url: '',
      doc_ids_text: '',
      folder_url: '',
      folder_token: '',
      recursive: true,
      max_depth: 10,
      feishu_incremental: true,
      feishu_delete_missing: false
    })
  }
]

function resetDatasourceSyncPolicy() {
  syncPolicyMode.value = 'interval'
  syncIntervalSeconds.value = 86400
  syncCron.value = '0 2 * * *'
  syncTimezone.value = 'Asia/Shanghai'
}

function hydrateDatasourceSyncPolicy(syncPolicy) {
  if (syncPolicy.mode === 'manual') {
    syncPolicyMode.value = 'manual'
    return
  }
  if ((syncPolicy.mode || 'interval') === 'crontab') {
    syncPolicyMode.value = 'crontab'
    syncCron.value = syncPolicy.cron || '0 2 * * *'
    syncTimezone.value = syncPolicy.timezone || 'Asia/Shanghai'
    return
  }
  syncPolicyMode.value = 'interval'
  syncIntervalSeconds.value = Number(syncPolicy.interval_seconds) || 86400
  syncCron.value = '0 2 * * *'
  syncTimezone.value = 'Asia/Shanghai'
}

async function save(advance = false) {
  if (saving.value) return
  saving.value = true
  formError.value = ''
  const isFileUpload = isFileUploadDatasource(form.value)
  const filesToUpload = isFileUpload
    ? pendingUploadFiles.value.filter((file) => !file.existing)
    : []
  const showSaveError = (message) => {
    formError.value = message
    showError(message)
  }
  try {
    if (filesToUpload.length) {
      if (form.value.status === 'disabled') {
        showSaveError(() => t('lensAdmin.messages.uploadPaused'))
        return
      }
      const limits = await getDataSourceUploadLimits()
      for (const file of filesToUpload) {
        if (!isSupportedUploadFile(file.name)) {
          showSaveError(() => t('lensAdmin.messages.uploadUnsupportedType'))
          return
        }
        if (file.size > limits.max_bytes) {
          showSaveError(() =>
            t('lensAdmin.messages.uploadTooLarge', {
              size: limits.max_bytes / (1024 * 1024)
            })
          )
          return
        }
      }
    }
    if (
      !isFileUpload &&
      form.value.source_type !== 'managed_workspace' &&
      !canSaveDatasource()
    ) {
      showSaveError(() => t('lensAdmin.datasourceWizard.connectionRequired'))
      return
    }
    let uuid = form.value.uuid
    if (mode.value === 'create') {
      const payloads = await buildCreatePayloads()
      if (!payloads.length) {
        showSaveError(() =>
          t('lensAdmin.datasourceWizard.gitRepositoryRequired')
        )
        return
      }
      for (const payload of payloads) {
        const created = await createDataSource(payload)
        if (created.uuid) createdUuids.push(created.uuid)
        if (isFileUpload) {
          uuid = created.uuid
          form.value.uuid = uuid
          mode.value = 'edit'
        }
      }
    } else {
      const payload = buildPayload()
      await updateDataSource(uuid, payload)
    }
    if (filesToUpload.length) {
      showInfo(t('lensAdmin.upload.uploading'))
      await uploadDataSourceFile(uuid, filesToUpload)
      for (const file of filesToUpload) file.existing = true
      showSuccess(t('lensAdmin.messages.uploadStarted'))
    }
    if (isFileUpload) {
      const currentNames = new Set(
        pendingUploadFiles.value.map((file) => file.name)
      )
      for (const name of uploadBaselineNames.value) {
        if (!currentNames.has(name)) await deleteDataSourceUpload(uuid, name)
      }
    }
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    if (props.embedded) emit('saved', { advance, createdUuids })
    closeDrawer()
    if (!props.fromAssistant) await load()
  } catch (error) {
    const plugin = form.value.plugin_key
    showSaveError(() => {
      const fallback = t('lensAdmin.messages.saveFailed')
      if (filesToUpload.length)
        return datasourceUploadErrorMessage(error, fallback, t)
      const message = datasourceOperationErrorMessage(error, fallback, t)
      return ['github', 'gitlab', 'feishu'].includes(plugin)
        ? datasourceAccessMessage(error?.response?.data, plugin, t, message)
        : message
    })
  } finally {
    saving.value = false
  }
}

function buildPayload() {
  const sourceType = normalizedSourceType(form.value.source_type)
  const managedWorkspace = sourceType === 'managed_workspace'
  const conversionOnlyPolicy = ['managed_workspace', 'upload'].includes(
    sourceType
  )
  const payload = {
    name: form.value.name,
    source_type: sourceType,
    config: managedWorkspace ? {} : buildDatasourceConfig(),
    sync_policy: conversionOnlyPolicy
      ? buildDatasourceConversionPolicy()
      : buildDatasourceSyncPolicy(),
    status: form.value.status || 'active',
    credential_uuid: shouldUseDatasourceCredential()
      ? form.value.credential_uuid
      : null
  }
  if (isPluginSourceType(form.value.source_type)) {
    payload.plugin_key = form.value.plugin_key
    payload.connection_uuid = form.value.connection_uuid
    payload.datasource_config = buildPluginDatasourceConfig()
    if (['github', 'gitlab'].includes(form.value.plugin_key)) {
      payload.connection_uuid = form.value.connection_uuid || null
      if (!form.value.connection_uuid) {
        payload.public_endpoint =
          datasourceConnectionResult.value?.details?.endpoint ||
          form.value.public_endpoint ||
          ''
      }
    }
    payload.config = {}
    payload.credential_uuid = null
  } else {
    payload.connection_uuid = null
    payload.plugin_key = ''
    payload.datasource_config = {}
  }
  if (sourceType === 'upload') {
    payload.plugin_key = 'file_upload'
    payload.connection_uuid = null
    payload.datasource_config = {}
    payload.config = {}
    payload.credential_uuid = null
    if (form.value.lensnode_uuid) {
      payload.lensnode_uuid = form.value.lensnode_uuid
    }
  }
  return payload
}

function buildPluginDatasourceConfig() {
  const config = datasourceConfig.value || {}
  const properties =
    currentPluginManifest.value?.datasource_schema?.properties || {}
  return Object.fromEntries(
    Object.entries(properties)
      .map(([key, field]) => [
        key,
        normalizePluginDatasourceField(field, config[key])
      ])
      .filter(([, value]) => hasDatasourceFieldValue(value))
  )
}

function normalizePluginDatasourceField(field, value) {
  if (field?.type !== 'array' || !Array.isArray(value)) return value
  return value.map((item) => String(item ?? '').trim()).filter(Boolean)
}

function datasourceSchemaDefaults(schema) {
  return Object.fromEntries(
    Object.entries(schema?.properties || {}).map(([key, field]) => [
      key,
      field.default ?? (field.type === 'array' ? [] : '')
    ])
  )
}

function hasDatasourceFieldValue(value) {
  if (Array.isArray(value)) return value.length > 0
  if (typeof value === 'string') return value.trim().length > 0
  return value !== null && value !== undefined && value !== ''
}

async function buildCreatePayloads() {
  if (!isGitOrganizationCreateMode()) {
    return [buildPayload()]
  }
  const repositories = buildSelectedGitRepositoryPayloads()
  if (!repositories.length) return []
  return [
    {
      ...buildPayload(),
      config: {
        ...buildDatasourceConfig(),
        scope_type: 'organization',
        organization_url:
          datasourceConfig.value.organization_url ||
          datasourceConfig.value.repo_url,
        repositories
      }
    }
  ]
}

function buildDatasourceConfig() {
  if (isPluginSourceType(form.value.source_type)) {
    return {}
  }
  const config = { ...datasourceConfig.value }
  if (isGitSourceType(form.value.source_type)) {
    if (Array.isArray(config.git_repositories)) {
      config.scope_type = 'organization'
      config.organization_url = config.organization_url || config.repo_url
      config.repositories = buildSelectedGitRepositoryPayloads()
      delete config.git_repositories
      delete config.branch
    } else if (!Array.isArray(config.repositories)) {
      delete config.git_repositories
      delete config.organization_url
    }
  }
  if (form.value.source_type === 'feishu') {
    config.doc_ids = String(config.doc_ids_text || '')
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean)
    delete config.doc_ids_text
    if (config.sync_mode !== 'drive_folder') {
      delete config.folder_url
      delete config.folder_token
      delete config.recursive
      delete config.max_depth
      delete config.feishu_incremental
      delete config.feishu_delete_missing
    } else {
      delete config.document_url
      delete config.doc_ids
      config.feishu_incremental = config.feishu_incremental !== false
      config.feishu_delete_missing = config.feishu_delete_missing === true
    }
    delete config.app_token
    delete config.app_id
    delete config.app_secret
  }
  return config
}

function buildDatasourceConversion() {
  const conversion = {
    document: form.value.conversion_document === true,
    image: form.value.conversion_image === true,
    embedded_image:
      form.value.conversion_document === true &&
      form.value.conversion_embedded_image === true,
    max_images: Math.max(1, Number(form.value.conversion_max_images) || 100),
    max_file_size_mb: Math.max(
      1,
      Number(form.value.conversion_max_file_size_mb) || 100
    ),
    max_pages: Math.max(1, Number(form.value.conversion_max_pages) || 500),
    pdf_extract_images: form.value.conversion_pdf_extract_images !== false,
    pdf_extract_images_on_text_pages:
      form.value.conversion_pdf_extract_images_on_text_pages === true,
    pdf_render_scanned_pages:
      form.value.conversion_pdf_render_scanned_pages === true,
    pdf_max_pages: Math.max(
      1,
      Number(form.value.conversion_pdf_max_pages) || 30
    ),
    pdf_max_images_per_page: Math.max(
      1,
      Number(form.value.conversion_pdf_max_images_per_page) || 3
    ),
    pdf_render_dpi: Math.max(
      1,
      Number(form.value.conversion_pdf_render_dpi) || 144
    ),
    pdf_min_text_chars: Math.max(
      1,
      Number(form.value.conversion_pdf_min_text_chars) || 30
    ),
    pdf_min_image_area_ratio: Math.max(
      0.01,
      Math.min(
        1,
        Number(form.value.conversion_pdf_min_image_area_ratio) || 0.08
      )
    )
  }
  if (conversion.document && form.value.conversion_document_model_ref) {
    conversion.document_model_ref = form.value.conversion_document_model_ref
  }
  if (conversion.image && form.value.conversion_vision_model_ref) {
    conversion.vision_model_ref = form.value.conversion_vision_model_ref
  }
  return conversion
}

function buildDatasourceConversionPolicy() {
  return { conversion: buildDatasourceConversion() }
}

function buildDatasourceSyncPolicy() {
  const conversion = buildDatasourceConversion()
  if (syncPolicyMode.value === 'manual') return { mode: 'manual', conversion }
  if (syncPolicyMode.value === 'crontab') {
    return {
      mode: 'crontab',
      cron: String(syncCron.value || '').trim(),
      timezone: String(syncTimezone.value || '').trim() || 'UTC',
      conversion
    }
  }
  return {
    mode: 'interval',
    interval_seconds: Math.max(600, Number(syncIntervalSeconds.value) || 86400),
    conversion
  }
}

function datasourceTargetPath() {
  const relative = String(form.value.workspace_relative_path || '').trim()
  const workspace = datasourceWorkspaceRoot()
  return relative ? `${workspace}/${relative}` : ''
}

function workspaceRelativePath(targetPath, lensnodeUuid = null) {
  const value = String(targetPath || '').trim()
  const workspace = datasourceWorkspaceRoot(lensnodeUuid)
  if (value.startsWith(`${workspace}/`)) {
    return value.slice(workspace.length + 1)
  }
  return value
}

function datasourceWorkspaceRoot(lensnodeUuid = null) {
  const lensnode = lensnodeUuid
    ? lensnodes.value.find((node) => node.uuid === lensnodeUuid)
    : selectedDatasourceLensNode.value
  return String(lensnode?.workspace_path || '/workspace').replace(/\/+$/, '')
}

async function checkDatasourcePath() {
  if (!form.value.lensnode_uuid || !form.value.workspace_relative_path) return
  checkingDatasourcePath.value = true
  datasourcePathResult.value = null
  try {
    const result = await checkLensNodeDataSourcePath(form.value.lensnode_uuid, {
      datasource_uuid: form.value.uuid || null,
      target_path: datasourceTargetPath(),
      source_type: normalizedSourceType(form.value.source_type),
      config: buildDatasourcePathCheckConfig()
    })
    datasourcePathResult.value = result
  } catch (error) {
    datasourcePathResult.value = {
      status: 'blocked',
      code: lensRequestErrorCode(error)
    }
  } finally {
    checkingDatasourcePath.value = false
  }
}

function buildDatasourcePathCheckConfig() {
  if (
    isPluginSourceType(form.value.source_type) &&
    normalizedSourceType(form.value.source_type) === 'git'
  ) {
    const connection = connections.value.find(
      (item) => item.uuid === form.value.connection_uuid
    )
    return buildPluginGitPathCheckConfig({
      pluginKey: form.value.plugin_key,
      endpoint: connection?.endpoint,
      datasourceConfig:
        datasourceConnectionResult.value?.details?.normalizedConfig ||
        buildPluginDatasourceConfig()
    })
  }
  const config = buildDatasourceConfig()
  if (isGitOrganizationSelectionMode()) {
    config.git_organization_parent = true
  }
  return config
}

function canSaveDatasource() {
  if (datasourceConnectionResult.value?.status !== 'success') {
    return false
  }
  if (isGitOrganizationSelectionMode()) {
    return selectedGitOrganizationRepositories().length > 0
  }
  return true
}

function resetDatasourceConnectionResult() {
  datasourceConnectionRequestId++
  testingDatasourceConnection.value = false
  if (
    isPluginSourceType(form.value.source_type) &&
    form.value.plugin_key === 'feishu' &&
    showDrawer.value
  ) {
    validateFeishuResources()
    return
  }
  feishuValidation.reset()
  if (['github', 'gitlab'].includes(form.value.plugin_key)) {
    datasourceConnectionResult.value = {
      status: 'unchecked',
      details: {
        next_cursor:
          datasourceConnectionResult.value?.details?.connection_uuid ===
          form.value.connection_uuid
            ? datasourceConnectionResult.value?.details?.next_cursor || ''
            : '',
        resources:
          datasourceConnectionResult.value?.details?.connection_uuid ===
          form.value.connection_uuid
            ? datasourceConnectionResult.value?.details?.resources || {}
            : {},
        connection_uuid: form.value.connection_uuid
      }
    }
    datasourceConnectionBaseSignature.value = ''
    return
  }
  if (suppressDatasourceConnectionReset.value) {
    suppressDatasourceConnectionReset.value = false
    return
  }
  if (
    isPluginSourceType(form.value.source_type) &&
    datasourceConnectionResult.value?.status === 'success' &&
    datasourceConnectionResult.value?.details?.connection_uuid ===
      form.value.connection_uuid
  ) {
    if (
      form.value.plugin_key === 'feishu' &&
      datasourceConnectionSignature(true) !==
        datasourceConnectionBaseSignature.value
    ) {
      datasourceConnectionResult.value = null
      datasourceConnectionBaseSignature.value = ''
      return
    }
    return
  }
  if (shouldKeepGitBranchConnectionResult()) {
    datasourceConnectionResult.value = {
      ...datasourceConnectionResult.value,
      details: {
        ...(datasourceConnectionResult.value?.details || {}),
        branch: datasourceConfig.value.branch
      }
    }
    return
  }
  datasourceConnectionResult.value = null
  datasourceConnectionBaseSignature.value = ''
}

function validateFeishuResources() {
  const connectionUuid = form.value.connection_uuid
  const config = buildPluginDatasourceConfig()
  feishuValidation.update(
    connectionUuid,
    datasourceConfig.value.resource_urls,
    (url) =>
      validateConnectionDatasource(connectionUuid, {
        datasource_config: { ...config, resource_urls: [url] }
      })
  )
}

async function loadMorePluginRepositories() {
  const connectionUuid = form.value.connection_uuid
  const key = form.value.plugin_key === 'github' ? 'repositories' : 'projects'
  const connection = connections.value.find(
    (item) => item.uuid === connectionUuid
  )
  const cursor = datasourceConnectionResult.value?.details?.next_cursor
  if (
    !['github', 'gitlab'].includes(form.value.plugin_key) ||
    !connection?.allowed_scope?.[key]?.includes('*') ||
    !cursor ||
    loadingMorePluginRepositories.value ||
    testingDatasourceConnection.value
  )
    return
  const requestId = datasourceConnectionRequestId
  loadingMorePluginRepositories.value = true
  try {
    const result = await getConnectionResourceCandidates(connectionUuid, {
      cursor,
      limit: 100
    })
    if (
      requestId !== datasourceConnectionRequestId ||
      connectionUuid !== form.value.connection_uuid
    )
      return
    const current = datasourceConnectionResult.value
    const resources = current?.details?.resources || {}
    const items = new Map(
      [
        ...(resources[key]?.items || []),
        ...(result.resources?.[key]?.items || [])
      ].map((item) => [item.value, item])
    )
    datasourceConnectionResult.value = {
      ...current,
      details: {
        ...current.details,
        resources: { ...resources, [key]: { items: [...items.values()] } },
        next_cursor: result.next_cursor || ''
      }
    }
  } catch (error) {
    if (requestId === datasourceConnectionRequestId) {
      showError(t('lensAdmin.messages.loadFailed'))
    }
  } finally {
    loadingMorePluginRepositories.value = false
  }
}

async function testDatasourceConnection({ automatic = false } = {}) {
  if (
    automatic &&
    ['github', 'gitlab'].includes(form.value.plugin_key) &&
    datasourceConnectionResult.value?.status === 'success' &&
    datasourceConnectionBaseSignature.value === datasourceConnectionSignature()
  ) {
    return
  }
  if (
    isPluginSourceType(form.value.source_type) &&
    form.value.plugin_key === 'feishu'
  ) {
    validateFeishuResources()
    return
  }
  const requestId = ++datasourceConnectionRequestId
  testingDatasourceConnection.value = true
  let previousResources =
    datasourceConnectionResult.value?.details?.resources || {}
  datasourceConnectionResult.value = {
    status: 'checking',
    details: {
      next_cursor: datasourceConnectionResult.value?.details?.next_cursor || '',
      resources: previousResources,
      connection_uuid: form.value.connection_uuid
    }
  }
  try {
    if (
      ['github', 'gitlab'].includes(form.value.plugin_key) &&
      isPluginSourceType(form.value.source_type) &&
      (datasourceConfig.value.repositories?.length ||
        datasourceConfig.value.projects?.length)
    ) {
      const key =
        form.value.plugin_key === 'github' ? 'repositories' : 'projects'
      if (form.value.connection_uuid && !previousResources[key]) {
        // Enumeration must not block checking explicitly selected repositories.
        const discovered = await getConnectionResources(
          form.value.connection_uuid
        ).catch(() => null)
        if (requestId !== datasourceConnectionRequestId) return
        datasourceConnectionResult.value.details.next_cursor =
          discovered?.next_cursor || ''
        previousResources = {
          ...previousResources,
          ...(discovered?.resources || {})
        }
      }
      const payload = { datasource_config: buildPluginDatasourceConfig() }
      const result = form.value.connection_uuid
        ? await validateConnectionDatasource(
            form.value.connection_uuid,
            payload
          )
        : await validatePublicDatasource({
            ...payload,
            plugin_key: form.value.plugin_key,
            public_endpoint: form.value.public_endpoint || ''
          })
      if (requestId !== datasourceConnectionRequestId) return
      datasourceConnectionResult.value = {
        status: result?.valid === true ? 'success' : 'failed',
        accessFailure: result?.valid === true ? null : (result ?? {}),
        details: {
          resources: {
            ...previousResources,
            ...(datasourceConnectionResult.value?.details?.resources || {})
          },
          next_cursor:
            datasourceConnectionResult.value?.details?.next_cursor || '',
          validatedRepositories: verifiedRepositoryPreviews(result),
          normalizedConfig: result?.datasource_config,
          endpoint: result?.endpoint,
          connection_uuid: form.value.connection_uuid
        }
      }
      datasourceConnectionBaseSignature.value = datasourceConnectionSignature()
      return
    }
    if (isPluginSourceType(form.value.source_type)) {
      if (!form.value.connection_uuid) return
      const resources = await getConnectionResources(form.value.connection_uuid)
      if (requestId !== datasourceConnectionRequestId) return
      datasourceConnectionResult.value = {
        status: ['github', 'gitlab'].includes(form.value.plugin_key)
          ? 'unchecked'
          : 'success',
        details: {
          ...resources,
          connection_uuid: form.value.connection_uuid
        }
      }
      datasourceConnectionBaseSignature.value =
        datasourceConnectionSignature(true)
      return
    }
    if (!form.value.lensnode_uuid) return
    const result = await testLensNodeDataSourceConnection(
      form.value.lensnode_uuid,
      {
        datasource_uuid: form.value.uuid || null,
        credential_uuid: shouldUseDatasourceCredential()
          ? form.value.credential_uuid
          : null,
        source_type: normalizedSourceType(form.value.source_type),
        config: buildDatasourceConfig()
      }
    )
    if (requestId !== datasourceConnectionRequestId) return
    applyDatasourceConnectionResult(result)
    if (result) {
      const { status, details } = result
      datasourceConnectionResult.value = {
        status,
        details,
        checkResult: status === 'success' ? null : result
      }
    } else {
      datasourceConnectionResult.value = null
    }
    datasourceConnectionBaseSignature.value =
      datasourceConnectionSignature(true)
  } catch (error) {
    if (requestId !== datasourceConnectionRequestId) return
    const plugin = form.value.plugin_key
    const payload = error?.response?.data
    const repositoryPlugin = ['github', 'gitlab'].includes(plugin)
    datasourceConnectionResult.value = {
      status: 'failed',
      details: {
        resources: previousResources,
        validatedRepositories: repositoryPlugin
          ? verifiedRepositoryPreviews(payload?.data ?? payload)
          : []
      },
      accessFailure: repositoryPlugin ? (payload ?? {}) : null,
      checkResult: repositoryPlugin
        ? null
        : { code: lensRequestErrorCode(error) }
    }
  } finally {
    if (requestId === datasourceConnectionRequestId) {
      testingDatasourceConnection.value = false
    }
  }
}

async function loadPluginResourceOptions({ resource, selectedValues }) {
  await nextTick()
  const connectionUuid = form.value.connection_uuid
  const selection = selectedValues || {}
  if (
    (!connectionUuid &&
      !['github', 'gitlab'].includes(form.value.plugin_key)) ||
    !resource ||
    !Object.values(selection).some((value) => String(value || '').trim())
  ) {
    return
  }
  const requestId = ++pluginResourceRequestId
  const requestSignature = datasourceConnectionSignature(true)
  loadingPluginResourceOptions.value = resource
  try {
    const resources = connectionUuid
      ? await getConnectionResources(connectionUuid, { resource, ...selection })
      : await validatePublicDatasource({
          plugin_key: form.value.plugin_key,
          public_endpoint: form.value.public_endpoint || '',
          datasource_config: buildPluginDatasourceConfig(),
          resource
        })
    if (
      requestId !== pluginResourceRequestId ||
      connectionUuid !== form.value.connection_uuid ||
      requestSignature !== datasourceConnectionSignature(true)
    ) {
      return
    }
    datasourceConnectionResult.value = {
      ...(datasourceConnectionResult.value || {}),
      status: ['github', 'gitlab'].includes(form.value.plugin_key)
        ? datasourceConnectionResult.value?.status || 'unchecked'
        : 'success',
      details: {
        ...(datasourceConnectionResult.value?.details || {}),
        resources: {
          ...(datasourceConnectionResult.value?.details?.resources || {}),
          ...(resources.resources || {})
        },
        connection_uuid: connectionUuid
      }
    }
  } catch (error) {
    if (requestId === pluginResourceRequestId) {
      const code = lensRequestErrorCode(error)
      const plugin = form.value.plugin_key
      showError(() =>
        datasourceAccessMessage(
          code,
          plugin,
          t,
          t('lensAdmin.messages.loadFailed')
        )
      )
    }
  } finally {
    if (requestId === pluginResourceRequestId) {
      loadingPluginResourceOptions.value = ''
    }
  }
}

function shouldUseDatasourceCredential() {
  if (isPluginSourceType(form.value.source_type)) {
    return false
  }
  if (!form.value.credential_uuid) {
    return false
  }
  if (isGitSourceType(form.value.source_type)) {
    return true
  }
  return form.value.source_type === 'feishu'
}

async function refreshCredentials() {
  refreshingCredentials.value = true
  try {
    credentials.value = normalizeList(await listCredentials())
  } catch (error) {
    showError(t('lensAdmin.messages.loadFailed'))
  } finally {
    refreshingCredentials.value = false
  }
}

async function refreshDirectories() {
  const lensnodeUuid = form.value.lensnode_uuid
  if (!lensnodeUuid) return

  const lensnode = lensnodes.value.find((item) => item.uuid === lensnodeUuid)
  if (!lensnode) return

  refreshingDirectories.value = true
  try {
    const workspacePath = lensnode.workspace_path || '/workspace'
    const result = await scanLensNodeDirs(
      lensnodeUuid,
      directoryRefreshPaths(lensnode)
    )
    const directories = mergeRefreshedDirectories(
      lensnode.available_dirs,
      result,
      workspacePath
    )
    lensnodes.value = lensnodes.value.map((item) =>
      item.uuid === lensnodeUuid
        ? { ...item, available_dirs: directories }
        : item
    )
  } catch (error) {
    showError(t('lensAdmin.messages.loadFailed'))
  } finally {
    refreshingDirectories.value = false
  }
}

function applyDatasourceConnectionResult(result) {
  if (isPluginSourceType(form.value.source_type)) {
    return
  }
  if (
    !isGitSourceType(form.value.source_type) ||
    result?.status !== 'success'
  ) {
    return
  }
  const repositories = result?.details?.repositories
  if (Array.isArray(repositories) && repositories.length) {
    suppressDatasourceConnectionReset.value = true
    datasourceConfig.value.git_repositories =
      mergeDiscoveredGitRepositories(repositories)
    datasourceConfig.value.organization_url =
      result?.details?.organization_url || datasourceConfig.value.repo_url
    datasourceConfig.value.branch = ''
    return
  }
  suppressDatasourceConnectionReset.value = true
  delete datasourceConfig.value.git_repositories
  delete datasourceConfig.value.organization_url
  delete datasourceConfig.value.repositories
  delete datasourceConfig.value.scope_type
  const branches = result?.details?.branches
  if (!Array.isArray(branches) || branches.length !== 1) {
    if (result?.details?.branch && !datasourceConfig.value.branch) {
      datasourceConfig.value.branch = result.details.branch
    }
    return
  }
  const branch = branches[0]
  if (datasourceConfig.value.branch !== branch) {
    suppressDatasourceConnectionReset.value = true
    datasourceConfig.value.branch = branch
  }
}

function shouldKeepGitBranchConnectionResult() {
  if (
    !isGitSourceType(form.value.source_type) ||
    datasourceConnectionResult.value?.status !== 'success'
  ) {
    return false
  }
  if (
    datasourceConnectionSignature(true) !==
    datasourceConnectionBaseSignature.value
  ) {
    return false
  }
  const branches = datasourceConnectionResult.value?.details?.branches
  return (
    Array.isArray(branches) && branches.includes(datasourceConfig.value.branch)
  )
}

function datasourceConnectionSignature(ignoreBranch = false) {
  const config = isPluginSourceType(form.value.source_type)
    ? buildPluginDatasourceConfig()
    : buildDatasourceConfig()
  if (ignoreBranch) {
    delete config.branch
  }
  return JSON.stringify({
    lensnode_uuid: form.value.lensnode_uuid || '',
    connection_uuid: form.value.connection_uuid || '',
    public_endpoint: form.value.public_endpoint || '',
    plugin_key: form.value.plugin_key || '',
    source_type: normalizedSourceType(form.value.source_type) || '',
    config
  })
}

function isGitOrganizationCreateMode() {
  return (
    mode.value === 'create' &&
    !isPluginSourceType(form.value.source_type) &&
    isGitSourceType(form.value.source_type) &&
    Array.isArray(datasourceConnectionResult.value?.details?.repositories) &&
    datasourceConnectionResult.value.details.repositories.length > 0
  )
}

function selectedGitOrganizationRepositories() {
  if (!isGitOrganizationSelectionMode()) {
    return []
  }
  return (datasourceConfig.value.git_repositories || []).filter(
    (repo) => repo.selected && repo.branch && repo.repo_url
  )
}

function isGitOrganizationSelectionMode() {
  return (
    !isPluginSourceType(form.value.source_type) &&
    isGitSourceType(form.value.source_type) &&
    Array.isArray(datasourceConfig.value.git_repositories)
  )
}

function buildSelectedGitRepositoryPayloads() {
  const usedSegments = new Set()
  return selectedGitOrganizationRepositories().map((repo) => {
    const repoName = repoDatasourceName(repo)
    const segment = uniquePathSegment(
      safePathSegment(repo.target_subdir || repoName),
      usedSegments
    )
    return {
      name: repoName,
      path: repo.path || repoName,
      repo_url: repo.repo_url,
      branch: repo.branch,
      target_subdir: segment,
      enabled: repo.enabled !== false
    }
  })
}

function mergeDiscoveredGitRepositories(discoveredRepositories) {
  const existingRepositories = Array.isArray(
    datasourceConfig.value.git_repositories
  )
    ? datasourceConfig.value.git_repositories
    : Array.isArray(datasourceConfig.value.repositories)
      ? datasourceConfig.value.repositories.map((repo) => ({
          ...repo,
          selected: true
        }))
      : []
  const existingByKey = new Map()
  existingRepositories.forEach((repo) => {
    repositoryMatchKeys(repo).forEach((key) => {
      existingByKey.set(key, repo)
    })
  })
  const merged = discoveredRepositories.map((repo) => {
    const existing = repositoryMatchKeys(repo)
      .map((key) => existingByKey.get(key))
      .find(Boolean)
    const branches = normalizeRepositoryBranches(repo, existing)
    return {
      ...existing,
      name:
        repo.name || existing?.name || repo.path || repoDatasourceName(repo),
      path: repo.path || existing?.path || repo.name || '',
      repo_url: repo.repo_url || existing?.repo_url || '',
      branches,
      branch: existing?.branch || repo.default_branch || branches[0] || '',
      selected: existing ? existing.selected !== false : mode.value === 'create'
    }
  })
  const discoveredKeys = new Set(
    discoveredRepositories.flatMap((repo) => repositoryMatchKeys(repo))
  )
  existingRepositories.forEach((repo) => {
    const stillVisible = repositoryMatchKeys(repo).some((key) =>
      discoveredKeys.has(key)
    )
    if (!stillVisible) {
      merged.push({
        ...repo,
        branches: normalizeRepositoryBranches(null, repo),
        selected: repo.selected !== false
      })
    }
  })
  return merged
}

function normalizeRepositoryBranches(repo, existing) {
  const branches = Array.isArray(repo?.branches) ? [...repo.branches] : []
  const branch = existing?.branch || repo?.default_branch || ''
  if (branch && !branches.includes(branch)) {
    branches.unshift(branch)
  }
  return branches
}

function repositoryMatchKeys(repo) {
  return [repo?.repo_url, repo?.path, repo?.name]
    .filter(Boolean)
    .map((value) => String(value).toLowerCase())
}

function repoDatasourceName(repo) {
  const raw = repo.name || repo.path || repo.repo_url || ''
  const cleaned = String(raw)
    .replace(/\.git$/, '')
    .split('/')
    .filter(Boolean)
  return cleaned[cleaned.length - 1] || 'repository'
}

function safePathSegment(value) {
  return String(value || 'repository')
    .trim()
    .replace(/[\\/:*?"<>|]+/g, '-')
    .replace(/^\.+$/, 'repository')
}

function uniquePathSegment(value, usedSegments) {
  const base = value || 'repository'
  let candidate = base
  let index = 2
  while (usedSegments.has(candidate)) {
    candidate = `${base}-${index}`
    index += 1
  }
  usedSegments.add(candidate)
  return candidate
}

function showOperationError(error, key) {
  showError(() =>
    datasourceOperationErrorMessage(error, t(`lensAdmin.messages.${key}`), t)
  )
}

async function remove(row) {
  try {
    await deleteDataSource(row.uuid)
    if (selectedDataSource.value?.uuid === row.uuid) {
      selectedDataSource.value = null
      showDatasourceDetailDrawer.value = false
    }
    showSuccess(t('lensAdmin.messages.deleteSuccess'))
    if (dataSources.value.length === 1 && currentPage.value > 1) {
      currentPage.value -= 1
    }
    await load()
  } catch (error) {
    showOperationError(error, 'deleteFailed')
  }
}

async function sync(row) {
  if (readonly.value || syncingSourceIds.value.has(row.uuid)) return
  if (!isDataSourceEnabled(row)) {
    showError(t('lensAdmin.messages.datasourceDisabled'))
    return
  }
  syncingSourceIds.value.add(row.uuid)
  try {
    const result = await syncDataSource(row.uuid)
    const taskId = result?.task_id || ''
    showSuccess(
      taskId
        ? `${t('lensAdmin.messages.syncStarted')} (${taskId})`
        : t('lensAdmin.messages.syncStarted')
    )
    await load()
  } catch (error) {
    showOperationError(error, 'syncFailed')
  } finally {
    syncingSourceIds.value.delete(row.uuid)
  }
}

function reprocess(row) {
  if (!isDataSourceEnabled(row)) {
    showError(t('lensAdmin.messages.datasourceDisabled'))
    return
  }
  reprocessConfirmRow.value = row
}

function closeReprocessConfirmation() {
  if (reprocessing.value) return
  reprocessConfirmRow.value = null
}

async function confirmReprocess() {
  const row = reprocessConfirmRow.value
  if (!row || reprocessing.value) return
  reprocessing.value = true
  try {
    const result = await convertDataSource(row.uuid)
    const taskId = result?.task_id || ''
    showSuccess(
      taskId
        ? `${t('lensAdmin.messages.reprocessStarted')} (${taskId})`
        : t('lensAdmin.messages.reprocessStarted')
    )
    reprocessConfirmRow.value = null
    await load()
  } catch (error) {
    showOperationError(error, 'reprocessFailed')
  } finally {
    reprocessing.value = false
  }
}

async function refreshAvailability(row) {
  try {
    await refreshDataSourceAvailability(row.uuid)
    showSuccess(t('lensAdmin.messages.availabilityRefreshed'))
    await load()
  } catch (error) {
    showOperationError(error, 'availabilityRefreshFailed')
  }
}

function openUpload(row) {
  if (!row?.uuid) return
  if (row.status === 'disabled') {
    showError(() => t('lensAdmin.messages.uploadPaused'))
    return
  }
  uploadTarget.value = row
  uploadFileInput.value?.click()
}

function handleSelectedUploadFiles(files) {
  const incoming = Array.from(files || [])
  const existing = pendingUploadFiles.value.filter((file) => file.existing)
  const current = [
    ...existing,
    ...pendingUploadFiles.value.filter((file) => !file.existing)
  ]
  const byName = new Map(current.map((file) => [file.name, file]))
  incoming.forEach((file) => byName.set(file.name, file))
  pendingUploadFiles.value = [...byName.values()]
}

function removeSelectedUploadFile(file) {
  pendingUploadFiles.value = pendingUploadFiles.value.filter(
    (item) => item !== file
  )
}

async function handleDirectUpload(event) {
  const datasource = uploadTarget.value
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (!datasource?.uuid || !files.length) return
  try {
    const limits = await getDataSourceUploadLimits()
    for (const file of files) {
      if (!isSupportedUploadFile(file.name)) {
        showError(() => t('lensAdmin.messages.uploadUnsupportedType'))
        return
      }
      if (file.size > limits.max_bytes) {
        showError(() =>
          t('lensAdmin.messages.uploadTooLarge', {
            size: limits.max_bytes / (1024 * 1024)
          })
        )
        return
      }
    }
    showInfo(t('lensAdmin.upload.uploading'))
    await uploadDataSourceFile(datasource.uuid, files)
    showSuccess(t('lensAdmin.messages.uploadStarted'))
    await load()
  } catch (error) {
    showError(() =>
      datasourceUploadErrorMessage(
        error,
        t('lensAdmin.messages.uploadFailed'),
        t
      )
    )
  } finally {
    uploadTarget.value = null
  }
}

async function toggleDataSourceEnabled(row) {
  try {
    await setDataSourceEnabled(row.uuid, !isDataSourceEnabled(row))
    showSuccess(t('lensAdmin.messages.saveSuccess'))
    await load()
  } catch (error) {
    showOperationError(error, 'saveFailed')
  }
}

async function cancelSync(row) {
  try {
    const result = await cancelDataSourceSync(row.uuid)
    const taskId = result?.task_id || row.current_sync?.task_id || ''
    showSuccess(
      taskId
        ? `${t('lensAdmin.messages.syncCancelled')} (${taskId})`
        : t('lensAdmin.messages.syncCancelled')
    )
    await load()
  } catch (error) {
    showOperationError(error, 'syncCancelFailed')
  }
}

watch([showDrawer, saving], ([visible, busy], [previous, wasBusy]) => {
  if (props.embedded && !visible && !busy && (previous || wasBusy))
    emit('close')
})

watch(knowledgeScope, () => {
  knowledgeSummary.value = null
  summaryUnavailable.value = false
  knowledgeViewInitialized = false
  currentPage.value = 1
  selectedDataSource.value = null
  showDatasourceDetailDrawer.value = false
  completedTaskByUuid.value = {}
  watchedTaskIds.clear()
  void load()
})

onMounted(async () => {
  document.addEventListener('visibilitychange', handleVisibilityChange)
  await load()
  if (!pageActive) return
  if (props.fromAssistant) {
    if (loadError.value) return emit('open-failed')
    startCreate()
    emit('opened')
    return
  }
  if (route.query.create === '1' && isCurrentDataSourcePage()) {
    await router.replace({
      path: route.path,
      query: { ...route.query, create: undefined },
      hash: route.hash
    })
    if (
      !readonly.value &&
      !loadError.value &&
      pageActive &&
      isCurrentDataSourcePage()
    )
      startCreate()
  }
  if (props.embedded) startCreate()
})

onBeforeUnmount(() => {
  pageActive = false
  loadRequestId++
  summaryRequest?.controller.abort()
  feishuValidation.reset()
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  stopDynamicRefresh()
  revokePluginIconUrls()
})

async function clearBulkSelection() {
  selectedSourceIds.value = []
  await nextTick()
  selectPageCheckbox.value?.focus()
}

function selectSourcePage(checked) {
  if (loading.value || bulkBusy.value || readonly.value) return
  selectedSourceIds.value = checked
    ? dataSources.value.map((row) => row.uuid)
    : []
}

function bulkIdentity() {
  return JSON.stringify([
    userStore.userInfo?.id,
    userStore.userInfo?.tenant?.uuid,
    userStore.userInfo?.tenant_role,
    userStore.delegation || null
  ])
}

let bulkOpenedBy = ''
let bulkGeneration = 0
function openBulk(action) {
  if (
    loading.value ||
    bulkBusy.value ||
    readonly.value ||
    !selectedSourceIds.value.length ||
    !bulkActions.some((item) => item.key === action)
  )
    return
  bulkTargets.value = freezeDataSourceTargets(
    dataSources.value.filter((row) =>
      selectedSourceIds.value.includes(row.uuid)
    )
  )
  if (!bulkTargets.value.length) return
  bulkOpenedBy = bulkIdentity()
  bulkGeneration += 1
  bulkAction.value = action
  bulkResults.value = []
  bulkStarted.value = false
  if (!['policy', 'delete'].includes(action)) runBulk()
}

function closeBulk() {
  if (bulkBusy.value) return
  bulkAction.value = ''
  bulkTargets.value = []
  bulkResults.value = []
}

async function runBulk(policy = {}) {
  if (
    bulkBusy.value ||
    bulkStarted.value ||
    readonly.value ||
    !bulkAction.value ||
    bulkOpenedBy !== bulkIdentity()
  )
    return
  bulkStarted.value = true
  bulkBusy.value = true
  const generation = bulkGeneration
  const action = bulkAction.value
  const canContinue = () =>
    pageActive &&
    generation === bulkGeneration &&
    !readonly.value &&
    bulkOpenedBy === bulkIdentity()
  try {
    await executeDataSourceBatch({
      targets: bulkTargets.value,
      action,
      policy,
      api: {
        get: getDataSource,
        sync: syncDataSource,
        setPolicy: setDataSourceSyncPolicy,
        setEnabled: setDataSourceEnabled,
        remove: deleteDataSource
      },
      canContinue,
      onResult: (result) => bulkResults.value.push(result)
    })
    if (!canContinue()) return
    const deleted = new Set(
      action === 'delete'
        ? bulkResults.value
            .filter((r) => r.status === 'success')
            .map((r) => r.uuid)
        : []
    )
    if (deleted.has(selectedDataSource.value?.uuid)) closeDataSourceDetail()
    if (deleted.size === dataSources.value.length && currentPage.value > 1)
      currentPage.value -= 1
    await load()
  } finally {
    if (pageActive && generation === bulkGeneration) bulkBusy.value = false
  }
}

watch([knowledgeView, knowledgeLayout], () => {
  selectedSourceIds.value = []
})

watch(bulkIdentity, () => {
  bulkGeneration += 1
  bulkBusy.value = false
  closeBulk()
  selectedSourceIds.value = []
})
</script>

<style scoped>
.knowledge-load-error {
  border: 1px solid var(--sl-border-default);
  border-radius: 10px;
  background: var(--sl-bg-surface);
}
.knowledge-pagination {
  container: knowledge-pagination / inline-size;
  padding-block: 9px;
  font-size: 13px;
}
.knowledge-card-pagination {
  margin-top: 12px;
}
@media (max-width: 820px), (any-pointer: coarse), (hover: none) {
  .knowledge-pagination :deep(.admin-page-button),
  .knowledge-pagination :deep(button[role='combobox']) {
    min-width: 44px;
    min-height: 44px;
  }
}
@container knowledge-pagination (max-width: 560px) {
  .knowledge-pagination :deep(.admin-page-nav-wide .admin-page-distant),
  .knowledge-pagination :deep(.admin-page-nav-wide .admin-page-ellipsis),
  .knowledge-pagination :deep(.admin-page-size-full) {
    display: none;
  }
  .knowledge-pagination :deep(.admin-page-size-compact) {
    display: inline;
  }
  .knowledge-pagination
    :deep(.admin-pagination-controls button[role='combobox']) {
    padding-inline: 5px 16px;
  }
  .knowledge-pagination
    :deep(.admin-pagination-controls button[role='combobox'] > svg) {
    right: 3px;
    width: 12px;
    height: 12px;
  }
}
@media (max-width: 820px) {
  .knowledge-pagination {
    font-size: 12px;
  }
}
@media (max-width: 360px) {
  .knowledge-list-body :deep(.knowledge-pagination:has(.admin-page-nav)) {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 8px;
  }
  .knowledge-list-body
    :deep(.knowledge-pagination:has(.admin-page-nav) > span:first-child) {
    grid-column: 1 / -1;
    text-align: center;
  }
}
</style>
