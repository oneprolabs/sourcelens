import assert from 'node:assert/strict'
import test from 'node:test'

import { recoverRunStream } from '../src/pages/lens/chatRunStream.js'

const frame = (event) => `data: ${JSON.stringify(event)}\n\n`

test('reconnects after premature EOF and reconciles a genuine partial outcome', async () => {
  const received = []
  const statuses = []
  const connectionChanges = []
  let connections = 0
  const result = await recoverRunStream({
    runUuid: 'run-a',
    signal: new AbortController().signal,
    isCurrent: () => true,
    openStream: async () =>
      new Response(
        frame({
          type: 'sync',
          status: 'streaming',
          content: 'Invoice progress'
        }) + (connections++ ? frame({ type: 'done', outcome: 'partial' }) : '')
      ),
    getRun: async () => ({
      uuid: 'run-a',
      status: connections === 1 ? 'streaming' : 'done',
      outcome: 'partial'
    }),
    onEvent: (event) => received.push(event),
    onRun: (run) => statuses.push(run.status),
    onConnectionChange: (attempt) => connectionChanges.push(attempt),
    wait: async () => {}
  })
  assert.equal(connections, 2)
  assert.deepEqual(statuses, ['streaming', 'done'])
  assert.deepEqual(connectionChanges, [1, 0])
  assert.equal(received.at(-1).outcome, 'partial')
  assert.equal(result.status, 'done')
})

test('recovers from stream and status request failures without declaring failure', async () => {
  let connections = 0
  let polls = 0
  const received = []
  const connectionChanges = []
  const result = await recoverRunStream({
    runUuid: 'run-a',
    signal: new AbortController().signal,
    isCurrent: () => true,
    openStream: async () => {
      if (++connections === 1) throw new Error('connection reset')
      return new Response(
        frame({ type: 'sync', status: 'failed', outcome: 'blocked' })
      )
    },
    getRun: async () => {
      if (++polls === 1) throw new Error('temporary network failure')
      return { uuid: 'run-a', status: 'failed', error: 'EXECUTION_FAILED' }
    },
    onEvent: (event) => received.push(event),
    onRun: () => {},
    onConnectionChange: (attempt) => connectionChanges.push(attempt),
    wait: async () => {}
  })
  assert.equal(result.status, 'failed')
  assert.equal(result.error, 'EXECUTION_FAILED')
  assert.equal(received.length, 1)
  assert.deepEqual(connectionChanges, [1, 0])
})

test('drops buffered frames from a superseded subscription, even on A-B-A navigation', async () => {
  let generation = 1
  let releaseRead
  const received = []
  const response = new Response(
    new ReadableStream({
      start(controller) {
        releaseRead = () => {
          controller.enqueue(
            new TextEncoder().encode(
              frame({ type: 'token', content: 'Old answer' })
            )
          )
          controller.close()
        }
      }
    })
  )
  const reading = recoverRunStream({
    runUuid: 'run-a',
    signal: new AbortController().signal,
    isCurrent: () => generation === 1,
    openStream: async () => response,
    getRun: async () => {
      assert.fail('stale stream must not poll')
    },
    onEvent: (event) => received.push(event),
    onRun: () => {}
  })
  await new Promise((resolve) => setImmediate(resolve))
  generation = 3
  releaseRead()
  await assert.rejects(reading, { name: 'AbortError' })
  assert.deepEqual(received, [])
})

test('aborting recovery prevents a delayed status response from changing another run', async () => {
  const controller = new AbortController()
  let resolveRun
  const applied = []
  const reading = recoverRunStream({
    runUuid: 'run-a',
    signal: controller.signal,
    isCurrent: () => true,
    openStream: async () => new Response(''),
    getRun: () =>
      new Promise((resolve) => {
        resolveRun = resolve
      }),
    onEvent: () => {},
    onRun: (run) => applied.push(run)
  })
  await new Promise((resolve) => setImmediate(resolve))
  controller.abort()
  resolveRun({ uuid: 'run-a', status: 'done' })
  await assert.rejects(reading, { name: 'AbortError' })
  assert.deepEqual(applied, [])
})

test('parses split UTF-8 frames and cancels a terminal stream that stays open', async () => {
  const bytes = new TextEncoder().encode(
    frame({ type: 'token', content: '发票' }) +
      frame({ type: 'done', status: 'done', outcome: 'completed' })
  )
  let cancelled = false
  const received = []
  const result = await recoverRunStream({
    runUuid: 'run-a',
    signal: new AbortController().signal,
    isCurrent: () => true,
    openStream: async () =>
      new Response(
        new ReadableStream({
          start(controller) {
            for (let i = 0; i < bytes.length; i += 3)
              controller.enqueue(bytes.slice(i, i + 3))
          },
          cancel() {
            cancelled = true
          }
        })
      ),
    getRun: async () => ({ uuid: 'run-a', status: 'done' }),
    onEvent: (event) => received.push(event),
    onRun: () => {}
  })
  assert.equal(result.status, 'done')
  assert.equal(received[0].content, '发票')
  assert.equal(cancelled, true)
})

for (const status of [401, 403, 404]) {
  test(`stops recovery when status reconciliation rejects access with ${status}`, async () => {
    const denied = Object.assign(new Error('Run inaccessible'), {
      response: { status }
    })
    await assert.rejects(
      recoverRunStream({
        runUuid: 'run-a',
        signal: new AbortController().signal,
        isCurrent: () => true,
        openStream: async () => new Response(''),
        getRun: async () => {
          throw denied
        },
        onEvent: () => assert.fail('must not deliver content'),
        onRun: () => assert.fail('must not apply an inaccessible run'),
        wait: async () => assert.fail('must not schedule a retry')
      }),
      (error) => error === denied
    )
  })
}

for (const status of [403, 404]) {
  test(`stops immediately when stream connection returns ${status}`, async () => {
    await assert.rejects(
      recoverRunStream({
        runUuid: 'run-a',
        signal: new AbortController().signal,
        isCurrent: () => true,
        openStream: async () => new Response('', { status }),
        getRun: async () => assert.fail('must not poll after explicit denial'),
        onEvent: () => {},
        onRun: () => {},
        wait: async () => assert.fail('must not schedule a retry')
      }),
      (error) => error.status === status
    )
  })
}

test('allows REST authentication refresh after an expired stream token', async () => {
  let connections = 0
  let polls = 0
  const result = await recoverRunStream({
    runUuid: 'run-a',
    signal: new AbortController().signal,
    isCurrent: () => true,
    openStream: async () =>
      ++connections === 1
        ? new Response('', { status: 401 })
        : new Response(frame({ type: 'done', status: 'done' })),
    getRun: async () => ({
      uuid: 'run-a',
      status: ++polls === 1 ? 'streaming' : 'done'
    }),
    onEvent: () => {},
    onRun: () => {},
    wait: async () => {}
  })
  assert.equal(result.status, 'done')
  assert.equal(connections, 2)
})
