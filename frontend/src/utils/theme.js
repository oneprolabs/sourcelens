export const THEME_MODES = ['light', 'dark', 'system', 'scheduled']

export const normalizeThemeMode = (value) =>
  THEME_MODES.includes(value) ? value : 'system'

export const isManagementPath = (pathname) => {
  if (typeof pathname !== 'string') return false
  const path = pathname.split(/[?#]/, 1)[0]
  return path === '/management' || path.startsWith('/management/')
}

export const requiresLightManagementTheme = (pathname) => {
  if (!isManagementPath(pathname)) return false
  const path = pathname.split(/[?#]/, 1)[0]
  return (
    path !== '/management/platform' &&
    !path.startsWith('/management/platform/') &&
    path !== '/management/overview' &&
    path !== '/management/setup' &&
    path !== '/management/tenant' &&
    path !== '/management/api-keys' &&
    path !== '/management/users' &&
    path !== '/management/groups' &&
    path !== '/management/lens/assistants' &&
    path !== '/management/lens/runs' &&
    path !== '/management/lens/shares' &&
    path !== '/management/lens/environment-variables' &&
    path !== '/management/lens/datasources' &&
    path !== '/management/lens/evaluation' &&
    !/^\/management\/lens\/evaluation\/(datasets|runs)\/[^/]+\/?$/.test(path) &&
    path !== '/management/lens/resources/connections' &&
    path !== '/management/lens/resources/marketplace' &&
    path !== '/management/llm/stats' &&
    path !== '/management/llm/usage' &&
    path !== '/management/llm/config' &&
    path !== '/management/alerts/rules' &&
    path !== '/management/alerts/events' &&
    path !== '/management/alerts/messages' &&
    path !== '/management/notifier/channels'
  )
}

export const resolveTheme = (mode, now, systemPrefersDark) => {
  const normalizedMode = normalizeThemeMode(mode)

  if (normalizedMode === 'scheduled') {
    const hour = now.getHours()
    return hour >= 20 || hour < 7 ? 'dark' : 'light'
  }
  if (normalizedMode === 'system') {
    return systemPrefersDark ? 'dark' : 'light'
  }

  return normalizedMode
}

export const getNextThemeBoundary = (now) => {
  const boundary = new Date(now)
  const hour = now.getHours()

  if (hour < 7) {
    boundary.setHours(7, 0, 0, 0)
  } else if (hour < 20) {
    boundary.setHours(20, 0, 0, 0)
  } else {
    boundary.setDate(boundary.getDate() + 1)
    boundary.setHours(7, 0, 0, 0)
  }

  return boundary
}
