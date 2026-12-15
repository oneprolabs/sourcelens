export function canManageTenantModels(user, delegation) {
  return user?.tenant_role === 'tenant_admin' && delegation?.mode !== 'readonly'
}

export function modelSetupErrorKey(code, user, delegation) {
  const normalized = String(code || '')
    .trim()
    .toUpperCase()
  const admin = canManageTenantModels(user, delegation)
  if (normalized.includes('SMART_COLLABORATION_MODEL_NOT_CONFIGURED')) {
    return admin ? 'lens.modelSetup.admin' : 'lens.modelSetup.member'
  }
  if (
    normalized === 'AGENT_MODEL_REF IS REQUIRED FOR DEEP AGENTS' ||
    normalized === 'ACP_MODEL_REQUIRED'
  ) {
    return admin
      ? 'lens.modelSetup.assistantAdmin'
      : 'lens.modelSetup.assistantMember'
  }
  return ''
}
