const KNOWN_REASONS = {
  'lensAdmin.enablement': ['configuration', 'archived', 'unchanged'],
  'lensAdmin.deletion': [
    'active_work',
    'evaluation_data',
    'collaboration_reference',
    'automation_reference',
    'foreign_history'
  ],
  'management.memberDelete.reasons': [
    'self',
    'platform_identity',
    'active_work',
    'foreign_history'
  ],
  'management.apiKeyBulk': ['never_expires', 'expired', 'revoked', 'unchanged']
}

export function operationSkipMessage(reason, scope, t) {
  return t(
    KNOWN_REASONS[scope].includes(reason)
      ? `${scope}.${reason}`
      : 'common.operationSkipped'
  )
}
