const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function loadMine(t, options = {}) {
  const { auditStatus = 1, profileAuthStatus = 2, missingDepartment = false, failInfo = false } = options;
  let definition;
  const requests = [];
  const navigations = [];
  const tabbar = { selected: 0, unread: 0,
    setSelected(index) { this.selected = index; },
    setUnread(count) { this.unread = count; },
  };
  const fixtures = {
    '/user/info': { userId: 12, nickName: '校友', avatarUrl: 'https://example.test/avatar.png' },
    '/user/auth/status': { auditStatus },
    '/user/12/profile': { userId: 12, nickName: '校友', authStatus: profileAuthStatus,
      quantaDepartment: missingDepartment ? '' : '后端部', quantaBatch: '2025',
      contentCount: 30, followingCount: 8, followerCount: 2, isSelf: true },
    '/user/auth/detail': { identityType: 1, realName: '测试成员', schoolId: 'test-12',
      quantaDepartment: missingDepartment ? '' : '后端部', quantaBatch: '2025', auditStatus: 1 },
    '/notification/unreadCount': 7,
  };
  global.wx = {
    getStorageSync: key => key === 'LOGIN_USER_ID' ? 12 : 'local-test-token',
    getSystemInfoSync: () => ({ platform: 'devtools' }),
    request(request) {
      const pathname = new URL(request.url).pathname;
      requests.push(pathname);
      assert.ok(Object.hasOwn(fixtures, pathname), `unexpected request ${pathname}`);
      if (failInfo && pathname === '/user/info') {
        request.fail({ errMsg: 'request:fail network unavailable' });
        return;
      }
      request.success({ statusCode: 200, header: {}, data: { code: 200, msg: 'ok', data: fixtures[pathname] } });
    },
    navigateTo: ({ url }) => navigations.push(url),
    showToast() {},
  };
  global.Page = page => { definition = page; };
  const build = compileProduction('miniprogram/pages/mine/index.ts');
  require(build.entry);
  t.after(() => { build.cleanup(); delete global.Page; delete global.wx; });
  const page = Object.create(definition);
  page.data = { ...definition.data };
  page.setData = patch => Object.assign(page.data, patch);
  page.getTabBar = () => tabbar;
  return { page, requests, navigations, tabbar };
}

test('complete verified profile hides the completion prompt and presents the actual certification state', async t => {
  const { page } = loadMine(t);
  await page.loadUserProfile();
  assert.equal(page.data.profileCompletenessFilled, 5);
  assert.equal(page.data.profileCompletenessVisible, false);
  assert.equal(page.data.headerAuthBadgeText, '已认证');
  assert.equal(page.data.functionEntries.length, 1);
  assert.equal(page.data.functionEntries[0].subtitle, '已认证');
});

test('mine reserves the measured custom navigation height without accepting invalid metrics', t => {
  const { page } = loadMine(t);
  assert.equal(typeof page.onNavMetrics, 'function');
  page.onNavMetrics({ detail: { totalHeight: 91 } });
  assert.equal(page.data.navBarTotal, 91);
  page.onNavMetrics({ detail: { totalHeight: NaN } });
  assert.equal(page.data.navBarTotal, 91);
});

test('incomplete verified profile keeps the prompt and routes to editing rather than requesting certification again', async t => {
  const { page, navigations } = loadMine(t, { missingDepartment: true });
  await page.loadUserProfile();
  assert.equal(page.data.profileCompletenessFilled, 4);
  assert.equal(page.data.profileCompletenessVisible, true);
  page.onCompletenessTap();
  assert.deepEqual(navigations, ['/pages/profile-edit/index']);
});

test('pending and rejected certifications never show a successful status in the certification row', async t => {
  for (const fixture of [
    { auditStatus: 0, profileAuthStatus: 1, want: '审核中' },
    { auditStatus: 2, profileAuthStatus: 3, want: '审核不通过' },
  ]) {
    await t.test(fixture.want, async t => {
      const { page, navigations } = loadMine(t, fixture);
      await page.loadUserProfile();
      assert.equal(page.data.profileAuthVerified, false);
      assert.equal(page.data.profileCompletenessVisible, true);
      assert.equal(page.data.functionEntries.length, 1);
      assert.equal(page.data.functionEntries[0].subtitle, fixture.want);
      page.onCompletenessTap();
      assert.deepEqual(navigations, ['/pages/profile-edit/index?intent=verify']);
    });
  }
});

test('profile request failure clears stale verification presentation and exposes a retryable error', async t => {
  const { page } = loadMine(t, { failInfo: true });
  page.data.functionEntries = [{ key: 'auth', subtitle: '已认证' }];
  await page.loadUserProfile();
  assert.equal(page.data.profileLoading, false);
  assert.equal(page.data.profileErrorType, 'network');
  assert.equal(page.data.profileCompletenessVisible, false);
  assert.equal(page.data.functionEntries[0].subtitle, '暂不可用');
});

test('explicit audit state takes precedence over a stale approved public-profile display', async t => {
  for (const fixture of [
    { auditStatus: 0, want: '审核中' },
    { auditStatus: 2, want: '审核不通过' },
    { auditStatus: -1, want: '未认证' },
  ]) {
    await t.test(fixture.want, async t => {
      const { page, navigations } = loadMine(t, { ...fixture, profileAuthStatus: 2 });
      await page.loadUserProfile();
      assert.equal(page.data.functionEntries[0].subtitle, fixture.want);
      assert.equal(page.data.profileAuthVerified, false);
      assert.equal(page.data.profileCompletenessFilled, 4);
      page.onCompletenessTap();
      assert.deepEqual(navigations, ['/pages/profile-edit/index?intent=verify']);
    });
  }
});

test('page entry routes remain usable and the bottom message indicator refreshes once per show', async t => {
  const { page, requests, navigations, tabbar } = loadMine(t);
  page.onLoad();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(page.data.assetEntries.map(entry => entry.key), ['posts', 'collect', 'likes', 'history']);
  for (const key of ['posts', 'collect', 'likes', 'history']) {
    page.onAssetTap({ currentTarget: { dataset: { key } } });
  }
  page.onAuthTap();
  assert.deepEqual(navigations, [
    '/pages/my-content/index', '/pages/my-collect/index', '/pages/my-liked/index',
    '/pages/browse-history/index', '/pages/profile-edit/index?intent=verify',
  ]);
  page.onShow();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(tabbar.selected, 3);
  assert.equal(tabbar.unread, 7);
  assert.equal(requests.filter(path => path === '/notification/unreadCount').length, 1);
});
