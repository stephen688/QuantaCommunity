const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function service(t, handler) {
  const requests = [];
  global.wx = {
    getStorageSync: () => 'test-token', getSystemInfoSync: () => ({ platform: 'devtools' }),
    request(options) {
      requests.push(options);
      const result = handler(options);
      setImmediate(() => options.success({ statusCode: 200, data: { code: result?.code || 200, data: result?.data, msg: '查询失败' } }));
    },
  };
  let build;
  assert.doesNotThrow(() => { build = compileProduction('miniprogram/services/notification-interaction.service.ts'); });
  const api = require(build.entry);
  t.after(() => { build.cleanup(); delete global.wx; });
  return { api, requests };
}
const post = type => ({ contentId: 7, contentType: type, publishUserId: 2, nickName: '作者', title: '校园', content: '正文', images: ['https://example.com/campus.jpg'] });
const root = (id, replies = []) => ({ commentId: id, userId: 2, content: `评论${id}`, replyCount: replies.length, replyList: replies, likeCount: 1, isLiked: false });
const notification = (type, payload) => ({ id: 1, type, content: '通知摘要', read: false, iconKind: 'interact', actorUserId: 3, payload: JSON.stringify(payload) });

test('post and answer likes resolve to the correct registered detail route', async t => {
  const { api } = service(t, req => ({ data: req.url.includes('/content/') ? post(1) : { userId: 3, nickName: '小周' } }));
  const context = api.createNotificationContext();
  const target = await context.resolveTarget(notification('LIKE_CONTENT', { contentId: 7 }));
  assert.equal(api.notificationTargetUrl(target), '/pages/detail-life/index?contentId=7');
  assert.equal(api.notificationTargetUrl({ contentId: 7, contentType: 2, answerId: 8 }), '/pages/answer-detail/index?questionId=7&answerId=8');
  assert.equal(api.notificationTargetUrl({ contentId: 7, contentType: 2 }), '/pages/detail-pro/index?contentId=7');
});

test('reply lookup traverses reply pagination and restores missing answer ownership', async t => {
  const { api, requests } = service(t, req => {
    if (req.url.includes('/content/')) return { data: post(2) };
    if (req.url.includes('/answer/list/')) return { data: [{ answerId: 8, questionId: 7 }] };
    if (req.url.endsWith('/comment/list')) return { data: { list: [{ ...root(10), replyCount: 2 }], hasMore: false } };
    if (req.url.endsWith('/comment/replyList')) return { data: { list: [root(req.data.pageNum === 1 ? 11 : 19)], hasMore: req.data.pageNum === 1 } };
    return { data: {} };
  });
  const target = await api.createNotificationContext().resolveTarget(notification('COMMENT_REPLY', { contentId: 7, commentId: 19, replyCommentId: 10 }));
  assert.equal(api.notificationTargetUrl(target), '/pages/answer-detail/index?questionId=7&answerId=8&commentId=19');
  assert.equal(target.comment.content, '评论19');
  assert.equal(target.root.commentId, 10);
  assert.deepEqual(requests.filter(req => req.url.endsWith('/comment/replyList')).map(req => req.data.pageNum), [1, 2]);
});

test('hydration shares profile/content requests and uses real data without inventing collected notices', async t => {
  const { api, requests } = service(t, req => ({ data: req.url.includes('/content/') ? post(1) : { userId: 3, nickName: '小周', avatarUrl: 'https://example.com/avatar.jpg', isFollowed: true } }));
  const context = api.createNotificationContext();
  const rows = await context.hydrate([notification('LIKE_CONTENT', { contentId: 7 }), { ...notification('LIKE_CONTENT', { contentId: 7 }), id: 2 }]);
  assert.equal(rows[0].actorName, '小周');
  assert.equal(rows[0].cover, 'https://example.com/campus.jpg');
  assert.equal(rows[0].eventText, '赞了你的帖子');
  assert.equal(requests.filter(req => req.url.includes('/content/')).length, 1);
  assert.equal(requests.filter(req => req.url.includes('/profile')).length, 1);
});

test('malformed and missing comment targets cannot silently open an unrelated post', async t => {
  const { api } = service(t, req => ({ data: req.url.includes('/content/') ? post(1) : { list: [], hasMore: false } }));
  await assert.rejects(api.createNotificationContext().resolveTarget(notification('LIKE_COMMENT', { contentId: 7, commentId: 999 })), /评论/);
  await assert.rejects(api.createNotificationContext().resolveTarget(notification('LIKE_CONTENT', { contentId: 'oops' })), /内容/);
});
