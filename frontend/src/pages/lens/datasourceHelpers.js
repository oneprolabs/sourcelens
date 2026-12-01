/**
 * Pure datasource helpers extracted from DataSources.vue.
 *
 * Every function here depends only on its arguments (no refs, no i18n, no
 * component state), so it can be shared between the page and its drawer
 * sub-components.
 */

import {
  lensNodeErrorMessage,
  lensRequestErrorCode
} from '../../utils/lensNodeErrors.js'
import { failureCode } from '../../utils/runFailureMessages.js'
import { EMPTY_VALUE } from './adminHelpers.js'

export function isFileUploadDatasource(datasource) {
  return (
    datasource?.source_type === 'upload' ||
    datasource?.source_type === 'plugin:file_upload' ||
    (datasource?.source_type === 'managed_workspace' &&
      datasource?.plugin_key === 'file_upload')
  )
}

export function datasourceUploadErrorMessage(error, fallback, t) {
  const message = lensRequestErrorCode(error)
  const code = failureCode(message)
  if (code === 'DATASOURCE_DISABLED')
    return t('lensAdmin.messages.uploadPaused')
  return (
    lensNodeErrorMessage(message, t) ||
    lensNodeErrorMessage(code, t) ||
    fallback
  )
}

export function datasourceOperationErrorMessage(error, fallback, t) {
  const message = lensRequestErrorCode(error)
  const code = failureCode(message)
  if (code === 'DATASOURCE_DISABLED')
    return t('lensAdmin.knowledgeBulk.reasons.disabled')
  if (code === 'DATASOURCE_SYNC_IN_PROGRESS')
    return t('lensAdmin.knowledgeBulk.reasons.running')
  return (
    lensNodeErrorMessage(message, t) ||
    lensNodeErrorMessage(code, t) ||
    fallback
  )
}

const DATASOURCE_OPERATION_KEYS = new Map([
  ['sync', 'taskTypeSync'],
  ['conversion', 'taskTypeConversion'],
  ['upload', 'taskTypeUpload']
])

export function datasourceOperationLabel(operation, t) {
  const key = DATASOURCE_OPERATION_KEYS.get(operation)
  return key
    ? t(`lensAdmin.datasourceDetail.details.${key}`)
    : t('lensAdmin.detail.datasourceOperation')
}

export function datasourceOperationProgress(operation, t) {
  const progress = operation.last_progress || {}
  if (Number.isFinite(progress.progress_percent)) {
    return `${Math.round(progress.progress_percent)}%`
  }
  if (
    Number.isFinite(progress.progress_current) &&
    Number.isFinite(progress.progress_total) &&
    progress.progress_total > 0
  ) {
    return `${progress.progress_current}/${progress.progress_total}`
  }
  if (operation.phase === 'starting') {
    return t('lensAdmin.detail.datasourceStarting')
  }
  if (operation.phase === 'receiving') {
    return t('lensAdmin.detail.datasourceReceiving')
  }
  if (operation.phase === 'running') return t('common.status.running')
  return t('lensAdmin.detail.notReported')
}

export function datasourceTaskTriggerLabel(trigger, t) {
  if (!trigger || trigger === 'system' || trigger === 'initial') {
    return t('lensAdmin.datasourceDetail.details.triggerSystem')
  }
  if (trigger === 'manual') {
    return t('lensAdmin.datasourceDetail.details.triggerManual')
  }
  if (trigger === 'periodic' || trigger === 'scheduled') {
    return t('lensAdmin.datasourceDetail.details.triggerScheduled')
  }
  if (trigger === 'retry') {
    return t('lensAdmin.datasourceDetail.details.triggerRetry')
  }
  return t('common.status.unknown')
}

const DATASOURCE_AVAILABILITY = new Set(['available', 'unavailable', 'error'])

export function datasourceAvailabilityStatus(value) {
  return DATASOURCE_AVAILABILITY.has(value) ? value : 'unknown'
}

const ACCESS_FAILURE_KEYS = new Map([
  ['CONNECTION_DISABLED', 'connections.validationConnectionPaused'],
  ['SECRET_VERSION_DISABLED', 'connections.validationCredentialUnavailable'],
  ['SECRET_MATERIAL_DISABLED', 'connections.validationCredentialUnavailable'],
  ['SECRET_UNAVAILABLE', 'connections.validationCredentialUnavailable'],
  ['FEISHU_ACCESS_DENIED', 'datasourceWizard.feishuResourcesInaccessible'],
  [
    'FEISHU_RESOURCE_ACCESS_DENIED',
    'datasourceWizard.feishuResourcesInaccessible'
  ]
])

const REPOSITORY_FAILURE_KEYS = new Map([
  ['NOT_FOUND', 'notFound'],
  ['ACCESS_DENIED', 'accessDenied'],
  ['RATE_LIMITED', 'rateLimited'],
  ['REQUEST_FAILED', 'requestFailed']
])

export function datasourceAccessMessage(payload, plugin, t, fallback = '') {
  const data = payload?.data ?? payload
  const provider = { github: 'GitHub', gitlab: 'GitLab' }
  const repositoryPlugin = Object.hasOwn(provider, plugin)
  const defaultMessage = fallback || t('lensAdmin.connections.validationFailed')
  const translate = (value) => {
    const code = failureCode(value)
    const key = ACCESS_FAILURE_KEYS.get(code)
    if (key) return t(`lensAdmin.${key}`)
    const nodeMessage =
      lensNodeErrorMessage(
        typeof value === 'string' ? value : value?.code,
        t
      ) || lensNodeErrorMessage(code, t)
    if (nodeMessage) return nodeMessage
    if (!repositoryPlugin) return ''
    const prefix = `${plugin.toUpperCase()}_`
    const repositoryKey = code.startsWith(prefix)
      ? REPOSITORY_FAILURE_KEYS.get(code.slice(prefix.length))
      : [
            'PROJECT IS OUTSIDE CONNECTION SCOPE',
            'REPOSITORY IS OUTSIDE CONNECTION SCOPE'
          ].includes(code)
        ? 'outsideScope'
        : /^(?:REPOSITORY (?:IS REQUIRED|MUST BE|MUST USE)|GITLAB PROJECT URL IS INVALID)/.test(
              code
            )
          ? 'invalidRepository'
          : ''
    return repositoryKey
      ? t(`lensAdmin.datasourceWizard.githubErrors.${repositoryKey}`, {
          provider: provider[plugin]
        })
      : ''
  }
  const failures = Array.isArray(data?.resources)
    ? data.resources.filter((item) => item?.accessible === false)
    : []
  if (failures.length) {
    return [
      ...new Set(
        failures.map((item) => translate(item.error) || defaultMessage)
      )
    ].join('\n')
  }
  return (
    [
      data?.error_code,
      payload?.error_code,
      data?.detail,
      data?.error,
      data?.code,
      data?.message,
      data
    ]
      .map(translate)
      .find(Boolean) || defaultMessage
  )
}

export function verifiedRepositoryPreviews(result) {
  return Array.isArray(result?.resources)
    ? result.resources.filter((item) => item?.accessible === true)
    : []
}

export function datasourceCheckMessage(result, kind, t) {
  const pathCheck = kind === 'path'
  const group = pathCheck ? 'pathStatus' : 'connectionStatus'
  for (const code of [result.message_code, result.code, result.message]) {
    if (typeof code !== 'string') continue
    if (/^[a-z0-9_]+$/i.test(code)) {
      const key = `lensAdmin.datasourceWizard.${group}.${code}`
      const message = t(key, {}, { missingWarn: false, fallbackWarn: false })
      if (message !== key) return message
    }
    const message = lensNodeErrorMessage(code, t)
    if (message) return message
  }
  if (!pathCheck) return t('lensAdmin.connections.validationFailed')
  return result.status === 'available'
    ? t('lensAdmin.datasourceWizard.pathStatus.available')
    : t('lensAdmin.datasourceWizard.pathCheckFailed')
}

export function formatDocIds(docIds) {
  if (Array.isArray(docIds)) {
    return docIds.join(', ')
  }
  return docIds || EMPTY_VALUE
}

export function dataSourceRepository(row) {
  const config = row.config || {}
  const datasourceConfig = row.datasource_config || {}
  const resources = Array.isArray(datasourceConfig.repositories)
    ? datasourceConfig.repositories
    : Array.isArray(datasourceConfig.projects)
      ? datasourceConfig.projects
      : []
  const firstResource = resources[0]
  if (
    row.source_type === 'git' ||
    datasourceConfig.repository ||
    datasourceConfig.project ||
    firstResource
  ) {
    return (
      datasourceConfig.repository ||
      datasourceConfig.project ||
      firstResource ||
      config.organization_url ||
      config.repo_url ||
      EMPTY_VALUE
    )
  }
  return (
    datasourceConfig.resource_urls?.[0] ||
    config.folder_url ||
    config.folder_token ||
    config.document_url ||
    EMPTY_VALUE
  )
}

export function dataSourceRepositoryUrl(row, connectionEndpoint = '') {
  const resource = dataSourceRepository(row)
  if (resource === EMPTY_VALUE || /^[a-z][a-z\d+.-]*:\/\//i.test(resource)) {
    return resource
  }
  if (!row.plugin_key || !connectionEndpoint) {
    return resource
  }
  return `${String(connectionEndpoint).replace(/\/$/, '')}/${resource.replace(
    /^\//,
    ''
  )}`
}

export function dataSourceRepositories(row) {
  const datasourceConfig = row?.datasource_config || {}
  const pluginResources = Array.isArray(datasourceConfig.repositories)
    ? datasourceConfig.repositories
    : Array.isArray(datasourceConfig.projects)
      ? datasourceConfig.projects
      : []
  if (pluginResources.length) {
    return pluginResources.map((resource) =>
      typeof resource === 'string'
        ? {
            name: resource,
            path: resource,
            branch: datasourceConfig.branch || ''
          }
        : resource
    )
  }
  const repositories = row?.config?.repositories
  return Array.isArray(repositories) ? repositories : []
}

export function isOrganizationDataSource(row) {
  return dataSourceRepositories(row).length > 1
}

export function dataSourceBranch(row) {
  if (row.source_type === 'git') {
    return row.datasource_config?.branch || row.config?.branch || 'main'
  }
  return EMPTY_VALUE
}

export function syncTagClass(status) {
  const classes = {
    success: 'border-success-200 bg-success-50 text-success-700',
    failed: 'border-danger-200 bg-danger-50 text-danger-700',
    running: 'border-warning-200 bg-warning-50 text-warning-700',
    not_synced: 'border-line bg-surface-sunken text-ink-600',
    disabled: 'border-line bg-surface-sunken text-ink-500',
    available: 'border-success-200 bg-success-50 text-success-700',
    unavailable: 'border-warning-200 bg-warning-50 text-warning-700',
    error: 'border-danger-200 bg-danger-50 text-danger-700',
    unknown: 'border-line bg-surface-sunken text-ink-500',
    policy: 'border-primary-200 bg-primary-50 text-primary-700'
  }
  return classes[status] || classes.not_synced
}

export function formatDataSourcePolicyLine(syncPolicy) {
  if (syncPolicy?.mode === 'manual') return 'Manual'
  if (syncPolicy?.mode === 'crontab') {
    const cron = syncPolicy.cron || EMPTY_VALUE
    const timezone = syncPolicy.timezone || 'UTC'
    return `Crontab: ${cron} - ${timezone}`
  }
  const interval = syncPolicy?.interval_seconds || 86400
  return `Interval: ${interval}s`
}

export function isDataSourceSyncing(row) {
  return Boolean(row?.current_sync?.task_id)
}

export function isDataSourceEnabled(row) {
  return row?.status !== 'disabled'
}

const FAILED_UPLOAD_STATUSES = new Set(['FAILURE', 'REVOKED', 'CANCELLING'])

export function latestUploadTasksByFilename(tasks) {
  const latestFiles = new Map()
  const deletedNames = new Set()
  ;(Array.isArray(tasks) ? tasks : []).forEach((task) => {
    const metadata = task?.metadata || {}
    const name = metadata.filename
    if (!name || latestFiles.has(name) || deletedNames.has(name)) return
    // Tasks arrive newest first: the first task per filename is the latest
    // version. A deleted latest version means the file is gone, so never
    // fall back to an older upload of the same name.
    if (metadata.deleted) {
      deletedNames.add(name)
      return
    }
    // A deduplicated re-upload stored nothing: keep the row (and processing
    // state) of the upload that actually put the file on disk.
    if (metadata.duplicate) return
    // A failed upload stored nothing; fall back to the previous version that
    // actually stored a file. The is_latest_version flag goes stale after a
    // deduplicated retry, so rely on ordering instead.
    if (FAILED_UPLOAD_STATUSES.has(String(task?.status || '').toUpperCase())) {
      return
    }
    latestFiles.set(name, task)
  })
  return latestFiles
}

export function dataSourcePolicyLabel(row, t) {
  if (
    ['upload', 'managed_workspace'].includes(row?.source_type) ||
    row?.plugin_key === 'file_upload'
  ) {
    return t('lensAdmin.knowledgeList.manual')
  }
  const policy = row?.sync_policy || {}
  if (policy.mode === 'manual') return t('lensAdmin.knowledgeList.manual')
  if (policy.mode === 'crontab')
    return `${policy.cron || EMPTY_VALUE} · ${policy.timezone || 'UTC'}`
  const seconds = Number(policy.interval_seconds ?? 86400)
  if (!Number.isFinite(seconds) || seconds <= 0) return EMPTY_VALUE
  return t('lensAdmin.table.intervalSeconds', { seconds })
}

export function dataSourceCardPolicyLabel(row, t) {
  const policy = row?.sync_policy || {}
  if (
    ['upload', 'managed_workspace'].includes(row?.source_type) ||
    row?.plugin_key === 'file_upload'
  ) {
    return dataSourcePolicyLabel(row, t)
  }
  if (
    policy.mode === 'crontab' &&
    policy.cron === '0 2 * * *' &&
    policy.timezone === 'Asia/Shanghai'
  ) {
    return t('lensAdmin.knowledgeBulk.presets.daily')
  }
  if (!policy.mode || policy.mode === 'interval') {
    const seconds = Number(policy.interval_seconds ?? 86400)
    if (seconds === 3600) return t('lensAdmin.knowledgeBulk.presets.hourly')
    if (seconds === 21600) return t('lensAdmin.knowledgeBulk.presets.sixHourly')
    if (seconds === 86400) return t('lensAdmin.knowledgeList.every24Hours')
  }
  return dataSourcePolicyLabel(row, t)
}

export function dataSourceProgressPercent(row) {
  if (!isDataSourceSyncing(row)) return null
  const raw = row?.current_sync?.progress_percent
  if (
    (typeof raw !== 'number' && typeof raw !== 'string') ||
    (typeof raw === 'string' && !raw.trim())
  )
    return null
  const value = Number(raw)
  if (!Number.isFinite(value) || value < 0 || value > 100) return null
  return Math.round(value)
}

export function dataSourceStorageLabel(row, t) {
  const usage = row?.storage_usage
  if (
    !usage ||
    usage.status !== 'complete' ||
    usage.total_bytes == null ||
    usage.total_bytes === ''
  ) {
    return t('lensAdmin.datasourceDetail.storage.notMeasured')
  }
  const bytes = Number(usage.total_bytes)
  if (!Number.isFinite(bytes) || bytes < 0)
    return t('lensAdmin.datasourceDetail.storage.notMeasured')
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let size = bytes
  let unit = 'B'
  for (const candidate of units) {
    size /= 1024
    unit = candidate
    if (size < 1024 || candidate === 'TB') break
  }
  return `${size.toFixed(size >= 10 ? 0 : 1)} ${unit}`
}
