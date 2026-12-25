export function runtimeLabelSource(runtime = {}) {
  return {
    key: runtime.runtime_label_key || runtime.label_key || '',
    fallback: runtime.runtime_label || runtime.label || runtime.runtime_id || ''
  }
}

export function runtimeDescriptionSource(runtime = {}) {
  return {
    key: runtime.runtime_description_key || runtime.description_key || '',
    fallback: runtime.runtime_description || runtime.description || ''
  }
}

export function resolveRuntimeLabel(runtime = {}, translate) {
  const { key, fallback } = runtimeLabelSource(runtime)
  return key && translate ? translate(key, fallback) : fallback
}

export function resolveRuntimeDescription(runtime = {}, translate) {
  const { key, fallback } = runtimeDescriptionSource(runtime)
  return key && translate ? translate(key, fallback) : fallback
}
