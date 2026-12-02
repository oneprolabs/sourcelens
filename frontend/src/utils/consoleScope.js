export function consoleScopeHeaders(
  pathname = globalThis.location?.pathname,
  storage = globalThis.sessionStorage
) {
  try {
    const delegation = JSON.parse(
      storage?.getItem('tenant_delegation') || 'null'
    )
    if (delegation?.delegation_id)
      return { 'X-Delegation-ID': delegation.delegation_id }
  } catch {
    storage?.removeItem?.('tenant_delegation')
  }
  if (
    pathname?.startsWith('/management/') &&
    !pathname.startsWith('/management/platform/')
  ) {
    return { 'X-Console-Scope': 'tenant' }
  }
  return {}
}
