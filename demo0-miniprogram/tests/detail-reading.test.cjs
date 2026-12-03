const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function component(entry, props = {}) {
  const build = compileProduction(entry);
  let config;
  const previous = global.Component;
  global.Component = value => { config = value; };
  try { require(build.entry); } finally { global.Component = previous; build.cleanup(); }
  const events = [];
  const data = Object.fromEntries(Object.entries(config.properties).map(([key, property]) => [key, property.value]));
  const instance = {
    data: { ...data, ...structuredClone(config.data), ...props },
    setData(update) { Object.assign(this.data, update); },
    triggerEvent(name, detail) { events.push({ name, detail }); },
    ...config.methods,
  };
  config.lifetimes.attached.call(instance);
  return { instance, config, events };
}
const replies = [11, 12, 13, 14].map(commentId => ({ commentId, userId: 2, nickName: '校友', content: '回复正文' }));
const toggle = expanded => ({ currentTarget: { dataset: { key: 'c-1', commentId: 1, expanded } } });

test('loaded replies collapse to two and expand again without refetching', () => {
  const { instance, events } = component('miniprogram/components/comment-list/index.ts', {
    items: [{ commentId: 1, replyCount: 4, replies }],
  });
  assert.deepEqual(instance.data.rows[0]._collapsedReplies.map(row => row.commentId), [11, 12]);
  instance.onToggleReplies(toggle(false));
  assert.equal(instance.data.rows[0]._showExpanded, true);
  assert.deepEqual(instance.data.rows[0]._expandedReplies.map(row => row.commentId), [11, 12, 13, 14]);
  assert.equal(events.filter(event => event.name === 'loadreplies').length, 0);
  instance.onToggleReplies(toggle(true));
  assert.equal(instance.data.rows[0]._showExpanded, false);
});

test('retry opens the thread so fetched replies become visible', () => {
  const { instance, events } = component('miniprogram/components/comment-list/index.ts', {
    items: [{ commentId: 1, replyCount: 4, replies: [], replyLoadError: true }],
  });
  instance.onRetryReplies({ currentTarget: { dataset: { commentId: 1 } } });
  assert.equal(instance.data.rows[0]._showExpanded, true);
  assert.deepEqual(events, [{ name: 'loadreplies', detail: { commentId: 1 } }]);
  instance.data.items = [{ commentId: 1, replyCount: 4, replies }];
  instance.applyRows(instance.data.items);
  assert.equal(instance.data.rows[0]._expandedReplies.length, 4);
  assert.equal(instance.data.rows[0]._showExpanded, true);
});

test('comment icon navigates to comments while write trigger still opens composer', () => {
  const { instance, events } = component('miniprogram/components/detail-action-bar/index.ts', { navigateComments: true });
  instance.onCommentTap();
  instance.onComposerTriggerTap();
  assert.deepEqual(events.map(event => event.name), ['commenttap', 'composeropen']);
});

test('other detail pages retain comment icon composer behavior', () => {
  const { instance, events } = component('miniprogram/components/detail-action-bar/index.ts');
  instance.onCommentTap();
  assert.deepEqual(events.map(event => event.name), ['composeropen']);
});

test('notification focus reveals a reply beyond the collapsed preview and scrolls to that comment', () => {
  const scrolls = [];
  global.wx = { nextTick: callback => callback(), pageScrollTo: options => scrolls.push(options) };
  const { instance } = component('miniprogram/components/comment-list/index.ts', {
    focusCommentId: 14, items: [{ commentId: 1, replyCount: 4, replies }],
  });
  instance.createSelectorQuery = () => {
    const query = { select: () => query, boundingClientRect: () => query, selectViewport: () => query,
      scrollOffset: () => query, exec: callback => callback([{ top: 240 }, { scrollTop: 300 }]) };
    return query;
  };
  instance.scrollToFocusedComment();
  assert.equal(instance.data.rows[0]._showExpanded, true);
  assert.equal(instance.data.rows[0]._expandedReplies.at(-1).commentId, 14);
  assert.equal(scrolls.at(-1).scrollTop, 516);
  delete global.wx;
});

test('initial comment failure shows retry state instead of an empty discussion', () => {
  const { instance } = component('miniprogram/components/comment-list/index.ts', { initialLoadError: true });
  assert.equal(instance.data.showEmpty, false);
  assert.equal(instance.data.showInitialError, true);
  instance.data.loading = true;
  instance.applyVisibility();
  assert.equal(instance.data.initialLoading, true);
  assert.equal(instance.data.showInitialError, false);
});

test('focused answer comments scroll clear of the custom navigation', () => {
  const previousWx = global.wx;
  const scrolls = [];
  global.wx = { nextTick: callback => callback(), pageScrollTo: options => scrolls.push(options) };
  try {
    const { instance } = component('miniprogram/components/comment-list/index.ts', {
      focusCommentId: 14, focusTopOffset: 103, items: [{ commentId: 1, replyCount: 4, replies }],
    });
    const query = { select: () => query, boundingClientRect: () => query, selectViewport: () => query,
      scrollOffset: () => query, exec: callback => callback([{ top: 240 }, { scrollTop: 300 }]) };
    instance.createSelectorQuery = () => query;
    instance.scrollToFocusedComment();
    assert.equal(scrolls.at(-1).scrollTop, 437);
  } finally { global.wx = previousWx; }
});

test('life detail retries the first comment page after a failed initial load', async t => {
  const previousWx = global.wx;
  const previousPage = global.Page;
  const requests = [];
  let definition;
  global.wx = {
    getStorageSync: () => 'test-token',
    getSystemInfoSync: () => ({ platform: 'devtools' }),
    showToast() {},
    request(options) {
      requests.push(options.data);
      if (requests.length === 1) options.fail({ errMsg: 'network unavailable' });
      else options.success({ statusCode: 200, data: { code: 200, data: { list: [], hasMore: false } } });
    },
  };
  global.Page = config => { definition = config; };
  const build = compileProduction('miniprogram/pages/detail-life/index.ts');
  t.after(() => { global.wx = previousWx; global.Page = previousPage; build.cleanup(); });
  require(build.entry);
  const page = Object.create(definition);
  page.data = { ...structuredClone(definition.data), contentIdNum: 162 };
  page.setData = update => Object.assign(page.data, update);
  await page.runCommentsReset(false);
  assert.equal(page.data.commentInitialError, true);
  page.onCommentRetry();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(page.data.commentInitialError, false);
  assert.equal(page.data.commentLoading, false);
  assert.deepEqual(requests.map(request => request.pageNum), [1, 1]);
});

function detailPage(t, name) {
  const requests = [];
  let definition;
  global.wx = { getStorageSync: () => 'test-token', getSystemInfoSync: () => ({ platform: 'devtools' }), showToast() {}, request: request => requests.push(request) };
  global.Page = config => { definition = config; };
  const build = compileProduction(`miniprogram/pages/${name}/index.ts`);
  t.after(() => { delete global.wx; delete global.Page; build.cleanup(); });
  require(build.entry);
  const page = Object.create(definition);
  page.data = { ...structuredClone(definition.data), contentIdNum: 7, questionIdNum: 7, answerIdNum: 8 };
  page.setData = update => Object.assign(page.data, update);
  return { page, requests };
}
const commentResponse = (request, id) => request.success({ statusCode: 200, data: { code: 200, data: { list: [{ commentId: id, userId: 2, content: '评论', isLiked: false }], hasMore: false } } });
for (const name of ['detail-life', 'answer-detail']) {
  test(`${name} ignores an older initial comment request after a newer reset`, async t => {
    const { page, requests } = detailPage(t, name);
    const first = page.runCommentsReset(false), second = page.runCommentsReset(false);
    commentResponse(requests[1], 19); await second;
    commentResponse(requests[0], 10); await first;
    assert.deepEqual(page.data.comments.map(row => row.commentId), [19]);
  });
}
test('answer detail retries failed initial comments while retaining the notification target', async t => {
  const { page, requests } = detailPage(t, 'answer-detail');
  page._notificationFocus = { commentId: 19, reply: false };
  const first = page.runCommentsReset(false);
  requests[0].fail({ errMsg: 'network unavailable' }); await first;
  assert.equal(page.data.commentInitialError, true);
  assert.equal(page._notificationFocus.commentId, 19);
  page.onCommentRetry();
  assert.equal(requests.length, 2);
  assert.equal(requests[1].data.pageNum, 1);
  page._notificationFocus = null;
  commentResponse(requests[1], 19);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(page.data.commentInitialError, false);
});
