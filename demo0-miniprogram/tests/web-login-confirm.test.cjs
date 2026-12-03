const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { compileProduction } = require('./production-compiler.cjs');

const challenge = 'abcdefghijklmnopqrstuv';
const confirmPath = `/user/web-login/challenges/${challenge}/confirm`;
const flush = () => new Promise(resolve => setImmediate(resolve));

function loadPage(t) {
  const requests = [];
  const navigations = [];
  const storage = new Map([['authorization', 'previous-phone-session']]);
  const previous = { wx: global.wx, Page: global.Page, getCurrentPages: global.getCurrentPages };
  global.wx = {
    getStorageSync: key => storage.get(key),
    setStorageSync: (key, value) => storage.set(key, value),
    removeStorageSync: key => storage.delete(key),
    getAccountInfoSync: () => ({ miniProgram: { appId: 'test-app-id' } }),
    getSystemInfoSync: () => ({ platform: 'devtools' }),
    login: options => options.success({ code: 'local-fixture-wechat-code' }),
    request: options => requests.push(options),
    navigateTo: options => { navigations.push(options.url); options.complete?.(); },
  };
  global.getCurrentPages = () => [{ route: 'pages/web-login-confirm/index' }];
  let definition;
  global.Page = value => { definition = value; };
  const build = compileProduction('miniprogram/pages/web-login-confirm/index.ts');
  t.after(() => { build.cleanup(); Object.assign(global, previous); });
  require(build.entry);
  const page = Object.create(definition);
  page.data = structuredClone(definition.data);
  page.setData = update => Object.assign(page.data, update);
  const request = require(path.resolve(path.dirname(build.entry), '../../utils/request.js')).request;
  return { page, requests, navigations, storage, request };
}

function respond(request, data, statusCode = 200, code = 200) {
  request.success({ statusCode, data: { code, data } });
}

test('an invalid QR scene never confirms a challenge', async t => {
  const { page, requests } = loadPage(t);
  page.onLoad({ scene: `${challenge}?user=7` });
  await page.confirmWebLogin();
  assert.equal(requests.length, 0);
  assert.match(page.data.message, /登录码无效/);
});

test('confirmation sends one authenticated request even if tapped repeatedly', async t => {
  const { page, requests } = loadPage(t);
  page.onLoad({ scene: challenge });
  const confirming = page.confirmWebLogin();
  await page.confirmWebLogin();
  assert.equal(requests.length, 1);
  assert.equal(page.data.pending, true);
  assert.equal(new URL(requests[0].url).pathname, confirmPath);
  assert.equal(requests[0].header.authorization, 'previous-phone-session');
  respond(requests[0], 'CONFIRMED');
  await confirming;
  await page.confirmWebLogin();
  assert.equal(page.data.finished, true);
  assert.equal(page.data.pending, false);
  assert.equal(requests.length, 1);
});

for (const status of [401, 200]) {
  test(`expired phone login retains the QR scene and uses a refreshed session (HTTP ${status})`, async t => {
    const { page, requests, navigations, storage } = loadPage(t);
    page.onLoad({ scene: challenge });
    const confirming = page.confirmWebLogin();
    respond(requests[0], null, status, 401);
    await confirming;
    assert.deepEqual(navigations, []);
    assert.equal(storage.has('authorization'), false);
    assert.equal(page.data.challengeId, challenge);
    assert.equal(page.data.finished, false);
    assert.match(page.data.message, /登录已失效/);

    const retry = page.confirmWebLogin();
    await flush();
    assert.equal(new URL(requests[1].url).pathname, '/user/login');
    respond(requests[1], { id: 7, token: 'refreshed-phone-session' });
    await flush();
    assert.equal(new URL(requests[2].url).pathname, confirmPath);
    assert.equal(requests[2].header.authorization, 'refreshed-phone-session');
    respond(requests[2], 'CONFIRMED');
    await retry;
    assert.equal(page.data.finished, true);
  });
}

test('ordinary unauthorized requests still navigate to the login page', async t => {
  const { request, requests, navigations, storage } = loadPage(t);
  const response = request({ url: '/user/info' });
  respond(requests[0], null, 401, 401);
  await response;
  assert.deepEqual(navigations, ['/pages/login/index']);
  assert.equal(storage.has('authorization'), false);
});
