const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function loadPage(t) {
  let definition;
  const navigations = [];
  global.wx = {
    getStorageSync() {}, showToast() {},
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390 }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
    navigateBack: options => { navigations.push('back'); options.fail?.(); },
    switchTab: options => navigations.push(options.url),
  };
  global.Page = config => { definition = config; };
  const build = compileProduction('miniprogram/pages/publish/index.ts');
  require(build.entry);
  t.after(() => { build.cleanup(); delete global.Page; delete global.wx; });
  const page = Object.create(definition);
  page.data = structuredClone(definition.data);
  page.setData = patch => Object.assign(page.data, patch);
  return { page, navigations };
}

test('publish navigation avoids the native capsule and switching category preserves the entered post', t => {
  const { page } = loadPage(t);
  page.onLoad({});
  assert.equal(page.data.navBarTotal, 91);
  assert.ok(195 + page.data.navTitleWidth / 2 < 296);
  page.onTitleInput({ detail: { value: '正在编辑的标题' } });
  page.onContentInput({ detail: { value: '正在编辑的正文' } });
  page.onTypeTap({ currentTarget: { dataset: { type: 2 } } });
  assert.equal(page.data.contentType, 2);
  assert.equal(page.data.contentPlaceholder, '补充背景、尝试过的方法和具体疑问');
  assert.equal(page.data.title, '正在编辑的标题');
  assert.equal(page.data.content, '正在编辑的正文');
  page.setData({ uploading: true });
  page.onTypeTap({ currentTarget: { dataset: { type: 1 } } });
  assert.equal(page.data.contentType, 2);
});

test('restored professional submission updates both editor prompts without losing its images', t => {
  const { page } = loadPage(t);
  page.applyPendingPayload({ payload: { contentType: 2, title: '专业标题', content: '详细描述', images: ['https://example.test/image.png'] } });
  assert.equal(page.data.contentPlaceholder, '补充背景、尝试过的方法和具体疑问');
  assert.equal(page.data.titlePlaceholder, '一句话说清你的问题');
  assert.deepEqual(page.data.images, ['https://example.test/image.png']);
});

test('editor keyboard events reserve space and custom back falls back to the home tab', t => {
  const { page, navigations } = loadPage(t);
  page.onEditorKeyboardHeightChange({ detail: { height: 280 } });
  assert.equal(page.data.keyboardInset, 280);
  page.onEditorKeyboardHeightChange({ detail: { height: 0 } });
  assert.equal(page.data.keyboardInset, 0);
  page.onBackTap();
  assert.deepEqual(navigations, ['back', '/pages/home/index']);
});
