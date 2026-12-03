const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

const flush = () => new Promise((resolve) => setImmediate(resolve));

function respond(request, data, code = 200) {
  request.success({ statusCode: 200, data: { code, data, msg: '请求失败' } });
}

function loadPage(t, overrides = {}) {
  let definition;
  const requests = [];
  const navigations = [];
  const toasts = [];
  let modalConfirm = true;
  let measuredHeight = 0;

  const wx = {
    getStorageSync: () => 'test-token',
    getSystemInfoSync: () => ({ platform: 'devtools' }),
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390 }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
    request: (options) => requests.push(options),
    navigateTo: (options) => navigations.push(options),
    navigateBack: () => navigations.push({ back: true }),
    showToast: (options) => toasts.push(options),
    showLoading() {},
    hideLoading() {},
    showModal: async () => ({ confirm: modalConfirm }),
    stopPullDownRefresh() {},
    createSelectorQuery: () => {
      let rectCallback;
      return {
      select() {
        return this;
      },
      boundingClientRect(callback) {
        rectCallback = callback;
        return this;
      },
      exec(callback) {
        rectCallback?.({ height: measuredHeight });
        callback?.([{ height: measuredHeight }]);
      },
      };
    },
    ...overrides,
  };

  const previousWx = global.wx;
  const previousPage = global.Page;
  const previousGetCurrentPages = global.getCurrentPages;
  global.wx = wx;
  global.getCurrentPages = () => [{}, {}];
  global.Page = (page) => {
    definition = page;
  };

  const build = compileProduction('miniprogram/pages/search/index.ts');
  require(build.entry);
  const page = Object.create(definition);
  page.data = structuredClone(definition.data);
  page.setData = (patch, callback) => {
    Object.assign(page.data, patch);
    callback?.();
  };

  t.after(() => {
    build.cleanup();
    global.wx = previousWx;
    global.Page = previousPage;
    global.getCurrentPages = previousGetCurrentPages;
  });

  return {
    page,
    requests,
    navigations,
    toasts,
    setModalConfirm(value) {
      modalConfirm = value;
    },
    setMeasuredHeight(value) {
      measuredHeight = value;
    },
  };
}

function loadComponent(t) {
  let definition;
  const previousComponent = global.Component;
  global.Component = (component) => {
    definition = component;
  };
  const build = compileProduction('miniprogram/components/search-input-bar/index.ts');
  require(build.entry);
  t.after(() => {
    build.cleanup();
    global.Component = previousComponent;
  });
  return definition;
}

function makeComponent(definition, properties = {}) {
  const events = [];
  const defaults = Object.fromEntries(
    Object.entries(definition.properties).map(([name, property]) => [name, property.value]),
  );
  const component = {
    data: { ...defaults, ...definition.data, ...properties },
    setData(patch) {
      Object.assign(this.data, patch);
    },
    triggerEvent(name, detail) {
      events.push({ name, detail });
    },
  };
  Object.assign(component, definition.methods);
  definition.lifetimes.attached.call(component);
  return { component, events };
}

test('search page limits recommendations while retaining numeric values and initializes safe navigation metrics', async (t) => {
  const runtime = loadPage(t);
  runtime.page.onLoad();

  assert.equal(runtime.page.data.statusBarHeight, 47);
  assert.equal(runtime.page.data.navBarHeight, 44);
  assert.equal(runtime.page.data.navBarTotal, 91);
  assert.equal(runtime.page.data.historyCollapsedHeight, 72.8);

  const trending = runtime.requests.find((request) => request.url.endsWith('/search/trending'));
  respond(trending, {
    hotKeywords: ['11111', 'Java', 'Spring', 'API', '小程序', '考研', 'extra'],
    hotQuestions: [
      { contentId: 1, title: '第一题', liked: 7 },
      { contentId: 2, title: '第二题', liked: 6 },
      { contentId: 3, title: '第三题', liked: 5 },
      { contentId: 4, title: '第四题', liked: 4 },
    ],
    hotAlumni: [
      { userId: 1, nickName: '甲' },
      { userId: 2, nickName: '乙' },
      { userId: 3, nickName: '丙' },
      { userId: 4, nickName: '丁' },
      { userId: 5, nickName: '戊' },
    ],
  });
  await flush();

  assert.deepEqual(runtime.page.data.hotKeywords, ['11111', 'Java', 'Spring', 'API', '小程序', '考研']);
  assert.equal(runtime.page.data.hotQuestions.length, 3);
  assert.equal(runtime.page.data.hotAlumni.length, 4);
  assert.equal(runtime.page.data.showHotRecommend, true);
});

test('search page refreshes history only after returning and keeps the typed keyword', async (t) => {
  const runtime = loadPage(t);
  runtime.page.onLoad();
  const initialHistory = runtime.requests.find((request) => request.url.endsWith('/search/history/keywords'));
  respond(initialHistory, ['Java', '11111']);
  const trending = runtime.requests.find((request) => request.url.endsWith('/search/trending'));
  respond(trending, { hotKeywords: [], hotQuestions: [], hotAlumni: [] });
  await flush();

  runtime.page.onShow();
  assert.equal(runtime.requests.filter((request) => request.url.endsWith('/search/history/keywords')).length, 1);
  runtime.page.onSearchInput({ detail: { value: '保留输入' } });
  runtime.page.onShow();
  const historyRequests = runtime.requests.filter((request) => request.url.endsWith('/search/history/keywords'));
  assert.equal(historyRequests.length, 2);
  assert.equal(runtime.page.data.inputValue, '保留输入');

  respond(historyRequests[1], ['11111', 'Java', '新历史']);
  await flush();
  assert.deepEqual(runtime.page.data.historyKeywords, ['11111', 'Java', '新历史']);

  runtime.page.onShow();
  runtime.page.onShow();
  const overlapping = runtime.requests.filter((request) => request.url.endsWith('/search/history/keywords'));
  assert.equal(overlapping.length, 4);
  respond(overlapping[2], ['过期历史']);
  respond(overlapping[3], ['最新历史']);
  await flush();
  assert.deepEqual(runtime.page.data.historyKeywords, ['最新历史']);
});

test('history measurement exposes expansion only when natural tag rows exceed the fixed two-row height', async (t) => {
  const runtime = loadPage(t);
  runtime.setMeasuredHeight(72.8);
  runtime.page.onLoad();
  const history = runtime.requests.find((request) => request.url.endsWith('/search/history/keywords'));
  respond(history, ['一', '二', '三']);
  await flush();
  assert.equal(runtime.page.data.historyCanExpand, false);
  assert.equal(runtime.page.data.historyExpanded, false);

  runtime.setMeasuredHeight(145.6);
  runtime.page.measureHistoryTags();
  assert.equal(runtime.page.data.historyCanExpand, true);
  runtime.page.onToggleHistory();
  assert.equal(runtime.page.data.historyExpanded, true);
});

test('clearing history resets expansion flags after a successful confirmation', async (t) => {
  const runtime = loadPage(t);
  runtime.page.onLoad();
  const history = runtime.requests.find((request) => request.url.endsWith('/search/history/keywords'));
  respond(history, ['Java', '11111']);
  await flush();
  runtime.page.setData({ historyCanExpand: true, historyExpanded: true });
  runtime.page.onClearHistory();
  await flush();
  const clear = runtime.requests.find((request) => request.url.endsWith('/search/history/clear'));
  respond(clear, undefined);
  await flush();
  assert.deepEqual(runtime.page.data.historyKeywords, []);
  assert.equal(runtime.page.data.historyCanExpand, false);
  assert.equal(runtime.page.data.historyExpanded, false);
});

test('history and hot keyword taps update input before navigating back to results', (t) => {
  const runtime = loadPage(t);
  runtime.page.onHistoryTap({ currentTarget: { dataset: { keyword: '11111' } } });
  assert.equal(runtime.page.data.inputValue, '11111');
  assert.equal(runtime.navigations[0].url, '/pages/search-result/index?keyword=11111');
  runtime.page.onHotKeywordTap({ currentTarget: { dataset: { keyword: 'Java 项目' } } });
  assert.equal(runtime.page.data.inputValue, 'Java 项目');
  assert.equal(runtime.navigations[1].url, '/pages/search-result/index?keyword=Java%20%E9%A1%B9%E7%9B%AE');
});

test('search navigation keeps fallback metrics when device APIs are unavailable', (t) => {
  const runtime = loadPage(t, {
    getWindowInfo: undefined,
    getMenuButtonBoundingClientRect: undefined,
    createSelectorQuery: undefined,
  });
  assert.doesNotThrow(() => runtime.page.onLoad());
  assert.equal(runtime.page.data.navBarTotal, 68);
  assert.equal(runtime.page.data.historyCollapsedHeight, 70);
});

test('a return refresh failure clears the initial history loading state when it supersedes the first request', async (t) => {
  const runtime = loadPage(t);
  runtime.page.onLoad();
  runtime.page.onShow();
  runtime.page.onShow();
  const historyRequests = runtime.requests.filter((request) => request.url.endsWith('/search/history/keywords'));
  assert.equal(historyRequests.length, 2);
  historyRequests[0].fail({ errMsg: 'request:fail' });
  historyRequests[1].fail({ errMsg: 'request:fail' });
  await flush();
  assert.equal(runtime.page.data.historyLoading, false);
  assert.equal(runtime.page.data.historyErrorType, 'network');
});

test('search input keeps the old cancel default and supports opt-in submit action', (t) => {
  const definition = loadComponent(t);
  const defaultBar = makeComponent(definition);
  defaultBar.component.onInput({ detail: { value: 'Java' } });
  defaultBar.component.onAction();
  assert.equal(defaultBar.events.at(-1).name, 'cancel');

  const quantaBar = makeComponent(definition, { theme: 'quanta', submitOnAction: true });
  quantaBar.component.onInput({ detail: { value: '  Java  ' } });
  assert.equal(quantaBar.component.data.actionText, '搜索');
  quantaBar.component.onConfirm({ detail: { value: '  Java  ' } });
  assert.deepEqual(quantaBar.events.at(-1), { name: 'confirm', detail: { value: 'Java' } });
  quantaBar.component.onAction();
  assert.deepEqual(quantaBar.events.at(-1), { name: 'confirm', detail: { value: 'Java' } });
  quantaBar.component.onClear();
  assert.deepEqual(quantaBar.events.slice(-2), [
    { name: 'input', detail: { value: '' } },
    { name: 'clear', detail: undefined },
  ]);
  assert.equal(quantaBar.component.data.actionText, '取消');
  quantaBar.component.onAction();
  assert.equal(quantaBar.events.at(-1).name, 'cancel');
});

test('disabled search input blocks input, submit, cancel, and clear actions', (t) => {
  const definition = loadComponent(t);
  const { component, events } = makeComponent(definition, { disabled: true, submitOnAction: true, value: 'Java' });
  component.onInput({ detail: { value: '新值' } });
  component.onConfirm({ detail: { value: 'Java' } });
  component.onAction();
  component.onClear();
  assert.equal(component.data.innerValue, 'Java');
  assert.deepEqual(events, []);
});
