<template>
  <BaseDrawer
    :show="show"
    :title="datasource?.name || t('lensAdmin.datasourceDetail.title')"
    :subtitle="detailSubtitle"
    width="5xl"
    panel-class="knowledge-drawer knowledge-detail-drawer"
    :close-on-backdrop="!settingsBusy"
    @close="!settingsBusy && $emit('close')"
  >
    <template v-if="datasource" #tabs>
      <div
        class="knowledge-detail-tabs"
        role="tablist"
        :aria-label="t('lensAdmin.datasourceDetail.title')"
        @focusout="resetTabFocus"
      >
        <button
          v-for="(tab, index) in detailTabs"
          :id="`${detailId}-tab-${tab}`"
          :key="tab"
          class="detail-tab"
          type="button"
          role="tab"
          :aria-selected="activeTab === tab"
          :aria-controls="`${detailId}-panel-${tab}`"
          :tabindex="focusedTab === tab ? 0 : -1"
          @focus="focusedTab = tab"
          @click="selectTab(tab, $event)"
          @keydown.left.prevent="focusTab(index - 1, $event)"
          @keydown.right.prevent="focusTab(index + 1, $event)"
          @keydown.home.prevent="focusTab(0, $event)"
          @keydown.end.prevent="focusTab(-1, $event)"
        >
          <span>{{ t(`lensAdmin.datasourceDetail.tabs.${tab}`) }}</span>
          <small v-if="tab === 'details' && historyTotal !== null">
            {{ n(historyTotal) }}
          </small>
        </button>
      </div>
    </template>

    <div v-if="datasource">
      <div
        v-show="activeTab === 'basic'"
        :id="`${detailId}-panel-basic`"
        role="tabpanel"
        :aria-labelledby="`${detailId}-tab-basic`"
        tabindex="0"
        class="knowledge-detail-basic knowledge-detail-summary"
      >
        <section
          class="datasource-storage-block knowledge-detail-section knowledge-detail-storage"
        >
          <h3>{{ t('lensAdmin.datasourceDetail.storage.title') }}</h3>
          <template v-if="datasourceStorageUsage">
            <dl class="knowledge-storage-metrics">
              <div class="knowledge-storage-total">
                <dt class="sr-only">
                  {{ t('lensAdmin.datasourceDetail.storage.total') }}
                </dt>
                <dd>{{ datasourceStorageUsage.total }}</dd>
              </div>
              <div
                v-for="item in datasourceStorageUsage.breakdown"
                :key="item.kind"
                :data-storage-part="item.kind"
                :class="{
                  'knowledge-storage-keyed':
                    datasourceStorageUsage.rawShare !== null
                }"
              >
                <dt>{{ item.label }}</dt>
                <dd>{{ item.value }}</dd>
              </div>
            </dl>
            <div
              v-if="
                datasourceStorageUsage.rawShare !== null ||
                datasourceStorageUsage.empty
              "
              class="knowledge-storage-bar"
              aria-hidden="true"
            >
              <span
                v-if="datasourceStorageUsage.rawShare !== null"
                class="knowledge-storage-split"
                :style="{
                  '--knowledge-storage-raw-share': `${datasourceStorageUsage.rawShare}%`
                }"
              />
            </div>
          </template>
          <p v-else class="knowledge-storage-unknown">
            {{ t('lensAdmin.datasourceDetail.storage.notMeasured') }}
          </p>
        </section>
        <section class="knowledge-detail-section knowledge-detail-config">
          <h3>{{ t('lensAdmin.datasourceDetail.settings.configuration') }}</h3>
          <dl class="knowledge-detail-kv">
            <div
              v-for="item in datasourceConfigurationDetails"
              :key="item.label"
            >
              <dt>{{ item.label }}</dt>
              <dd :class="item.mono ? 'font-mono' : ''">{{ item.value }}</dd>
            </div>
          </dl>
        </section>
        <DataSourceDetailSettings
          ref="settingsForm"
          :show="show"
          :datasource="datasource"
          :blocked="readonly"
          @busy="settingsBusy = $event"
          @dirty="settingsDirty = $event"
          @saved="$emit('settings-saved', $event)"
        />
        <details class="knowledge-detail-advanced">
          <summary>
            {{ t('lensAdmin.datasourceDetail.settings.advanced') }}
          </summary>
          <div class="knowledge-detail-basic">
            <DrawerSection
              :title="t('lensAdmin.datasourceDetail.basicInfo')"
              spacing="none"
              class="datasource-overview-block knowledge-detail-section"
            >
              <template #actions
                ><StatusBadge :status="datasource.status"
              /></template>
              <dl class="knowledge-detail-kv mt-3">
                <div
                  v-for="item in datasourceOverviewDetails"
                  :key="item.label"
                  class="min-w-0 bg-surface-sunken px-3 py-2.5"
                  :class="item.wide ? 'col-span-2' : ''"
                >
                  <dt class="text-[11px] font-medium text-ink-500">
                    {{ item.label }}
                  </dt>
                  <dd
                    class="mt-1 truncate text-sm font-medium text-ink-900"
                    :class="item.mono ? 'font-mono text-xs' : ''"
                    :title="item.value"
                  >
                    {{ item.value }}
                  </dd>
                </div>
              </dl>
              <div
                v-if="datasource.deployments?.length"
                class="mt-4 rounded-lg border border-line bg-surface-sunken p-3"
              >
                <div class="mb-2 text-xs font-semibold text-ink-700">
                  {{ t('lensAdmin.fields.lensnode') }}
                </div>
                <div class="space-y-2">
                  <div
                    v-for="deployment in datasource.deployments"
                    :key="deployment.uuid"
                    class="grid grid-cols-2 gap-3 rounded-md border border-line bg-surface px-3 py-2"
                  >
                    <div class="min-w-0">
                      <div class="text-[11px] text-ink-500">
                        {{ t('lensAdmin.fields.lensnode') }}
                      </div>
                      <div class="truncate text-sm font-medium text-ink-900">
                        {{
                          deployment.lensnode_name || deployment.lensnode_uuid
                        }}
                      </div>
                    </div>
                    <div class="min-w-0">
                      <div class="text-[11px] text-ink-500">
                        {{ t('lensAdmin.fields.targetPath') }}
                      </div>
                      <div class="truncate font-mono text-xs text-ink-700">
                        {{ deployment.target_path || '-' }}
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </DrawerSection>

            <section
              v-if="isUploadDatasource && originalUploadFiles.length"
              class="datasource-resource-block knowledge-detail-section"
            >
              <h3 class="text-sm font-semibold text-ink-900">
                {{ t('lensAdmin.datasourceDetail.originalFiles') }}
              </h3>
              <div
                class="knowledge-original-files mt-3 rounded-lg border border-line"
              >
                <div
                  class="grid grid-cols-[minmax(0,1fr)_8rem_5rem_6rem] gap-3 bg-surface-sunken px-3 py-2 text-xs font-semibold text-ink-600"
                >
                  <span>{{ t('lensAdmin.datasourceDetail.fileName') }}</span>
                  <span>{{ t('lensAdmin.datasourceDetail.uploadedAt') }}</span>
                  <span class="text-right">{{
                    t('lensAdmin.datasourceDetail.fileSize')
                  }}</span>
                  <span class="text-right">{{
                    t('lensAdmin.datasourceDetail.uploadStatus.label')
                  }}</span>
                </div>
                <div
                  v-for="file in originalUploadFiles"
                  :key="file.name"
                  class="grid grid-cols-[minmax(0,1fr)_8rem_5rem_6rem] items-center gap-3 border-t border-line px-3 py-2 text-sm"
                >
                  <span
                    class="min-w-0 truncate text-ink-800"
                    :title="file.name"
                    >{{ file.name }}</span
                  >
                  <span class="text-xs text-ink-500">{{
                    formatDateTime(file.uploadedAt)
                  }}</span>
                  <span class="text-right text-xs text-ink-500">{{
                    formatFileSize(file.size)
                  }}</span>
                  <span class="text-right">
                    <span
                      class="inline-flex rounded border px-1.5 py-0.5 text-[11px] font-medium"
                      :class="UPLOAD_STATUS_CLASS[file.status]"
                    >
                      {{
                        t(
                          `lensAdmin.datasourceDetail.uploadStatus.${file.status}`
                        )
                      }}
                    </span>
                  </span>
                </div>
              </div>
            </section>

            <section
              v-if="
                !isUploadDatasource &&
                (datasourceResourceDetails.length ||
                  organizationRepositories.length)
              "
              class="datasource-resource-block knowledge-detail-section"
            >
              <h3 class="text-sm font-semibold text-ink-900">
                {{ t('lensAdmin.datasourceDetail.resourceAndTarget') }}
              </h3>
              <dl class="knowledge-detail-kv mt-3">
                <div
                  v-for="item in datasourceResourceDetails"
                  :key="item.label"
                  class="min-w-0 bg-surface-sunken px-3 py-2.5"
                  :class="item.wide ? 'col-span-2' : ''"
                >
                  <dt class="text-[11px] font-medium text-ink-500">
                    {{ item.label }}
                  </dt>
                  <dd
                    class="mt-1 break-words text-sm font-medium text-ink-900"
                    :class="item.mono ? 'font-mono text-xs' : ''"
                  >
                    <a
                      v-if="item.href"
                      class="line-clamp-2 break-all text-brand-600 hover:text-brand-700"
                      :href="item.href"
                      :title="item.value"
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {{ item.value }}
                    </a>
                    <template v-else>{{ item.value }}</template>
                  </dd>
                </div>
              </dl>
              <div
                v-if="organizationRepositories.length"
                class="mt-3 space-y-2"
              >
                <div
                  v-for="repo in organizationRepositories"
                  :key="repo.repo_url || repo.name || repo.path"
                  class="rounded-lg border border-line bg-surface-sunken px-3 py-2"
                >
                  <div class="flex min-w-0 items-center gap-2">
                    <PluginIcon
                      :plugin-key="datasource.plugin_key"
                      :src="pluginIconUrls[datasource.plugin_key]"
                      :label="datasource.plugin_key || datasource.source_type"
                    />
                    <span
                      class="min-w-0 flex-1 truncate text-xs font-medium text-ink-800"
                      :title="repo.name || repo.path || repo.repo_url"
                    >
                      {{ repo.name || repo.path || repo.repo_url }}
                    </span>
                    <span
                      v-if="repo.branch"
                      class="max-w-40 shrink-0 truncate rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-[11px] text-ink-500"
                      :title="repo.branch"
                    >
                      {{ repo.branch }}
                    </span>
                  </div>
                  <a
                    v-if="repo.repo_url"
                    class="mt-1 block truncate font-mono text-xs text-brand-600 hover:text-brand-700"
                    :href="repo.repo_url"
                    :title="repo.repo_url"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {{ repo.repo_url }}
                  </a>
                </div>
              </div>
            </section>

            <DrawerSection
              v-if="isSyncableDatasource"
              :title="t('lensAdmin.datasourceDetail.sync')"
              class="datasource-sync-block knowledge-detail-section"
            >
              <dl class="knowledge-detail-kv mt-3">
                <div
                  v-for="item in datasourceSyncDetails"
                  :key="item.label"
                  class="min-w-0 rounded-lg bg-surface-sunken px-3 py-2.5"
                  :class="item.wide ? 'col-span-2 sm:col-span-3' : ''"
                >
                  <dt class="text-[11px] font-medium text-ink-500">
                    {{ item.label }}
                  </dt>
                  <dd
                    class="mt-1 truncate text-sm font-medium text-ink-900"
                    :class="item.mono ? 'font-mono text-xs' : ''"
                    :title="item.value"
                  >
                    {{ item.value }}
                  </dd>
                </div>
              </dl>
              <div
                v-if="datasourceSyncError"
                class="mt-3 rounded-lg border border-danger-200 bg-danger-50 px-3 py-2.5"
              >
                <p class="text-[11px] font-medium text-danger-600">
                  {{ t('lensAdmin.datasourceDetail.lastError') }}
                </p>
                <p class="mt-1 break-words font-mono text-xs text-danger-700">
                  {{ datasourceSyncError }}
                </p>
              </div>
            </DrawerSection>

            <DrawerSection
              v-if="isSyncableDatasource"
              :title="t('lensAdmin.datasourceDetail.retrieval')"
              class="datasource-retrieval-block knowledge-detail-section"
            >
              <div class="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                <article
                  v-for="group in datasourceRetrievalGroups"
                  :key="group.key"
                  class="rounded-lg bg-surface-sunken p-3"
                  :class="group.wide ? 'sm:col-span-2' : ''"
                >
                  <h4 class="text-xs font-semibold text-ink-800">
                    {{ group.title }}
                  </h4>
                  <dl
                    class="mt-3 grid grid-cols-2 gap-x-4 gap-y-3"
                    :class="group.wide ? 'sm:grid-cols-4' : ''"
                  >
                    <div
                      v-for="item in group.items"
                      :key="item.label"
                      class="min-w-0"
                      :class="item.wide ? 'col-span-2' : ''"
                    >
                      <dt class="text-[11px] leading-4 text-ink-500">
                        {{ item.label }}
                      </dt>
                      <dd
                        class="mt-1 break-words text-xs font-medium text-ink-800"
                        :class="[
                          item.mono ? 'font-mono' : '',
                          item.enabled === true ? 'text-success-700' : '',
                          item.enabled === false ? 'text-ink-500' : ''
                        ]"
                      >
                        {{ item.value }}
                      </dd>
                    </div>
                  </dl>
                </article>
              </div>
            </DrawerSection>
          </div>
        </details>
      </div>
      <div
        v-show="activeTab === 'details'"
        ref="taskHistoryPanel"
        :id="`${detailId}-panel-details`"
        role="tabpanel"
        :aria-labelledby="`${detailId}-tab-details`"
        tabindex="0"
        class="knowledge-task-history"
        :aria-busy="tasksLoading"
      >
        <p
          v-if="tasksLoading && !tasks.length"
          role="status"
          class="knowledge-history-empty"
        >
          {{ t('common.loading') }}
        </p>
        <p
          v-else-if="!tasks.length && failedTaskPage === null"
          class="knowledge-history-empty"
        >
          {{ t('common.noData') }}
        </p>
        <ol v-else-if="tasks.length" class="knowledge-timeline">
          <li
            v-for="task in tasks"
            :key="task.id"
            class="knowledge-timeline-item"
          >
            <span
              class="knowledge-timeline-dot"
              :data-outcome="dataSourceTaskOutcome(task)"
              aria-hidden="true"
            >
              <CheckIcon
                v-if="dataSourceTaskOutcome(task) === 'completed'"
                :size="12"
              />
              <XIcon
                v-else-if="
                  ['failed', 'cancelled'].includes(dataSourceTaskOutcome(task))
                "
                :size="12"
              />
              <TriangleAlertIcon
                v-else-if="dataSourceTaskOutcome(task) === 'partial'"
                :size="12"
              />
              <ClockIcon v-else :size="12" />
            </span>
            <div class="knowledge-timeline-content">
              <button
                type="button"
                class="knowledge-timeline-open"
                :disabled="tasksLoading"
                :aria-expanded="expandedTaskId === task.id"
                :aria-controls="`datasource-task-${task.id}`"
                @click="toggleTaskExpand(task)"
              >
                <span class="knowledge-timeline-heading">
                  <b>
                    {{ taskTypeLabel(task) }} ·
                    {{
                      t(
                        `lensAdmin.datasourceDetail.timeline.${dataSourceTaskOutcome(task)}`
                      )
                    }}
                  </b>
                  <ChevronRightIcon
                    :size="13"
                    :class="{
                      'knowledge-timeline-expanded': expandedTaskId === task.id
                    }"
                    aria-hidden="true"
                  />
                </span>
                <span
                  v-if="task.metadata?.filename"
                  class="knowledge-timeline-summary"
                >
                  {{ task.metadata.filename }}
                </span>
                <span
                  v-if="dataSourceTaskSummary(task, t)"
                  class="knowledge-timeline-summary"
                >
                  {{ dataSourceTaskSummary(task, t) }}
                </span>
                <span class="knowledge-timeline-meta">
                  <span class="knowledge-timeline-date">
                    <time :datetime="task.started_at || task.created_at">{{
                      formatHistoryDate(task.started_at || task.created_at)
                    }}</time>
                  </span>
                  <span>{{ formatTrigger(task) }}</span>
                  <span v-if="task.duration != null">
                    {{ t('lensAdmin.datasourceDetail.details.colDuration') }}
                    {{ formatDuration(task.duration) }}
                  </span>
                </span>
              </button>
              <div
                :id="`datasource-task-${task.id}`"
                v-show="expandedTaskId === task.id"
                class="knowledge-timeline-detail"
              >
                <template v-if="expandedTaskId === task.id">
                  <p v-if="expandedTaskDetailLoading" role="status">
                    {{ t('common.loading') }}
                  </p>
                  <p
                    v-else-if="expandedTaskError"
                    role="alert"
                    class="knowledge-settings-error"
                  >
                    {{ t('common.error') }}
                  </p>
                  <template v-else>
                    <dl class="knowledge-detail-kv">
                      <div>
                        <dt>{{ t('taskManagement.list.taskId') }}</dt>
                        <dd class="font-mono">
                          {{ expandedTask?.task_id || emptyValue }}
                        </dd>
                      </div>
                      <div>
                        <dt>{{ t('taskManagement.list.finishedAt') }}</dt>
                        <dd>
                          {{ formatHistoryDate(expandedTask?.finished_at) }}
                        </dd>
                      </div>
                    </dl>
                    <TaskSummaryCard
                      v-if="
                        expandedTask?.status === 'FAILURE' ||
                        expandedTask?.error ||
                        expandedTask?.metadata?.error ||
                        expandedTask?.metadata?.progress_message_code ||
                        expandedTask?.metadata?.progress_step ||
                        expandedTask?.metadata?.progress_message ||
                        expandedTask?.metadata?.progress_percent != null
                      "
                      :task="expandedTask"
                      :show-status="false"
                      :show-stats="false"
                    />
                  </template>
                </template>
              </div>
            </div>
          </li>
        </ol>

        <div
          v-if="failedTaskPage !== null"
          class="mt-3 flex flex-wrap items-center gap-x-3"
        >
          <p role="alert" class="knowledge-settings-error">
            {{ t('common.loadFailed') }}
          </p>
          <BaseButton
            class="knowledge-history-retry"
            variant="outline"
            size="sm"
            :aria-disabled="tasksLoadInFlight"
            @click="retryTaskPage"
          >
            {{ t('common.tryAgain') }}
          </BaseButton>
        </div>

        <div
          v-if="totalCount > 0"
          class="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4"
        >
          <p class="text-sm text-ink-500">
            {{ t('common.pagination.showing', paginationShowing) }}
          </p>
          <div class="flex items-center gap-2">
            <BaseButton
              variant="outline"
              size="sm"
              :disabled="currentPage <= 1"
              :aria-disabled="tasksLoadInFlight || currentPage <= 1"
              :title="t('common.pagination.previous')"
              @click="goPrevPage"
            >
              <svg
                class="h-4 w-4"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  stroke-width="2"
                  d="M15 19l-7-7 7-7"
                />
              </svg>
              <span class="sr-only">{{ t('common.pagination.previous') }}</span>
            </BaseButton>
            <BaseButton
              variant="outline"
              size="sm"
              :disabled="currentPage >= totalPages"
              :aria-disabled="tasksLoadInFlight || currentPage >= totalPages"
              :title="t('common.pagination.next')"
              @click="goNextPage"
            >
              <svg
                class="h-4 w-4"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  stroke-width="2"
                  d="M9 5l7 7-7 7"
                />
              </svg>
              <span class="sr-only">{{ t('common.pagination.next') }}</span>
            </BaseButton>
          </div>
        </div>
      </div>
      <div
        v-show="activeTab === 'files'"
        :id="`${detailId}-panel-files`"
        role="tabpanel"
        :aria-labelledby="`${detailId}-tab-files`"
        tabindex="0"
        class="space-y-3"
      >
        <div class="knowledge-file-toolbar">
          <form
            class="knowledge-file-search-form"
            @submit.prevent="searchFiles"
          >
            <label class="knowledge-file-search">
              <SearchIcon class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <input
                v-model="fileQuery"
                :aria-label="
                  t('lensAdmin.datasourceDetail.files.searchPlaceholder')
                "
                :placeholder="
                  t('lensAdmin.datasourceDetail.files.searchPlaceholder')
                "
                type="search"
                @input="!$event.target.value && searchFiles()"
              />
            </label>
          </form>
          <BaseSelect
            v-model="fileSyncStatus"
            class="min-w-0"
            :aria-label="t('lensAdmin.datasourceDetail.files.syncStatus')"
            size="sm"
            filter-menu
            @change="searchFiles"
          >
            <option value="">
              {{ t('lensAdmin.datasourceDetail.files.allSync') }}
            </option>
            <option value="synced">
              {{ t('lensAdmin.datasourceDetail.files.syncSynced') }}
            </option>
            <option value="missing">
              {{ t('lensAdmin.datasourceDetail.files.syncMissing') }}
            </option>
            <option value="failed">
              {{ t('lensAdmin.datasourceDetail.files.syncFailed') }}
            </option>
          </BaseSelect>
          <BaseSelect
            v-model="fileConversionStatus"
            class="min-w-0"
            :aria-label="t('lensAdmin.datasourceDetail.files.conversionStatus')"
            size="sm"
            filter-menu
            @change="searchFiles"
          >
            <option value="">
              {{ t('lensAdmin.datasourceDetail.files.allConversion') }}
            </option>
            <option value="success">
              {{ t('lensAdmin.datasourceDetail.files.conversionSuccess') }}
            </option>
            <option value="failed">
              {{ t('lensAdmin.datasourceDetail.files.conversionFailed') }}
            </option>
            <option value="skipped">
              {{ t('lensAdmin.datasourceDetail.files.conversionSkipped') }}
            </option>
            <option value="not_converted">
              {{ t('lensAdmin.datasourceDetail.files.notConverted') }}
            </option>
          </BaseSelect>
        </div>
        <div
          data-file-catalog
          class="overflow-hidden rounded-lg border border-line bg-surface"
        >
          <div
            class="hidden grid-cols-[minmax(0,1fr)_56px_105px_110px_74px] gap-3 bg-surface-sunken px-2 py-2 text-xs font-semibold text-ink-600 sm:grid"
          >
            <span>{{ t('lensAdmin.datasourceDetail.files.path') }}</span>
            <span>{{ t('lensAdmin.datasourceDetail.files.type') }}</span>
            <span>{{ t('lensAdmin.datasourceDetail.files.syncStatus') }}</span>
            <span>{{
              t('lensAdmin.datasourceDetail.files.conversionStatus')
            }}</span>
            <span class="text-right">{{
              t('lensAdmin.datasourceDetail.fileSize')
            }}</span>
          </div>
          <DataSourceFileTree
            v-if="fileNodes.length"
            :nodes="fileNodes"
            :aria-label="t('lensAdmin.datasourceDetail.tabs.files')"
            :on-toggle="loadFileNodePage"
            :on-load-more="loadFileNodePage"
          />
          <div
            v-else-if="filesLoading && !filesError"
            class="px-4 py-8 text-center text-sm text-ink-500"
            role="status"
          >
            {{ t('common.loading') }}
          </div>
          <div
            v-else-if="!filesError"
            class="px-4 py-8 text-center text-sm text-ink-500"
          >
            {{ t('lensAdmin.datasourceDetail.files.empty') }}
          </div>
          <DataSourceFilePagination
            v-if="filesCount || filesError"
            :loaded="filesLoadedCount"
            :total="filesCount"
            :has-more="filesHasMore"
            :loading="filesLoading"
            :error="filesError"
            @load="loadFilePage"
          />
        </div>
      </div>
    </div>
    <div v-else class="py-12 text-center text-sm text-ink-500">
      {{ t('lensAdmin.datasourceDetail.selectHint') }}
    </div>
    <template v-if="datasource" #footer>
      <div class="knowledge-detail-footer">
        <BaseButton
          v-if="isSyncableDatasource && isDataSourceSyncing(datasource)"
          variant="danger"
          :disabled="settingsBusy || readonly"
          @click="$emit('cancel-sync', datasource)"
        >
          <span>{{ t('lensAdmin.actions.cancelSync') }}</span>
        </BaseButton>
        <BaseButton
          v-else-if="isSyncableDatasource"
          variant="primary"
          :disabled="settingsBusy || readonly || datasource.status !== 'active'"
          @click="$emit('sync', datasource)"
        >
          <RefreshCwIcon
            class="knowledge-detail-sync-icon"
            aria-hidden="true"
          />
          <span>{{ t('lensAdmin.knowledgeBulk.actions.sync') }}</span>
        </BaseButton>
        <BaseButton
          v-if="activeTab === 'basic'"
          @click="settingsForm?.saveSettings()"
          variant="outline"
          :loading="settingsBusy"
          :disabled="readonly || !settingsDirty"
        >
          <span>{{ t('lensAdmin.datasourceDetail.settings.save') }}</span>
        </BaseButton>
        <BaseButton
          variant="outline"
          :disabled="settingsBusy"
          @click="$emit('close')"
        >
          <span>{{ t('common.close') }}</span>
        </BaseButton>
        <details
          ref="moreActions"
          class="knowledge-detail-more"
          @keydown.esc="closeMoreOnEscape"
        >
          <summary
            :aria-label="t('lensAdmin.datasourceDetail.settings.more')"
            :title="t('lensAdmin.datasourceDetail.settings.more')"
          >
            <EllipsisIcon aria-hidden="true" />
            <span>{{ t('lensAdmin.datasourceDetail.settings.more') }}</span>
          </summary>
          <div>
            <BaseButton
              variant="outline"
              :disabled="settingsBusy || readonly"
              @click="selectMoreAction('edit')"
              >{{ t('common.edit') }}</BaseButton
            >
            <BaseButton
              variant="outline"
              :disabled="settingsBusy || readonly"
              @click="selectMoreAction('toggle-enabled')"
              >{{
                datasource.status === 'active'
                  ? t('lensAdmin.actions.disableDatasource')
                  : t('lensAdmin.actions.enableDatasource')
              }}</BaseButton
            >
            <BaseButton
              variant="outline"
              :disabled="
                settingsBusy || readonly || datasource.status !== 'active'
              "
              @click="selectMoreAction('reprocess')"
              >{{ t('lensAdmin.actions.reprocess') }}</BaseButton
            >
          </div>
        </details>
      </div>
    </template>
  </BaseDrawer>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  CheckIcon,
  XIcon,
  TriangleAlertIcon,
  ClockIcon,
  ChevronRightIcon,
  SearchIcon,
  Ellipsis as EllipsisIcon,
  RefreshCw as RefreshCwIcon
} from '@lucide/vue'
import { useUserStore } from '@/store/user'

import api from '@/api'
import { listDataSourceSyncTasks } from '@/api/lens'
import { llmAdminApi } from '@/admin/api/llmAdmin'
import { extractResponseData } from '@/utils/api'
import { lensNodeErrorMessage } from '@/utils/lensNodeErrors'
import { runFailureMessage } from '@/utils/runFailureMessages'
import { formatDuration } from '@/utils/formatting'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PluginIcon from '@/components/ui/PluginIcon.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import DrawerSection from '@/components/ui/DrawerSection.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import TaskSummaryCard from '@/components/task-management/TaskSummaryCard.vue'

import {
  EMPTY_VALUE as emptyValue,
  compactUuid,
  formatLLMConfigLabel,
  normalizeList
} from './adminHelpers'
import {
  dataSourceBranch,
  dataSourcePolicyLabel,
  dataSourceRepositories,
  dataSourceRepositoryUrl,
  datasourceTaskTriggerLabel,
  isOrganizationDataSource,
  isDataSourceSyncing,
  latestUploadTasksByFilename
} from './datasourceHelpers'
import DataSourceDetailSettings from './DataSourceDetailSettings.vue'
import {
  dataSourceTaskOutcome,
  dataSourceTaskSummary
} from './datasourceTimeline.js'
import DataSourceFileTree from './components/DataSourceFileTree.vue'
import DataSourceFilePagination from './components/DataSourceFilePagination.vue'
import { buildDataSourceFileTree } from './dataSourceFileTree'
import { useShortDateTime } from './useShortDateTime'

const props = defineProps({
  show: { type: Boolean, default: false },
  datasource: { type: Object, default: null },
  pluginIconUrls: { type: Object, default: () => ({}) },
  lensnodes: { type: Array, default: () => [] }
})

const emit = defineEmits([
  'cancel-sync',
  'close',
  'edit',
  'reprocess',
  'sync',
  'settings-saved',
  'toggle-enabled',
  'upload'
])

const { t, n, locale } = useI18n()
const formatDateTime = useShortDateTime()
const detailId = useId()
const detailTabs = ['basic', 'details', 'files']
const activeTab = ref('basic')
const focusedTab = ref('basic')
const historyTotal = ref(null)

function selectTab(tab, event) {
  focusedTab.value = tab
  if (activeTab.value === tab) return
  activeTab.value = tab
  const body = event.currentTarget
    .closest('[data-drawer-panel]')
    ?.querySelector('[data-drawer-body]')
  if (body) body.scrollTop = 0
}

function focusTab(index, event) {
  const tabs = event.currentTarget.parentElement.children
  tabs[(index + tabs.length) % tabs.length]?.focus()
}

function resetTabFocus(event) {
  if (!event.currentTarget.contains(event.relatedTarget))
    focusedTab.value = activeTab.value
}

const settingsForm = ref(null)
const settingsBusy = ref(false)
const settingsDirty = ref(false)
const moreActions = ref(null)

function closeMore() {
  if (!moreActions.value?.open) return
  moreActions.value.open = false
  moreActions.value.querySelector('summary')?.focus()
}

function closeMoreOnEscape(event) {
  if (!moreActions.value?.open) return
  event.preventDefault()
  event.stopPropagation()
  closeMore()
}

function selectMoreAction(action) {
  closeMore()
  emit(action, props.datasource)
}

const userStore = useUserStore()
const readonly = computed(() => userStore.delegation?.mode === 'readonly')
const isSyncableDatasource = computed(
  () => !['managed_workspace', 'upload'].includes(props.datasource?.source_type)
)
const isUploadDatasource = computed(
  () =>
    props.datasource?.source_type === 'upload' ||
    props.datasource?.plugin_key === 'file_upload'
)
const UPLOAD_STATUS_CLASS = {
  uploading: 'border-warning-200 bg-warning-50 text-warning-700',
  processed: 'border-success-200 bg-success-50 text-success-700'
}

function uploadFileStatus(task) {
  const status = String(task?.status || '').toUpperCase()
  if (PROCESSING_STATUSES.has(status)) return 'uploading'
  return 'processed'
}

const originalUploadFiles = computed(() =>
  [...latestUploadTasksByFilename(uploadTasks.value).values()].map((task) => {
    const metadata = task.metadata || {}
    return {
      name: metadata.filename,
      size: Number(metadata.byte_size) || 0,
      uploadedAt: task.created_at,
      status: uploadFileStatus(task)
    }
  })
)

function formatFileSize(bytes) {
  if (!bytes) return '-'
  return `${new Intl.NumberFormat().format(Math.ceil(bytes / 1024))} KB`
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return emptyValue
  if (bytes < 1024) return `${n(bytes)} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let size = bytes
  let unit = 'B'
  for (const candidate of units) {
    size /= 1024
    unit = candidate
    if (size < 1024 || candidate === 'TB') break
  }
  const fractionDigits = size >= 10 ? 0 : 1
  const formatted = new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits
  }).format(size)
  return `${formatted} ${unit}`
}

const tasks = ref([])
const tasksLoading = ref(false)
const failedTaskPage = ref(null)
const taskHistoryPanel = ref(null)
const expandedTaskError = ref(false)
let expandedTaskSequence = 0
const currentPage = ref(1)
const totalCount = ref(0)
const totalPages = ref(1)
const pageSize = 10
const processingRefreshTimer = ref(null)
const processingRefreshInFlight = ref(false)
const tasksLoadInFlight = ref(false)
const taskRequestSeq = ref(0)
const taskListContextKey = ref('')

const uploadTasks = ref([])
const uploadTasksRequestSeq = ref(0)

const fileNodes = ref([])
const searchFileEntries = ref([])
const filesLoading = ref(false)
const filesError = ref(false)
const filesCount = ref(0)
const filePage = ref(1)
const filesHasMore = ref(false)
const filesRootDirectory = ref('')
const fileQuery = ref('')
const fileSyncStatus = ref('')
const fileConversionStatus = ref('')
const activeFileFilters = ref({
  query: '',
  sync_status: '',
  conversion_status: ''
})
const fileListContextKey = ref('')
const fileRequestSeq = ref(0)

const FILE_PAGE_SIZE = 100

const expandedTaskId = ref(null)
const expandedTask = ref(null)
const expandedTaskDetailLoading = ref(false)
const llmConfigOptions = ref([])
const llmConfigLoaded = ref(false)

const PROCESSING_STATUSES = new Set([
  'PENDING',
  'STARTED',
  'RETRY',
  'CANCELLING'
])
const TASK_METADATA_FIELDS = [
  'datasource_uuid',
  'trigger',
  'progress_percent',
  'phase',
  'overall_progress_percent',
  'phase_progress',
  'progress_counts',
  'last_substantive_progress_at',
  'progress_step',
  'progress_message_code',
  'progress_message',
  'sync_summary',
  'conversion_summary',
  'source_type',
  'target_path',
  'filename',
  'byte_size',
  'is_latest_version',
  'deleted',
  'duplicate',
  'error'
].join(',')

const paginationShowing = computed(() => ({
  from: (currentPage.value - 1) * pageSize + 1,
  to: Math.min(currentPage.value * pageSize, totalCount.value),
  total: totalCount.value
}))

function isProcessingStatus(status) {
  return PROCESSING_STATUSES.has(String(status || '').toUpperCase())
}

function formatHistoryDate(value) {
  if (!value) return emptyValue
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return emptyValue
  return new Intl.DateTimeFormat(locale.value, {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  }).format(date)
}

function clearExpandedTask() {
  expandedTaskSequence++
  expandedTaskDetailLoading.value = false
  expandedTaskError.value = false
  expandedTaskId.value = null
  expandedTask.value = null
}

function resetTaskList() {
  clearExpandedTask()
  failedTaskPage.value = null
  tasks.value = []
  totalCount.value = 0
  totalPages.value = 1
}

function resetFileList() {
  fileNodes.value = []
  searchFileEntries.value = []
  filesCount.value = 0
  filePage.value = 1
  filesHasMore.value = false
  filesRootDirectory.value = ''
  filesError.value = false
  filesLoading.value = false
}

const fileSearchActive = computed(() =>
  Object.values(activeFileFilters.value).some(Boolean)
)
const filesLoadedCount = computed(() =>
  fileSearchActive.value
    ? searchFileEntries.value.length
    : fileNodes.value.length
)

function mapFileNode(entry) {
  if (entry?.type === 'directory') {
    return {
      type: 'directory',
      name: entry.name || '',
      path: entry.path || '',
      children: null,
      loaded: false,
      loading: false,
      hasMore: false,
      page: 0,
      count: 0,
      error: false
    }
  }
  return {
    type: 'file',
    name: entry?.name || '',
    path: entry?.path || '',
    file: entry
  }
}

async function fetchFileEntries({ directory = '', page = 1 } = {}) {
  const uuid = props.datasource?.uuid
  const res = await api.get(`/lens/admin/datasources/${uuid}/files/`, {
    params: {
      page,
      page_size: FILE_PAGE_SIZE,
      directory,
      ...activeFileFilters.value
    }
  })
  const data = extractResponseData(res) || {}
  return {
    results: Array.isArray(data.results) ? data.results : [],
    count: Number(data.count) || 0
  }
}

async function loadFiles(trigger) {
  if (filesLoading.value) return
  const requestSeq = fileRequestSeq.value + 1
  fileRequestSeq.value = requestSeq
  const uuid = props.datasource?.uuid
  if (!uuid) {
    resetFileList()
    return
  }
  filesLoading.value = true
  try {
    const rootPage = await fetchFileEntries({ directory: '', page: 1 })
    if (
      requestSeq !== fileRequestSeq.value ||
      uuid !== props.datasource?.uuid
    ) {
      return
    }
    let directory = ''
    let results = rootPage.results
    let count = rootPage.count
    if (
      !fileSearchActive.value &&
      count === 1 &&
      results.length === 1 &&
      results[0]?.type === 'directory'
    ) {
      const nestedPage = await fetchFileEntries({
        directory: results[0].path,
        page: 1
      })
      if (
        requestSeq !== fileRequestSeq.value ||
        uuid !== props.datasource?.uuid
      ) {
        return
      }
      directory = results[0].path
      results = nestedPage.results
      count = nestedPage.count
    }
    filesRootDirectory.value = directory
    if (fileSearchActive.value) {
      searchFileEntries.value = results
      fileNodes.value = buildDataSourceFileTree(results)
    } else {
      fileNodes.value = results.map(mapFileNode)
    }
    filesCount.value = count
    filePage.value = 1
    filesHasMore.value = count > results.length
    filesError.value = false
    void focusFilePageStart(trigger, results[0])
  } catch {
    if (
      requestSeq !== fileRequestSeq.value ||
      uuid !== props.datasource?.uuid
    ) {
      return
    }
    filesError.value = true
  } finally {
    if (requestSeq === fileRequestSeq.value) {
      filesLoading.value = false
    }
  }
}

function searchFiles() {
  activeFileFilters.value = {
    query: fileQuery.value.trim(),
    sync_status: fileSyncStatus.value,
    conversion_status: fileConversionStatus.value
  }
  resetFileList()
  loadFiles()
}

async function loadFilePage(trigger) {
  if (filesLoading.value) return
  if (!filesHasMore.value) return loadFiles(trigger)
  const requestSeq = fileRequestSeq.value
  filesLoading.value = true
  const nextPage = filePage.value + 1
  try {
    const { results, count } = await fetchFileEntries({
      directory: filesRootDirectory.value,
      page: nextPage
    })
    if (requestSeq !== fileRequestSeq.value) return
    filePage.value = nextPage
    filesCount.value = count
    filesError.value = false
    if (fileSearchActive.value) {
      searchFileEntries.value = [...searchFileEntries.value, ...results]
      fileNodes.value = buildDataSourceFileTree(searchFileEntries.value)
    } else {
      fileNodes.value = [...fileNodes.value, ...results.map(mapFileNode)]
    }
    filesHasMore.value = filesLoadedCount.value < count
    void focusFilePageStart(trigger, results[0])
  } catch {
    if (requestSeq === fileRequestSeq.value) {
      filesError.value = true
    }
  } finally {
    if (requestSeq === fileRequestSeq.value) {
      filesLoading.value = false
    }
  }
}

async function loadFileNodePage(node, trigger) {
  if (node.loading) return
  node.loading = true
  const nextPage = node.page + 1
  try {
    const { results, count } = await fetchFileEntries({
      directory: node.path,
      page: nextPage
    })
    node.page = nextPage
    node.children = [...(node.children || []), ...results.map(mapFileNode)]
    node.hasMore = node.children.length < count
    node.loaded = true
    node.count = count
    node.error = false
    void focusFilePageStart(trigger, results[0])
  } catch {
    node.error = true
  } finally {
    node.loading = false
  }
}

async function focusFilePageStart(trigger, entry) {
  if (!trigger || document.activeElement !== trigger) return
  const scope = trigger.closest('[role="group"], [data-file-catalog]')
  if (!scope) return
  await nextTick()
  if (
    !scope.isConnected ||
    (document.activeElement !== trigger &&
      (trigger.isConnected || document.activeElement !== document.body))
  )
    return

  const parts = (entry?.path || '').split('/').filter(Boolean)
  while (parts.length) {
    const path = CSS.escape(parts.join('/'))
    const row = scope.querySelector(`[data-file-entry-path="${path}"]`)
    if (row) {
      const label = row.firstElementChild
      row.focus({ preventScroll: true })
      label.scrollIntoView({ block: 'nearest' })
      return
    }
    parts.pop()
  }
  if (!trigger.isConnected) {
    scope.parentElement.querySelector('button, input[type=search]')?.focus()
  }
}

function hasProcessingTasks() {
  return tasks.value.some((task) => isProcessingStatus(task.status))
}

function resetUploadTasks() {
  uploadTasksRequestSeq.value += 1
  uploadTasks.value = []
}

async function loadUploadTasks() {
  const requestSeq = uploadTasksRequestSeq.value + 1
  uploadTasksRequestSeq.value = requestSeq
  const uuid = props.datasource?.uuid
  if (!uuid) {
    uploadTasks.value = []
    return
  }
  try {
    const list = await listDataSourceSyncTasks(uuid)
    if (requestSeq !== uploadTasksRequestSeq.value) return
    uploadTasks.value = list
  } catch {
    if (requestSeq !== uploadTasksRequestSeq.value) return
    uploadTasks.value = []
  }
}

async function loadTasks({ page = currentPage.value, silent = false } = {}) {
  if (tasksLoadInFlight.value) return
  const requestSeq = taskRequestSeq.value + 1
  taskRequestSeq.value = requestSeq
  const uuid = props.datasource?.uuid
  if (!uuid) {
    resetTaskList()
    return false
  }
  tasksLoadInFlight.value = true
  tasksLoading.value = !silent
  try {
    const params = {
      page,
      page_size: pageSize,
      task_type: 'lens_datasource_all',
      metadata_fields: TASK_METADATA_FIELDS
    }
    const res = await api.get(`/lens/admin/datasources/${uuid}/sync-tasks/`, {
      params
    })
    const data = extractResponseData(res)
    const list =
      data?.results ?? data?.list ?? (Array.isArray(data) ? data : [])
    const serverTotal = data?.count ?? data?.pagination?.total
    const total = Number.isFinite(Number(serverTotal))
      ? Number(serverTotal)
      : list.length
    if (
      requestSeq !== taskRequestSeq.value ||
      uuid !== props.datasource?.uuid ||
      !props.show ||
      activeTab.value !== 'details'
    ) {
      return
    }
    if (page !== currentPage.value) clearExpandedTask()
    currentPage.value = page
    if (!silent) failedTaskPage.value = null
    tasks.value = list
    totalCount.value = total
    historyTotal.value =
      Number.isSafeInteger(serverTotal) && serverTotal >= 0 ? serverTotal : null
    totalPages.value = total > 0 ? Math.ceil(total / pageSize) : 1
    if (hasProcessingTasks()) startProcessingRefresh()
    else stopProcessingRefresh()
    return true
  } catch {
    if (
      requestSeq !== taskRequestSeq.value ||
      uuid !== props.datasource?.uuid ||
      !props.show ||
      activeTab.value !== 'details'
    ) {
      return
    }
    if (!silent) failedTaskPage.value = page
    return false
  } finally {
    if (requestSeq === taskRequestSeq.value) {
      tasksLoadInFlight.value = false
      tasksLoading.value = false
    }
  }
}

async function refreshProcessingTasks() {
  if (processingRefreshInFlight.value || tasksLoadInFlight.value) return
  const processingTasks = tasks.value.filter((task) =>
    isProcessingStatus(task.status)
  )
  if (!processingTasks.length) {
    stopProcessingRefresh()
    return
  }
  processingRefreshInFlight.value = true
  const requestSeq = taskRequestSeq.value
  try {
    const results = await Promise.allSettled(
      processingTasks.map((task) =>
        api.get(
          `/lens/admin/datasources/${props.datasource.uuid}/sync-tasks/${task.id}/`,
          {
            params: { metadata_fields: TASK_METADATA_FIELDS }
          }
        )
      )
    )
    if (requestSeq !== taskRequestSeq.value) return
    const refreshedById = new Map()
    results.forEach((result) => {
      if (result.status !== 'fulfilled') return
      const row = extractResponseData(result.value)
      if (row?.id == null) return
      refreshedById.set(String(row.id), row)
    })
    if (!refreshedById.size) return
    tasks.value = tasks.value.map((task) => {
      if (!refreshedById.has(String(task.id))) return task
      const updated = { ...task, ...refreshedById.get(String(task.id)) }
      if (expandedTaskId.value === task.id && expandedTask.value) {
        expandedTask.value = { ...expandedTask.value, ...updated }
      }
      return updated
    })
    if (!hasProcessingTasks()) {
      stopProcessingRefresh()
      await loadTasks({ silent: true })
    }
  } finally {
    processingRefreshInFlight.value = false
  }
}

function startProcessingRefresh() {
  if (processingRefreshTimer.value || !hasProcessingTasks()) return
  stopProcessingRefresh()
  processingRefreshTimer.value = window.setInterval(
    refreshProcessingTasks,
    3000
  )
}

function stopProcessingRefresh() {
  if (!processingRefreshTimer.value) return
  window.clearInterval(processingRefreshTimer.value)
  processingRefreshTimer.value = null
}

async function changeTaskPage(page, event) {
  if (tasksLoadInFlight.value) return
  const trigger = event?.currentTarget
  const restoreFocus = trigger && document.activeElement === trigger
  const request = loadTasks({ page })
  const requestSeq = taskRequestSeq.value
  const loaded = await request
  await nextTick()
  const panel = taskHistoryPanel.value
  if (
    !restoreFocus ||
    loaded === undefined ||
    requestSeq !== taskRequestSeq.value ||
    !panel?.isConnected ||
    !props.show ||
    activeTab.value !== 'details' ||
    (document.activeElement !== trigger &&
      (document.activeElement !== document.body ||
        (trigger.isConnected && !trigger.disabled)))
  )
    return
  const target =
    panel.querySelector(
      loaded ? '.knowledge-timeline-open' : '.knowledge-history-retry'
    ) || panel
  target.focus()
}

function goPrevPage(event) {
  if (currentPage.value > 1) changeTaskPage(currentPage.value - 1, event)
}

function goNextPage(event) {
  if (currentPage.value < totalPages.value)
    changeTaskPage(currentPage.value + 1, event)
}

function retryTaskPage(event) {
  if (failedTaskPage.value !== null) changeTaskPage(failedTaskPage.value, event)
}

async function toggleTaskExpand(task) {
  if (tasksLoading.value) return
  if (expandedTaskId.value === task.id) {
    clearExpandedTask()
    return
  }
  expandedTaskId.value = task.id
  expandedTask.value = task
  await loadExpandedTask(task.id)
}

async function loadExpandedTask(id) {
  const requestSeq = ++expandedTaskSequence
  const uuid = props.datasource?.uuid
  expandedTaskError.value = false
  expandedTaskDetailLoading.value = true
  try {
    const res = await api.get(
      `/lens/admin/datasources/${uuid}/sync-tasks/${id}/`,
      {
        params: { metadata_fields: TASK_METADATA_FIELDS }
      }
    )
    const data = extractResponseData(res)
    if (
      requestSeq === expandedTaskSequence &&
      uuid === props.datasource?.uuid &&
      expandedTaskId.value === id
    ) {
      expandedTask.value = data
    }
  } catch (e) {
    if (requestSeq === expandedTaskSequence) expandedTaskError.value = true
  } finally {
    if (requestSeq === expandedTaskSequence)
      expandedTaskDetailLoading.value = false
  }
}

function taskTypeLabel(task) {
  if (task?.module === 'lens_datasource_conversion') {
    return t('lensAdmin.datasourceDetail.details.taskTypeConversion')
  }
  if (task?.module === 'lens_datasource_upload') {
    return t('lensAdmin.datasourceDetail.details.taskTypeUpload')
  }
  return t('lensAdmin.datasourceDetail.details.taskTypeSync')
}

function formatTrigger(task) {
  return datasourceTaskTriggerLabel(task?.trigger || task?.metadata?.trigger, t)
}

watch([() => props.datasource?.uuid, () => props.show], () => {
  activeTab.value = 'basic'
  focusedTab.value = 'basic'
  historyTotal.value = null
})

watch(
  () => [props.datasource?.uuid, props.show, activeTab.value],
  ([uuid, visible, tab]) => {
    if (!visible || !uuid) {
      stopProcessingRefresh()
      taskRequestSeq.value += 1
      taskListContextKey.value = ''
      tasksLoadInFlight.value = false
      tasksLoading.value = false
      resetTaskList()
      resetUploadTasks()
      return
    }
    if (tab !== 'details') {
      stopProcessingRefresh()
      taskRequestSeq.value += 1
      tasksLoadInFlight.value = false
      tasksLoading.value = false
      resetTaskList()
      // The basic tab lists the datasource's current upload targets, derived
      // from the same upload task history the editor uses.
      if (tab === 'basic' && isUploadDatasource.value) {
        const uploadContextKey = `${uuid}:upload`
        if (taskListContextKey.value !== uploadContextKey) {
          taskListContextKey.value = uploadContextKey
          loadUploadTasks()
        }
        return
      }
      taskListContextKey.value = ''
      return
    }
    const contextKey = `${uuid}:${tab}`
    if (taskListContextKey.value === contextKey) {
      if (
        isDataSourceSyncing(props.datasource) &&
        !hasProcessingTasks() &&
        !tasksLoadInFlight.value
      ) {
        loadTasks({ silent: true })
      }
      return
    }
    taskListContextKey.value = contextKey
    tasksLoadInFlight.value = false
    stopProcessingRefresh()
    taskRequestSeq.value += 1
    currentPage.value = 1
    resetTaskList()
    loadTasks()
  },
  { immediate: true }
)

watch(
  () => [props.datasource?.uuid, props.show, activeTab.value],
  ([uuid, visible, tab]) => {
    if (!visible || !uuid || tab !== 'files') {
      fileRequestSeq.value += 1
      fileListContextKey.value = ''
      resetFileList()
      return
    }
    const contextKey = `${uuid}:${tab}`
    if (fileListContextKey.value === contextKey) return
    fileListContextKey.value = contextKey
    resetFileList()
    loadFiles()
  },
  { immediate: true }
)

watch(
  () => props.show,
  (visible) => {
    if (visible) {
      loadLLMConfigOptions()
    }
  },
  { immediate: true }
)

onBeforeUnmount(() => {
  expandedTaskSequence++
  taskRequestSeq.value++
  fileRequestSeq.value++
  stopProcessingRefresh()
})

function formatSourceType(rowOrType) {
  const sourceType =
    typeof rowOrType === 'string' ? rowOrType : rowOrType?.source_type
  if (
    typeof rowOrType !== 'string' &&
    rowOrType?.plugin_key === 'file_upload'
  ) {
    return t('lensAdmin.datasourceWizard.fileUploadTitle')
  }
  if (rowOrType?.plugin_key === 'github') return 'GitHub'
  if (rowOrType?.plugin_key === 'gitlab') return 'GitLab'
  if (sourceType === 'git') {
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

async function loadLLMConfigOptions() {
  if (llmConfigLoaded.value) return
  llmConfigLoaded.value = true
  try {
    const rows = await llmAdminApi
      .getLLMConfigAll({ scope: 'global' })
      .catch(() => [])
    llmConfigOptions.value = normalizeList(rows)
  } catch {
    llmConfigOptions.value = []
  }
}

function authSchemeLabel(authScheme) {
  if (authScheme === 'token') {
    return t('lensAdmin.datasourceWizard.authToken')
  }
  return t('lensAdmin.datasourceWizard.authNone')
}

function feishuScopeLabel() {
  return t('lensAdmin.datasourceWizard.feishuScopeDriveFolder')
}

function detailItem(label, value, mono = false, options = {}) {
  const normalized = Array.isArray(value) ? value.join(', ') : value
  return {
    label,
    value: normalized || emptyValue,
    mono,
    ...options
  }
}

function settingItem(label, value, enabled = null, options = {}) {
  return detailItem(label, value, false, { enabled, ...options })
}

function booleanLabel(value) {
  return value ? t('common.status.enabled') : t('common.status.disabled')
}

function modelLabel(modelRef) {
  if (!modelRef) return emptyValue
  const found = llmConfigOptions.value.find(
    (config) => String(config.uuid || config.id) === String(modelRef)
  )
  if (found) return formatLLMConfigLabel(found)
  return t('lensAdmin.datasourceDetail.unknownModel', {
    id: compactUuid(modelRef)
  })
}

const isManagedWorkspaceDatasource = computed(
  () => props.datasource?.source_type === 'managed_workspace'
)

const detailSubtitle = computed(() => {
  const row = props.datasource
  if (!row) return ''
  const resource = dataSourceRepositoryUrl(row)
  return [
    formatSourceType(row),
    resource && resource !== emptyValue ? resource : ''
  ]
    .filter(Boolean)
    .join(' · ')
})

const datasourceConfigurationDetails = computed(() => {
  const row = props.datasource
  if (!row) return []
  const items = [detailItem(t('lensAdmin.fields.type'), formatSourceType(row))]
  const resource = dataSourceRepositoryUrl(row)
  if (resource && resource !== emptyValue)
    items.push(detailItem(t('lensAdmin.fields.repoUrl'), resource, true))
  if (
    row.source_type === 'git' ||
    ['github', 'gitlab'].includes(row.plugin_key)
  )
    items.push(detailItem(t('lensAdmin.fields.branch'), dataSourceBranch(row)))
  items.push(
    detailItem(t('lensAdmin.fields.syncPolicy'), dataSourcePolicyLabel(row, t))
  )
  items.push(
    detailItem(t('lensAdmin.fields.targetPath'), row.target_path, true)
  )
  return items
})

const datasourceOverviewDetails = computed(() => {
  const row = props.datasource
  if (!row) return []
  const items = [
    detailItem(t('lensAdmin.fields.name'), row.name),
    detailItem(t('lensAdmin.fields.type'), formatSourceType(row))
  ]
  if (isUploadDatasource.value || isManagedWorkspaceDatasource.value) {
    items.push(
      detailItem(
        t('lensAdmin.datasourceDetail.nodeInfo'),
        datasourceLensNodeName(row)
      )
    )
  } else {
    items.push(
      detailItem(
        t('lensAdmin.datasourceDetail.connection'),
        row.connection_name ||
          (row.connection
            ? compactUuid(
                typeof row.connection === 'object'
                  ? row.connection.uuid
                  : row.connection
              )
            : t('lensAdmin.datasourceDetail.legacyConnection'))
      )
    )
  }
  items.push(detailItem('UUID', row.uuid, true))
  return items
})

const datasourceStorageUsage = computed(() => {
  const usage = props.datasource?.storage_usage
  if (!usage || usage.status !== 'complete') return null
  const { raw_bytes: raw, derived_bytes: derived, total_bytes: total } = usage
  const isBreakdown =
    Number.isFinite(raw) &&
    Number.isFinite(derived) &&
    Number.isFinite(total) &&
    raw >= 0 &&
    derived >= 0 &&
    raw + derived === total
  return {
    total: formatBytes(total),
    rawShare: isBreakdown && total > 0 ? (raw / total) * 100 : null,
    empty: isBreakdown && total === 0,
    breakdown: [
      {
        kind: 'raw',
        label: t('lensAdmin.datasourceDetail.storage.raw'),
        value: formatBytes(raw)
      },
      {
        kind: 'derived',
        label: t('lensAdmin.datasourceDetail.storage.derived'),
        value: formatBytes(derived)
      }
    ]
  }
})

function datasourceLensNodeName(row) {
  if (row.lensnode_name) return row.lensnode_name
  const uuid =
    (typeof row.lensnode === 'object' ? row.lensnode?.uuid : row.lensnode) ||
    row.lensnode_uuid
  const found = props.lensnodes.find((node) => node.uuid === uuid)
  return found?.name || uuid || emptyValue
}

const datasourceResourceDetails = computed(() => {
  const row = props.datasource
  if (!row) return []
  const config = row.config || {}
  if (isManagedWorkspaceDatasource.value) {
    return [
      detailItem(
        t('lensAdmin.datasourceDetail.managedDirectory'),
        row.target_path,
        true,
        { wide: true }
      )
    ]
  }
  if (row.source_type === 'git') {
    const repositoryUrl = dataSourceRepositoryUrl(row, row.connection_endpoint)
    const items = [
      detailItem(t('lensAdmin.fields.repoUrl'), repositoryUrl, true, {
        href: isHttpUrl(repositoryUrl) ? repositoryUrl : '',
        wide: true
      }),
      detailItem(
        t('lensAdmin.fields.authScheme'),
        row.connection
          ? t('lensAdmin.datasourceDetail.connectionManaged')
          : authSchemeLabel(config.auth_scheme)
      )
    ]
    if (!isOrganizationDataSource(row)) {
      items.splice(
        1,
        0,
        detailItem(t('lensAdmin.fields.branch'), dataSourceBranch(row), true)
      )
    }
    return items
  }
  const resourceUrls = Array.isArray(row.datasource_config?.resource_urls)
    ? row.datasource_config.resource_urls
    : [config.folder_url, config.document_url].filter(Boolean)
  return [
    ...resourceUrls.map((url, index) =>
      detailItem(
        resourceUrls.length > 1
          ? `${t('lensAdmin.fields.url')} ${index + 1}`
          : t('lensAdmin.fields.url'),
        url,
        true,
        { href: isHttpUrl(url) ? url : '', wide: true }
      )
    ),
    detailItem(t('lensAdmin.fields.syncScope'), feishuScopeLabel())
  ].filter((item) => item.value !== emptyValue)
})

const organizationRepositories = computed(() =>
  dataSourceRepositories(props.datasource)
)
const datasourceSyncDetails = computed(() => {
  const row = props.datasource
  if (!row) return []
  return [
    detailItem(t('lensAdmin.fields.syncPolicy'), dataSourcePolicyLabel(row, t)),
    detailItem(
      t('lensAdmin.datasourceDetail.lastSyncedAt'),
      formatDateTime(row.last_synced_at)
    ),
    detailItem(
      t('lensAdmin.table.nextSync'),
      formatDateTime(row.sync_state?.next_run_at)
    ),
    detailItem(
      t('lensAdmin.datasourceDetail.lastStatus'),
      syncStatusLabel(row.sync_state?.last_status)
    ),
    detailItem(
      t('lensAdmin.datasourceDetail.createdAt'),
      formatDateTime(row.created_at)
    ),
    detailItem(
      t('lensAdmin.datasourceDetail.updatedAt'),
      formatDateTime(row.updated_at)
    )
  ]
})

const datasourceSyncError = computed(() => {
  const error = props.datasource?.last_error
  return error
    ? lensNodeErrorMessage(error, t) ||
        runFailureMessage(error, t, t('lensNodeErrors.datasourceSyncFailed'))
    : ''
})

function syncStatusLabel(status) {
  if (!status) return emptyValue
  const normalized = String(status).toLowerCase()
  const statusKeys = {
    running: 'processing',
    success: 'success',
    failed: 'failed',
    processing: 'processing',
    pending: 'pending',
    cancelled: 'cancelled'
  }
  const key = Object.hasOwn(statusKeys, normalized)
    ? statusKeys[normalized]
    : 'unknown'
  return t(`common.status.${key}`)
}

const datasourceRetrievalGroups = computed(() => {
  const conversion = props.datasource?.sync_policy?.conversion || {}
  return [
    {
      key: 'document',
      title: t('lensAdmin.datasourceDetail.processing.document'),
      items: [
        settingItem(
          t('lensAdmin.datasourceWizard.convertDocuments'),
          booleanLabel(conversion.document),
          Boolean(conversion.document),
          { wide: true }
        ),
        settingItem(
          t('lensAdmin.fields.documentModel'),
          modelLabel(conversion.document_model_ref),
          null,
          { wide: true }
        ),
        settingItem(
          t('lensAdmin.fields.maxFileSizeMb'),
          conversion.max_file_size_mb || 100
        ),
        settingItem(t('lensAdmin.fields.maxPages'), conversion.max_pages || 500)
      ]
    },
    {
      key: 'image',
      title: t('lensAdmin.datasourceDetail.processing.image'),
      items: [
        settingItem(
          t('lensAdmin.datasourceWizard.convertImages'),
          booleanLabel(conversion.image),
          Boolean(conversion.image)
        ),
        settingItem(
          t('lensAdmin.datasourceWizard.convertEmbeddedImages'),
          booleanLabel(conversion.embedded_image),
          Boolean(conversion.embedded_image)
        ),
        settingItem(
          t('lensAdmin.fields.visionModel'),
          modelLabel(conversion.vision_model_ref),
          null,
          { wide: true }
        ),
        settingItem(
          t('lensAdmin.fields.maxImages'),
          conversion.max_images || 100
        )
      ]
    },
    {
      key: 'pdf',
      title: t('lensAdmin.datasourceDetail.processing.pdf'),
      wide: true,
      items: [
        settingItem(
          t('lensAdmin.datasourceWizard.pdfExtractImages'),
          booleanLabel(conversion.pdf_extract_images !== false),
          conversion.pdf_extract_images !== false
        ),
        settingItem(
          t('lensAdmin.datasourceWizard.pdfExtractImagesOnTextPages'),
          booleanLabel(conversion.pdf_extract_images_on_text_pages),
          Boolean(conversion.pdf_extract_images_on_text_pages)
        ),
        settingItem(
          t('lensAdmin.datasourceWizard.pdfRenderScannedPages'),
          booleanLabel(conversion.pdf_render_scanned_pages),
          Boolean(conversion.pdf_render_scanned_pages),
          { wide: true }
        ),
        settingItem(
          t('lensAdmin.fields.pdfMaxPages'),
          conversion.pdf_max_pages || 30
        ),
        settingItem(
          t('lensAdmin.fields.pdfMaxImagesPerPage'),
          conversion.pdf_max_images_per_page || 3
        ),
        settingItem(
          t('lensAdmin.fields.pdfRenderDpi'),
          conversion.pdf_render_dpi || 144
        ),
        settingItem(
          t('lensAdmin.fields.pdfMinTextChars'),
          conversion.pdf_min_text_chars || 30
        ),
        settingItem(
          t('lensAdmin.fields.pdfMinImageAreaRatio'),
          conversion.pdf_min_image_area_ratio || 0.08,
          null,
          { wide: true }
        )
      ]
    }
  ]
})

function isHttpUrl(value) {
  return /^https?:\/\//i.test(String(value || ''))
}
</script>

<style scoped>
.knowledge-detail-summary {
  gap: 16px;
}

.knowledge-detail-summary > .knowledge-detail-section > h3 {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  text-transform: uppercase;
}

.knowledge-storage-metrics {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  margin-top: 10px;
  color: var(--sl-text-muted);
}

.knowledge-storage-metrics > div {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0 4px;
}

.knowledge-storage-metrics dt,
.knowledge-storage-metrics dd {
  margin: 0;
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  line-height: 18.2px;
}

.knowledge-storage-metrics .knowledge-storage-total {
  margin-inline-end: auto;
  color: var(--sl-text-primary);
}

.knowledge-detail-storage {
  --knowledge-storage-raw: var(--sl-accent);
  --knowledge-storage-derived: var(--sl-text-subtle);
}

.knowledge-storage-keyed dt::before {
  content: '';
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-inline-end: 4px;
  border-radius: 50%;
  background: var(--knowledge-storage-raw);
  vertical-align: 1px;
}

[data-storage-part='derived'].knowledge-storage-keyed dt::before {
  background: var(--knowledge-storage-derived);
}

.knowledge-storage-bar {
  height: 6px;
  margin-top: 10px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--sl-bg-hover);
}

.knowledge-storage-split {
  display: block;
  height: 100%;
  background: linear-gradient(
    to right,
    var(--knowledge-storage-raw) var(--knowledge-storage-raw-share),
    var(--knowledge-storage-derived) var(--knowledge-storage-raw-share)
  );
}

.knowledge-storage-unknown {
  margin-top: 10px;
  color: var(--sl-text-muted);
  font-size: 12px;
}

.knowledge-detail-config {
  display: grid;
  gap: 24px;
  padding-block-end: 14px;
}

.knowledge-detail-config .font-mono {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
}

@media (max-width: 820px) {
  .knowledge-storage-metrics dt,
  .knowledge-storage-metrics dd {
    line-height: 16.8px;
  }
}

.knowledge-file-toolbar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 10rem 12rem;
  gap: 8px;
}

.knowledge-file-search {
  position: relative;
  isolation: isolate;
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  min-block-size: var(--sl-dropdown-height);
  padding-inline: 15px;
  color: var(--sl-text-primary);
  cursor: text;
}

.knowledge-file-search::before {
  position: absolute;
  z-index: -1;
  inset: 0;
  block-size: 30px;
  margin-block: auto;
  border: 1px solid var(--sl-border-strong);
  border-radius: 8px;
  background: var(--sl-bg-canvas);
  content: '';
}

.knowledge-file-search:focus-within::before {
  border-color: var(--sl-accent);
  background: var(--sl-bg-surface);
}

.knowledge-file-search svg {
  opacity: 0.6;
}

.knowledge-file-search input {
  align-self: stretch;
  width: 100%;
  min-width: 0;
  padding: 0;
  border: 0;
  background-color: transparent !important;
  font: 400 12.5px/1 var(--admin-font-family, system-ui, sans-serif);
  outline: none;
  box-shadow: none;
}

.knowledge-file-search input::placeholder {
  color: var(--sl-text-subtle);
  opacity: 1;
}

.knowledge-file-toolbar :deep([role='combobox'] > span) {
  line-height: 1.2;
  white-space: normal;
  overflow-wrap: anywhere;
}

@media (max-width: 639px) {
  .knowledge-file-toolbar {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .knowledge-file-search-form {
    grid-column: 1 / -1;
  }
}
</style>
