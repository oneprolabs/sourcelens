import { readApiErrorDetail } from './api.js'

const LENSNODE_ERROR_KEYS = {
  ASSISTANT_ARCHIVED: 'assistantArchived',
  ASSISTANT_DISABLED: 'assistantDisabled',
  LENSNODE_REQUIRED: 'required',
  ACP_RUNTIME_UNAVAILABLE: 'acpUnavailable',
  RUNTIME_UNAVAILABLE: 'runtimeUnavailable',
  RUNTIME_CONNECTION_UNAVAILABLE: 'runtimeConnectionUnavailable',
  ACP_RUNTIME_FAILED: 'acpFailed',
  ACP_ATTACHMENTS_UNSUPPORTED: 'acpAttachmentsUnsupported',
  ACP_MODEL_REQUIRED: 'acpModelRequired',
  ACP_SUBSCRIPTION_UNAVAILABLE: 'acpSubscriptionUnavailable',
  ACP_SUBSCRIPTION_MODEL_UNAVAILABLE: 'acpSubscriptionModelUnavailable',
  ACP_SUBSCRIPTION_SCOPE: 'acpSubscriptionScope',
  ACP_SUBSCRIPTION_LOGIN_REQUIRED: 'acpSubscriptionLoginRequired',
  ACP_RESUME_UNSUPPORTED: 'acpResumeUnsupported',
  LENSNODE_UNAVAILABLE: 'offline',
  LENSNODE_OFFLINE: 'offline',
  LENSNODE_NOT_APPROVED: 'notApproved',
  LENSNODE_TOKEN_REVOKED: 'tokenRevoked',
  LENSNODE_DRAINING: 'draining',
  LENSNODE_TASK_UNAVAILABLE: 'taskUnavailable',
  LENSNODE_DIR_UNAVAILABLE: 'directoryUnavailable',
  LENSNODE_RESULT_TIMEOUT: 'resultTimeout',
  LENS_CHANNEL_LAYER_UNAVAILABLE: 'channelUnavailable',
  GENERAL_CHAT_SKILL_REQUIRED: 'skillRequired',
  ENVIRONMENT_NOT_BOUND: 'skillEnvironmentRequired',
  ENVIRONMENT_REFERENCE_MISSING: 'skillEnvironmentRequired',
  DOCUMENT_ATTACHMENTS_UNSUPPORTED_BY_LENSNODE: 'documentUnsupported',
  DOCUMENT_ATTACHMENT_STATE_UNAVAILABLE: 'documentStateUnavailable',
  DOCUMENT_ATTACHMENT_UNAVAILABLE: 'documentUnavailable',
  ATTACHMENT_UNREADABLE: 'attachmentUnreadable',
  DATASOURCE_CONVERSION_TYPE_REQUIRED: 'datasourceConversionTypeRequired',
  DATASOURCE_CONVERSION_NOT_SUPPORTED: 'datasourceConversionNotSupported',
  LENS_SOURCE_RESOURCE_LIMIT_EXCEEDED: 'datasourceResourceLimit',
  LENS_SOURCE_GIT_LAYOUT_MIGRATION_REQUIRED: 'datasourceGitLayoutMigration',
  LENS_SOURCE_SYNC_TIMEOUT: 'datasourceSyncTimeout',
  LENS_SOURCE_CREDENTIAL_INVALID: 'datasourceCredentialInvalid',
  LENS_SOURCE_CONFIG_INVALID: 'datasourceConfigInvalid',
  LENS_SOURCE_TARGET_PATH_INVALID: 'datasourceTargetPathInvalid',
  LENS_SOURCE_TARGET_PATH_REQUIRED: 'datasourceTargetPathRequired',
  DATASOURCE_SYNC_ORPHANED: 'datasourceSyncOrphaned',
  DATASOURCE_QUEUE_TIMEOUT: 'datasourceQueueTimeout',
  DATASOURCE_NOT_FOUND: 'datasourceNotFound',
  DATASOURCE_DISABLED: 'datasourceDisabled',
  DATASOURCE_SYNC_NOT_SUPPORTED: 'datasourceSyncNotSupported',
  DATASOURCE_UPLOAD_LINK_INVALID: 'datasourceUploadLinkInvalid',
  DATASOURCE_UPLOAD_ORPHANED: 'datasourceUploadOrphaned',
  DATASOURCE_UPLOAD_TIMEOUT: 'datasourceUploadTimeout',
  DATASOURCE_UPLOAD_FAILED: 'datasourceUploadFailed',
  DATASOURCE_UPLOAD_FILENAME_INVALID: 'datasourceUploadFilenameInvalid',
  DATASOURCE_UPLOAD_FILE_TYPE_UNSUPPORTED: 'datasourceUploadTypeUnsupported',
  DATASOURCE_UPLOAD_SESSION_NOT_FOUND: 'datasourceUploadInterrupted',
  DATASOURCE_UPLOAD_OFFSET_INVALID: 'datasourceUploadInterrupted',
  DATASOURCE_UPLOAD_SIZE_MISMATCH: 'datasourceUploadInterrupted',
  DATASOURCE_UPLOAD_ALREADY_COMPLETED: 'datasourceUploadAlreadyCompleted',
  DATASOURCE_UPLOAD_CONTENT_INVALID: 'datasourceUploadContentInvalid',
  DATASOURCE_UPLOAD_TOO_LARGE: 'datasourceUploadTooLarge',
  DATASOURCE_UPLOAD_FILE_LIMIT: 'datasourceUploadFileLimit',
  DATASOURCE_UPLOAD_SIZE_LIMIT: 'datasourceUploadSizeLimit',
  DATASOURCE_UPLOAD_FILE_EXISTS: 'datasourceUploadFileExists',
  DATASOURCE_UPLOAD_FILE_REQUIRED: 'datasourceUploadRequired',
  DATASOURCE_UPLOAD_ARCHIVE_INVALID: 'datasourceUploadArchiveInvalid',
  DATASOURCE_UPLOAD_ARCHIVE_PATH_INVALID: 'datasourceUploadArchivePathInvalid',
  DATASOURCE_UPLOAD_NOT_SUPPORTED: 'datasourceUploadNotSupported',
  DATASOURCE_CONVERSION_ORPHANED: 'datasourceConversionOrphaned',
  DATASOURCE_CONVERSION_FAILED: 'datasourceConversionFailed',
  DATASOURCE_CONVERSION_TIMEOUT: 'datasourceConversionTimeout',
  CONNECTION_IN_USE: 'connectionInUse'
}

const DATASOURCE_UNAVAILABLE_PREFIX = 'DATASOURCE_UNAVAILABLE'
const DATASOURCE_TARGET_UNAVAILABLE_PREFIX = 'DATASOURCE_TARGET_UNAVAILABLE'

export function lensRequestErrorCode(error) {
  return (
    readApiErrorDetail(error) ||
    (typeof error?.message === 'string' ? error.message : '')
  )
}

export function lensNodeErrorMessage(code, t) {
  const raw = String(code || '').trim()
  const normalized = raw.toUpperCase()
  if (/^SKILL_ENVIRONMENT_REQUIRED(?::|$)/.test(normalized)) {
    return t('lensNodeErrors.skillEnvironmentRequired')
  }
  if (
    /^(?:MCP_ENVIRONMENT_REQUIRED(?::|$)|MISSING MCP ENVIRONMENT VARIABLE:)/.test(
      normalized
    )
  ) {
    return t('lensNodeErrors.mcpEnvironmentRequired')
  }
  if (
    normalized === DATASOURCE_UNAVAILABLE_PREFIX ||
    normalized.startsWith(`${DATASOURCE_UNAVAILABLE_PREFIX}:`)
  ) {
    return raw.slice(DATASOURCE_UNAVAILABLE_PREFIX.length + 1).trim()
      ? t('lensNodeErrors.datasourceUnavailable')
      : t('lensNodeErrors.datasourceUploadRequired')
  }
  if (
    normalized === DATASOURCE_TARGET_UNAVAILABLE_PREFIX ||
    normalized.startsWith(`${DATASOURCE_TARGET_UNAVAILABLE_PREFIX}:`)
  ) {
    return t('lensNodeErrors.datasourceUploadRequired')
  }
  const key = Object.hasOwn(LENSNODE_ERROR_KEYS, normalized)
    ? LENSNODE_ERROR_KEYS[normalized]
    : undefined
  return key ? t(`lensNodeErrors.${key}`) : ''
}
