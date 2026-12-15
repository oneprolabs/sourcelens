import api from '@/api'

const root = '/lens/admin/automation-tasks/'

const unwrap = ({ data }) => data.data ?? data

export async function listAutomationTasks(params) {
  return unwrap(await api.get(root, { params }))
}

export async function getAutomationCatalog() {
  return unwrap(await api.get(`${root}catalog/`))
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

export async function fetchReportArtifact(
  uuid,
  fileUuid,
  fileFormat,
  download = false
) {
  const response = await api.get(`${reportsRoot}${uuid}/artifact/`, {
    params: {
      file_uuid: fileUuid,
      file_format: fileFormat,
      download: download ? 1 : 0
    },
    responseType: download ? 'blob' : 'text'
  })
  return response.data
}
