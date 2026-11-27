export function safeLoginTarget(target) {
  if (
    typeof target !== 'string' ||
    !target.startsWith('/') ||
    target.startsWith('//')
  )
    return null
  try {
    const decoded = decodeURIComponent(target.split(/[?#]/, 1)[0])
    if (
      decoded.startsWith('//') ||
      decoded.includes('\\') ||
      [...decoded].some(
        (char) => char.charCodeAt(0) < 32 || char.charCodeAt(0) === 127
      )
    )
      return null
    const url = new URL(target, 'https://sourcelens.invalid')
    const path = new URL(decoded, 'https://sourcelens.invalid').pathname
    if (
      url.origin !== 'https://sourcelens.invalid' ||
      /^\/(login|reset-password|accept-invitation)(\/|$)/i.test(path)
    )
      return null
    return target
  } catch {
    return null
  }
}

export function expiredLoginUrl(target) {
  const query = new URLSearchParams({ expired: '1' })
  const safeTarget = safeLoginTarget(target)
  if (safeTarget) query.set('next', safeTarget)
  return `/login?${query}`
}
