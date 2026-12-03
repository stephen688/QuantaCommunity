const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

const fixture = { contentId: 69, contentType: 2, authorId: 24, authorName: '林同学',
  title: '组件怎么拆分？', content: '想听听大家的实践经验。', likeCount: 12,
  collectCount: 3, commentCount: 4, liked: false, collected: false };

function loadCard(t, item = fixture) {
  let definition;
  const requests = [];
  const events = [];
  global.wx = {
    getStorageSync: () => 'local-test-token', getSystemInfoSync: () => ({ platform: 'devtools' }),
    request: options => requests.push(options), showToast() {}, navigateTo() {},
  };
  global.Component = value => { definition = value; };
  const build = compileProduction('miniprogram/pages/home/components/feed-card/index.ts');
  t.after(() => { build.cleanup(); delete global.Component; delete global.wx; });
  require(build.entry);
  const card = { ...definition.methods, data: { ...definition.data, item: { ...item } },
    setData(patch) { Object.assign(this.data, patch); },
    triggerEvent(name, detail) { events.push({ name, detail }); } };
  card.applyItem();
  return { card, requests, events };
}

test('homepage card handles missing answer count and filters images without inventing counts', t => {
  const { card } = loadCard(t);
  assert.equal(card.data.typeLabel, '专业问答');
  assert.equal(card.data.answerText, '查看回答');
  assert.equal(card.data.likeText, '12');
  card.data.item = { ...fixture, contentType: 1, images: ['', ' /one.jpg ', '/two.jpg', '/three.jpg'] };
  card.applyItem();
  assert.equal(card.data.typeLabel, '生活分享');
  assert.deepEqual(card.data.imageList, ['/one.jpg', '/two.jpg']);
  assert.equal(card.data.extraImageCount, 1);
  assert.equal(card.data.answerText, '');
});

test('rapid taps send one request and a second tap uses the confirmed interaction state', async t => {
  const { card, requests, events } = loadCard(t);
  const pending = card.onLikeTap();
  await card.onLikeTap();
  assert.equal(requests.length, 1);
  assert.deepEqual(requests[0].data, { liked: true });
  requests[0].success({ statusCode: 200, data: { code: 200, data: { isLiked: true, likedCount: 13 } } });
  await pending;
  assert.equal(card.data.item.liked, true);
  assert.equal(card.data.likeText, '13');
  assert.equal(events[0].name, 'interactionchange');
  assert.equal(events[0].detail.item.likeCount, 13);
  const undo = card.onLikeTap();
  await Promise.resolve();
  assert.deepEqual(requests[1].data, { liked: false });
  requests[1].success({ statusCode: 200, data: { code: 200, data: { isLiked: false, likedCount: 12 } } });
  await undo;
  assert.equal(card.data.item.liked, false);
  assert.equal(card.data.likeText, '12');
});

test('failed collection leaves counts unchanged and allows a retry', async t => {
  const { card, requests, events } = loadCard(t);
  const failed = card.onCollectTap();
  await Promise.resolve();
  assert.equal(requests.length, 1);
  requests[0].fail({ errMsg: 'request:fail' });
  await failed;
  assert.equal(card.data.item.collected, false);
  assert.equal(events.length, 0);
  assert.equal(card.data.actionLoading, false);
  const retry = card.onCollectTap();
  await Promise.resolve();
  assert.deepEqual(requests[1].data, { collected: true });
  requests[1].success({ statusCode: 200, data: { code: 200, data: { isCollect: true, collectCount: 4 } } });
  await retry;
  assert.equal(card.data.item.collected, true);
  assert.equal(card.data.item.collectCount, 4);
});
