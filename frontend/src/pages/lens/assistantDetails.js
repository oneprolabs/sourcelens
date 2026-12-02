function bindingItem(binding, name) {
  if (!binding || typeof binding !== 'object') return null
  return {
    name: name || '',
    enabled: binding.enabled !== false
  }
}

const MODEL_FIELDS = new Set([
  'agent_model_ref',
  'decision_model_ref',
  'multimodal_model_ref'
])

export function assistantVisibility(visibility = 'private') {
  return ['private', 'tenant', 'public'].includes(visibility)
    ? visibility
    : 'unknown'
}

export function assistantVisibilityLabel(visibility, t) {
  const key = assistantVisibility(visibility)
  return t(
    key === 'unknown' ? 'common.status.unknown' : `lensAdmin.visibility.${key}`
  )
}

export function assistantManagementIssue(issue, t) {
  const { code, field } = issue || {}
  const prefix = 'lensAdmin.managementChecks'
  if (code === 'node_unavailable' && field === 'lensnode') {
    return { label: t(`${prefix}.node_unavailable`), action: 'runtime' }
  }
  if (
    (code === 'model_missing' || code === 'model_unavailable') &&
    MODEL_FIELDS.has(field)
  ) {
    return {
      label: t(`${prefix}.${code}`, { slot: t(`${prefix}.${field}`) }),
      action: field === 'agent_model_ref' ? 'runtime' : 'replace-model'
    }
  }
  return { label: t(`${prefix}.unknownIssue`), action: '' }
}

/** Normalize assistant data for read-only detail views. */
export function buildAssistantDetail(assistant = {}) {
  const skills = (assistant.skill_bindings || [])
    .map((binding) =>
      bindingItem(binding, binding?.skill_name || binding?.skill?.name)
    )
    .filter(Boolean)

  const mcps = (assistant.mcp_bindings || [])
    .map((binding) =>
      bindingItem(
        binding,
        binding?.mcp_name || binding?.mcp_server?.name || binding?.mcp?.name
      )
    )
    .filter(Boolean)

  const plugins = (assistant.plugin_bindings || [])
    .map((binding) => bindingItem(binding, binding?.connection_name))
    .filter(Boolean)

  const grants = assistant.access_grants || []
  const authorizedUsers = grants
    .filter((grant) => grant?.type === 'user')
    .map((grant) => ({
      id: grant.id,
      username: grant.username || grant.name || '',
      email: grant.email || ''
    }))
  const authorizedGroups = grants
    .filter((grant) => grant?.type === 'group')
    .map((grant) => ({
      id: grant.id,
      name: grant.name || ''
    }))

  return {
    plugins,
    skills,
    mcps,
    authorizedUsers,
    authorizedGroups
  }
}

/** Keep list and detail labels aligned with explicit datasource bindings. */
export function assistantDataMode() {
  return 'selected'
}
