import { formatLLMConfigLabel } from './adminHelpers.js'

export function runtimeModelSummary(row, models, t) {
  const modelRows = Array.isArray(models) ? models : []
  const label = (key) => t(`lensAdmin.runtimeConnections.${key}`)
  if (row.model_source === 'instance_managed') {
    const chosen = (row.subscription_models || []).find(
      ({ id }) => id === row.subscription_model_id
    )
    const hasChosen = Boolean(row.subscription_model_id)
    const warning =
      row.subscription_status && row.subscription_status !== 'authorized'
        ? t(
            `lensAdmin.assistantRuntime.subscriptionStatus.${row.subscription_status}`
          )
        : ''
    return {
      label:
        chosen?.name ||
        row.subscription_model_id ||
        label('subscriptionDefaultModel'),
      scope: label(
        hasChosen ? 'subscriptionModelChosen' : 'subscriptionDefaultModel'
      ),
      source: label('subscriptionSource'),
      warning
    }
  }
  if (row.default_model_ref) {
    const configured = modelRows.find(
      ({ uuid }) => uuid === row.default_model_ref
    )
    return {
      label: configured
        ? formatLLMConfigLabel(configured)
        : label('configuredModel'),
      scope: label('connectionDefaultModel'),
      source: label('platformSource'),
      warning: ''
    }
  }
  const tenantDefault =
    modelRows.find((model) => model.is_default) || modelRows[0]
  return {
    label: tenantDefault
      ? formatLLMConfigLabel(tenantDefault)
      : label('noGatewayModel'),
    scope: label('tenantDefaultModel'),
    source: label('platformSource'),
    warning: ''
  }
}

export function runtimeConnectionFlowSummary(rows, models) {
  const connections = Array.isArray(rows) ? rows : []
  const modelRows = Array.isArray(models) ? models : []
  const tenantDefault =
    modelRows.find((model) => model.is_default) || modelRows[0]
  return {
    connectionCount: connections.length,
    enabledConnectionCount: connections.filter((row) => row.enabled).length,
    builtInCount: connections.filter((row) => row.built_in).length,
    assistantCount: connections.reduce(
      (total, row) => total + (Number(row.assistant_count) || 0),
      0
    ),
    modelCount: modelRows.length,
    defaultModelLabel: tenantDefault ? formatLLMConfigLabel(tenantDefault) : ''
  }
}
