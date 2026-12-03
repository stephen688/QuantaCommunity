import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// 运行页面中的真实批量流程，仅替换 UI 确认和 HTTP 边界，不执行任何业务写入。
const source = readFileSync(new URL('../src/views/event/EventCenter.vue', import.meta.url), 'utf8')
const workflow = source.slice(source.indexOf('async function replaySelected()'), source.indexOf('function createBaseQuery()'))

async function replayWithFailure(error) {
  const calls = []
  const results = { value: [] }
  const dependencies = {
    replayLoading: { value: false },
    hasAuthority: () => true,
    activeTab: { value: 'inbox' },
    selectedRows: { value: [1, 2, 3].map(id => ({ eventId: String(id), consumerName: 'test', status: 'DEAD' })) },
    canSelectReplay: row => row.status === 'DEAD',
    ElMessageBox: { confirm: async () => {} },
    batchResults: results,
    batchKind: { value: '' },
    eventApi: { replayInbox: async (_, id) => { calls.push(id); if (id === '1') throw error } },
    ElMessage: { info: () => {} },
    clearSelection: () => {},
    loadOverview: async () => {},
    loadInbox: async () => {},
    loadOutbox: async () => {},
  }
  const run = new Function(...Object.keys(dependencies), `${workflow}; return replaySelected`)(...Object.values(dependencies))
  await run()
  assert.equal(dependencies.replayLoading.value, false)
  return { calls, results: results.value }
}

test('batch stops on server or frontend 403 and marks remaining events unexecuted', async () => {
  for (const error of [{ response: { status: 403 } }, { status: 403 }]) {
    const { calls, results } = await replayWithFailure(error)
    assert.deepEqual(calls, ['1'])
    assert.equal(results.length, 3)
    assert.ok(results.slice(1).every(result => !result.success && result.message.includes('未执行')))
  }
})

test('an individual business failure does not prevent the remaining selected events', async () => {
  const { calls, results } = await replayWithFailure({ response: { status: 409 } })
  assert.deepEqual(calls, ['1', '2', '3'])
  assert.deepEqual(results.map(result => result.success), [false, true, true])
})
