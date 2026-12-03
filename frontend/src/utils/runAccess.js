import { consoleScopeHeaders } from './consoleScope.js'

export function isRunAccessDenied(error) {
  return [401, 403, 404].includes(error?.response?.status ?? error?.status)
}

export function runStreamHeaders(
  tokenStorage = globalThis.localStorage,
  delegationStorage = globalThis.sessionStorage
) {
  const headers = { Accept: 'text/event-stream' }
  const token = tokenStorage?.getItem('access_token')
  if (token) headers.Authorization = `Bearer ${token}`
  Object.assign(headers, consoleScopeHeaders(undefined, delegationStorage))
  return headers
}
