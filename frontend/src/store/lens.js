import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import {
  getSystemHealth,
  listAssistants,
  listDataSources,
  listGlobalSettings,
  listLensNodes,
  listMcpServers,
  listSkills
} from '@/api/lens'

export const useLensStore = defineStore('lens', () => {
  const assistants = ref([])
  const dataSources = ref([])
  const lensnodes = ref([])
  const skills = ref([])
  const mcps = ref([])
  const globalSettings = ref([])
  const systemHealth = ref([])
  const loading = ref(false)
  const error = ref('')

  let workspaceEntry = null

  // Share a single authorized list with the route Home just selected.
  function stageWorkspaceEntry(user, delegation, slug, assistants) {
    const entry = { user, delegation, slug, assistants }
    workspaceEntry = entry
    return () => {
      if (workspaceEntry === entry) workspaceEntry = null
    }
  }

  function takeWorkspaceEntry(user, delegation, slug) {
    const entry = workspaceEntry
    workspaceEntry = null
    if (
      entry &&
      entry.user === user &&
      entry.delegation === delegation &&
      entry.slug === slug
    ) {
      return entry.assistants
    }
    return null
  }

  const activeAssistants = computed(() =>
    assistants.value.filter(
      (assistant) =>
        assistant.status === 'active' && assistant.is_enabled !== false
    )
  )

  async function loadAssistants() {
    loading.value = true
    error.value = ''
    try {
      assistants.value = await listAssistants()
      return assistants.value
    } catch (err) {
      error.value = 'Failed to load Lens assistants.'
      throw err
    } finally {
      loading.value = false
    }
  }

  async function loadAdminResources() {
    loading.value = true
    error.value = ''
    try {
      const [
        assistantList,
        nodes,
        sources,
        skillList,
        mcpList,
        settings,
        health
      ] = await Promise.all([
        listAssistants(),
        listLensNodes(),
        listDataSources(),
        listSkills(),
        listMcpServers(),
        listGlobalSettings(),
        getSystemHealth()
      ])
      assistants.value = assistantList
      lensnodes.value = nodes
      dataSources.value = sources
      skills.value = skillList
      mcps.value = mcpList
      globalSettings.value = settings
      systemHealth.value = health
      return {
        assistants: assistantList,
        lensnodes: nodes,
        dataSources: sources,
        skills: skillList,
        mcps: mcpList,
        globalSettings: settings,
        systemHealth: health
      }
    } catch (err) {
      error.value = 'Failed to load Lens admin resources.'
      throw err
    } finally {
      loading.value = false
    }
  }

  return {
    activeAssistants,
    assistants,
    dataSources,
    error,
    globalSettings,
    loading,
    loadAdminResources,
    stageWorkspaceEntry,
    takeWorkspaceEntry,
    loadAssistants,
    lensnodes,
    mcps,
    skills,
    systemHealth
  }
})
