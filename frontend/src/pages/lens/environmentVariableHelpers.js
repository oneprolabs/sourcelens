export function environmentSetCounts(rows) {
  return {
    all: rows.length,
    enabled: rows.filter((row) => row.enabled).length,
    unused: rows.filter((row) => !row.usages?.length).length,
    disabled: rows.filter((row) => !row.enabled).length
  }
}

export function filterEnvironmentSets(rows, status, search) {
  const query = search.trim().toLowerCase()
  return rows.filter((row) => {
    if (status === 'enabled' && !row.enabled) return false
    if (status === 'disabled' && row.enabled) return false
    if (status === 'unused' && row.usages?.length) return false
    return [row.name, row.description, ...(row.keys || [])]
      .filter(Boolean)
      .join(' ')
      .toLowerCase()
      .includes(query)
  })
}

export function environmentAssistantCount(row) {
  return new Set(
    (row.usages || []).map((usage) => usage.assistant_uuid).filter(Boolean)
  ).size
}

export function environmentUsagesByAssistant(usages) {
  const assistants = new Map()
  for (const usage of usages) {
    if (!usage.assistant_uuid) continue
    if (!assistants.has(usage.assistant_uuid)) {
      assistants.set(usage.assistant_uuid, {
        assistantUuid: usage.assistant_uuid,
        assistantName: usage.assistant_name,
        resources: []
      })
    }
    const resources = assistants.get(usage.assistant_uuid).resources
    if (usage.resource_name && !resources.includes(usage.resource_name)) {
      resources.push(usage.resource_name)
    }
  }
  return [...assistants.values()]
}

export function environmentSetPayload(form, mode) {
  const values = form.values.map((item) => ({
    key: item.key.trim(),
    value: item.value
  }))
  const metadata = {
    name: form.name.trim(),
    description: form.description.trim(),
    enabled: !!form.enabled
  }
  if (mode === 'create') return { ...metadata, values }
  const present = new Set(values.map((item) => item.key))
  return {
    ...metadata,
    value_updates: values.filter((_, index) => form.values[index].modified),
    removed_keys: form.originalKeys.filter((key) => !present.has(key)),
    expected_updated_at: form.updatedAt
  }
}
