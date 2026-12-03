import assert from 'node:assert/strict'
import test from 'node:test'
import { recoverSubmission, submitTracked } from '../src/utils/submission.ts'

test('刷新恢复已成功提交，重试使用原凭证且按账号隔离', async () => {
  const data = new Map()
  const storage = {
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
    removeItem: key => data.delete(key),
  }
  let originalKey
  const request = { content: '测试评论' }
  const scope = 'u_42'
  const context = 'comment-send:post:1'
  await assert.rejects(submitTracked(storage, scope, context, request, async (payload, key) => {
    assert.deepEqual(payload, request)
    originalKey = key
    throw new Error('响应超时')
  }, async () => ({ status: 'UNCONFIRMED' })), /超时/)
  assert.equal(await recoverSubmission(storage, 'u_43', context, async () => assert.fail('串账号')), undefined)
  const id = await recoverSubmission(storage, scope, context, async key => {
    assert.equal(key, originalKey)
    return { status: 'SUCCEEDED', data: 9 }
  })
  assert.equal(id, 9)
  assert.equal(data.size, 0)
})
