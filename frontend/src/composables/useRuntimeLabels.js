import { useI18n } from 'vue-i18n'

export function useRuntimeLabels() {
  const { t, te } = useI18n()

  function translate(key, fallback) {
    const path = `lensAdmin.runtimePlugins.${key}`
    return key && te(path) ? t(path) : fallback
  }

  function runtimeLabel(runtime) {
    return translate(
      runtime.runtime_label_key || runtime.label_key,
      runtime.runtime_label || runtime.label || runtime.runtime_id
    )
  }

  function runtimeDescription(runtime) {
    return translate(
      runtime.runtime_description_key || runtime.description_key,
      runtime.runtime_description || runtime.description || ''
    )
  }

  return {
    runtimeLabel,
    runtimeDescription,
    connectionLabel: (row) => row.built_in ? runtimeLabel(row) : row.name
  }
}
