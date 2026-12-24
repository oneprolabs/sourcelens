import { useI18n } from 'vue-i18n'

import {
  resolveRuntimeDescription,
  resolveRuntimeLabel
} from '../utils/runtimePluginDisplay'

export function useRuntimeLabels() {
  const { t, te } = useI18n()

  function translate(key, fallback) {
    const path = `lensAdmin.runtimePlugins.${key}`
    return key && te(path) ? t(path) : fallback
  }

  function runtimeLabel(runtime) {
    return resolveRuntimeLabel(runtime, translate)
  }

  function runtimeDescription(runtime) {
    return resolveRuntimeDescription(runtime, translate)
  }

  return {
    runtimeLabel,
    runtimeDescription,
    connectionLabel: (row) => row.built_in ? runtimeLabel(row) : row.name
  }
}
