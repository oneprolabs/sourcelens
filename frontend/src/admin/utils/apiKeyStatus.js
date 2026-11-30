const API_KEY_STATUS_KEYS = new Map([
  ['active', 'apiKeyActive'],
  ['disabled', 'apiKeyDisabled'],
  ['revoked', 'apiKeyRevoked'],
  ['expired', 'apiKeyExpired']
])

export function publicApiKeyStatus(status) {
  return API_KEY_STATUS_KEYS.has(status) ? status : 'unknown'
}

export function apiKeyStatusLabel(status, t) {
  const key = API_KEY_STATUS_KEYS.get(status)
  return key ? t(`management.${key}`) : t('common.status.unknown')
}
