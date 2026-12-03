import assert from 'node:assert/strict'
import test from 'node:test'
import { notificationTarget } from '../src/utils/notificationTarget.ts'

test('新旧回复都保留真实目标，忽略非法定位字段', () => {
  assert.deepEqual(notificationTarget({ type: 'COMMENT_REPLY', payload: '{"contentId":12,"answerId":6,"commentId":17,"parentId":10}' }),
    { path: '/post/12', query: { answerId: '6', commentId: '17', parentId: '10' } })
  assert.deepEqual(notificationTarget({ type: 'COMMENT_REPLY', payload: '{"contentId":"12","commentId":17,"replyCommentId":11}' }),
    { path: '/post/12', query: { commentId: '17', replyToId: '11' } })
  assert.deepEqual(notificationTarget({ targetContentId: 12, type: 'ANSWER_ACCEPTED', payload: '{"answerId":-6}' }),
    { path: '/post/12', query: {} })
  assert.equal(notificationTarget({ type: 'COMMENT_REPLY', payload: '{"contentId":"/login","commentId":1}' }), undefined)
})
