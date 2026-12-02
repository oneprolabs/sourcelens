const MODEL_ERROR_KEYS = {
  EMPTY_AGENT_RESPONSE: 'errorModelEmptyResponse',
  MODEL_EMPTY_RESPONSE: 'errorModelEmptyResponse',
  MODEL_TOOL_PROTOCOL_ERROR: 'errorModelProtocol',
  CONTEXT_COMPACTION_FAILED: 'errorModelCompactionFailed',
  MODEL_TIMEOUT: 'errorModelTimeout',
  MODEL_QUOTA_EXCEEDED: 'errorModelQuotaExceeded',
  MODEL_AUTHENTICATION_ERROR: 'errorModelAuthentication',
  MODEL_PERMISSION_DENIED: 'errorModelPermissionDenied',
  MODEL_RATE_LIMITED: 'errorModelRateLimited',
  MODEL_INVALID_REQUEST: 'errorModelInvalidRequest',
  MODEL_NOT_FOUND: 'errorModelNotFound',
  MODEL_UNAVAILABLE: 'errorModelUnavailable',
  MODEL_STREAM_ERROR: 'errorModelStream'
}

export function modelErrorMessage(code, t) {
  const [prefix] = String(code || '')
    .trim()
    .toUpperCase()
    .split(':', 1)
  const key = MODEL_ERROR_KEYS[prefix]
  return key ? t(`lens.chat.${key}`) : ''
}
