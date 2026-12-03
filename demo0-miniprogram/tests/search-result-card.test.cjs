const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

const baseItem = {
  contentId: 101,
  contentType: 2,
  authorId: 24,
  authorName: '林同学',
  title: '线程池参数怎么结合接口算？',
  content: '从接口耗时和任务类型入手，整理核心线程数。',
  likeCount: 18,
  collectCount: 6,
  commentCount: 2,
  answerCount: 8,
  createTime: '2026-10-08 13:47:00',
  liked: false,
  collected: false,
};

function loadCard(t, item = baseItem, properties = {}) {
  let definition;
  const previousComponent = global.Component;
  const previousWx = global.wx;
  const events = [];
  const navigations = [];

  global.Component = (component) => {
    definition = component;
  };
  global.wx = {
    getStorageSync: () => 'local-test-token',
    getAccountInfoSync: () => ({ miniProgram: { appId: 'touristappid' } }),
    navigateTo: (options) => navigations.push(options),
    showToast() {},
    request() {},
  };

  const build = compileProduction('miniprogram/components/content-card/index.ts');
  require(build.entry);

  const propertyDefaults = Object.fromEntries(
    Object.entries(definition.properties).map(([name, property]) => [name, property.value]),
  );
  const nextProperties = {
    ...propertyDefaults,
    item: { ...item },
    ...properties,
  };
  const card = {
    properties: nextProperties,
    data: { ...definition.data, ...nextProperties },
    setData(patch) {
      Object.assign(this.data, patch);
    },
    triggerEvent(name, detail) {
      events.push({ name, detail });
    },
  };
  Object.assign(card, definition.methods);
  card.applyItem();

  t.after(() => {
    build.cleanup();
    global.Component = previousComponent;
    global.wx = previousWx;
  });

  return { card, events, navigations };
}

test('quanta search cards turn em fragments and arbitrary tags into safe text fragments', (t) => {
  const { card } = loadCard(
    t,
    {
      ...baseItem,
      title: '<em>Java</em> <strong>线程池</strong> <img src=x onerror=alert(1)>',
      content: '<p>先看 <em>Java</em> 参数，再看<strong>事务</strong>。</p>',
    },
    { theme: 'quanta', layout: 'search', highlightKeyword: 'Java' },
  );

  assert.deepEqual(card.data.titleFragments, [
    { text: 'Java', highlighted: true },
    { text: ' 线程池', highlighted: false },
  ]);
  assert.deepEqual(card.data.summaryFragments, [
    { text: '先看 ', highlighted: false },
    { text: 'Java', highlighted: true },
    { text: ' 参数，再看事务。', highlighted: false },
  ]);
  assert.equal(card.data.summary, '先看 Java 参数，再看事务。');
  assert.equal(JSON.stringify(card.data.titleFragments).includes('<img'), false);
  assert.equal(JSON.stringify(card.data.titleFragments).includes('onerror'), false);
  assert.equal(card.data.showSearchPresentation, true);
  assert.equal(card.data.showStats, true);
});

test('quanta search cards safely highlight literal special-character keywords', (t) => {
  const { card } = loadCard(
    t,
    { ...baseItem, title: 'C++ 与 Java 的接口设计' },
    { theme: 'quanta', layout: 'search', highlightKeyword: 'C++' },
  );

  assert.deepEqual(card.data.titleFragments, [
    { text: 'C++', highlighted: true },
    { text: ' 与 Java 的接口设计', highlighted: false },
  ]);
});

test('search snippets preserve generic type parameters around ES highlight markup', (t) => {
  const { card } = loadCard(t, { ...baseItem,
    title: '<em>List</em><T> 与 Map<String, Integer>',
    content: '参考 <https://example.com>，使用 List<T>。',
  }, { theme:'quanta', layout:'search', highlightKeyword:'List' });
  assert.equal(card.data.titleFragments.map(f=>f.text).join(''), 'List<T> 与 Map<String, Integer>');
  assert.equal(card.data.summary, '参考 <https://example.com>，使用 List<T>。');
});

test('search summaries truncate cleaned text without leaking partial markup and keep raw items in events', (t) => {
  const rawContent = `<p><em>Java</em>${' 线程池配置与事务排查'.repeat(20)}</p>`;
  const { card, events } = loadCard(
    t,
    { ...baseItem, content: rawContent },
    { theme: 'quanta', layout: 'search', highlightKeyword: 'Java项目' },
  );

  assert.equal(card.data.summary.includes('<'), false);
  assert.equal(card.data.summary.includes('>'), false);
  assert.equal(card.data.summary.endsWith('…'), true);
  assert.equal(card.data.summary.length, 101);

  card.onTap();
  assert.equal(events[0].detail.item.content, rawContent);
  card.applyInteractionPatch({ likeCount: 19 });
  assert.equal(events.at(-1).detail.item.content, rawContent);
});

test('source cards hide summary and footer while retaining zero answer counts', (t) => {
  const { card } = loadCard(
    t,
    { ...baseItem, answerCount: 0 },
    { theme: 'quanta', layout: 'source', highlightKeyword: '线程池' },
  );

  assert.equal(card.data.showSearchPresentation, true);
  assert.equal(card.data.showSummary, false);
  assert.deepEqual(card.data.summaryFragments, []);
  assert.equal(card.data.showStats, false);
  assert.equal(card.data.answerText, '0 回答');
  assert.equal(card.data.answerActionText, '查看 0 个回答');
  assert.equal(card.data.showAnswer, true);

  card.properties.item = { ...baseItem, answerCount: undefined };
  card.data.item = card.properties.item;
  card.applyItem();
  assert.equal(card.data.answerText, '');
  assert.equal(card.data.answerActionText, '');
  assert.equal(card.data.showAnswer, false);
});

test('default cards preserve legacy presentation and card navigation contracts', (t) => {
  const { card, events, navigations } = loadCard(t);

  assert.equal(card.data.showSearchPresentation, false);
  assert.equal(card.data.showStats, true);
  assert.deepEqual(card.data.titleFragments, []);
  assert.equal(card.data.summary, baseItem.content);

  card.onTap();
  card.onAuthorRowTap({ detail: { userId: 24 } });
  card.onCommentTap();
  card.applyInteractionPatch({ likeCount: 19, liked: true });

  assert.deepEqual(events.slice(0, 2), [
    { name: 'cardtap', detail: { item: card.properties.item } },
    { name: 'tapauthor', detail: { userId: 24 } },
  ]);
  assert.equal(navigations[0].url, '/pages/detail-pro/index?contentId=101');
  assert.equal(events.at(-1).name, 'interactionchange');
  assert.equal(events.at(-1).detail.item.likeCount, 19);
  assert.equal(card.data.likeText, '19');
});

test('source cards always provide a truthful original-post action when answer counts are unavailable', (t) => {
  const { card, events } = loadCard(t, { ...baseItem, answerCount: undefined }, {theme:'quanta',layout:'source'});
  assert.equal(card.data.sourceActionText, '查看原帖');
  card.onTap();
  assert.equal(events.at(-1).detail.item.contentId, baseItem.contentId);
  card.data.item = {...baseItem, contentType:1, answerCount:undefined};
  card.applyItem();
  assert.equal(card.data.sourceActionText, '查看原帖');
  card.data.item = {...baseItem, answerCount:0};
  card.applyItem();
  assert.equal(card.data.sourceActionText, '查看 0 个回答');
});

test('personal life cards retain full photo presentation and truthful overflow counts without search highlighting', (t) => {
  const { card, events } = loadCard(t, {
    ...baseItem, contentType: 1, title: '晚霞与校园', auditStatus: 1,
    images: ['https://example.com/1.jpg', 'https://example.com/2.jpg', 'https://example.com/3.jpg'],
    liked: true, collected: true,
  }, { theme: 'quanta', layout: 'assets', showAuditBadge: true, highlightKeyword: '校园' });
  assert.equal(card.data.showSearchAuthor, true);
  assert.equal(card.data.showSearchAuthorTime, true);
  assert.equal(card.data.isCompactLayout, false);
  assert.deepEqual(card.data.assetImageList, ['https://example.com/1.jpg', 'https://example.com/2.jpg']);
  assert.equal(card.data.extraImageCount, 1);
  assert.deepEqual(card.data.titleFragments, []);
  assert.equal(card.data.auditLabel, '已通过');
  assert.equal(card.data.liked, true);
  assert.equal(card.data.collected, true);
  card.onSearchAuthorTap();
  card.applyInteractionPatch({ liked: false, likeCount: 17 });
  assert.deepEqual(events[0], { name: 'tapauthor', detail: { userId: 24 } });
  assert.equal(events.at(-1).detail.item.likeCount, 17);
  assert.equal(card.data.likeText, '17');
});

test('personal professional cards retain plain summaries, zero answer counts and legacy callers keep their defaults', (t) => {
  const { card } = loadCard(t, { ...baseItem, answerCount: 0 }, { theme: 'quanta', layout: 'assets' });
  assert.equal(card.data.showSearchAuthor, true);
  assert.equal(card.data.showStats, true);
  assert.equal(card.data.showAnswer, true);
  assert.equal(card.data.answerActionText, '查看 0 个回答');
  assert.equal(card.data.summary, baseItem.content);
  assert.deepEqual(card.data.summaryFragments, []);
  card.data.item = { ...baseItem, answerCount: undefined };
  card.applyItem();
  assert.equal(card.data.showAnswer, true);
  assert.equal(card.data.answerActionText, '查看回答');
  card.data.theme = 'default';
  card.applyItem();
  assert.equal(card.data.showSearchAuthor, false);
  assert.equal(card.data.showSearchPresentation, false);
  assert.equal(card.data.showStats, true);
  assert.equal(card.data.showAnswer, false);
});
