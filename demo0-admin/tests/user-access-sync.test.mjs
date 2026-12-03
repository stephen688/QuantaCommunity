import test from 'node:test'
import assert from 'node:assert/strict'
import { createUserAccessSyncMonitor, accessSyncLabel } from '../src/utils/user-access-sync.js'

function deferred() {
  let resolve
  const promise = new Promise((resolvePromise) => { resolve = resolvePromise })
  return { promise, resolve }
}

function fixture(read) {
  const statuses = new Map()
  const timers = new Set()
  const monitor = createUserAccessSyncMonitor({
    read,
    publish: (id, state) => statuses.set(id, state),
    schedule: (poll) => { timers.add(poll); return poll },
    cancel: (poll) => timers.delete(poll),
  })
  async function tick() {
    const poll = timers.values().next().value
    assert.ok(poll)
    timers.delete(poll)
    await poll()
  }
  return { statuses, timers, monitor, tick }
}

const status = (sequence, state) => ({ sequence, status: state, eventId: `event-${sequence}` })

test('each poll follows pending operations until applied or a dead letter is reported', async () => {
  const responses = [status('1', 'SYNCING'), status('1', 'APPLIED'), status('2', 'FAILED')]
  const { statuses, timers, monitor, tick } = fixture(async () => responses.shift())
  await monitor.watch(7)
  assert.equal(accessSyncLabel(statuses.get('7')?.status), '同步中')
  await tick()
  assert.equal(accessSyncLabel(statuses.get('7')?.status), '已生效')
  assert.equal(timers.size, 0)
  await monitor.watch(7, status('2', 'SYNCING'))
  await tick()
  assert.equal(accessSyncLabel(statuses.get('7')?.status), '同步失败')
  assert.equal(statuses.get('7').eventId, 'event-2')
  assert.equal(timers.size, 0)
})

test('a superseded poll and an older sequence cannot override the new operation', async () => {
  const stale = deferred()
  const replies = [stale.promise, status('9', 'APPLIED'), status('10', 'APPLIED')]
  const { statuses, monitor, tick } = fixture(async () => replies.shift())
  const oldRead = monitor.watch(7)
  await monitor.watch(7, status('10', 'SYNCING'))
  stale.resolve(status('9', 'FAILED'))
  await oldRead
  assert.deepEqual(statuses.get('7'), status('10', 'SYNCING'))
  await tick()
  assert.deepEqual(statuses.get('7'), status('10', 'SYNCING'))
  await tick()
  assert.deepEqual(statuses.get('7'), status('10', 'APPLIED'))
})

test('leaving the page cancels timers and discards an in-flight status response', async () => {
  const ongoing = deferred()
  const { statuses, timers, monitor } = fixture(async () => ongoing.promise)
  const read = monitor.watch(7)
  await monitor.watch(8, status('1', 'SYNCING'))
  monitor.dispose()
  ongoing.resolve(status('2', 'SYNCING'))
  await read
  await monitor.watch(9, status('3', 'SYNCING'))
  assert.equal(timers.size, 0)
  assert.equal(statuses.has('7'), false)
  assert.equal(statuses.has('9'), false)
})

test('a transient status error retries while pending, and a later 403 stops polling', async () => {
  let attempts = 0
  const { statuses, timers, monitor, tick } = fixture(async () => {
    const code = attempts++ === 0 ? 503 : 403
    throw { response: { status: code } }
  })
  await monitor.watch(7, status('1', 'SYNCING'))
  await tick()
  assert.equal(statuses.get('7').status, 'SYNCING')
  assert.equal(timers.size, 1)
  await tick()
  assert.equal(timers.size, 0)
})

test('application-level authorization errors and a missing user stop polling', async () => {
  for (const code of [401, 403, 404]) {
    const { statuses, timers, monitor, tick } = fixture(async () => {
      throw Object.assign(new Error(`status ${code}`), { status: code })
    })
    await monitor.watch(7, status('1', 'SYNCING'))
    await tick()
    assert.equal(timers.size, 0, `application code ${code}`)
    assert.equal(statuses.get('7')?.status, 'UNAVAILABLE')
  }
})
