const MAX_FALLBACK_MODELS = 3

function readFallbackOrder(row) {
  const config = row?.config || {}
  const refs = config.fallback_model_uuids ?? config.fallback_model_uuid
  if (Array.isArray(refs)) return [...refs]
  return typeof refs === 'string' && refs ? [refs] : []
}

function eligibleFallbacks(primary, models, catalogHasVision) {
  const graph = new Map(models.map((model) => [model.uuid, model]))
  const explicitVision = (model) => {
    const value = model.config?.supports_vision ?? model.config?.vision
    return typeof value === 'boolean' ? value : undefined
  }
  const checked = new Map()
  function createsCycle(id, path = new Set()) {
    if (id === primary.uuid) return true
    if (path.has(id)) return true
    if (checked.has(id)) return checked.get(id)
    path.add(id)
    const cyclic = readFallbackOrder(graph.get(id)).some((ref) =>
      createsCycle(ref, path)
    )
    path.delete(id)
    checked.set(id, cyclic)
    return cyclic
  }
  const needsVision =
    primary.is_active && (explicitVision(primary) ?? catalogHasVision(primary))
  return models.filter(
    (model) =>
      model.uuid &&
      model.is_active &&
      model.model_type === 'llm' &&
      !createsCycle(model.uuid) &&
      (!needsVision || explicitVision(model) !== false)
  )
}

function moveFallback(order, index, direction) {
  const target = index + direction
  if (
    index < 0 ||
    index >= order.length ||
    target < 0 ||
    target >= order.length
  )
    return order
  const next = [...order]
  ;[next[index], next[target]] = [next[target], next[index]]
  return next
}

export {
  MAX_FALLBACK_MODELS,
  eligibleFallbacks,
  moveFallback,
  readFallbackOrder
}
