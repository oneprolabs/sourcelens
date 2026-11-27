import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

import { extractResponseData } from '../src/utils/api.js'

const source = await readFile(
  new URL('../src/admin/api/taskManagement.js', import.meta.url),
  'utf8'
)
const history = { modules: ['maintenance'], task_names: ['cleanup'] }

function setup(get, legacy = async () => []) {
  const calls = []
  const api = vm.runInNewContext(
    source
      .replace(/^import .+\n/gm, '')
      .replace(
        'export const taskManagementApi =',
        'const taskManagementApi ='
      ) + '\ntaskManagementApi',
    {
      api: { get },
      extractResponseData,
      managementApi: {
        getAllUsers: (params) => {
          calls.push(params.compact)
          return legacy()
        }
      }
    }
  )
  return { load: () => api.getFilterOptions(), calls }
}

test('history supplies real owner IDs and labels without reading the legacy directory', async () => {
  const body = {
    ...history,
    owners: [
      { id: 14, username: 'platform-operator' },
      { id: 23, username: 'tenant-member' }
    ]
  }
  const { load, calls } = setup(async (url) => {
    assert.equal(url, '/v1/tasks/executions/filter-options/')
    return { data: { data: body } }
  })

  const result = await load()
  assert.deepEqual(result.modules, history.modules)
  assert.equal(result.owners.map((owner) => owner.id).join(','), '14,23')
  assert.equal(
    result.owners.map((owner) => owner.label).join(','),
    'platform-operator,tenant-member'
  )

  body.owners = []
  assert.equal((await load()).owners.length, 0)
  assert.equal(calls.length, 0)
})

test('only older task API responses use the legacy directory', async () => {
  const oldOptions = setup(
    async () => ({ data: history }),
    async () => [{ id: 30, username: 'old', display_name: 'Old display' }]
  )
  const result = await oldOptions.load()
  assert.equal(result.owners[0].id, 30)
  assert.equal(result.owners[0].label, 'Old display')
  assert.deepEqual(result.task_names, history.task_names)
  assert.deepEqual(oldOptions.calls, ['true'])

  const beforeOptions = setup(
    async () => {
      throw { response: { status: 404 } }
    },
    async () => [{ id: 30, username: 'old' }]
  )
  const fallback = await beforeOptions.load()
  assert.equal(fallback.owners[0].label, 'old')
  assert.equal(fallback.modules.length, 0)
  assert.deepEqual(beforeOptions.calls, ['true'])

  const legacyUnavailable = setup(
    async () => ({ data: history }),
    async () => {
      throw new Error('Legacy directory unavailable')
    }
  )
  const limited = await legacyUnavailable.load()
  assert.equal(limited.owners, undefined)
  assert.deepEqual(limited.modules, history.modules)
})

test('denials and malformed current options never fall back to an account directory', async () => {
  for (const status of [401, 403, 500]) {
    const code = { response: { status } }
    const { load, calls } = setup(async () => {
      throw code
    })
    await assert.rejects(load, (error) => error === code)
    assert.equal(calls.length, 0)
  }
  for (const body of [
    { ...history, owners: null },
    { ...history, owners: [{ id: '2', username: 'wrong' }] },
    { ...history, owners: [{ id: 2, username: null }] },
    { ...history, modules: [null] }
  ]) {
    const { load, calls } = setup(async () => ({ data: body }))
    await assert.rejects(load, /Invalid task filter options/)
    assert.equal(calls.length, 0)
  }
})
