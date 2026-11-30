<template>
  <AdminLayout>
    <div class="evaluation-report-page flex max-w-full flex-col gap-3">
      <header
        class="evaluation-report-heading"
        :class="{
          'evaluation-report-heading-terminal': isTerminal,
          'evaluation-report-heading-retry':
            canWriteEvaluations && retryableCases > 0
        }"
      >
        <div class="evaluation-report-identity">
          <router-link
            v-if="run?.dataset_uuid"
            :to="`/management/lens/evaluation/datasets/${run.dataset_uuid}`"
            class="evaluation-report-back"
            :aria-label="t('evaluation.report.backToDataset')"
          >
            <ArrowLeft :size="16" aria-hidden="true" />
          </router-link>
          <div class="min-w-0">
            <div class="evaluation-report-title">
              <h1 ref="reportHeading" class="admin-page-title" tabindex="-1">
                {{ t('evaluation.report.title') }}
              </h1>
              <span
                v-if="run"
                class="eval-status"
                :class="runStatusClass(run.status)"
              >
                {{ t(`evaluation.runStatus.${run.status}`) }}
              </span>
            </div>
            <p v-if="run" class="evaluation-report-subtitle">
              <span>
                {{ run.config_snapshot?.dataset?.name || run.dataset_name }}
                <span class="whitespace-nowrap">
                  v{{
                    run.config_snapshot?.dataset?.version || run.dataset_version
                  }}
                </span>
              </span>
              <span
                class="evaluation-report-times"
                :class="{ 'evaluation-report-time-range': hasReportTimeRange }"
              >
                <span v-for="(time, index) in reportTimes" :key="time.key">
                  <span v-if="hasReportTimeRange && index" aria-hidden="true"
                    >–</span
                  >
                  <span :class="{ 'sr-only': hasReportTimeRange }">{{
                    t(`evaluation.report.${time.key}`) + ' '
                  }}</span>
                  <time :datetime="time.value" :title="time.full">
                    <span aria-hidden="true">{{ time.compact }}</span>
                    <span class="sr-only">{{ time.full }}</span>
                  </time>
                </span>
              </span>
            </p>
          </div>
        </div>
        <div class="evaluation-report-actions">
          <BaseButton
            variant="outline"
            size="sm"
            class="evaluation-report-icon evaluation-report-secondary"
            :title="t('common.refresh')"
            :loading="loading"
            @click="reload"
          >
            <RefreshCw v-if="!loading" :size="15" aria-hidden="true" />
            <span class="sr-only">{{ t('common.refresh') }}</span>
          </BaseButton>
          <BaseButton
            variant="outline"
            size="sm"
            class="evaluation-report-icon evaluation-report-secondary"
            :title="t('evaluation.comparison.action')"
            aria-haspopup="dialog"
            @click="comparisonOpen = true"
          >
            <GitCompareArrows :size="15" aria-hidden="true" />
            <span class="sr-only">{{ t('evaluation.comparison.action') }}</span>
          </BaseButton>
          <BaseButton
            v-if="canWriteEvaluations && canPause"
            variant="outline"
            size="sm"
            class="evaluation-report-secondary"
            :loading="actionLoading"
            @click="pauseRun"
          >
            {{ t('evaluation.report.pause') }}
          </BaseButton>
          <BaseButton
            v-if="canWriteEvaluations && isPaused"
            variant="outline"
            size="sm"
            class="evaluation-report-secondary"
            :loading="actionLoading"
            @click="resumeRun"
          >
            {{ t('evaluation.report.resume') }}
          </BaseButton>
          <RowActionMenu
            class="evaluation-report-more"
            :actions="headerActions"
            @select="selectHeaderAction"
          />
          <BaseButton
            v-if="canWriteEvaluations && isActive"
            variant="outline"
            size="sm"
            class="evaluation-report-primary"
            :title="t('evaluation.report.cancel')"
            :aria-label="
              actionLoading
                ? t('common.loading')
                : t('evaluation.report.cancel')
            "
            :loading="actionLoading"
            @click="cancelRun"
          >
            <span class="evaluation-report-regular">{{
              t('evaluation.report.cancel')
            }}</span>
            <span class="evaluation-report-compact">{{
              t('evaluation.report.cancelCompact')
            }}</span>
          </BaseButton>
          <BaseButton
            v-if="canWriteEvaluations && retryableCases > 0"
            variant="outline"
            size="sm"
            class="evaluation-report-primary"
            :title="retryLabel"
            :aria-label="actionLoading ? t('common.loading') : retryLabel"
            :loading="actionLoading"
            @click="retryRun"
          >
            <RotateCcw v-if="!actionLoading" :size="15" aria-hidden="true" />
            <span class="evaluation-report-regular">{{ retryLabel }}</span>
            <span class="evaluation-report-compact">{{
              t('evaluation.report.retryCompact', { count: n(retryableCases) })
            }}</span>
          </BaseButton>
        </div>
      </header>

      <section class="evaluation-report-content">
        <div>
          <BaseLoading v-if="loading && !report" />

          <div
            v-else-if="!report && reportLoadError"
            ref="reportErrorPanel"
            class="evaluation-report-read-error"
            role="alert"
          >
            <span>{{ t('evaluation.report.loadFailed') }}</span>
            <BaseButton variant="outline" size="sm" @click="retryReport">
              {{ t('lensRuns.retry') }}
            </BaseButton>
          </div>

          <template v-else-if="report">
            <div
              v-if="run?.error"
              class="mb-4 rounded-lg bg-danger-50 px-4 py-3 text-sm text-danger-700"
            >
              {{ evaluationFailureMessage(run.error, t) }}
            </div>
            <div
              v-else-if="waitingReason"
              class="evaluation-batch-waiting mb-4 rounded-lg bg-warning-50 px-4 py-3 text-sm text-warning-700"
              role="status"
            >
              {{ waitingMessage }}
            </div>
            <div
              v-else-if="run?.status === 'running' && summary.total_cases > 0"
              class="evaluation-batch-live"
            >
              <div
                class="evaluation-batch-banner"
                role="status"
                aria-atomic="true"
              >
                <Activity :size="16" aria-hidden="true" />
                <p>
                  <strong>{{ t('evaluation.report.runningTitle') }}</strong>
                  ·
                  {{
                    t('evaluation.report.runningProgress', {
                      completed: n(summary.completed_cases),
                      total: n(summary.total_cases),
                      seconds: pollIntervalSeconds
                    })
                  }}
                </p>
              </div>
              <progress
                class="evaluation-batch-progress"
                :aria-label="t('evaluation.report.progressLabel')"
                :value="summary.completed_cases"
                :max="summary.total_cases"
              />
            </div>

            <div class="evaluation-report-metrics">
              <div class="admin-metric-card">
                <p class="evaluation-metric-label">
                  {{ t('evaluation.report.totalCases') }}
                </p>
                <p class="admin-metric-value">{{ summary.total_cases }}</p>
                <p class="evaluation-metric-detail text-ink-500">
                  {{
                    t('evaluation.report.completedCases', {
                      count: summary.completed_cases
                    })
                  }}
                  <span v-if="summary.unjudged_cases > 0">
                    ·
                    {{
                      t('evaluation.report.unjudgedCases', {
                        count: n(summary.unjudged_cases)
                      })
                    }}
                  </span>
                </p>
              </div>
              <div class="admin-metric-card">
                <p class="evaluation-metric-label">
                  {{ t('evaluation.report.passed') }}
                </p>
                <p class="admin-metric-value">
                  {{ summary.passed_cases }}
                </p>
                <p
                  v-if="summary.total_cases > 0"
                  class="evaluation-metric-detail"
                  :class="
                    summary.passed_cases > 0
                      ? 'text-success-700'
                      : 'text-ink-500'
                  "
                >
                  {{
                    formatPercent(summary.passed_cases / summary.total_cases)
                  }}
                </p>
              </div>
              <div class="admin-metric-card">
                <p class="evaluation-metric-label">
                  {{ t('evaluation.report.failed') }}
                </p>
                <p class="admin-metric-value">
                  {{ summary.failed_cases }}
                </p>
              </div>
              <div class="admin-metric-card">
                <p class="evaluation-metric-label">
                  {{ t('evaluation.report.inconclusive') }}
                </p>
                <p class="admin-metric-value">
                  {{ summary.inconclusive_cases }}
                </p>
              </div>
              <div class="admin-metric-card">
                <p class="evaluation-metric-label">
                  {{
                    summary.legacy_overall
                      ? t('evaluation.report.legacyScore')
                      : t('evaluation.report.qualityScore')
                  }}
                </p>
                <p class="admin-metric-value">
                  {{ formatScore(summary.aggregate_score) }}
                </p>
              </div>
              <div class="admin-metric-card">
                <p class="evaluation-metric-label">
                  {{ t('evaluation.report.metricCoverageTitle') }}
                </p>
                <p class="admin-metric-value">
                  {{ summary.coverage?.scored_metrics ?? 0 }}/{{
                    summary.coverage?.expected_metrics ?? 0
                  }}
                </p>
                <p
                  v-if="isTerminal && unscoredMetrics > 0"
                  class="evaluation-metric-detail text-warning-800"
                >
                  {{
                    t('evaluation.report.unscoredMetrics', {
                      count: n(unscoredMetrics)
                    })
                  }}
                </p>
              </div>
            </div>

            <div class="evaluation-report-notes">
              <Info :size="15" class="mt-0.5 shrink-0" aria-hidden="true" />
              <div class="min-w-0">
                <p>{{ qualityHint }}</p>
                <p>
                  <strong>{{ t('evaluation.report.healthScore') }}:</strong>
                  {{ formatScore(summary.health_score) }} · {{ healthHint }}
                  <span class="mx-1" aria-hidden="true">·</span>
                  <strong>{{ t('evaluation.report.coverage') }}:</strong>
                  {{ formatPercent(summary.coverage?.case_ratio) }} ·
                  {{ t('evaluation.report.passedHint') }}
                </p>
              </div>
            </div>

            <div class="evaluation-report-breakdown">
              <div class="overflow-hidden rounded-lg border border-line">
                <div class="border-b border-line px-4 py-3">
                  <h2
                    id="evaluation-metrics-heading"
                    class="text-sm font-semibold text-ink-900"
                  >
                    {{ t('evaluation.report.metrics') }}
                  </h2>
                </div>
                <div class="overflow-x-auto">
                  <table
                    class="evaluation-breakdown-table w-full table-fixed"
                    role="table"
                    aria-labelledby="evaluation-metrics-heading"
                  >
                    <colgroup>
                      <col style="width: 40%" />
                      <col style="width: 16%" />
                      <col style="width: 24%" />
                      <col style="width: 20%" />
                    </colgroup>
                    <thead role="rowgroup" class="bg-surface">
                      <tr role="row">
                        <th role="columnheader" scope="col" class="table-head">
                          {{ t('evaluation.report.metric') }}
                        </th>
                        <th role="columnheader" scope="col" class="table-head">
                          {{ t('evaluation.report.weight') }}
                        </th>
                        <th role="columnheader" scope="col" class="table-head">
                          {{ t('evaluation.report.meanScore') }}
                        </th>
                        <th role="columnheader" scope="col" class="table-head">
                          {{ t('evaluation.report.verdicts') }}
                        </th>
                      </tr>
                    </thead>
                    <tbody
                      role="rowgroup"
                      class="divide-y divide-line bg-surface"
                    >
                      <tr
                        v-for="(metric, name) in report.metrics"
                        :key="name"
                        role="row"
                      >
                        <th
                          role="rowheader"
                          scope="row"
                          class="table-cell evaluation-metric-name"
                        >
                          <p class="font-medium text-ink-900">{{ name }}</p>
                          <p class="text-xs text-ink-500">
                            {{ metric.category }}
                          </p>
                        </th>
                        <td role="cell" class="table-cell tabular-nums">
                          <span
                            class="evaluation-breakdown-label"
                            aria-hidden="true"
                          >
                            {{ t('evaluation.report.weight') }}
                          </span>
                          <span>{{ metric.weight }}</span>
                        </td>
                        <td role="cell" class="table-cell tabular-nums">
                          <span
                            class="evaluation-breakdown-label"
                            aria-hidden="true"
                          >
                            {{ t('evaluation.report.meanScore') }}
                          </span>
                          <div class="evaluation-metric-score">
                            <div class="evaluation-score-cell">
                              <span
                                v-if="
                                  metric.mean_score != null &&
                                  metric.mean_score !== ''
                                "
                                class="evaluation-score-track"
                                aria-hidden="true"
                                ><span
                                  :style="{
                                    width: scoreTrackWidth(metric.mean_score)
                                  }"
                              /></span>
                              <span>{{ formatScore(metric.mean_score) }}</span>
                            </div>
                            <p
                              v-if="metric.coverage_ratio !== undefined"
                              class="text-xs text-ink-500"
                            >
                              {{
                                t('evaluation.report.metricCoverage', {
                                  percent: formatPercent(metric.coverage_ratio)
                                })
                              }}
                            </p>
                          </div>
                        </td>
                        <td role="cell" class="table-cell tabular-nums">
                          <span
                            class="evaluation-breakdown-label"
                            aria-hidden="true"
                          >
                            {{ t('evaluation.report.verdicts') }}
                          </span>
                          <span>
                            <span class="text-success-700">{{
                              metric.passed
                            }}</span>
                            /
                            <span class="text-danger-600">{{
                              metric.failed
                            }}</span>
                            · {{ metric.scored }}/{{ summary.total_cases }}
                          </span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div
                class="evaluation-cluster-panel min-w-0 border border-line bg-surface"
              >
                <div class="evaluation-cluster-header border-b border-line">
                  <h2 class="text-ink-900">
                    {{ t('evaluation.report.failureClusters') }}
                  </h2>
                  <p
                    v-if="report.failure_clusters?.length"
                    class="text-ink-500"
                  >
                    {{
                      t('evaluation.report.clusterSummary', {
                        issues: n(failureClusterTotal),
                        groups: n(report.failure_clusters.length)
                      })
                    }}
                  </p>
                </div>
                <div
                  v-if="!report.failure_clusters?.length"
                  class="px-4 py-10 text-center text-sm text-ink-500"
                >
                  {{ t('evaluation.report.noFailures') }}
                </div>
                <ul v-else class="evaluation-clusters">
                  <li
                    v-for="cluster in report.failure_clusters"
                    :key="cluster.code"
                    class="evaluation-cluster"
                  >
                    <button
                      type="button"
                      class="evaluation-cluster-filter"
                      aria-controls="evaluation-results-panel"
                      :aria-pressed="issueFilter === cluster.code"
                      @click="setIssueFilter(cluster.code)"
                    >
                      <span class="evaluation-cluster-line">
                        <span :title="clusterLabel(cluster.code)">{{
                          clusterLabel(cluster.code)
                        }}</span>
                        <span class="font-mono tabular-nums text-ink-500">{{
                          n(cluster.count)
                        }}</span>
                      </span>
                      <span
                        class="evaluation-cluster-track"
                        :data-tone="clusterTone(cluster.code)"
                        aria-hidden="true"
                      >
                        <span
                          :style="{
                            width: `${failureClusterMax ? (Math.max(0, cluster.count) / failureClusterMax) * 100 : 0}%`
                          }"
                        />
                      </span>
                    </button>
                  </li>
                </ul>
              </div>
            </div>

            <div
              id="evaluation-results-panel"
              class="evaluation-results-panel mt-3 rounded-lg border border-line"
            >
              <div class="evaluation-results-header">
                <h2
                  id="evaluation-results-heading"
                  ref="resultsHeading"
                  class="text-sm font-semibold text-ink-900"
                  tabindex="-1"
                  :aria-describedby="
                    issueFilter ? 'evaluation-results-issue-label' : undefined
                  "
                >
                  {{ t('evaluation.report.results') }}
                </h2>
                <div class="evaluation-verdict-filters">
                  <button
                    v-for="filter in verdictFilters"
                    :key="filter.key"
                    type="button"
                    :aria-pressed="verdictFilter === filter.key"
                    @click="setVerdictFilter(filter.key)"
                  >
                    {{ filter.label }}
                  </button>
                </div>
              </div>

              <div v-if="issueFilter" class="evaluation-results-issue">
                <span id="evaluation-results-issue-label">
                  {{
                    t('evaluation.report.activeCluster', {
                      name: clusterLabel(issueFilter)
                    })
                  }}
                </span>
                <button
                  type="button"
                  :aria-label="t('evaluation.report.clearCluster')"
                  :title="t('evaluation.report.clearCluster')"
                  @click="setIssueFilter('')"
                >
                  <X :size="14" aria-hidden="true" />
                </button>
              </div>

              <BaseLoading v-if="resultsLoading && !results.length" />

              <div
                v-else-if="resultsLoadError"
                ref="resultsErrorPanel"
                class="evaluation-report-read-error"
                role="alert"
              >
                <span>{{ t('evaluation.report.resultsLoadFailed') }}</span>
                <BaseButton variant="outline" size="sm" @click="retryResults">
                  {{ t('lensRuns.retry') }}
                </BaseButton>
              </div>
              <div
                v-else-if="!results.length"
                class="px-4 py-12 text-center text-sm text-ink-500"
              >
                {{ t('evaluation.report.noResults') }}
              </div>

              <div v-else class="overflow-x-auto">
                <table
                  class="evaluation-results-table w-full table-fixed"
                  role="table"
                  aria-labelledby="evaluation-results-heading"
                >
                  <colgroup>
                    <col />
                    <col class="evaluation-verdict-column" />
                    <col class="evaluation-result-value-column" />
                    <col class="evaluation-result-value-column" />
                    <col class="evaluation-result-value-column" />
                    <col class="evaluation-result-action-column" />
                  </colgroup>
                  <thead role="rowgroup" class="bg-surface">
                    <tr role="row">
                      <th role="columnheader" scope="col" class="table-head">
                        {{ t('evaluation.report.case') }}
                      </th>
                      <th role="columnheader" scope="col" class="table-head">
                        {{ t('evaluation.report.verdict') }}
                      </th>
                      <th role="columnheader" scope="col" class="table-head">
                        {{ t('evaluation.report.caseScore') }}
                      </th>
                      <th role="columnheader" scope="col" class="table-head">
                        {{ t('evaluation.report.tokens') }}
                      </th>
                      <th role="columnheader" scope="col" class="table-head">
                        {{ t('evaluation.report.duration') }}
                      </th>
                      <th role="columnheader" scope="col" class="table-head">
                        {{ t('common.actions') }}
                      </th>
                    </tr>
                  </thead>
                  <tbody
                    role="rowgroup"
                    class="divide-y divide-line bg-surface"
                  >
                    <tr
                      v-for="row in results"
                      :key="row.uuid"
                      role="row"
                      class="cursor-pointer hover:bg-surface-hover"
                      @click="openResult(row)"
                    >
                      <th
                        role="rowheader"
                        scope="row"
                        class="table-cell evaluation-result-case"
                      >
                        <p
                          :id="'evaluation-case-' + row.uuid"
                          class="line-clamp-2 font-medium text-ink-900"
                        >
                          {{ row.case_input }}
                        </p>
                        <p
                          v-if="row.error"
                          class="mt-1 text-xs text-danger-600"
                        >
                          {{ evaluationFailureMessage(row.error, t) }}
                        </p>
                      </th>
                      <td role="cell" class="table-cell">
                        <span
                          class="evaluation-result-label"
                          aria-hidden="true"
                        >
                          {{ t('evaluation.report.verdict') }}
                        </span>
                        <span
                          class="eval-status evaluation-result-verdict"
                          :class="verdictClass(row)"
                        >
                          {{ verdictLabel(row) }}
                        </span>
                      </td>
                      <td
                        role="cell"
                        class="table-cell evaluation-result-score tabular-nums"
                      >
                        <span
                          class="evaluation-result-label"
                          aria-hidden="true"
                        >
                          {{ t('evaluation.report.caseScore') }}
                        </span>
                        <span>{{ formatScore(resultScore(row)) }}</span>
                      </td>
                      <td
                        role="cell"
                        class="table-cell evaluation-result-timing tabular-nums text-xs"
                      >
                        {{ row.execution_metrics?.total_tokens ?? '—' }}
                      </td>
                      <td
                        role="cell"
                        class="table-cell evaluation-result-timing tabular-nums text-xs"
                      >
                        {{
                          formatDuration(
                            row.execution_metrics?.duration_seconds
                          )
                        }}
                      </td>
                      <td
                        role="cell"
                        class="table-cell evaluation-result-action"
                      >
                        <button
                          type="button"
                          class="evaluation-result-open text-sm font-medium text-primary-600 hover:text-primary-700"
                          aria-haspopup="dialog"
                          :aria-labelledby="
                            'evaluation-detail-' +
                            row.uuid +
                            ' evaluation-case-' +
                            row.uuid
                          "
                          @click.stop="openResult(row)"
                        >
                          <span
                            :id="'evaluation-detail-' + row.uuid"
                            class="evaluation-result-action-label"
                          >
                            {{ t('evaluation.report.detail') }}
                          </span>
                          <ChevronRight
                            :size="16"
                            class="evaluation-result-chevron"
                            aria-hidden="true"
                          />
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div class="px-4">
                <PaginationBar
                  :current-page="page"
                  :page-size="pageSize"
                  :total="resultsTotal"
                  @prev="goPrev"
                  @next="goNext"
                  @update:page-size="changePageSize"
                />
              </div>
            </div>

            <section
              v-if="run"
              class="mt-3 rounded-lg border border-line px-4 py-3"
              aria-labelledby="evaluation-batch-heading"
            >
              <h2
                id="evaluation-batch-heading"
                class="text-sm font-semibold text-ink-900"
              >
                {{ t('evaluation.report.batchInfo') }}
              </h2>
              <dl class="evaluation-batch-info mt-2 text-xs">
                <div>
                  <dt>{{ t('evaluation.report.batchId') }}</dt>
                  <dd class="font-mono">{{ run.uuid }}</dd>
                </div>
                <div v-if="run.config_snapshot?.dataset?.revision">
                  <dt>{{ t('evaluation.revisions.title') }}</dt>
                  <dd>#{{ run.config_snapshot.dataset.revision }}</dd>
                </div>
                <div v-for="time in reportTimes" :key="time.key">
                  <dt>{{ t(`evaluation.report.${time.key}`) }}</dt>
                  <dd>
                    <time :datetime="time.value">{{ time.full }}</time>
                  </dd>
                </div>
                <div v-if="platformVersion">
                  <dt>{{ t('evaluation.report.platformVersion') }}</dt>
                  <dd>{{ platformVersion }}</dd>
                </div>
                <div v-if="lensnodeVersion">
                  <dt>{{ t('evaluation.report.lensnodeVersion') }}</dt>
                  <dd>{{ lensnodeVersion }}</dd>
                </div>
              </dl>
            </section>

            <div class="mt-3 grid gap-3 lg:grid-cols-2">
              <div class="rounded-lg border border-line px-4 py-3">
                <h2 class="text-sm font-semibold text-ink-900">
                  {{ t('evaluation.report.judgeTitle') }}
                </h2>
                <p
                  v-if="!report.judge?.configured"
                  class="mt-1 text-xs text-warning-700"
                >
                  {{ t('evaluation.report.judgeNotConfigured') }}
                </p>
                <p v-else class="mt-1 text-xs text-ink-500">
                  {{ t('evaluation.report.judgeModel') }}:
                  <span class="font-mono">{{ report.judge.model_ref }}</span>
                  · v{{ report.judge.prompt_version }}
                </p>
                <div class="mt-2 flex flex-wrap gap-3 text-xs text-ink-600">
                  <span>
                    {{ t('evaluation.report.judgeOk') }}:
                    {{ judgeStatusCount('ok') }}
                  </span>
                  <span>
                    {{ t('evaluation.report.judgeFailed') }}:
                    {{ report.judge?.failed_cases ?? 0 }}
                  </span>
                  <span>
                    {{ t('evaluation.report.judgeSkipped') }}:
                    {{ judgeStatusCount('skipped') }}
                  </span>
                </div>
                <p
                  v-if="report.judge?.secondary_model_ref"
                  class="mt-1 text-xs text-ink-500"
                >
                  {{ t('evaluation.report.judgeSecondary') }}:
                  <span class="font-mono">{{
                    report.judge.secondary_model_ref
                  }}</span>
                  · {{ t('evaluation.report.judgeInterAgreement') }}:
                  {{ formatPercent(interJudgeRate) }}
                </p>
                <p
                  v-if="judgeGateText"
                  class="mt-1 text-xs"
                  :class="judgeGateClass"
                >
                  {{ judgeGateText }}
                </p>
              </div>
              <div class="rounded-lg border border-line px-4 py-3">
                <h2 class="text-sm font-semibold text-ink-900">
                  {{ t('evaluation.calibration.agreementTitle') }}
                </h2>
                <p class="mt-1 text-xs text-ink-500">
                  {{ t('evaluation.calibration.agreementHint') }}
                </p>
                <div
                  class="mt-2 grid gap-2 text-xs text-ink-600 sm:grid-cols-2"
                >
                  <span>
                    {{ t('evaluation.calibration.answer') }}:
                    {{ agreementText(report.calibration?.dimensions?.answer) }}
                  </span>
                  <span>
                    {{ t('evaluation.calibration.evidence') }}:
                    {{
                      agreementText(report.calibration?.dimensions?.evidence)
                    }}
                  </span>
                </div>
                <p class="mt-2 text-xs text-ink-500">
                  {{ t('evaluation.calibration.reviewed') }}:
                  {{
                    report.calibration?.dimensions?.answer?.reviewed_results ??
                    0
                  }}
                  · {{ t('evaluation.calibration.stale') }}:
                  {{ report.calibration?.stale_reviews ?? 0 }}
                </p>
              </div>
            </div>
          </template>
        </div>
      </section>
    </div>

    <BaseDrawer
      :show="comparisonOpen"
      :title="t('evaluation.comparison.action')"
      width="2xl"
      @close="comparisonOpen = false"
    >
      <div class="flex flex-col gap-4">
        <label class="text-sm font-medium"
          >{{ t('evaluation.comparison.other') }}
          <input
            v-model="comparisonUuid"
            class="mt-1 w-full rounded-md border border-line bg-surface px-3 py-2"
          />
        </label>
        <BaseButton
          :disabled="!comparisonUuid.trim()"
          :loading="comparisonLoading"
          @click="loadComparison"
          >{{ t('evaluation.comparison.action') }}</BaseButton
        >
        <template v-if="comparison">
          <p class="rounded-md bg-warning-50 p-3 text-sm text-warning-700">
            {{ t('evaluation.comparison.warning') }}
          </p>
          <ul class="text-xs text-ink-600">
            <li v-for="reason in comparison.limitations" :key="reason">
              {{ comparisonLimitationLabel(reason) }}
            </li>
          </ul>
          <div
            v-for="item in comparison.cases"
            :key="item.case_uuid"
            class="rounded-lg border border-line p-3"
          >
            <div class="font-mono text-xs text-ink-500">
              {{ item.case_uuid }}
            </div>
            <div class="mt-2 grid gap-3 md:grid-cols-2">
              <div>
                <h3 class="text-sm font-semibold">
                  {{ t('evaluation.comparison.current') }} ·
                  {{ item.left ? verdictLabel(item.left) : '—' }}
                </h3>
                <pre
                  class="mt-1 max-h-48 overflow-auto whitespace-pre-wrap text-xs"
                  >{{ item.left?.output || '—' }}</pre
                >
              </div>
              <div>
                <h3 class="text-sm font-semibold">
                  {{ t('evaluation.comparison.otherLabel') }} ·
                  {{ item.right ? verdictLabel(item.right) : '—' }}
                </h3>
                <pre
                  class="mt-1 max-h-48 overflow-auto whitespace-pre-wrap text-xs"
                  >{{ item.right?.output || '—' }}</pre
                >
              </div>
            </div>
          </div>
        </template>
      </div>
    </BaseDrawer>

    <BaseDrawer
      :show="detailOpen"
      :title="t('evaluation.report.resultDetail')"
      :subtitle="detail ? shortUuid(detail.uuid) : ''"
      width="5xl"
      panel-class="evaluation-result-drawer"
      @close="closeResult"
    >
      <BaseLoading v-if="detailLoading" />
      <div
        v-else-if="detailLoadError"
        ref="detailErrorPanel"
        class="evaluation-report-read-error"
        role="alert"
      >
        <span>{{ t('evaluation.report.resultLoadFailed') }}</span>
        <BaseButton variant="outline" size="sm" @click="retryResult">
          {{ t('lensRuns.retry') }}
        </BaseButton>
      </div>
      <div v-else-if="detail" class="evaluation-result-content">
        <section class="evaluation-result-section">
          <h3 ref="detailHeading" tabindex="-1">
            {{ t('evaluation.cases.input') }}
          </h3>
          <p class="evaluation-result-input">{{ detail.case_input }}</p>
        </section>

        <section class="evaluation-result-section">
          <h3>{{ t('evaluation.report.output') }}</h3>
          <pre class="evaluation-result-output">{{
            detail.output_snapshot || '—'
          }}</pre>
        </section>

        <section class="evaluation-result-section">
          <h3>{{ t('evaluation.report.verdict') }}</h3>
          <div class="evaluation-result-verdict-items">
            <span class="eval-status" :class="verdictClass(detail)">
              {{ verdictLabel(detail) }}
            </span>
            <ul
              v-if="detail.issues?.length"
              :aria-label="t('evaluation.report.issues')"
              class="evaluation-result-issues"
            >
              <li
                v-for="issue in detail.issues"
                :key="issue.code"
                :title="clusterLabel(issue.code)"
                class="eval-status bg-warning-50 text-warning-700"
              >
                {{ clusterLabel(issue.code) }}
              </li>
            </ul>
          </div>
        </section>

        <section class="evaluation-result-section">
          <h3>{{ t('evaluation.report.scores') }}</h3>
          <dl v-if="detailScores.length" class="evaluation-result-scores">
            <div
              v-for="[name, score] in detailScores"
              :key="name"
              class="evaluation-result-score-row"
            >
              <dt>{{ clusterLabel(name) }}</dt>
              <dd class="contents">
                <span>{{ formatScore(score?.score) }}</span>
                <span
                  v-if="score?.score != null && score.score !== ''"
                  class="evaluation-score-track"
                  :data-failed="score.passed === false"
                  aria-hidden="true"
                >
                  <span :style="{ width: scoreTrackWidth(score.score) }" />
                </span>
              </dd>
            </div>
          </dl>
          <details class="evaluation-result-raw">
            <summary>{{ t('evaluation.report.rawData') }}</summary>
            <pre>{{ prettyJson(detail.scores) }}</pre>
          </details>
        </section>

        <section class="evaluation-result-section">
          <h3>{{ t('evaluation.report.executionMetrics') }}</h3>
          <dl class="evaluation-result-metrics">
            <dt>{{ t('evaluation.report.tokens') }}</dt>
            <dd>{{ detail.execution_metrics?.total_tokens ?? '—' }}</dd>
            <dt>{{ t('evaluation.report.duration') }}</dt>
            <dd>
              {{ formatDuration(detail.execution_metrics?.duration_seconds) }}
            </dd>
            <dt>{{ t('evaluation.report.toolCalls') }}</dt>
            <dd>{{ detail.execution_metrics?.tool_calls ?? '—' }}</dd>
          </dl>
          <details class="evaluation-result-raw">
            <summary>{{ t('evaluation.report.rawData') }}</summary>
            <pre>{{ prettyJson(detail.execution_metrics) }}</pre>
          </details>
        </section>

        <section v-if="detail.citations_snapshot?.length">
          <h3 class="text-sm font-semibold text-ink-900">
            {{ t('evaluation.report.citations') }}
          </h3>
          <ul class="mt-2 space-y-1 text-xs text-ink-700">
            <li
              v-for="(citation, index) in detail.citations_snapshot"
              :key="index"
              class="break-all font-mono"
            >
              {{ citation.path }}
              <span v-if="citation.start_line" class="text-ink-500">
                :{{ citation.start_line }}-{{ citation.end_line }}
              </span>
            </li>
          </ul>
        </section>

        <section v-if="detail.baseline">
          <h3 class="text-sm font-semibold text-ink-900">
            {{ t('evaluation.baseline.answer') }}
          </h3>
          <p class="mt-1 text-xs text-ink-500">
            Run: {{ detail.baseline.run_uuid }}
          </p>
          <details class="mt-2 text-xs text-ink-600">
            <summary>{{ t('evaluation.revisions.metadata') }}</summary>
            <pre class="mt-2 max-h-48 overflow-auto whitespace-pre-wrap">{{
              prettyJson(detail.baseline.metadata || {})
            }}</pre>
          </details>
          <pre
            class="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-sunken p-3 text-xs text-ink-700"
            >{{ detail.baseline.answer }}</pre
          >
          <p class="mt-1 text-xs text-ink-500">
            {{ t('evaluation.baseline.manualComparison') }}
          </p>
        </section>

        <section v-if="detail.judge_evidence">
          <h3 class="text-sm font-semibold text-ink-900">
            {{ t('evaluation.report.judgeTitle') }}
          </h3>
          <p class="mt-1 text-xs text-ink-500">
            {{
              detail.judge_evidence.model?.model_ref ||
              t('evaluation.report.judgeNotConfigured')
            }}
          </p>
          <div
            v-for="dimension in ['answer', 'evidence']"
            :key="dimension"
            class="mt-2 text-xs text-ink-700"
          >
            <template v-if="detail.judge_evidence[dimension]">
              <span class="font-medium">
                {{ t(`evaluation.calibration.${dimension}`) }}:
              </span>
              {{
                t(
                  `evaluation.calibration.verdict.${detail.judge_evidence[dimension].verdict}`
                )
              }}
              <p class="mt-1 whitespace-pre-wrap">
                {{ detail.judge_evidence[dimension].rationale }}
              </p>
            </template>
          </div>
          <p
            v-if="
              detail.judge_evidence.status &&
              detail.judge_evidence.status !== 'ok'
            "
            class="mt-2 text-xs text-warning-700"
          >
            {{
              t(`evaluation.report.judgeStatus.${detail.judge_evidence.status}`)
            }}
          </p>
        </section>

        <section class="rounded-lg border border-line p-3">
          <h3 class="text-sm font-semibold">
            {{ t('evaluation.calibration.title') }}
          </h3>
          <p class="mt-1 text-xs text-ink-500">
            {{ t('evaluation.calibration.description') }}
          </p>
          <div
            v-if="canWriteEvaluations"
            class="mt-3 grid gap-3 md:grid-cols-2"
          >
            <BaseSelect
              v-model="calibrationAnswer"
              :label="t('evaluation.calibration.answer')"
            >
              <option value="">{{ t('evaluation.calibration.select') }}</option>
              <option value="pass">{{ t('evaluation.report.passed') }}</option>
              <option value="fail">{{ t('evaluation.report.failed') }}</option>
              <option value="inconclusive">
                {{ t('evaluation.report.inconclusive') }}
              </option>
            </BaseSelect>
            <BaseSelect
              v-model="calibrationEvidence"
              :label="t('evaluation.calibration.evidence')"
            >
              <option value="">{{ t('evaluation.calibration.select') }}</option>
              <option value="pass">{{ t('evaluation.report.passed') }}</option>
              <option value="fail">{{ t('evaluation.report.failed') }}</option>
              <option value="inconclusive">
                {{ t('evaluation.report.inconclusive') }}
              </option>
            </BaseSelect>
          </div>
          <label v-if="canWriteEvaluations" class="mt-3 block text-sm"
            >{{ t('evaluation.calibration.reason') }}
            <textarea
              v-model="calibrationReason"
              maxlength="4000"
              class="mt-1 w-full rounded-md border border-line bg-surface px-3 py-2"
            />
          </label>
          <BaseButton
            v-if="canWriteEvaluations"
            class="mt-2"
            size="sm"
            :disabled="
              !calibrationAnswer ||
              !calibrationEvidence ||
              !calibrationReason.trim()
            "
            :loading="calibrationSaving"
            @click="saveCalibration"
            >{{ t('evaluation.calibration.save') }}</BaseButton
          >
          <div
            v-for="row in calibrations"
            :key="row.id"
            class="mt-3 border-t border-line pt-2 text-xs"
          >
            <span v-if="!userStore.delegation"
              >{{ row.reviewer || '—' }} · </span
            >{{ formatDate(row.created_at) }} ·
            {{ t('evaluation.calibration.answer') }}:
            {{ t(`evaluation.calibration.verdict.${row.answer_verdict}`) }} ·
            {{ t('evaluation.calibration.evidence') }}:
            {{ t(`evaluation.calibration.verdict.${row.evidence_verdict}`) }}
            <p class="mt-1 whitespace-pre-wrap">{{ row.explanation }}</p>
          </div>
        </section>
      </div>
      <template #footer>
        <BaseButton variant="outline" size="sm" @click="closeResult">
          {{ t('common.close') }}
        </BaseButton>
      </template>
    </BaseDrawer>
  </AdminLayout>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  evaluationFailureMessage,
  evaluationRequestFailureMessage
} from './evaluationFailureMessages.js'
import {
  Activity,
  ArrowLeft,
  ChevronRight,
  GitCompareArrows,
  Info,
  RefreshCw,
  RotateCcw,
  X
} from '@lucide/vue'

import AdminLayout from '@/admin/layout/AdminLayout.vue'
import BaseButton from '@/components/ui/BaseButton.vue'
import BaseDrawer from '@/components/ui/BaseDrawer.vue'
import BaseLoading from '@/components/ui/BaseLoading.vue'
import BaseSelect from '@/components/ui/BaseSelect.vue'
import PaginationBar from '@/components/ui/PaginationBar.vue'
import RowActionMenu from '@/components/ui/RowActionMenu.vue'
import {
  cancelEvaluationRun,
  compareEvaluationRuns,
  createEvaluationCalibration,
  getEvaluationCalibrations,
  getEvaluationReport,
  getEvaluationResult,
  getEvaluationRun,
  listEvaluationResults,
  pauseEvaluationRun,
  resumeEvaluationRun,
  retryEvaluationRun
} from '@/api/evaluation'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/store/user'
import { formatDate } from '@/utils/formatting'

const route = useRoute()
const { t, te, n } = useI18n()
const { showSuccess, showError, showInfo } = useToast()
const userStore = useUserStore()
const canWriteEvaluations = computed(
  () => userStore.delegation?.mode !== 'readonly'
)

const runUuid = computed(() => route.params.uuid)
const run = ref(null)
const report = ref(null)
const reportHeading = ref(null)
const reportErrorPanel = ref(null)
const reportLoadError = ref(false)
const loading = ref(true)
const actionLoading = ref(false)
const results = ref([])
const resultsTotal = ref(0)
const resultsLoading = ref(false)
const resultsHeading = ref(null)
const resultsErrorPanel = ref(null)
const resultsLoadError = ref(false)
const page = ref(1)
const pageSize = ref(20)
const verdictFilter = ref('all')
const issueFilter = ref('')
const detailOpen = ref(false)
const detail = ref(null)
const detailScores = computed(() => {
  const isQuality = (score) =>
    ['correctness', 'groundedness'].includes(score?.category)
  const weight = (score) => Number(score?.weight) || 0
  return Object.entries(detail.value?.scores || {}).sort(
    ([, a], [, b]) =>
      Number(isQuality(b)) - Number(isQuality(a)) || weight(b) - weight(a)
  )
})
const detailResultUuid = ref(null)
const detailHeading = ref(null)
const detailErrorPanel = ref(null)
const detailLoadError = ref(false)
const detailLoading = ref(false)
const calibrations = ref([])
const calibrationAnswer = ref('')
const calibrationEvidence = ref('')
const calibrationReason = ref('')
const calibrationSaving = ref(false)

async function saveCalibration() {
  if (!canWriteEvaluations.value) return
  calibrationSaving.value = true
  try {
    calibrations.value = await createEvaluationCalibration(
      runUuid.value,
      detail.value.uuid,
      {
        answer_verdict: calibrationAnswer.value,
        evidence_verdict: calibrationEvidence.value,
        explanation: calibrationReason.value.trim()
      }
    )
    calibrationReason.value = ''
    showSuccess(t('evaluation.calibration.saved'))
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    calibrationSaving.value = false
  }
}

const comparisonOpen = ref(false)
const comparisonLoading = ref(false)
const comparisonUuid = ref('')
const comparison = ref(null)

async function loadComparison() {
  comparisonLoading.value = true
  comparison.value = null
  try {
    comparison.value = await compareEvaluationRuns(
      runUuid.value,
      comparisonUuid.value.trim()
    )
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    comparisonLoading.value = false
  }
}
let pollTimer = null
let resultsRequestVersion = 0
let reportRequestVersion = 0
let detailRequestVersion = 0
let disposed = false

const ACTIVE_STATUSES = ['queued', 'running', 'paused']
const TERMINAL_STATUSES = ['completed', 'cancelled', 'failed']
const pollIntervalSeconds = 4

const isActive = computed(() => ACTIVE_STATUSES.includes(run.value?.status))
const isTerminal = computed(() => TERMINAL_STATUSES.includes(run.value?.status))
const isPaused = computed(() => run.value?.status === 'paused')
const canPause = computed(() =>
  ['queued', 'running'].includes(run.value?.status)
)
const headerActions = computed(() => {
  const actions = [
    {
      key: 'refresh',
      label: t('common.refresh'),
      icon: RefreshCw,
      loading: loading.value
    },
    {
      key: 'compare',
      label: t('evaluation.comparison.action'),
      icon: GitCompareArrows
    }
  ]
  if (canWriteEvaluations.value && (canPause.value || isPaused.value)) {
    const key = isPaused.value ? 'resume' : 'pause'
    actions.push({
      key,
      label: t(`evaluation.report.${key}`),
      loading: actionLoading.value
    })
  }
  return actions
})

async function selectHeaderAction(key, trigger) {
  if (key === 'refresh') return reload()
  if (key === 'pause' && canPause.value) return pauseRun()
  if (key === 'resume' && isPaused.value) return resumeRun()
  if (key === 'compare') {
    await nextTick()
    trigger?.focus()
    comparisonOpen.value = true
  }
}

const summary = computed(() => report.value?.summary || {})
const unscoredMetrics = computed(() => {
  const coverage = summary.value.coverage
  return (coverage?.expected_metrics ?? 0) - (coverage?.scored_metrics ?? 0)
})
const retryableCases = computed(() =>
  isTerminal.value ? (summary.value.retryable_cases ?? 0) : 0
)
const retryLabel = computed(() =>
  t('evaluation.report.retry', { count: n(retryableCases.value) })
)
const sameReportDay = computed(() => {
  const { started_at: start, finished_at: end } = run.value || {}
  return Boolean(
    start &&
      end &&
      formatDate(start, 'yyyy-MM-dd') === formatDate(end, 'yyyy-MM-dd')
  )
})
const reportTimes = computed(() => {
  const { started_at: start, finished_at: end } = run.value || {}
  const nowYear = formatDate(new Date(), 'yyyy')
  const allCurrentYear = [start, end]
    .filter(Boolean)
    .every((value) => formatDate(value, 'yyyy') === nowYear)
  return [
    { key: 'startedAt', value: start },
    { key: 'finishedAt', value: end }
  ]
    .filter(({ value }) => value)
    .map(({ key, value }) => {
      const repeatedDate = sameReportDay.value && key === 'finishedAt'
      const shortDate = repeatedDate ? 'HH:mm' : 'MM-dd HH:mm'
      const full = formatDate(value)
      return {
        key,
        value,
        full,
        compact:
          allCurrentYear || repeatedDate ? formatDate(value, shortDate) : full
      }
    })
})
const hasReportTimeRange = computed(() => reportTimes.value.length === 2)
const failureClusterTotal = computed(() =>
  (report.value?.failure_clusters || []).reduce(
    (total, item) => total + item.count,
    0
  )
)
const failureClusterMax = computed(() =>
  Math.max(
    0,
    ...(report.value?.failure_clusters || []).map(
      (item) => Number(item.count) || 0
    )
  )
)

function clusterLabel(code) {
  const key = `evaluation.report.clusterLabels.${typeof code === 'string' ? code.replace(/_below_threshold$/, '') : 'unknown'}`
  return t(te(key) ? key : 'evaluation.report.clusterLabels.unknown')
}

function comparisonLimitationLabel(code) {
  const key = `evaluation.comparison.limitations.${typeof code === 'string' ? code : 'unknown'}`
  return t(te(key) ? key : 'evaluation.comparison.limitations.unknown')
}

function clusterTone(code) {
  if (['answer_correctness_below_threshold', 'factual_error'].includes(code))
    return 'danger'
  if (
    [
      'citation_integrity_below_threshold',
      'evidence_verified_below_threshold',
      'missing_citation'
    ].includes(code)
  )
    return 'warning'
  return 'default'
}

function suppressionText(reason) {
  if (!reason) return ''
  const key = `evaluation.report.suppressed.${reason}`
  const text = t(key)
  return text === key ? t('evaluation.report.scoreSuppressed') : text
}

const qualityHint = computed(() => {
  const data = summary.value
  if (data.legacy_overall) return t('evaluation.report.legacyHint')
  if (data.quality_suppressed) return suppressionText(data.quality_suppressed)
  return t('evaluation.report.qualityHint')
})

const healthHint = computed(() => {
  const data = summary.value
  if (data.health_suppressed) return suppressionText(data.health_suppressed)
  return t('evaluation.report.healthHint')
})

const judgeGateText = computed(() => {
  const gate = report.value?.judge_gate
  if (!gate) return ''
  if (gate.status === 'insufficient_samples') {
    return t('evaluation.report.judgeGate.insufficientSamples', {
      count: gate.answer?.comparable_reviews ?? 0,
      min: gate.min_samples
    })
  }
  if (gate.status === 'below_threshold') {
    return t('evaluation.report.judgeGate.belowThreshold', {
      rate: formatPercent(gate.answer?.agreement_rate),
      min: formatPercent(gate.min_agreement)
    })
  }
  if (gate.status === 'ok') return t('evaluation.report.judgeGate.ok')
  return ''
})

const judgeGateClass = computed(() =>
  report.value?.judge_gate?.status === 'ok'
    ? 'text-success-700'
    : 'text-warning-700'
)

const interJudgeRate = computed(() => {
  const pair = report.value?.judge?.inter_judge
  if (!pair?.comparable_cases) return null
  return pair.answer_agree / pair.comparable_cases
})
const waitingReason = computed(() =>
  isActive.value ? run.value?.config_snapshot?.waiting?.reason : ''
)
const waitingMessage = computed(() =>
  waitingReason.value === 'EVALUATION_NODE_BUSY'
    ? t('evaluation.report.waitingBusy')
    : t('evaluation.report.waitingNode')
)
const platformVersion = computed(
  () =>
    run.value?.config_snapshot?.platform_version ||
    report.value?.provenance?.platform_version ||
    ''
)
const lensnodeVersion = computed(
  () =>
    run.value?.config_snapshot?.lensnode_agent_version ||
    report.value?.provenance?.lensnode?.agent_version ||
    ''
)

const verdictFilters = computed(() => [
  { key: 'all', label: t('evaluation.report.filterAll') },
  { key: 'true', label: t('evaluation.report.verdictPassed') },
  { key: 'false', label: t('evaluation.report.failed') },
  { key: 'null', label: t('evaluation.report.inconclusive') }
])

const RUN_STATUS_CLASSES = {
  queued: 'bg-surface-sunken text-ink-600',
  running: 'bg-primary-50 text-primary-700',
  paused: 'bg-warning-50 text-warning-700',
  cancelled: 'bg-surface-sunken text-ink-500',
  failed: 'bg-danger-50 text-danger-700',
  completed: 'bg-success-50 text-success-700'
}

function runStatusClass(status) {
  return RUN_STATUS_CLASSES[status] || RUN_STATUS_CLASSES.queued
}

function verdictClass(result) {
  if (result.passed === true) return 'bg-success-50 text-success-700'
  if (result.passed === false) return 'bg-danger-50 text-danger-700'
  if (result.verdict === 'not_run' || result.verdict === 'unjudged') {
    return 'bg-surface-sunken text-ink-600'
  }
  return 'bg-warning-50 text-warning-700'
}

function verdictLabel(result) {
  if (result.passed === true) return t('evaluation.report.verdictPassed')
  if (result.passed === false) return t('evaluation.report.failed')
  if (result.verdict === 'not_run') return t('evaluation.report.notRun')
  if (result.verdict === 'unjudged') return t('evaluation.report.unjudged')
  return t('evaluation.report.inconclusive')
}

function errorMessage(error) {
  return evaluationRequestFailureMessage(error, t)
}

function shortUuid(value) {
  return String(value || '').slice(0, 8)
}

function formatScore(value) {
  if (value === null || value === undefined || value === '') return '—'
  return Number(value).toFixed(3)
}

function scoreTrackWidth(value) {
  return `${Math.max(0, Math.min(1, Number(value) || 0)) * 100}%`
}

function formatPercent(value) {
  if (value === null || value === undefined) return '—'
  return `${Math.round(Number(value) * 100)}%`
}

function judgeStatusCount(status) {
  return Number(report.value?.judge?.statuses?.[status] ?? 0)
}

function agreementText(dimension) {
  if (!dimension || !dimension.comparable_reviews) {
    return t('evaluation.calibration.noComparable')
  }
  return `${formatPercent(dimension.agreement_rate)} (${dimension.agreed}/${dimension.comparable_reviews})`
}

function formatDuration(value) {
  if (value === null || value === undefined) return '—'
  const seconds = Number(value)
  if (!Number.isFinite(seconds)) return '—'
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`
}

function prettyJson(value) {
  try {
    return JSON.stringify(value ?? {}, null, 2)
  } catch {
    return String(value)
  }
}

function resultScore(row) {
  const scores = row?.scores || {}
  const weights = Object.values(scores).filter(
    (entry) => typeof entry?.score === 'number' && entry?.weight
  )
  if (!weights.length) return null
  const totalWeight = weights.reduce((sum, entry) => sum + entry.weight, 0)
  const weighted = weights.reduce(
    (sum, entry) => sum + entry.score * entry.weight,
    0
  )
  return totalWeight ? weighted / totalWeight : null
}

async function loadRun() {
  run.value = await getEvaluationRun(runUuid.value)
}

async function loadReport() {
  report.value = await getEvaluationReport(runUuid.value)
}

async function loadResults({ quiet = false } = {}) {
  if (quiet && (resultsLoading.value || resultsLoadError.value)) return
  const version = ++resultsRequestVersion
  resultsLoading.value = true
  if (!quiet) resultsLoadError.value = false
  try {
    const params = { page: page.value, page_size: pageSize.value }
    if (verdictFilter.value !== 'all') {
      params.passed = verdictFilter.value
    }
    if (verdictFilter.value === 'null') params.verdict = 'inconclusive'
    if (issueFilter.value) params.issue = issueFilter.value
    const data = await listEvaluationResults(runUuid.value, params)
    if (version !== resultsRequestVersion || disposed) return
    results.value = Array.isArray(data) ? data : data?.results || []
    resultsTotal.value = Array.isArray(data)
      ? data.length
      : Number(data?.count ?? results.value.length)
  } catch {
    if (version !== resultsRequestVersion || disposed) return
    if (!quiet) {
      results.value = []
      resultsTotal.value = 0
      resultsLoadError.value = true
    }
  } finally {
    if (version === resultsRequestVersion && !disposed)
      resultsLoading.value = false
  }
}

async function reload() {
  const version = ++reportRequestVersion
  loading.value = true
  reportLoadError.value = false
  try {
    await Promise.all([loadRun(), loadReport(), loadResults()])
  } catch (error) {
    if (version !== reportRequestVersion || disposed) return
    if (!report.value) reportLoadError.value = true
    else showError(errorMessage(error))
  } finally {
    if (version === reportRequestVersion && !disposed) loading.value = false
  }
}

async function retryReport() {
  const focused = reportErrorPanel.value?.contains(document.activeElement)
  const version = reportRequestVersion + 1
  await reload()
  await nextTick()
  if (
    focused &&
    version === reportRequestVersion &&
    document.activeElement === document.body
  ) {
    const target = reportLoadError.value
      ? reportErrorPanel.value?.querySelector('button')
      : reportHeading.value
    target?.focus()
  }
}

async function retryResults() {
  const focused = resultsErrorPanel.value?.contains(document.activeElement)
  const version = resultsRequestVersion + 1
  await loadResults()
  await nextTick()
  if (
    focused &&
    version === resultsRequestVersion &&
    document.activeElement === document.body
  ) {
    const target = resultsLoadError.value
      ? resultsErrorPanel.value?.querySelector('button')
      : resultsHeading.value
    target?.focus()
  }
}

function schedulePoll() {
  stopPoll()
  if (disposed || !isActive.value) return
  pollTimer = window.setTimeout(async () => {
    try {
      await Promise.all([loadRun(), loadReport(), loadResults({ quiet: true })])
    } catch {
      // Keep polling; a transient error should not stop the view.
    }
    schedulePoll()
  }, pollIntervalSeconds * 1000)
}

function stopPoll() {
  if (pollTimer) {
    window.clearTimeout(pollTimer)
    pollTimer = null
  }
}

function setVerdictFilter(key) {
  verdictFilter.value = key
  page.value = 1
  loadResults()
}

async function setIssueFilter(code) {
  issueFilter.value = issueFilter.value === code ? '' : code
  if (issueFilter.value) verdictFilter.value = 'all'
  page.value = 1
  results.value = []
  loadResults()
  await nextTick()
  resultsHeading.value?.focus()
}

function goPrev() {
  if (page.value <= 1) return
  page.value -= 1
  loadResults()
}

function goNext() {
  if (page.value * pageSize.value >= resultsTotal.value) return
  page.value += 1
  loadResults()
}

function changePageSize(value) {
  pageSize.value = Number(value) || 20
  page.value = 1
  loadResults()
}

function openResult(row) {
  detailResultUuid.value = row.uuid
  detailOpen.value = true
  detail.value = null
  calibrations.value = []
  calibrationAnswer.value = ''
  calibrationEvidence.value = ''
  calibrationReason.value = ''
  loadResult()
}

function closeResult() {
  detailRequestVersion++
  detailOpen.value = false
}

async function loadResult() {
  const version = ++detailRequestVersion
  const uuid = detailResultUuid.value
  const batch = runUuid.value
  detailLoading.value = true
  detailLoadError.value = false
  try {
    const result = await getEvaluationResult(batch, uuid)
    if (version !== detailRequestVersion || disposed) return
    detail.value = result
    const history = await getEvaluationCalibrations(batch, uuid)
    if (version === detailRequestVersion && !disposed)
      calibrations.value = history
  } catch (error) {
    if (version !== detailRequestVersion || disposed) return
    if (!detail.value) detailLoadError.value = true
    else showError(errorMessage(error))
  } finally {
    if (version === detailRequestVersion && !disposed)
      detailLoading.value = false
  }
}

async function retryResult() {
  const focused = detailErrorPanel.value?.contains(document.activeElement)
  const version = detailRequestVersion + 1
  await loadResult()
  await nextTick()
  if (
    focused &&
    version === detailRequestVersion &&
    document.activeElement === document.body
  ) {
    const target = detailLoadError.value
      ? detailErrorPanel.value?.querySelector('button')
      : detailHeading.value
    target?.focus()
  }
}

async function cancelRun(event) {
  if (!canWriteEvaluations.value) return
  const trigger = event?.currentTarget
  const restoreFocus = trigger && document.activeElement === trigger
  actionLoading.value = true
  try {
    await cancelEvaluationRun(runUuid.value)
    showSuccess(t('evaluation.report.cancelled'))
    await reload()
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    actionLoading.value = false
    await nextTick()
    if (restoreFocus && document.activeElement === document.body) {
      const target = trigger.isConnected ? trigger : reportHeading.value
      target?.focus()
    }
  }
}

async function pauseRun() {
  if (!canWriteEvaluations.value) return
  actionLoading.value = true
  try {
    await pauseEvaluationRun(runUuid.value)
    showSuccess(t('evaluation.report.paused'))
    await reload()
    schedulePoll()
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    actionLoading.value = false
  }
}

async function resumeRun() {
  if (!canWriteEvaluations.value) return
  actionLoading.value = true
  try {
    await resumeEvaluationRun(runUuid.value)
    showSuccess(t('evaluation.report.resumed'))
    page.value = 1
    await reload()
    schedulePoll()
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    actionLoading.value = false
  }
}

async function retryRun(event) {
  if (!canWriteEvaluations.value || !retryableCases.value) return
  const trigger = event?.currentTarget
  const hadFocus = trigger && document.activeElement === trigger
  actionLoading.value = true
  try {
    const { retried_cases: count } = await retryEvaluationRun(runUuid.value)
    if (count > 0) {
      showSuccess(t('evaluation.report.retried', { count: n(count) }))
      page.value = 1
      issueFilter.value = ''
      verdictFilter.value = 'all'
    } else {
      showInfo(t('evaluation.report.noCasesRetried'))
    }
    await reload()
    schedulePoll()
  } catch (error) {
    showError(errorMessage(error))
  } finally {
    actionLoading.value = false
  }
  await nextTick()
  if (hadFocus && document.activeElement === document.body) {
    const target = trigger.isConnected ? trigger : reportHeading.value
    target?.focus()
  }
}

watch(isActive, (active) => {
  if (active) schedulePoll()
  else stopPoll()
})

onMounted(async () => {
  await reload()
  schedulePoll()
})

onBeforeUnmount(() => {
  disposed = true
  stopPoll()
})
</script>

<style scoped>
.evaluation-report-heading {
  @apply flex flex-wrap items-center justify-between gap-3;
}

.evaluation-report-identity {
  @apply flex min-w-0 items-center gap-3;
  flex: 1 1 280px;
}

.evaluation-report-back {
  @apply inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-[10px] border border-line bg-surface text-ink-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
}

.evaluation-report-back:hover {
  @apply bg-surface-hover text-ink-700;
}

.evaluation-report-title {
  @apply flex flex-wrap items-center gap-2;
}

.evaluation-report-title h1 {
  font-size: 20px;
  line-height: 1.3;
}

.evaluation-report-subtitle {
  @apply flex flex-wrap gap-x-1.5 text-[13px] leading-[1.5] text-ink-500;
  overflow-wrap: anywhere;
}

.evaluation-report-subtitle time {
  white-space: nowrap;
}

.evaluation-report-times {
  display: inline-flex;
  flex-wrap: wrap;
  column-gap: inherit;
}

.evaluation-report-time-range {
  column-gap: 0;
}

.evaluation-batch-info {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 8px 16px;
}

.evaluation-batch-info dt {
  color: var(--sl-text-muted);
}

.evaluation-batch-info dd {
  margin-top: 2px;
  overflow-wrap: anywhere;
}

.evaluation-report-actions {
  @apply ml-auto flex max-w-full flex-wrap items-center justify-end gap-2;
}

.evaluation-report-more,
.evaluation-report-compact {
  display: none;
}

@media (821px <= width < 1024px) {
  .evaluation-report-heading {
    column-gap: 8px;
  }

  .evaluation-report-identity {
    flex-basis: 0;
    column-gap: 8px;
  }

  .evaluation-report-heading-terminal .evaluation-report-identity {
    flex-basis: 310px;
  }

  .evaluation-report-actions > :deep(.evaluation-report-secondary),
  .evaluation-report-regular {
    display: none;
  }

  .evaluation-report-compact {
    display: inline;
  }

  .evaluation-report-more {
    display: inline-flex;
  }

  .evaluation-report-more :deep(.row-action-trigger) {
    @apply h-9 w-9 rounded-[10px] border-line bg-surface hover:bg-surface-hover;
  }
}

.evaluation-report-heading
  .evaluation-report-actions
  > :deep([data-ui-button]) {
  height: 36px;
}

.evaluation-report-actions > :deep(.evaluation-report-icon) {
  width: 36px;
  padding: 0;
}

.evaluation-report-actions > :deep(.evaluation-report-icon svg) {
  margin: 0;
}

.evaluation-report-content {
  @apply min-w-0;
}

.evaluation-batch-live {
  display: grid;
  gap: 12px;
  margin-bottom: 12px;
}

.evaluation-batch-banner {
  --evaluation-batch-info: #2b5fa8;
  --evaluation-batch-bg: #e8f0fd;
  --evaluation-batch-line: rgb(59 120 216 / 22%);
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid var(--evaluation-batch-line);
  border-radius: 14px;
  background: var(--evaluation-batch-bg);
  color: var(--evaluation-batch-info);
  font-size: 12.5px;
  line-height: 1.55;
}

:global(:root[data-theme='dark'] .evaluation-batch-banner) {
  --evaluation-batch-info: #7fb0f5;
  --evaluation-batch-bg: rgb(127 176 245 / 14%);
  --evaluation-batch-line: rgb(127 176 245 / 22%);
}

.evaluation-batch-banner svg {
  flex: none;
  margin-top: 2px;
}

.evaluation-batch-banner strong {
  font-weight: 600;
}

.evaluation-batch-progress {
  display: block;
  width: 100%;
  height: 6px;
  appearance: none;
  overflow: hidden;
  border: 0;
  border-radius: 3px;
  background: rgb(var(--sl-bg-selected-rgb));
  color: var(--sl-accent);
  accent-color: var(--sl-accent);
}

.evaluation-batch-progress::-webkit-progress-bar {
  background: transparent;
}

.evaluation-batch-progress::-webkit-progress-value {
  border-radius: 3px;
  background: var(--sl-accent);
}

.evaluation-batch-progress::-moz-progress-bar {
  border-radius: 3px;
  background: var(--sl-accent);
}

.evaluation-report-metrics {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
}

.evaluation-report-metrics .admin-metric-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  padding: 18px 20px;
  border-radius: 16px;
  box-shadow: none;
  overflow-wrap: anywhere;
}

.evaluation-metric-label,
.evaluation-metric-detail {
  @apply font-medium;
  line-height: 1.3;
}

.evaluation-metric-label {
  @apply text-ink-500;
  font-size: 12px;
}

.evaluation-metric-detail {
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 11.5px;
}

.evaluation-report-notes {
  @apply mt-3 flex items-start gap-2 rounded-[10px] px-3.5 py-3 text-[12.5px] leading-[1.65] text-ink-700;
  background: rgb(var(--sl-bg-selected-rgb));
  overflow-wrap: anywhere;
}

.evaluation-report-breakdown {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 384px), 1fr));
  gap: 12px;
  margin-top: 12px;
}

.evaluation-breakdown-table :is(.table-head, .table-cell) {
  overflow-wrap: anywhere;
  padding-inline: 12px;
}

.evaluation-breakdown-table .table-head {
  height: 40px;
  padding-block: 4px;
  font-size: 11px;
  line-height: 1.3;
}

.evaluation-breakdown-table .table-cell {
  height: 56px;
  padding-block: 7px;
  font-size: 12.5px;
  line-height: 1.4;
  vertical-align: middle;
}

.evaluation-metric-name {
  @apply text-left font-normal;
}

.evaluation-breakdown-label {
  display: none;
}

.evaluation-results-panel {
  overflow: hidden;
  border-radius: 8px;
}

.evaluation-results-header {
  @apply flex flex-wrap items-center justify-between gap-2.5 border-b border-line px-4 py-3;
}

.evaluation-results-header h2 {
  line-height: 1.25;
}

.evaluation-results-issue {
  @apply flex items-center justify-between gap-2 border-b border-line bg-surface-sunken px-4 text-xs font-medium text-ink-700;
  overflow-wrap: anywhere;
}

.evaluation-results-issue button {
  @apply grid h-8 w-8 shrink-0 place-items-center rounded-md hover:bg-surface-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
}

.evaluation-verdict-filters {
  @apply ml-auto flex max-w-full flex-wrap gap-0.5 rounded-full p-[3px];
  background: rgb(var(--sl-bg-selected-rgb));
}

.evaluation-verdict-filters button {
  @apply inline-flex min-h-[30px] max-w-full items-center justify-center rounded-full px-3.5 text-xs font-medium text-ink-500 transition-colors hover:text-ink-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
}

.evaluation-verdict-filters button[aria-pressed='true'] {
  background: var(--evaluation-active-filter, var(--sl-brand-strong));
  color: var(--sl-on-accent);
  font-weight: 600;
}

:global(:root[data-theme='dark'] .evaluation-verdict-filters) {
  --evaluation-active-filter: var(--sl-accent);
}

.evaluation-report-metrics .admin-metric-value {
  font-size: 26px;
  font-weight: 700;
  line-height: 1;
  letter-spacing: -0.03em;
}

.evaluation-report-read-error {
  @apply flex min-w-0 flex-wrap items-center gap-3 px-4 py-6 text-sm text-danger-700;
}

.evaluation-result-content {
  @apply flex min-w-0 flex-col gap-4;
  overflow-wrap: anywhere;
}

.evaluation-result-section {
  @apply flex min-w-0 flex-col gap-2.5;
}

.evaluation-result-section > h3 {
  @apply flex items-center gap-2 font-mono text-[10px] font-semibold uppercase leading-none tracking-[0.09em] text-ink-500;
}

.evaluation-result-section > h3::after {
  content: '';
  @apply h-px flex-1 bg-line;
}

.evaluation-result-input {
  @apply rounded-lg px-3.5 py-3 text-[12.5px] leading-[1.65] text-ink-700;
  background: rgb(var(--sl-bg-selected-rgb));
}

.evaluation-result-output {
  @apply whitespace-pre-wrap rounded-[10px] border border-line bg-surface px-3.5 py-2.5 font-sans text-[13.5px] leading-[1.8] text-ink-700;
}

.evaluation-result-verdict-items,
.evaluation-result-issues {
  @apply flex min-w-0 flex-wrap items-center gap-2;
}

.evaluation-result-scores {
  @apply grid gap-[11px];
}

.evaluation-result-score-row {
  @apply grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-2 gap-y-[5px] text-xs font-medium text-ink-700;
}

.evaluation-result-score-row dd > span:first-child {
  @apply font-mono tabular-nums text-ink-500;
}

.evaluation-result-score-row .evaluation-score-track {
  @apply col-span-2;
}

.evaluation-result-score-row
  .evaluation-score-track[data-failed='true']
  > span {
  @apply bg-danger;
}

.evaluation-result-metrics {
  @apply grid grid-cols-[110px_minmax(0,1fr)] items-baseline gap-x-3 gap-y-[9px] text-xs text-ink-500;
}

.evaluation-result-metrics dd {
  @apply text-[12.5px] tabular-nums text-ink-900;
}

.evaluation-result-raw {
  @apply text-xs text-ink-500;
}

.evaluation-result-raw pre {
  @apply mt-2 max-h-72 overflow-auto rounded-lg bg-surface-sunken p-3 text-ink-700;
}

.evaluation-score-cell {
  @apply flex items-center gap-2;
}

.evaluation-score-track,
.evaluation-cluster-track {
  @apply block overflow-hidden rounded-full bg-surface-sunken;
}

.evaluation-score-track {
  @apply h-1.5 min-w-3 flex-1;
}

.evaluation-score-track > span,
.evaluation-cluster-track > span {
  @apply block h-full rounded-full bg-primary-500;
}

.evaluation-clusters {
  display: grid;
  gap: 11px;
  padding: 16px;
}

.evaluation-cluster-panel {
  --evaluation-cluster-warning: #c27a0a;
  --evaluation-cluster-danger: #d4503f;
  border-radius: 18px;
}

:global(:root[data-theme='dark'] .evaluation-cluster-panel) {
  --evaluation-cluster-warning: #efb04c;
  --evaluation-cluster-danger: #f2806f;
}

.evaluation-cluster-header {
  padding: 12px 16px;
}

.evaluation-cluster-header h2 {
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.012em;
}

.evaluation-cluster-header p {
  font-size: 11.5px;
  line-height: 1.4;
}

.evaluation-cluster-filter {
  @apply flex w-full min-w-0 flex-col justify-center rounded text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
}

.evaluation-cluster-filter:is(:hover, [aria-pressed='true'])
  .evaluation-cluster-line {
  color: var(--sl-brand-strong);
}

.evaluation-cluster-line {
  @apply flex w-full items-center justify-between gap-2 text-ink-700;
  min-height: 16.5px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.375;
  overflow-wrap: anywhere;
}

.evaluation-cluster-line > span:first-child {
  min-width: 0;
}

.evaluation-cluster-track {
  @apply h-1.5 w-full;
  margin-top: 5px;
  background: rgb(var(--sl-bg-selected-rgb));
}

.evaluation-cluster-track > span {
  background: var(--sl-accent);
}

.evaluation-cluster-track[data-tone='warning'] > span {
  background: var(--evaluation-cluster-warning);
}

.evaluation-cluster-track[data-tone='danger'] > span {
  background: var(--evaluation-cluster-danger);
}

.table-head {
  @apply border-b border-line px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide text-ink-500;
}

.table-cell {
  @apply px-4 py-3 align-top text-sm text-ink-700;
}

.evaluation-verdict-column {
  width: 90px;
}

.evaluation-result-value-column {
  width: 70px;
}

.evaluation-result-action-column {
  width: 70px;
}

.evaluation-results-table :is(.table-head, .table-cell) {
  @apply px-2 xl:px-3.5;
  overflow-wrap: anywhere;
}

.evaluation-results-table .table-head {
  height: 40px;
  padding-block: 4px;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: normal;
  text-transform: none;
}

.evaluation-results-table .table-cell {
  @apply h-14 py-2 align-middle;
}

.evaluation-result-case {
  @apply text-left font-normal;
}

.evaluation-results-table .evaluation-result-verdict {
  height: 22px;
  padding: 0 10px;
  border-radius: 6px;
  line-height: 1;
}

.evaluation-result-label,
.evaluation-result-chevron {
  display: none;
}

.evaluation-result-open {
  @apply min-h-8 rounded-md px-1 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500;
}

@media (max-width: 1100px) {
  .evaluation-report-metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 820px) {
  .evaluation-report-heading {
    row-gap: 6px;
  }

  .evaluation-report-heading-retry
    .evaluation-report-actions
    > :deep(.evaluation-report-secondary) {
    display: none;
  }

  .evaluation-report-heading-retry .evaluation-report-more {
    display: inline-flex;
  }

  .evaluation-report-heading-retry
    .evaluation-report-more
    :deep(.row-action-trigger) {
    @apply h-10 w-10 rounded-[10px] border-line bg-surface hover:bg-surface-hover;
  }

  .evaluation-report-identity {
    flex-wrap: wrap;
    gap: 10px 0;
  }

  .evaluation-report-back {
    @apply relative justify-start rounded-none border-0 bg-transparent;
    /* Keep a 44px hit area around the prototype's 30px button. */
    margin-block: -7px;
    margin-inline-start: -4px;
    padding-inline-start: 11px;
  }

  .evaluation-report-back::before {
    @apply pointer-events-none absolute w-[30px] rounded-[10px] border border-line-strong bg-surface;
    content: '';
    inset-block: 7px;
    inset-inline-start: 4px;
  }

  .evaluation-report-back:hover {
    @apply bg-transparent;
  }

  .evaluation-report-back:hover::before {
    @apply bg-surface-hover;
  }

  .evaluation-report-back svg {
    position: relative;
  }

  .evaluation-report-subtitle {
    column-gap: 4px;
    margin-top: 2px;
    font-size: 12.5px;
  }

  .evaluation-report-title h1 {
    font-size: 17px;
  }

  .evaluation-report-actions {
    @apply w-full justify-start;
  }

  .evaluation-report-heading
    .evaluation-report-actions
    > :deep([data-ui-button]) {
    height: 40px;
  }

  .evaluation-report-actions > :deep(.evaluation-report-primary) {
    flex: 1 1 auto;
  }

  .evaluation-cluster-header,
  .evaluation-clusters {
    padding: 12px;
  }

  .evaluation-report-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .evaluation-report-metrics .admin-metric-card {
    padding: 12px;
    border-radius: 18px;
    box-shadow:
      0 1px 2px rgb(23 24 28 / 3%),
      0 4px 16px rgb(23 24 28 / 4%);
  }

  :global([data-theme='dark'] .evaluation-report-metrics .admin-metric-card) {
    box-shadow:
      0 1px 2px rgb(0 0 0 / 30%),
      0 4px 16px rgb(0 0 0 / 18%);
  }

  .evaluation-report-metrics .admin-metric-value {
    font-size: 21px;
  }

  .evaluation-report-breakdown {
    grid-template-columns: minmax(0, 1fr);
  }

  .evaluation-breakdown-table,
  .evaluation-breakdown-table tbody,
  .evaluation-breakdown-table tr {
    display: block;
  }

  .evaluation-breakdown-table colgroup {
    display: none;
  }

  .evaluation-breakdown-table thead {
    @apply sr-only;
  }

  .evaluation-breakdown-table tbody tr {
    padding: 12px 14px;
  }

  .evaluation-breakdown-table .table-cell {
    height: auto;
    padding: 3px 0;
  }

  .evaluation-breakdown-table td.table-cell {
    display: grid;
    grid-template-columns: 76px minmax(0, 1fr);
    align-items: baseline;
    gap: 10px;
  }

  .evaluation-breakdown-table .evaluation-metric-name {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0 6px;
    padding-bottom: 6px;
  }

  .evaluation-breakdown-label {
    @apply block text-[11px] font-medium leading-normal text-ink-500;
  }

  .evaluation-metric-score {
    max-width: 150px;
  }

  .evaluation-results-table,
  .evaluation-results-table tbody {
    display: block;
  }

  .evaluation-results-table colgroup {
    display: none;
  }

  .evaluation-results-table thead {
    @apply sr-only;
  }

  .evaluation-results-header {
    padding-inline: 12px;
  }

  .evaluation-results-table tbody tr {
    position: relative;
    display: block;
    padding: 12px 14px;
  }

  .evaluation-results-table tbody tr .table-cell {
    display: grid;
    grid-template-columns: 76px minmax(0, 1fr);
    align-items: baseline;
    justify-items: start;
    gap: 10px;
    height: auto;
    padding: 3px 0;
    font-size: 12.5px;
    line-height: 1.4;
  }

  .evaluation-results-table tbody tr .evaluation-result-case {
    display: block;
    padding: 3px 24px 6px 0;
  }

  .evaluation-results-table tbody tr .evaluation-result-score {
    font-size: 11.5px;
  }

  .evaluation-result-label {
    @apply block text-[11px] font-medium leading-normal text-ink-500;
  }

  .evaluation-results-table .evaluation-result-verdict {
    height: 20px;
    padding-inline: 9px;
    font-size: 11px;
  }

  .evaluation-results-table tbody tr .evaluation-result-timing {
    display: none;
  }

  .evaluation-results-table tbody tr .evaluation-result-action {
    display: block;
    padding: 0;
  }

  .evaluation-result-open {
    @apply absolute inset-0 flex items-center justify-end px-3.5;
    outline-offset: -3px;
  }

  .evaluation-result-action-label {
    @apply sr-only;
  }

  .evaluation-result-chevron {
    @apply block text-ink-500;
  }

  .evaluation-result-output {
    @apply px-3 py-[9px] text-sm leading-[1.8];
  }

  .evaluation-result-metrics {
    grid-template-columns: 88px minmax(0, 1fr);
  }
}

@media (821px <= width < 1024px) and (pointer: coarse) {
  .evaluation-report-heading {
    row-gap: 4px;
  }
}

@media (max-width: 820px), (pointer: coarse) {
  .evaluation-report-back {
    min-width: 44px;
    min-height: 44px;
  }

  .evaluation-report-heading
    .evaluation-report-actions
    > :deep([data-ui-button]) {
    min-width: 44px;
    min-height: 44px;
  }
}

@media (pointer: coarse) {
  .evaluation-verdict-filters button,
  .evaluation-result-open {
    min-width: 44px;
    min-height: 44px;
  }

  .evaluation-cluster-filter,
  .evaluation-results-issue button {
    min-width: 44px;
    min-height: 44px;
  }

  .evaluation-report-more :deep(.row-action-trigger) {
    min-width: 44px;
    min-height: 44px;
  }
}

.eval-status {
  @apply inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium;
}
</style>
