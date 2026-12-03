const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function loadPage(t) {
  let definition;
  const requests = [], observations = [], navigations = [];
  global.wx = {
    getStorageSync: () => 'test-token', getSystemInfoSync: () => ({ platform: 'devtools' }),
    request: options => requests.push(options), showToast() {}, stopPullDownRefresh() {},
    navigateTo: options => navigations.push(options.url),
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390, screenHeight: 844, safeArea: { bottom: 810 } }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
    createIntersectionObserver: () => {
      const observer = { relativeToViewport() { return this; }, observe(selector, callback) { observations.push({ callback, observer }); }, disconnect() { this.disconnected = true; } };
      return observer;
    },
  };
  global.Page = page => { definition = page; };
  const build = compileProduction('miniprogram/pages/notification/index.ts');
  require(build.entry);
  t.after(() => { build.cleanup(); delete global.Page; delete global.wx; });
  const page = Object.create(definition);
  page.data = structuredClone(definition.data);
  page.setData = (patch, callback) => { Object.assign(page.data, patch); callback?.(); };
  page.createIntersectionObserver = global.wx.createIntersectionObserver;
  return { page, requests, observations, navigations };
}
const respond = (req, data, code = 200) => req.success({ statusCode: 200, data: { code, data, msg: 'failed' } });
const flush = () => new Promise(resolve => setImmediate(resolve));

async function start(t) {
  const env = loadPage(t);
  env.page.onLoad(); env.page.onShow();
  const req = env.requests.find(r => r.url.endsWith('/notification/list'));
  assert.equal(req.data.category, 'audit');
  respond(req, { list: [
    { id: 1, type: 'CONTENT_AUDIT_RESULT', isRead: 0 },
    { id: 2, type: 'IDENTITY_AUDIT_RESULT', isRead: 0 },
  ], total: 2, hasMore: false });
  await flush();
  return env;
}

test('loading audit notifications does not mark unseen rows; only sufficiently visible rows are read', async t => {
  const { page, requests, observations } = await start(t);
  assert.equal(page.data.navBarTotal, 91);
  assert.equal(requests.filter(r => r.method === 'PUT').length, 0);
  const callback = observations.at(-1).callback;
  callback({ dataset: { id: 2 }, intersectionRatio: 0.1 });
  callback({ dataset: { id: 1 }, intersectionRatio: 0.8 });
  callback({ dataset: { id: 1 }, intersectionRatio: 0.9 });
  const writes = requests.filter(r => r.method === 'PUT');
  assert.equal(writes.length, 1);
  assert.ok(writes[0].url.endsWith('/read/1'));
  assert.equal(page.data.list[0].read, false, 'wait for server confirmation');
  respond(writes[0], null); await flush();
  assert.equal(page.data.list[0].read, true);
  assert.equal(page.data.list[1].read, false);
});

test('failed read remains unread and callbacks from a hidden page cannot clear notifications', async t => {
  const { page, requests, observations } = await start(t);
  const callback = observations.at(-1).callback;
  callback({ dataset: { id: 1 }, intersectionRatio: 1 });
  respond(requests.find(r => r.method === 'PUT'), null, 500); await flush();
  assert.equal(page.data.list[0].read, false);
  page.onHide();
  callback({ dataset: { id: 2 }, intersectionRatio: 1 });
  assert.equal(requests.filter(r => r.method === 'PUT').length, 1);
});

test('interaction entries navigate to their category without clearing unread; pagination keeps audit filtering', async t => {
  const { page, requests, navigations } = await start(t);
  page.onCategoryTap({ currentTarget: { dataset: { category: 'like' } } });
  assert.deepEqual(navigations, ['/pages/notification-interaction/index?category=like']);
  assert.equal(requests.filter(r => r.method === 'PUT').length, 0);
  page.setData({ finished: false });
  void page.loadMore();
  const listRequests = requests.filter(r => r.url.endsWith('/notification/list'));
  assert.equal(listRequests[1].data.category, 'audit');
  assert.equal(listRequests[1].data.page, 2);
  respond(listRequests[1], { list: [], total: 2, hasMore: false }); await flush();
  assert.equal(page.data.finished, true);
});

test('refresh cannot restore unread after a successful visible read; stale observers are ignored', async t => {
  const { page, requests, observations } = await start(t);
  const oldCallback = observations.at(-1).callback;
  oldCallback({ dataset: { id: 1 }, intersectionRatio: 1 });
  page.onPullDownRefresh();
  oldCallback({ dataset: { id: 2 }, intersectionRatio: 1 });
  assert.equal(requests.filter(r => r.method === 'PUT').length, 1);
  respond(requests.find(r => r.method === 'PUT'), null); await flush();
  const refresh = requests.filter(r => r.url.endsWith('/notification/list')).at(-1);
  respond(refresh, { list: [{ id: 1, type: 'CONTENT_AUDIT_RESULT', isRead: 0 }], total: 1, hasMore: false });
  await flush();
  assert.equal(page.data.list[0].read, true);
  assert.equal(page.data.refreshing, false);
});
