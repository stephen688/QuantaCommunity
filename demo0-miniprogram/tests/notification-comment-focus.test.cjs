const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

test('a notification comment seeds its fetched pages and selects the exact reply recipient', async t => {
  const build = compileProduction('miniprogram/utils/notification-comment-focus.ts');
  t.after(build.cleanup);
  const service = require(build.entry.replace(/utils[\\/]notification-comment-focus.js$/, 'services/notification-interaction.service.js'));
  const focus = require(build.entry);
  const root = { commentId: 10, userId: 1, replies: [{ commentId: 19, userId: 3, nickName: '小周', content: '回复' }] };
  const target = { contentId: 7, contentType: 1, commentId: 19, root, comment: root.replies[0], comments: [root], pageNum: 3, finished: false };
  service.rememberNotificationTarget(target);
  const replies = [];
  const page = { data: { comments: [] }, _notificationFocus: { commentId: 19, reply: true },
    setData(patch) { Object.assign(this.data, patch); }, onCommentReply(event) { replies.push(event.detail); } };
  await focus.focusNotificationComment(page, 7, 1);
  assert.equal(page.data.focusedCommentId, 19);
  assert.equal(page.data.commentPageNum, 3);
  assert.equal(page.data.comments[0].commentId, 10);
  assert.deepEqual(replies, [{ commentId: 19, userId: 3, nickName: '小周' }]);
});
