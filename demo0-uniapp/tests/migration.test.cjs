const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const ts = require('typescript');
const { nextTick, reactive } = require('vue');

require.extensions['.ts'] = (module, filename) => {
  const source = fs.readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    fileName: filename,
  });
  module._compile(outputText, filename);
};

test('a page patch updates Vue bindings and preserves untouched rows', async () => {
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const view = createViewController({ data: { rows: [{ id: 1, liked: false }, { id: 2 }] } });
  let observed;
  view.controller.setData({ 'rows[0].liked': true }, () => { observed = view.state.rows[0].liked; });
  await nextTick();
  assert.equal(observed, true);
  assert.deepEqual(view.state.rows, [{ id: 1, liked: true }, { id: 2 }]);
});

test('a child receives new input and sends the original detail envelope', async () => {
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const props = reactive({ count: 1 });
  const events = [];
  const view = createViewController({
    data: { label: '' },
    observers: { count(count) { this.setData({ label: `${count} unread` }); } },
    methods: { choose() { this.triggerEvent('select', { count: this.data.count }); } },
  }, { props, emit: (...args) => events.push(args) });
  props.count = 3;
  await nextTick();
  view.methods.choose();
  assert.equal(view.state.label, '3 unread');
  assert.deepEqual(events, [['select', { detail: { count: 3 } }]]);
});

test('test API address is required and remote requests use HTTPS', () => {
  const { resolveApiBaseUrl } = require('../src/config/api.ts');
  assert.equal(resolveApiBaseUrl(''), undefined);
  assert.equal(resolveApiBaseUrl('http://example.com'), undefined);
  assert.equal(resolveApiBaseUrl('https://staging.example.com/api/'), 'https://staging.example.com/api');
  assert.equal(resolveApiBaseUrl('http://127.0.0.1:9191'), 'http://127.0.0.1:9191');
});

test('preview storage leaves the original mini program keys intact', () => {
  const { scopedStorageKey } = require('../src/config/api.ts');
  assert.equal(scopedStorageKey('authorization'), 'quanta-uniapp:authorization');
  assert.equal(scopedStorageKey('SUBMISSION'), 'quanta-uniapp:SUBMISSION');
});

test('missing API configuration reports an error without sending a request', async () => {
  const { request } = require('../src/utils/request.ts');
  global.wx = { request() { throw new Error('Unexpected request'); } };
  try {
    const result = await request({ url: '/content/recommend' });
    assert.equal(result.ok, false);
    assert.match(result.message, /VITE_QUANTA_API_BASE_URL/);
  } finally {
    delete global.wx;
  }
});

function installTestNetwork(t) {
  const config = require('../src/config/api.ts');
  const requests = [];
  const navigation = [];
  const storage = new Map();
  config.apiBaseUrl = 'https://staging.example.test';
  let sequence = 0;
  global.wx = {
    getStorageSync: key => storage.get(key),
    setStorageSync: (key, value) => storage.set(key, value),
    removeStorageSync: key => storage.delete(key),
    getRandomValues({ length, success }) {
      success({ randomValues: new Uint8Array(length).fill(++sequence) });
    },
    request: options => requests.push(options),
    navigateTo: options => navigation.push(options),
    stopPullDownRefresh() {},
    showToast() {},
    createSelectorQuery() {
      return { select() { return this; }, boundingClientRect() { return this; }, exec(fn) { fn([]); } };
    },
  };
  global.getCurrentPages = () => [{ route: 'pages/home/index' }];
  t.after(() => {
    config.apiBaseUrl = undefined;
    delete global.wx;
    delete global.getCurrentPages;
  });
  return { requests, navigation, storage };
}

test('two unauthorized responses clear only their own session and navigate once', async t => {
  const { requests, navigation, storage } = installTestNetwork(t);
  const { request } = require('../src/utils/request.ts');
  const { getToken, getLoginUserId, setToken, setLoginUserId } = require('../src/utils/storage.ts');
  storage.set('authorization', 'legacy-token');
  setToken('expired-token');
  setLoginUserId(52);
  const first = request({ url: '/user/profile' });
  const second = request({ url: '/follow/feed' });
  assert.equal(requests[0].header.authorization, 'expired-token');
  requests[0].success({ statusCode: 401 });
  navigation[0].complete();
  setToken('new-token');
  setLoginUserId(93);
  requests[1].success({ statusCode: 200, data: { code: 401 } });
  assert.equal((await first).errorType, 'unauthorized');
  assert.equal((await second).errorType, 'unauthorized');
  assert.deepEqual(navigation.map(entry => entry.url), ['/pages/login/index']);
  assert.equal(getToken(), 'new-token');
  assert.equal(getLoginUserId(), 93);
  assert.equal(storage.get('authorization'), 'legacy-token');
});

test('a fresh real-name audit decision takes precedence over cached approval', async t => {
  const { requests } = installTestNetwork(t);
  const { setToken, setLoginUserId } = require('../src/utils/storage.ts');
  const { setCachedUserInfo } = require('../src/utils/app-refresh-bus.ts');
  const { isRealNameVerified } = require('../src/services/real-name.service.ts');
  t.after(() => setCachedUserInfo(null));
  setToken('verified-account-token');
  setLoginUserId(52);
  setCachedUserInfo({ userId: 52, authStatus: 2 });

  const verified = isRealNameVerified();
  assert.match(requests[0].url, /\/user\/auth\/status$/);
  requests[0].success({ statusCode: 200, data: { code: 200, data: { auditStatus: 2 } } });
  assert.equal(await verified, false);
});

test('a previous account’s delayed real-name response cannot start a publication', async t => {
  const { requests } = installTestNetwork(t);
  const { setToken, setLoginUserId } = require('../src/utils/storage.ts');
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const definition = require('../src/pages/publish/index.controller.ts').default;
  setToken('first-account');
  setLoginUserId(52);
  const page = createViewController(definition);
  page.methods.onTitleInput({ detail: { value: '本地测试标题' } });
  page.methods.onContentInput({ detail: { value: '本地测试正文，验证账号切换时不会代另一个账号提交。' } });

  const publishing = page.methods.onSubmit();
  assert.match(requests[0].url, /\/user\/auth\/status$/);
  setToken('second-account');
  setLoginUserId(93);
  requests[0].success({ statusCode: 200, data: { code: 200, data: { auditStatus: 1 } } });
  await new Promise(resolve => setImmediate(resolve));
  const subsequentRequests = requests.slice(1);
  for (const pending of subsequentRequests) pending.success({ statusCode: 403 });
  await publishing;
  assert.deepEqual(subsequentRequests.map(pending => pending.url), []);
});

test('personal profile requests from the previous account cannot replace the current cache', async t => {
  const { requests } = installTestNetwork(t);
  const { setToken, setLoginUserId } = require('../src/utils/storage.ts');
  const { getCachedUserInfo, setCachedUserInfo } = require('../src/utils/app-refresh-bus.ts');
  const { getUserInfo, updateUserInfo } = require('../src/services/user.service.ts');
  t.after(() => setCachedUserInfo(null));
  setToken('first-account');
  setLoginUserId(52);

  const previousRead = getUserInfo();
  const previousSave = updateUserInfo({ nickName: '旧账号修改后的昵称' });
  setToken('second-account');
  setLoginUserId(93);
  const currentProfile = { userId: 93, nickName: '新账号' };
  setCachedUserInfo(currentProfile);

  requests[0].success({ statusCode: 200, data: { code: 200, data: { nickName: '旧账号' } } });
  requests[1].success({ statusCode: 200, data: { code: 200 } });
  await Promise.all([previousRead, previousSave]);
  assert.deepEqual(getCachedUserInfo(), currentProfile);
});

test('the Mine tab discards a previous account’s late public-profile response', async t => {
  const { requests } = installTestNetwork(t);
  const { setToken, setLoginUserId } = require('../src/utils/storage.ts');
  const { setCachedUserInfo } = require('../src/utils/app-refresh-bus.ts');
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const page = createViewController(require('../src/pages/mine/index.controller.ts').default);
  const reply = (index, data) => requests[index].success({ statusCode: 200, data: { code: 200, data } });
  const flush = () => new Promise(resolve => setImmediate(resolve));
  t.after(() => setCachedUserInfo(null));

  setToken('first-account');
  setLoginUserId(52);
  const previous = page.methods.loadUserProfile();
  reply(0, { nickName: '旧账号' });
  reply(1, { auditStatus: -1 });
  await flush();
  assert.match(requests[2].url, /\/user\/52\/profile$/);

  setToken('second-account');
  setLoginUserId(93);
  const current = page.methods.loadUserProfile();
  reply(3, { nickName: '新账号' });
  reply(4, { auditStatus: -1 });
  await flush();
  assert.match(requests[5].url, /\/user\/93\/profile$/);
  reply(5, { userId: 93, contentCount: 8 });
  await current;

  reply(2, { userId: 52, contentCount: 11 });
  await previous;
  assert.equal(page.state.userInfo.nickName, '新账号');
  assert.equal(page.state.headerStatPosts, 8);
});

test('a completed image upload cannot return the previous account’s image to the current session', async t => {
  installTestNetwork(t);
  const { setToken, setLoginUserId } = require('../src/utils/storage.ts');
  const { uploadImage } = require('../src/services/upload.service.ts');
  const file = 'wxfile://test.png';
  const uploads = [];
  wx.compressImage = ({ success }) => success({ tempFilePath: file });
  wx.getFileSystemManager = () => ({ getFileInfo: ({ success }) => success({ size: 68 }) });
  wx.uploadFile = options => uploads.push(options);
  setToken('first-account');
  setLoginUserId(52);

  const pending = uploadImage(file);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(uploads[0].header.authorization, 'first-account');
  setToken('second-account');
  setLoginUserId(93);
  uploads[0].success({
    statusCode: 200,
    data: JSON.stringify({ code: 200, data: 'https://staging.example.test/images/first-account.png' }),
  });
  const result = await pending;
  assert.equal(result.ok, false);
  assert.equal(result.errorType, 'unauthorized');
});

test('refresh keeps its new recommendations and cursor when an older page arrives late', async t => {
  const { requests } = installTestNetwork(t);
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const definition = require('../src/pages/home/index.controller.ts').default;
  const page = createViewController(definition);
  const flush = () => new Promise(resolve => setImmediate(resolve));
  const reply = (call, contentId, nextCursor) => {
    assert.ok(call, 'expected a recommendation request');
    call.success({ statusCode: 200, data: { code: 200, data: {
      list: [{ contentId, contentType: 1, title: '测试帖子' }],
      feedSessionId: call.data.feedSessionId,
      hasMore: true,
      nextCursor,
      recommendationState: 'READY',
    } } });
  };
  t.after(() => page.methods.onUnload());

  const initial = page.methods.loadFirstPage();
  await flush();
  reply(requests[0], 101, 'before-refresh');
  await initial;

  const pending = page.methods.loadMore();
  await flush();
  assert.equal(requests[1].data.pageCursor, 'before-refresh');
  const refreshed = page.methods.loadFirstPage({ newRecommendationSession: true });
  await flush();
  assert.notEqual(requests[2].data.feedSessionId, requests[1].data.feedSessionId);
  reply(requests[2], 201, 'after-refresh');
  await refreshed;
  reply(requests[1], 102, 'stale-cursor');
  await pending;

  assert.deepEqual(page.state.list.map(item => item.contentId), [201]);
  assert.equal(page.state.loadingMore, false);
  const next = page.methods.loadMore();
  await flush();
  assert.equal(requests[3].data.pageCursor, 'after-refresh');
  reply(requests[3], 202, 'following-page');
  await next;
  assert.deepEqual(page.state.list.map(item => item.contentId), [201, 202]);
});

test('recommendation exposure reports a visible card once', async () => {
  const { createExposureQueue } = require('../src/utils/recommend-exposure.ts');
  const batches = [];
  const queue = createExposureQueue(async batch => { batches.push(batch); });
  const entry = { sessionId: 'sample-session', actorKey: 'g:tester', contentId: 101 };
  try {
    queue.observe({ ...entry, ratio: 0.49 });
    await queue.flush();
    assert.deepEqual(batches, []);
    queue.observe({ ...entry, ratio: 0.5 });
    await queue.flush();
    queue.observe({ ...entry, ratio: 0.8 });
    await queue.flush();
    assert.deepEqual(batches, [{ feedSessionId: 'sample-session', contentIds: [101] }]);
  } finally {
    queue.dispose();
  }
});

test('a new search keeps its own cards and summary after old AI and pagination responses', async t => {
  const { requests } = installTestNetwork(t);
  require('../src/utils/storage.ts').setToken('local-user');
  global.wx.pageScrollTo = () => {};
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const page = createViewController(require('../src/pages/search-result/index.controller.ts').default);
  const completed = () => new Promise(resolve => setImmediate(resolve));
  const card = (contentId, contentType = 1) => ({ contentId, contentType, title: 'Test ' + contentId });
  const send = (call, data) => call.success({ statusCode: 200, data: { code: 200, data } });
  const find = (path, keyword, current) => {
    const result = requests.find(call => new URL(call.url).pathname === path &&
      (call.data.keyword ?? call.data.query) === keyword && (current === undefined || call.data.current === current));
    assert.ok(result, 'expected ' + path + ' request for ' + keyword);
    return result;
  };
  page.methods.onLoad({ keyword: '甲', contentType: '1' });
  const olderRag = find('/rag/search', '甲');
  send(find('/search/content', '甲', 1), { list: Array.from({ length: 10 }, (_, i) => card(i + 1)), hasMore: true });
  await completed();
  const nextOldPage = page.methods.loadMore();
  const olderPage = find('/search/content', '甲', 2);

  page.methods.onLoad({ keyword: '乙', contentType: '2' });
  const newRag = find('/rag/search', '乙');
  assert.equal(newRag.data.contentType, 2);
  send(newRag, { list: [card(21, 2)], total: 1, aiAnswer: { enabled: true, content: '乙的总结' } });
  send(find('/search/content', '乙', 1), { list: [card(21, 2)], hasMore: false });
  await completed();
  send(olderRag, { list: [card(11)], total: 9, aiAnswer: { enabled: true, content: '甲的总结' } });
  send(olderPage, { list: [card(11)], hasMore: false });
  await nextOldPage;
  await completed();
  assert.equal(page.state.aiSummary.summary, '乙的总结');
  assert.equal(page.state.aiSummary.sourceCount, 1);
  assert.equal(page.state.aiSummary.keyword, '乙');
  assert.equal(page.state.aiSummary.filter, 2);
  assert.equal(page.state.current, 1);
  assert.deepEqual(page.state.list.map(item => item.contentId), [21]);
});

test('guest keyword search loads the public results without calling authenticated AI search', async t => {
  const { requests, navigation } = installTestNetwork(t);
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const page = createViewController(require('../src/pages/search-result/index.controller.ts').default);
  page.methods.onLoad({ keyword: '公开帖子' });
  assert.deepEqual(requests.map(call => new URL(call.url).pathname), ['/search/content']);
  requests[0].success({ statusCode: 200, data: { code: 200, data: {
    list: [{ contentId: 21, contentType: 1, title: '公开帖子' }], hasMore: false,
  } } });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(page.state.list.map(item => item.contentId), [21]);
  assert.match(page.state.aiSummary.errorMessage, /登录/);
  assert.deepEqual(navigation, []);
});

test('a pending page cannot repopulate successfully cleared browsing history', async t => {
  const { requests } = installTestNetwork(t);
  global.wx.showModal = async () => ({ confirm: true });
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const page = createViewController(require('../src/pages/browse-history/index.controller.ts').default);
  page.controller.setData({ list: [{ contentId: 21 }], loading: false });
  const paged = page.methods.loadMore();
  const clear = page.methods.onClearTap();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests[0].data.current, 2);
  assert.equal(requests[1].method, 'DELETE');
  assert.match(requests[1].url, /\/user\/browse\/history\/clear$/);
  requests[1].success({ statusCode: 200, data: { code: 200 } });
  await clear;
  requests[0].success({ statusCode: 200, data: { code: 200, data: {
    list: [{ contentId: 22, contentType: 1, title: 'Old entry' }], hasMore: false,
  } } });
  await paged;
  assert.deepEqual(page.state.list, []);
  assert.equal(page.state.current, 1);
  assert.equal(page.state.loadingMore, false);
  assert.equal(page.state.finished, true);
});

test('a real answer audit payload opens the answer using its resolved question ID', async t => {
  const { requests, navigation } = installTestNetwork(t);
  global.wx.showModal = async () => ({ confirm: true });
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const page = createViewController(require('../src/pages/notification/index.controller.ts').default);
  const item = { id: 2, type: 'ANSWER_AUDIT_RESULT', payload: '{"answerId":109}', read: true };
  page.controller.setData({ list: [item] });
  const tap = page.methods.onItemTap({ currentTarget: { dataset: { id: item.id, payload: item.payload } } });
  const lookup = requests.find(call => call.url.endsWith('/answer/109'));
  if (lookup) lookup.success({ statusCode: 200, data: { code: 200, data: { answerId: 109, questionId: 209 } } });
  await tap;
  assert.deepEqual(navigation.map(entry => entry.url), ['/pages/answer-detail/index?questionId=209&answerId=109']);
});

test('returning from a successful unlike refreshes the liked list', async t => {
  const { requests } = installTestNetwork(t);
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const { setContentLike } = require('../src/services/interaction.service.ts');
  const page = createViewController(require('../src/pages/my-liked/index.controller.ts').default);
  page.controller.setData({ list: [{ contentId: 21, liked: true }], loading: false });
  page.methods.onShow();
  const change = setContentLike(21, false);
  requests[0].success({ statusCode: 200, data: { code: 200, data: { isLiked: false } } });
  assert.equal((await change).ok, true);
  page.methods.onShow();
  assert.match(requests[1]?.url || '', /\/user\/content\/my\/liked$/);
  requests[1].success({ statusCode: 200, data: { code: 200, data: { list: [], hasMore: false } } });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(page.state.list, []);
});

test('a pending like from one question view cannot lock another view after changing account', async t => {
  const { requests } = installTestNetwork(t);
  const { setToken } = require('../src/utils/storage.ts');
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const definition = require('../src/pages/detail-pro/index.controller.ts').default;
  const first = createViewController(definition);
  const second = createViewController(definition);
  for (const page of [first, second]) {
    page.controller.setData({ answers: [{ answerId: 109, liked: false, likeCount: 0 }] });
  }
  const tap = { currentTarget: { dataset: { answerId: 109 } } };
  setToken('test-account-a');
  const oldRequest = first.methods.onAnswerLike(tap);
  setToken('test-account-b');
  const newRequest = second.methods.onAnswerLike(tap);
  assert.equal(requests.length, 2);
  const response = { statusCode: 200, data: { code: 200, data: { isLiked: true, likedCount: 2 } } };
  requests[1].success(response);
  await newRequest;
  assert.equal(second.state.answers[0].liked, true);
  requests[0].success(response);
  await oldRequest;
});

test('the notification tab clears the previous account and ignores its late response', async t => {
  const { requests } = installTestNetwork(t);
  const { setToken } = require('../src/utils/storage.ts');
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const definition = require('../src/pages/notification/index.controller.ts').default;
  const page = createViewController(definition, { platform: {
    createIntersectionObserver: () => ({ relativeToViewport() { return this; }, observe() {}, disconnect() {} }),
  } });
  const audit = (id, content) => ({ id, type: 'CONTENT_AUDIT_RESULT', content, isRead: 0 });
  const reply = (call, notice) => call.success({ statusCode: 200, data: { code: 200, data: {
    list: [notice], hasMore: false,
  } } });
  setToken('test-account-a');
  page.methods.onLoad();
  const firstList = requests.find(call => call.url.endsWith('/notification/list'));
  page.controller.setData({ list: [{ id: 11, content: 'A only', read: true }] });
  page.methods.onHide();
  setToken('test-account-b');
  page.methods.onShow();
  assert.deepEqual(page.state.list, []);
  const secondList = requests.find(call => call.url.endsWith('/notification/list') && call !== firstList);
  assert.ok(secondList, 'B receives a fresh notification list request');
  reply(secondList, audit(22, 'B only'));
  reply(firstList, audit(11, 'A only'));
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(page.state.list.map(row => row.content), ['B only']);
  page.methods.onUnload();
});

test('comment notification detail cannot reuse another account’s cached comment thread', t => {
  installTestNetwork(t);
  const { setToken } = require('../src/utils/storage.ts');
  const { rememberNotificationTarget, takeNotificationTarget } = require('../src/services/notification-interaction.service.ts');
  const target = { contentId: 208, contentType: 1, commentId: 507, comments: [] };
  setToken('test-account-a');
  rememberNotificationTarget(target);
  setToken('test-account-b');
  assert.equal(takeNotificationTarget(208, 507), undefined);
  rememberNotificationTarget(target);
  assert.deepEqual(takeNotificationTarget(208, 507), target);
  assert.equal(takeNotificationTarget(208, 507), undefined);
});

test('the interaction notification page drops existing rows on account change', t => {
  const { requests } = installTestNetwork(t);
  const { setToken } = require('../src/utils/storage.ts');
  const { createViewController } = require('../src/runtime/view-controller.ts');
  const page = createViewController(require('../src/pages/notification-interaction/index.controller.ts').default);
  setToken('test-account-a');
  page.methods.onLoad({ category: 'comment' });
  page.methods.onShow();
  page.controller.setData({ list: [{ id: 21 }], visibleList: [{ id: 21 }], hasUnread: true });
  page.methods.onHide();
  setToken('test-account-b');
  page.methods.onShow();
  assert.deepEqual(page.state.list, []);
  assert.deepEqual(page.state.visibleList, []);
  assert.equal(page.state.hasUnread, false);
  assert.equal(requests.filter(call => call.url.endsWith('/notification/list')).length, 2);
  page.methods.onUnload();
});
