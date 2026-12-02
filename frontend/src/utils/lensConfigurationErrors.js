const ENVIRONMENT_ERROR_KEYS = [
  [/^ENVIRONMENT_VARIABLE_SET_IN_USE$/, 'setInUse'],
  [/^MCP server is still bound to assistants\.$/, 'mcpInUse'],
  [
    /^The selected environment variable set is unavailable\.$/,
    'setUnavailable'
  ],
  [
    /^(Add values for the required environment variables for |(?:SKILL|MCP)_ENVIRONMENT_REQUIRED(?:$|:))/,
    'requiredValues'
  ],
  [
    /^Environment values must be declared by the (?:Skill|MCP server):/,
    'undeclaredValues'
  ],
  [
    /^(Declare every referenced MCP environment variable:|Official MCP secrets must use declared environment references\.)/,
    'declareReferences'
  ],
  [
    /^The environment variable set name must be 160 characters or fewer\.$/,
    'setNameTooLong'
  ],
  [
    /^(?:Each environment variable|Each entry must include a variable name|Environment variables must|Environment variable (?:names|values) must|The value for |"[^"]+" is not a valid environment variable name)/,
    'invalidValues'
  ]
]

function findEnvironmentErrorKey(value, depth = 0) {
  if (typeof value === 'string') {
    return ENVIRONMENT_ERROR_KEYS.find(([pattern]) => pattern.test(value))?.[1]
  }
  if (!value || typeof value !== 'object' || depth >= 6) return undefined
  for (const child of Object.values(value)) {
    const match = findEnvironmentErrorKey(child, depth + 1)
    if (match) return match
  }
}

export function lensConfigurationErrorMessage(error, t, fallback) {
  const key = findEnvironmentErrorKey(error?.response?.data)
  return key ? t(`lensAdmin.environmentErrors.${key}`) : fallback
}
