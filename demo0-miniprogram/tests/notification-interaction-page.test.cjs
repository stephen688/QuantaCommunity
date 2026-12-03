const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');
const flush = () => new Promise(resolve => setImmediate(resolve));

function load(t) {
  let definition;
  const requests = [], navigations = [], toasts = [];
  global.wx = {
    getStorageSync: () => 'test-token', getSystemInfoSync: () => ({ platform: 'devtools' }),
    setStorageSync() {},
    request: options => requests.push(options), showToast: options => toasts.push(options.title),
    stopPullDownRefresh() {}, navigateTo: options => navigations.push(options.url),
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390, screenHeight: 844, safeArea: { bottom: 810 } }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
  };
  global.Page = page => { definition = page; };
  const app = { globalData: {} };
  global.getApp = () => app;
  let build;
  assert.doesNotThrow(() => { build = compileProduction('miniprogram/pages/notification-interaction/index.ts'); });
  require(build.entry);
  t.after(() => { build.cleanup(); delete global.Page; delete global.wx; delete global.getApp; });
  const page = Object.create(definition);
  page.data = structuredClone(definition.data);
  page.setData = (patch, callback) => { Object.assign(page.data, patch); callback?.(); };
  return { page, requests, navigations, toasts };
}
const reply = (request, data, code = 200) => request.success({ statusCode: 200, data: { code, data, msg: '请求失败' } });
const tap = id => ({ currentTarget: { dataset: { id } } });

test('avatar opens the actor profile independently of the row target', t => {
  const { page, navigations, requests } = load(t);
  page.setData({ list: [{ id: 1, actorUserId: 6 }] });
  page.onActorTap(tap(1));
  assert.deepEqual(navigations, ['/pages/user-profile/index?userId=6']);
  assert.equal(requests.length, 0);
});

test('row tap waits for confirmed read and navigates to its exact comment', async t => {
  const { page, navigations, requests } = load(t);
  page.setData({ list: [{ id: 1, read: false, target: { contentId: 7, contentType: 1, commentId: 19 } }] });
  const work = page.onItemTap(tap(1));
  assert.equal(navigations.length, 0);
  reply(requests[0], null, 500); await work;
  assert.equal(page.data.list[0].read, false);
  assert.equal(navigations.length, 0);
  const retry = page.onItemTap(tap(1));
  reply(requests.at(-1), null); await retry;
  assert.equal(page.data.list[0].read, true);
  assert.deepEqual(navigations, ['/pages/detail-life/index?contentId=7&commentId=19']);
});

test('follow request is idempotent, guarded against double tap, and updates every row for the same user', async t => {
  const { page, requests } = load(t);
  page.setData({ category: 'follow', list: [1, 2].map(id => ({ id, actorUserId: 6, profileReady: true, isFollowed: false })) });
  const work = page.onFollowTap(tap(1));
  void page.onFollowTap(tap(1));
  assert.equal(requests.length, 1);
  assert.deepEqual(requests[0].data, { followed: true });
  reply(requests[0], { isFollowed: true }); await work;
  assert.ok(page.data.list.every(row => row.isFollowed));
});

test('mark all reads paginates only this category and never calls global readAll', async t => {
  const { page, requests } = load(t);
  page.setData({ category: 'like', loading: false, hasUnread: true, list: [{ id: 1, read: false }] });
  const work = page.onReadAll();
  assert.equal(requests[0].data.category, 'like');
  reply(requests[0], { list: [{ id: 1, type: 'LIKE_CONTENT', isRead: 0 }], hasMore: true }); await flush();
  const second = requests.find(req => req.url.endsWith('/notification/list') && req.data.page === 2);
  reply(second, { list: [{ id: 2, type: 'LIKE_CONTENT', isRead: 0 }], hasMore: false }); await flush();
  for (const req of requests.filter(req => req.method === 'PUT')) reply(req, null);
  await work;
  assert.equal(requests.some(req => req.url.endsWith('/readAll')), false);
  assert.deepEqual(requests.filter(req => req.method === 'PUT').map(req => req.url.split('/').at(-1)).sort(), ['1', '2']);
  assert.equal(page.data.list[0].read, true);
});

test('an older refresh cannot replace newer rows or leave their spinner active', async t => {
  const { page, requests } = load(t);
  page.setData({ category: 'follow' });
  const first = page.loadFirstPage();
  const second = page.loadFirstPage(true);
  reply(requests[1], { list: [], hasMore: false }); await second;
  reply(requests[0], { list: [{ id: 1, type: 'USER_FOLLOW', isRead: 0 }], hasMore: false }); await first;
  assert.deepEqual(page.data.list, []);
  assert.equal(page.data.loading, false);
  assert.equal(page.data.refreshing, false);
});

test('a successful follow survives an older profile hydration response', async t => {
  const { page, requests } = load(t);
  page.setData({ category: 'follow' });
  const refresh = page.loadFirstPage();
  reply(requests[0], { list: [{ id: 1, type: 'USER_FOLLOW', actorUserId: 6, isRead: 0 }], hasMore: false });
  await flush();
  const oldProfile = requests.find(req => req.url.endsWith('/user/6/profile'));
  const follow = page.onFollowTap(tap(1));
  const currentProfile = requests.filter(req => req.url.endsWith('/user/6/profile')).at(-1);
  reply(currentProfile, { userId: 6, nickName: '小周', isFollowed: false }); await flush();
  reply(requests.find(req => req.url.endsWith('/follow/6')), { isFollowed: true }); await follow;
  reply(oldProfile, { userId: 6, nickName: '小周', isFollowed: false }); await refresh;
  assert.equal(page.data.list[0].isFollowed, true);
});

test('late unread counts cannot restore a badge after a newer zero response', async t => {
  const { page, requests } = load(t);
  const first = page.refreshUnread(), second = page.refreshUnread();
  const zero = { like: 0, follow: 0, comment: 0, audit: 0, other: 0 };
  reply(requests[1], zero); await second;
  reply(requests[0], { ...zero, like: 5 }); await first;
  assert.equal(page.data.hasUnread, false);
});

test('a newer confirmed mutual follow is not replaced by an older initial profile query', async t => {
  const { page, requests } = load(t);
  page.setData({ category: 'follow' });
  const refresh = page.loadFirstPage();
  reply(requests[0], { list: [{ id: 1, type: 'USER_FOLLOW', actorUserId: 6, isRead: 0 }], hasMore: false }); await flush();
  const oldProfile = requests.find(req => req.url.endsWith('/user/6/profile'));
  const follow = page.onFollowTap(tap(1));
  reply(requests.filter(req => req.url.endsWith('/user/6/profile')).at(-1), { userId: 6, nickName: '小周', isFollowed: true, isSelf: false }); await follow;
  assert.equal(requests.some(req => req.url.endsWith('/follow/6')), false);
  reply(oldProfile, { userId: 6, nickName: '小周', isFollowed: false, isSelf: false }); await refresh;
  assert.equal(page.data.list[0].isFollowed, true);
});
