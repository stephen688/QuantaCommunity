// Browser fixture preview from production WXML/WXSS, not a native/device screenshot.
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('C:/Users/dwc12/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const { compileProduction } = require('../tests/production-compiler.cjs');
const root = path.resolve(__dirname, '../../');
const miniRoot = path.join(root, 'demo0-miniprogram/miniprogram');
const out = path.join(__dirname, 'my-assets-quanta');
fs.mkdirSync(out, { recursive: true });
const names = ['my-content', 'my-collect', 'my-liked', 'browse-history'];
const labels = ['我的发布', '我的收藏', '我的点赞', '浏览历史'];
function asset(file) {
  const ext = path.extname(file).slice(1);
  return `data:image/${ext === 'svg' ? 'svg+xml' : ext === 'jpg' ? 'jpeg' : ext};base64,${fs.readFileSync(file).toString('base64')}`;
}
const photo = name => asset(path.join(root, 'output/seed-20261007/photos', name + '.jpg'));
const avatar = id => asset(path.join(root, 'output/seed-20261007/avatars-web', `avatar-web-${id}.jpg`));
const template = name => fs.readFileSync(path.join(miniRoot, name + '.wxml'), 'utf8');
let definition;
global.Component = value => { definition = value; };
const compiled = compileProduction('miniprogram/components/content-card/index.ts');
require(compiled.entry);
function cardData(item, audit) {
  const defaults = Object.fromEntries(Object.entries(definition.properties).map(([key, prop]) => [key, prop.value]));
  const instance = { data: { ...definition.data, ...defaults, item, theme: 'quanta', layout: 'assets', showAuditBadge: audit }, setData(patch) { Object.assign(this.data, patch); } };
  Object.assign(instance, definition.methods);
  instance.applyItem();
  // Stable mock display dates; production logic/formatting remains unchanged.
  instance.data.searchAuthorTime = item.contentType === 1 ? '昨天 18:20' : '昨天 13:47';
  return instance.data;
}
const common = { authorId: 23, authorName: '不要熬夜', authorAvatar: avatar(23), quantaBatch: '2025', quantaDepartment: '后端部', likeCount: 24, collectCount: 4, commentCount: 6, createTime: '2026-10-07 18:20:00' };
const life = { ...common, contentId: 98001, contentType: 1, title: '傍晚绕校园走了一圈', content: '风吹过操场，晚霞刚好落在楼间。', images: [photo('local-28'), photo('local-54')], auditStatus: 1 };
const pro = { ...common, contentId: 98002, contentType: 2, authorName: '林同学', title: 'Java 线程池参数怎么选？', content: '从接口耗时和任务类型出发，整理核心线程数与队列容量的选择。', images: [photo('dev1')], answerCount: 8, likeCount: 18, auditStatus: 0 };
const second = { ...pro, contentId: 98003, authorId: 27, authorName: 'G', authorAvatar: avatar(27), quantaBatch: '111', quantaDepartment: '前端部', title: 'Spring 事务为什么没有生效？', content: '检查异常捕获、方法调用和事务边界。', images: [photo('dev2')], answerCount: 5, likeCount: 12, commentCount: 4 };
const rejected = { ...life, contentId: 98004, title: '周末活动记录', content: '这次和几位同学一起参加了校友分享会。', images: [], auditStatus: 2 };
const datasets = [[life, { ...pro, authorName: '不要熬夜', title: 'Redis 缓存如何保证一致性？' }, rejected], [pro, second, { ...rejected, auditStatus: undefined, title: '一份实用的面试准备清单' }], [life, { ...life, contentId: 98005, authorName: '陈同学', title: '周末去江边走走', content: '换个节奏，给自己一点放松的时间。' }, pro], [pro, life, second]];
const cards = datasets.map((items, index) => items.map(item => cardData({ ...item, liked: index === 2, collected: index === 1 }, index === 0)));
const icons = {};
for (const name of ['like', 'like-active', 'comment', 'bookmark', 'bookmark-active']) icons['/images/quanta-search/' + name + '.svg'] = asset(path.join(miniRoot, 'images/quanta-search', name + '.svg'));
const cssFiles = ['styles/my-assets-shared', 'components/quanta-navbar/index', 'components/content-card/index', 'components/page-list-footer/index', 'pages/my-content/index', 'pages/browse-history/index'];
const css = cssFiles.map(file => fs.readFileSync(path.join(miniRoot, file + '.wxss'), 'utf8').replace(/@import[^;]+;/g, '').replace(/\bpage\b/g, '.phone').replace(/(-?[\d.]+)rpx/g, (_, value) => Number(value) * 390 / 750 + 'px')).join('\n');
const templates = { card: template('components/content-card/index'), nav: template('components/quanta-navbar/index') };

function renderBoard({ names, labels, templates, cards, icons }) {
  function expression(value, scope) { return Function('scope', `with(scope) { return (${value}); }`)(scope); }
  function interpolate(value, scope) { return value.replace(/{{([\s\S]*?)}}/g, (_, code) => String(expression(code, scope) ?? '')); }
  function render(source, scope) {
    // Prefix native WXML tags so the HTML parser does not treat <image> as <img>.
    const parsed = document.createElement('template');
    parsed.innerHTML = source.replace(/<(\/?)(view|text|image|block|scroll-view)(?=[\s/>])/g, '<$1wx-$2').replace(/<([\w-]+)([^<>]*?)\/>/g, '<$1$2></$1>');
    const walk = (parent, context) => {
      const fragment = document.createDocumentFragment();
      let active = false;
      for (const node of parent.childNodes) {
        if (node.nodeType === Node.TEXT_NODE) { fragment.append(document.createTextNode(interpolate(node.textContent, context))); continue; }
        if (node.nodeType !== Node.ELEMENT_NODE) continue;
        const condition = node.getAttribute('wx:if');
        const elif = node.getAttribute('wx:elif');
        if (condition !== null) { active = Boolean(expression(condition.slice(2, -2), context)); if (!active) continue; }
        else if (elif !== null) { if (active) continue; active = Boolean(expression(elif.slice(2, -2), context)); if (!active) continue; }
        else if (node.hasAttribute('wx:else')) { if (active) continue; active = true; }
        else active = false;
        if (node.hasAttribute('wx:for')) {
          const values = expression(node.getAttribute('wx:for').slice(2, -2), context);
          values.forEach((item, index) => {
            const clone = node.cloneNode(true); clone.removeAttribute('wx:for'); clone.removeAttribute('wx:if'); clone.removeAttribute('wx:elif'); clone.removeAttribute('wx:else');
            const holder = document.createElement('div'); holder.append(clone);
            fragment.append(walk(holder, { ...context, [node.getAttribute('wx:for-item') || 'item']: item, [node.getAttribute('wx:for-index') || 'index']: index }));
          });
          continue;
        }
        const tag = node.tagName.toLowerCase().replace(/^wx-/, '');
        const child = document.createElement(tag === 'image' ? 'img' : tag === 'text' ? 'span' : 'div');
        for (const attr of node.attributes) {
          if (attr.name.startsWith('wx:') || /^(bind|catch|hover|mode|lazy|aria-hidden)/.test(attr.name)) continue;
          const value = interpolate(attr.value, context);
          child.setAttribute(attr.name, attr.name === 'src' && icons[value] ? icons[value] : value);
        }
        if (tag === 'block') fragment.append(walk(node, context));
        else { if (tag !== 'image') child.append(walk(node, context)); fragment.append(child); }
      }
      return fragment;
    };
    return walk(parsed.content, scope);
  }
  names.forEach((name, index) => {
    const section = document.createElement('section');
    section.innerHTML = `<p class="label">${labels[index]}</p><div class="phone" id="${name}"><div class="assets-page"><div class="preview-nav"><div class="preview-status"><b>9:41</b><span>▮▮▮　◔　▰</span></div><div class="capsule">•••　│　⊙</div></div><div class="assets__body"><div class="assets__cards"></div></div></div><div class="indicator"></div></div>`;
    const phone = section.querySelector('.phone');
    const nav = phone.querySelector('.preview-nav');
    nav.append(render(templates.nav, { title: labels[index], variant: 'detail', navContentWidth: 264, totalHeight: 91, statusBarHeight: 47, navBarHeight: 44 }));
    const body = phone.querySelector('.assets__body');
    if (index === 0) { const tabs = document.createElement('div'); tabs.className = 'mc__tabs'; tabs.innerHTML = ['全部','审核中','已通过','已驳回'].map((label, i) => `<div class="mc__chip ${i ? '' : 'mc__chip--on'}">${label}</div>`).join(''); body.prepend(tabs); }
    if (index === 3) { const toolbar = document.createElement('div'); toolbar.className = 'bh__bar'; toolbar.innerHTML = '<span class="bh__bar-text">浏览记录</span><span class="bh__clear">清空全部</span>'; body.prepend(toolbar); }
    const list = phone.querySelector('.assets__cards');
    cards[index].forEach(data => list.append(render(templates.card, data)));
    document.querySelector('.screens').append(section);
  });
}
const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>个人内容四页 · 实现预览</title><style>
*{box-sizing:border-box}body{margin:0;background:#e9ecf1;color:#20243a;font-family:"Microsoft YaHei","PingFang SC",sans-serif}.board{width:1690px;padding:24px 32px;margin:auto}.heading{font-size:20px;margin:0 0 8px}.note{font-size:12px;color:#747b8a;margin:0 0 18px}.screens{display:flex;gap:22px}.label{font-size:14px;margin:0 0 12px 4px;color:#747b8a}.phone{position:relative;width:390px;height:844px;overflow:hidden;border-radius:26px;border:1px solid #dfe3e9}.phone .assets-page{min-height:844px}img{object-fit:cover}.preview-nav{position:relative}.preview-status{position:absolute;top:14px;left:24px;right:24px;display:flex;justify-content:space-between;font-size:13px;z-index:30}.capsule{position:absolute;top:55px;right:10px;z-index:30;padding:4px 12px;border:1px solid #e5e1dd;border-radius:22px;font-size:13px;background:#ffffff88}.indicator{position:absolute;bottom:7px;left:calc(50% - 55px);width:110px;height:4px;border-radius:4px;background:#20243a;z-index:40}.phone .qnb{backdrop-filter:none}.cc__stat-img{object-fit:contain}
${css}</style><div class="board"><h1 class="heading">个人内容四页 · 实现预览</h1><p class="note">读取生产 WXML / WXSS；示例数据；浏览器渲染，非微信模拟器或真机截图。</p><div class="screens"></div></div><script>(${renderBoard.toString()})(${JSON.stringify({ names, labels, templates, cards, icons }).replace(/<\//g, '<\\/')})</script></html>`;
fs.writeFileSync(path.join(out, 'index.html'), html);
compiled.cleanup();
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1690, height: 990 }, deviceScaleFactor: 2 });
    page.on('pageerror', error => { console.error(error); process.exitCode = 1; });
    await page.goto(require('node:url').pathToFileURL(path.join(out, 'index.html')).href);
    await page.screenshot({ path: path.join(out, 'overview.png'), fullPage: true });
    for (const name of names) await page.locator('#' + name).screenshot({ path: path.join(out, name + '.png') });
    console.log(path.join(out, 'overview.png'));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
