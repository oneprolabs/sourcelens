<template>
  <AdminLayout>
    <div class="evaluation-detail-page">
      <header class="evaluation-detail-heading">
        <div class="evaluation-detail-identity">
          <router-link
            to="/management/lens/evaluation"
            class="evaluation-detail-back"
            :aria-label="t('evaluation.datasets.backToList')"
          >
            <ArrowLeft :size="16" aria-hidden="true" />
          </router-link>
          <div class="evaluation-detail-copy min-w-0">
            <div class="evaluation-detail-title">
              <h1 ref="detailHeading" tabindex="-1">
                {{ dataset?.name || t('evaluation.datasets.detailTitle') }}
              </h1>
              <span v-if="dataset" class="evaluation-detail-version"
                >v{{ dataset.version }}</span
              >
              <span
                v-if="dataset"
                class="eval-status"
                :class="`evaluation-detail-status-${publicEvaluationDatasetStatus(dataset.status)}`"
              >
                {{ evaluationDatasetStatusLabel(dataset.status, t) }}
              </span>
            </div>
            <p
              v-if="dataset"
              class="evaluation-detail-subtitle"
              :title="dataset.assistant_name"
            >
              {{ dataset.assistant_name }} ·
              {{
                t(
                  'evaluation.datasets.caseCount',
                  { count: n(caseTotal) },
                  caseTotal
                )
              }}
            </p>
          </div>
        </div>
        <div
          class="evaluation-detail-actions"
          :class="{ 'evaluation-detail-case-actions': canWriteEvaluations }"
        >
          <BaseButton
            variant="outline"
            size="sm"
            class="evaluation-detail-secondary"
            :loading="loading"
            @click="reload"
          >
            {{ t('common.refresh') }}
          </BaseButton>
          <BaseButton
            variant="outline"
            size="sm"
            class="evaluation-detail-secondary"
            @click="openRevisions"
          >
            {{ t('evaluation.revisions.title') }}
          </BaseButton>
          <div
            v-if="canWriteEvaluations"
            class="evaluation-detail-case-buttons"
          >
            <BaseButton variant="outline" size="sm" @click="openImport">
              <Upload :size="14" aria-hidden="true" />
              {{ t('evaluation.cases.import') }}
            </BaseButton>
            <BaseButton variant="outline" size="sm" @click="openCaseForm()">
              <Plus :size="14" aria-hidden="true" />
              {{ t('evaluation.cases.add') }}
            </BaseButton>
          </div>
          <div class="evaluation-detail-run-buttons">
            <BaseButton
              v-if="canWriteEvaluations"
              class="evaluation-detail-launch"
              size="sm"
              :loading="launching"
              :disabled="!caseTotal"
              @click="launchRun"
            >
              <Play :size="14" aria-hidden="true" />
              {{ t('evaluation.runs.launch') }}
            </BaseButton>
            <RowActionMenu
              class="evaluation-detail-more"
              :actions="headerActions"
              @select="handleHeaderAction"
            />
          </div>
        </div>
      </header>

      <div
        v-if="activeBatch"
        ref="activeBatchBanner"
        class="evaluation-dataset-active-batch"
      >
        <Activity :size="16" aria-hidden="true" />
        <p role="status">
          <strong>
            {{
              t('evaluation.runs.batchLabel', {
                id: shortUuid(activeBatch.uuid)
              })
            }}
            · {{ evaluationRunStatusLabel(activeBatch.status, t) }}
          </strong>
          {{
            t('evaluation.runs.activeProgress', {
              completed: n(activeBatch.completed_cases),
              total: n(activeBatch.total_cases),
              seconds: n(batchPollSeconds)
            })
          }}
        </p>
        <BaseButton
          v-if="canWriteEvaluations"
          variant="outline"
          size="sm"
          :loading="cancellingBatch"
          :aria-label="t('evaluation.report.cancel')"
          @click="cancelActiveBatch"
        >
          <span class="evaluation-batch-cancel-full">{{
            t('evaluation.report.cancel')
          }}</span>
          <span class="evaluation-batch-cancel-compact">{{
            t('evaluation.report.cancelCompact')
          }}</span>
        </BaseButton>
      </div>

      <div
        class="evaluation-detail-tabs"
        role="tablist"
        :aria-label="t('evaluation.datasets.detailTitle')"
      >
        <button
          v-for="tab in tabs"
          :key="tab.key"
          type="button"
          role="tab"
          :id="`evaluation-tab-${tab.key}`"
          aria-controls="evaluation-detail-panel"
          :aria-selected="activeTab === tab.key"
          :tabindex="activeTab === tab.key ? 0 : -1"
          class="qa-tab"
          :class="activeTab === tab.key ? 'qa-tab-active' : ''"
          @click="setTab(tab.key)"
          @keydown="handleTabKeydown($event, tab.key)"
        >
          {{ tab.label }}
          <span
            v-if="tab.key === 'cases' || dataset?.run_count != null"
            class="evaluation-detail-count"
            >{{
              n(tab.key === 'cases' ? caseTotal : (dataset.run_count ?? 0))
            }}</span
          >
        </button>
      </div>

      <section
        id="evaluation-detail-panel"
        class="admin-data-panel overflow-hidden"
        role="tabpanel"
        :aria-labelledby="`evaluation-tab-${activeTab}`"
      >
        <div class="evaluation-detail-content">
          <div
            v-if="activeTab === 'cases' && !emptyCases"
            class="evaluation-case-toolbar"
          >
            <label class="evaluation-case-search">
              <Search :size="14" aria-hidden="true" />
              <input
                ref="caseSearchInput"
                v-model="caseSearch"
                type="search"
                :aria-label="t('evaluation.cases.search')"
                :placeholder="t('evaluation.cases.search')"
                @input="queueCaseSearch"
              />
            </label>
          </div>
          <div
            v-if="
              canWriteEvaluations &&
              activeTab === 'cases' &&
              selectedRows.length
            "
            class="admin-bulk-toolbar evaluation-case-bulk"
          >
            <div class="evaluation-case-bulk-count">
              <BaseButton
                variant="ghost"
                class="evaluation-case-clear"
                :aria-label="t('evaluation.cases.clearSelection')"
                @click="clearCaseSelection"
              >
                <X :size="14" aria-hidden="true" />
              </BaseButton>
              <span role="status">
                {{
                  t('evaluation.cases.selectedCount', {
                    count: selectedRows.length
                  })
                }}
              </span>
            </div>
            <span class="evaluation-case-bulk-divider" aria-hidden="true" />
            <BaseButton
              variant="danger-outline"
              :disabled="loading"
              @click="openBulkDelete"
            >
              <Trash2 :size="13" aria-hidden="true" />
              {{ t('common.delete') }}
            </BaseButton>
          </div>
          <BaseLoading v-if="loading && !rows.length" />

          <div
            v-else-if="rowLoadError"
            ref="rowErrorPanel"
            class="evaluation-detail-error"
            role="alert"
          >
            <span>{{ t('evaluation.datasets.detailLoadFailed') }}</span>
            <BaseButton variant="outline" size="sm" @click="retryRows">
              {{ t('lensRuns.retry') }}
            </BaseButton>
          </div>
          <div v-else-if="!rows.length" class="evaluation-detail-empty">
            <div class="evaluation-detail-empty-icon" aria-hidden="true">
              <Activity v-if="activeTab === 'runs'" :size="22" />
              <FlaskConical v-else-if="emptyCases" :size="22" />
              <Search v-else :size="22" />
            </div>
            <template v-if="emptyCases">
              <h2>{{ t('evaluation.cases.empty') }}</h2>
              <p v-if="canWriteEvaluations">
                {{ t('evaluation.cases.emptyHint') }}
              </p>
              <div
                v-if="canWriteEvaluations"
                class="evaluation-detail-empty-actions"
              >
                <BaseButton size="sm" @click="openImport">
                  <Upload :size="14" aria-hidden="true" />
                  {{ t('evaluation.cases.importFormats') }}
                </BaseButton>
                <BaseButton variant="outline" size="sm" @click="openCaseForm()">
                  <Plus :size="14" aria-hidden="true" />
                  {{ t('evaluation.cases.add') }}
                </BaseButton>
              </div>
            </template>
            <template v-else-if="activeTab === 'cases'">
              <h2>{{ t('evaluation.cases.noResults') }}</h2>
              <div
                v-if="caseSearch.trim()"
                class="evaluation-detail-empty-actions"
              >
                <BaseButton
                  variant="outline"
                  size="sm"
                  @click="clearCaseSearch"
                >
                  {{ t('evaluation.cases.clearSearch') }}
                </BaseButton>
              </div>
            </template>
            <template v-else>
              <h2>{{ t('evaluation.runs.empty') }}</h2>
              <p>{{ t('evaluation.runs.emptyHint') }}</p>
            </template>
          </div>

          <div
            v-else-if="activeTab === 'cases'"
            ref="caseTableContainer"
            class="evaluation-case-scroll overflow-x-auto"
          >
            <table
              class="evaluation-case-table w-full table-fixed divide-y divide-line"
            >
              <colgroup>
                <col
                  v-if="canWriteEvaluations"
                  class="evaluation-case-select-column"
                />
                <col />
                <col class="evaluation-case-tags-column" />
                <col class="evaluation-case-sources-column" />
                <col
                  v-if="canWriteEvaluations"
                  class="evaluation-case-menu-column"
                />
              </colgroup>
              <thead class="bg-surface">
                <tr>
                  <th
                    v-if="canWriteEvaluations"
                    class="evaluation-case-select-cell"
                  >
                    <label class="evaluation-case-checkbox">
                      <BaseCheckbox
                        class="evaluation-case-select-all"
                        :model-value="allSelected"
                        :indeterminate="someSelected"
                        :disabled="loading"
                        :aria-label="t('evaluation.cases.selectPage')"
                        @update:model-value="setAllSelected"
                      />
                    </label>
                  </th>
                  <th class="table-head">{{ t('evaluation.cases.input') }}</th>
                  <th class="table-head">{{ t('evaluation.cases.tags') }}</th>
                  <th class="table-head">
                    {{ t('evaluation.cases.expectedSources') }}
                  </th>
                  <th v-if="canWriteEvaluations" class="table-head">
                    <span class="sr-only">{{ t('common.actions') }}</span>
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-line bg-surface">
                <tr
                  v-for="row in rows"
                  :key="row.uuid"
                  class="hover:bg-surface-hover"
                  :class="{
                    'evaluation-case-expanded': expandedCase === row.uuid,
                    'evaluation-case-selected':
                      canWriteEvaluations && selectedIds.has(row.uuid)
                  }"
                >
                  <td
                    v-if="canWriteEvaluations"
                    class="evaluation-case-select-cell"
                  >
                    <label class="evaluation-case-checkbox">
                      <BaseCheckbox
                        :model-value="selectedIds.has(row.uuid)"
                        :disabled="loading"
                        :aria-label="
                          t('evaluation.cases.selectCase', { input: row.input })
                        "
                        @update:model-value="setRowSelected(row, $event)"
                      />
                    </label>
                  </td>
                  <td class="table-cell evaluation-case-input">
                    <p
                      :id="`case-question-${row.uuid}`"
                      class="evaluation-case-question-mobile line-clamp-2 text-ink-900"
                      :title="row.input"
                    >
                      {{ row.input }}
                    </p>
                    <button
                      type="button"
                      class="evaluation-case-question-desktop"
                      :aria-expanded="expandedCase === row.uuid"
                      :title="expandedCase === row.uuid ? undefined : row.input"
                      @click="toggleCase(row.uuid)"
                    >
                      {{ row.input }}
                    </button>
                    <p
                      v-if="row.expected_answer"
                      class="evaluation-case-answer mt-1 line-clamp-1 text-xs text-ink-500"
                    >
                      {{ t('evaluation.cases.expectedAnswer') }}:
                      {{ row.expected_answer }}
                    </p>
                  </td>
                  <td class="evaluation-case-disclosure">
                    <button
                      type="button"
                      class="evaluation-case-toggle"
                      :id="`case-toggle-${row.uuid}`"
                      :aria-expanded="expandedCase === row.uuid"
                      :aria-labelledby="`case-toggle-${row.uuid} case-question-${row.uuid}`"
                      @click="toggleCase(row.uuid)"
                    >
                      {{
                        t(
                          expandedCase === row.uuid
                            ? 'common.collapse'
                            : 'common.viewDetails'
                        )
                      }}
                      <ChevronDown :size="14" aria-hidden="true" />
                    </button>
                  </td>
                  <td
                    class="table-cell text-xs"
                    :data-label="t('evaluation.cases.tags')"
                  >
                    <div v-if="row.tags?.length" class="evaluation-case-tags">
                      <span v-for="(tag, index) in row.tags" :key="index">{{
                        tag
                      }}</span>
                    </div>
                    <span v-else class="text-ink-400">—</span>
                  </td>
                  <td
                    class="table-cell break-all text-xs"
                    :data-label="t('evaluation.cases.expectedSources')"
                  >
                    <template v-if="row.expected_sources?.length">
                      <span class="evaluation-case-source-count">{{
                        t(
                          'evaluation.cases.sourceCount',
                          { count: n(row.expected_sources.length) },
                          row.expected_sources.length
                        )
                      }}</span>
                      <span class="evaluation-case-source-paths">{{
                        row.expected_sources.join(', ')
                      }}</span>
                    </template>
                    <span v-else class="text-ink-400">—</span>
                  </td>
                  <td
                    v-if="canWriteEvaluations"
                    class="table-cell evaluation-case-action"
                  >
                    <RowActionMenu
                      :actions="caseActions()"
                      :label="`${t('common.moreActions')}: ${row.input}`"
                      @select="handleCaseAction($event, row)"
                    />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-else class="evaluation-run-list bg-surface">
            <router-link
              v-for="row in rows"
              :key="row.uuid"
              :to="`/management/lens/evaluation/runs/${row.uuid}`"
              class="evaluation-run-row"
              :data-status="publicEvaluationRunStatus(row.status)"
            >
              <div class="evaluation-run-name">
                <span class="font-medium text-ink-900">
                  {{
                    t('evaluation.runs.batchLabel', { id: shortUuid(row.uuid) })
                  }}
                </span>
                <div class="evaluation-run-meta">
                  <time
                    :datetime="row.created_at"
                    :title="formatDate(row.created_at)"
                  >
                    {{ formatRelativeTime(row.created_at, locale) }}
                  </time>
                  <span>
                    {{
                      row.legacy_overall
                        ? t('evaluation.report.legacyScore')
                        : t('evaluation.runs.score')
                    }}:
                    {{ formatScore(row.aggregate_score) }}
                  </span>
                </div>
              </div>
              <div class="evaluation-run-field">
                <span class="evaluation-run-label">{{
                  t('evaluation.runs.progress')
                }}</span>
                <div class="evaluation-run-progress">
                  <div class="evaluation-run-track" aria-hidden="true">
                    <span :style="{ width: `${row.progress}%` }" />
                  </div>
                  <span class="evaluation-run-number">{{ row.progress }}%</span>
                </div>
              </div>
              <div class="evaluation-run-field">
                <span class="evaluation-run-label">{{
                  t('evaluation.runs.verdicts')
                }}</span>
                <span class="evaluation-run-verdicts evaluation-run-number">
                  <span class="text-success-700">{{ row.passed_cases }}</span>
                  /
                  <span class="text-danger-600">{{ row.failed_cases }}</span> /
                  {{ row.total_cases }}
                </span>
              </div>
              <div class="evaluation-run-field">
                <span class="evaluation-run-label">{{
                  t('evaluation.datasets.status')
                }}</span>
                <span class="evaluation-run-status">
                  <span class="evaluation-run-status-dot" aria-hidden="true" />
                  {{ evaluationRunStatusLabel(row.status, t) }}
                </span>
              </div>
            </router-link>
          </div>

          <PaginationBar
            v-if="activeTab === 'cases' || total > pageSizeOptions[0]"
            prototype
            numbered
            :current-page="page"
            :page-size="pageSize"
            :page-size-options="pageSizeOptions"
            :total="total"
            @update:current-page="goToPage"
            @update:page-size="changePageSize"
          />
        </div>
      </section>
    </div>

    <BaseModal
      :show="revisionsOpen"
      :title="t('evaluation.revisions.title')"
      max-width="xl"
      @close="revisionsOpen = false"
    >
      <BaseLoading v-if="revisionsLoading" />
      <div v-else class="space-y-3">
        <p v-if="!revisions.length" class="text-sm text-ink-500">
          {{ t('evaluation.revisions.empty') }}
        </p>
        <div
          v-for="item in revisions"
          :key="item.revision"
          class="flex items-center justify-between gap-4 border-b border-line py-2"
        >
          <span class="text-sm"
            >#{{ item.revision }} · {{ formatDate(item.created_at) }} ·
            {{ item.case_count }} {{ t('evaluation.cases.tab') }}</span
          >
          <BaseButton
            size="sm"
            variant="outline"
            @click="loadRevision(item.revision)"
            >{{ t('common.viewDetails') }}</BaseButton
          >
        </div>
        <div v-if="selectedRevision" class="space-y-2">
          <h3 class="font-semibold">
            {{ t('evaluation.revisions.snapshot') }} #{{
              selectedRevision.revision
            }}
          </h3>
          <div
            v-for="item in selectedRevision.cases"
            :key="item.uuid"
            class="rounded-lg bg-surface-sunken p-3 text-sm"
          >
            <div class="font-medium whitespace-pre-wrap">{{ item.input }}</div>
            <div class="mt-1 whitespace-pre-wrap text-ink-600">
              {{ item.expected_answer || item.config?.baseline?.answer || '—' }}
            </div>
            <details
              v-if="item.config?.baseline?.metadata"
              class="mt-2 text-xs text-ink-600"
            >
              <summary>{{ t('evaluation.revisions.metadata') }}</summary>
              <pre class="mt-2 max-h-48 overflow-auto whitespace-pre-wrap">{{
                JSON.stringify(
                  evaluationReportEvidence(
                    item.config.baseline.metadata,
                    t,
                    te
                  ),
                  null,
                  2
                )
              }}</pre>
            </details>
          </div>
        </div>
      </div>
    </BaseModal>

    <BaseModal
      :show="canWriteEvaluations && caseFormOpen"
      :title="
        editingCase ? t('evaluation.cases.edit') : t('evaluation.cases.add')
      "
      max-width="xl"
      :close-on-backdrop="!saving"
      @close="closeCaseForm"
    >
      <div class="flex flex-col gap-4">
        <label class="block text-sm font-medium text-theme">
          {{ t('evaluation.cases.input') }} *
          <textarea
            v-model="caseForm.input"
            rows="3"
            class="mt-1 block w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-theme shadow-sm focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
            :placeholder="t('evaluation.cases.inputPlaceholder')"
          />
        </label>
        <label class="block text-sm font-medium text-theme">
          {{ t('evaluation.cases.expectedAnswer') }}
          <textarea
            v-model="caseForm.expected_answer"
            rows="2"
            class="mt-1 block w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-theme shadow-sm focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
          />
        </label>
        <div class="grid gap-4 md:grid-cols-2">
          <BaseInput
            v-model="caseForm.expected_sources"
            :label="t('evaluation.cases.expectedSources')"
            :help="t('evaluation.cases.listHint')"
          />
          <BaseInput
            v-model="caseForm.expected_facts"
            :label="t('evaluation.cases.expectedFacts')"
            :help="t('evaluation.cases.listHint')"
          />
          <BaseInput
            v-model="caseForm.tags"
            :label="t('evaluation.cases.tags')"
          />
          <BaseInput
            v-model="caseForm.config"
            :label="t('evaluation.cases.config')"
            :help="t('evaluation.cases.configHint')"
          />
        </div>
        <p v-if="formError" class="text-sm text-danger-600" role="alert">
          {{ formError }}
        </p>
      </div>
      <template #footer>
        <AdminFormActions>
          <template #primary>
            <BaseButton size="sm" :loading="saving" @click="submitCaseForm">
              {{ t('common.save') }}
            </BaseButton>
          </template>
          <template #cancel>
            <BaseButton
              variant="outline"
              size="sm"
              :disabled="saving"
              @click="closeCaseForm"
            >
              {{ t('common.cancel') }}
            </BaseButton>
          </template>
        </AdminFormActions>
      </template>
    </BaseModal>

    <BaseDrawer
      :show="canWriteEvaluations && importOpen"
      :title="t('evaluation.cases.importTitle')"
      width="3xl"
      panel-class="evaluation-import-drawer"
      :close-on-backdrop="!importing"
      @close="closeImport"
    >
      <template #title>
        <Upload :size="16" aria-hidden="true" />
        {{ t('evaluation.cases.importTitle') }}
      </template>
      <div class="evaluation-import-form">
        <label class="evaluation-import-upload">
          <Upload :size="24" aria-hidden="true" />
          <span>{{
            importFile?.name || t('evaluation.cases.importChooseFile')
          }}</span>
          <input
            type="file"
            accept=".jsonl,.csv,text/plain"
            :aria-label="t('evaluation.cases.importChooseFile')"
            @change="onImportFile"
          />
        </label>
        <BaseSelect
          v-model="importFormat"
          :aria-label="t('evaluation.cases.importFormat')"
        >
          <option value="jsonl">JSONL</option>
          <option value="csv">CSV</option>
        </BaseSelect>
        <textarea
          v-model="importText"
          rows="5"
          class="evaluation-import-text"
          :aria-label="t('evaluation.cases.importText')"
          :aria-describedby="
            importErrors.length
              ? 'evaluation-import-error'
              : 'evaluation-import-hint'
          "
          :placeholder="
            t('evaluation.cases.importPlaceholder', { example: importExample })
          "
        />
        <p
          v-if="!importErrors.length"
          id="evaluation-import-hint"
          class="text-xs text-ink-600"
        >
          {{ t('evaluation.cases.importHint') }}
        </p>
        <div
          v-else
          id="evaluation-import-error"
          ref="importErrorNotice"
          class="evaluation-import-error"
          role="alert"
          tabindex="-1"
        >
          <TriangleAlert :size="16" aria-hidden="true" />
          <div>
            <p v-if="importHasRowErrors" class="font-semibold">
              {{ t('evaluation.cases.importFailed') }}
            </p>
            <ul :class="{ 'mt-1.5 list-disc pl-[18px]': importHasRowErrors }">
              <li
                v-for="(item, index) in importErrors.slice(0, 20)"
                :key="index"
              >
                <span v-if="item.line > 0" class="font-mono">
                  {{ t('evaluation.cases.importLine', { line: item.line }) }}:
                </span>
                {{ item.error }}
              </li>
            </ul>
          </div>
        </div>
      </div>
      <template #footer>
        <AdminFormActions>
          <template #primary>
            <BaseButton size="sm" :loading="importing" @click="submitImport">
              {{ t('evaluation.cases.import') }}
            </BaseButton>
          </template>
          <template #cancel>
            <BaseButton
              variant="outline"
              size="sm"
              :disabled="importing"
              @click="closeImport"
            >
              {{ t('common.cancel') }}
            </BaseButton>
          </template>
        </AdminFormActions>
      </template>
    </BaseDrawer>

    <ConfirmDeleteModal
      :show="canWriteEvaluations && Boolean(deleteCaseTarget)"
      :title="t('evaluation.cases.deleteTitle')"
      :name="deleteCaseTarget?.input"
      :message="t('evaluation.cases.deleteMessage')"
      :confirm-text="t('common.delete')"
      :loading="deletingCase"
      @confirm="confirmDeleteCase"
      @cancel="deleteCaseTarget = null"
    />
    <BaseModal
      :show="canWriteEvaluations && Boolean(bulkTargets.length)"
      :title="
        t('evaluation.cases.bulkDeleteTitle', { count: bulkTargets.length })
      "
      :icon="Trash2"
      icon-type="error"
      description-id="evaluation-case-bulk-delete-description"
      confirmation
      :close-on-backdrop="!deletingBulk"
      @close="closeBulkDelete"
    >
      <p
        id="evaluation-case-bulk-delete-description"
        class="confirmation-description"
      >
        {{ t('evaluation.cases.bulkDeleteMessage') }}
      </p>
      <p
        v-if="bulkDeleteError"
        ref="bulkDeleteErrorNotice"
        role="alert"
        tabindex="-1"
        class="mt-2 text-sm text-danger-700"
      >
        {{ t(bulkDeleteError) }}
      </p>
      <template #footer>
        <BaseButton
          variant="outline"
          :disabled="deletingBulk"
          @click="closeBulkDelete"
        >
          {{ t(bulkSelectionStale ? 'common.close' : 'common.cancel') }}
        </BaseButton>
        <BaseButton
          variant="danger"
          :loading="deletingBulk"
          :disabled="bulkSelectionStale"
          @click="confirmBulkDelete"
        >
          {{ t('common.delete') }}
        </BaseButton>
      </template>
    </BaseModal>
  </AdminLayout>
</template>

<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch
} from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  evaluationDatasetStatusLabel,
  evaluationImportErrorMessage,
  evaluationReportEvidence,
  evaluationRequestFailureMessage,
  evaluationRunStatusLabel,
  publicEvaluationDatasetStatus,
  publicEvaluationRunStatus
} from './evaluationFailureMessages.js'
import {
  Activity,
  ArrowLeft,
  ChevronDown,
  FlaskConical,
  History,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  TriangleAlert,
  Upload,
  X
} from '@lucide/vue'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import AdminFormActions from '@/components/ui/AdminFormActions.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseCheckbox from '@/components/ui/BaseCheckbox.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseInput from '@/components/ui/BaseInput.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import ConfirmDeleteModal from '@/components/ui/ConfirmDeleteModal.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import {
  bulkDeleteEvaluationCases,
  cancelEvaluationRun,
  createEvaluationCase,
  deleteEvaluationCase,
  getEvaluationDataset,
  getEvaluationRevisions,
  importEvaluationCases,
  listDatasetRuns,
  listEvaluationCases,
  startEvaluationRun,
  updateEvaluationCase
} from '@/api/evaluation'
import { useTableSelection } from '@/composables/useTableSelection'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import { formatDate } from '@/utils/formatting'
import { formatRelativeTime } from '@/utils/timezone'

const route = useRoute()
const router = useRouter()
const { t, te, n, locale } = useI18n()
const { showSuccess, showError, showWarning } = useToast()
const userStore = useUserStore()
const canWriteEvaluations = computed(
  () => userStore.delegation?.mode !== 'readonly'
)

const datasetUuid = computed(() => route.params.uuid)
const dataset = ref(null)
const activeBatch = computed(() => dataset.value?.active_run)
const activeBatchBanner = ref(null)
const cancellingBatch = ref(false)
const batchPollSeconds = 5
let datasetRequest = 0
let batchPollTimer
const detailHeading = ref(null)
const rowErrorPanel = ref(null)
const rowLoadError = ref(false)
const revisionsOpen = ref(false)
const revisionsLoading = ref(false)
const revisions = ref([])
const selectedRevision = ref(null)

async function openRevisions() {
  revisionsOpen.value = true
  revisionsLoading.value = true
  selectedRevision.value = null
  try {
    revisions.value = await getEvaluationRevisions(datasetUuid.value)
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    revisionsLoading.value = false
  }
}

async function loadRevision(revision) {
  try {
    selectedRevision.value = await getEvaluationRevisions(
      datasetUuid.value,
      revision
    )
  } catch (error) {
    showError(errorMessage(error))
  }
}
const activeTab = ref('cases')
const rows = ref([])
const caseTableContainer = ref(null)
const {
  selectedIds,
  selectedRows,
  allSelected,
  someSelected,
  clearSelection,
  setRowSelected,
  setAllSelected
} = useTableSelection(rows, (row) => row.uuid)
const expandedCase = ref(null)

function toggleCase(uuid) {
  expandedCase.value = expandedCase.value === uuid ? null : uuid
}

const caseSearch = ref('')
const caseSearchInput = ref(null)
const total = ref(0)
const page = ref(1)
const pageSizeOptions = [10, 20, 50, 100]
const pageSize = ref(20)
const loading = ref(true)
const launching = ref(false)
const caseTotal = ref(0)
const emptyCases = computed(
  () =>
    activeTab.value === 'cases' &&
    !loading.value &&
    !rowLoadError.value &&
    !caseSearch.value.trim() &&
    rows.value.length === 0 &&
    total.value === 0
)
let rowRequest = 0
let searchTimer

const caseFormOpen = ref(false)
const editingCase = ref(null)
const saving = ref(false)
const formError = ref('')
const deleteCaseTarget = ref(null)
const deletingCase = ref(false)
const bulkTargets = ref([])
const bulkDeleteError = ref('')
const bulkDeleteErrorNotice = ref(null)
const bulkSelectionStale = computed(
  () => bulkDeleteError.value === 'evaluation.cases.bulkDeleteStale'
)
const deletingBulk = ref(false)

const importOpen = ref(false)
const importText = ref('')
const importExample = JSON.stringify({
  input: '...',
  expected_sources: ['report.md']
})
const importFormat = ref('jsonl')
const importFile = ref(null)
const importIssues = ref([])
const importErrors = computed(() =>
  importIssues.value.map((issue) => ({
    line: issue.line,
    error:
      issue.kind === 'empty'
        ? t('evaluation.cases.importEmpty')
        : issue.kind === 'request'
          ? errorMessage(issue.value)
          : evaluationImportErrorMessage(issue.value, t)
  }))
)
const importErrorNotice = ref(null)
const importHasRowErrors = computed(() =>
  importErrors.value.slice(0, 20).some((item) => item.line > 0)
)
const importing = ref(false)

const caseForm = reactive({
  input: '',
  expected_answer: '',
  expected_sources: '',
  expected_facts: '',
  tags: '',
  config: ''
})

const tabs = computed(() => [
  { key: 'cases', label: t('evaluation.cases.tab') },
  { key: 'runs', label: t('evaluation.runs.tab') }
])

const headerActions = computed(() => [
  {
    key: 'refresh',
    label: t('common.refresh'),
    icon: RefreshCw,
    loading: loading.value
  },
  { key: 'revisions', label: t('evaluation.revisions.title'), icon: History }
])

function handleHeaderAction(action) {
  if (action === 'refresh') reload()
  if (action === 'revisions') openRevisions()
}

function caseActions() {
  return [
    { key: 'edit', label: t('common.edit'), icon: Pencil },
    {
      key: 'delete',
      label: t('common.delete'),
      icon: Trash2,
      variant: 'danger'
    }
  ]
}

function handleCaseAction(action, row) {
  if (!canWriteEvaluations.value) return
  if (action === 'edit') openCaseForm(row)
  if (action === 'delete') deleteCaseTarget.value = row
}

function errorMessage(error) {
  return evaluationRequestFailureMessage(error, t)
}

function formatScore(value) {
  if (value === null || value === undefined || value === '') return '—'
  return Number(value).toFixed(3)
}

function shortUuid(value) {
  return String(value || '').slice(0, 8)
}

function parseList(value) {
  return String(value || '')
    .split('|')
    .map((item) => item.trim())
    .filter(Boolean)
}

function joinList(value) {
  return Array.isArray(value) ? value.join('|') : ''
}

function scheduleBatchPoll() {
  clearTimeout(batchPollTimer)
  if (activeBatch.value) {
    batchPollTimer = setTimeout(pollActiveBatch, batchPollSeconds * 1000)
  }
}

async function pollActiveBatch() {
  if (document.hidden || cancellingBatch.value) {
    scheduleBatchPoll()
    return
  }
  const loaded = await loadDataset({ background: true })
  if (
    loaded &&
    activeTab.value === 'runs' &&
    !loading.value &&
    !rowLoadError.value
  ) {
    await loadRows({ background: true })
  }
}

async function loadDataset({ background = false } = {}) {
  const request = ++datasetRequest
  clearTimeout(batchPollTimer)
  try {
    const data = await getEvaluationDataset(datasetUuid.value)
    if (request !== datasetRequest) return false
    dataset.value = data
    caseTotal.value = dataset.value?.case_count ?? 0
    return true
  } catch (error) {
    if (request === datasetRequest && !background)
      showError(errorMessage(error))
    return false
  } finally {
    if (request === datasetRequest) scheduleBatchPoll()
  }
}

async function loadRows({ background = false } = {}) {
  const request = ++rowRequest
  if (!background) {
    loading.value = true
    rowLoadError.value = false
  }
  try {
    const fetcher =
      activeTab.value === 'cases'
        ? listEvaluationCases(datasetUuid.value, {
            page: page.value,
            page_size: pageSize.value,
            search: caseSearch.value.trim()
          })
        : listDatasetRuns(datasetUuid.value, {
            page: page.value,
            page_size: pageSize.value
          })
    const data = await fetcher
    if (request !== rowRequest) return
    rows.value = Array.isArray(data) ? data : data?.results || []
    total.value = Array.isArray(data)
      ? data.length
      : Number(data?.count ?? rows.value.length)
  } catch {
    if (request !== rowRequest || background) return
    rows.value = []
    total.value = 0
    rowLoadError.value = true
  } finally {
    if (request === rowRequest && !background) loading.value = false
  }
}

async function retryRows() {
  const restoreFocus = rowErrorPanel.value?.contains(document.activeElement)
  const request = rowRequest + 1
  await loadRows()
  await nextTick()
  if (
    !restoreFocus ||
    request !== rowRequest ||
    document.activeElement !== document.body
  )
    return
  const target = rowLoadError.value
    ? rowErrorPanel.value?.querySelector('button')
    : detailHeading.value
  target?.focus()
}

function queueCaseSearch() {
  rowRequest++
  clearTimeout(searchTimer)
  rows.value = []
  loading.value = true
  searchTimer = setTimeout(() => {
    page.value = 1
    loadRows()
  }, 250)
}

function clearCaseSearch() {
  caseSearch.value = ''
  caseSearchInput.value?.focus()
  queueCaseSearch()
}

async function reload() {
  await Promise.all([loadDataset(), loadRows()])
}

function focusBatchControl() {
  const target =
    activeBatchBanner.value?.querySelector('button:not(:disabled)') ||
    document.getElementById(`evaluation-tab-${activeTab.value}`)
  target?.focus()
}

async function cancelActiveBatch(event) {
  if (!canWriteEvaluations.value || !activeBatch.value || cancellingBatch.value)
    return
  const uuid = datasetUuid.value
  const restoreFocus = event?.currentTarget === document.activeElement
  cancellingBatch.value = true
  try {
    await cancelEvaluationRun(activeBatch.value.uuid)
    if (datasetUuid.value !== uuid) return
    showSuccess(t('evaluation.report.cancelled'))
    await reload()
  } catch (error) {
    if (datasetUuid.value !== uuid) return
    showError(t('evaluation.runs.cancelFailed'))
    if (error?.response?.status === 409) await reload()
  } finally {
    cancellingBatch.value = false
    await nextTick()
    if (
      restoreFocus &&
      datasetUuid.value === uuid &&
      document.activeElement === document.body
    ) {
      focusBatchControl()
    }
  }
}

function setTab(key) {
  if (activeTab.value === key) return
  clearTimeout(searchTimer)
  activeTab.value = key
  page.value = 1
  rows.value = []
  loadRows()
}

function handleTabKeydown(event, key) {
  const keys = tabs.value.map((tab) => tab.key)
  let index = keys.indexOf(key)
  if (event.key === 'ArrowRight') index = (index + 1) % keys.length
  else if (event.key === 'ArrowLeft')
    index = (index - 1 + keys.length) % keys.length
  else if (event.key === 'Home') index = 0
  else if (event.key === 'End') index = keys.length - 1
  else return
  event.preventDefault()
  setTab(keys[index])
  event.currentTarget.parentElement
    .querySelectorAll('[role="tab"]')
    [index]?.focus()
}

function goToPage(target) {
  if (target === page.value) return
  page.value = target
  loadRows()
}

function changePageSize(value) {
  pageSize.value = Number(value) || 20
  page.value = 1
  loadRows()
}

function openCaseForm(row = null) {
  if (!canWriteEvaluations.value) return
  editingCase.value = row
  formError.value = ''
  caseForm.input = row?.input || ''
  caseForm.expected_answer = row?.expected_answer || ''
  caseForm.expected_sources = joinList(row?.expected_sources)
  caseForm.expected_facts = joinList(row?.expected_facts)
  caseForm.tags = joinList(row?.tags)
  caseForm.config =
    row?.config && Object.keys(row.config).length
      ? JSON.stringify(row.config)
      : ''
  caseFormOpen.value = true
}

function closeCaseForm() {
  if (saving.value) return
  caseFormOpen.value = false
}

async function submitCaseForm() {
  if (!canWriteEvaluations.value) return
  formError.value = ''
  if (!caseForm.input.trim()) {
    formError.value = t('evaluation.cases.inputRequired')
    return
  }
  let config = {}
  if (caseForm.config.trim()) {
    try {
      config = JSON.parse(caseForm.config)
    } catch {
      formError.value = t('evaluation.cases.configInvalid')
      return
    }
  }
  const payload = {
    input: caseForm.input.trim(),
    expected_answer: caseForm.expected_answer,
    expected_sources: parseList(caseForm.expected_sources),
    expected_facts: parseList(caseForm.expected_facts),
    tags: parseList(caseForm.tags),
    config
  }
  saving.value = true
  try {
    if (editingCase.value) {
      await updateEvaluationCase(editingCase.value.uuid, payload)
      showSuccess(t('evaluation.cases.updated'))
    } else {
      await createEvaluationCase(datasetUuid.value, payload)
      showSuccess(t('evaluation.cases.created'))
    }
    caseFormOpen.value = false
    await reload()
  } catch (error) {
    formError.value = errorMessage(error)
  } finally {
    saving.value = false
  }
}

async function confirmDeleteCase() {
  if (!canWriteEvaluations.value) return
  if (!deleteCaseTarget.value) return
  deletingCase.value = true
  try {
    await deleteEvaluationCase(deleteCaseTarget.value.uuid)
    showSuccess(t('evaluation.cases.deleted'))
    deleteCaseTarget.value = null
    await reload()
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    deletingCase.value = false
  }
}

function openBulkDelete() {
  if (!canWriteEvaluations.value) return
  bulkDeleteError.value = ''
  bulkTargets.value = selectedRows.value.map((row) => row.uuid)
}

async function closeBulkDelete() {
  if (deletingBulk.value) return
  bulkTargets.value = []
  if (!bulkSelectionStale.value) return
  clearSelection()
  page.value = 1
  const uuid = datasetUuid.value
  await reload()
  await nextTick()
  if (datasetUuid.value === uuid) restoreBulkDeleteFocus()
}

function focusCaseList() {
  const toggles = caseTableContainer.value?.querySelectorAll(
    '.evaluation-case-select-cell input:enabled'
  )
  const toggle = [...(toggles || [])].find(
    (input) => input.getClientRects().length
  )
  const target = toggle || caseSearchInput.value || detailHeading.value
  target?.focus()
}

function restoreBulkDeleteFocus() {
  const active = document.activeElement
  if (
    active === document.body ||
    active?.closest(
      '[aria-describedby="evaluation-case-bulk-delete-description"]'
    )
  ) {
    focusCaseList()
  }
}

async function clearCaseSelection() {
  clearSelection()
  await nextTick()
  focusCaseList()
}

async function confirmBulkDelete() {
  if (
    !canWriteEvaluations.value ||
    deletingBulk.value ||
    bulkSelectionStale.value ||
    !bulkTargets.value.length
  )
    return
  const targets = bulkTargets.value
  const uuid = datasetUuid.value
  deletingBulk.value = true
  bulkDeleteError.value = ''
  try {
    const result = await bulkDeleteEvaluationCases(uuid, targets)
    if (bulkTargets.value !== targets) return
    const protectedIds = new Set(result.protected_case_uuids)
    bulkTargets.value = []
    clearSelection()
    page.value = Math.min(
      page.value,
      Math.max(1, Math.ceil((total.value - result.deleted) / pageSize.value))
    )
    if (protectedIds.size) {
      showWarning(
        t('evaluation.cases.bulkDeleteProtected', {
          deleted: result.deleted,
          count: protectedIds.size
        })
      )
    } else {
      showSuccess(t('evaluation.cases.bulkDeleted', { count: result.deleted }))
    }
    await reload()
    await nextTick()
    if (datasetUuid.value !== uuid) return
    for (const row of rows.value) {
      if (protectedIds.has(row.uuid)) setRowSelected(row, true)
    }
    restoreBulkDeleteFocus()
  } catch (error) {
    if (bulkTargets.value === targets) {
      bulkDeleteError.value =
        error?.response?.status === 404
          ? 'evaluation.cases.bulkDeleteStale'
          : 'evaluation.cases.bulkDeleteFailed'
      await nextTick()
      bulkDeleteErrorNotice.value?.focus()
    }
  } finally {
    deletingBulk.value = false
  }
}

function openImport() {
  if (!canWriteEvaluations.value) return
  importText.value = ''
  importFormat.value = 'jsonl'
  importFile.value = null
  importIssues.value = []
  importOpen.value = true
}

function closeImport() {
  if (importing.value) return
  importOpen.value = false
}

function onImportFile(event) {
  const file = event.target.files?.[0]
  importFile.value = file || null
  if (!file) return
  if (/\.csv$/i.test(file.name)) importFormat.value = 'csv'
  if (/\.jsonl$/i.test(file.name)) importFormat.value = 'jsonl'
  const reader = new FileReader()
  reader.onload = () => {
    importText.value = String(reader.result || '')
  }
  reader.readAsText(file)
}

async function showImportErrors(errors) {
  importIssues.value = errors
  await nextTick()
  const notice = importErrorNotice.value
  if (!notice) return
  notice.focus({ preventScroll: true })
  notice.scrollIntoView({ block: 'start' })
}

async function submitImport() {
  if (!canWriteEvaluations.value || importing.value) return
  importIssues.value = []
  if (!importText.value.trim()) {
    await showImportErrors([{ kind: 'empty' }])
    return
  }
  importing.value = true
  try {
    const result = await importEvaluationCases(datasetUuid.value, {
      text: importText.value,
      filename: `import.${importFormat.value}`
    })
    showSuccess(
      t('evaluation.cases.imported', {
        created: result?.created ?? 0,
        duplicates: result?.duplicates?.length ?? 0
      })
    )
    importOpen.value = false
    await reload()
  } catch (error) {
    const payload = error?.response?.data
    const errors = payload?.data?.errors ?? payload?.errors
    await showImportErrors(
      Array.isArray(errors) && errors.length
        ? errors.map((item) => ({
            line: Number.isInteger(item?.line) && item.line > 0 ? item.line : 0,
            value: item?.error
          }))
        : [{ kind: 'request', value: error }]
    )
  } finally {
    importing.value = false
  }
}

async function launchRun() {
  if (!canWriteEvaluations.value) return
  launching.value = true
  try {
    const run = await startEvaluationRun(datasetUuid.value, {})
    showSuccess(t('evaluation.runs.started'))
    router.push(`/management/lens/evaluation/runs/${run.uuid}`)
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    launching.value = false
  }
}

watch(rows, (items) => {
  if (!items.some((row) => row.uuid === expandedCase.value)) {
    expandedCase.value = null
  }
})

watch(datasetUuid, () => {
  clearTimeout(searchTimer)
  dataset.value = null
  caseTotal.value = 0
  bulkTargets.value = []
  rows.value = []
  total.value = 0
  page.value = 1
  activeTab.value = 'cases'
  caseSearch.value = ''
  reload()
})

watch(activeBatch, async (current, previous) => {
  if (
    current ||
    !previous ||
    !activeBatchBanner.value?.contains(document.activeElement)
  )
    return
  await nextTick()
  if (document.activeElement === document.body) focusBatchControl()
})

onMounted(reload)
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  clearTimeout(batchPollTimer)
  datasetRequest++
  rowRequest++
})
</script>

<style scoped>
.evaluation-detail-page {
  @apply flex max-w-full flex-col;
}

.evaluation-detail-heading {
  @apply flex flex-wrap items-center gap-3 pb-3;
}

.evaluation-detail-actions {
  @apply ml-auto flex min-w-0 flex-wrap items-center gap-2;
}

.evaluation-detail-case-buttons,
.evaluation-detail-run-buttons {
  display: contents;
}

.evaluation-detail-actions :deep([data-ui-button]) {
  gap: 6px;
  height: 36px;
  padding: 0 18px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
}

.evaluation-detail-more {
  display: none;
}

.evaluation-detail-identity {
  @apply flex min-w-0 items-center gap-3;
}

.evaluation-detail-back {
  @apply inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-[10px] border border-line bg-surface text-ink-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
  border-color: var(--sl-border-strong);
}

.evaluation-detail-back:hover {
  @apply bg-surface-hover text-ink-700;
}

.evaluation-detail-title {
  @apply flex flex-wrap items-center gap-1.5;
  min-height: 27px;
}

.evaluation-detail-title h1 {
  @apply min-w-0 break-words text-xl font-semibold leading-[1.3] text-ink-900;
}

.evaluation-detail-subtitle {
  @apply text-[13px] leading-[1.5] text-ink-500;
  overflow-wrap: anywhere;
}

.evaluation-detail-version,
.eval-status {
  @apply inline-flex h-[22px] items-center whitespace-nowrap rounded px-2.5 text-xs font-medium leading-none;
}

.evaluation-detail-version,
.evaluation-detail-status-draft,
.evaluation-detail-status-archived {
  @apply text-ink-500;
  background: rgb(var(--sl-bg-selected-rgb));
}

.evaluation-detail-count {
  @apply inline-block rounded-full px-1 text-center text-[10px] leading-[14px] text-ink-500;
  min-width: 16px;
  background: rgb(var(--sl-bg-selected-rgb));
}

.evaluation-detail-status-active {
  @apply text-success-700;
  background: #e6f7ef;
}

.evaluation-detail-tabs {
  @apply flex min-w-0 items-center gap-6 overflow-x-auto border-b border-line;
}

.evaluation-dataset-active-batch {
  --evaluation-run-info: #3b78d8;
  --evaluation-run-info-bg: #e8f0fd;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  padding: 10px 14px;
  border: 1px solid
    color-mix(in srgb, var(--evaluation-run-info) 22%, transparent);
  border-radius: 14px;
  background: var(--evaluation-run-info-bg);
  color: var(--evaluation-run-info);
  font-size: 12.5px;
  line-height: 1.55;
}

:global(:root[data-theme='dark'] .evaluation-dataset-active-batch) {
  --evaluation-run-info: #7fb0f5;
  --evaluation-run-info-bg: rgb(127 176 245 / 14%);
}

.evaluation-dataset-active-batch > svg {
  flex: none;
}

.evaluation-dataset-active-batch p {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}

.evaluation-dataset-active-batch strong {
  font-weight: 600;
}

.evaluation-dataset-active-batch :deep([data-ui-button]) {
  height: 30px;
  min-height: 30px;
  padding-inline: 12px;
  font-size: 11.5px;
}

.evaluation-batch-cancel-compact {
  display: none;
}

.evaluation-detail-content {
  @apply min-w-0;
}

.evaluation-case-toolbar {
  @apply border-b border-line px-4 py-3;
}

.evaluation-case-search {
  @apply flex max-w-[280px] items-center gap-2 rounded-lg border border-line bg-surface-sunken px-3 text-ink-500 focus-within:border-primary-500;
}

.evaluation-case-search input {
  --sl-form-bg: transparent;
  @apply h-8 min-w-0 flex-1 border-0 text-[13px] text-ink-900 outline-none;
}

.evaluation-case-bulk {
  gap: 10px;
  color: var(--sl-brand-strong);
  font-size: 12.5px;
  font-weight: 600;
}

.evaluation-case-bulk-count {
  @apply inline-flex items-center gap-2;
}

.evaluation-case-bulk :deep([data-ui-button]) {
  min-height: 28px;
  height: auto;
  gap: 6px;
  padding: 3px 10px;
  font-weight: 500;
}

.evaluation-case-bulk :deep([data-variant='danger-outline']:not(:hover)) {
  background: var(--sl-bg-surface);
}

.evaluation-case-bulk :deep(.evaluation-case-clear) {
  width: 28px;
  padding: 0;
}

.evaluation-case-bulk-divider {
  width: 1px;
  height: 18px;
  background: var(--sl-accent);
  opacity: 0.25;
}

.evaluation-detail-error {
  @apply flex min-w-0 flex-wrap items-center gap-3 px-4 py-6 text-sm text-danger-700;
}

.evaluation-detail-empty {
  @apply flex flex-col items-center gap-[11px] px-5 py-14 text-center;
}

.evaluation-detail-empty-icon {
  @apply grid h-11 w-11 place-items-center rounded-xl bg-surface-sunken text-ink-500;
}

.evaluation-detail-empty h2 {
  @apply text-[15px] font-bold leading-[1.4] tracking-[-0.015em] text-ink-900;
}

.evaluation-detail-empty p {
  @apply max-w-[46ch] text-[12.5px] leading-[1.65] text-ink-600;
}

.evaluation-detail-empty-actions {
  @apply mt-1 flex flex-wrap justify-center gap-2;
}

.evaluation-detail-empty-actions :deep([data-ui-button]) {
  @apply h-9 gap-1.5 px-[18px] text-[12.5px] font-semibold leading-none;
}

.evaluation-import-form {
  @apply flex min-w-0 flex-col gap-3;
}

.evaluation-import-upload {
  @apply relative flex cursor-pointer flex-col items-center justify-center gap-2 border-dashed bg-surface-sunken p-4 text-center font-semibold text-theme focus-within:border-primary-500 focus-within:ring-2 focus-within:ring-primary-500/30;
  border: 1.5px dashed var(--sl-border-strong);
  border-radius: 8px;
  font-size: 13px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.evaluation-import-upload svg {
  color: var(--sl-text-subtle);
}

.evaluation-import-upload input {
  @apply absolute inset-0 h-full w-full cursor-pointer opacity-0;
}

.evaluation-import-text {
  @apply block min-h-[120px] w-full border border-line font-mono text-xs text-theme focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20;
  border-radius: 8px;
  background: var(--sl-bg-surface);
  padding: 9px 10px;
}

.evaluation-import-error {
  @apply flex items-start gap-2.5 border border-danger-700/25 bg-danger-50 text-danger-700;
  border-radius: 8px;
  padding: 10px 14px;
  font-size: 12.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.evaluation-import-error svg {
  @apply mt-0.5 shrink-0;
}

.evaluation-detail-tabs + .admin-data-panel {
  @apply mt-3;
}

.table-head {
  @apply h-10 border-b border-line px-4 text-left text-[13px] font-medium text-ink-500;
}

.table-cell {
  @apply h-14 px-4 py-2 align-middle text-[13px] text-ink-700;
}

.evaluation-case-scroll {
  container-type: inline-size;
}

.evaluation-case-tags-column {
  width: 166px;
}

.evaluation-case-sources-column {
  width: 122px;
}

.evaluation-case-menu-column {
  width: 60px;
}

.evaluation-case-select-column {
  width: 36px;
}

.evaluation-case-select-cell {
  padding: 0;
  vertical-align: middle;
}

.evaluation-case-checkbox {
  display: grid;
  width: 28px;
  height: 28px;
  margin-left: 11px;
  place-items: center;
  cursor: pointer;
}

.evaluation-case-checkbox :deep(input),
.evaluation-case-checkbox > span {
  width: 18px;
  height: 18px;
}

.evaluation-case-checkbox
  :deep(input:is([aria-checked='true'], [aria-checked='mixed']) + span) {
  border-color: var(--sl-accent);
  background: var(--sl-accent);
  color: var(--sl-on-accent);
}

.evaluation-case-selected {
  background: var(--sl-brand-soft);
  box-shadow: inset 2px 0 var(--sl-accent);
}

.evaluation-case-input p {
  overflow-wrap: anywhere;
}

.evaluation-case-disclosure,
.evaluation-case-question-desktop,
.evaluation-case-source-count {
  display: none;
}

.evaluation-case-tags {
  @apply flex flex-wrap gap-1;
}

.evaluation-case-tags span {
  @apply rounded bg-surface-sunken px-2 py-0.5 text-xs text-ink-600;
  overflow-wrap: anywhere;
}

.evaluation-case-action {
  @apply px-1 text-center;
}

.evaluation-run-list {
  --evaluation-run-success: #1fa56f;
  --evaluation-run-danger: #d4503f;
  --evaluation-run-warning: #c27a0a;
  container-type: inline-size;
}

:global(:root[data-theme='dark'] .evaluation-run-list) {
  --evaluation-run-success: #49d39a;
  --evaluation-run-danger: #f2806f;
  --evaluation-run-warning: #efb04c;
}

.evaluation-run-row {
  @apply grid min-h-14 items-center gap-4 border-b px-4 py-[7px] text-[13px] transition-colors hover:bg-surface-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
  --evaluation-run-tone: var(--sl-text-subtle);
  border-color: var(--sl-border-soft);
  outline-offset: -2px;
  grid-template-columns: minmax(0, 1.2fr) minmax(68px, 1.6fr) 120px minmax(
      90px,
      max-content
    );
}

.evaluation-run-name {
  @apply flex min-w-0 flex-col gap-0.5 leading-[1.4];
  overflow-wrap: anywhere;
}

.evaluation-run-meta {
  @apply flex flex-wrap items-baseline gap-x-1.5 gap-y-0 text-[11.5px] leading-[1.4] text-ink-500;
}

.evaluation-run-meta time {
  white-space: nowrap;
}

.evaluation-run-label {
  @apply sr-only;
}

.evaluation-run-progress {
  @apply flex min-w-0 items-center gap-2;
}

.evaluation-run-number {
  font:
    400 13px/1.4 'JetBrains Mono',
    ui-monospace,
    monospace;
  color: var(--sl-text-muted);
  white-space: nowrap;
}

.evaluation-run-track {
  @apply h-1.5 min-w-0 flex-1 overflow-hidden rounded-full;
  background: rgb(var(--sl-bg-selected-rgb));
}

.evaluation-run-track > span {
  @apply block h-full rounded-full;
  background: var(--evaluation-run-tone);
}

.evaluation-run-row[data-status='completed'] {
  --evaluation-run-tone: var(--evaluation-run-success);
}

.evaluation-run-row[data-status='failed'] {
  --evaluation-run-tone: var(--evaluation-run-danger);
}

.evaluation-run-row[data-status='running'] {
  --evaluation-run-tone: var(--sl-accent);
}

.evaluation-run-row[data-status='paused'] {
  --evaluation-run-tone: var(--evaluation-run-warning);
}

.evaluation-run-status {
  @apply inline-flex items-center gap-1.5 text-[13.5px] font-medium leading-none text-ink-700;
}

.evaluation-run-status-dot {
  @apply size-[7px] shrink-0 rounded-full;
  background: var(--evaluation-run-tone);
}

@media (width > 820px) {
  .evaluation-run-meta {
    flex-wrap: nowrap;
  }

  .evaluation-run-meta time {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .evaluation-run-meta > span {
    flex: none;
    max-width: 100%;
  }

  .evaluation-case-table .table-cell {
    padding-block: 5px;
  }

  .evaluation-case-select-cell + .evaluation-case-input {
    padding-inline-end: 8px;
  }

  .evaluation-case-question-mobile,
  .evaluation-case-table
    tr:not(.evaluation-case-expanded)
    .evaluation-case-answer,
  .evaluation-case-table
    tr:not(.evaluation-case-expanded)
    .evaluation-case-source-paths {
    display: none;
  }

  .evaluation-case-question-desktop {
    @apply block w-full truncate rounded text-left font-medium text-ink-900 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
    min-height: var(--sl-dropdown-height);
  }

  .evaluation-case-expanded .evaluation-case-question-desktop,
  .evaluation-case-expanded .evaluation-case-answer {
    display: block;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }

  .evaluation-case-expanded .evaluation-case-source-paths {
    overflow-wrap: anywhere;
    word-break: normal;
  }

  .evaluation-case-table
    tr:not(.evaluation-case-expanded)
    .evaluation-case-source-count {
    @apply inline-block whitespace-nowrap font-mono text-[12.5px] leading-[1.4] text-ink-500;
  }

  .evaluation-case-table
    tr:not(.evaluation-case-expanded)
    .evaluation-case-tags {
    @apply flex-nowrap gap-[5px] overflow-hidden;
  }

  .evaluation-case-table
    tr:not(.evaluation-case-expanded)
    .evaluation-case-tags
    span {
    @apply min-w-0 truncate rounded-full px-[11px] py-0.5 text-[11px] font-medium leading-[18px] text-ink-500;
    background: rgb(var(--sl-bg-selected-rgb));
  }

  @container (max-width: 680px) {
    .evaluation-run-row {
      grid-template-columns:
        minmax(144px, 1.2fr) minmax(68px, 1.6fr) minmax(76px, 17%)
        minmax(90px, max-content);
    }
  }
}

@media (width < 1200px) {
  .evaluation-detail-more {
    display: inline-flex;
    flex: none;
  }

  .evaluation-detail-actions :deep(.evaluation-detail-secondary) {
    display: none;
  }
}

@media (950px <= width < 1200px) {
  .evaluation-detail-identity {
    flex: 1 1 270px;
  }
}

@media (924px <= width < 1120px) {
  .evaluation-detail-title {
    column-gap: 4px;
  }

  .evaluation-detail-actions :deep([data-ui-button]) {
    padding-inline: 7px;
  }
}

@media (width < 360px), (950px <= width < 1024px) {
  .evaluation-detail-copy:has(.evaluation-detail-subtitle) {
    display: grid;
    grid-template-columns: auto auto minmax(0, 1fr);
    align-items: center;
    column-gap: 4px;
  }

  .evaluation-detail-copy:has(.evaluation-detail-subtitle)
    .evaluation-detail-title {
    display: contents;
  }

  .evaluation-detail-title h1 {
    grid-column: 1 / -1;
  }

  .evaluation-detail-subtitle {
    @apply truncate;
    margin-top: 0;
  }
}

@media (max-width: 820px) {
  .evaluation-detail-heading {
    gap: 10px;
    padding-bottom: 8px;
  }

  .evaluation-detail-identity {
    width: 100%;
    gap: 10px;
  }

  .evaluation-detail-title h1 {
    font-size: 17px;
    line-height: 23px;
  }

  .evaluation-detail-title {
    min-height: 23px;
  }

  .evaluation-detail-version,
  .eval-status {
    @apply h-5 px-[7px] text-[11px];
  }

  .evaluation-detail-subtitle {
    margin-top: 2px;
    font-size: 12.5px;
  }

  .evaluation-detail-actions {
    width: 100%;
    row-gap: 4px;
  }

  .evaluation-detail-actions :deep([data-ui-button]) {
    flex: 1 0 auto;
    padding-inline: 10px;
  }

  .evaluation-detail-case-buttons,
  .evaluation-detail-case-actions .evaluation-detail-run-buttons {
    @apply flex min-w-0 items-center gap-2;
    flex: 1 1 max-content;
  }

  .evaluation-detail-case-actions
    :deep([data-ui-button]:not(.evaluation-detail-secondary)) {
    flex: 1 1 auto;
    padding-inline: 9px;
  }

  .evaluation-detail-case-actions :deep([data-ui-button] > svg) {
    flex-shrink: 0;
  }

  .evaluation-case-toolbar {
    @apply px-3 py-2;
  }

  .evaluation-case-search {
    max-width: none;
  }

  .evaluation-case-search input {
    height: 34px;
  }

  .evaluation-run-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 7px;
    padding: 14px;
  }

  .evaluation-run-field {
    display: grid;
    grid-template-columns: 76px minmax(0, 1fr);
    align-items: center;
    gap: 10px;
  }

  .evaluation-run-label {
    @apply not-sr-only text-[11px] text-ink-500;
  }

  .evaluation-run-status {
    justify-self: start;
    font-size: 12px;
  }

  .evaluation-run-number {
    font-size: 11.5px;
  }

  .evaluation-case-table,
  .evaluation-case-table tbody,
  .evaluation-case-table tr {
    display: block;
  }

  .evaluation-case-table colgroup,
  .evaluation-case-table thead {
    display: none;
  }

  .evaluation-case-table tr {
    display: grid;
    position: relative;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 4px 8px;
    padding: 12px 14px 8px;
  }

  .evaluation-case-table td {
    display: flex;
    grid-column: 1 / -1;
    justify-content: space-between;
    gap: 12px;
    height: auto;
    padding: 0;
  }

  .evaluation-case-table td[data-label]::before {
    content: attr(data-label);
    @apply flex-none text-[11px] text-ink-500;
    width: clamp(68px, 26%, 104px);
  }

  .evaluation-case-table td[data-label] {
    justify-content: flex-start;
    overflow-wrap: anywhere;
  }

  .evaluation-case-table tr:not(.evaluation-case-expanded) td[data-label],
  .evaluation-case-table
    tr:not(.evaluation-case-expanded)
    .evaluation-case-answer {
    display: none;
  }

  .evaluation-case-table .evaluation-case-input {
    display: block;
    grid-row: 1;
  }

  .evaluation-case-table .evaluation-case-select-cell {
    position: absolute;
    inset: 0 7px auto auto;
    padding: 0;
  }

  .evaluation-case-select-cell + .evaluation-case-input {
    grid-column: 1;
  }

  .evaluation-case-input p:first-child {
    font-weight: 500;
    line-height: 20px;
  }

  .evaluation-case-expanded .evaluation-case-input p {
    display: block;
    white-space: pre-wrap;
  }

  .evaluation-case-table .evaluation-case-disclosure {
    grid-column: 1;
    grid-row: 2;
    justify-content: flex-start;
  }

  .evaluation-case-toggle {
    @apply inline-flex min-h-11 items-center gap-1 rounded-lg px-2 text-left text-xs font-medium text-ink-600 hover:bg-surface-sunken focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
  }

  .evaluation-case-toggle[aria-expanded='true'] svg {
    transform: rotate(180deg);
  }

  .evaluation-case-table .evaluation-case-action {
    grid-column: 2;
    grid-row: 2;
    justify-content: flex-end;
  }
}

.evaluation-case-action :deep(.row-action-trigger) {
  vertical-align: middle;
}

@media (max-width: 820px), (pointer: coarse) {
  .evaluation-detail-actions :deep([data-ui-button]) {
    min-height: 44px;
  }

  .evaluation-dataset-active-batch {
    padding-block: 3px;
  }

  /* Preserve the text spacing when the touch target sets the banner height. */
  .evaluation-dataset-active-batch p {
    padding-block: 7px;
  }

  .evaluation-dataset-active-batch :deep([data-ui-button]) {
    min-height: 44px;
  }

  .evaluation-batch-cancel-full {
    display: none;
  }

  .evaluation-batch-cancel-compact {
    display: inline;
  }

  .evaluation-case-checkbox {
    width: 44px;
    height: 44px;
    margin-left: 3px;
  }

  .evaluation-case-bulk :deep([data-ui-button]) {
    min-height: 44px;
  }

  .evaluation-case-bulk :deep(.evaluation-case-clear) {
    width: 44px;
  }

  .evaluation-detail-empty:has(.evaluation-detail-empty-actions) {
    padding-bottom: 48px;
  }

  .evaluation-detail-empty-actions :deep([data-ui-button]) {
    min-height: 44px;
  }
}

@media (width > 820px) and (pointer: coarse) {
  .evaluation-detail-heading,
  .evaluation-detail-actions {
    row-gap: 4px;
  }
}

@media (max-width: 360px) {
  .evaluation-detail-empty:has(
    .evaluation-detail-empty-actions > :nth-child(2)
  ) {
    padding-bottom: 44px;
  }

  .evaluation-detail-empty-actions {
    row-gap: 4px;
  }
}

@media (pointer: coarse) {
  .evaluation-case-search input {
    min-height: 42px;
  }

  .evaluation-detail-back {
    min-width: 44px;
    min-height: 44px;
  }
}

.qa-tab {
  @apply h-[39px] shrink-0 whitespace-nowrap border-b-2 border-transparent text-[13px] font-medium text-ink-500 transition-colors;
}

.qa-tab:hover {
  @apply text-ink-700;
}

.qa-tab-active {
  @apply border-primary-500 text-primary-600;
}

:global(:root[data-theme='dark'] .evaluation-detail-tabs .qa-tab-active) {
  border-color: #849df7;
  color: #aebdfb;
}

:global(:root[data-theme='dark'] .evaluation-detail-status-active) {
  background: rgba(73, 211, 154, 0.14);
  color: #49d39a;
}

:global(:root[data-theme='dark'] .evaluation-case-tags span) {
  background: var(--sl-bg-raised);
}
</style>
