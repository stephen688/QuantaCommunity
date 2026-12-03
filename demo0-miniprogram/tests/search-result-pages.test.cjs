const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

const flush = () => new Promise((resolve) => setImmediate(resolve));

function respond(request, data, code = 200) {
  request.success({ statusCode: 200, data: { code, data, msg: '请求失败' } });
}

function loadPage(t, entry, options = {}) {
  let definition;
  const requests = [];
  const navigations = [];
  const toasts = [];
  const pages = options.pages || [{}, {}];
  const previous = {
    wx: global.wx,
    Page: global.Page,
    getCurrentPages: global.getCurrentPages,
  };
  global.wx = {
    getStorageSync: () => 'test-token',
    getSystemInfoSync: () => ({ platform: 'devtools' }),
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390 }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
    request: (request) => requests.push(request),
    navigateTo: (options) => navigations.push(options),
    redirectTo: (options) => navigations.push({ redirected: true, ...options }),
    navigateBack: (options) => navigations.push({ back: true, ...options }),
    pageScrollTo: () => {},
    stopPullDownRefresh: () => {},
    showToast: (options) => toasts.push(options),
    ...options.wx,
  };
  global.getCurrentPages = () => pages;
  global.Page = (page) => {
    definition = page;
  };

  const build = compileProduction(entry);
  require(build.entry);
  const page = Object.create(definition);
  page.data = structuredClone(definition.data);
  page.setData = (patch, callback) => {
    Object.assign(page.data, patch);
    callback?.();
  };

  t.after(() => {
    build.cleanup();
    global.wx = previous.wx;
    global.Page = previous.Page;
    global.getCurrentPages = previous.getCurrentPages;
  });

  return { page, requests, navigations, toasts };
}

function loadComponent(t, entry, wxOverrides = {}) {
  let definition;
  const previous = { wx: global.wx, Component: global.Component };
  global.wx = {
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390, windowHeight: 844 }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
    ...wxOverrides,
  };
  global.Component = (component) => {
    definition = component;
  };
  const build = compileProduction(entry);
  require(build.entry);
  t.after(() => {
    build.cleanup();
    global.wx = previous.wx;
    global.Component = previous.Component;
  });
  return definition;
}

test('direct result entry falls back to search while preserving keyword and filter', (t) => {
  const runtime = loadPage(t, 'miniprogram/pages/search-result/index.ts', { pages: [{}] });
  runtime.page.onLoad({ keyword: 'Java%20%E9%A1%B9%E7%9B%AE', contentType: '2' });

  runtime.page.onBackToSearch();

  assert.deepEqual(runtime.navigations[0], {
    url: '/pages/search/index?keyword=Java%20%E9%A1%B9%E7%9B%AE&contentType=2',
  });
});

test('result summary navigation carries the active filter into the detail route', (t) => {
  const runtime = loadPage(t, 'miniprogram/pages/search-result/index.ts');
  runtime.page.setData({ keyword: 'Java 项目', filter: 2 });

  runtime.page.onAiSummaryTap();

  assert.equal(
    runtime.navigations[0].url,
    '/pages/search-ai-detail/index?keyword=Java%20%E9%A1%B9%E7%9B%AE&contentType=2',
  );
});

test('direct AI detail entry falls back to search with its keyword and filter', (t) => {
  const runtime = loadPage(t, 'miniprogram/pages/search-ai-detail/index.ts', { pages: [{}] });
  runtime.page.onLoad({ keyword: 'Java%20%E9%A1%B9%E7%9B%AE', contentType: '1' });

  runtime.page.onBackToSearch();

  assert.deepEqual(runtime.navigations[0], {
    url: '/pages/search/index?keyword=Java%20%E9%A1%B9%E7%9B%AE&contentType=1',
  });
});

test('Quanta navbar emits measured native metrics and a back event without drawing a capsule', (t) => {
  const definition = loadComponent(t, 'miniprogram/components/quanta-navbar/index.ts');
  const events = [];
  const instance = {
    data: { ...definition.data, title: '搜索结果' },
    setData(patch) {
      Object.assign(this.data, patch);
    },
    triggerEvent(name, detail) {
      events.push({ name, detail });
    },
    ...definition.methods,
  };

  definition.lifetimes.attached.call(instance);
  instance.onBack();

  const metricEvent = events.find((event) => event.name === 'metrics');
  assert.equal(metricEvent.detail.statusBarHeight, 47);
  assert.equal(metricEvent.detail.navBarHeight, 44);
  assert.equal(metricEvent.detail.totalHeight, 91);
  assert.deepEqual(events.at(-1), { name: 'back', detail: undefined });
});

test('AI detail keeps the mapped source count and renders only parsed summary content', async (t) => {
  const runtime = loadPage(t, 'miniprogram/pages/search-ai-detail/index.ts');
  runtime.page.onLoad({ keyword: 'Java%20%E9%A1%B9%E7%9B%AE', contentType: '2' });

  const request = runtime.requests.find((item) => item.url.endsWith('/rag/search'));
  respond(request, {
    aiAnswer: {
      enabled: true,
      content: 'Java 项目概览\n\n## 关键结论\n事务边界需要保持清晰。\n\n## 建议\n先确认调用链。',
    },
    total: 42,
    list: [],
    hasMore: false,
  });
  await flush();

  assert.equal(runtime.page.data.sourceCount, 42);
  assert.deepEqual(runtime.page.data.summaryBlocks, [
    { kind: 'paragraph', text: 'Java 项目概览' },
    { kind: 'heading', text: '关键结论' },
    { kind: 'paragraph', text: '事务边界需要保持清晰。' },
    { kind: 'heading', text: '建议' },
    { kind: 'paragraph', text: '先确认调用链。' },
  ]);
});

test('a newer AI detail request wins when an older response arrives later', async (t) => {
  const runtime = loadPage(t, 'miniprogram/pages/search-ai-detail/index.ts');
  runtime.page.onLoad({ keyword: '旧关键词' });
  const first = runtime.requests.at(-1);
  runtime.page.load();
  const second = runtime.requests.at(-1);

  respond(second, {
    aiAnswer: { enabled: true, content: '新摘要' },
    total: 2,
    list: [],
    hasMore: false,
  });
  respond(first, {
    aiAnswer: { enabled: true, content: '旧摘要' },
    total: 1,
    list: [],
    hasMore: false,
  });
  await flush();

  assert.equal(runtime.page.data.summary, '新摘要');
  assert.equal(runtime.page.data.sourceCount, 2);
});

test('editing a result updates the existing search entrance before returning', (t) => {
  const search = { route: 'pages/search/index', data: { inputValue: '旧关键词' },
    setData(patch) { Object.assign(this.data, patch); } };
  const runtime = loadPage(t, 'miniprogram/pages/search-result/index.ts', { pages: [search, {}] });
  runtime.page.setData({ keyword: 'Java 项目', filter: 2 });
  runtime.page.onBackToSearch();
  assert.equal(search.data.inputValue, 'Java 项目');
  assert.equal(search.data.searchFilter, 2);
  assert.deepEqual(runtime.navigations, [{ back: true }]);
});

test('editing a result entered from another page opens search instead of returning to that page', (t) => {
  const runtime = loadPage(t, 'miniprogram/pages/search-result/index.ts', { pages: [{route:'pages/mine/index'}, {}] });
  runtime.page.setData({ keyword: 'Java 项目', filter: 2 });
  runtime.page.onBackToSearch();
  assert.deepEqual(runtime.navigations, [{redirected:true, url:'/pages/search/index?keyword=Java%20%E9%A1%B9%E7%9B%AE&contentType=2'}]);
});

test('search entrance consumes an edit context and passes its filter to the next search', (t) => {
  const runtime = loadPage(t, 'miniprogram/pages/search/index.ts');
  runtime.page.onLoad({ keyword:'Java%20%E9%A1%B9%E7%9B%AE', contentType:'2' });
  assert.equal(runtime.page.data.inputValue, 'Java 项目');
  runtime.page.onSearchConfirm({ detail:{value:'Java 事务'} });
  assert.equal(runtime.navigations[0].url, '/pages/search-result/index?keyword=Java%20%E4%BA%8B%E5%8A%A1&contentType=2');
});
