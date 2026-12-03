const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

const item = { contentId: 69, contentType: 2, authorId: 24, authorName: '校友',
  likeCount: 0, collectCount: 0, commentCount: 0 };
const surfaces = [
  ['home card', 'miniprogram/pages/home/components/feed-card/index.ts', 'onMoreTap'],
  ['life detail', 'miniprogram/pages/detail-life/index.ts', 'onContentMore'],
  ['question detail', 'miniprogram/pages/detail-pro/index.ts', 'onContentMore'],
];

function load(t, entry, userId = 25) {
  let definition;
  const storage = new Map([['authorization', 'test-token'], ['LOGIN_USER_ID', userId]]);
  const sheets = [], modals = [], requests = [], events = [];
  const previous = { wx: global.wx, Component: global.Component, Page: global.Page };
  global.wx = {
    getStorageSync: key => storage.get(key), setStorageSync: (key, value) => storage.set(key, value),
    getSystemInfoSync: () => ({ platform: 'devtools' }), showToast() {}, navigateTo() {},
    showActionSheet: options => sheets.push(options), showModal: options => modals.push(options),
    request: options => requests.push(options),
  };
  global.Component = global.Page = value => { definition = value; };
  const build = compileProduction(entry);
  t.after(() => { build.cleanup(); Object.assign(global, previous); });
  require(build.entry);
  const instance = { ...(definition.methods || definition),
    data: { ...structuredClone(definition.data), item: { ...item }, detail: { ...item },
      contentIdNum: 69, currentUserId: userId, typeMismatch: false },
    setData(patch) { Object.assign(this.data, patch); },
    triggerEvent(name, detail) { events.push({ name, detail }); } };
  return { instance, storage, sheets, modals, requests, events };
}

for (const [name, entry, open] of surfaces) {
  test(`${name}: another author's post offers report without deletion`, t => {
    const { instance, sheets } = load(t, entry);
    instance[open]();
    assert.deepEqual(sheets[0].itemList, ['举报帖子']);
  });

  test(`${name}: own post offers deletion and logout immediately removes it`, t => {
    const { instance, sheets, storage } = load(t, entry, 24);
    instance[open]();
    assert.deepEqual(sheets[0].itemList, ['举报帖子', '删除帖子']);
    storage.delete('authorization');
    instance[open]();
    assert.deepEqual(sheets[1].itemList, ['举报帖子']);
  });

  test(`${name}: direct deletion attempt for another author opens no confirmation`, t => {
    const { instance, modals, requests } = load(t, entry);
    instance.confirmDeleteContent(69);
    assert.equal(modals.length, 0);
    assert.equal(requests.length, 0);
  });
}

const tick = () => new Promise(resolve => setImmediate(resolve));

test('home card reports the selected post and reason through the existing API', async t => {
  const { instance, sheets, requests, events } = load(t, surfaces[0][1]);
  instance.onMoreTap();
  sheets[0].success({ tapIndex: 0 });
  await tick();
  assert.equal(sheets[1].itemList.length, 5);
  sheets[1].success({ tapIndex: 2 });
  await tick();
  assert.equal(requests[0].method, 'POST');
  assert.ok(requests[0].url.endsWith('/content/report'));
  assert.deepEqual(requests[0].data, { contentId: 69, reportType: 3 });
  requests[0].success({ statusCode: 200, data: { code: 200 } });
  await tick();
  assert.equal(events.length, 0);
});

test('home card cancels deletion and only removes the post after successful deletion', async t => {
  const { instance, sheets, modals, requests, events } = load(t, surfaces[0][1], 24);
  instance.onMoreTap();
  sheets[0].success({ tapIndex: 1 });
  assert.equal(modals.length, 1);
  modals[0].success({ confirm: false });
  await tick();
  assert.equal(requests.length, 0);
  instance.onMoreTap();
  sheets[1].success({ tapIndex: 1 });
  modals[1].success({ confirm: true });
  await tick();
  assert.equal(requests[0].method, 'DELETE');
  assert.ok(requests[0].url.endsWith('/content/delete/69'));
  assert.equal(events.length, 0);
  requests[0].success({ statusCode: 200, data: { code: 200 } });
  await tick();
  assert.deepEqual(events, [{ name: 'contentdeleted', detail: { contentId: 69 } }]);
});

for (const [name, entry] of surfaces) {
  test(`${name}: switching accounts during deletion confirmation prevents the request`, async t => {
    const { instance, storage, modals, requests } = load(t, entry, 24);
    instance.confirmDeleteContent(69);
    assert.equal(modals.length, 1);
    storage.set('LOGIN_USER_ID', 25);
    modals[0].success({ confirm: true });
    await tick();
    assert.equal(requests.length, 0);
  });
}

test('home removes only the successfully deleted card from its list', t => {
  const { instance } = load(t, 'miniprogram/pages/home/index.ts', 24);
  instance.data.list = [{ ...item }, { ...item, contentId: 70 }];
  instance.onCardContentDeleted({ detail: { contentId: 69 } });
  assert.deepEqual(instance.data.list.map(row => row.contentId), [70]);
});
