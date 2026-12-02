import {
  datasourceConversionNotices,
  datasourceSyncNotices,
  datasourceTaskFailureMessage,
  datasourceTaskKind,
  taskProgressMessage
} from '../../utils/taskFailureMessages.js'

/** Describe task results without inventing missing counters or failure causes. */
export function dataSourceTaskOutcome(task) {
  const status = String(task?.status || '').toUpperCase()
  if (status === 'FAILURE') return 'failed'
  if (status === 'REVOKED') return 'cancelled'
  if (status === 'CANCELLING') return 'cancelling'
  if (status === 'RETRY') return 'retrying'
  if (status === 'STARTED') return 'running'
  if (status !== 'SUCCESS') return 'pending'
  const metadata = task?.metadata || {}
  const summary = metadata.sync_summary || {}
  const conversion = metadata.conversion_summary || {}
  return summary.partial_success ||
    Number(summary.failed) > 0 ||
    Number(conversion.failed) > 0
    ? 'partial'
    : 'completed'
}

export function dataSourceTaskSummary(task, t) {
  const metadata = task?.metadata || {}
  const isConversion = datasourceTaskKind(task) === 'conversion'
  const summary = isConversion
    ? metadata.conversion_summary || {}
    : metadata.sync_summary || {}
  const counts = ['changed', 'deleted', 'converted', 'skipped', 'failed']
    .filter(
      (key) =>
        summary[key] != null &&
        Number.isFinite(Number(summary[key])) &&
        Number(summary[key]) >= 0
    )
    .map((key) =>
      t(
        `lensAdmin.datasourceDetail.timeline.${key === 'failed' ? 'failedCount' : key}`,
        { count: Number(summary[key]) }
      )
    )
  const failure = datasourceTaskFailureMessage(task, t)
  const progress = failure || taskProgressMessage(task, t)
  const notices = failure
    ? []
    : isConversion
      ? datasourceConversionNotices(summary, t)
      : datasourceSyncNotices(summary, t)
  return [...new Set([...counts, progress, ...notices])]
    .filter(Boolean)
    .join(' · ')
}
