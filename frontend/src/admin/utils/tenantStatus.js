const TENANT_STATUS_KEYS = new Map([
  ['active', 'tenantActive'],
  ['pending', 'tenantPending'],
  ['suspended', 'tenantSuspended']
])

export function publicTenantStatus(status) {
  return TENANT_STATUS_KEYS.has(status) ? status : 'unknown'
}

export function tenantStatusLabel(status, t) {
  const key = TENANT_STATUS_KEYS.get(status)
  return key ? t(`management.${key}`) : t('common.status.unknown')
}
