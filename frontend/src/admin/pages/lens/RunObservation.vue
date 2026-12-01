<template>
  <AdminLayout>
    <div
      class="admin-list-page run-history-page"
      :class="{ 'is-history-view': historyView === 'history' }"
    >
      <div class="admin-page-heading run-page-heading">
        <div class="admin-heading-copy">
          <h1>
            {{
              t(
                historyView === 'history'
                  ? 'lensRuns.title'
                  : 'lensRuns.monitorTitle'
              )
            }}
            <template v-if="hasLoaded">
              {{ ' '
              }}<span class="admin-heading-count">{{
                formatOperationMetric(statusSummary?.total)
              }}</span>
            </template>
          </h1>
          <p>
            {{
              t(
                historyView === 'history'
                  ? 'lensRuns.historySubtitle'
                  : 'lensRuns.monitorSubtitle'
              )
            }}
          </p>
        </div>
        <div class="run-heading-actions flex flex-wrap items-center gap-2">
          <BaseButton
            ref="runRefreshButton"
            variant="outline"
            size="sm"
            :loading="loading"
            @click="fetchRuns"
          >
            <RefreshCw :size="14" aria-hidden="true" />{{ t('common.refresh') }}
          </BaseButton>
        </div>
      </div>
      <div
        class="admin-status-tabs run-view-tabs"
        role="group"
        :aria-label="t('lensRuns.title')"
      >
        <button
          type="button"
          :aria-pressed="historyView === 'history'"
          @click="setHistoryView('history')"
        >
          {{ t('lensRuns.allQuestions') }}
        </button>
        <button
          type="button"
          :aria-pressed="historyView === 'monitor'"
          @click="setHistoryView('monitor')"
        >
          <span>{{ t('lensRuns.monitorTitle') }}</span>
          <small v-if="stalledRunCount > 0 && !loadError">
            {{ formatOperationMetric(stalledRunCount) }}
            <span class="sr-only">{{
              t('lensRuns.stallWarning.suspected')
            }}</span>
          </small>
        </button>
      </div>
      <div
        v-if="historyView === 'monitor' && stalledRunCount > 0 && !loadError"
        class="run-monitor-warning"
        data-testid="run-monitor-warning"
      >
        <Clock :size="16" aria-hidden="true" />
        <i18n-t
          keypath="lensRuns.stallWarning.message"
          :plural="stalledRunCount"
          tag="p"
          role="status"
        >
          <template #lead>
            <strong>{{
              t(
                'lensRuns.stallWarning.lead',
                {
                  count: formatOperationMetric(stalledRunCount)
                },
                stalledRunCount
              )
            }}</strong>
          </template>
        </i18n-t>
        <button type="button" @click="showRunningFromWarning">
          {{ t('lensRuns.stallWarning.showRunning') }}
        </button>
      </div>
      <section class="admin-list-panel">
        <div class="run-list-body">
          <div v-if="filters.api_key" class="run-key-filter">
            <span class="break-all">{{
              t('management.apiKeyInsights.historyFilter', {
                uuid: filters.api_key
              })
            }}</span>
            <BaseButton size="sm" variant="ghost" @click="clearApiKeyFilter">{{
              t('management.apiKeyInsights.clearFilter')
            }}</BaseButton>
          </div>
          <div
            class="admin-list-toolbar run-list-toolbar"
            :class="{
              'admin-list-toolbar-compact-touch': historyView === 'history'
            }"
          >
            <div
              v-if="historyView === 'history'"
              class="admin-status-tabs run-result-tabs"
              role="group"
              :aria-label="t('lensRuns.businessOutcome')"
            >
              <button
                v-for="item in historyResultTabs"
                :key="item.key"
                type="button"
                :aria-pressed="filters.result === item.key"
                @focus="
                  $event.currentTarget.scrollIntoView({
                    block: 'nearest',
                    inline: 'nearest'
                  })
                "
                @click="setResultFilter(item.key)"
              >
                {{ item.label
                }}<small v-if="item.count !== undefined">{{
                  formatOperationMetric(item.count)
                }}</small>
              </button>
            </div>
            <div
              v-else
              ref="monitorStatusGroup"
              data-testid="run-status-summary"
              class="admin-status-tabs run-result-tabs run-monitor-status-tabs"
              role="group"
              :aria-label="t('lensRuns.colStatus')"
            >
              <button
                v-for="item in statusSummaryCards"
                :key="item.status"
                type="button"
                :aria-pressed="filters.status === item.status"
                @click="setStatusFilter(item.status)"
              >
                {{ item.label
                }}<small>{{ formatOperationMetric(item.count) }}</small>
              </button>
            </div>
            <label class="admin-toolbar-search">
              <Search :size="14" aria-hidden="true" />
              <input
                ref="keywordSearch"
                v-model="filters.q"
                type="search"
                :aria-label="t('common.search')"
                :placeholder="
                  t(
                    historyView === 'history'
                      ? 'lensRuns.historySearch'
                      : 'lensRuns.filterKeyword'
                  )
                "
                @input="onFiltersChanged"
              />
            </label>
            <BaseSelect
              v-model="filters.assistant"
              class="admin-filter-chip"
              :class="{
                'is-set': historyView === 'history' && filters.assistant
              }"
              :aria-label="t('lensRuns.colAssistant')"
              :full-width="historyView !== 'history'"
              :menu-min-width="historyView === 'history' ? 240 : undefined"
              :filter-menu="historyView === 'history'"
              @change="onFiltersChanged"
            >
              <template #selected="{ option }">
                <span
                  v-if="historyView === 'history' && !filters.assistant"
                  class="admin-filter-label"
                >
                  <Plus :size="12" aria-hidden="true" />
                  {{ t('lensRuns.colAssistant') }}
                </span>
                <template v-else>{{ option?.label }}</template>
              </template>
              <option value="">{{ t('lensRuns.assistantAll') }}</option>
              <option v-for="a in assistants" :key="a.slug" :value="a.slug">
                {{ a.name }}
              </option>
            </BaseSelect>
            <input
              v-if="!isDelegated"
              v-model="filters.username"
              type="search"
              class="run-user-filter"
              :class="{ 'is-set': filters.username }"
              :aria-label="t('lensRuns.filterUsername')"
              :placeholder="
                t(
                  historyView === 'history'
                    ? 'lensRuns.colUser'
                    : 'lensRuns.filterUsername'
                )
              "
              @input="onUsernameChanged"
            />
            <BaseButton
              class="run-more-filters"
              data-testid="toggle-run-advanced-filters"
              variant="ghost"
              size="sm"
              :aria-label="t('lensRuns.moreFilters')"
              :title="t('lensRuns.moreFilters')"
              :aria-expanded="advancedFiltersOpen"
              aria-controls="run-advanced-filters"
              @click="advancedFiltersOpen = !advancedFiltersOpen"
            >
              <SlidersHorizontal
                v-if="historyView === 'history'"
                :size="15"
                aria-hidden="true"
              />
              <template v-else>{{ t('lensRuns.moreFilters') }}</template>
              <small v-if="advancedFilterCount">{{
                advancedFilterCount
              }}</small>
            </BaseButton>
            <BaseButton
              v-if="hasActiveFilters"
              variant="ghost"
              size="sm"
              @click="resetFilters"
              >{{ t('lensRuns.resetFilters') }}</BaseButton
            >
          </div>
          <div
            v-if="advancedFiltersOpen"
            id="run-advanced-filters"
            data-testid="run-advanced-filters"
            class="run-advanced-filters"
          >
            <BaseSelect
              v-model="filters.status"
              :aria-label="t('lensRuns.colStatus')"
              @change="onFiltersChanged"
            >
              <option value="">{{ t('lensRuns.statusAll') }}</option>
              <option
                v-for="status in statusFilterOptions"
                :key="status"
                :value="status"
              >
                {{ statusText(status === 'active' ? 'running' : status) }}
              </option>
            </BaseSelect>
            <BaseSelect
              v-model="filters.source"
              :aria-label="t('lensRuns.sourceFilter')"
              @change="onFiltersChanged"
            >
              <option value="">{{ t('lensRuns.sourceAll') }}</option>
              <option value="user">{{ t('lensRuns.sourceUser') }}</option>
              <option value="evaluation">
                {{ t('lensRuns.sourceEvaluation') }}
              </option>
            </BaseSelect>
            <input
              v-model="filters.lensnode"
              type="text"
              :aria-label="t('lensRuns.filterLensNode')"
              :placeholder="t('lensRuns.filterLensNode')"
              @input="onFiltersChanged"
            />
            <input
              v-model="filters.model"
              type="text"
              :aria-label="t('lensRuns.filterModel')"
              :placeholder="t('lensRuns.filterModel')"
              @input="onFiltersChanged"
            />
            <BaseDateInput
              v-model="filters.start_date"
              compact
              :aria-label="t('lensRuns.startDate')"
              :max="filters.end_date || undefined"
              @change="onFiltersChanged"
            />
            <BaseDateInput
              v-model="filters.end_date"
              compact
              :aria-label="t('lensRuns.endDate')"
              :min="filters.start_date || undefined"
              @change="onFiltersChanged"
            />
          </div>
          <template v-if="loading && !hasLoaded">
            <div
              data-testid="run-loading-state"
              class="flex min-h-52 items-center justify-center"
              role="status"
              aria-live="polite"
            >
              <BaseLoading size="sm" :text="t('lensRuns.loading')" />
            </div>
          </template>

          <template v-else>
            <div
              v-if="loading && hasLoaded"
              data-testid="run-refresh-loading"
              class="mb-4 flex min-h-10 items-center justify-center"
              role="status"
              aria-live="polite"
            >
              <BaseLoading size="sm" :text="t('lensRuns.loading')" />
            </div>

            <div
              v-if="loadError && hasLoaded"
              data-testid="run-refresh-error"
              class="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
              role="alert"
            >
              <span>{{ loadError }}</span>
              <BaseButton size="sm" variant="outline" @click="fetchRuns">
                {{ t('lensRuns.retry') }}
              </BaseButton>
            </div>

            <div
              v-if="loadError && !hasLoaded"
              data-testid="run-error-state"
              class="flex min-h-52 flex-col items-center justify-center rounded-lg border border-red-200 bg-red-50 px-6 py-12 text-center"
              role="alert"
            >
              <p class="text-sm font-medium text-red-800">
                {{ t('lensRuns.loadErrorTitle') }}
              </p>
              <p class="mt-1 max-w-md text-sm text-red-700">
                {{ loadError }}
              </p>
              <BaseButton class="mt-4" size="sm" @click="fetchRuns">
                {{ t('lensRuns.retry') }}
              </BaseButton>
            </div>

            <div
              v-else-if="hasLoaded && !loadError && runs.length === 0"
              data-testid="run-empty-state"
              :class="
                historyView === 'monitor'
                  ? 'run-monitor-empty'
                  : 'rounded-lg border border-line bg-surface-sunken py-16 text-center'
              "
            >
              <template v-if="historyView === 'monitor'">
                <span class="run-monitor-empty-icon" aria-hidden="true">
                  <component
                    :is="hasActiveFilters ? Search : Activity"
                    :size="22"
                  />
                </span>
                <p class="run-monitor-empty-title" role="status">
                  {{
                    t(
                      hasActiveFilters
                        ? 'lensRuns.monitorEmpty.filtered'
                        : 'lensRuns.monitorEmpty.title'
                    )
                  }}
                </p>
                <p class="run-monitor-empty-description">
                  {{
                    t(
                      hasActiveFilters
                        ? 'lensRuns.monitorEmpty.filteredDescription'
                        : 'lensRuns.monitorEmpty.description'
                    )
                  }}
                </p>
                <BaseButton
                  v-if="hasActiveFilters"
                  variant="ghost"
                  size="sm"
                  @click="resetFilters"
                >
                  {{ t('lensRuns.monitorEmpty.clear') }}
                </BaseButton>
              </template>
              <p v-else class="text-sm font-medium text-ink-600">
                {{ t('lensRuns.noRuns') }}
              </p>
            </div>

            <div
              v-else-if="historyView === 'history'"
              class="admin-list-table run-history-table"
            >
              <table>
                <colgroup>
                  <col />
                  <col v-if="!isDelegated" class="run-column-caller" />
                  <col class="run-column-assistant" />
                  <col class="run-column-result" />
                  <col class="run-column-time" />
                  <col class="run-column-actions" />
                </colgroup>
                <thead>
                  <tr>
                    <th>{{ t('lensRuns.questionAndAnswer') }}</th>
                    <th v-if="!isDelegated" class="run-history-caller">
                      {{ t('lensRuns.colCaller') }}
                    </th>
                    <th class="run-history-assistant">
                      {{ t('lensRuns.colAssistant') }}
                    </th>
                    <th>{{ t('lensRuns.colStatus') }}</th>
                    <th>{{ t('lensRuns.colTime') }}</th>
                    <th>
                      <span class="sr-only">{{ t('common.actions') }}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="r in runs" :key="r.uuid">
                    <td class="run-history-content">
                      <button
                        type="button"
                        class="run-history-question"
                        @click="
                          openHistoryAction('answer', r, $event.currentTarget)
                        "
                      >
                        {{ r.question || '—' }}
                      </button>
                      <p class="run-history-answer">
                        {{ r.answer_preview || t('lensRuns.noAnswer') }}
                      </p>
                      <div class="run-history-compact-meta">
                        <span v-if="!isDelegated" :title="historyCaller(r)">
                          <span class="sr-only"
                            >{{ t('lensRuns.colCaller') }}:
                          </span>
                          {{ historyCaller(r) }}
                        </span>
                        <span :title="r.assistant_name">
                          <span class="sr-only"
                            >{{ t('lensRuns.colAssistant') }}:
                          </span>
                          {{ r.assistant_name || '—' }}
                        </span>
                      </div>
                      <span
                        v-if="r.source === 'evaluation'"
                        class="run-source-badge"
                        >{{ t('lensRuns.sourceEvaluation') }}</span
                      >
                    </td>
                    <td v-if="!isDelegated" class="run-history-caller">
                      {{ historyCaller(r) }}
                    </td>
                    <td class="run-history-assistant">
                      <span>{{ r.assistant_name || '—' }}</span>
                    </td>
                    <td
                      class="run-history-result"
                      :data-label="t('lensRuns.colStatus')"
                    >
                      <span
                        class="prototype-run-state"
                        :data-tone="resultTone(r)"
                        >{{ resultText(r) }}</span
                      >
                    </td>
                    <td
                      class="run-history-time"
                      :data-label="t('lensRuns.colTime')"
                    >
                      <time
                        v-if="r.created_at"
                        :datetime="r.created_at"
                        :title="formatDate(r.created_at)"
                        >{{
                          formatRelativeTime(r.created_at, locale) || '—'
                        }}</time
                      >
                      <span v-else>—</span>
                    </td>
                    <td class="run-history-menu">
                      <RowActionMenu
                        :actions="historyActions(r)"
                        :label="`${t('common.moreActions')}: ${r.question || r.uuid}`"
                        @select="
                          (action, trigger) =>
                            openHistoryAction(action, r, trigger)
                        "
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div
              v-else
              class="admin-list-table run-monitor-table"
              data-testid="run-monitor-table"
            >
              <table>
                <colgroup>
                  <col />
                  <col class="run-monitor-executor" />
                  <col class="run-monitor-state" />
                  <col class="run-monitor-tokens" />
                  <col class="run-monitor-duration" />
                  <col class="run-monitor-time" />
                  <col class="run-monitor-actions" />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">{{ t('lensRuns.colQuestion') }}</th>
                    <th scope="col" class="run-monitor-executor">
                      {{
                        t(
                          isDelegated
                            ? 'lensRuns.colAssistant'
                            : 'lensRuns.colUserAssistant'
                        )
                      }}
                    </th>
                    <th scope="col">{{ t('lensRuns.colStatus') }}</th>
                    <th scope="col" class="run-monitor-tokens text-right">
                      {{ t('lensRuns.colTokens') }}
                    </th>
                    <th scope="col" class="run-monitor-duration text-right">
                      {{ t('lensRuns.colDuration') }}
                    </th>
                    <th scope="col">{{ t('lensRuns.colTime') }}</th>
                    <th scope="col">
                      <span class="sr-only">{{ t('common.actions') }}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="r in runs"
                    :key="r.uuid"
                    @click="
                      openMonitorAction(
                        'overview',
                        r,
                        $event.currentTarget.querySelector(
                          '.run-monitor-question'
                        )
                      )
                    "
                  >
                    <td class="run-monitor-question-cell">
                      <button
                        type="button"
                        class="run-monitor-question run-history-question"
                        :title="r.question || undefined"
                        @click.stop="
                          openMonitorAction('overview', r, $event.currentTarget)
                        "
                      >
                        {{ r.question || '—' }}
                      </button>
                      <p class="run-monitor-meta" :title="r.uuid">
                        {{ r.uuid.slice(0, 8)
                        }}<template
                          v-if="
                            r.available_actions?.inspect_configuration &&
                            r.model_ref
                          "
                        >
                          · {{ r.model_ref }}</template
                        >
                        <template v-if="r.source === 'evaluation'">
                          · {{ t('lensRuns.sourceEvaluation') }}</template
                        >
                      </p>
                    </td>
                    <td class="run-monitor-executor">
                      <p
                        class="run-monitor-caller"
                        :title="
                          isDelegated ? r.assistant_name : historyCaller(r)
                        "
                      >
                        {{
                          isDelegated
                            ? r.assistant_name || '—'
                            : historyCaller(r)
                        }}
                      </p>
                      <p
                        v-if="
                          !isDelegated ||
                          (r.available_actions?.inspect_configuration &&
                            r.lensnode_name)
                        "
                        class="run-monitor-meta"
                      >
                        <template v-if="!isDelegated">{{
                          r.assistant_name || '—'
                        }}</template
                        ><template
                          v-if="
                            r.available_actions?.inspect_configuration &&
                            r.lensnode_name
                          "
                          >{{ !isDelegated ? ' · ' : ''
                          }}{{ r.lensnode_name }}</template
                        >
                      </p>
                    </td>
                    <td class="run-monitor-state">
                      <span
                        class="run-monitor-mobile-label"
                        aria-hidden="true"
                        >{{ t('lensRuns.colStatus') }}</span
                      >
                      <span
                        class="prototype-run-state"
                        :class="{
                          'run-monitor-stalled': r.monitor_suspected_stalled
                        }"
                        :data-tone="resultTone(r)"
                      >
                        <span>{{
                          r.monitor_suspected_stalled
                            ? t('lensRuns.stallWarning.suspected')
                            : resultText(r)
                        }}</span>
                      </span>
                    </td>
                    <td class="run-monitor-tokens">
                      {{ formatOperationMetric(r.total_tokens) }}
                    </td>
                    <td class="run-monitor-duration">
                      {{
                        r.duration_seconds == null
                          ? '—'
                          : `${Math.round(r.duration_seconds)}s`
                      }}
                    </td>
                    <td class="run-monitor-time">
                      <span
                        class="run-monitor-mobile-label"
                        aria-hidden="true"
                        >{{ t('lensRuns.colTime') }}</span
                      >
                      <time
                        v-if="r.created_at"
                        :datetime="r.created_at"
                        :title="formatDate(r.created_at)"
                        >{{
                          formatRelativeTime(r.created_at, locale) || '—'
                        }}</time
                      >
                      <span v-else>—</span>
                    </td>
                    <td class="run-monitor-actions" @click.stop>
                      <RowActionMenu
                        mobile-sheet
                        prototype-desktop
                        :actions="monitorActions(r)"
                        :label="`${t('common.moreActions')}: ${r.question || r.uuid}`"
                        @select="
                          (action, trigger) =>
                            openMonitorAction(action, r, trigger)
                        "
                      />
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <PaginationBar
              v-model:page-size="pageSize"
              :current-page="page"
              :total="total"
              @page-size-change="handlePageSizeChange"
              @prev="goPrevPage"
              @next="goNextPage"
            />
          </template>
        </div>
      </section>

      <!-- Run detail right panel -->
      <Transition
        enter-active-class="transition-opacity duration-200"
        enter-from-class="opacity-0"
        enter-to-class="opacity-100"
        leave-active-class="transition-opacity duration-150"
        leave-from-class="opacity-100"
        leave-to-class="opacity-0"
      >
        <div
          v-if="detailVisible"
          class="fixed inset-0 bg-gray-900 bg-opacity-50 z-40"
          aria-hidden="true"
          @click="closeDetail"
        />
      </Transition>
      <Transition
        enter-active-class="transition-transform duration-300 ease-out"
        enter-from-class="translate-x-full"
        enter-to-class="translate-x-0"
        leave-active-class="transition-transform duration-250 ease-in"
        leave-from-class="translate-x-0"
        leave-to-class="translate-x-full"
      >
        <div
          v-if="detailVisible"
          ref="detailPanelRef"
          class="run-detail-panel fixed inset-y-0 right-0 z-50 flex w-full flex-col bg-white shadow-xl"
          :class="{
            'run-detail-resizing': detailResizing,
            'is-history-detail': isHistoryDetail
          }"
          :style="detailPanelStyle"
          role="dialog"
          aria-modal="true"
          aria-labelledby="run-detail-heading"
          @keydown.esc.stop.prevent="closeDetail"
        >
          <div
            class="run-detail-resize-handle"
            role="separator"
            aria-label="Resize detail panel"
            aria-orientation="vertical"
            tabindex="0"
            @pointerdown="startDetailResize"
            @pointermove="resizeDetail"
            @lostpointercapture="finishDetailResize"
            @keydown="resizeDetailWithKeyboard"
          />
          <div
            class="run-detail-header flex shrink-0 items-center gap-2 border-b border-gray-200 bg-surface"
          >
            <div class="min-w-0 flex-1">
              <h2
                id="run-detail-heading"
                class="text-theme"
                :title="isHistoryDetail ? detail?.question : undefined"
              >
                {{
                  (isHistoryDetail && detail?.question) ||
                  t('lensRuns.detailTitle')
                }}
              </h2>
              <p
                v-if="selectedUuid"
                data-testid="run-detail-id"
                class="run-detail-id"
                :title="selectedUuid"
              >
                {{ selectedUuid
                }}<template v-if="isHistoryDetail && detail">
                  ·
                  <template v-if="!isDelegated">
                    {{ historyCaller(detail) }} ·
                  </template>
                  {{ detail.assistant_name || '—' }}
                </template>
              </p>
            </div>
            <div class="run-detail-controls flex shrink-0 items-center gap-1">
              <RowActionMenu
                v-if="detail"
                data-testid="run-detail-more-actions"
                :actions="detailMoreActions"
                :label="t('common.moreActions')"
                @select="handleDetailMoreAction"
              />
              <button
                ref="detailCloseButton"
                data-testid="close-run-detail"
                type="button"
                class="run-detail-close rounded-md text-theme-muted hover:bg-surface-sunken hover:text-theme"
                :aria-label="t('lensRuns.closeDetail')"
                @click="closeDetail"
              >
                <svg
                  class="w-5 h-5"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M6 18L18 6M6 6l12 12"
                  />
                </svg>
              </button>
            </div>
          </div>

          <div class="run-detail-scroll flex-1 overflow-y-auto">
            <BaseLoading v-if="detailLoading" class="m-6" />
            <div v-else-if="detailError" class="m-6 text-center" role="alert">
              <p class="text-sm text-danger-700">{{ detailError }}</p>
              <BaseButton class="mt-4" size="sm" @click="fetchDetail()">
                {{ t('lensRuns.retry') }}
              </BaseButton>
            </div>
            <div v-else-if="detail">
              <div
                class="run-detail-tabs sticky top-0 z-10 flex overflow-x-auto border-b border-gray-200 bg-white"
              >
                <button
                  v-if="isHistoryDetail"
                  class="detail-tab"
                  data-detail-tab="results"
                  data-testid="run-results-tab"
                  :class="{
                    'detail-tab-active': activeDetailTab === 'results'
                  }"
                  :aria-pressed="activeDetailTab === 'results'"
                  @click="activeDetailTab = 'results'"
                >
                  {{ t('lensRuns.historyDetailTab') }}
                </button>
                <button
                  v-if="!isHistoryDetail"
                  class="detail-tab"
                  data-detail-tab="overview"
                  :class="
                    activeDetailTab === 'overview' ? 'detail-tab-active' : ''
                  "
                  :aria-pressed="activeDetailTab === 'overview'"
                  @click="activeDetailTab = 'overview'"
                >
                  {{ t('lensRuns.tabOverview') }}
                </button>
                <button
                  v-if="canInspectConfiguration"
                  class="detail-tab"
                  data-detail-tab="execution"
                  data-testid="run-execution-tab"
                  :class="
                    activeDetailTab === 'execution' ? 'detail-tab-active' : ''
                  "
                  :aria-pressed="activeDetailTab === 'execution'"
                  @click="activeDetailTab = 'execution'"
                >
                  {{ t('lensRuns.tabTrace') }}
                  <span class="detail-tab-count">{{
                    detail.trace_event_count ?? detail.event_count
                  }}</span>
                </button>
                <button
                  v-if="canDiagnoseRun"
                  class="detail-tab"
                  data-detail-tab="diagnosis"
                  data-testid="run-diagnosis-tab"
                  :class="{
                    'detail-tab-active': activeDetailTab === 'diagnosis'
                  }"
                  :aria-pressed="activeDetailTab === 'diagnosis'"
                  @click="activeDetailTab = 'diagnosis'"
                >
                  {{ t('lensRuns.diagnosisSection') }}
                </button>
                <button
                  v-if="isHistoryDetail"
                  class="detail-tab"
                  data-detail-tab="overview"
                  :class="{
                    'detail-tab-active': activeDetailTab === 'overview'
                  }"
                  :aria-pressed="activeDetailTab === 'overview'"
                  @click="activeDetailTab = 'overview'"
                >
                  {{ t('lensRuns.tabOverview') }}
                </button>
                <button
                  v-if="!isHistoryDetail"
                  class="detail-tab"
                  data-detail-tab="results"
                  data-testid="run-results-tab"
                  :class="
                    activeDetailTab === 'results' ? 'detail-tab-active' : ''
                  "
                  :aria-pressed="activeDetailTab === 'results'"
                  @click="activeDetailTab = 'results'"
                >
                  {{ t('lensRuns.tabResultsAndArtifacts') }}
                  <span class="ml-1 text-xs text-gray-400">{{
                    (detail.citations || []).length +
                    (detail.output_files || []).length
                  }}</span>
                </button>
              </div>

              <!-- Overview tab -->
              <div
                v-show="activeDetailTab === 'overview'"
                class="px-4 py-4 sm:px-6"
              >
                <div class="overview-dashboard">
                  <section
                    data-testid="run-overview-summary"
                    class="overview-section overview-hero"
                  >
                    <div class="overview-hero-header">
                      <div class="min-w-0">
                        <p class="overview-eyebrow">
                          {{ t('lensRuns.overviewSummary') }}
                          <span
                            v-if="detail.source === 'evaluation'"
                            class="run-source-badge"
                            >{{ t('lensRuns.sourceEvaluation') }}</span
                          >
                        </p>
                        <h3 class="overview-hero-title truncate">
                          {{ detail.assistant_name || '-' }}
                        </h3>
                        <p
                          v-if="canInspectConfiguration"
                          class="overview-hero-context truncate"
                        >
                          {{ detail.execution?.task || '-' }}
                          <span aria-hidden="true">·</span>
                          {{ detail.lensnode_name || '-' }}
                        </p>
                      </div>
                      <div class="overview-status-group">
                        <div class="overview-status-item">
                          <span class="overview-label">
                            {{ t('lensRuns.executorStatus') }}
                          </span>
                          <span :class="statusClass(detail.executor_status)">
                            {{
                              statusText(
                                detail.executor_status || detail.status
                              )
                            }}
                          </span>
                        </div>
                        <div class="overview-status-item">
                          <span class="overview-label">
                            {{ t('lensRuns.businessOutcome') }}
                          </span>
                          <span :class="statusClass(detail.outcome)">
                            {{ statusText(detail.outcome) }}
                          </span>
                        </div>
                      </div>
                    </div>

                    <div class="overview-kpi-grid">
                      <div class="overview-kpi">
                        <span class="overview-label">
                          {{ t('lensRuns.colSteps') }}
                        </span>
                        <strong class="overview-kpi-value tabular-nums">
                          {{ detail.event_count }}
                        </strong>
                        <span
                          v-if="detail.subagent_count > 0"
                          class="overview-kpi-note"
                        >
                          {{
                            t('lensRuns.subagents', {
                              n: detail.subagent_count
                            })
                          }}
                        </span>
                      </div>
                      <div class="overview-kpi">
                        <span class="overview-label">
                          {{ t('lensRuns.totalTokens') }}
                        </span>
                        <strong class="overview-kpi-value tabular-nums">
                          {{ (detail.total_tokens || 0).toLocaleString() }}
                        </strong>
                      </div>
                      <div class="overview-kpi">
                        <span class="overview-label">
                          {{
                            t('lensRuns.toolCallsShort', {
                              n: detail.tool_call_count || 0
                            })
                          }}
                        </span>
                        <strong class="overview-kpi-value tabular-nums">
                          {{ detail.tool_call_count || 0 }}
                        </strong>
                      </div>
                      <div class="overview-kpi">
                        <span class="overview-label">
                          {{ t('lensRuns.execTime') }}
                        </span>
                        <strong class="overview-kpi-value tabular-nums">
                          {{ durationText(detail.duration_seconds) }}
                        </strong>
                      </div>
                    </div>

                    <div
                      data-testid="run-overview-execution"
                      class="overview-meta-row"
                    >
                      <div
                        v-if="canInspectConfiguration"
                        class="overview-meta-item"
                      >
                        <span class="overview-label">
                          {{ t('lensRuns.modelsUsed') }}
                        </span>
                        <span
                          data-testid="run-models-used"
                          class="overview-meta-value break-all"
                        >
                          {{ detail.models_used?.join(', ') || '-' }}
                        </span>
                      </div>
                      <div
                        v-if="canInspectConfiguration"
                        class="overview-meta-item"
                      >
                        <span class="overview-label">
                          {{
                            t(
                              detail.deep_thinking == null
                                ? 'lensAdmin.fields.agentRounds'
                                : 'lensAdmin.fields.deepThinking'
                            )
                          }}
                        </span>
                        <span
                          data-testid="run-analysis-depth"
                          class="analysis-depth-pill"
                        >
                          {{ agentRoundsLabel }}
                        </span>
                      </div>
                      <div
                        v-if="detail.reasoning_effort_requested"
                        class="overview-meta-item"
                      >
                        <span class="overview-label">{{
                          t('lensAdmin.fields.reasoningEffortRequested')
                        }}</span>
                        <span
                          class="overview-meta-value"
                          :title="t('lensAdmin.reasoningSupportHint')"
                        >
                          {{ detail.reasoning_effort_requested }}
                        </span>
                      </div>
                      <AnswerReviewStatus :detail="detail.termination_detail" />
                      <div v-if="!isDelegated" class="overview-meta-item">
                        <span class="overview-label">
                          {{ t('lensRuns.colCaller') }}
                        </span>
                        <span class="overview-meta-value">
                          {{
                            detail.api_key
                              ? `API Key · ${detail.api_key.name}`
                              : detail.username || '-'
                          }}
                        </span>
                      </div>
                      <div class="overview-meta-item">
                        <span class="overview-label">
                          {{ t('lensRuns.colFeedback') }}
                        </span>
                        <span class="overview-meta-value">
                          <span
                            v-if="detail.feedback === 'positive'"
                            class="feedback-pill feedback-pill-positive"
                          >
                            <ThumbsUp :size="13" />
                            {{ t('lensRuns.feedbackHelpful') }}
                          </span>
                          <span
                            v-else-if="detail.feedback === 'negative'"
                            class="feedback-pill feedback-pill-negative"
                          >
                            <ThumbsDown :size="13" />
                            {{ t('lensRuns.feedbackUnhelpful') }}
                          </span>
                          <span v-else class="text-gray-400">—</span>
                        </span>
                      </div>
                    </div>

                    <div
                      data-testid="run-overview-timing"
                      class="overview-time-row"
                    >
                      <div>
                        <span class="overview-label">
                          {{ t('lensRuns.queueTime') }}
                        </span>
                        <span class="overview-time-value tabular-nums">
                          {{ queueText }}
                        </span>
                      </div>
                      <div>
                        <span class="overview-label">
                          {{ t('lensRuns.admissionWait') }}
                        </span>
                        <span class="overview-time-value tabular-nums">
                          {{ admissionWaitText }}
                        </span>
                      </div>
                      <div>
                        <span class="overview-label">
                          {{ t('lensRuns.execWindow') }}
                        </span>
                        <span class="overview-time-value tabular-nums">
                          {{ formatDateTime(detail.started_at) }}
                          <span class="font-normal text-gray-400">→</span>
                          {{ formatDateTime(detail.finished_at) }}
                        </span>
                      </div>
                    </div>

                    <div
                      v-if="
                        Object.keys(detail.termination_detail || {}).length ||
                        hasFailureSummary
                      "
                      class="overview-alert-row"
                    >
                      <div
                        v-if="
                          Object.keys(detail.termination_detail || {}).length
                        "
                      >
                        <span class="overview-label">
                          {{ t('lensRuns.terminationDetail') }}
                        </span>
                        <span
                          class="overview-alert-value"
                          data-testid="run-termination-message"
                        >
                          {{ terminationMessage }}
                        </span>
                      </div>
                      <div
                        v-if="hasFailureSummary"
                        data-testid="run-failure-summary"
                        class="flex flex-wrap items-center gap-2"
                      >
                        <span class="overview-label">
                          {{ t('lensRuns.failureScope') }}
                        </span>
                        <span
                          v-if="detail.failure_summary.unresolved_failure_count"
                          class="failure-pill failure-pill-error"
                        >
                          {{
                            t('lensRuns.failureUnresolved', {
                              n: detail.failure_summary.unresolved_failure_count
                            })
                          }}
                        </span>
                        <span
                          v-if="detail.failure_summary.recovered_failure_count"
                          class="failure-pill failure-pill-recovered"
                        >
                          {{
                            t('lensRuns.failureRecovered', {
                              n: detail.failure_summary.recovered_failure_count
                            })
                          }}
                        </span>
                        <span
                          v-if="detail.failure_summary.warning_count"
                          class="failure-pill failure-pill-warning"
                        >
                          {{
                            t('lensRuns.failureWarning', {
                              n: detail.failure_summary.warning_count
                            })
                          }}
                        </span>
                      </div>
                    </div>
                  </section>

                  <section
                    v-if="detail.routing_mode === 'smart'"
                    data-testid="run-smart-collaboration"
                    class="overview-section"
                  >
                    <div class="overview-section-heading">
                      <div>
                        <h3 class="overview-title">
                          {{ t('lensRuns.smartCollaborationTitle') }}
                        </h3>
                        <p class="overview-section-description">
                          {{ t('lensRuns.smartCollaborationDescription') }}
                        </p>
                      </div>
                    </div>
                    <div class="mt-3 flex flex-wrap gap-2">
                      <span
                        v-for="assistant in detail.delegated_assistants || []"
                        :key="assistant.uuid"
                        class="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700"
                      >
                        {{ assistant.name }}
                        <span class="ml-1 text-indigo-500"
                          >· {{ assistant.capability }}</span
                        >
                      </span>
                      <span
                        v-if="!(detail.delegated_assistants || []).length"
                        class="text-sm text-gray-400"
                      >
                        -
                      </span>
                    </div>
                  </section>

                  <section
                    data-testid="run-overview-usage"
                    class="overview-section overview-usage-section"
                  >
                    <div data-testid="run-token-summary">
                      <div class="overview-section-heading">
                        <div>
                          <h3 class="overview-title">
                            {{ t('lensRuns.overviewUsage') }}
                          </h3>
                          <p class="overview-section-description">
                            {{ t('lensRuns.overviewUsageDescription') }}
                          </p>
                        </div>
                        <span class="overview-usage-callout">
                          {{
                            t('lensRuns.llmCalls', { n: detail.llm_calls || 0 })
                          }}
                        </span>
                      </div>

                      <div class="overview-usage-metrics">
                        <div class="overview-usage-metric">
                          <dt class="overview-label">
                            {{
                              t('lensRuns.retriesShort', {
                                n: detail.retry_count || 0
                              })
                            }}
                          </dt>
                          <dd class="overview-usage-value">
                            {{ detail.retry_count || 0 }}
                          </dd>
                        </div>
                        <div class="overview-usage-metric">
                          <dt class="overview-label">
                            {{ t('lensRuns.cost') }}
                          </dt>
                          <dd class="overview-usage-value tabular-nums">
                            {{
                              detail.total_cost != null
                                ? `$${detail.total_cost}`
                                : '—'
                            }}
                          </dd>
                        </div>
                      </div>

                      <dl class="overview-token-breakdown">
                        <div class="bg-white px-3 py-2.5">
                          <dt class="text-xs text-gray-500">
                            {{ t('lensRuns.promptTokens') }}
                          </dt>
                          <dd
                            class="mt-1 font-medium text-gray-900 tabular-nums"
                          >
                            {{ (detail.prompt_tokens || 0).toLocaleString() }}
                          </dd>
                        </div>
                        <div class="bg-white px-3 py-2.5">
                          <dt class="text-xs text-gray-500">
                            {{ t('lensRuns.completionTokens') }}
                          </dt>
                          <dd
                            class="mt-1 font-medium text-gray-900 tabular-nums"
                          >
                            {{
                              (detail.completion_tokens || 0).toLocaleString()
                            }}
                          </dd>
                        </div>
                        <div class="bg-white px-3 py-2.5">
                          <dt class="text-xs text-gray-500">
                            {{ t('lensRuns.cachedTokens') }}
                          </dt>
                          <dd
                            class="mt-1 font-medium text-gray-900 tabular-nums"
                          >
                            {{ (detail.cached_tokens || 0).toLocaleString() }}
                          </dd>
                        </div>
                        <div class="bg-white px-3 py-2.5">
                          <dt class="text-xs text-gray-500">
                            {{ t('lensRuns.reasoningTokens') }}
                          </dt>
                          <dd
                            class="mt-1 font-medium text-gray-900 tabular-nums"
                          >
                            {{
                              (detail.reasoning_tokens || 0).toLocaleString()
                            }}
                          </dd>
                        </div>
                      </dl>

                      <div class="mt-3 flex flex-wrap gap-2">
                        <span
                          v-if="detail.structured_analysis_calls"
                          class="token-summary-pill"
                        >
                          {{
                            t('lensRuns.structuredAnalysisCallsCount', {
                              n: detail.structured_analysis_calls
                            })
                          }}
                        </span>
                        <span
                          v-if="detail.structured_validation_calls"
                          class="token-summary-pill"
                        >
                          {{
                            t('lensRuns.structuredValidationCallsCount', {
                              n: detail.structured_validation_calls
                            })
                          }}
                        </span>
                        <span
                          v-if="detail.transform_calls"
                          class="token-summary-pill"
                        >
                          {{
                            t('lensRuns.transformCallsCount', {
                              n: detail.transform_calls
                            })
                          }}
                        </span>
                        <span
                          v-if="detail.subagent_model_calls"
                          class="token-summary-pill token-summary-pill-accent"
                        >
                          {{
                            t('lensRuns.subagentModelCalls', {
                              n: detail.subagent_model_calls
                            })
                          }}
                        </span>
                      </div>
                    </div>
                  </section>

                  <section
                    v-if="showLiveProgress"
                    data-testid="run-live-progress"
                    class="overview-section border-blue-200 bg-blue-50/60"
                  >
                    <h3 class="overview-title">
                      {{ t('lensRuns.liveProgressTitle') }}
                    </h3>
                    <dl class="overview-grid">
                      <div>
                        <dt class="overview-label">
                          {{ t('lensRuns.executorStatus') }}
                        </dt>
                        <dd class="mt-1">
                          <span :class="statusClass(detail.executor_status)">
                            {{
                              statusText(
                                detail.executor_status || detail.status
                              )
                            }}
                          </span>
                        </dd>
                      </div>
                      <div v-if="canInspectConfiguration">
                        <dt class="overview-label">
                          {{ t('lensRuns.lensnode') }}
                        </dt>
                        <dd class="overview-value">
                          {{ detail.lensnode_name || '-' }}
                        </dd>
                      </div>
                      <div>
                        <dt class="overview-label">
                          {{ t('lensRuns.colOperations') }}
                        </dt>
                        <dd class="overview-value">
                          {{
                            t('lensRuns.toolCallsShort', {
                              n: detail.tool_call_count || 0
                            })
                          }}
                          ·
                          {{
                            t('lensRuns.retriesShort', {
                              n: detail.retry_count || 0
                            })
                          }}
                        </dd>
                      </div>
                      <div>
                        <dt class="overview-label">
                          {{ t('lensRuns.resumeDeadline') }}
                        </dt>
                        <dd class="overview-value tabular-nums">
                          {{ formatDateTime(detail.resume_by) }}
                        </dd>
                      </div>
                    </dl>
                  </section>

                  <section
                    v-if="canInspectConfiguration && detail.execution"
                    data-testid="run-overview-resources"
                    class="overview-section"
                  >
                    <div class="overview-section-heading">
                      <div>
                        <h3 class="overview-title">
                          {{ t('lensRuns.overviewResources') }}
                        </h3>
                        <p class="overview-section-description">
                          {{ t('lensRuns.overviewResourcesDescription') }}
                        </p>
                      </div>
                    </div>

                    <div
                      data-testid="run-resource-ledger"
                      class="resource-ledger"
                    >
                      <div class="resource-ledger-summary">
                        <div class="resource-ledger-summary-item">
                          <span class="resource-ledger-summary-label">
                            {{ t('lensRuns.configuredResources') }}
                          </span>
                          <strong class="resource-ledger-summary-value">
                            {{
                              detail.execution.resource_usage
                                ?.configured_count || 0
                            }}
                          </strong>
                        </div>
                        <div class="resource-ledger-summary-item">
                          <span class="resource-ledger-summary-label">
                            {{ t('lensRuns.calledResources') }}
                          </span>
                          <strong class="resource-ledger-summary-value">
                            {{
                              detail.execution.resource_usage
                                ?.called_resource_count || 0
                            }}
                          </strong>
                        </div>
                        <div class="resource-ledger-summary-item">
                          <span class="resource-ledger-summary-label">
                            {{ t('lensRuns.totalResourceCalls') }}
                          </span>
                          <strong class="resource-ledger-summary-value">
                            {{
                              detail.execution.resource_usage?.total_calls || 0
                            }}
                          </strong>
                        </div>
                      </div>

                      <div class="resource-ledger-header">
                        <span>{{ t('lensRuns.resourceName') }}</span>
                        <span>{{ t('lensRuns.resourceStatus') }}</span>
                        <span class="text-right">
                          {{ t('lensRuns.resourceCallCountLabel') }}
                        </span>
                      </div>
                      <div class="resource-ledger-list">
                        <div
                          v-for="resource in detail.execution.resource_usage
                            ?.resources || []"
                          :key="`${resource.resource_type}-${resource.name}`"
                          class="resource-ledger-row"
                        >
                          <div class="resource-ledger-name">
                            <span
                              class="resource-ledger-type"
                              :class="`resource-ledger-type-${resourceTypeKey(resource)}`"
                            >
                              {{ resourceTypeLabel(resource) }}
                            </span>
                            <span class="break-all">{{ resource.name }}</span>
                          </div>
                          <span
                            class="resource-ledger-status"
                            :class="{
                              'resource-ledger-status-used': resource.calls > 0,
                              'resource-ledger-status-idle':
                                resource.calls === 0
                            }"
                          >
                            {{
                              resource.configured
                                ? resource.calls > 0
                                  ? t('lensRuns.resourceUsed')
                                  : t('lensRuns.resourceNotCalled')
                                : t('lensRuns.runtimeResource')
                            }}
                          </span>
                          <strong class="resource-ledger-count">
                            {{ resource.calls || 0 }}
                          </strong>
                        </div>
                        <div
                          v-if="
                            !(detail.execution.resource_usage?.resources || [])
                              .length
                          "
                          class="resource-ledger-empty"
                        >
                          {{ t('lensRuns.noResourceCalls') }}
                        </div>
                      </div>
                    </div>

                    <dl class="overview-grid mt-4">
                      <div class="col-span-2">
                        <dt class="overview-label">
                          {{ t('lensRuns.targetDirs') }}
                        </dt>
                        <dd class="overview-value break-all">
                          {{
                            (detail.execution.target_dirs || [])
                              .map((d) => d.path || d)
                              .join(', ') || '-'
                          }}
                        </dd>
                      </div>
                    </dl>
                  </section>

                  <section data-testid="run-question-section">
                    <div class="mb-2 flex items-center justify-between gap-3">
                      <h3 class="text-sm font-semibold text-gray-700">
                        {{ t('lensRuns.question') }}
                      </h3>
                      <button
                        v-if="questionCanExpand"
                        type="button"
                        data-testid="run-question-toggle"
                        class="question-toggle"
                        :aria-expanded="questionExpanded"
                        @click="questionExpanded = !questionExpanded"
                      >
                        {{
                          questionExpanded
                            ? t('common.collapse')
                            : t('common.expand')
                        }}
                      </button>
                    </div>
                    <div
                      ref="questionTextRef"
                      data-testid="run-question-content"
                      class="run-question-content"
                      :class="{
                        'run-question-collapsed':
                          questionCanExpand && !questionExpanded
                      }"
                    >
                      {{ detail.question || '-' }}
                    </div>
                  </section>

                  <section
                    v-if="detail.attachments && detail.attachments.length"
                  >
                    <h3 class="text-sm font-semibold text-gray-700 mb-2">
                      {{ t('lensRuns.attachments') }}
                    </h3>
                    <div class="flex flex-wrap gap-3">
                      <div
                        v-for="img in detail.attachments.filter(
                          (item) => item.kind !== 'document'
                        )"
                        :key="img.uuid"
                        class="flex flex-col gap-1"
                      >
                        <AuthImage
                          :src="img.url"
                          :alt="img.original_name || 'image'"
                          class="run-attachment"
                          zoomable
                        />
                        <span class="text-xs text-gray-500">
                          {{
                            img.source === 'inherited'
                              ? t('lensRuns.inheritedAttachment')
                              : t('lensRuns.directAttachment')
                          }}
                        </span>
                      </div>
                      <button
                        v-for="file in detail.attachments.filter(
                          (item) => item.kind === 'document'
                        )"
                        :key="file.uuid"
                        type="button"
                        class="run-document-attachment"
                        @click="
                          downloadOutputFile({
                            ...file,
                            filename: file.original_name
                          })
                        "
                      >
                        <FileText :size="20" aria-hidden="true" />
                        <span>{{ file.original_name }}</span>
                        <span class="text-xs text-gray-500">
                          {{
                            file.source === 'inherited'
                              ? t('lensRuns.inheritedAttachment')
                              : t('lensRuns.directAttachment')
                          }}
                        </span>
                        <Download :size="16" aria-hidden="true" />
                      </button>
                    </div>
                    <p v-if="visionQuery" class="mt-2 text-xs text-gray-500">
                      {{ t('lensRuns.visionQuery') }}: {{ visionQuery }}
                    </p>
                    <p
                      v-if="visionFailureReason"
                      class="mt-2 text-xs text-red-600"
                    >
                      {{ t('lensRuns.visionFailureReason') }}:
                      {{ visionFailureReason }}
                    </p>
                  </section>

                  <section v-if="detail.error">
                    <h3 class="text-sm font-semibold text-red-600 mb-2">
                      {{ t('lensRuns.error') }}
                    </h3>
                    <pre
                      class="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-700 whitespace-pre-wrap"
                      >{{ runFailureMessage(detail.error, t) }}</pre
                    >
                  </section>
                </div>
              </div>

              <!-- Trajectory and diagnosis -->
              <div
                v-if="canInspectConfiguration"
                v-show="
                  activeDetailTab === 'execution' ||
                  activeDetailTab === 'diagnosis'
                "
                data-testid="run-execution-content"
                class="run-execution-body"
              >
                <RunTrajectoryPanel
                  v-show="activeDetailTab === 'execution'"
                  :run-uuid="selectedUuid"
                  :assistant-name="detail.assistant_name"
                  :run-status="detail.status"
                  :run-outcome="detail.outcome || ''"
                  :workspace-root="detail.lensnode_workspace_path || ''"
                  :active="activeDetailTab === 'execution'"
                  @run-update="applyTrajectoryRunUpdate"
                />

                <RunDiagnosisPanel
                  v-if="canDiagnoseRun"
                  v-show="activeDetailTab === 'diagnosis'"
                  data-testid="run-execution-diagnosis"
                  :run-uuid="selectedUuid"
                  :active="activeDetailTab === 'diagnosis'"
                  :can-generate="canGenerateDiagnosis"
                  :readonly="!canOperateRuns"
                  @navigate="navigateFromEvidence"
                />
              </div>

              <!-- Results and artifacts tab -->
              <div
                v-show="activeDetailTab === 'results'"
                data-testid="run-results-content"
                :class="
                  isHistoryDetail
                    ? 'run-results-history'
                    : 'space-y-4 px-6 py-5'
                "
              >
                <section
                  :class="
                    isHistoryDetail
                      ? 'run-results-question-row'
                      : 'overview-section'
                  "
                >
                  <h3 :class="isHistoryDetail ? 'sr-only' : 'overview-title'">
                    {{ t('lensRuns.question') }}
                  </h3>
                  <p
                    :class="
                      isHistoryDetail
                        ? 'run-results-question'
                        : 'mt-3 whitespace-pre-wrap break-words text-sm text-ink-700'
                    "
                  >
                    {{ detail.question || '—' }}
                  </p>
                </section>
                <section
                  v-if="detail.answer"
                  :class="
                    isHistoryDetail
                      ? 'run-results-answer-row'
                      : 'overview-section'
                  "
                >
                  <h3 :class="isHistoryDetail ? 'sr-only' : 'overview-title'">
                    {{ t('lensRuns.answer') }}
                  </h3>
                  <span v-if="isHistoryDetail" class="run-results-avatar">
                    <Bot :size="15" aria-hidden="true" />
                  </span>
                  <div
                    :class="
                      isHistoryDetail
                        ? 'run-results-answer'
                        : 'mt-3 rounded-md border border-gray-200 bg-white p-3'
                    "
                  >
                    <MarkdownRenderer :content="detail.answer" />
                  </div>
                </section>
                <p
                  v-else-if="isHistoryDetail"
                  class="run-results-no-answer"
                  :class="{
                    'run-results-failed': resultTone(detail) === 'bad'
                  }"
                >
                  <TriangleAlert
                    v-if="resultTone(detail) === 'bad'"
                    :size="16"
                    aria-hidden="true"
                  />
                  {{
                    t(
                      resultTone(detail) === 'bad'
                        ? 'lensRuns.historyFailure'
                        : 'lensRuns.noAnswer'
                    )
                  }}
                </p>

                <section v-if="isHistoryDetail" class="run-results-metadata">
                  <h3>{{ t('lensRuns.historyDetailInfo') }}</h3>
                  <dl>
                    <dt>{{ t('lensRuns.colStatus') }}</dt>
                    <dd>
                      <span
                        class="prototype-run-state"
                        :data-tone="resultTone(detail)"
                      >
                        <i aria-hidden="true" />{{ resultText(detail) }}
                      </span>
                    </dd>
                    <template v-if="!isDelegated">
                      <dt>{{ t('lensRuns.colCaller') }}</dt>
                      <dd>{{ historyCaller(detail) }}</dd>
                    </template>
                    <dt>{{ t('lensRuns.colAssistant') }}</dt>
                    <dd>{{ detail.assistant_name || '—' }}</dd>
                    <template v-if="canInspectConfiguration">
                      <dt>{{ t('lensRuns.lensnode') }}</dt>
                      <dd>{{ detail.lensnode_name || '—' }}</dd>
                      <dt>{{ t('lensRuns.modelsUsed') }}</dt>
                      <dd>{{ detail.models_used?.join(', ') || '—' }}</dd>
                    </template>
                    <dt>{{ t('lensRuns.historyStartedAt') }}</dt>
                    <dd>{{ formatDateTime(detail.started_at) }}</dd>
                  </dl>
                </section>

                <section class="overview-section">
                  <h3 class="overview-title">
                    {{ t('lensRuns.evidenceTitle') }}
                  </h3>
                  <dl class="overview-grid">
                    <div>
                      <dt class="overview-label">
                        {{ t('lensRuns.plannedEvidenceCitations') }}
                      </dt>
                      <dd class="overview-value tabular-nums">
                        {{ plannedEvidence.citation_count ?? 0 }}
                      </dd>
                    </div>
                    <div>
                      <dt class="overview-label">
                        {{ t('lensRuns.plannedEvidenceRetrievalCalls') }}
                      </dt>
                      <dd class="overview-value tabular-nums">
                        {{ plannedEvidence.retrieval_call_count ?? 0 }}
                      </dd>
                    </div>
                  </dl>
                  <p class="mt-3 text-sm text-gray-600">
                    {{ t('lensRuns.evidenceBoundary') }}
                  </p>
                </section>

                <section
                  v-if="hasPlannedEvidence"
                  data-testid="run-planned-evidence"
                  class="overview-section"
                >
                  <h3 class="overview-title">
                    {{ t('lensRuns.plannedEvidence') }}
                  </h3>
                  <p
                    v-if="plannerStatus === 'fallback'"
                    data-testid="planned-evidence-fallback"
                    class="mb-2 rounded-md border border-amber-300 bg-amber-50 px-2 py-1 text-xs text-amber-800"
                  >
                    {{ t('lensRuns.plannedEvidenceFallback') }}
                  </p>
                  <dl class="overview-grid">
                    <div>
                      <dt class="overview-label">
                        {{ t('lensRuns.plannedEvidencePlannerStatus') }}
                      </dt>
                      <dd
                        class="overview-value"
                        :data-testid="`planner-status-${plannerStatus || 'none'}`"
                      >
                        {{ plannerStatusLabel }}
                      </dd>
                    </div>
                    <div>
                      <dt class="overview-label">
                        {{ t('lensRuns.plannedEvidenceModelCalls') }}
                      </dt>
                      <dd class="overview-value tabular-nums">
                        {{ plannedEvidence.model_call_count ?? '-' }}
                      </dd>
                    </div>
                    <div>
                      <dt class="overview-label">
                        {{ t('lensRuns.plannedEvidenceRetrievalCalls') }}
                      </dt>
                      <dd class="overview-value tabular-nums">
                        {{ plannedEvidence.retrieval_call_count ?? '-' }}
                      </dd>
                    </div>
                    <div>
                      <dt class="overview-label">
                        {{ t('lensRuns.plannedEvidenceTokens') }}
                      </dt>
                      <dd class="overview-value tabular-nums">
                        {{ plannedEvidence.evidence_tokens ?? '-' }}
                      </dd>
                    </div>
                    <div>
                      <dt class="overview-label">
                        {{ t('lensRuns.plannedEvidenceCitations') }}
                      </dt>
                      <dd class="overview-value tabular-nums">
                        {{ plannedEvidence.citation_count ?? '-' }}
                      </dd>
                    </div>
                  </dl>
                </section>

                <section class="overview-section">
                  <h3 class="overview-title">
                    {{ t('lensRuns.verifiedCitations') }}
                  </h3>
                  <div v-if="detail.citations?.length" class="mt-3 space-y-3">
                    <article
                      v-for="citation in detail.citations"
                      :key="citation.id"
                      class="rounded-md border border-gray-200 bg-white p-3"
                    >
                      <p class="break-all font-mono text-xs text-gray-700">
                        {{ citation.path }}:{{ citation.start_line }}-{{
                          citation.end_line
                        }}
                      </p>
                      <p
                        v-if="citation.symbol"
                        class="mt-1 text-xs text-gray-500"
                      >
                        {{ citation.symbol }}
                      </p>
                      <p class="mt-2 text-sm text-gray-700">
                        {{ citation.supports }}
                      </p>
                    </article>
                  </div>
                  <p v-else class="mt-3 text-sm text-gray-500">
                    {{ t('lensRuns.noVerifiedCitations') }}
                  </p>
                </section>

                <section class="overview-section">
                  <h3 class="overview-title">{{ t('lensRuns.tabFiles') }}</h3>
                  <div
                    v-if="detail.output_files && detail.output_files.length"
                    class="mt-3 space-y-3"
                  >
                    <div
                      v-for="file in detail.output_files"
                      :key="file.uuid"
                      class="rounded-lg border border-gray-200 bg-white p-4"
                    >
                      <div class="flex items-start gap-3">
                        <span
                          class="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-gray-100 text-gray-500"
                        >
                          <FileText :size="20" aria-hidden="true" />
                        </span>
                        <div class="min-w-0 flex-1">
                          <p
                            class="truncate text-sm font-medium text-gray-900"
                            :title="file.filename"
                          >
                            {{ file.filename }}
                          </p>
                          <span
                            class="text-xs text-gray-500"
                            data-testid="output-file-status"
                          >
                            {{ outputFileStatusLabel(file.status) }}
                          </span>
                          <dl
                            class="mt-2 grid gap-x-4 gap-y-1 text-xs text-gray-500 sm:grid-cols-3"
                          >
                            <div>
                              <dt class="sr-only">
                                {{ t('lensRuns.fileType') }}
                              </dt>
                              <dd>{{ file.content_type || '-' }}</dd>
                            </div>
                            <div>
                              <dt class="sr-only">
                                {{ t('lensRuns.fileSize') }}
                              </dt>
                              <dd>{{ formatBytes(file.byte_size) }}</dd>
                            </div>
                            <div>
                              <dt class="sr-only">
                                {{ t('lensRuns.fileCreated') }}
                              </dt>
                              <dd data-testid="output-file-created">
                                {{ formatDateTime(file.created_at) }}
                              </dd>
                            </div>
                          </dl>
                        </div>
                        <div class="flex shrink-0 items-center gap-1">
                          <button
                            v-if="isPreviewable(file)"
                            type="button"
                            data-testid="preview-output-file"
                            class="rounded-md p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-primary-600"
                            :aria-label="
                              t('lensRuns.previewFile', { name: file.filename })
                            "
                            @click="openPreview(file)"
                          >
                            <Eye :size="18" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            data-testid="download-output-file"
                            class="rounded-md p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-primary-600"
                            :aria-label="
                              t('lensRuns.downloadFile', {
                                name: file.filename
                              })
                            "
                            @click="downloadOutputFile(file)"
                          >
                            <Download :size="18" aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    </div>
                  </div>
                  <p
                    v-else
                    class="py-8 text-center text-sm text-gray-400"
                    data-testid="run-files-empty"
                  >
                    {{ t('lensRuns.noFiles') }}
                  </p>
                </section>
              </div>
            </div>
          </div>
          <div
            v-if="isHistoryDetail || showDetailActions"
            class="run-detail-footer"
            data-testid="run-detail-primary-actions"
          >
            <BaseButton
              v-if="
                canOperateRuns && detail && detail.available_actions?.resume
              "
              size="sm"
              variant="outline"
              @click="requestRunAction('resume', detail)"
            >
              {{ t('lensRuns.resumeAction') }}
            </BaseButton>
            <BaseButton
              v-if="canOperateRuns && detail?.available_actions?.cancel"
              size="sm"
              variant="outline"
              @click="requestRunAction('cancel', detail)"
            >
              {{ t('lensRuns.cancelAction') }}
            </BaseButton>
            <BaseButton
              v-if="canOperateRuns && detail?.available_actions?.retry"
              size="sm"
              variant="outline"
              @click="requestRunAction('retry', detail)"
            >
              {{ t('lensRuns.retryAction') }}
            </BaseButton>
            <BaseButton
              v-if="
                canSetBaseline &&
                detail?.status === 'done' &&
                detail?.outcome === 'completed'
              "
              size="sm"
              variant="outline"
              @click="openBaseline"
            >
              {{ t('evaluation.baseline.action') }}
            </BaseButton>
            <router-link
              v-if="
                detail?.source === 'evaluation' &&
                detail?.evaluation_run_uuid &&
                canSetBaseline
              "
              :to="`/management/lens/evaluation/runs/${detail.evaluation_run_uuid}`"
              class="text-sm font-medium text-primary-600 hover:text-primary-700"
            >
              {{ t('lensRuns.openEvaluation') }}
            </router-link>
            <BaseButton
              v-if="isHistoryDetail"
              size="sm"
              variant="outline"
              @click="closeDetail"
            >
              {{ t('common.close') }}
            </BaseButton>
            <BaseButton
              v-if="isHistoryDetail && selectedUuid"
              class="run-copy-id"
              size="sm"
              variant="outline"
              @click="copyRunId"
            >
              <Copy :size="14" aria-hidden="true" />
              {{ t('lensRuns.copyRunId') }}
            </BaseButton>
          </div>
        </div>
      </Transition>
      <FilePreviewModal
        :file="previewFile"
        @close="closePreview"
        @download="downloadOutputFile"
      />
      <BaseModal
        :show="baselineOpen"
        :title="t('evaluation.baseline.action')"
        @close="baselineOpen = false"
      >
        <div class="space-y-4">
          <p class="text-sm text-ink-600">
            {{ t('evaluation.baseline.review') }}
          </p>
          <BaseSelect
            v-model="baselineDataset"
            :label="t('evaluation.baseline.dataset')"
          >
            <option value="">
              {{ t('evaluation.baseline.selectDataset') }}
            </option>
            <option
              v-for="dataset in baselineDatasets"
              :key="dataset.uuid"
              :value="dataset.uuid"
            >
              {{ dataset.name }} · v{{ dataset.version }}
            </option>
          </BaseSelect>
          <p
            v-if="!baselineDatasets.length && !baselineLoading"
            class="text-sm text-ink-500"
          >
            {{ t('evaluation.baseline.noDatasets') }}
          </p>
          <div>
            <h3 class="text-sm font-semibold">{{ t('lensRuns.question') }}</h3>
            <pre
              class="mt-1 max-h-32 overflow-auto whitespace-pre-wrap text-xs"
              >{{ detail?.question }}</pre
            >
          </div>
          <div>
            <h3 class="text-sm font-semibold">
              {{ t('evaluation.baseline.answer') }}
            </h3>
            <pre
              class="mt-1 max-h-48 overflow-auto whitespace-pre-wrap text-xs"
              >{{ detail?.answer }}</pre
            >
          </div>
        </div>
        <template #footer>
          <div class="flex justify-end gap-2">
            <BaseButton variant="outline" @click="baselineOpen = false">{{
              t('common.cancel')
            }}</BaseButton>
            <BaseButton
              :disabled="!baselineDataset"
              :loading="baselineLoading"
              @click="saveBaseline"
            >
              {{ t('common.confirm') }}
            </BaseButton>
          </div>
        </template>
      </BaseModal>
      <BaseModal
        :show="!!pendingAction"
        :title="
          pendingAction ? t(`lensRuns.confirm.${pendingAction.type}.title`) : ''
        "
        :icon="runActionIcons[pendingAction?.type]"
        :icon-type="runActionTones[pendingAction?.type]"
        :close-on-backdrop="!actionLoading"
        description-id="run-action-description"
        confirmation
        @close="dismissRunAction"
      >
        <p
          v-if="pendingAction"
          id="run-action-description"
          ref="actionDescription"
          class="confirmation-description"
        >
          {{ t(`lensRuns.confirm.${pendingAction.type}.message`) }}
        </p>
        <template #footer>
          <BaseButton
            variant="outline"
            :disabled="actionLoading"
            @click="dismissRunAction"
          >
            {{ t('common.cancel') }}
          </BaseButton>
          <BaseButton
            v-if="pendingAction"
            class="run-action-submit"
            :variant="pendingAction.type === 'cancel' ? 'danger' : 'primary'"
            :loading="actionLoading"
            @click="confirmRunAction"
          >
            {{ t(`lensRuns.confirm.${pendingAction.type}.action`) }}
          </BaseButton>
        </template>
      </BaseModal>
    </div>
  </AdminLayout>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { format } from 'date-fns'
import { useDebounceFn } from '@vueuse/core'
import {
  Activity,
  Bot,
  Clock,
  Copy,
  Download,
  Eye,
  FileText,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Square,
  ThumbsDown,
  ThumbsUp,
  TriangleAlert
} from '@lucide/vue'
import { useToast } from '@/composables/useToast'
import {
  createEvaluationBaseline,
  listEvaluationDatasets
} from '@/api/evaluation'
import {
  runFailureMessage,
  runRequestFailureMessage
} from '@/utils/runFailureMessages'
import { copyToClipboard } from '@/utils/clipboard'
import { fetchDeliverableBlob, isPreviewable } from '@/utils/filePreview'
import { formatRelativeTime } from '@/utils/timezone'
import {
  cancelAdminRun,
  getAdminRun,
  getAdminRuns,
  getAdminRunTrajectoryExport,
  listAssistants,
  resumeAdminRun,
  retryAdminRun
} from '@/api/lens'
import AdminLayout from '@/admin/layout/AdminLayout.vue'
import RunDiagnosisPanel from '@/admin/pages/lens/RunDiagnosisPanel.vue'
import RunTrajectoryPanel from '@/admin/pages/lens/RunTrajectoryPanel.vue'
import {
  formatOperationMetric,
  resolveRunSummary
} from '@/admin/utils/operationsSummary'
import FilePreviewModal from '@/components/lens/FilePreviewModal.vue'
import AnswerReviewStatus from '@/components/lens/AnswerReviewStatus.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDateInput from '@/components/ui/BaseDateInput.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import MarkdownRenderer from '@/components/ui/MarkdownRenderer.vue'
import AuthImage from '@/components/ui/AuthImage.vue'
import { useUserStore } from '@/store/user'

const runActionIcons = { cancel: Square, retry: RotateCcw, resume: Play }
const runActionTones = { cancel: 'error', retry: 'warning', resume: 'info' }

const { t, te, locale } = useI18n()
const { showError, showSuccess } = useToast()
const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const isDelegated = computed(() => Boolean(userStore.delegation))
const canOperateRuns = computed(() => userStore.delegation?.mode !== 'readonly')

const baselineOpen = ref(false)
const baselineLoading = ref(false)
const baselineDataset = ref('')
const baselineDatasets = ref([])
const canSetBaseline = computed(
  () =>
    canInspectConfiguration.value &&
    !isDelegated.value &&
    (userStore.userInfo?.is_staff ||
      (userStore.userHasFeature('run_evaluations') &&
        userStore.userHasPermission('lens.run_evaluations')))
)

async function openBaseline() {
  if (!canSetBaseline.value) return
  baselineOpen.value = true
  baselineDataset.value = ''
  baselineDatasets.value = []
  baselineLoading.value = true
  try {
    const data = await listEvaluationDatasets({
      assistant_slug: detail.value.assistant_slug,
      page_size: 100
    })
    baselineDatasets.value = Array.isArray(data) ? data : data?.results || []
  } catch (error) {
    showError(runRequestFailureMessage(error, t, t('common.error')))
  } finally {
    baselineLoading.value = false
  }
}

async function saveBaseline() {
  if (!canSetBaseline.value) return
  baselineLoading.value = true
  try {
    await createEvaluationBaseline(baselineDataset.value, selectedUuid.value)
    baselineOpen.value = false
    showSuccess(t('evaluation.baseline.created'))
  } catch (error) {
    showError(runRequestFailureMessage(error, t, t('common.error')))
  } finally {
    baselineLoading.value = false
  }
}

const loading = ref(true)
const hasLoaded = ref(false)
const loadError = ref('')
const runs = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const assistants = ref([])
const statusSummary = ref(null)
const resultSummary = ref(null)
const monitorSummary = ref(null)
const monitorStatusGroup = ref(null)
const keywordSearch = ref(null)
const stalledRunCount = ref(0)
const historyView = ref('history')
let listRequestVersion = 0

const detailVisible = ref(false)
const detailLoading = ref(false)
const detailError = ref('')
const detail = ref(null)
const selectedUuid = ref(null)
let detailReturnFocus = null
const activeDetailTab = ref('overview')
const isHistoryDetail = computed(() => historyView.value === 'history')
const canInspectConfiguration = computed(
  () => detail.value?.available_actions?.inspect_configuration === true
)
const showDetailActions = computed(() => {
  const run = detail.value
  return Boolean(
    run &&
      ((canOperateRuns.value &&
        ['resume', 'cancel', 'retry'].some(
          (action) => run.available_actions?.[action]
        )) ||
        (canSetBaseline.value &&
          ((run.status === 'done' && run.outcome === 'completed') ||
            (run.source === 'evaluation' && run.evaluation_run_uuid))))
  )
})
const advancedFiltersOpen = ref(false)
const previewFile = ref(null)
const pendingAction = ref(null)
const actionLoading = ref(false)
const actionDescription = ref(null)
const runRefreshButton = ref(null)
const questionTextRef = ref(null)
const questionCanExpand = ref(false)
const questionExpanded = ref(false)
const detailPanelRef = ref(null)
const detailCloseButton = ref(null)
const detailWidth = ref(null)
const detailResizing = ref(false)
let detailRefreshTimer = null
let detailResizeStartX = 0
let detailResizeStartWidth = 0

const DETAIL_MIN_WIDTH = 480
const DETAIL_WIDTH_STORAGE_KEY = 'lensRunDetailWidth'

const detailPanelStyle = computed(() => {
  if (detailWidth.value === null) return undefined
  return {
    '--run-detail-width': `${detailWidth.value}px`,
    '--run-detail-max-width': '96vw'
  }
})

function detailMaxWidth() {
  return Math.round(window.innerWidth * 0.96)
}

function clampDetailWidth(width) {
  return Math.min(Math.max(width, DETAIL_MIN_WIDTH), detailMaxWidth())
}

function persistDetailWidth() {
  if (detailWidth.value === null) return
  try {
    window.localStorage.setItem(
      DETAIL_WIDTH_STORAGE_KEY,
      String(Math.round(detailWidth.value))
    )
  } catch {
    // Persisting the width is a convenience; ignore storage failures.
  }
}

function startDetailResize(event) {
  if (event.button !== 0) return
  event.preventDefault()
  const panel = detailPanelRef.value
  detailResizeStartX = event.clientX
  detailResizeStartWidth = panel?.getBoundingClientRect().width || 0
  detailResizing.value = true
  event.currentTarget.setPointerCapture(event.pointerId)
}

function resizeDetail(event) {
  if (!detailResizing.value) return
  const delta = detailResizeStartX - event.clientX
  detailWidth.value = clampDetailWidth(detailResizeStartWidth + delta)
}

function finishDetailResize() {
  if (!detailResizing.value) return
  detailResizing.value = false
  persistDetailWidth()
}

function resizeDetailWithKeyboard(event) {
  if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return
  event.preventDefault()
  const current = detailPanelRef.value?.getBoundingClientRect().width || 0
  const delta = event.key === 'ArrowLeft' ? 32 : -32
  detailWidth.value = clampDetailWidth(current + delta)
  persistDetailWidth()
}

function restoreDetailWidth() {
  try {
    const stored = Number(window.localStorage.getItem(DETAIL_WIDTH_STORAGE_KEY))
    if (Number.isFinite(stored) && stored > 0) {
      detailWidth.value = Math.max(stored, DETAIL_MIN_WIDTH)
    }
  } catch {
    // Ignore storage failures and fall back to the default width.
  }
}

const ACTIVE_RUN_STATUSES = new Set(['queued', 'running', 'streaming'])

const canDiagnoseRun = computed(() => {
  const user = userStore.userInfo
  return Boolean(
    canInspectConfiguration.value &&
      (user?.is_staff ||
        user?.is_superuser ||
        userStore.userHasPermission('lens.run_diagnostics'))
  )
})

const canGenerateDiagnosis = computed(
  () =>
    canDiagnoseRun.value &&
    canOperateRuns.value &&
    Boolean(detail.value) &&
    ['done', 'failed', 'cancelled'].includes(detail.value.status)
)

const detailMoreActions = computed(() => [
  {
    key: 'export',
    label: t('lensRuns.exportAction'),
    icon: Download
  }
])

const filters = ref({
  api_key: '',
  q: '',
  username: '',
  user_id: '',
  group_id: '',
  assistant: '',
  lensnode: '',
  model: '',
  status: '',
  result: '',
  source: '',
  start_date: '',
  end_date: ''
})

const hasActiveFilters = computed(() =>
  Object.values(filters.value).some(Boolean)
)
const historyResultTabs = computed(() => [
  {
    key: '',
    label: t('common.all'),
    count: statusSummary.value?.total
  },
  ...['completed', 'failed', 'partial', 'awaiting_user_input'].map((key) => ({
    key,
    label: t(`lensRuns.historyResults.${key}`),
    count: resultSummary.value?.[key]
  }))
])
function historyCaller(run) {
  return run.api_key ? `API Key · ${run.api_key.name}` : run.username || '—'
}

async function copyRunId() {
  if (await copyToClipboard(selectedUuid.value)) {
    showSuccess(t('common.copied'))
  } else {
    showError(t('lensRuns.copyRunIdFailed'))
  }
}

function historyActions(run) {
  return [
    { key: 'answer', label: t('lensRuns.viewQuestionAnswer'), icon: Eye },
    ...(run.available_actions?.inspect_configuration
      ? [{ key: 'trace', label: t('lensRuns.viewTrace'), icon: Activity }]
      : [])
  ]
}
function openHistoryAction(action, run, trigger) {
  openDetail(run.uuid)
  detailReturnFocus = trigger
  activeDetailTab.value = action === 'trace' ? 'execution' : 'results'
}

function monitorActions(run) {
  const actions = [
    { key: 'overview', label: t('common.viewDetails'), icon: Eye }
  ]
  const availability = run.available_actions
  if (availability?.inspect_configuration) {
    actions.push({
      key: 'trace',
      label: t('lensRuns.viewTrace'),
      icon: Activity
    })
  }
  if (canOperateRuns.value) {
    const types = ['retry', 'resume', 'cancel'].filter(
      (type) => availability?.[type]
    )
    if (types.length) actions.push({ key: 'operations', divider: true })
    for (const type of types) {
      actions.push({
        key: type,
        label: t(`lensRuns.${type}Action`),
        icon: runActionIcons[type],
        variant: type === 'cancel' ? 'danger' : undefined
      })
    }
  }
  return actions
}

function openMonitorAction(action, run, trigger) {
  if (action === 'overview' || action === 'trace') {
    if (action === 'trace' && !run.available_actions?.inspect_configuration)
      return
    openDetail(run.uuid)
    detailReturnFocus = trigger
    if (action === 'trace') activeDetailTab.value = 'execution'
    return
  }
  if (!run.available_actions?.[action]) return
  trigger?.focus({ preventScroll: true })
  requestRunAction(action, run)
}

function setHistoryView(view) {
  historyView.value = view
  filters.value.result = ''
  filters.value.status = ''
  page.value = 1
  fetchRuns()
}
function setResultFilter(result) {
  filters.value.result = result
  filters.value.status = ''
  onFiltersChanged()
}
function resultTone(run) {
  if (
    run.status === 'failed' ||
    (run.status === 'done' && run.outcome === 'blocked')
  )
    return 'bad'
  if (run.status === 'done') return run.outcome === 'partial' ? 'warn' : 'ok'
  if (run.status === 'queued') return 'warn'
  if (['running', 'streaming', 'awaiting_user_input'].includes(run.status))
    return 'info'
  return 'neutral'
}
function resultText(run) {
  if (run.status === 'done' && ['partial', 'blocked'].includes(run.outcome))
    return statusText(run.outcome)
  return statusText(run.status)
}

const monitorQuickStatuses = [
  'done',
  'failed',
  'running',
  'queued',
  'cancelled',
  'blocked'
]
const statusFilterOptions = computed(() =>
  historyView.value === 'monitor'
    ? [...monitorQuickStatuses, 'partial', 'awaiting_user_input']
    : ['done', 'failed', 'active', 'queued', 'cancelled', 'awaiting_user_input']
)
const advancedFilterCount = computed(
  () =>
    ['lensnode', 'model', 'start_date', 'end_date', 'source'].filter(
      (key) => filters.value[key]
    ).length +
    Number(
      Boolean(filters.value.status) &&
        (historyView.value === 'history' ||
          !monitorQuickStatuses.includes(filters.value.status))
    )
)

const statusSummaryCards = computed(() => [
  {
    status: '',
    label: t('common.all'),
    count: statusSummary.value?.total
  },
  ...monitorQuickStatuses.map((status) => ({
    status,
    label: statusText(status),
    count: monitorSummary.value?.[status]
  }))
])

const totalPages = computed(() =>
  total.value > 0 ? Math.ceil(total.value / pageSize.value) : 1
)

const visionQuery = computed(() => {
  const step = (detail.value?.steps || []).find(
    (item) => item.step_type === 'multimodal'
  )
  return step?.multimodal?.query || ''
})

const visionFailureReason = computed(() => {
  const step = (detail.value?.steps || []).find(
    (item) => item.step_type === 'multimodal'
  )
  return step?.failure_reason
    ? runFailureMessage(
        step.failure_reason,
        t,
        t('lens.chat.errorImagePreprocessing')
      )
    : ''
})

function outputFileStatusLabel(status) {
  const value = status === '' || status == null ? 'published' : status
  return ['candidate', 'published', 'superseded'].includes(value)
    ? t(`lensRuns.fileStatus.${value}`)
    : t('common.status.unknown')
}

const plannedEvidence = computed(() => detail.value?.planned_evidence || {})
const hasPlannedEvidence = computed(
  () => Object.keys(plannedEvidence.value).length > 0
)
const plannerStatus = computed(() => {
  const status = plannedEvidence.value.planner_status
  return ['valid', 'repaired', 'fallback'].includes(status) ? status : ''
})
const plannerStatusLabel = computed(() =>
  plannerStatus.value
    ? t(`lensRuns.plannedEvidencePlannerStatus.${plannerStatus.value}`)
    : '-'
)

const terminationMessage = computed(() => {
  const {
    reason,
    capability,
    error_type: errorType
  } = detail.value?.termination_detail || {}
  const label = (group, value) => {
    if (typeof value !== 'string' || !/^[a-z_]+$/.test(value)) return ''
    const key = `lensRuns.termination.${group}.${value}`
    return te(key) ? t(key) : ''
  }
  const messages = [
    label('reason', reason) || t('lensRuns.termination.unknown'),
    label('capability', capability),
    label('errorType', errorType)
  ].filter(Boolean)
  return messages.join(' · ')
})

const AGENT_ROUNDS_KEYS = {
  flash: 'flash',
  fast: 'fast',
  balanced: 'balanced',
  deep: 'deep',
  max: 'max'
}

const agentRoundsLabel = computed(() => {
  if (typeof detail.value?.deep_thinking === 'boolean') {
    return t(
      detail.value.deep_thinking
        ? 'lensAdmin.thinkingModes.deep'
        : 'lensAdmin.thinkingModes.normal'
    )
  }
  const value = detail.value?.agent_rounds
  const key = AGENT_ROUNDS_KEYS[value]
  return key ? t(`lensAdmin.agentRounds.${key}`) : value || '-'
})

const hasFailureSummary = computed(() => {
  const summary = detail.value?.failure_summary
  return Boolean(
    summary &&
      (summary.unresolved_failure_count ||
        summary.recovered_failure_count ||
        summary.warning_count)
  )
})

const showLiveProgress = computed(() => {
  const status = (
    detail.value?.executor_status ||
    detail.value?.status ||
    ''
  ).toLowerCase()
  return (
    ['running', 'streaming', 'queued', 'awaiting_user_input'].includes(
      status
    ) || Boolean(detail.value?.resume_by)
  )
})

function formatDate(val) {
  if (!val) return '-'
  try {
    return format(new Date(val), 'yyyy-MM-dd HH:mm')
  } catch {
    return String(val)
  }
}

function durationText(sec) {
  if (sec === null || sec === undefined) return '-'
  if (sec < 60) return `${Math.round(sec)}s`
  return `${Math.floor(sec / 60)}m ${Math.round(sec % 60)}s`
}

function statusClass(status) {
  const s = typeof status === 'string' ? status.toLowerCase() : ''
  const base = 'text-xs font-medium px-2 py-0.5 rounded'
  if (['completed', 'done'].includes(s)) {
    return `${base} bg-green-100 text-green-800`
  }
  if (['blocked', 'failed'].includes(s)) {
    return `${base} bg-red-100 text-red-800`
  }
  if (s === 'partial') return `${base} bg-amber-100 text-amber-800`
  if (s === 'cancelled') return `${base} bg-gray-100 text-gray-600`
  if (['running', 'streaming', 'queued'].includes(s))
    return `${base} bg-blue-100 text-blue-800`
  return `${base} bg-gray-100 text-gray-600`
}

function statusText(status) {
  const value = typeof status === 'string' ? status.toLowerCase() : ''
  if (['completed', 'done'].includes(value)) return t('lensRuns.statusDone')
  if (value === 'failed') return t('lensRuns.statusFailed')
  if (['running', 'streaming'].includes(value)) {
    return t('lensRuns.statusRunning')
  }
  if (value === 'queued') return t('lensRuns.statusQueued')
  if (value === 'cancelled') return t('lensRuns.statusCancelled')
  if (value === 'blocked') return t('lensRuns.statusBlocked')
  if (value === 'partial') return t('lensRuns.statusPartial')
  if (value === 'awaiting_user_input') {
    return t('lensRuns.statusAwaitingInput')
  }
  return value ? t('common.status.unknown') : '–'
}

function resourceTypeKey(resource) {
  return ['skill', 'mcp', 'tool', 'plugin', 'runtime'].includes(
    resource.resource_type
  )
    ? resource.resource_type
    : 'unknown'
}

function resourceTypeLabel(resource) {
  if (resource.resource_type === 'plugin' && resource.plugin_name) {
    return t('lensRuns.pluginResource', { name: resource.plugin_name })
  }
  const type = resourceTypeKey(resource)
  if (type === 'unknown') return t('common.status.unknown')
  if (type === 'plugin') return t('lensRuns.genericPluginResource')
  return t(`lensRuns.${type}Resource`)
}

function formatDateTime(val) {
  if (!val) return '-'
  try {
    return format(new Date(val), 'MM-dd HH:mm:ss')
  } catch {
    return String(val)
  }
}

function formatBytes(size) {
  if (size === null || size === undefined) return '-'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

function openPreview(file) {
  previewFile.value = file
}

function closePreview() {
  previewFile.value = null
}

async function downloadOutputFile(file) {
  if (!file?.url) return
  try {
    const blob = await fetchDeliverableBlob(file)
    const objectUrl = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = file.filename || 'download'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(objectUrl)
  } catch {
    showError(t('lensRuns.downloadFailed'))
  }
}

const queueText = computed(() => {
  const d = detail.value
  const sec = d?.control_queue_seconds
  if (sec === null || sec === undefined || sec < 0) return '-'
  return sec < 1 ? '<1s' : durationText(sec)
})

const admissionWaitText = computed(() => {
  const sec = detail.value?.admission_wait_seconds
  if (sec === null || sec === undefined || sec < 0) return '-'
  return sec < 1 ? '<1s' : durationText(sec)
})

function onFiltersChanged() {
  page.value = 1
  debouncedFetch()
}

function setStatusFilter(status) {
  if (filters.value.status === status) return
  filters.value.status = status
  onFiltersChanged()
}

function showRunningFromWarning() {
  setStatusFilter('running')
  nextTick(() =>
    monitorStatusGroup.value
      ?.querySelector('button[aria-pressed="true"]')
      ?.focus()
  )
}

function onUsernameChanged() {
  filters.value.user_id = ''
  filters.value.group_id = ''
  onFiltersChanged()
}

const debouncedFetch = useDebounceFn(() => fetchRuns(), 300)

function resetFilters() {
  filters.value = {
    api_key: '',
    q: '',
    username: '',
    user_id: '',
    group_id: '',
    assistant: '',
    lensnode: '',
    model: '',
    status: '',
    result: '',
    source: '',
    start_date: '',
    end_date: ''
  }
  advancedFiltersOpen.value = false
  page.value = 1
  router.replace({ path: route.path })
  fetchRuns()
  if (historyView.value === 'monitor') {
    nextTick(() => monitorStatusGroup.value?.querySelector('button')?.focus())
  } else {
    keywordSearch.value?.focus()
  }
}

function clearApiKeyFilter() {
  const query = { ...route.query }
  delete query.api_key
  router.replace({ path: route.path, query })
}

function requestRunAction(type, run) {
  if (!canOperateRuns.value || actionLoading.value) return
  const retryKey =
    type === 'retry'
      ? globalThis.crypto?.randomUUID?.() || String(Date.now())
      : null
  pendingAction.value = { type, run, retryKey }
}

function dismissRunAction() {
  if (!actionLoading.value) pendingAction.value = null
}

async function confirmRunAction() {
  const action = pendingAction.value
  if (!action || actionLoading.value || !canOperateRuns.value) return
  actionLoading.value = true
  const dialog = actionDescription.value?.closest('[role="alertdialog"]')
  dialog?.focus()
  try {
    if (action.type === 'cancel') {
      await cancelAdminRun(action.run.uuid)
    } else if (action.type === 'retry') {
      await retryAdminRun(action.run.uuid, action.retryKey)
    } else if (action.type === 'resume') {
      await resumeAdminRun(action.run.uuid)
    }
    pendingAction.value = null
    showSuccess(t(`lensRuns.actionSuccess.${action.type}`))
    await fetchRuns()
    if (detailVisible.value && selectedUuid.value === action.run.uuid) {
      await fetchDetail(true)
    }
    await nextTick()
    if (document.activeElement === document.body) {
      if (detailVisible.value) detailCloseButton.value?.focus()
      else runRefreshButton.value?.$el?.focus()
    }
  } catch (error) {
    showError(runRequestFailureMessage(error, t, t('lensRuns.actionFailed')))
  } finally {
    actionLoading.value = false
    if (pendingAction.value === action && dialog?.isConnected) {
      await nextTick()
      dialog.querySelector('button[data-variant="outline"]')?.focus()
    }
  }
}

async function exportRun() {
  if (!selectedUuid.value || !detail.value) return
  try {
    const trajectory = canInspectConfiguration.value
      ? await getAdminRunTrajectoryExport(selectedUuid.value)
      : undefined
    const blob = new Blob(
      [JSON.stringify({ run: detail.value, trajectory }, null, 2)],
      { type: 'application/json' }
    )
    const objectUrl = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = `run-${selectedUuid.value}.json`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(objectUrl)
    showSuccess(t('lensRuns.exportSuccess'))
  } catch (error) {
    showError(runRequestFailureMessage(error, t, t('lensRuns.exportFailed')))
  }
}

function handleDetailMoreAction(action) {
  if (action === 'export') exportRun()
}

function handlePageSizeChange() {
  page.value = 1
  fetchRuns()
}

function goPrevPage() {
  if (page.value <= 1) return
  page.value -= 1
  fetchRuns()
}

function goNextPage() {
  if (page.value >= totalPages.value) return
  page.value += 1
  fetchRuns()
}

function openDetail(uuid) {
  detailReturnFocus = null
  selectedUuid.value = uuid
  detailVisible.value = true
  detail.value = null
  activeDetailTab.value = 'overview'
  previewFile.value = null
  questionCanExpand.value = false
  questionExpanded.value = false
  void fetchDetail()
}

function closeDetail() {
  detailVisible.value = false
  selectedUuid.value = null
  detail.value = null
  previewFile.value = null
  questionCanExpand.value = false
  questionExpanded.value = false
  const trigger = detailReturnFocus
  detailReturnFocus = null
  if (trigger?.isConnected) {
    nextTick(() => {
      if (!detailVisible.value && trigger.isConnected) trigger.focus()
    })
  }
}

async function measureQuestionOverflow() {
  await nextTick()
  const element = questionTextRef.value
  if (!element) return

  element.classList.add('run-question-collapsed')
  const canExpand = element.scrollHeight > element.clientHeight + 1
  questionCanExpand.value = canExpand
  if (!canExpand || questionExpanded.value) {
    element.classList.remove('run-question-collapsed')
  }
}

async function navigateFromEvidence(evidenceRef) {
  if (String(evidenceRef).startsWith('E-FILE-')) {
    activeDetailTab.value = 'results'
  } else if (evidenceRef === 'E-RUN') {
    activeDetailTab.value = 'overview'
  } else {
    activeDetailTab.value = 'execution'
  }
  await nextTick()
  const panel = detailPanelRef.value
  panel?.querySelector(`[data-detail-tab="${activeDetailTab.value}"]`)?.focus()
  panel?.querySelector('.run-detail-scroll')?.scrollTo({ top: 0 })
}

async function fetchRuns() {
  const requestVersion = ++listRequestVersion
  loading.value = true
  loadError.value = ''
  try {
    const params = { page: page.value, page_size: pageSize.value }
    for (const [k, v] of Object.entries(filters.value)) {
      if (isDelegated.value && ['username', 'user_id', 'group_id'].includes(k))
        continue
      if (v)
        params[
          k === 'status' && historyView.value === 'monitor'
            ? 'monitor_status'
            : k
        ] = v
    }
    const data = await getAdminRuns(params)
    if (requestVersion !== listRequestVersion) return
    runs.value = data?.results ?? []
    total.value = data?.total ?? 0
    statusSummary.value = resolveRunSummary(data)
    resultSummary.value = data?.result_summary ?? null
    monitorSummary.value = data?.monitor_summary ?? null
    stalledRunCount.value = data?.monitor_stalled_count ?? 0
    hasLoaded.value = true
  } catch (e) {
    if (requestVersion !== listRequestVersion) return
    loadError.value = runRequestFailureMessage(e, t, t('common.error'))
    showError(loadError.value)
  } finally {
    if (requestVersion === listRequestVersion) loading.value = false
  }
}

async function fetchDetail(background = false) {
  const uuid = selectedUuid.value
  if (!uuid) return
  if (!background) {
    detailLoading.value = true
    detailError.value = ''
    detail.value = null
  }
  try {
    const result = await getAdminRun(uuid)
    if (selectedUuid.value !== uuid) return
    detail.value = result
    questionExpanded.value = false
  } catch (e) {
    if (!background && selectedUuid.value === uuid) {
      detailError.value = runRequestFailureMessage(e, t, t('common.error'))
      detail.value = null
    }
  } finally {
    if (!background && selectedUuid.value === uuid) {
      detailLoading.value = false
      await measureQuestionOverflow()
    }
  }
}

function applyTrajectoryRunUpdate(run) {
  if (!run || run.uuid !== selectedUuid.value || !detail.value) return
  detail.value = { ...detail.value, ...run }
}

function scheduleDetailRefresh() {
  clearTimeout(detailRefreshTimer)
  if (!detailVisible.value || !ACTIVE_RUN_STATUSES.has(detail.value?.status)) {
    return
  }
  detailRefreshTimer = setTimeout(async () => {
    await fetchDetail(true)
    scheduleDetailRefresh()
  }, 2000)
}

onMounted(() => {
  restoreDetailWidth()
  filters.value.api_key = String(route.query.api_key || '')
  filters.value.user_id = String(route.query.user_id || '')
  filters.value.group_id = String(route.query.group_id || '')
  filters.value.username = String(route.query.username || '')
  filters.value.source = ['user', 'evaluation'].includes(
    String(route.query.source || '')
  )
    ? String(route.query.source)
    : ''
  filters.value.assistant = String(route.query.assistant || '')
  filters.value.lensnode = String(route.query.lensnode || '')
  filters.value.model = String(route.query.model || '')
  advancedFiltersOpen.value = advancedFilterCount.value > 0
  void Promise.all([
    listAssistants()
      .then((items) => {
        assistants.value = items
      })
      .catch(() => {
        assistants.value = []
      }),
    fetchRuns()
  ])
})

watch(
  () => route.query.api_key,
  (value) => {
    const uuid = String(value || '')
    if (filters.value.api_key === uuid) return
    filters.value.api_key = uuid
    page.value = 1
    fetchRuns()
  }
)

watch(
  () => route.query.run,
  (uuid) => {
    if (typeof uuid === 'string' && uuid && uuid !== selectedUuid.value)
      openDetail(uuid)
  },
  { immediate: true }
)

watch(
  [detailVisible, () => detail.value?.status],
  () => scheduleDetailRefresh(),
  { immediate: true }
)

watch(
  detailVisible,
  async (open) => {
    if (!open) return
    // The row menu restores its trigger after this render.
    await nextTick()
    if (detailVisible.value) {
      detailCloseButton.value?.focus({ preventScroll: true })
    }
  },
  { flush: 'post' }
)

onBeforeUnmount(() => clearTimeout(detailRefreshTimer))
</script>

<style scoped>
.run-action-submit[data-variant='primary'] {
  border-color: transparent;
  background: linear-gradient(#7c99f8, #6384f4);
}
:global(
  :root:has(.layout-admin)
    .run-action-submit[data-ui-button][data-variant='primary']
) {
  color: #0f1530;
}
.run-action-submit[data-variant='danger'] {
  border-color: transparent;
  background: #d4503f;
  color: #1a0b09;
}
:global(:root[data-theme='dark'] .run-action-submit[data-variant='primary']) {
  background: var(--sl-accent);
}
:global(:root[data-theme='dark'] .run-action-submit[data-variant='danger']) {
  background: #f2806f;
}
.run-action-submit:not(:disabled):hover {
  filter: brightness(1.08);
}

.run-page-heading {
  flex-wrap: wrap;
  justify-content: flex-start;
}
.run-page-heading h1 {
  display: block;
}
.run-page-heading .admin-heading-count {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  white-space: nowrap;
}
.run-heading-actions {
  flex-shrink: 0;
  margin-inline-start: auto;
}
.run-heading-actions button {
  height: 36px;
  padding: 0 18px;
  gap: 6px;
  border-color: var(--sl-border-strong);
  background: var(--sl-bg-surface);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}
.run-heading-actions button:hover {
  background: var(--sl-bg-hover);
}
.run-view-tabs {
  align-self: stretch;
  width: auto;
  margin-bottom: 12px;
  gap: 2px;
  border-radius: 999px;
  order: 0;
  overflow: visible;
}
:global(:root[data-theme='dark'] .admin-status-tabs.run-view-tabs) {
  background: rgb(var(--sl-bg-selected-rgb));
}
.run-view-tabs button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  min-height: 30px;
  height: auto;
  padding-inline: 14px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 1;
  white-space: normal;
  overflow-wrap: anywhere;
}
.run-view-tabs button[aria-pressed='true'] {
  background: linear-gradient(180deg, #7c99f8, var(--sl-accent));
  color: #0f1530;
  box-shadow: none;
}
:global(:root[data-theme='dark'] .run-view-tabs button[aria-pressed='true']) {
  background: var(--sl-accent);
}
.run-view-tabs small {
  margin: 0;
  color: inherit;
  font: 500 10px/1 var(--sl-font-mono, monospace);
}
.run-view-tabs button:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -2px;
}
.is-history-view .run-result-tabs {
  width: auto;
  gap: 2px;
  scrollbar-width: none;
}
.is-history-view .run-result-tabs button {
  display: inline-flex;
  align-items: center;
  height: 28px;
  padding-inline: 12px;
  gap: 5px;
  font-size: 12px;
  line-height: 1;
}
.is-history-view .run-result-tabs small {
  margin: 0;
  font: 500 10px/1 var(--sl-font-mono, monospace);
}
.run-list-toolbar .admin-status-tabs.run-monitor-status-tabs {
  gap: 2px;
  background: rgb(var(--sl-bg-selected-rgb));
  scrollbar-width: none;
}
.run-monitor-status-tabs button {
  display: inline-flex;
  height: 28px;
  align-items: center;
  gap: 5px;
  padding-inline: 12px;
  font-size: 12px;
  line-height: 1;
}
.run-monitor-status-tabs small {
  margin: 0;
  color: var(--sl-text-subtle);
  font: 500 10px/1 var(--sl-font-mono, monospace);
}
.run-monitor-status-tabs button[aria-pressed='true'] small {
  color: var(--sl-brand-strong);
}
:global(
  :root[data-theme='dark'] .run-monitor-status-tabs button[aria-pressed='true']
) {
  background: var(--sl-bg-raised);
  box-shadow: none;
}
.run-monitor-status-tabs button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
.run-monitor-warning {
  --run-warning-accent: #c27a0a;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--run-warning-accent) 22%, transparent);
  border-radius: 14px;
  background: #fff4de;
  color: #8b5000;
  font-size: 12.5px;
  line-height: 1.55;
}
:global(:root[data-theme='dark'] .run-monitor-warning) {
  --run-warning-accent: #efb04c;
  background: rgb(239 176 76 / 14%);
  color: var(--run-warning-accent);
}
.run-monitor-warning svg {
  flex: none;
  color: var(--run-warning-accent);
}
.run-monitor-warning p {
  flex: 1;
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}
.run-monitor-warning strong {
  font-weight: 600;
}
.run-monitor-warning button {
  min-height: 30px;
  max-width: 45%;
  padding: 3px 13px;
  border: 1px solid var(--sl-border-strong);
  border-radius: 999px;
  background: var(--sl-bg-surface);
  color: var(--sl-text-secondary);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1;
  overflow-wrap: anywhere;
}
.run-monitor-warning button:hover {
  background: var(--sl-bg-hover);
}
.run-monitor-warning button:focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: 2px;
}
.run-monitor-table .run-monitor-stalled {
  color: var(--sl-text-secondary);
}
.run-monitor-stalled::before {
  background: #c27a0a;
}
:global(:root[data-theme='dark'] .run-monitor-stalled::before) {
  background: #efb04c;
}
.run-monitor-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 11px;
  padding: 56px 20px;
  text-align: center;
}
.run-monitor-empty-icon {
  display: grid;
  width: 44px;
  height: 44px;
  place-items: center;
  border-radius: 12px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-subtle);
}
.run-monitor-empty-title {
  color: var(--sl-text-primary);
  font-size: 15px;
  font-weight: 700;
  line-height: 1.4;
  letter-spacing: -0.015em;
}
.run-monitor-empty-description {
  max-width: 46ch;
  color: var(--sl-text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.run-monitor-empty button {
  min-height: 32px;
  margin-top: 4px;
}
@media (pointer: coarse) {
  .run-monitor-status-tabs button,
  .run-monitor-warning button,
  .run-monitor-empty button {
    min-height: 44px;
    min-width: 44px;
  }
}
.is-history-view .run-list-toolbar .admin-toolbar-search {
  min-width: 0;
  padding-inline: 14px;
}
.is-history-view .run-list-toolbar .admin-filter-chip {
  max-width: min(100%, 200px);
}
.is-history-view .admin-filter-chip :deep(button[role='combobox']) {
  height: 34px;
  min-height: 34px;
  font-size: 12px;
}
.is-history-view .run-user-filter {
  flex: 0 0 90px;
  width: 90px;
  border-style: dashed;
  background: transparent;
}
.is-history-view .run-user-filter.is-set {
  flex-basis: 140px;
  width: 140px;
  border-style: solid;
  border-color: var(--sl-accent);
  background: var(--sl-brand-soft);
}
.is-history-view .run-more-filters {
  min-width: 34px;
  height: 34px;
  padding-inline: 8px;
  gap: 4px;
}
.is-history-view .run-more-filters[aria-expanded='true'] {
  background: var(--sl-brand-soft);
  color: var(--sl-brand-strong);
}
.is-history-view .run-list-toolbar :is(button, .run-user-filter):focus-visible {
  outline: 2px solid var(--sl-accent);
  outline-offset: -2px;
}
@media (max-width: 820px) {
  .run-page-heading {
    gap: 10px;
  }
  .run-page-heading p {
    margin-top: 2px;
  }
  .run-heading-actions,
  .run-heading-actions button {
    width: 100%;
  }
  .run-heading-actions button {
    height: 40px;
    min-height: 40px;
  }
  .is-history-view .run-list-toolbar {
    padding: 10px 12px;
  }
  .is-history-view .run-list-toolbar .admin-toolbar-search {
    flex-basis: 100%;
    height: 36px;
  }
  .is-history-view .admin-filter-chip :deep(button[role='combobox']),
  .is-history-view .run-user-filter,
  .is-history-view .run-more-filters {
    height: 36px;
    min-height: 36px;
  }
}
@media (pointer: coarse) {
  .run-heading-actions button,
  .run-view-tabs button,
  .is-history-view .run-result-tabs button,
  .is-history-view .admin-toolbar-search,
  .is-history-view .admin-filter-chip :deep(button[role='combobox']),
  .is-history-view .run-user-filter,
  .is-history-view .run-more-filters {
    min-height: 44px;
  }
  .is-history-view .run-more-filters {
    min-width: 44px;
  }
}
@media (max-width: 390px) and (pointer: coarse) {
  .is-history-view .run-result-tabs button {
    padding-inline: 8px;
  }
}
.run-history-table table {
  min-width: 0;
}
.run-history-compact-meta {
  display: none;
}
.run-history-result .prototype-run-state {
  white-space: normal;
  overflow-wrap: anywhere;
}
.admin-list-panel .run-monitor-table table {
  min-width: 0;
}
.run-monitor-table tr {
  border-bottom: 1px solid var(--sl-border-soft);
}
.run-monitor-table tbody tr {
  cursor: pointer;
}
.run-monitor-table tbody tr:hover {
  background: var(--sl-bg-hover);
}
.run-monitor-table .run-monitor-executor {
  width: 17%;
}
.run-monitor-table .run-monitor-state {
  width: 146px;
}
.run-monitor-table .run-monitor-tokens {
  width: 96px;
}
.run-monitor-table .run-monitor-duration {
  width: 86px;
}
.run-monitor-table .run-monitor-time {
  width: 116px;
  color: var(--sl-text-muted);
}
.run-monitor-table .run-monitor-actions {
  width: 60px;
  padding-inline: 0 16px;
  text-align: right;
}
.run-monitor-table td:is(.run-monitor-tokens, .run-monitor-duration) {
  color: var(--sl-text-muted);
  text-align: right;
  font-family: var(--sl-font-mono, monospace);
  font-variant-numeric: tabular-nums;
}
.run-monitor-table :is(.run-monitor-question, .run-monitor-caller) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.45;
}
.run-monitor-meta {
  overflow: hidden;
  margin-top: 2px;
  color: var(--sl-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
  font: 400 11.5px/1.3 var(--sl-font-mono, monospace);
}
.run-monitor-table .prototype-run-state {
  white-space: normal;
}
.run-monitor-table .prototype-run-state > span {
  color: var(--sl-text-secondary);
}
.run-monitor-mobile-label {
  display: none;
}
.run-monitor-actions :deep(.row-action-trigger svg) {
  width: 16px;
  height: 16px;
  transform: rotate(90deg);
}
@media (821px <= width <= 1100px) {
  .run-monitor-table .run-monitor-executor {
    display: none;
  }
  .run-monitor-table .run-monitor-state {
    width: 104px;
  }
  .run-monitor-table .run-monitor-tokens,
  .run-monitor-table .run-monitor-duration {
    width: 66px;
  }
  .run-monitor-table .run-monitor-time {
    width: 86px;
  }
}
@media (821px <= width <= 920px) {
  .run-monitor-table .run-monitor-duration {
    display: none;
  }
}
@media (max-width: 820px) {
  .run-monitor-table :is(colgroup, thead) {
    display: none;
  }
  .run-monitor-table :is(table, tbody, tr) {
    display: block;
  }
  .run-monitor-table tr {
    padding: 12px 14px;
  }
  .admin-list-panel .run-monitor-table td {
    display: flex;
    width: auto;
    height: auto;
    align-items: center;
    padding: 3px 0;
    border: 0;
    font-size: 12.5px;
    line-height: 17.5px;
  }
  .admin-list-panel
    .run-monitor-table
    td:is(.run-monitor-executor, .run-monitor-tokens, .run-monitor-duration) {
    display: none;
  }
  .admin-list-panel .run-monitor-table .run-monitor-question-cell {
    display: block;
    padding-bottom: 6px;
  }
  .run-monitor-table .run-monitor-question {
    display: -webkit-box;
    white-space: normal;
    overflow-wrap: anywhere;
    line-height: 1.3;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
  }
  .run-monitor-mobile-label {
    display: inline;
    flex: 0 0 86px;
    color: var(--sl-text-muted);
  }
  .admin-list-panel .run-monitor-table .run-monitor-actions {
    justify-content: flex-end;
    padding: 1px 0 0;
  }
  .run-monitor-actions :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }
}
.run-column-caller {
  width: 110px;
}
.run-column-assistant {
  width: 170px;
}
.run-column-result {
  width: 110px;
}
.run-column-time {
  width: 145px;
}
.run-column-actions {
  width: 44px;
}
@media (821px <= width <= 1160px) {
  .run-column-caller {
    width: 100px;
  }
  .run-column-assistant {
    width: 116px;
  }
  .run-column-result {
    width: 106px;
  }
  .run-column-time {
    width: 112px;
  }
  .run-column-actions {
    width: 52px;
  }
  .run-history-table .run-history-menu {
    padding-inline: 0 8px;
    text-align: right;
  }
}

@media (821px <= width <= 1023px) {
  .run-column-caller,
  .run-column-assistant,
  .run-history-caller,
  .run-history-assistant {
    display: none;
  }
  .run-history-table .run-history-question {
    display: -webkit-box;
    white-space: normal;
    overflow-wrap: anywhere;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
  }
  .run-history-compact-meta {
    display: flex;
    gap: 8px;
    margin-top: 3px;
    color: var(--sl-text-muted);
    font-size: 11.5px;
    line-height: 1.3;
  }
  .run-history-compact-meta > span {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

@media (821px <= width <= 1160px) and (pointer: coarse) {
  .run-history-menu :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }
}

.run-source-badge {
  @apply inline-flex shrink-0 items-center rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700;
}

.run-attachment :deep(.auth-image) {
  max-width: 180px;
  max-height: 180px;
  object-fit: cover;
  border: 1px solid #e5e7eb;
}
.run-document-attachment {
  @apply flex max-w-sm items-center gap-2 rounded-lg border border-gray-200
    bg-white px-3 py-2 text-left text-sm text-gray-700;
}
.run-document-attachment span {
  @apply truncate;
}
.run-detail-header {
  padding: 14px 18px;
}
.run-detail-header h2 {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.015em;
}
.run-detail-id {
  @apply truncate font-mono font-normal text-theme-muted;
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.3;
}
.run-detail-close {
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
}
.run-detail-tabs {
  gap: 18px;
  padding-inline: 18px;
}
.run-detail-footer {
  @apply flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-line bg-surface;
  min-height: 59px;
  padding: 9px 18px;
}
.is-history-detail .run-detail-header {
  align-items: flex-start;
  gap: 10px;
}
.is-history-detail .run-detail-header h2 {
  display: -webkit-box;
  overflow: hidden;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.is-history-detail .run-detail-tabs {
  scrollbar-width: none;
}
.is-history-detail .detail-tab {
  min-height: 37px;
  line-height: 1;
}
.is-history-detail .detail-tab-active {
  color: var(--sl-brand-strong);
  font-weight: 600;
}
.is-history-detail .run-detail-footer {
  justify-content: flex-start;
}
.is-history-detail .run-detail-footer :deep(button) {
  min-height: 34px;
  border-radius: 8px;
}
.is-history-detail .run-copy-id {
  margin-inline-start: auto;
}
.run-results-history {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 16px 18px;
}
.run-results-question-row,
.run-results-answer-row {
  display: flex;
  min-width: 0;
  gap: 11px;
}
.run-results-question-row {
  justify-content: flex-end;
}
.run-results-question {
  max-width: 80%;
  border: 1px solid transparent;
  border-radius: 20px 20px 6px 20px;
  padding: 10px 14px;
  background: var(--sl-brand-soft);
  color: var(--sl-text-primary);
  font-size: 13.5px;
  line-height: 1.8;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.run-results-avatar {
  display: grid;
  flex: 0 0 28px;
  height: 28px;
  place-items: center;
  border-radius: 7px;
  background: var(--sl-accent);
  color: var(--sl-on-accent, #fff);
}
.run-results-answer {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
  padding: 3px 5px;
}
.run-results-answer :deep(.markdown-content) {
  font-size: 15px;
  line-height: 1.9;
}
.run-results-answer :deep(.markdown-content > p) {
  line-height: inherit;
}
.run-results-answer :deep(.markdown-content > :last-child) {
  margin-bottom: 0;
}
.run-results-no-answer {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid var(--sl-border-default);
  border-radius: 8px;
  color: var(--sl-text-secondary);
  font-size: 12.5px;
  line-height: 1.55;
}
.run-results-no-answer svg {
  flex: 0 0 16px;
  margin-top: 2px;
}
.run-results-failed {
  border-color: rgba(212, 80, 63, 0.22);
  background: #fdeceb;
  color: #a8382a;
}
:global(:root[data-theme='dark']) .run-results-failed {
  border-color: rgba(242, 128, 111, 0.22);
  background: rgba(242, 128, 111, 0.14);
  color: #ffac9e;
}
.run-results-metadata h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--sl-text-muted);
  font: 600 10px/1 var(--sl-font-mono, monospace);
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.run-results-metadata h3::after {
  flex: 1;
  height: 1px;
  background: var(--sl-border-default);
  content: '';
}
.run-results-metadata dl {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  align-items: baseline;
  gap: 9px 12px;
  overflow-wrap: anywhere;
}
.run-results-metadata dt {
  color: var(--sl-text-muted);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
}
.run-results-metadata dd {
  color: var(--sl-text-primary);
  font-size: 12.5px;
  line-height: 1.5;
}
.run-detail-resize-handle {
  display: none;
  position: absolute;
  top: 0;
  bottom: 0;
  left: -3px;
  z-index: 20;
  width: 8px;
  cursor: col-resize;
  touch-action: none;
}
.run-detail-resize-handle::after {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 3px;
  width: 2px;
  background: transparent;
  content: '';
}
.run-detail-resize-handle:hover::after,
.run-detail-resize-handle:focus-visible::after,
.run-detail-resizing .run-detail-resize-handle::after {
  background: #6366f1;
}
.run-detail-resizing {
  cursor: col-resize;
  user-select: none;
}
@media (min-width: 821px) {
  .run-detail-panel {
    width: var(--run-detail-width, 860px);
    max-width: var(--run-detail-max-width, 100%);
    border-left: 1px solid var(--sl-border-default);
  }
  .run-detail-resize-handle {
    display: block;
  }
}
@media (max-width: 820px) {
  .run-detail-header {
    padding: 9.5px 12px;
  }
  .run-detail-close,
  .run-detail-controls :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }
  .run-detail-tabs {
    gap: 12px;
    padding-inline: 12px;
  }
  .run-detail-footer {
    min-height: 55px;
    padding: 5px 12px;
  }
  .run-detail-footer :deep(button),
  .run-detail-footer > a {
    min-height: 44px;
  }
  .is-history-detail .run-detail-header {
    padding: 12px;
  }
  .is-history-detail .run-detail-close,
  .is-history-detail .run-detail-controls :deep(.row-action-trigger) {
    width: 32px;
    height: 32px;
  }
  .is-history-detail .run-detail-footer :deep(button) {
    flex: 1;
  }
  .run-results-history {
    padding: 14px 12px;
  }
  .run-results-question {
    max-width: 92%;
    padding: 9px 12px;
    font-size: 14px;
  }
  .run-results-avatar {
    flex-basis: 24px;
    height: 24px;
  }
  .run-results-metadata dl {
    grid-template-columns: 88px minmax(0, 1fr);
  }
}
@media (pointer: coarse) {
  .is-history-detail .run-detail-close,
  .is-history-detail .run-detail-controls :deep(.row-action-trigger) {
    width: 44px;
    height: 44px;
  }
  .is-history-detail .detail-tab,
  .is-history-detail .run-detail-footer :deep(button) {
    min-height: 44px;
  }
}
.overview-section {
  @apply rounded-lg border border-gray-200 bg-gray-50/70 p-3;
}
.overview-dashboard {
  @apply space-y-3;
}
.overview-section-heading {
  @apply flex flex-wrap items-start justify-between gap-3;
}
.overview-section-description {
  @apply mt-1 text-xs leading-5 text-gray-500;
}
.overview-hero {
  @apply bg-white;
}
.overview-hero-header {
  @apply flex flex-wrap items-start justify-between gap-3 border-b
    border-gray-200 pb-3;
}
.overview-eyebrow {
  @apply text-[11px] font-semibold uppercase tracking-wide text-gray-400;
}
.overview-hero-title {
  @apply mt-1 text-base font-semibold text-gray-900;
}
.overview-hero-context {
  @apply mt-1 text-xs text-gray-500;
}
.overview-status-group {
  @apply flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2;
}
.overview-status-item {
  @apply flex items-center gap-2;
}
.overview-status-item > span:last-child {
  @apply text-xs font-semibold;
}
.overview-kpi-grid {
  @apply mt-3 grid grid-cols-2 divide-x divide-y divide-gray-200
    overflow-hidden rounded-md border border-gray-200 bg-gray-50 sm:grid-cols-4
    sm:divide-y-0;
}
.overview-kpi {
  @apply min-w-0 bg-white px-3 py-2.5;
}
.overview-kpi-value {
  @apply mt-1 block truncate text-lg font-semibold leading-5 text-gray-900;
}
.overview-kpi-note {
  @apply mt-1 block truncate text-[11px] text-gray-400;
}
.overview-meta-row {
  @apply mt-3 grid gap-2 border-t border-gray-100 pt-3 sm:grid-cols-2
    lg:grid-cols-4;
}
.overview-meta-item {
  @apply flex min-w-0 items-center gap-2;
}
.overview-meta-item .overview-label {
  @apply shrink-0;
}
.overview-meta-value {
  @apply min-w-0 text-xs font-medium text-gray-700;
}
.overview-alert-row {
  @apply mt-3 grid gap-2 rounded-md border border-amber-200 bg-amber-50 px-3
    py-2 text-xs text-amber-800 sm:grid-cols-2;
}
.overview-alert-row > div:first-child {
  @apply flex min-w-0 flex-wrap items-center gap-2;
}
.overview-alert-value {
  @apply min-w-0 break-words font-medium;
}
.overview-usage-section {
  @apply border-indigo-100 bg-indigo-50/40;
}
.overview-token-breakdown {
  @apply mt-3 grid grid-cols-2 gap-px overflow-hidden rounded-md border
    border-indigo-100 bg-indigo-100 sm:grid-cols-4;
}
.overview-token-breakdown > div {
  @apply bg-white px-3 py-2;
}
.resource-ledger {
  @apply mt-3 overflow-hidden rounded-lg border border-gray-200 bg-white;
}
.resource-ledger-summary {
  @apply grid grid-cols-3 divide-x divide-gray-200 border-b border-gray-200
    bg-gray-50;
}
.resource-ledger-summary-item {
  @apply min-w-0 px-3 py-2.5;
}
.resource-ledger-summary-label {
  @apply block truncate text-[10px] font-semibold uppercase tracking-wide
    text-gray-500;
}
.resource-ledger-summary-value {
  @apply mt-1 block text-lg font-semibold text-gray-900 tabular-nums;
}
.resource-ledger-header {
  @apply grid grid-cols-[minmax(0,1fr)_auto_2.5rem] items-center gap-3 border-b
    border-gray-100 px-3 py-2 text-[10px] font-semibold uppercase tracking-wide
    text-gray-400;
}
.resource-ledger-list {
  @apply divide-y divide-gray-100;
}
.resource-ledger-row {
  @apply grid grid-cols-[minmax(0,1fr)_auto_2.5rem] items-center gap-3 px-3
    py-2.5 text-xs;
}
.resource-ledger-name {
  @apply flex min-w-0 items-center gap-2 font-medium text-gray-800;
}
.resource-ledger-type {
  @apply shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold
    uppercase tracking-wide;
}
.resource-ledger-type-skill {
  @apply border-blue-200 bg-blue-50 text-blue-700;
}
.resource-ledger-type-mcp {
  @apply border-emerald-200 bg-emerald-50 text-emerald-700;
}
.resource-ledger-type-plugin {
  @apply border-violet-200 bg-violet-50 text-violet-700;
}
.resource-ledger-type-tool {
  @apply border-gray-200 bg-gray-100 text-gray-600;
}
.resource-ledger-status {
  @apply whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] font-medium;
}
.resource-ledger-status-used {
  @apply bg-green-50 text-green-700;
}
.resource-ledger-status-idle {
  @apply bg-gray-100 text-gray-500;
}
.resource-ledger-count {
  @apply text-right text-sm text-gray-900 tabular-nums;
}
.resource-ledger-empty {
  @apply px-3 py-4 text-center text-xs text-gray-400;
}
.overview-usage-callout {
  @apply rounded-full bg-white px-2.5 py-1 text-xs font-medium text-indigo-700
    ring-1 ring-inset ring-indigo-100;
}
.overview-usage-metrics {
  @apply mt-3 grid grid-cols-2 gap-2 sm:grid-cols-2;
}
.overview-usage-metric {
  @apply rounded-md border border-indigo-100 bg-white px-3 py-2;
}
.overview-usage-value {
  @apply mt-1 text-lg font-semibold text-gray-900 tabular-nums;
}
.overview-title {
  @apply text-sm font-semibold text-gray-800;
}
.overview-grid {
  @apply mt-2.5 grid grid-cols-2 gap-x-4 gap-y-2.5 text-sm;
}
.overview-time-row {
  @apply mt-3 grid gap-2 border-t border-gray-100 pt-3 text-xs sm:grid-cols-2;
}
.overview-time-row > div {
  @apply flex min-w-0 items-center gap-2;
}
.overview-time-value {
  @apply min-w-0 truncate font-medium text-gray-700;
}
.question-toggle {
  @apply shrink-0 text-xs font-medium text-primary-600 underline-offset-2
    hover:text-primary-700 hover:underline focus:outline-none focus:ring-2
    focus:ring-primary-500/20;
}
.run-question-content {
  @apply rounded-md border border-gray-200 bg-gray-50 p-3 text-sm leading-5
    text-gray-800 whitespace-pre-wrap break-words;
}
.run-question-collapsed {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 10;
  overflow: hidden;
}
.overview-label {
  @apply text-xs text-gray-500;
}
.overview-value {
  @apply mt-1 text-sm font-medium text-gray-900;
}
.analysis-depth-pill {
  @apply inline-flex rounded-full border border-primary-200 bg-primary-50 px-2.5
    py-1 text-xs font-semibold text-primary-700;
}
.failure-pill {
  @apply inline-flex rounded-full px-2.5 py-1 text-xs font-semibold;
}
.failure-pill-error {
  @apply bg-red-100 text-red-800;
}
.failure-pill-recovered {
  @apply bg-green-100 text-green-800;
}
.failure-pill-warning {
  @apply bg-amber-100 text-amber-800;
}
.token-summary-pill {
  @apply inline-flex rounded-full border border-indigo-100 bg-white px-2.5 py-1
    text-xs font-medium text-gray-600;
}
.token-summary-pill-accent {
  @apply text-indigo-700;
}
.th {
  @apply px-4 py-3 text-left text-xs font-semibold text-gray-700 uppercase tracking-wider;
}
.td {
  @apply px-4 py-3 text-sm;
}

.feedback-pill {
  @apply inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold;
}

.feedback-pill-positive {
  @apply bg-green-100 text-green-800;
}

.feedback-pill-negative {
  @apply bg-red-100 text-red-800;
}

.detail-tab {
  @apply shrink-0 whitespace-nowrap border-b-2 border-transparent text-gray-500 transition-colors;
  min-height: 38px;
  font-size: 12.5px;
  font-weight: 500;
}
@media (max-width: 820px) {
  .detail-tab {
    min-height: 44px;
  }
}
.detail-tab:hover {
  @apply text-gray-700;
}
.detail-tab-active {
  @apply border-primary-500 text-primary-600;
}
.detail-tab-count {
  margin-inline-start: 3px;
  padding: 1px 5px;
  border-radius: 999px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-text-muted);
  font:
    500 10px/1 ui-monospace,
    monospace;
}

.run-execution-body {
  padding: 16px 18px;
  background: var(--sl-bg-surface);
}
@media (max-width: 820px) {
  .run-execution-body {
    padding: 14px 12px;
  }
}

.timeline {
  @apply pl-1;
}
.timeline-item {
  @apply relative pl-5 pb-4;
  border-left: 1.5px solid #e5e7eb;
}
.timeline-item:last-child {
  @apply pb-0;
  border-left-color: transparent;
}
.timeline-dot {
  @apply absolute left-0 top-1 h-2.5 w-2.5 rounded-full ring-2 ring-white;
  transform: translateX(-50%);
}
.timeline-row {
  @apply flex items-baseline justify-between gap-3;
}
.timeline-text {
  @apply text-sm text-gray-800 break-words;
}
.timeline-time {
  @apply shrink-0 text-xs text-gray-400 tabular-nums;
}
.timeline-detail {
  @apply mt-0.5 text-xs text-gray-500 break-all;
}

.timeline-preview {
  @apply mt-1 rounded border border-gray-100 bg-gray-50 px-2 py-1 text-xs
    text-gray-600 break-all;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.dot-blue {
  background: #3b82f6;
}
.dot-purple {
  background: #8b5cf6;
}
.dot-green {
  background: #10b981;
}
.dot-amber {
  background: #f59e0b;
}
.dot-red {
  background: #ef4444;
}
.dot-gray {
  background: #9ca3af;
}
.dot-indigo {
  background: #6366f1;
}
</style>
