<template>
  <component :is="embedded ? 'div' : AdminLayout" :class="{ hidden: embedded }">
    <div
      ref="configPage"
      class="llm-config-page admin-list-page w-full max-w-full"
    >
      <header class="admin-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{ t('llm.config.title') }}
            <span
              v-if="!loading && !loadError && configList.length"
              class="admin-heading-count"
              >{{ configList.length }}</span
            >
          </h1>
          <p>{{ t('llm.config.subtitleList') }}</p>
        </div>
        <div class="llm-config-heading-actions">
          <BaseButton
            variant="outline"
            size="sm"
            :loading="loading"
            :title="t('common.refresh')"
            :aria-label="t('common.refresh')"
            @click="loadPage"
          >
            <RefreshCw :size="15" aria-hidden="true" />
          </BaseButton>
          <BaseButton
            v-if="canManageModels"
            variant="primary"
            size="sm"
            :disabled="metadataLoading || !metadataReady"
            @click="openAddModal"
          >
            <Plus :size="14" aria-hidden="true" />
            {{ t('llm.config.addModel') }}
          </BaseButton>
        </div>
      </header>

      <div v-if="metadataError" class="llm-config-metadata-error" role="alert">
        <span>{{ t('llm.config.metadataLoadError') }}</span>
        <button type="button" @click="loadPage">
          {{ t('common.tryAgain') }}
        </button>
      </div>

      <section class="admin-list-panel">
        <div
          v-if="configList.length > 0 || loadError || hasFilters"
          class="admin-list-toolbar llm-config-toolbar"
        >
          <div
            class="admin-status-tabs"
            role="group"
            :aria-label="t('llm.config.status')"
          >
            <button
              v-for="tab in statusTabs"
              :key="tab.value"
              type="button"
              :aria-pressed="statusFilter === tab.value"
              @click="statusFilter = tab.value"
            >
              {{ tab.label }}
              <small v-if="tab.value === 'all'">{{ configList.length }}</small>
            </button>
          </div>
          <label class="admin-toolbar-search">
            <Search :size="14" aria-hidden="true" />
            <input
              ref="searchField"
              v-model="searchInput"
              type="search"
              :aria-label="t('common.search')"
              :placeholder="t('llm.config.searchPlaceholder')"
            />
          </label>
          <div class="llm-config-filter-actions">
            <BaseSelect
              v-model="providerFilter"
              class="admin-filter-chip"
              :class="{ 'is-set': providerFilter }"
              :full-width="false"
              :menu-min-width="240"
              filter-menu
              :aria-label="providerFilterLabel"
              :title="
                providerFilter ? providerLabel(providerFilter) : undefined
              "
            >
              <template #selected="{ option }">
                <span class="llm-config-provider-filter">
                  <Plus v-if="!providerFilter" :size="12" aria-hidden="true" />
                  <span class="truncate">{{
                    providerFilter
                      ? option?.label
                      : t('llm.config.providerColumn')
                  }}</span>
                </span>
              </template>
              <template #option="{ option }">
                <span class="break-words">{{ option.label }}</span>
              </template>
              <option value="">{{ t('llm.config.allProviders') }}</option>
              <option
                v-for="provider in providerOptions"
                :key="provider"
                :value="provider"
              >
                {{ providerLabel(provider) }}
              </option>
            </BaseSelect>
            <button
              v-if="hasFilters"
              type="button"
              class="llm-config-clear"
              @click="clearFilters"
            >
              {{ t('catalog.clearAll') }}
            </button>
          </div>
        </div>
        <div>
          <TableBulkActions
            v-if="canManageModels"
            :actions="bulkActions"
            :loading-key="bulkLoadingKey"
            :selected-count="selectedRows.length"
            @action="runBulkAction"
            @clear="clearSelection"
          />

          <BaseLoading v-if="loading" />
          <div v-else-if="loadError" class="llm-config-message" role="alert">
            {{ t('llm.config.loadError') }}
            <button type="button" @click="loadPage">
              {{ t('common.tryAgain') }}
            </button>
          </div>
          <template v-else>
            <div v-if="configList.length === 0" class="llm-config-empty">
              <span class="llm-config-empty-icon" aria-hidden="true">
                <KeyRound :size="22" />
              </span>
              <p>{{ t('llm.config.noModels') }}</p>
              <p>{{ t('llm.config.noModelsDescription') }}</p>
              <BaseButton
                v-if="canManageModels"
                variant="primary"
                size="sm"
                :disabled="metadataLoading || !metadataReady"
                @click="openAddModal"
              >
                <Plus :size="14" aria-hidden="true" />
                {{ t('llm.config.addModel') }}
              </BaseButton>
            </div>

            <div
              v-else-if="filteredConfigList.length === 0"
              class="llm-config-empty"
            >
              <span class="llm-config-empty-icon" aria-hidden="true">
                <Search :size="22" />
              </span>
              <p>{{ t('llm.config.noResults') }}</p>
              <p role="status">
                {{
                  searchInput.trim()
                    ? t('llm.config.noResultsSearch', {
                        query: searchInput.trim()
                      })
                    : t('llm.config.noResultsDescription')
                }}
              </p>
              <BaseButton variant="outline" size="sm" @click="clearFilters">
                {{ t('llm.config.clearFilters') }}
              </BaseButton>
            </div>
            <template v-else>
              <div
                data-testid="mobile-llm-config-list"
                class="llm-mobile-list min-[821px]:hidden"
              >
                <div
                  v-if="canManageModels"
                  data-testid="mobile-llm-config-select-all"
                  class="llm-mobile-select-all flex min-h-11 items-center px-3.5"
                >
                  <label
                    class="inline-flex min-h-11 cursor-pointer items-center gap-3 text-sm font-medium text-gray-700"
                  >
                    <input
                      type="checkbox"
                      class="h-4 w-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                      :aria-label="t('common.selectAll')"
                      :checked="allSelected"
                      :indeterminate="someSelected"
                      @change="setAllSelected($event.target.checked)"
                    />
                    <span>{{ t('common.selectAll') }}</span>
                  </label>
                </div>

                <article
                  v-for="row in pagedConfigList"
                  :key="`mobile-${row.uuid || row.id}`"
                  :data-model-id="row.uuid || row.id"
                  class="llm-mobile-row"
                >
                  <div
                    class="llm-mobile-model"
                    :class="{ 'is-manageable': canManageModels }"
                  >
                    <p class="llm-mobile-provider">
                      {{ providerLabel(row.provider) }}
                    </p>
                    <div class="llm-mobile-model-main">
                      <span class="llm-mobile-field-label">{{
                        t('llm.config.modelColumn')
                      }}</span>
                      <div class="min-w-0">
                        <h2 :title="row.config?.model || '–'">
                          {{ row.config?.model || '–' }}
                        </h2>
                        <span
                          v-if="row.model_type === 'decision'"
                          class="llm-decision-label"
                          >{{ t('llm.config.decisionModel') }}</span
                        >
                        <div
                          v-if="getRowCapabilities(row).length"
                          class="llm-model-meta"
                        >
                          <div
                            v-for="line in rowCapabilityLines(row)"
                            :key="line"
                          >
                            {{ line }}
                          </div>
                        </div>
                      </div>
                    </div>
                    <label v-if="canManageModels" class="llm-mobile-row-check">
                      <input
                        type="checkbox"
                        :aria-label="
                          t('common.selectRow', {
                            name: row.config?.model || row.uuid || row.id
                          })
                        "
                        :checked="selectedIds.has(row.uuid || row.id)"
                        @change="setRowSelected(row, $event.target.checked)"
                      />
                    </label>
                  </div>

                  <dl class="llm-mobile-meta">
                    <div v-if="row.model_type === 'llm'">
                      <dt>{{ t('llm.config.fallbackColumn') }}</dt>
                      <dd>
                        <button
                          type="button"
                          class="llm-fallback"
                          :title="fallbackLabel(row)"
                          @click="openFallbackDrawer(row, $event.currentTarget)"
                        >
                          {{
                            canManageModels
                              ? fallbackSummary(row)
                              : fallbackLabel(row)
                          }}
                        </button>
                      </dd>
                    </div>
                    <div>
                      <dt>{{ t('llm.config.status') }}</dt>
                      <dd>
                        <span class="llm-status">
                          <span
                            class="llm-status-dot"
                            :class="{ 'is-active': row.is_active }"
                          />
                          {{
                            row.is_active
                              ? t('llm.config.enabled')
                              : t('llm.config.disabled')
                          }}
                        </span>
                        <span v-if="row.is_default" class="llm-default-label">
                          ☆ {{ t('llm.config.default') }}
                        </span>
                      </dd>
                    </div>
                  </dl>

                  <div
                    class="llm-mobile-row-footer"
                    :class="{ 'is-manageable': canManageModels }"
                  >
                    <details class="group">
                      <summary
                        class="flex min-h-11 cursor-pointer list-none items-center justify-between rounded-md px-2 text-sm font-medium text-gray-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-500/20"
                      >
                        <span>{{ t('common.viewDetails') }}</span>
                        <svg
                          class="h-4 w-4 transition-transform group-open:rotate-180"
                          fill="none"
                          stroke="currentColor"
                          viewBox="0 0 24 24"
                          aria-hidden="true"
                        >
                          <path
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            stroke-width="2"
                            d="M19 9l-7 7-7-7"
                          />
                        </svg>
                      </summary>

                      <dl class="space-y-3 px-2 pb-2 pt-1 text-sm">
                        <div>
                          <dt class="text-xs font-medium text-gray-500">
                            {{ t('llm.config.model') }}
                          </dt>
                          <dd class="mt-1 break-all text-gray-800">
                            {{ row.config?.model || '–' }}
                          </dd>
                        </div>
                        <div v-if="row.model_type === 'llm'">
                          <dt class="text-xs text-gray-500">
                            {{ t('llm.config.fallbackModels') }}
                          </dt>
                          <dd class="mt-1 break-words text-gray-700">
                            {{ fallbackLabel(row) }}
                          </dd>
                        </div>
                        <div>
                          <dt class="text-xs font-medium text-gray-500">
                            {{ t('llm.config.modelParameters') }}
                          </dt>
                          <dd
                            v-if="getRowModelParameters(row).length"
                            class="mt-1 space-y-1 text-gray-800"
                          >
                            <div
                              v-for="parameter in getRowModelParameters(row)"
                              :key="parameter.name"
                              class="flex flex-wrap gap-x-1"
                            >
                              <span class="text-gray-500"
                                >{{ parameter.name }}:</span
                              >
                              <span>{{ parameter.value }}</span>
                              <span
                                v-if="parameter.isDefault"
                                class="text-xs text-gray-400"
                              >
                                ({{ t('llm.config.defaultParameterValue') }})
                              </span>
                            </div>
                          </dd>
                          <dd v-else class="mt-1 text-gray-400">–</dd>
                        </div>
                        <div>
                          <dt class="text-xs font-medium text-gray-500">
                            {{ t('llm.config.apiBase') }}
                          </dt>
                          <dd class="mt-1 break-all text-gray-800">
                            {{ row.config?.api_base || '–' }}
                          </dd>
                        </div>
                        <div>
                          <dt class="text-xs font-medium text-gray-500">
                            {{ t('llm.config.apiKey') }}
                          </dt>
                          <dd class="mt-1 break-all text-gray-800">
                            {{
                              maskApiKey(row.config?.api_key || row.config?.key)
                            }}
                          </dd>
                        </div>
                        <div>
                          <dt class="text-xs font-medium text-gray-500">
                            {{ t('llm.config.capabilities') }}
                          </dt>
                          <dd
                            v-if="getRowCapabilities(row).length"
                            class="mt-1 flex flex-wrap gap-1"
                          >
                            <span
                              v-for="cap in getRowCapabilities(row)"
                              :key="cap"
                              class="rounded-md bg-gray-100 px-2 py-0.5 text-xs text-gray-700"
                            >
                              {{ capabilityLabel(cap) }}
                            </span>
                          </dd>
                          <dd v-else class="mt-1 text-gray-400">–</dd>
                        </div>
                      </dl>
                    </details>
                    <RowActionMenu
                      v-if="canManageModels"
                      class="llm-mobile-row-menu"
                      mobile-sheet
                      :actions="rowActions(row)"
                      @select="
                        (action, trigger) =>
                          handleRowAction(action, row, trigger)
                      "
                    />
                  </div>
                </article>
              </div>

              <div
                data-testid="desktop-llm-config-table"
                class="llm-config-table-wrap hidden min-[821px]:block"
                role="region"
                :aria-label="t('llm.config.title')"
                tabindex="0"
              >
                <table class="llm-config-table">
                  <colgroup>
                    <col v-if="canManageModels" class="llm-check-col" />
                    <col class="llm-provider-col" />
                    <col class="llm-model-col" />
                    <col class="llm-base-col" />
                    <col class="llm-key-col" />
                    <col class="llm-fallback-col" />
                    <col class="llm-status-col" />
                    <col v-if="canManageModels" class="llm-action-col" />
                  </colgroup>
                  <thead>
                    <tr>
                      <th
                        v-if="canManageModels"
                        scope="col"
                        class="llm-config-table-control"
                      >
                        <input
                          type="checkbox"
                          :aria-label="t('common.selectAll')"
                          :checked="allSelected"
                          :indeterminate="someSelected"
                          @change="setAllSelected($event.target.checked)"
                        />
                      </th>
                      <th scope="col">{{ t('llm.config.providerColumn') }}</th>
                      <th scope="col">{{ t('llm.config.modelColumn') }}</th>
                      <th scope="col">{{ t('llm.config.apiBaseColumn') }}</th>
                      <th scope="col">{{ t('llm.config.apiKey') }}</th>
                      <th scope="col">{{ t('llm.config.fallbackColumn') }}</th>
                      <th scope="col">{{ t('llm.config.status') }}</th>
                      <th
                        v-if="canManageModels"
                        scope="col"
                        class="llm-config-table-control"
                      >
                        <span class="sr-only">{{
                          t('llm.config.actions')
                        }}</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr
                      v-for="row in pagedConfigList"
                      :key="row.uuid || row.id"
                      :data-model-id="row.uuid || row.id"
                    >
                      <td
                        v-if="canManageModels"
                        class="llm-config-table-control"
                      >
                        <input
                          type="checkbox"
                          :aria-label="
                            t('common.selectRow', {
                              name: row.config?.model || row.uuid || row.id
                            })
                          "
                          :checked="selectedIds.has(row.uuid || row.id)"
                          @change="setRowSelected(row, $event.target.checked)"
                        />
                      </td>
                      <td>
                        <strong>{{ providerLabel(row.provider) }}</strong>
                      </td>
                      <td>
                        <strong
                          class="llm-model-name"
                          :title="row.config?.model || '–'"
                          >{{ row.config?.model || '–' }}</strong
                        >
                        <span
                          v-if="row.model_type === 'decision'"
                          class="llm-decision-label"
                          >{{ t('llm.config.decisionModel') }}</span
                        >
                        <div
                          v-if="getRowCapabilities(row).length"
                          class="llm-model-meta"
                          :title="rowCapabilitiesLabel(row)"
                        >
                          {{ rowCapabilitiesLabel(row) }}
                        </div>
                        <details
                          v-if="getRowModelParameters(row).length"
                          class="llm-model-parameters"
                        >
                          <summary>
                            {{ t('llm.config.modelParameters') }}
                          </summary>
                          <div
                            v-for="parameter in getRowModelParameters(row)"
                            :key="parameter.name"
                          >
                            {{ parameter.name }}: {{ parameter.value }}
                            <span v-if="parameter.isDefault"
                              >({{
                                t('llm.config.defaultParameterValue')
                              }})</span
                            >
                          </div>
                        </details>
                      </td>
                      <td>
                        <span
                          class="llm-mono"
                          :title="row.config?.api_base || '–'"
                          >{{ row.config?.api_base || '–' }}</span
                        >
                      </td>
                      <td>
                        <span
                          class="llm-mono"
                          :title="
                            maskApiKey(row.config?.api_key || row.config?.key)
                          "
                          >{{
                            maskApiKey(row.config?.api_key || row.config?.key)
                          }}</span
                        >
                      </td>
                      <td>
                        <button
                          v-if="row.model_type === 'llm'"
                          type="button"
                          class="llm-fallback"
                          :title="fallbackLabel(row)"
                          @click="openFallbackDrawer(row, $event.currentTarget)"
                        >
                          {{
                            canManageModels
                              ? fallbackSummary(row)
                              : fallbackLabel(row)
                          }}
                        </button>
                        <span v-else>–</span>
                      </td>
                      <td>
                        <span class="llm-status"
                          ><span
                            class="llm-status-dot"
                            :class="{ 'is-active': row.is_active }"
                          />
                          {{
                            row.is_active
                              ? t('llm.config.enabled')
                              : t('llm.config.disabled')
                          }}</span
                        >
                        <span v-if="row.is_default" class="llm-default-label"
                          >☆ {{ t('llm.config.default') }}</span
                        >
                      </td>
                      <td
                        v-if="canManageModels"
                        class="llm-config-table-control"
                      >
                        <RowActionMenu
                          :actions="rowActions(row)"
                          @select="
                            (action, trigger) =>
                              handleRowAction(action, row, trigger)
                          "
                        />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </template>
            <PaginationBar
              v-model:page-size="pageSize"
              :current-page="currentPage"
              :total="filteredConfigList.length"
              prototype
              @page-size-change="handlePageSizeChange"
              @prev="goPrevPage"
              @next="goNextPage"
            />
          </template>
        </div>
      </section>

      <BaseModal
        :show="canManageModels && !!deleteTarget"
        :title="t('common.delete')"
        @close="deleteTarget = null"
      >
        <p class="text-sm text-gray-700">
          {{ t('llm.config.confirmDeleteConfig') }}
        </p>
        <template #footer>
          <div class="flex flex-row-reverse gap-2">
            <BaseButton variant="danger" @click="confirmDeleteConfig">
              {{ t('common.delete') }}
            </BaseButton>
            <BaseButton variant="outline" @click="deleteTarget = null">
              {{ t('common.cancel') }}
            </BaseButton>
          </div>
        </template>
      </BaseModal>

      <BaseModal
        :show="canManageModels && showTestModal"
        :title="testModalTitle"
        @close="closeTestModal"
      >
        <div class="space-y-4">
          <div>
            <label class="block text-sm font-medium text-gray-700 mb-1">
              {{ t('llm.config.testPromptLabel') }}
            </label>
            <textarea
              v-model="testPrompt"
              rows="4"
              class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
              :placeholder="t('llm.config.testPromptPlaceholder')"
            />
          </div>
          <div v-if="isDecisionTest">
            <label class="block text-sm font-medium text-gray-700 mb-1">{{
              t('llm.config.decisionTestQuestion')
            }}</label>
            <textarea
              v-model="testDecisionQuestion"
              rows="2"
              class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
            />
          </div>
          <div v-else>
            <label class="block text-sm font-medium text-gray-700 mb-1">
              {{ t('llm.config.maxOutputTokens') }} (max_tokens)
            </label>
            <input
              v-model.number="testMaxTokens"
              type="number"
              min="1"
              max="4096"
              class="block w-full px-3 py-2 text-sm border border-gray-300 rounded-md shadow-sm focus:ring-primary-500 focus:border-primary-500"
            />
          </div>
          <div v-if="!isDecisionTest" class="flex flex-col gap-1 pt-1">
            <div class="flex items-center gap-2 min-h-[1.5rem]">
              <input
                id="test-streaming"
                v-model="testStreaming"
                type="checkbox"
                class="h-4 w-4 shrink-0 rounded border-2 border-gray-400 text-primary-600 focus:ring-2 focus:ring-primary-500 cursor-pointer"
              />
              <label
                for="test-streaming"
                class="text-sm font-medium text-gray-700 cursor-pointer select-none"
              >
                {{
                  t('llm.config.streamingOutput') ===
                  'llm.config.streamingOutput'
                    ? '流式输出'
                    : t('llm.config.streamingOutput')
                }}
              </label>
            </div>
            <p class="text-xs text-gray-500">
              {{
                t('llm.config.streamingParamHint') ===
                'llm.config.streamingParamHint'
                  ? '请求参数 stream：控制是否以 SSE 流式返回'
                  : t('llm.config.streamingParamHint')
              }}
            </p>
          </div>
          <div class="flex justify-end gap-2">
            <BaseButton
              v-if="testCallLoading && testStreaming"
              type="button"
              variant="outline"
              class="border-red-300 text-red-700 hover:bg-red-50"
              :disabled="!testCallAbortController"
              @click="stopTestCallStream"
            >
              {{
                t('llm.config.streamStop') === 'llm.config.streamStop'
                  ? '停止'
                  : t('llm.config.streamStop')
              }}
            </BaseButton>
            <BaseButton type="button" variant="outline" @click="closeTestModal">
              {{ t('common.cancel') }}
            </BaseButton>
            <BaseButton
              type="button"
              variant="primary"
              :loading="testCallLoading"
              :disabled="!testPrompt.trim()"
              @click="sendTestCall"
            >
              {{ t('llm.config.testSend') }}
            </BaseButton>
          </div>
          <div
            v-if="testCallResult !== null || (testCallLoading && testStreaming)"
            class="rounded-lg border p-4"
            :class="
              testCallLoading && testStreaming
                ? 'border-gray-200 bg-gray-50'
                : testCallOk
                  ? 'border-green-200 bg-green-50'
                  : 'border-red-200 bg-red-50'
            "
          >
            <div
              v-if="testCallLoading && testStreaming"
              class="flex items-center gap-2 mb-2"
            >
              <svg
                class="animate-spin h-4 w-4 text-gray-500"
                xmlns="http://www.w3.org/2000/svg"
                fill="none"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <circle
                  class="opacity-25"
                  cx="12"
                  cy="12"
                  r="10"
                  stroke="currentColor"
                  stroke-width="4"
                />
                <path
                  class="opacity-75"
                  fill="currentColor"
                  d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
                />
              </svg>
            </div>
            <p v-else class="text-sm font-medium text-gray-700 mb-2">
              {{
                testCallOk
                  ? t('llm.config.testResponse')
                  : t('llm.config.testError')
              }}
            </p>
            <div
              v-if="
                (testCallLoading && testStreaming && streamingThinking) ||
                (testCallResult && (testCallResult.thinking || '').trim())
              "
              class="mb-3 rounded-lg border border-amber-200 bg-amber-50/80"
            >
              <div
                class="flex items-center gap-2 px-3 py-2 border-b border-amber-200 bg-amber-100/60"
              >
                <span
                  class="text-xs font-semibold uppercase tracking-wide text-amber-800"
                >
                  {{
                    t('llm.config.thinkingBlock') === 'llm.config.thinkingBlock'
                      ? '思考过程'
                      : t('llm.config.thinkingBlock')
                  }}
                </span>
              </div>
              <p
                class="px-3 py-2 text-xs text-amber-900/90 whitespace-pre-wrap break-words font-mono leading-relaxed max-h-48 overflow-y-auto"
              >
                {{
                  testCallLoading && testStreaming
                    ? streamingThinking
                    : testCallResult && testCallResult.thinking
                }}
              </p>
            </div>
            <div
              v-if="testCallOk || (testCallLoading && testStreaming)"
              class="test-call-markdown text-sm text-gray-800 overflow-x-auto"
            >
              <MarkdownRenderer
                :content="markdownContentForTest"
                :enable-highlight="true"
              />
            </div>
            <p v-else class="text-sm text-red-700">
              {{ testCallDetail }}
            </p>
            <div
              v-if="testCallOk && testCallUsage"
              class="mt-3 pt-3 border-t border-gray-200 text-xs text-gray-600"
            >
              <span class="font-medium">{{ t('llm.config.testUsage') }}:</span>
              {{ testCallUsage.prompt_tokens }} in /
              {{ testCallUsage.completion_tokens }} out /
              {{ testCallUsage.total_tokens }} total
              <span v-if="testCallUsage.cost != null">
                · {{ testCallUsage.cost_currency || 'USD' }}
                {{ testCallUsage.cost }}
              </span>
            </div>
            <div
              v-if="testCallResult && testCallResult.streaming !== undefined"
              class="mt-2 pt-2 border-t border-gray-200 text-xs text-gray-600"
            >
              <span class="font-medium"
                >{{ t('llm.config.streamingReturn') || '返回方式' }}:</span
              >
              {{
                testCallResult.streaming
                  ? t('llm.config.streamingMode') || '流式'
                  : t('llm.config.nonStreamingMode') || '非流式'
              }}
              <span v-if="testCallResult.stopped" class="ml-2 text-amber-600">
                ({{
                  t('llm.config.streamStopped') === 'llm.config.streamStopped'
                    ? '已停止'
                    : t('llm.config.streamStopped')
                }})
              </span>
            </div>
          </div>
        </div>
      </BaseModal>

      <ModelFallbackDrawer
        v-if="fallbackTarget"
        :model="fallbackTarget"
        :models="configList"
        :provider-label="providerLabel"
        :catalog-has-vision="catalogHasVision"
        :read-only="!canManageModels"
        :default-retries="
          getParameterDefault(fallbackTarget.provider, 'num_retries', 'llm')
        "
        @close="closeFallbackDrawer"
        @saved="onFallbackSaved"
      />
      <BaseDrawer
        :show="canManageModels && showConfigModal"
        :title="
          editingId ? t('llm.config.editModel') : t('llm.config.addModel')
        "
        :subtitle="
          embedded
            ? `${t('tenantSetup.model')} · ${t('tenantSetup.required')}`
            : undefined
        "
        width="5xl"
        :panel-class="
          embedded
            ? 'llm-setup-drawer !max-w-[860px]'
            : 'llm-config-drawer !max-w-[860px]'
        "
        @close="!formSaving && closeConfigModal()"
      >
        <form
          id="llm-config-form"
          ref="configFormElement"
          class="llm-config-form"
          @submit.prevent="submitConfigForm()"
        >
          <div
            v-if="embedded && formMessage && !formMessageIsTest"
            ref="setupFormAlert"
            class="llm-config-form-message llm-config-setup-alert"
            role="alert"
            tabindex="-1"
          >
            <TriangleAlert :size="16" aria-hidden="true" />
            <span>{{ formMessage }}</span>
          </div>
          <div class="llm-config-field-group">
            <label for="llm-config-type" class="llm-config-field-label">
              {{ t('llm.config.modelType') }}
            </label>
            <BaseSelect
              id="llm-config-type"
              v-model="form.model_type"
              aria-describedby="llm-config-type-hint"
              :disabled="Boolean(editingId)"
              @change="onModelTypeChange"
            >
              <option value="llm">{{ t('llm.config.chatModel') }}</option>
              <option value="decision">
                {{ t('llm.config.decisionModel') }}
              </option>
            </BaseSelect>
            <p id="llm-config-type-hint" class="llm-config-field-hint">
              {{ t('llm.config.modelTypeHint') }}
            </p>
          </div>
          <div class="llm-config-provider-model llm-config-field-group">
            <div>
              <label for="llm-config-provider" class="llm-config-field-label">
                {{ t('llm.config.providerColumn') }}
              </label>
              <BaseSelect
                id="llm-config-provider"
                v-model="form.provider"
                class="llm-config-provider"
                @change="onProviderChange"
              >
                <option
                  v-for="p in providersFromModels"
                  :key="p.id"
                  :value="p.id"
                >
                  {{ p.label }}
                </option>
                <template #option="{ option }">
                  <span class="flex items-center gap-2">
                    <ProviderIcon
                      :provider="option.value"
                      :icon="providerIconUrl(option.value)"
                      size="sm"
                      aria-hidden="true"
                    />
                    <span>{{ option.label }}</span>
                  </span>
                </template>
              </BaseSelect>
            </div>
            <div>
              <label for="llm-config-model" class="llm-config-field-label">
                {{ t('llm.config.modelName') }}
              </label>
              <BaseSelect
                id="llm-config-model"
                :model-value="modelSelectValue"
                :menu-min-width="224"
                @update:model-value="selectModel"
              >
                <option
                  v-if="
                    selectedCatalogModel &&
                    !modelOptionDetails.has(modelSelectValue)
                  "
                  :value="modelSelectValue"
                  disabled
                >
                  {{ selectedCatalogModel.label }}
                </option>
                <option
                  v-for="model in selectableModels"
                  :key="model.id"
                  :value="model.id"
                >
                  {{ model.label }}
                </option>
                <option :value="CUSTOM_MODEL_OPTION">
                  {{ t('llm.config.modelCustom') }}
                </option>
                <template #selected>{{ modelSelectTriggerLabel }}</template>
                <template #option="{ option }">
                  <span class="block font-medium">{{ option.label }}</span>
                  <span
                    v-if="
                      modelOptionDetails.get(option.value)?.capabilities.length
                    "
                    class="mt-1 flex flex-wrap gap-1"
                  >
                    <span
                      v-for="cap in modelOptionDetails.get(option.value)
                        .capabilities"
                      :key="cap"
                      class="inline-flex rounded px-1.5 py-0.5 text-xs font-medium"
                      :class="capabilityTagClass(cap)"
                    >
                      {{ capabilityLabel(cap) }}
                    </span>
                  </span>
                  <span
                    v-if="modelOptionDetails.get(option.value)?.price"
                    class="mt-1 block text-xs text-theme-muted"
                  >
                    {{ modelOptionDetails.get(option.value).price }}
                  </span>
                </template>
              </BaseSelect>
              <div v-if="isCustomModel" class="mt-2">
                <input
                  v-model="form.config.model"
                  type="text"
                  class="llm-config-entry"
                  :aria-label="t('llm.config.modelCustom')"
                  :placeholder="t('llm.config.modelPlaceholder')"
                />
              </div>
            </div>
          </div>
          <div v-if="requiresAccountId" class="llm-config-field-group">
            <label for="llm-account-id" class="llm-config-field-label">
              {{ t('llm.config.accountId') }}
            </label>
            <input
              id="llm-account-id"
              v-model="form.config.account_id"
              type="text"
              :required="!form.config.api_base"
              pattern="[a-fA-F0-9]{32}"
              class="llm-config-entry"
              :placeholder="t('llm.config.accountIdPlaceholder')"
            />
          </div>
          <div class="llm-config-field-group">
            <label for="llm-api-base" class="llm-config-field-label">
              {{ t('llm.config.apiBaseField') }}
              <span v-if="!requiresApiBase" class="llm-config-field-optional">
                {{ t('llm.config.optionalField') }}
              </span>
            </label>
            <input
              id="llm-api-base"
              :value="form.config.api_base || accountApiBase"
              @input="form.config.api_base = $event.target.value"
              type="url"
              :required="requiresApiBase"
              class="llm-config-entry"
              :placeholder="defaultApiBasePlaceholder"
            />
          </div>
          <div v-if="requiresApiKey" class="llm-config-field-group">
            <label for="llm-api-key" class="llm-config-field-label">
              {{
                t(
                  form.model_type === 'decision' &&
                    form.provider === 'cloudflare'
                    ? 'llm.config.apiToken'
                    : 'llm.config.apiKey'
                )
              }}
            </label>
            <div class="relative">
              <input
                id="llm-api-key"
                v-model="form.config.api_key"
                :type="
                  canRevealCredential && showCredential ? 'text' : 'password'
                "
                autocomplete="off"
                spellcheck="false"
                autocapitalize="none"
                aria-describedby="llm-config-credential-hint"
                class="llm-config-entry llm-config-credential-input"
                :placeholder="
                  t(
                    editingId
                      ? 'llm.config.apiKeyPlaceholder'
                      : 'llm.config.apiCredentialPlaceholder'
                  )
                "
              />
              <button
                type="button"
                class="llm-config-credential-toggle"
                :disabled="!canRevealCredential"
                :aria-label="
                  t(
                    showCredential
                      ? 'llm.config.hideCredential'
                      : 'llm.config.showCredential'
                  )
                "
                aria-controls="llm-api-key"
                @click="showCredential = !showCredential"
              >
                <EyeOff v-if="showCredential" :size="14" aria-hidden="true" />
                <Eye v-else :size="14" aria-hidden="true" />
              </button>
            </div>
            <p id="llm-config-credential-hint" class="llm-config-field-hint">
              {{
                t(
                  form.model_type === 'decision'
                    ? 'llm.config.bearerCredentialHint'
                    : 'llm.config.apiCredentialHint'
                )
              }}
            </p>
          </div>

          <section
            v-if="selectedModelInfo || form.model_type !== 'decision'"
            class="llm-config-capabilities"
            aria-labelledby="llm-config-capabilities-heading"
          >
            <h3
              id="llm-config-capabilities-heading"
              class="llm-config-capability-heading"
            >
              {{ t('llm.config.capabilities') }}
            </h3>
            <ul
              v-if="selectedModelCapabilityLabels.length"
              class="llm-config-capability-pills"
              role="list"
            >
              <li v-for="label in selectedModelCapabilityLabels" :key="label">
                {{ label }}
              </li>
            </ul>
            <label
              v-if="isCustomProvider && form.model_type !== 'decision'"
              class="llm-config-vision-option"
            >
              <input
                type="checkbox"
                :checked="form.config.vision === true"
                class="h-4 w-4 shrink-0 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                aria-labelledby="llm-config-vision-label"
                aria-describedby="llm-config-vision-hint"
                @change="updateParameterValue('vision', $event.target.checked)"
              />
              <span>
                <span
                  id="llm-config-vision-label"
                  class="block text-xs font-semibold text-theme-secondary"
                >
                  {{ t('llm.config.confirmVisionSupport') }}
                </span>
                <span
                  id="llm-config-vision-hint"
                  class="block text-xs text-theme-muted"
                >
                  {{ t('llm.config.confirmVisionSupportHint') }}
                </span>
              </span>
            </label>
            <p
              v-else-if="
                form.model_type !== 'decision' &&
                !selectedModelInfo?.capabilities.includes('vision')
              "
              class="llm-config-capability-details"
            >
              {{ t('llm.config.visionNotDetected') }}
            </p>
          </section>

          <div class="llm-config-default-row">
            <div>
              <strong id="llm-config-default-label">
                {{ t('llm.config.defaultModelSwitch') }}
              </strong>
              <small id="llm-config-default-hint">
                {{
                  t(
                    form.is_active
                      ? 'llm.config.defaultModelHint'
                      : 'llm.config.defaultModelInactive'
                  )
                }}
              </small>
            </div>
            <button
              type="button"
              role="switch"
              aria-labelledby="llm-config-default-label"
              aria-describedby="llm-config-default-hint"
              :aria-checked="form.is_default"
              :disabled="!form.is_active || formSaving"
              @click="form.is_default = !form.is_default"
            >
              <span aria-hidden="true" />
            </button>
          </div>

          <div
            v-if="formMessage && formMessageIsTest"
            ref="testResultElement"
            class="llm-config-test-result"
            :class="{ 'is-success': formMessageSuccess }"
            :role="formMessageSuccess ? 'status' : 'alert'"
          >
            <CircleCheck
              v-if="formMessageSuccess"
              :size="16"
              aria-hidden="true"
            />
            <TriangleAlert v-else :size="16" aria-hidden="true" />
            <span>{{ formMessage }}</span>
          </div>

          <div
            v-if="
              selectedModelInfo?.max_input_tokens ||
              selectedModelInfo?.max_output_tokens ||
              selectedModelPrice
            "
            class="llm-config-capability-details llm-config-model-metadata"
          >
            <span v-if="selectedModelInfo.max_input_tokens">
              {{ t('llm.config.maxInputTokens') }}:
              {{ selectedModelInfo.max_input_tokens.toLocaleString() }}
            </span>
            <span v-if="selectedModelInfo.max_output_tokens">
              {{ t('llm.config.maxOutputTokens') }}:
              {{ selectedModelInfo.max_output_tokens.toLocaleString() }}
            </span>
            <span v-if="selectedModelPrice">
              {{ t('llm.config.referencePrice') }} {{ selectedModelPrice }}
            </span>
          </div>

          <div v-if="embedded" class="llm-config-setup-test">
            <BaseButton
              type="button"
              size="sm"
              variant="outline"
              class="llm-config-test-trigger"
              :aria-disabled="testLoading"
              :aria-busy="testLoading"
              @click="testConnection"
            >
              <RefreshCw
                :size="14"
                :class="{ 'motion-safe:animate-spin': testLoading }"
                aria-hidden="true"
              />
              {{ t('llm.config.testConnection') }}
            </BaseButton>
          </div>

          <details
            v-if="advancedEditableParams.length"
            class="llm-config-disclosure"
            @invalid.capture="$event.currentTarget.open = true"
          >
            <summary>
              {{ t('llm.config.advancedOptions') }}
              <ChevronDown :size="14" aria-hidden="true" />
            </summary>
            <div class="grid grid-cols-1 gap-3 px-3 pb-3 sm:grid-cols-2">
              <div
                v-for="parameter in advancedEditableParams"
                :key="parameter"
                class="flex min-w-0 flex-col"
              >
                <label
                  :for="`llm-config-param-${parameter}`"
                  class="mb-1 block break-words text-xs font-medium text-theme-secondary"
                  :title="parameter"
                >
                  {{ parameterLabel(parameter) }}
                </label>
                <input
                  :id="`llm-config-param-${parameter}`"
                  :value="form.config[parameter]"
                  :type="parameterInputType(parameter)"
                  :step="parameterInputStep(parameter)"
                  :min="parameterInputMin(parameter)"
                  :max="parameterInputMax(parameter)"
                  class="llm-config-entry"
                  :placeholder="parameterPlaceholder(parameter)"
                  @input="updateParameterValue(parameter, $event.target.value)"
                />
              </div>
            </div>
          </details>

          <details
            v-if="form.model_type === 'llm' && !managedInFallbackDrawer"
            class="llm-config-disclosure"
          >
            <summary>
              {{ t('llm.config.fallbackModels') }}
              <ChevronDown :size="14" aria-hidden="true" />
            </summary>
            <p class="px-3 text-xs text-theme-muted">
              {{ t('llm.config.fallbackModelsHint') }}
            </p>
            <div class="mt-3 grid grid-cols-1 gap-3 px-3 pb-3 sm:grid-cols-3">
              <BaseSelect
                v-for="(_, index) in fallbackRefs"
                :key="index"
                v-model="fallbackRefs[index]"
                :label="
                  t('llm.config.fallbackModelOrder', { order: index + 1 })
                "
              >
                <option value="">{{ t('llm.config.noFallback') }}</option>
                <option
                  v-for="candidate in fallbackCandidates(index)"
                  :key="candidate.uuid"
                  :value="candidate.uuid"
                >
                  {{ candidate.config?.model || candidate.uuid }} ({{
                    candidate.provider
                  }})
                </option>
              </BaseSelect>
            </div>
          </details>
        </form>
        <template #footer>
          <div
            v-if="!embedded && formMessage && !formMessageIsTest"
            class="llm-config-form-message"
            :class="{ 'is-success': formMessageSuccess }"
            :role="formMessageSuccess ? 'status' : 'alert'"
          >
            {{ formMessage }}
          </div>
          <div
            class="llm-config-form-actions"
            :class="{ 'is-setup': embedded }"
          >
            <BaseButton
              v-if="embedded"
              type="button"
              variant="outline"
              :disabled="formSaving"
              @click="closeConfigModal"
            >
              {{ t('common.cancel') }}
            </BaseButton>
            <BaseButton
              type="submit"
              form="llm-config-form"
              :variant="continueLabel ? 'outline' : 'primary'"
              :loading="formSaving"
              :disabled="submitDisabled"
              @click.prevent="submitConfigForm()"
            >
              {{
                !embedded || editingId
                  ? t('common.save')
                  : t('llm.config.addConfig')
              }}
            </BaseButton>
            <BaseButton
              v-if="!embedded"
              type="button"
              variant="outline"
              class="llm-config-test-trigger"
              :aria-disabled="testLoading"
              :aria-busy="testLoading"
              @click="testConnection"
            >
              <RefreshCw
                :size="14"
                :class="{ 'motion-safe:animate-spin': testLoading }"
                aria-hidden="true"
              />
              {{ t('llm.config.testConnection') }}
            </BaseButton>
            <BaseButton
              v-if="!embedded"
              type="button"
              variant="outline"
              :disabled="formSaving"
              @click="closeConfigModal"
            >
              {{ t('common.cancel') }}
            </BaseButton>
            <BaseButton
              v-if="continueLabel"
              type="button"
              :loading="formSaving"
              :disabled="submitDisabled"
              @click="submitConfigForm(true)"
              >{{ continueLabel }}</BaseButton
            >
          </div>
        </template>
      </BaseDrawer>
    </div>
  </component>
</template>

<script setup>
/**
 * LLM Configuration: Provider -> Model selection with capability tags.
 * API Base URL below model selection; defaults to official URL for the provider.
 */
import {
  ChevronDown,
  CircleCheck,
  CirclePlay,
  Eye,
  EyeOff,
  GitBranch,
  KeyRound,
  Pencil,
  Plus,
  Power,
  PowerOff,
  RefreshCw,
  Search,
  Star,
  Trash2,
  TriangleAlert
} from '@lucide/vue'
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { llmAdminApi } from '@/admin/api'
import { DEFAULT_LLM_REQUEST_TIMEOUT_SECONDS } from '@/admin/api/llmTimeout'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import ProviderIcon from '@/components/llm/ProviderIcon.vue'
import {
  modelParamSchema,
  decisionAccountApiBase,
  decisionEditableParams,
  modelProviderOptions,
  selectableChatModels,
  selectableDecisionModels
} from '@/components/llm/providerModels.js'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import TableBulkActions from '@/components/ui/TableBulkActions.vue'
import ModelFallbackDrawer from './ModelFallbackDrawer.vue'
import { readFallbackOrder } from './modelFallbackOrder'
import { useTableSelection } from '@/composables/useTableSelection'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import { extractErrorMessage } from '@/utils/api'
import { modelErrorMessage } from '@/utils/modelErrors'
import { lensRequestErrorCode } from '@/utils/lensNodeErrors'

const props = defineProps({
  embedded: Boolean,
  continueLabel: { type: String, default: '' }
})
const emit = defineEmits(['saved', 'close'])
const configPage = ref(null)
const configFormElement = ref(null)
const userStore = useUserStore()
const canManageModels = computed(
  () => userStore.delegation?.mode !== 'readonly'
)

const PROVIDER_LABELS = {
  agione: 'AGIOne',
  openai: 'OpenAI',
  openai_compatible: 'OpenAI Compatible',
  azure_openai: 'Azure OpenAI',
  gemini: 'Google Gemini',
  anthropic: 'Anthropic',
  mistral: 'Mistral',
  dashscope: 'Dashscope (Qwen)',
  deepseek: 'DeepSeek',
  xai: 'xAI (Grok)',
  minimax: 'MiniMax',
  moonshot: 'Moonshot (Kimi)',
  zai: 'Z.AI (GLM)',
  volcengine: 'Volcengine (Doubao)',
  meta_llama: 'Meta Llama',
  amazon_nova: 'Amazon Nova',
  nvidia_nim: 'NVIDIA NIM',
  openrouter: 'OpenRouter'
}

const CORE_CONFIG_PARAMS = new Set(['api_base', 'api_key', 'model'])
const COMMON_EDITABLE_PARAMS = [
  'api_base',
  'api_key',
  'model',
  'max_tokens',
  'temperature',
  'top_p',
  'request_timeout_seconds'
]
const CUSTOM_EDITABLE_PARAMS = [...COMMON_EDITABLE_PARAMS, 'vision']
const GLOBAL_PARAM_DEFAULTS = {
  max_tokens: 16384,
  temperature: 0.7,
  top_p: 1,
  request_timeout_seconds: DEFAULT_LLM_REQUEST_TIMEOUT_SECONDS
}
const PARAM_LABEL_KEYS = {
  api_version: 'apiVersion',
  deployment: 'deployment',
  max_tokens: 'maxOutputTokens',
  request_timeout_seconds: 'requestTimeoutSeconds',
  vision: 'visionCapability',
  temperature: 'temperature',
  top_p: 'topP',
  account_id: 'accountId',
  num_retries: 'numRetries'
}
const NUMERIC_PARAM_RULES = {
  max_tokens: { min: 1, step: 1 },
  request_timeout_seconds: { min: 1, step: 1 },
  temperature: { min: 0, max: 2, step: 0.1 },
  top_p: { min: 0, max: 1, step: 0.1 },
  num_retries: { min: 0, step: 1 }
}

function providerLabel(provider) {
  return PROVIDER_LABELS[provider] || provider || '–'
}

function formErrorMessage(error, fallback) {
  return extractErrorMessage(error, fallback)
}

function maskApiKey(value) {
  if (!value || typeof value !== 'string') return '–'
  const key = value.trim()
  if (!key) return '–'
  if (key.includes('***')) return key
  if (key.length <= 8) return '***'
  return `${key.slice(0, 4)}***${key.slice(-4)}`
}

const { t, te } = useI18n()
const { showError, showSuccess } = useToast()

const loading = ref(true)
const metadataLoading = ref(true)
const metadataError = ref(false)
const configList = ref([])
const loadError = ref(false)
let listRequestId = 0
const statusFilter = ref('all')
const searchInput = ref('')
const searchField = ref(null)
const providerFilter = ref('')
const providerFilterLabel = computed(() => {
  const label = t('llm.config.provider')
  return providerFilter.value
    ? `${label}: ${providerLabel(providerFilter.value)}`
    : label
})
const hasFilters = computed(
  () =>
    !!(
      searchInput.value ||
      providerFilter.value ||
      statusFilter.value !== 'all'
    )
)

function clearFilters() {
  searchInput.value = ''
  providerFilter.value = ''
  statusFilter.value = 'all'
  nextTick(() => searchField.value?.focus())
}
const currentPage = ref(1)
const pageSize = ref(20)
const bulkLoadingKey = ref('')
const deleteTarget = ref(null)
const modelsData = ref({ providers: [], capability_labels: {} })
const providerSchemas = ref({})
const metadataReady = computed(
  () =>
    modelsData.value.providers.length > 0 &&
    Object.keys(providerSchemas.value).length > 0
)

const showConfigModal = ref(false)
const editingApiKey = ref('')
const showCredential = ref(false)
const showTestModal = ref(false)
const testConfigRow = ref(null)
const testPrompt = ref('')
const testDecisionQuestion = ref('')
const isDecisionTest = computed(
  () => testConfigRow.value?.model_type === 'decision'
)
const testMaxTokens = ref(2048)
const testCallLoading = ref(false)
const testCallResult = ref(null)
const testStreaming = ref(true)
const streamingContent = ref('')
const streamingThinking = ref('')
const testCallAbortController = ref(null)
const editingId = ref(null)
const originalDefault = ref(false)
const formSaving = ref(false)
const testLoading = ref(false)
const testResultElement = ref(null)
const formMessage = ref('')
const formMessageIsTest = ref(false)
const formMessageSuccess = ref(false)
const setupFormAlert = ref(null)
const connectionTestedSuccess = ref(false)
let connectionTestRevision = 0
const fallbackRefs = ref(['', '', ''])
const fallbackTarget = ref(null)
let fallbackTrigger = null

function fallbackModelName(id) {
  return (
    configList.value.find((config) => config.uuid === id)?.config?.model || id
  )
}

function fallbackLabel(row) {
  const refs = readFallbackOrder(row)
  return refs.length
    ? refs.map(fallbackModelName).join(' → ')
    : t('llm.config.noFallback')
}

function fallbackSummary(row) {
  const refs = readFallbackOrder(row)
  return refs.length
    ? t('llm.config.fallbackSummary', {
        count: refs.length,
        model: fallbackModelName(refs[0]) + (refs.length > 1 ? ' …' : '')
      })
    : t('llm.config.openFallbackOrder')
}

function openFallbackDrawer(row, trigger) {
  if (row.model_type !== 'llm') return
  fallbackTrigger = trigger
  fallbackTarget.value = row
}

function closeFallbackDrawer() {
  const trigger = fallbackTrigger
  fallbackTrigger = null
  fallbackTarget.value = null
  nextTick(() => {
    if (trigger?.getClientRects().length) trigger.focus()
    else searchField.value?.focus()
  })
}

function onFallbackSaved(row) {
  configList.value = configList.value.map((item) =>
    item.uuid === row.uuid ? row : item
  )
  closeFallbackDrawer()
  showSuccess(t('llm.config.saveSuccess'))
}

function catalogHasVision(row) {
  return getRowCapabilities(row).includes('vision')
}

function fallbackCandidates(index) {
  return configList.value.filter(
    (candidate) =>
      candidate.is_active &&
      candidate.model_type === 'llm' &&
      candidate.uuid !== editingId.value &&
      !fallbackRefs.value.some(
        (ref, slot) => slot !== index && ref === candidate.uuid
      )
  )
}

const form = reactive({
  provider: 'openai',
  model_type: 'llm',
  config: {
    api_key: '',
    api_base: '',
    model: '',
    deployment: '',
    api_version: '2024-02-15-preview',
    max_tokens: null,
    temperature: null,
    top_p: null,
    request_timeout_seconds: null
  },
  is_active: true,
  is_default: false
})

function invalidateConnectionTest() {
  connectionTestRevision += 1
  connectionTestedSuccess.value = false
  if (formMessageIsTest.value) formMessage.value = ''
}

watch(
  [() => form.provider, () => form.model_type, () => form.config, fallbackRefs],
  invalidateConnectionTest,
  { deep: true, flush: 'sync' }
)

const providersFromModels = computed(() => {
  return modelProviderOptions(
    modelsData.value?.providers,
    providerSchemas.value,
    form.model_type
  ).map((p) => ({
    id: p.id,
    label: p.label
  }))
})

// Provider logo URLs come from the provider catalog (agentcore) so provider
// branding is single-sourced; the icon component falls back to its bundled
// lobehub set when the catalog has no icon.
const providerIconUrls = computed(() => {
  const map = {}
  for (const p of modelsData.value?.providers || []) {
    const id = (p.id || '').toLowerCase()
    if (id && p.icon) map[id] = p.icon
  }
  return map
})

function providerIconUrl(provider) {
  return providerIconUrls.value[(provider || '').toLowerCase()] || ''
}

const currentProviderSchema = computed(() =>
  modelParamSchema(providerSchemas.value, form.provider, form.model_type)
)

const managedInFallbackDrawer = computed(
  () => !props.embedded && Boolean(editingId.value) && form.model_type === 'llm'
)
const fallbackRuntimeFields = new Set([
  'request_timeout_seconds',
  'num_retries'
])
const advancedEditableParams = computed(() =>
  getProviderEditableParams(form.provider).filter(
    (parameter) =>
      !CORE_CONFIG_PARAMS.has(parameter) &&
      parameter !== 'vision' &&
      parameter !== 'account_id' &&
      !(managedInFallbackDrawer.value && fallbackRuntimeFields.has(parameter))
  )
)

const requiresAccountId = computed(
  () =>
    form.model_type === 'decision' &&
    currentProviderSchema.value.requires_account_id === true
)
const requiresApiKey = computed(() =>
  getProviderEditableParams(form.provider).includes('api_key')
)
const canRevealCredential = computed(
  () =>
    requiresApiKey.value &&
    Boolean(form.config.api_key) &&
    form.config.api_key !== editingApiKey.value
)
watch(canRevealCredential, (canReveal) => {
  if (!canReveal) showCredential.value = false
})
const accountApiBase = computed(() =>
  form.model_type === 'decision'
    ? decisionAccountApiBase(
        currentProviderSchema.value,
        form.config.account_id
      )
    : ''
)

const isCustomProvider = computed(() => form.provider === 'openai_compatible')

const currentProviderModels = computed(() => {
  if (form.model_type === 'decision')
    return selectableDecisionModels(currentProviderSchema.value)
  const list = (modelsData.value?.providers || []).find(
    (p) => (p.id || '').toLowerCase() === (form.provider || '').toLowerCase()
  )
  return list?.models || []
})

// Each model type uses its own catalog and parameter schema.
const selectableModels = computed(() =>
  form.model_type === 'decision'
    ? currentProviderModels.value
    : selectableChatModels(currentProviderModels.value)
)

const defaultApiBaseForProvider = computed(() => {
  if (currentProviderSchema.value?.default_api_base) {
    return currentProviderSchema.value.default_api_base
  }
  const p = (modelsData.value?.providers || []).find(
    (x) => (x.id || '').toLowerCase() === (form.provider || '').toLowerCase()
  )
  return p?.default_api_base || ''
})
const requiresApiBase = computed(
  () =>
    form.model_type === 'decision' &&
    !defaultApiBaseForProvider.value &&
    !requiresAccountId.value
)

const defaultApiBasePlaceholder = computed(() => {
  if (requiresAccountId.value)
    return (
      accountApiBase.value ||
      'https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run'
    )
  return (
    defaultApiBaseForProvider.value ||
    t(
      form.model_type === 'decision'
        ? 'llm.config.decisionApiBasePlaceholder'
        : 'llm.config.apiBasePlaceholder'
    )
  )
})

const CUSTOM_MODEL_OPTION = '__custom__'
const selectedCatalogModel = computed(() => {
  const id = (form.config.model || '').trim()
  return (
    id && currentProviderModels.value.find((m) => (m.id || '').trim() === id)
  )
})
const isCustomModel = computed(() => !selectedCatalogModel.value)
const modelSelectValue = computed(
  () => selectedCatalogModel.value?.id ?? CUSTOM_MODEL_OPTION
)
const modelSelectTriggerLabel = computed(() => {
  if (selectedCatalogModel.value) return selectedCatalogModel.value.label
  const custom = t('llm.config.modelCustom')
  return form.config.model ? `${custom} ${form.config.model}` : custom
})
const modelOptionDetails = computed(
  () =>
    new Map(
      selectableModels.value.map((model) => [
        model.id,
        {
          capabilities: model.capabilities || [],
          price: refPriceLine(model.reference_pricing)
        }
      ])
    )
)

const submitDisabled = computed(() => {
  if (!editingId.value && !connectionTestedSuccess.value) {
    return true
  }
  return false
})

const testModalTitle = computed(() => {
  const row = testConfigRow.value
  if (!row) return t('llm.config.testCall')
  const prov = providerLabel(row.provider)
  const model = row.config?.model || '–'
  return `${t('llm.config.testCall')} · ${prov} / ${model}`
})

const testCallOk = computed(() => testCallResult.value?.ok === true)
const testCallContent = computed(() => testCallResult.value?.content ?? '')
const testCallDetail = computed(
  () =>
    modelErrorMessage(testCallResult.value?.detail, t) ||
    t('llm.config.testFailed')
)
const testCallUsage = computed(() => testCallResult.value?.usage ?? null)

const statusTabs = computed(() => [
  { value: 'all', label: t('llm.config.all') },
  { value: 'active', label: t('llm.config.filterActive') },
  { value: 'inactive', label: t('llm.config.filterInactive') }
])
const providerOptions = computed(() =>
  [
    ...new Set(configList.value.map((row) => row.provider).filter(Boolean))
  ].sort((a, b) => providerLabel(a).localeCompare(providerLabel(b)))
)
const filteredConfigList = computed(() => {
  const query = searchInput.value.trim().toLocaleLowerCase()
  return configList.value.filter((row) => {
    const matchesStatus =
      statusFilter.value === 'all' ||
      (statusFilter.value === 'active' ? row.is_active : !row.is_active)
    const matchesProvider =
      !providerFilter.value || row.provider === providerFilter.value
    const matchesSearch =
      !query ||
      [row.provider, providerLabel(row.provider), row.config?.model].some(
        (value) =>
          String(value || '')
            .toLocaleLowerCase()
            .includes(query)
      )
    return matchesStatus && matchesProvider && matchesSearch
  })
})
const totalPages = computed(() =>
  Math.max(1, Math.ceil(filteredConfigList.value.length / pageSize.value))
)
const pagedConfigList = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredConfigList.value.slice(start, start + pageSize.value)
})
watch([statusFilter, searchInput, providerFilter], () => {
  currentPage.value = 1
})
watch(totalPages, (pages) => {
  currentPage.value = Math.min(currentPage.value, pages)
})

const {
  allSelected,
  clearSelection,
  selectedIds,
  selectedRows,
  setAllSelected,
  setRowSelected,
  someSelected
} = useTableSelection(pagedConfigList, (row) => row.uuid || row.id)

const bulkActions = computed(() => [
  {
    key: 'enable',
    label: t('llm.config.enable'),
    icon: Power
  },
  {
    key: 'disable',
    label: t('llm.config.disable'),
    icon: PowerOff,
    variant: 'danger',
    confirm: true
  },
  {
    key: 'delete',
    label: t('common.delete'),
    icon: Trash2,
    variant: 'danger',
    confirm: true
  }
])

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

function unwrapMarkdownIfCodeBlock(raw) {
  if (typeof raw !== 'string' || !raw.trim()) return raw
  const trimmed = raw.trim()
  const openMatch = trimmed.match(/^```(?:markdown|md)?\s*\n?/i)
  const closeMatch = trimmed.match(/\n?```\s*$/)
  if (
    openMatch &&
    closeMatch &&
    trimmed.length > openMatch[0].length + closeMatch[0].length
  ) {
    return trimmed
      .slice(openMatch[0].length, trimmed.length - closeMatch[0].length)
      .trim()
  }
  return raw
}

const markdownContentForTest = computed(() => {
  const src =
    testCallLoading.value && testStreaming.value
      ? streamingContent.value
      : testCallContent.value
  return unwrapMarkdownIfCodeBlock(src || '')
})

const selectedModelInfo = computed(() => {
  const m = selectedCatalogModel.value
  if (!m) return null
  return {
    capabilities: m.capabilities || [],
    max_input_tokens: m.max_input_tokens,
    max_output_tokens: m.max_output_tokens,
    reference_pricing: m.reference_pricing || null
  }
})

const selectedModelPrice = computed(() =>
  refPriceLine(selectedModelInfo.value?.reference_pricing)
)

const selectedModelCapabilityLabels = computed(() => {
  const capabilities = selectedModelInfo.value?.capabilities || []
  const modalities = modalityCapabilityLabels(capabilities)
  const qualifiers = modalities.length
    ? capabilities.filter(
        (cap) => !['text-to-text', 'text-to-image', 'vision'].includes(cap)
      )
    : capabilities
  return [...new Set([...modalities, ...qualifiers.map(capabilityLabel)])]
})

function capabilityLabel(capKey) {
  const message = `llm.config.catalogCapability.${capKey}`
  if (te(message)) return t(message)
  const labels = modelsData.value?.capability_labels || {}
  return labels[capKey] || capKey
}

const CAP_TAG_CLASSES = {
  'text-to-text': 'bg-sky-100 text-sky-800',
  code: 'bg-emerald-100 text-emerald-800',
  vision: 'bg-violet-100 text-violet-800',
  multimodal: 'bg-indigo-100 text-indigo-800',
  'text-to-image': 'bg-amber-100 text-amber-800',
  'long-context': 'bg-orange-100 text-orange-800',
  'low-cost': 'bg-slate-100 text-slate-600',
  embedding: 'bg-teal-100 text-teal-800',
  reasoning: 'bg-rose-100 text-rose-800'
}

function capabilityTagClass(capKey) {
  return CAP_TAG_CLASSES[capKey] || 'bg-gray-100 text-gray-700'
}

function formatRefPrice(num) {
  if (num == null || typeof num !== 'number') return '–'
  return num % 1 === 0 ? String(num) : num.toFixed(2)
}

function refPriceLine(rp) {
  if (!rp || (rp.input_usd_per_1m == null && rp.output_usd_per_1m == null))
    return ''
  const inStr =
    rp.input_usd_per_1m != null
      ? `$${formatRefPrice(rp.input_usd_per_1m)}/1M in`
      : ''
  const outStr =
    rp.output_usd_per_1m != null
      ? `$${formatRefPrice(rp.output_usd_per_1m)}/1M out`
      : ''
  return [inStr, outStr].filter(Boolean).join(' · ')
}

function selectModel(modelId) {
  form.config.model = modelId === CUSTOM_MODEL_OPTION ? '' : modelId
}

function getRowCapabilities(row) {
  const provider = (row.provider || '').toLowerCase()
  const modelId = (row.config?.model || '').trim()
  if (!modelId) return []
  const prov = (modelsData.value?.providers || []).find(
    (p) => (p.id || '').toLowerCase() === provider
  )
  const model = prov?.models?.find((m) => (m.id || '').trim() === modelId)
  return model?.capabilities || []
}

function rowCapabilitiesLabel(row) {
  return getRowCapabilities(row).map(capabilityLabel).join(' · ')
}

function rowCapabilityLines(row) {
  const capabilities = getRowCapabilities(row)
  const modalities = modalityCapabilityLabels(capabilities)
  return modalities.length ? modalities : [rowCapabilitiesLabel(row)]
}

function modalityCapabilityLabels(capabilities) {
  const generatesText = capabilities.includes('text-to-text')
  const generatesImage = capabilities.includes('text-to-image')
  if (!generatesText && !generatesImage) return []

  const text = t('llm.config.capabilityText')
  const image = t('llm.config.capabilityImage')
  const textAndImage = t('llm.config.capabilityTextAndImage')
  return [
    t('llm.config.capabilityInput', {
      value: capabilities.includes('vision') ? textAndImage : text
    }),
    t('llm.config.capabilityOutput', {
      value:
        generatesText && generatesImage
          ? textAndImage
          : generatesText
            ? text
            : image
    })
  ]
}

function getProviderEditableParams(provider, modelType = form.model_type) {
  if (modelType === 'decision')
    return decisionEditableParams(
      modelParamSchema(providerSchemas.value, provider, modelType)
    )
  if (provider === 'openai_compatible') {
    return CUSTOM_EDITABLE_PARAMS
  }
  const editableParams = providerSchemas.value[provider]?.editable_params
  if (Array.isArray(editableParams) && editableParams.length) {
    return editableParams
  }
  if (provider === 'azure_openai') {
    return [
      'api_base',
      'api_key',
      'deployment',
      'model',
      'api_version',
      'max_tokens',
      'temperature',
      'top_p',
      'request_timeout_seconds'
    ]
  }
  return COMMON_EDITABLE_PARAMS
}

function getParameterDefault(provider, parameter, modelType = form.model_type) {
  const schema = modelParamSchema(providerSchemas.value, provider, modelType)
  const providerDefault = schema[`default_${parameter}`]
  if (providerDefault !== null && providerDefault !== undefined) {
    return providerDefault
  }
  if (modelType === 'decision')
    return parameter === 'request_timeout_seconds' ? 3 : undefined
  return GLOBAL_PARAM_DEFAULTS[parameter]
}

function getRowModelParameters(row) {
  const config = row.config || {}
  return getProviderEditableParams(row.provider, row.model_type)
    .filter((parameter) => !CORE_CONFIG_PARAMS.has(parameter))
    .map((parameter) => {
      const configuredValue = config[parameter]
      const hasConfiguredValue =
        configuredValue !== null &&
        configuredValue !== undefined &&
        configuredValue !== ''
      return {
        name: parameter,
        value: hasConfiguredValue
          ? configuredValue
          : getParameterDefault(row.provider, parameter, row.model_type),
        isDefault: !hasConfiguredValue
      }
    })
    .filter(
      (parameter) => parameter.value !== null && parameter.value !== undefined
    )
}

function parameterLabel(parameter) {
  const labelKey = PARAM_LABEL_KEYS[parameter]
  return labelKey ? t(`llm.config.${labelKey}`) : parameter
}

function parameterInputType(parameter) {
  return NUMERIC_PARAM_RULES[parameter] ? 'number' : 'text'
}

function parameterInputStep(parameter) {
  return NUMERIC_PARAM_RULES[parameter]?.step
}

function parameterInputMin(parameter) {
  return NUMERIC_PARAM_RULES[parameter]?.min
}

function parameterInputMax(parameter) {
  return NUMERIC_PARAM_RULES[parameter]?.max
}

function parameterPlaceholder(parameter) {
  const defaultValue = getParameterDefault(form.provider, parameter)
  if (defaultValue !== null && defaultValue !== undefined) {
    return t('llm.config.defaultParameterPlaceholder', {
      value: defaultValue
    })
  }
  return t('llm.config.optionalParameterPlaceholder')
}

function updateParameterValue(parameter, value) {
  if (parameter === 'vision') {
    form.config[parameter] = value === true
    return
  }
  if (value === '') {
    form.config[parameter] = null
    return
  }
  form.config[parameter] = NUMERIC_PARAM_RULES[parameter]
    ? Number(value)
    : value
}

function onModelTypeChange() {
  fallbackRefs.value = ['', '', '']
  form.provider = form.model_type === 'decision' ? 'typesafe' : 'openai'
  form.config = { api_key: '', api_base: '', model: '' }
  onProviderChange()
}

function onProviderChange() {
  showCredential.value = false
  form.config.model =
    form.model_type === 'decision'
      ? currentProviderSchema.value?.default_model || ''
      : ''
  form.config.api_base = defaultApiBaseForProvider.value || ''
  const editableParams = new Set(getProviderEditableParams(form.provider))
  for (const parameter of Object.keys(form.config)) {
    if (!editableParams.has(parameter)) delete form.config[parameter]
  }
}

function resetForm() {
  fallbackRefs.value = ['', '', '']
  editingApiKey.value = ''
  showCredential.value = false
  form.provider = 'openai'
  form.model_type = 'llm'
  form.config = {
    api_key: '',
    api_base: '',
    model: '',
    deployment: '',
    api_version: '2024-02-15-preview',
    max_tokens: null,
    temperature: null,
    top_p: null,
    request_timeout_seconds: null
  }
  form.is_active = true
  form.is_default = false
  originalDefault.value = false
  formMessage.value = ''
  formMessageIsTest.value = false
  invalidateConnectionTest()
}

async function loadModels() {
  try {
    const data = await llmAdminApi.getLLMConfigModels()
    modelsData.value = {
      providers: data?.providers || [],
      capability_labels: data?.capability_labels || {}
    }
  } catch (e) {
    metadataError.value = true
    if (e?.response?.status !== 404) console.error(e)
    modelsData.value = { providers: [], capability_labels: {} }
  }
}

async function loadProviderSchemas() {
  try {
    const data = await llmAdminApi.getLLMConfigProviders()
    providerSchemas.value = data?.providers || {}
  } catch (e) {
    metadataError.value = true
    if (e?.response?.status !== 404) console.error(e)
    providerSchemas.value = {}
  }
}

async function loadAll() {
  const requestId = ++listRequestId
  loading.value = true
  loadError.value = false
  clearSelection()
  try {
    const data = await llmAdminApi.getLLMConfigAll({ model_type: 'all' })
    if (requestId === listRequestId)
      configList.value = Array.isArray(data) ? data : []
  } catch (e) {
    if (requestId === listRequestId) {
      if (e?.response?.status !== 404) console.error(e)
      loadError.value = true
    }
  } finally {
    if (requestId === listRequestId) loading.value = false
  }
}

function openAddModal() {
  if (!canManageModels.value) return
  editingId.value = null
  resetForm()
  form.config.api_base = defaultApiBaseForProvider.value || ''
  showConfigModal.value = true
}

async function editConfig(row) {
  if (!canManageModels.value) return
  if (metadataLoading.value || !metadataReady.value) {
    showError(t('llm.config.metadataLoadError'))
    return
  }
  editingId.value = row.uuid || row.id
  try {
    const data = await llmAdminApi.getLLMConfigDetail(row.uuid || row.id)
    if (!canManageModels.value) return
    form.model_type = data?.model_type || 'llm'
    form.provider = (data?.provider || 'openai').toLowerCase()
    const c = data?.config || {}
    const refs = readFallbackOrder(data)
    fallbackRefs.value = Array.from(
      { length: 3 },
      (_, index) => refs[index] || ''
    )
    editingApiKey.value = c.api_key || ''
    form.config = {
      ...c,
      api_key: c.api_key ?? '',
      api_base: c.api_base ?? '',
      model: c.model ?? '',
      deployment: c.deployment ?? '',
      api_version: c.api_version ?? '2024-02-15-preview',
      max_tokens: c.max_tokens ?? null,
      temperature: c.temperature ?? null,
      top_p: c.top_p ?? null,
      request_timeout_seconds: c.request_timeout_seconds ?? null
    }
    form.is_active = data?.is_active !== false
    form.is_default = form.is_active && data?.is_default === true
    originalDefault.value = form.is_default
  } catch (e) {
    formMessage.value = formErrorMessage(e, t('llm.config.loadError'))
    formMessageSuccess.value = false
  }
  if (canManageModels.value) showConfigModal.value = true
}

function closeConfigModal() {
  showConfigModal.value = false
  editingId.value = null
  resetForm()
}

function openTestModal(row) {
  testConfigRow.value = row
  testPrompt.value = ''
  testDecisionQuestion.value = t('llm.config.decisionTestQuestionDefault')
  testMaxTokens.value = 2048
  testCallResult.value = null
  streamingContent.value = ''
  showTestModal.value = true
}

function closeTestModal() {
  showTestModal.value = false
  testConfigRow.value = null
  testPrompt.value = ''
  testMaxTokens.value = 2048
  testCallResult.value = null
  streamingContent.value = ''
}

async function sendTestCall() {
  if (!canManageModels.value) return
  const row = testConfigRow.value
  if (!(row?.uuid || row?.id) || !testPrompt.value.trim()) return
  if (isDecisionTest.value && !testDecisionQuestion.value.trim()) return
  const boundedMaxTokens = Math.min(
    4096,
    Math.max(1, Number(testMaxTokens.value) || 2048)
  )
  testCallLoading.value = true
  testCallResult.value = null
  streamingContent.value = ''
  streamingThinking.value = ''
  testCallAbortController.value = null
  const body = {
    prompt: testPrompt.value.trim(),
    max_tokens: boundedMaxTokens,
    config_uuid: row.uuid || row.id
  }
  try {
    if (isDecisionTest.value) {
      const res = await llmAdminApi.postDecisionTest({
        config_uuid: row.uuid || row.id,
        input: testPrompt.value.trim(),
        questions: [
          {
            type: 'predicate',
            name: 'result',
            instructions: testDecisionQuestion.value.trim()
          }
        ]
      })
      testCallResult.value = {
        ...res,
        content: JSON.stringify(res.answers || [], null, 2)
      }
      return
    }
    if (testStreaming.value) {
      const controller = new AbortController()
      testCallAbortController.value = controller
      await llmAdminApi.postLLMConfigTestCallStream(
        body,
        {
          onChunk(content) {
            streamingContent.value += content
          },
          onReasoning(content) {
            streamingThinking.value += content
          },
          onDone(usage) {
            testCallResult.value = {
              ok: true,
              content: streamingContent.value,
              usage,
              streaming: true,
              thinking: streamingThinking.value
            }
            testCallLoading.value = false
            testCallAbortController.value = null
          },
          onError(detail) {
            if (detail === 'aborted') {
              testCallResult.value = {
                ok: true,
                content: streamingContent.value,
                streaming: true,
                stopped: true,
                thinking: streamingThinking.value
              }
            } else {
              testCallResult.value = {
                ok: false,
                detail: detail || t('llm.config.testFailed'),
                streaming: true
              }
            }
            testCallLoading.value = false
            testCallAbortController.value = null
          }
        },
        controller.signal
      )
      if (testCallResult.value === null) {
        testCallLoading.value = false
        testCallAbortController.value = null
      }
    } else {
      const res = await llmAdminApi.postLLMConfigTestCall(body)
      testCallResult.value =
        res && typeof res === 'object' && !Array.isArray(res)
          ? { ...res, streaming: false }
          : res
    }
  } catch (e) {
    if (e?.name === 'AbortError') {
      testCallResult.value = {
        ok: true,
        content: streamingContent.value,
        streaming: true,
        stopped: true,
        thinking: streamingThinking.value
      }
    } else {
      testCallResult.value = {
        ok: false,
        detail: lensRequestErrorCode(e),
        streaming: testStreaming.value
      }
    }
  } finally {
    testCallLoading.value = false
    testCallAbortController.value = null
  }
}

function stopTestCallStream() {
  if (testCallAbortController.value) {
    testCallAbortController.value.abort()
  }
}

function buildFormConfigPayload(includeEmpty = false) {
  const payload = {}
  const preserveFallbackDrawer = includeEmpty && managedInFallbackDrawer.value
  if (form.model_type === 'llm' && !preserveFallbackDrawer) {
    payload.fallback_model_uuids = fallbackRefs.value.filter(Boolean)
  }
  for (const parameter of getProviderEditableParams(form.provider)) {
    if (preserveFallbackDrawer && fallbackRuntimeFields.has(parameter)) continue
    const value = form.config[parameter]
    if (value !== null && value !== undefined && value !== '') {
      payload[parameter] = value
    } else if (
      includeEmpty &&
      parameter !== 'api_key' &&
      !CORE_CONFIG_PARAMS.has(parameter)
    ) {
      payload[parameter] = null
    }
  }
  return payload
}

async function testConnection(event) {
  if (
    !canManageModels.value ||
    testLoading.value ||
    !configFormElement.value?.reportValidity()
  )
    return
  const trigger = event?.currentTarget
  const revision = connectionTestRevision
  const isCurrentTest = () =>
    revision === connectionTestRevision && formMessageIsTest.value
  connectionTestedSuccess.value = false
  testLoading.value = true
  formMessage.value = ''
  formMessageIsTest.value = true
  try {
    const payload = {
      provider: form.provider,
      model_type: form.model_type,
      config: buildFormConfigPayload()
    }
    // When editing a saved config the form's api_key is the masked value from
    // the read API; send the config id so the server can resolve it from
    // storage instead of testing the mask as the key.
    if (editingId.value) {
      // The validation API checks required fields before resolving stored secrets.
      if (
        !payload.config.api_key &&
        requiresApiKey.value &&
        editingApiKey.value
      ) {
        payload.config.api_key = editingApiKey.value
      }
      if (typeof editingId.value === 'number') {
        payload.config_id = editingId.value
      } else {
        payload.config_uuid = editingId.value
      }
    }
    const res = await llmAdminApi.postLLMConfigTest(payload)
    if (!isCurrentTest()) return
    if (res?.ok) {
      formMessage.value = t('llm.config.testSuccess')
      formMessageSuccess.value = true
      connectionTestedSuccess.value = true
    } else {
      formMessage.value =
        modelErrorMessage(res?.detail, t) || t('llm.config.testFailed')
      formMessageSuccess.value = false
    }
  } catch (e) {
    if (!isCurrentTest()) return
    formMessage.value =
      modelErrorMessage(lensRequestErrorCode(e), t) ||
      t('llm.config.testFailed')
    formMessageSuccess.value = false
  } finally {
    testLoading.value = false
    if (trigger && isCurrentTest()) {
      await nextTick()
      if (
        isCurrentTest() &&
        (document.activeElement === trigger ||
          document.activeElement === document.body)
      ) {
        testResultElement.value?.scrollIntoView({ block: 'nearest' })
      }
    }
  }
}

async function submitConfigForm(advance = false) {
  if (
    !canManageModels.value ||
    formSaving.value ||
    submitDisabled.value ||
    !configFormElement.value?.reportValidity()
  )
    return
  const submittingControl = props.embedded ? document.activeElement : null
  formSaving.value = true
  formMessage.value = ''
  formMessageIsTest.value = false
  try {
    const body = {
      provider: form.provider,
      model_type: form.model_type,
      config: buildFormConfigPayload(Boolean(editingId.value)),
      is_active: form.is_active
    }
    if (form.is_active && form.is_default !== originalDefault.value) {
      body.is_default = form.is_default
    }
    if (editingId.value) {
      await llmAdminApi.putLLMConfigDetail(editingId.value, body)
    } else {
      body.scope = 'global'
      await llmAdminApi.postLLMConfig(body)
    }
    formMessage.value = t('llm.config.saveSuccess')
    formMessageSuccess.value = true
    const savedId = editingId.value
    const closingDrawer =
      savedId &&
      !props.embedded &&
      configFormElement.value?.closest('[data-drawer-panel]')
    emit('saved', { advance })
    closeConfigModal()
    await loadAll()
    if (closingDrawer) {
      await nextTick()
      const active = document.activeElement
      if (active === document.body || closingDrawer.contains(active)) {
        const selector = `[data-model-id="${CSS.escape(String(savedId))}"] .row-action-trigger`
        const trigger = Array.from(
          configPage.value?.querySelectorAll(selector) || []
        ).find((button) => button.getClientRects().length > 0)
        ;(trigger || searchField.value)?.focus()
      }
    }
  } catch (e) {
    formMessage.value = formErrorMessage(e, t('llm.config.saveError'))
    formMessageSuccess.value = false
    if (props.embedded) {
      await nextTick()
      if (
        document.activeElement === submittingControl ||
        document.activeElement === document.body
      )
        setupFormAlert.value?.focus()
    }
  } finally {
    formSaving.value = false
  }
}

async function setActive(row, value) {
  if (!(row?.uuid || row?.id)) return
  try {
    await updateActive(row, value)
    await loadAll()
  } catch (e) {
    showError(e?.response?.data?.detail || e?.message || t('common.error'))
  }
}

async function updateActive(row, value) {
  const id = row.uuid || row.id
  return llmAdminApi.putLLMConfigDetail(id, { is_active: value })
}

function rowActions(row) {
  return [
    {
      key: 'test',
      label: t('llm.config.testCall'),
      icon: CirclePlay
    },
    ...(row.is_active && row.scope === 'global' && !row.is_default
      ? [
          {
            key: 'default',
            label: t('llm.config.setAsDefault'),
            icon: Star
          }
        ]
      : []),
    {
      key: 'toggle',
      label: row.is_active ? t('llm.config.disable') : t('llm.config.enable'),
      icon: row.is_active ? PowerOff : Power,
      variant: row.is_active ? 'danger' : undefined
    },
    {
      key: 'edit',
      label: t('common.edit'),
      icon: Pencil
    },
    ...(row.model_type === 'llm'
      ? [
          {
            key: 'fallback',
            label: t('llm.config.openFallbackOrder'),
            icon: GitBranch
          }
        ]
      : []),
    {
      key: 'delete',
      label: t('common.delete'),
      icon: Trash2,
      variant: 'danger',
      divider: true
    }
  ]
}

function handleRowAction(action, row, trigger) {
  if (!canManageModels.value) return
  if (action === 'test') openTestModal(row)
  else if (action === 'default') setAsDefault(row)
  else if (action === 'toggle') setActive(row, !row.is_active)
  else if (action === 'edit') editConfig(row)
  else if (action === 'fallback') openFallbackDrawer(row, trigger)
  else deleteTarget.value = row
}

async function setAsDefault(row) {
  if (!(row?.uuid || row?.id) || row.scope !== 'global') return
  try {
    await llmAdminApi.putLLMConfigDetail(row.uuid || row.id, {
      is_default: true
    })
    await loadAll()
  } catch (e) {
    showError(e?.response?.data?.detail || e?.message || t('common.error'))
  }
}

async function deleteConfig(row) {
  if (!(row?.uuid || row?.id)) return
  await llmAdminApi.deleteLLMConfigDetail(row.uuid || row.id)
}

async function confirmDeleteConfig() {
  const row = deleteTarget.value
  if (!canManageModels.value || !row) return
  try {
    await deleteConfig(row)
    deleteTarget.value = null
    showSuccess(t('management.bulkDeleted', { count: 1 }))
    await loadAll()
  } catch (e) {
    showError(e?.response?.data?.detail || e?.message || t('common.error'))
  }
}

async function runBulkAction(action) {
  if (!canManageModels.value || bulkLoadingKey.value) return
  const targets = selectedRows.value.filter(
    (row) => action === 'delete' || row.is_active !== (action === 'enable')
  )
  if (!targets.length) {
    showError(t('management.noEligibleRows'))
    return
  }

  bulkLoadingKey.value = action
  try {
    await llmAdminApi.bulkMutateLLMConfigs(
      targets.map((row) => row.uuid || row.id),
      action
    )
    const messageKey =
      action === 'delete' ? 'management.bulkDeleted' : 'management.bulkUpdated'
    showSuccess(t(messageKey, { count: targets.length }))
    await loadAll()
  } catch (e) {
    showError(e?.response?.data?.detail || e?.message || t('common.error'))
  } finally {
    bulkLoadingKey.value = ''
  }
}

async function loadPage() {
  metadataLoading.value = true
  metadataError.value = false
  await Promise.all([loadProviderSchemas(), loadModels(), loadAll()])
  metadataLoading.value = false
  if (!metadataReady.value) showError(t('llm.config.metadataLoadError'))
}

watch(showConfigModal, (visible, previous) => {
  if (props.embedded && previous && !visible) emit('close')
})

watch(canManageModels, (allowed) => {
  if (allowed) return
  clearSelection()
  deleteTarget.value = null
  fallbackTarget.value = null
  fallbackTrigger = null
  if (showTestModal.value) {
    stopTestCallStream()
    closeTestModal()
  }
  if (showConfigModal.value) closeConfigModal()
})

onMounted(async () => {
  await loadPage()
  if (props.embedded) {
    if (metadataReady.value && canManageModels.value) openAddModal()
    else emit('close')
  }
})
</script>

<style scoped>
.llm-config-form {
  --llm-field-height: 34px;
  display: grid;
  align-content: start;
  gap: 14px;
}
.llm-config-provider-model {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.llm-config-disclosure {
  min-width: 0;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
}
.llm-config-disclosure > summary {
  display: flex;
  min-height: var(--llm-field-height);
  cursor: pointer;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 10px;
  color: var(--sl-text-secondary);
  font-size: 13px;
  font-weight: 600;
}
.llm-config-disclosure > summary::-webkit-details-marker {
  display: none;
}
.llm-config-disclosure > summary svg {
  flex-shrink: 0;
}
.llm-config-disclosure[open] > summary svg {
  transform: rotate(180deg);
}
.llm-config-form input:not([type='checkbox']),
.llm-config-form textarea {
  min-height: var(--llm-field-height);
  border-radius: 8px;
}
.llm-config-form input:not([type='checkbox']) {
  height: var(--llm-field-height);
}
.llm-config-form :deep(.sl-dropdown-trigger) {
  padding-inline: 10px 24px;
  border-radius: 8px;
  box-shadow: none;
  font-size: 13px;
}
.llm-config-form :deep(.sl-dropdown-trigger:not([aria-invalid='true'])) {
  border-color: var(--sl-border-strong);
}
.llm-config-form :deep(.sl-dropdown-trigger > svg) {
  inset-inline-end: 0;
  width: 12px;
  height: 12px;
  color: inherit;
}
.llm-config-form :deep(.sl-dropdown-trigger > svg path) {
  transform: scale(2);
  transform-box: fill-box;
  transform-origin: center;
  stroke-width: 1.25;
}
.llm-config-field-label {
  display: block;
  margin-block-end: 6px;
  color: rgb(var(--sl-text-secondary-rgb));
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.llm-config-field-optional,
.llm-config-field-hint {
  color: rgb(var(--sl-text-muted-rgb));
  font-size: 11.5px;
  font-weight: 400;
  line-height: 1.5;
}
.llm-config-field-optional {
  margin-inline-start: 6px;
  line-height: inherit;
}
.llm-config-field-hint {
  margin-block-start: 6px;
}
.llm-config-form .llm-config-entry {
  --sl-form-bg: var(--sl-bg-surface);
  display: block;
  width: 100%;
  border: 1px solid rgb(var(--sl-border-strong-rgb));
  padding: 0 10px;
  font:
    400 12px/1 'JetBrains Mono',
    ui-monospace,
    monospace;
}
.llm-config-form .llm-config-entry:focus-visible,
.llm-config-form :deep(.sl-dropdown-trigger:focus-visible),
.llm-config-credential-toggle:focus-visible,
.llm-config-disclosure > summary:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.llm-config-form .llm-config-credential-input {
  padding-inline-end: max(36px, var(--llm-field-height));
}
.llm-config-credential-toggle {
  position: absolute;
  inset-block-start: 50%;
  inset-inline-end: 4px;
  display: grid;
  width: 28px;
  height: 28px;
  transform: translateY(-50%);
  place-items: center;
  border-radius: 5px;
  color: rgb(var(--sl-text-muted-rgb));
}
.llm-config-credential-toggle:hover:not(:disabled) {
  background: rgb(var(--sl-bg-hover-rgb));
}
.llm-config-capabilities {
  display: grid;
  gap: 10px;
  min-width: 0;
  margin-block-start: 2px;
}
.llm-config-capability-heading {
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
.llm-config-capability-heading::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.llm-config-capability-pills,
.llm-config-capability-details {
  display: flex;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
}
.llm-config-capability-pills {
  gap: 5px;
}
.llm-config-capability-pills li {
  display: flex;
  min-height: 22px;
  align-items: center;
  padding-inline: 10px;
  border-radius: 6px;
  background: #e6f7ef;
  color: #106a49;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.07px;
  line-height: 1.25;
}
:global(:root[data-theme='dark'] .llm-config-capability-pills li) {
  background: rgba(73, 211, 154, 0.14);
  color: #49d39a;
}
.llm-config-capability-details {
  column-gap: 14px;
  row-gap: 4px;
  color: var(--sl-text-muted);
  font-size: 11.5px;
  line-height: 1.5;
}
.llm-config-vision-option {
  display: flex;
  width: fit-content;
  min-height: 44px;
  align-items: center;
  gap: 10px;
  padding: 4px 8px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  cursor: pointer;
}
.llm-config-vision-option:hover {
  background: var(--sl-bg-hover);
}
.llm-config-vision-option:focus-within {
  outline: 2px solid var(--sl-accent);
}
.llm-config-default-row {
  position: relative;
  padding-block: 13px;
  padding-inline-end: 48px;
  border-block-end: 1px solid var(--sl-border-soft);
  color: var(--sl-text-primary);
  font-size: 14px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.llm-config-capabilities + .llm-config-default-row {
  margin-block-start: 2px;
}
.llm-config-default-row strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
}
.llm-config-default-row small {
  font-size: 0.833333em;
}
.llm-config-default-row button {
  position: absolute;
  inset-block-start: 50%;
  inset-inline-end: 0;
  display: grid;
  width: 34px;
  height: 20px;
  align-items: center;
  justify-items: end;
  transform: translateY(-50%);
  border-radius: 10px;
}
.llm-config-default-row button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.llm-config-default-row button:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}
.llm-config-default-row button span {
  position: relative;
  width: 34px;
  height: 20px;
  border-radius: 10px;
  background: var(--sl-border-strong);
}
.llm-config-default-row button span::after {
  position: absolute;
  inset-block-start: 2px;
  inset-inline-start: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: white;
  content: '';
}
.llm-config-default-row button[aria-checked='true'] span {
  background: var(--sl-accent);
}
.llm-config-default-row button[aria-checked='true'] span::after {
  inset-inline-start: 16px;
}
@media (max-width: 820px), (pointer: coarse) {
  .llm-config-form {
    --llm-field-height: 44px;
  }
  .llm-config-credential-toggle {
    inset-inline-end: 0;
    width: 44px;
    height: 44px;
  }
  .llm-config-default-row button {
    width: 44px;
    height: 44px;
  }
}
.llm-config-form-message {
  white-space: pre-wrap;
}
:global(.llm-config-drawer [data-drawer-header]) {
  align-items: flex-start;
  padding: 14px 18px 14px 19px;
}
:global(.llm-config-drawer [data-drawer-header] h2) {
  font-weight: 700;
  line-height: 1.3;
}
:global(.llm-config-drawer [data-drawer-header] > button) {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  border-radius: 10px;
  padding: 0;
}
:global(.llm-config-drawer [data-drawer-header] > button:not(:hover)) {
  color: var(--sl-text-muted);
}
:global(.llm-config-drawer [data-drawer-header] > button > svg) {
  width: 16px;
  height: 16px;
}
:global(.llm-config-drawer [data-drawer-header] > button path) {
  stroke-width: 1.8;
}
:global(.llm-config-drawer [data-drawer-header] > button:focus-visible) {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
:global(.llm-config-drawer [data-drawer-body]) {
  padding: 16px 18px 16px 19px;
}
:global(
  :is(.llm-config-drawer, .llm-setup-drawer)
    [data-drawer-body]::-webkit-scrollbar
) {
  width: 8px;
}
:global(
  :is(.llm-config-drawer, .llm-setup-drawer)
    [data-drawer-body]::-webkit-scrollbar-thumb
) {
  border-radius: 4px;
  background: var(--sl-border-strong);
}
:global(.llm-config-drawer [data-drawer-footer]) {
  padding: 12px 18px 12px 19px;
}
:global(.llm-setup-drawer [data-drawer-header]) {
  padding: 14px 18px;
}
:global(.llm-setup-drawer [data-drawer-header] h2) {
  font-weight: 700;
  line-height: 21px;
}
:global(.llm-setup-drawer [data-drawer-header] p) {
  font-size: 12.5px;
  line-height: 16px;
}
:global(.llm-setup-drawer [data-drawer-body]) {
  padding: 16px 18px;
}
:global(.llm-setup-drawer [data-drawer-footer]) {
  padding: 12px 18px;
}
.llm-config-form-message {
  max-height: 96px;
  overflow-y: auto;
  overflow-wrap: anywhere;
  margin-bottom: 12px;
  border: 1px solid #fecaca;
  border-radius: 6px;
  padding: 10px 12px;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 13px;
}
.llm-config-form-message.is-success {
  border-color: #bbebcd;
  background: #ecf9f1;
  color: #16864c;
}
:global(:root[data-theme='dark'] .llm-config-form-message) {
  border-color: rgba(242, 128, 111, 0.35);
  background: rgba(242, 128, 111, 0.12);
  color: #f5a295;
}
:global(:root[data-theme='dark'] .llm-config-form-message.is-success) {
  border-color: rgba(73, 211, 154, 0.35);
  background: rgba(73, 211, 154, 0.12);
  color: #75e5b4;
}
.llm-config-form-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.llm-config-form-actions > [data-ui-button] {
  height: auto;
  min-height: 34px;
  gap: 6px;
  padding: 4px 14px;
  border-radius: 8px;
  line-height: 1.25;
}
.llm-config-form-actions
  > [data-ui-button][data-variant='outline']:not(:hover) {
  border-color: var(--sl-border-strong);
}
.llm-config-form-actions.is-setup > button:first-child {
  margin-inline-end: auto;
}
.llm-config-setup-test {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.llm-config-test-trigger[aria-busy='true'] {
  opacity: 0.65;
  cursor: wait;
}
.llm-config-test-result {
  --llm-test-tone: #d4503f;
  --llm-test-text: #a1281b;
  --llm-test-background: #fdeceb;
  display: flex;
  min-width: 0;
  margin-block-start: 2px;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--llm-test-tone) 22%, transparent);
  border-radius: 8px;
  background: var(--llm-test-background);
  color: var(--llm-test-text, var(--llm-test-tone));
  font-size: 12.5px;
  line-height: 1.55;
}
.llm-config-test-result.is-success {
  --llm-test-tone: #1fa56f;
  --llm-test-text: #106a49;
  --llm-test-background: #e6f7ef;
  font-weight: 600;
}
:global(:root[data-theme='dark'] .llm-config-test-result) {
  --llm-test-tone: #f2806f;
  --llm-test-text: var(--llm-test-tone);
  --llm-test-background: rgba(242, 128, 111, 0.14);
}
:global(:root[data-theme='dark'] .llm-config-test-result.is-success) {
  --llm-test-tone: #49d39a;
  --llm-test-background: rgba(73, 211, 154, 0.14);
}
.llm-config-test-result > svg {
  flex: none;
  margin-block-start: 2px;
}
.llm-config-test-result > span {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.llm-config-form-message.llm-config-setup-alert {
  display: flex;
  max-height: none;
  align-items: flex-start;
  gap: 10px;
  margin: 0;
  padding: 10px 14px;
  border-color: color-mix(in srgb, #d4503f 22%, transparent);
  border-radius: 14px;
  background: #fdeceb;
  font-size: 12.5px;
  line-height: 1.55;
}
:global(
  :root[data-theme='dark'] .llm-config-form-message.llm-config-setup-alert
) {
  border-color: color-mix(in srgb, #f2806f 22%, transparent);
  background: rgba(242, 128, 111, 0.14);
}
.llm-config-setup-alert > svg {
  flex: none;
  margin-top: 2px;
}
@media (max-width: 820px), (pointer: coarse) {
  .llm-config-setup-test > button,
  .llm-config-form-actions > [data-ui-button],
  :global(.llm-config-drawer [data-drawer-header] > button),
  :global(.llm-setup-drawer [data-drawer-header] > button) {
    min-width: 44px;
    min-height: 44px;
  }
  :global(.llm-config-drawer [data-drawer-header] h2) {
    margin-block-start: 7px;
  }
}
@media (min-width: 821px) and (pointer: coarse) {
  /* Keep the 44px touch controls aligned with the prototype's 34px fields. */
  .llm-config-form > .llm-config-field-group {
    margin-block-end: -10px;
  }
  :global(.llm-config-drawer [data-drawer-header]) {
    padding: 7px 11px 7px 19px;
  }
  :global(.llm-config-drawer [data-drawer-footer]),
  :global(.llm-setup-drawer [data-drawer-footer]) {
    padding-block: 7px;
  }
}
@media (max-width: 820px) {
  /* Offset the 2px difference between the prototype fields and the shared touch controls. */
  .llm-config-form > .llm-config-field-group {
    margin-block-end: -2px;
  }
  .llm-config-model-metadata + .llm-config-disclosure,
  .llm-config-disclosure + .llm-config-disclosure {
    margin-block-start: -8px;
  }
  .llm-config-form :deep(.sl-dropdown-trigger) {
    font-size: 15px;
  }
  .llm-config-capability-pills li {
    min-height: 20px;
    padding-inline: 9px;
    font-size: 11px;
  }
  :global(.llm-setup-drawer [data-drawer-header]) {
    padding: 10px 12px;
  }
  :global(.llm-setup-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.llm-setup-drawer [data-drawer-footer]) {
    padding: 5px 12px;
  }
  .llm-config-form-actions.is-setup {
    display: grid;
    grid-template-columns: minmax(44px, 1fr) minmax(64px, 1.3fr) minmax(
        44px,
        2.5fr
      );
  }
  .llm-config-form-actions.is-setup > button {
    margin: 0;
    padding: 4px 8px;
    overflow-wrap: anywhere;
  }
  .llm-config-provider-model {
    grid-template-columns: minmax(0, 1fr);
    row-gap: 12px;
  }
  .llm-config-form-actions > [data-ui-button] {
    flex: 1 1 0;
    padding-inline: 8px;
    overflow-wrap: anywhere;
  }
  .llm-config-metadata-error button {
    min-height: 44px;
  }
  :global(.llm-config-drawer [data-drawer-header]) {
    padding: 5px 5px 5px 12px;
  }
  :global(.llm-config-drawer [data-drawer-body]) {
    padding: 14px 12px;
  }
  :global(.llm-config-drawer [data-drawer-footer]) {
    padding: 5px 12px;
  }
}
.llm-config-page > .admin-page-heading {
  flex-wrap: wrap;
  min-height: 0;
}
.llm-config-page > .admin-page-heading h1 {
  display: block;
  letter-spacing: normal;
}
.llm-config-heading-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
  margin-inline-start: auto;
}
.llm-config-heading-actions > button[data-variant='primary'] {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 36px;
  border: 1px solid transparent;
  border-radius: 999px;
  padding: 0 18px;
  background: linear-gradient(180deg, #7c99f8, #6384f4);
  font-size: 12.5px;
  letter-spacing: normal;
}
:global(
  :root[data-theme='dark']
    .llm-config-heading-actions
    > button[data-variant='primary']
) {
  box-shadow: none;
}
.llm-config-filter-actions {
  display: flex;
  max-width: 100%;
  align-items: center;
  gap: 8px;
}
.llm-config-filter-actions .admin-filter-chip {
  min-width: 0;
  max-width: 240px;
}
@media (min-width: 821px) {
  .llm-config-toolbar .admin-status-tabs {
    min-width: 227px;
  }
  .llm-config-toolbar .admin-status-tabs button {
    flex: 1 1 auto;
  }
  .llm-config-toolbar .admin-toolbar-search {
    flex-basis: 200px;
  }
  .llm-config-filter-actions {
    display: contents;
  }
  .llm-config-filter-actions .admin-filter-chip {
    min-width: 102px;
  }
  .llm-config-filter-actions .admin-filter-chip.is-set {
    min-width: 139px;
  }
  .llm-config-filter-actions .is-set .llm-config-provider-filter {
    padding-inline: 10.5px;
  }
}
.llm-config-provider-filter {
  display: flex;
  align-items: center;
  gap: 6px;
}
.llm-config-provider-filter svg {
  flex: none;
}
.llm-config-clear {
  flex: none;
  min-height: 28px;
  border-radius: 6px;
  padding-inline: 9px;
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1;
  white-space: nowrap;
}
.llm-config-clear:hover {
  background: var(--sl-bg-hover);
  color: var(--sl-text-primary);
}
.llm-config-metadata-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  border: 1px solid #f4c7c3;
  border-radius: 8px;
  padding: 10px 12px;
  background: #fff6f5;
  color: #9f2f26;
  font-size: 13px;
}
.llm-config-metadata-error button {
  flex: none;
  color: var(--sl-accent);
  text-decoration: underline;
}
@media (max-width: 639px) {
  .llm-config-metadata-error {
    align-items: flex-start;
    flex-direction: column;
  }
}
.llm-config-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 11px;
  padding: 56px 20px;
  color: var(--sl-text-primary);
  text-align: center;
}
.llm-config-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 22px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.llm-config-empty p:first-of-type {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.llm-config-empty p:nth-of-type(2) {
  max-width: min(100%, 46ch);
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.llm-config-empty > button {
  height: 36px;
  gap: 6px;
  margin-top: 4px;
  padding-inline: 18px;
  line-height: 1;
  letter-spacing: normal;
}
.llm-config-empty > button[data-variant='outline'] {
  border-color: var(--sl-border-strong);
  color: var(--sl-text-secondary);
}
@media (any-pointer: coarse) {
  .llm-config-empty > button {
    min-height: 44px;
  }
}
.llm-config-message {
  padding: 48px 16px;
  text-align: center;
  color: var(--sl-text-muted);
  font-size: 13px;
}
.llm-config-message button {
  margin-left: 8px;
  color: var(--sl-accent);
  text-decoration: underline;
}
.llm-mobile-select-all,
.llm-mobile-row {
  border-bottom: 1px solid var(--sl-border-default);
}
.llm-mobile-row {
  padding: 10px 14px;
  color: var(--sl-text-primary);
}
.llm-mobile-row:last-child {
  border-bottom: 0;
}
.llm-mobile-row:has(.llm-mobile-row-check input:checked) {
  background: var(--sl-brand-soft);
}
.llm-mobile-model {
  position: relative;
  overflow-wrap: anywhere;
}
.llm-mobile-model.is-manageable {
  padding-inline-end: 52px;
}
.llm-mobile-provider {
  margin-bottom: 5px;
  font-size: 13px;
  font-weight: 600;
}
.llm-mobile-model h2 {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.4;
}
.llm-mobile-model .llm-decision-label {
  margin-inline-start: 0;
}
.llm-mobile-model .llm-model-meta {
  font-size: 10.5px;
  line-height: 1.35;
}
.llm-mobile-row-check {
  position: absolute;
  inset-block-start: 0;
  inset-inline-end: -13px;
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  cursor: pointer;
}
.llm-mobile-meta {
  margin-top: 4px;
}
.llm-mobile-model-main,
.llm-mobile-meta > div {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  gap: 10px;
}
.llm-mobile-meta > div {
  align-items: center;
  min-height: 28px;
}
.llm-mobile-field-label,
.llm-mobile-meta dt {
  color: var(--sl-text-muted);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.llm-mobile-meta dd {
  font-size: 13px;
}
.llm-mobile-meta button.llm-fallback {
  min-width: 44px;
  min-height: 44px;
}
.llm-mobile-meta .llm-default-label {
  max-width: 100%;
  margin-inline-start: 0;
  white-space: normal;
  overflow-wrap: anywhere;
}
.llm-mobile-row-footer {
  position: relative;
}
.llm-mobile-row-footer summary {
  padding-inline-start: 0;
}
.llm-mobile-row-footer.is-manageable summary {
  margin-inline-end: 52px;
}
.llm-mobile-row-menu {
  position: absolute;
  inset-block-start: 0;
  inset-inline-end: -8px;
}
.llm-mobile-row-menu :deep(.row-action-trigger svg) {
  width: 14px;
  height: 14px;
  transform: rotate(90deg);
}
@media (hover: hover) and (pointer: fine) {
  .llm-mobile-meta button.llm-fallback {
    min-height: 28px;
  }
}
@media (any-pointer: coarse) {
  .llm-mobile-meta button.llm-fallback {
    position: relative;
    z-index: 1;
    min-height: 44px;
    margin-block: -8px;
  }
}
.llm-config-table-wrap {
  overflow-x: auto;
}
.llm-config-table-wrap .llm-config-table {
  min-width: 702px;
}
.llm-config-table .llm-check-col {
  width: 44px;
}
.llm-config-table .llm-provider-col {
  width: 11%;
}
.llm-config-table .llm-model-col {
  width: 25%;
}
.llm-config-table .llm-base-col {
  width: 16%;
}
.llm-config-table .llm-key-col {
  width: 9%;
}
.llm-config-table .llm-fallback-col {
  width: 15%;
}
.llm-config-table .llm-status-col {
  width: 17%;
}
.llm-config-table .llm-action-col {
  width: 44px;
}
.llm-config-table td {
  color: var(--sl-text-primary);
  overflow-wrap: anywhere;
}
.llm-config-table .llm-config-table-control {
  padding-inline: 0;
  text-align: center;
}
.llm-config-table strong {
  font-size: 13.5px;
  font-weight: 600;
}
.llm-config-table .llm-mono,
.llm-config-table .llm-model-name,
.llm-fallback {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.llm-config-table .llm-mono {
  color: var(--sl-text-muted);
  font:
    12px/1.4 ui-monospace,
    monospace;
}
.llm-fallback {
  max-width: 100%;
  color: var(--sl-accent);
  text-align: left;
}
.llm-model-meta,
.llm-model-parameters {
  color: var(--sl-text-muted);
  font-size: 12px;
  line-height: 1.4;
}
.llm-model-meta {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.llm-model-parameters summary {
  cursor: pointer;
}
.llm-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.llm-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #92959f;
}
.llm-status-dot.is-active {
  background: #4ba67c;
}
.llm-default-label,
.llm-decision-label {
  display: inline-block;
  margin-left: 5px;
  padding: 2px 6px;
  border-radius: 5px;
  background: var(--sl-brand-soft);
  color: var(--sl-accent);
  font-size: 11px;
  white-space: nowrap;
}
.llm-config-table :is(.llm-default-label, .llm-decision-label) {
  max-width: calc(100% - 5px);
  white-space: normal;
}
@media (max-width: 1080px) {
  .llm-config-table .llm-check-col {
    width: 38px;
  }
  .llm-config-table .llm-provider-col {
    width: 95px;
  }
  .llm-config-table .llm-model-col {
    width: auto;
  }
  .llm-config-table .llm-base-col {
    width: 104px;
  }
  .llm-config-table .llm-key-col {
    width: 72px;
  }
  .llm-config-table .llm-fallback-col {
    width: 116px;
  }
  .llm-config-table .llm-status-col {
    width: 112px;
  }
  .llm-config-table :is(.llm-default-label, .llm-decision-label) {
    max-width: 100%;
    margin-left: 0;
  }
}
@media (max-width: 820px) {
  .llm-config-page .admin-page-heading {
    align-items: flex-start;
    gap: 10px;
  }
  .llm-config-page .admin-heading-copy p {
    margin-top: 2px;
  }
  .llm-config-heading-actions {
    width: 100%;
    margin-inline-start: 0;
  }
  .llm-config-page .llm-config-heading-actions > button {
    min-width: 44px;
    height: 40px;
  }
  .llm-config-heading-actions > button[data-variant='primary'] {
    flex: 1 1 auto;
    justify-content: center;
  }
  .llm-config-toolbar .admin-toolbar-search {
    height: 36px;
  }
  .llm-config-toolbar .admin-status-tabs button {
    height: 28px;
    padding-inline: 8px;
  }
  .llm-config-toolbar .admin-filter-chip :deep(button[role='combobox']) {
    height: 36px;
    min-height: 36px;
  }
}
@media (max-width: 820px) and (any-pointer: coarse) {
  .llm-config-heading-actions > button {
    min-height: 44px;
  }
}
@media (max-width: 820px) and (pointer: coarse) {
  .llm-config-toolbar .admin-toolbar-search,
  .llm-config-toolbar .admin-status-tabs button,
  .llm-config-toolbar .admin-filter-chip :deep(button[role='combobox']),
  .llm-config-clear {
    min-height: 44px;
  }
}
.test-call-markdown {
  max-height: 28rem;
  overflow-y: auto;
}
.test-call-markdown :deep(.markdown-content) {
  @apply text-gray-800;
}
.test-call-markdown :deep(.markdown-content pre) {
  @apply text-xs;
}
</style>

<style>
:root[data-theme='dark'] .llm-config-metadata-error {
  border-color: rgba(242, 128, 111, 0.35);
  background: rgba(242, 128, 111, 0.12);
  color: #f5a295;
}

:root[data-theme='dark']
  .llm-config-page
  :is(.bg-white, .bg-gray-50, .bg-gray-100, .bg-gray-50\/80) {
  background-color: var(--sl-bg-surface);
}

:root[data-theme='dark']
  .llm-config-page
  :is(.border-gray-100, .border-gray-200, .border-gray-300) {
  border-color: var(--sl-border-default);
}

:root[data-theme='dark']
  .llm-config-page
  :is(.divide-gray-100, .divide-gray-200)
  > :not([hidden])
  ~ :not([hidden]) {
  border-color: var(--sl-border-default);
}

:root[data-theme='dark']
  .llm-config-page
  :is(.text-gray-900, .text-gray-800, .text-gray-700, .text-gray-600) {
  color: var(--sl-text-primary);
}

:root[data-theme='dark']
  .llm-config-page
  :is(.text-gray-500, .text-gray-400, .text-gray-300) {
  color: var(--sl-text-muted);
}

:root[data-theme='dark']
  .llm-config-page
  :is(.hover\:bg-gray-50:hover, .hover\:bg-gray-100:hover) {
  background-color: var(--sl-bg-hover);
}

:root[data-theme='dark'] .llm-config-page :is(.from-gray-50, .to-gray-100) {
  --tw-gradient-from: var(--sl-bg-hover);
  --tw-gradient-to: var(--sl-bg-hover);
}
</style>
