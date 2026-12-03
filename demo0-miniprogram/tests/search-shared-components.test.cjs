const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

function loadComponent(t, entry) {
  let definition;
  const previousComponent = global.Component;
  global.Component = (component) => {
    definition = component;
  };
  const build = compileProduction(entry);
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

function loadSummaryText(t) {
  const build = compileProduction('miniprogram/utils/ai-summary-text.ts');
  const utility = require(build.entry);
  t.after(() => build.cleanup());
  return utility;
}

test('readonly search input emits edit from the pill and action without mutating or submitting', (t) => {
  const definition = loadComponent(t, 'miniprogram/components/search-input-bar/index.ts');
  assert.equal(definition.properties.readonly.value, false);
  assert.equal(definition.properties.actionLabel.value, '');

  const { component, events } = makeComponent(definition, {
    theme: 'quanta',
    readonly: true,
    actionLabel: '修改',
    submitOnAction: true,
    value: 'Java项目',
  });

  component.onSearchTap();
  component.onInput({ detail: { value: '新关键词' } });
  component.onConfirm({ detail: { value: '新关键词' } });
  component.onClear();
  component.onAction();

  assert.equal(component.data.innerValue, 'Java项目');
  assert.deepEqual(events, [
    { name: 'edit', detail: undefined },
    { name: 'edit', detail: undefined },
  ]);
});

test('editable search input keeps the existing submit action contract', (t) => {
  const definition = loadComponent(t, 'miniprogram/components/search-input-bar/index.ts');
  const { component, events } = makeComponent(definition, {
    submitOnAction: true,
  });

  component.onInput({ detail: { value: '  Java  ' } });
  component.onAction();

  assert.equal(component.data.innerValue, '  Java  ');
  assert.deepEqual(events.at(-1), { name: 'confirm', detail: { value: 'Java' } });
});

test('AI summary text preserves existing headings and paragraphs while removing markdown syntax', (t) => {
  const { parseAiSummary } = loadSummaryText(t);

  assert.deepEqual(
    parseAiSummary(
      '## 线程池：结合任务特点选参数\n\n先区分**任务**是等待数据还是外部接口。\n\n**事务：顺着实际调用链排查**\n\n- 检查方法调用是否经过代理。',
    ),
    [
      { kind: 'heading', text: '线程池：结合任务特点选参数' },
      { kind: 'paragraph', text: '先区分任务是等待数据还是外部接口。' },
      { kind: 'heading', text: '事务：顺着实际调用链排查' },
      { kind: 'paragraph', text: '检查方法调用是否经过代理。' },
    ],
  );
});

test('AI summary preview returns at most three cleaned source lines without inventing content', (t) => {
  const { getAiSummaryPreview } = loadSummaryText(t);

  assert.equal(
    getAiSummaryPreview(
      '# 线程池配置\n\n先区分任务类型。\n\n**事务排查**\n\n检查代理边界。\n\n额外结论不应进入预览。',
    ),
    '线程池配置\n先区分任务类型。\n事务排查',
  );
});

test('quanta AI summary keeps tap behavior and exposes a cleaned preview', (t) => {
  const definition = loadComponent(t, 'miniprogram/components/ai-summary-card/index.ts');
  assert.equal(definition.properties.theme.value, 'default');

  const { component, events } = makeComponent(definition, {
    theme: 'quanta',
    summary: '**重点**：先确认事务边界。\n\n再检查调用链。',
    sourceCount: 10,
  });

  assert.equal(component.data.previewText, '重点：先确认事务边界。\n再检查调用链。');
  component.onTapCard();
  assert.deepEqual(events, [{ name: 'tap', detail: undefined }]);
});

test('AI body preserves Java generic types and angle-bracket URLs as literal text', (t) => {
  const { parseAiSummary } = loadSummaryText(t);
  assert.deepEqual(parseAiSummary('使用 List<T>，参考 <https://example.com>。'), [
    { kind: 'paragraph', text: '使用 List<T>，参考 <https://example.com>。' },
  ]);
});

test('AI body preserves Python dunder identifiers and unmatched markdown characters', (t) => {
  const { parseAiSummary } = loadSummaryText(t);
  assert.deepEqual(parseAiSummary('调用 `__init__` 并传入 **kwargs，保留 a~~b。'), [
    { kind: 'paragraph', text: '调用 __init__ 并传入 **kwargs，保留 a~~b。' },
  ]);
  assert.deepEqual(parseAiSummary('__init__'), [
    { kind: 'paragraph', text: '__init__' },
  ]);
});

test('primary Quanta navigation leaves measured horizontal space for the native capsule', (t) => {
  const previousWx = global.wx;
  global.wx = {
    getWindowInfo: () => ({ statusBarHeight: 47, windowWidth: 390 }),
    getMenuButtonBoundingClientRect: () => ({ top: 51, height: 32, left: 296 }),
  };
  t.after(() => { global.wx = previousWx; });
  const definition = loadComponent(t, 'miniprogram/components/quanta-navbar/index.ts');
  const { component, events } = makeComponent(definition, { variant: 'brand', title: '我的' });
  assert.equal(component.data.totalHeight, 91);
  assert.equal(component.data.navContentWidth, 264);
  assert.equal(events.at(-1).detail.totalHeight, 91);
});
