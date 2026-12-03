const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function page(t, name, stackLength = 1) {
  const previous = { wx: global.wx, Page: global.Page, getCurrentPages: global.getCurrentPages };
  const navigations = [];
  let definition;
  global.wx = {
    getStorageSync: () => '',
    getAccountInfoSync: () => ({ miniProgram: { appId: 'touristappid' } }),
    navigateBack: options => navigations.push({ type: 'back', options }),
    switchTab: options => navigations.push({ type: 'tab', url: options.url }),
  };
  global.getCurrentPages = () => Array.from({ length: stackLength }, () => ({}));
  global.Page = value => { definition = value; };
  const build = compileProduction(`miniprogram/pages/${name}/index.ts`);
  t.after(() => { Object.assign(global, previous); build.cleanup(); });
  require(build.entry);
  const instance = Object.create(definition);
  instance.data = structuredClone(definition.data);
  instance.setData = update => Object.assign(instance.data, update);
  return { instance, navigations };
}

// Catches content jumping under the custom navigation after capsule measurement.
for (const name of ['detail-pro', 'answer-detail', 'publish-answer']) {
  test(`${name} reserves measured navigation height and ignores invalid metrics`, t => {
    const { instance } = page(t, name);
    instance.onNavMetrics({ detail: { totalHeight: 96 } });
    assert.equal(instance.data.navBarTotal, 96);
    for (const totalHeight of [0, -12, NaN, Infinity]) instance.onNavMetrics({ detail: { totalHeight } });
    assert.equal(instance.data.navBarTotal, 96);
  });

  // Catches direct-entry back buttons becoming dead ends without a page stack.
  test(`${name} returns to home when opened directly`, t => {
    const { instance, navigations } = page(t, name);
    instance.onBack();
    assert.deepEqual(navigations, [{ type: 'tab', url: '/pages/home/index' }]);
  });
}

test('custom navigation goes back when a previous page exists', t => {
  const { instance, navigations } = page(t, 'publish-answer', 2);
  instance.onBack();
  assert.equal(navigations.length, 1);
  assert.equal(navigations[0].type, 'back');
});

// Catches a publish footer left behind the keyboard or stuck above it after blur.
test('answer editor keyboard positioning preserves text and submission state', t => {
  const { instance } = page(t, 'publish-answer');
  instance.onBodyInput({ detail: { value: '我的回答' } });
  instance.onKeyboardHeightChange({ detail: { height: 310 } });
  assert.equal(instance.data.keyboardInset, 310);
  assert.equal(instance.data.body, '我的回答');
  assert.equal(instance.data.submitDisabled, false);
  instance.onInputBlur();
  assert.equal(instance.data.keyboardInset, 0);
  for (const height of [-5, NaN, Infinity]) {
    instance.onKeyboardHeightChange({ detail: { height } });
    assert.equal(instance.data.keyboardInset, 0);
  }
  instance.data.submitting = true;
  instance.onBodyInput({ detail: { value: '提交中的回答' } });
  instance.onKeyboardHeightChange({ detail: { height: 280 } });
  assert.equal(instance.data.submitDisabled, true);
  assert.equal(instance.data.body, '提交中的回答');
});
