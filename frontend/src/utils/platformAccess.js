export const FEATURE_DEFINITIONS = [
  {
    key: 'workspace',
    labelKey: 'platforms.workspace',
    defaultPath: '/dashboard',
    matchers: ['/dashboard', '/settings']
  },
  {
    key: 'admin_console',
    labelKey: 'platforms.adminConsole',
    defaultPath: '/management/users',
    matchers: [
      '/management',
      '/lens/admin',
      '/llm',
      '/task-management',
      '/notifier'
    ]
  },
  {
    key: 'run_evaluations',
    labelKey: 'platforms.runEvaluations',
    defaultPath: '/management/lens/evaluation',
    matchers: ['/management/lens/evaluation']
  }
]

const ADMIN_RETURN_PATH_KEY = 'sourcelens.adminReturnPath'

export function saveAdminReturnPath(path) {
  if (!path || !path.startsWith('/')) return
  window.sessionStorage.setItem(ADMIN_RETURN_PATH_KEY, path)
}

export function getAdminReturnPath() {
  const path = window.sessionStorage.getItem(ADMIN_RETURN_PATH_KEY)
  return path && path.startsWith('/') ? path : '/'
}

export function consumeAdminReturnPath() {
  const path = getAdminReturnPath()
  window.sessionStorage.removeItem(ADMIN_RETURN_PATH_KEY)
  return path
}

export const FEATURE_KEY_SET = new Set(
  FEATURE_DEFINITIONS.map((item) => item.key)
)

const FEATURE_MAP = new Map(FEATURE_DEFINITIONS.map((item) => [item.key, item]))

const FEATURE_ALIASES = {
  management: 'admin_console',
  llm_console: 'admin_console',
  task_management_console: 'admin_console',
  notification_console: 'admin_console'
}

export function isAdminUser(user) {
  return !!(user?.is_staff || user?.is_superuser)
}

export function isPlatformAdmin(user) {
  return user?.platform_role === 'super_admin' || !!user?.is_superuser
}

export function getManagementEntry(user) {
  return isPlatformAdmin(user)
    ? '/management/platform/overview'
    : '/management/overview'
}

export function canManageTenantAutomations(user, delegation) {
  if (isPlatformAdmin(user) && delegation?.delegation_id) {
    return Date.parse(delegation.expires_at) > Date.now()
  }
  return !!user?.tenant_admin_access
}

export function getProtectedRouteRedirect(user, meta, delegation = null) {
  const platformAdmin = isPlatformAdmin(user)
  if (meta.console === 'platform' && !platformAdmin) return '/403'
  if (meta.console === 'tenant') {
    if (platformAdmin) {
      if (delegation?.delegation_id) {
        if (!(Date.parse(delegation.expires_at) > Date.now()))
          return '/management/platform/tenants'
        if (meta.tenantIdentityOnly) return '/management/lens/assistants'
      } else if (!user?.tenant_admin_access) {
        return '/management/platform/tenants'
      }
    } else if (!hasFeature(user, 'admin_console')) {
      return '/403'
    }
  }

  if (
    (meta.tenantAdminOnly && !canManageTenantAutomations(user, delegation)) ||
    (meta.requiredFeature && !hasFeature(user, meta.requiredFeature)) ||
    !hasPermission(user, meta.requiredPermission) ||
    !hasAnyPermission(user, meta.requiredAnyPermission)
  ) {
    return '/403'
  }
  return null
}

export function normalizeFeatureKeys(values) {
  if (!Array.isArray(values)) return []

  const seen = new Set()
  return FEATURE_DEFINITIONS.map((item) => item.key).filter((key) => {
    const matches = values.some((value) => {
      const normalized = FEATURE_ALIASES[value] || value
      return normalized === key
    })
    return matches && !seen.has(key) && seen.add(key)
  })
}

export function normalizePlatformKey(value) {
  const normalized = FEATURE_ALIASES[value] || value
  return FEATURE_KEY_SET.has(normalized) ? normalized : ''
}

export function getAccessProfile(user) {
  return (
    user?.access_profile || {
      visible_features: [],
      available_platforms: [],
      preferred_platform: '',
      landing_path: '/dashboard'
    }
  )
}

export function hasFeature(user, featureKey) {
  const normalizedFeatureKey = FEATURE_ALIASES[featureKey] || featureKey

  if (normalizedFeatureKey === 'workspace') {
    return !!user
  }

  const visibleFeatures = normalizeFeatureKeys(
    getAccessProfile(user).visible_features
  )
  if (normalizedFeatureKey === 'run_evaluations') {
    return (
      isAdminUser(user) ||
      isPlatformAdmin(user) ||
      user?.tenant_role === 'tenant_admin' ||
      visibleFeatures.includes(normalizedFeatureKey)
    )
  }
  if (normalizedFeatureKey === 'admin_console') {
    return (
      isAdminUser(user) ||
      isPlatformAdmin(user) ||
      user?.tenant_role === 'tenant_admin' ||
      visibleFeatures.includes(normalizedFeatureKey)
    )
  }
  return visibleFeatures.includes(normalizedFeatureKey)
}

export function hasPermission(user, permission) {
  if (
    !permission ||
    (permission === 'lens.run_evaluations' &&
      (isAdminUser(user) ||
        isPlatformAdmin(user) ||
        user?.tenant_role === 'tenant_admin'))
  )
    return true
  const permissions = Array.isArray(user?.permissions) ? user.permissions : []
  return permissions.includes(permission)
}

export function hasAnyPermission(user, permissions) {
  if (!Array.isArray(permissions) || permissions.length === 0) return true
  return permissions.some((permission) => hasPermission(user, permission))
}

export function getAvailablePlatforms(user, t) {
  if (!user) return []

  return FEATURE_DEFINITIONS.filter((item) => hasFeature(user, item.key)).map(
    (item) => ({
      key: item.key,
      label: t ? t(item.labelKey) : item.key,
      defaultPath: item.defaultPath
    })
  )
}

export function getLandingPath(user) {
  if (!user) return '/dashboard'
  // All authenticated users land on the assistant-centric home, which
  // resolves a default assistant and enters its chat (or shows the
  // no-assistant guide). This unifies admin and regular-user landing.
  return '/'
}

export function getCurrentPlatformKey(path) {
  const matched = FEATURE_DEFINITIONS.flatMap((item) =>
    item.matchers
      .filter((matcher) => path.startsWith(matcher))
      .map((matcher) => ({ item, matcher }))
  ).sort((a, b) => b.matcher.length - a.matcher.length)[0]?.item
  return matched?.key || 'workspace'
}

export function getPlatformByKey(platformKey, t) {
  const definition = FEATURE_MAP.get(platformKey)
  if (!definition) return null
  return {
    key: definition.key,
    label: t ? t(definition.labelKey) : definition.key,
    defaultPath: definition.defaultPath
  }
}
