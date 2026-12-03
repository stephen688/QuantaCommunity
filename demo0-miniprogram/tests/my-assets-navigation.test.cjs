const test = require('node:test');
const assert = require('node:assert/strict');
const { compileProduction } = require('./production-compiler.cjs');

test('personal list navigation preserves native height and returns to Mine when opened directly', (t) => {
  const previous = { Page: global.Page, wx: global.wx, getCurrentPages: global.getCurrentPages };
  t.after(() => Object.assign(global, previous));
  let stack = [{}];
  const actions = [];
  global.getCurrentPages = () => stack;
  global.wx = {
    getStorageSync: () => '',
    getAccountInfoSync: () => ({ miniProgram: { appId: 'touristappid' } }),
    navigateBack: () => actions.push('back'),
    switchTab: ({ url }) => actions.push(url),
  };
  for (const name of ['my-content', 'my-collect', 'my-liked', 'browse-history']) {
    let definition;
    global.Page = (page) => { definition = page; };
    const build = compileProduction(`miniprogram/pages/${name}/index.ts`);
    t.after(build.cleanup);
    require(build.entry);
    const page = { ...definition, data: { ...definition.data }, setData(patch) { Object.assign(this.data, patch); } };
    assert.equal(typeof page.onNavMetrics, 'function', name + ' supports measured native navigation');
    page.onNavMetrics({ detail: { totalHeight: 91 } });
    assert.equal(page.data.navBarTotal, 91);
    page.onNavMetrics({ detail: { totalHeight: -1 } });
    assert.equal(page.data.navBarTotal, 91);
    stack = [{}];
    page.onBack();
    assert.equal(actions.at(-1), '/pages/mine/index');
    stack = [{}, {}];
    page.onBack();
    assert.equal(actions.at(-1), 'back');
  }
});
