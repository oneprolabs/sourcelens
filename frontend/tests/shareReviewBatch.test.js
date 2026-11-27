import assert from 'node:assert/strict'
import test from 'node:test'

import { applyShareReviewBatch } from '../src/admin/pages/lens/shareReviewBatch.js'

test('batch review reports successful and failed shares separately', async () => {
  const rows = [{ uuid: 'a' }, { uuid: 'b' }, { uuid: 'c' }]
  const result = await applyShareReviewBatch(
    rows,
    { is_listed: true },
    async (uuid) => {
      if (uuid === 'b') throw new Error('failed')
    }
  )

  assert.deepEqual(result.succeeded, ['a', 'c'])
  assert.deepEqual(
    result.failed.map(({ row }) => row.uuid),
    ['b']
  )
  assert.equal(result.interrupted, false)
})

test('batch review stops before the next share when its context changes', async () => {
  let active = true
  const calls = []
  const result = await applyShareReviewBatch(
    [{ uuid: 'a' }, { uuid: 'b' }],
    { status: 'hidden' },
    async (uuid) => {
      calls.push(uuid)
      active = false
    },
    () => active
  )

  assert.deepEqual(calls, ['a'])
  assert.equal(result.interrupted, true)
})

test('batch review sends each share version and reports conflicts', async () => {
  const calls = []
  const rows = [
    { uuid: 'a', updated_at: '2026-11-25T00:00:00Z' },
    { uuid: 'b', updated_at: '2026-11-25T00:00:01Z' }
  ]
  const result = await applyShareReviewBatch(
    rows,
    { is_listed: true },
    async (uuid, payload) => {
      calls.push({ uuid, payload })
      if (uuid === 'b') throw new Error('conflict')
    }
  )

  assert.deepEqual(
    calls,
    rows.map((row) => ({
      uuid: row.uuid,
      payload: { is_listed: true, expected_updated_at: row.updated_at }
    }))
  )
  assert.deepEqual(result.succeeded, ['a'])
  assert.deepEqual(
    result.failed.map(({ row }) => row.uuid),
    ['b']
  )
})
