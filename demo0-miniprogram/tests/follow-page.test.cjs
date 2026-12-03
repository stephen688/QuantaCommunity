const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function loadFollow(t, wxOverrides = {}) {
  let definition;
  const requests = [];
  global.wx = {
    getStorageSync: () => 'local-test-token',
    getSystemInfoSync: () => ({ platform: 'devtools' }),
    request: options => requests.push(options),
    pageScrollTo() {}, showToast() {},
    ...wxOverrides,
  };
  global.Page = page => { definition = page; };
  const build = compileProduction('miniprogram/pages/follow/index.ts');
  require(build.entry);
  t.after(() => { build.cleanup(); delete global.Page; delete global.wx; });
  const page = Object.create(definition);
  page.data = { ...definition.data, list: [] };
  page.setData = patch => Object.assign(page.data, patch);
  return { page, requests };
}

test('follow custom navigation reserves the real status bar and capsule space before requesting data', t => {
  const { page, requests } = loadFollow(t, {
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390 }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
  });
  page.onLoad();
  assert.equal(page.data.statusBarHeight, 47);
  assert.equal(page.data.navBarHeight, 44);
  assert.equal(page.data.navBarTotal, 91);
  assert.ok(page.data.navContentWidth + 16 < 296, 'brand must stop before the native capsule');
  assert.equal(requests.length, 1, 'navigation initialization must not prevent the feed request');
});

test('follow remains usable when device layout APIs are unavailable', t => {
  const { page, requests } = loadFollow(t);
  assert.doesNotThrow(() => page.onLoad());
  assert.equal(page.data.navBarTotal, 68);
  assert.equal(requests.length, 1);
});
