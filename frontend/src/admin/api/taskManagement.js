/**
 * API for agentcore-task: task executions list, stats, retrieve, sync, config.
 * Base path: /v1/tasks/
 */
import api from '@/api/index'
import { extractResponseData } from '@/utils/api'
import { managementApi } from './management'

export const taskManagementApi = {
  getExecutions(params = {}) {
    return api.get('/v1/tasks/executions/', { params })
  },

  async getFilterOptions() {
    let options
    try {
      options = extractResponseData(
        await api.get('/v1/tasks/executions/filter-options/')
      )
    } catch (error) {
      if (error.response?.status !== 404) throw error
      options = { modules: [], task_names: [] }
    }

    const { modules, task_names, owners } = options ?? {}
    if (
      ![modules, task_names].every(
        (values) =>
          Array.isArray(values) &&
          values.every((value) => typeof value === 'string')
      ) ||
      (owners !== undefined &&
        !(
          Array.isArray(owners) &&
          owners.every(
            (owner) =>
              Number.isSafeInteger(owner?.id) &&
              owner.id > 0 &&
              typeof owner.username === 'string'
          )
        ))
    ) {
      throw new Error('Invalid task filter options')
    }

    if (owners !== undefined) {
      return {
        modules,
        task_names,
        owners: owners.map(({ id, username }) => ({
          id,
          label: username || String(id)
        }))
      }
    }

    // An older backend has no historical owner options yet.
    const users = await managementApi
      .getAllUsers({ compact: 'true' })
      .catch(() => undefined)
    return {
      modules,
      task_names,
      owners: users?.map(({ id, display_name, username }) => ({
        id,
        label: display_name || username || String(id)
      }))
    }
  },

  getExecution(id, params = {}) {
    const query = { my_tasks: 'false', ...params }
    return api.get(`/v1/tasks/executions/${id}/`, { params: query })
  },

  syncExecution(id) {
    return api.post(`/v1/tasks/executions/${id}/sync/`, null, {
      params: { my_tasks: 'false' }
    })
  },

  getStats(params = {}) {
    return api.get('/v1/tasks/executions/stats/', { params })
  },

  getConfig() {
    return api.get('/v1/tasks/config/')
  },

  updateConfig(data) {
    return api.patch('/v1/tasks/config/', data)
  }
}
