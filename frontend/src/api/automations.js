import api from '@/api'

const root = '/lens/admin/automation-tasks/'

const unwrap = ({ data }) => data.data ?? data

export async function listAutomationTasks(params) {
  return unwrap(await api.get(root, { params }))
}

export async function getAutomationCatalog() {
  return unwrap(await api.get(`${root}catalog/`))
}

export async function optimizeAutomationInstruction(draft, signal) {
  return unwrap(
    await api.post(`${root}optimize-instruction/`, draft, {
      signal,
      timeout: 100_000
    })
  )
}

export async function saveAutomationTask(uuid, configuration) {
  return unwrap(
    uuid
      ? await api.patch(`${root}${uuid}/`, configuration)
      : await api.post(root, configuration)
  )
}

export async function setAutomationsEnabled(taskUuids, enabled) {
  return unwrap(
    await api.post(`${root}bulk-enabled/`, { task_uuids: taskUuids, enabled })
  )
}

export async function getAutomationTask(uuid) {
  return unwrap(await api.get(`${root}${uuid}/`))
}

export async function listAutomationRuns(uuid, params) {
  return unwrap(await api.get(`${root}${uuid}/runs/`, { params }))
}

export function deleteAutomationRun(taskUuid, executionUuid) {
  return api.delete(`${root}${taskUuid}/runs/${executionUuid}/`)
}

const tuningUrl = (uuid, run) => `${root}${uuid}/runs/${run}/tuning/`

export async function getAutomationTuning(uuid, run, signal) {
  return unwrap(await api.get(tuningUrl(uuid, run), { signal }))
}

export async function actOnAutomationTuning(uuid, run, action, signal) {
  return unwrap(
    await api.post(tuningUrl(uuid, run), action, { signal, timeout: 100_000 })
  )
}

export async function trialAutomation(uuid) {
  return unwrap(await api.post(`${root}${uuid}/trial/`))
}

export async function retryAutomationDelivery(taskUuid, deliveryUuid) {
  return unwrap(
    await api.post(`${root}${taskUuid}/deliveries/${deliveryUuid}/retry/`)
  )
}

const reportsRoot = '/lens/reports/'

export async function listAutomationReports(month) {
  return unwrap(await api.get(reportsRoot, { params: { month } }))
}

export async function getAutomationReport(uuid) {
  return unwrap(await api.get(`${reportsRoot}${uuid}/`))
}

export function reportArtifactUrl(uuid, fileUuid, format) {
  const query = new URLSearchParams({
    file_uuid: fileUuid,
    file_format: format
  })
  return `${reportsRoot}${uuid}/artifact/?${query}`
}
