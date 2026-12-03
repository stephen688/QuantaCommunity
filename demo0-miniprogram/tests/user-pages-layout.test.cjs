const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { compileProduction } = require('./production-compiler.cjs');

function loadPage(t, name) {
  const previous = { Page: global.Page, wx: global.wx, getCurrentPages: global.getCurrentPages };
  t.after(() => Object.assign(global, previous));
  let definition;
  const actions = [];
  let stack = [{}];
  global.wx = {
    getStorageSync: () => '',
    getAccountInfoSync: () => ({ miniProgram: { appId: 'touristappid' } }),
    navigateBack: () => actions.push('back'),
    switchTab: ({ url }) => actions.push(url),
    setNavigationBarTitle: () => {},
  };
  global.getCurrentPages = () => stack;
  global.Page = value => { definition = value; };
  const build = compileProduction(`miniprogram/pages/${name}/index.ts`);
  t.after(build.cleanup);
  require(build.entry);
  const page = { ...definition, data: structuredClone(definition.data), setData(patch) { Object.assign(this.data, patch); } };
  return { page, actions, setStack: value => { stack = value; } };
}

for (const name of ['user-profile', 'profile-edit']) {
  test(`${name} uses measured navigation and returns safely from a direct entry`, t => {
    const { page, actions, setStack } = loadPage(t, name);
    assert.equal(typeof page.onNavMetrics, 'function');
    page.onNavMetrics({ detail: { totalHeight: 91 } });
    page.onNavMetrics({ detail: { totalHeight: -4 } });
    assert.equal(page.data.navBarTotal, 91);
    page.onBack();
    assert.equal(actions.at(-1), '/pages/mine/index');
    setStack([{}, {}]);
    page.onBack();
    assert.equal(actions.at(-1), 'back');
  });
}

test('edit and verification entrances select the correct custom navigation title', t => {
  const { page } = loadPage(t, 'profile-edit');
  page.reload = async () => {};
  page.onLoad({ intent: 'verify' });
  assert.equal(page.data.navTitle, '实名认证');
  assert.equal(page.data.verifyMode, true);
  page.onLoad({});
  assert.equal(page.data.navTitle, '编辑资料');
  assert.equal(page.data.verifyMode, false);
});

test('editor keyboard events update the save-bar inset and ignore invalid heights', t => {
  const { page } = loadPage(t, 'profile-edit');
  assert.equal(typeof page.onEditorKeyboardHeightChange, 'function');
  page.onEditorKeyboardHeightChange({ detail: { height: 280 } });
  assert.equal(page.data.keyboardInset, 280);
  page.onEditorKeyboardHeightChange({ detail: { height: NaN } });
  assert.equal(page.data.keyboardInset, 280);
  page.onEditorKeyboardHeightChange({ detail: { height: 0 } });
  assert.equal(page.data.keyboardInset, 0);
});

function loadUploader(t, props = {}) {
  const previous = { Component: global.Component, wx: global.wx };
  t.after(() => Object.assign(global, previous));
  let definition, chooser, finishUpload;
  const uploads = [], events = [];
  global.wx = { chooseMedia: options => { chooser = options; }, showToast: () => {} };
  global.Component = value => { definition = value; };
  const build = compileProduction('miniprogram/components/media-uploader/index.ts');
  t.after(build.cleanup);
  const service = require(path.resolve(path.dirname(build.entry), '../../services/upload.service.js'));
  service.uploadImage = file => { uploads.push(file); return new Promise(resolve => { finishUpload = resolve; }); };
  require(build.entry);
  const defaults = Object.fromEntries(Object.entries(definition.properties).map(([key, value]) => [key, value.value]));
  const component = {
    ...definition.methods,
    data: { ...definition.data, ...defaults, variant: 'avatar', theme: 'quanta', maxCount: 1, value: ['https://example.test/old.jpg'], ...props },
    setData(patch, callback) { Object.assign(this.data, patch); callback?.(); },
    triggerEvent(name, detail) { events.push({ name, detail }); },
  };
  definition.lifetimes.attached.call(component);
  return { component, events, uploads, choose: () => chooser, finish: result => finishUpload(result) };
}

test('cancelling avatar replacement keeps the existing URL and emits no change', t => {
  const { component, events, uploads, choose } = loadUploader(t);
  assert.equal(component.data.canReplace, true);
  component.onReplace();
  assert.equal(choose().count, 1);
  choose().fail?.({ errMsg: 'chooseMedia:fail cancel' });
  assert.equal(component.data.slots[0].remoteUrl, 'https://example.test/old.jpg');
  assert.equal(events.filter(event => event.name === 'change').length, 0);
  assert.equal(uploads.length, 0);
});

test('replacement publishes only the uploaded URL and prevents a second selection while uploading', async t => {
  const { component, events, uploads, choose, finish } = loadUploader(t);
  assert.equal(typeof component.onReplace, 'function');
  component.onReplace();
  choose().success({ tempFiles: [{ tempFilePath: '/local/avatar.jpg' }] });
  assert.equal(component.data.slots.length, 1);
  assert.equal(component.data.slots[0].status, 'uploading');
  assert.equal(component.data.canReplace, false);
  assert.deepEqual(uploads, ['/local/avatar.jpg']);
  assert.equal(events.filter(event => event.name === 'change').length, 0);
  finish({ ok: true, data: 'https://example.test/new.jpg' });
  await Promise.resolve();
  assert.deepEqual(events.find(event => event.name === 'change').detail.value, ['https://example.test/new.jpg']);
  assert.equal(component.data.canReplace, true);
});

test('failed avatar replacement exposes retry state without returning a local path as saved data', async t => {
  const { component, events, choose, finish } = loadUploader(t);
  assert.equal(typeof component.onReplace, 'function');
  component.onReplace();
  choose().success({ tempFiles: [{ tempFilePath: '/local/avatar.jpg' }] });
  finish({ ok: false, message: '上传失败' });
  await Promise.resolve();
  assert.equal(component.data.slots[0].status, 'error');
  assert.deepEqual(events.find(event => event.name === 'change').detail.value, []);
  assert.equal(events.at(-1).detail.hasError, true);
});

test('legacy and disabled avatar uploaders do not expose replacement', t => {
  for (const props of [{ theme: '' }, { disabled: true }]) {
    const { component, choose } = loadUploader(t, props);
    assert.equal(component.data.canReplace, false);
    component.onReplace();
    assert.equal(choose(), undefined);
  }
});

test('retrying a failed avatar upload blocks replacement until the retry finishes', async t => {
  const { component, choose, finish } = loadUploader(t);
  component.onReplace();
  choose().success({ tempFiles: [{ tempFilePath: '/local/avatar.jpg' }] });
  finish({ ok: false, message: '上传失败' });
  await Promise.resolve();
  assert.equal(component.data.canReplace, true);
  component.onRetry({ currentTarget: { dataset: { id: component.data.slots[0].id } } });
  assert.equal(component.data.canReplace, false);
  finish({ ok: true, data: 'https://example.test/retry.jpg' });
  await Promise.resolve();
  assert.equal(component.data.canReplace, true);
});
