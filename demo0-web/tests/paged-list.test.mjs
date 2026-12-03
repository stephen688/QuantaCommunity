import assert from 'node:assert/strict'
import test from 'node:test'
import { usePagedList } from '../src/composables/usePagedList.ts'

test('下一页去重，失败后用原游标重试', async () => {
  let shouldFail = true
  const paged = usePagedList(async (cursor) => {
    if (cursor === undefined) return { list: [{ id: 1 }], next: 'second' }
    assert.equal(cursor, 'second')
    if (shouldFail) throw new Error('连接中断')
    return { list: [{ id: 1 }, { id: 2 }] }
  }, item => item.id)
  await paged.reset()
  await paged.loadMore()
  assert.equal(paged.error.value, '连接中断')
  assert.equal(paged.hasMore.value, true)
  shouldFail = false
  await paged.loadMore()
  assert.deepEqual(paged.items.value.map(item => item.id), [1, 2])
  assert.equal(paged.hasMore.value, false)
})

test('切换筛选后忽略先前请求', async () => {
  let resolveOld
  let calls = 0
  const paged = usePagedList(() => {
    if (++calls === 1) return new Promise(resolve => { resolveOld = resolve })
    return Promise.resolve({ list: [{ id: 2 }] })
  }, item => item.id)
  const first = paged.reset()
  await paged.reset()
  resolveOld({ list: [{ id: 1 }], next: 'stale' })
  await first
  assert.deepEqual(paged.items.value.map(item => item.id), [2])
  assert.equal(paged.hasMore.value, false)
})
