/**
 * API Response Utilities
 *
 * Handles the unified response format from backend:
 * {
 *   "code": 0,
 *   "message": "success",
 *   "data": { ... }
 * }
 */

/**
 * Extract data from unified API response format
 * @param {Object} response - Axios response object
 * @returns {any} - The actual data from response
 */
export function extractResponseData(response) {
  // Handle unified response format: { code, message, data }
  if (
    response.data &&
    typeof response.data === 'object' &&
    'data' in response.data
  ) {
    return response.data.data
  }

  // Fallback to direct response data
  return response.data
}

/**
 * Read raw failure details for matching against known codes or validation rules.
 * Callers must translate a known failure or use an operation-specific fallback.
 */
export function readApiErrorDetail(error) {
  const payload = error?.response?.data
  const details = payload?.data ?? payload
  if (typeof details === 'string') return details

  const candidates = [
    details?.detail?.code,
    details?.error?.code,
    details?.error_code,
    payload?.error_code,
    details?.detail,
    details?.error,
    details?.code,
    details?.non_field_errors,
    ...Object.values(details || {}).filter(Array.isArray),
    payload?.code,
    details?.message,
    payload?.message
  ]
  for (const candidate of candidates) {
    const value = Array.isArray(candidate) ? candidate[0] : candidate
    if (typeof value?.code === 'string') return value.code
    if (typeof value === 'string' && value && value !== 'failed') return value
  }
  return ''
}

/**
 * Check if API response indicates success
 * @param {Object} response - Axios response object
 * @returns {boolean} - Whether the response indicates success
 */
export function isApiSuccess(response) {
  // HTTP status check
  if (response.status < 200 || response.status >= 300) {
    return false
  }

  // Unified response format check
  if (
    response.data &&
    typeof response.data === 'object' &&
    'code' in response.data
  ) {
    return response.data.code === 0
  }

  return true
}
