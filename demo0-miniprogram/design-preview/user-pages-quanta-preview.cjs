// Production WXML/WXSS browser preview with fixture data, not a native screenshot.
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('C:/Users/dwc12/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const { compileProduction } = require('../tests/production-compiler.cjs');
const miniRoot = path.resolve(__dirname, '../miniprogram');
const workspace = path.resolve(__dirname, '../..');
const out = path.join(__dirname, 'user-pages-quanta');
fs.mkdirSync(out, { recursive: true });
const template = name => fs.readFileSync(path.join(miniRoot, name + '.wxml'), 'utf8');
const asset = file => {
  const ext = path.extname(file).slice(1);
  return `data:image/${ext === 'svg' ? 'svg+xml' : ext === 'jpg' ? 'jpeg' : ext};base64,${fs.readFileSync(file).toString('base64')}`;
};
const photo = name => asset(path.join(workspace, 'output/seed-20261007/photos', name + '.jpg'));
const avatar = asset(path.join(workspace, 'output/seed-20261007/avatars-web/avatar-web-23.jpg'));
global.wx = { getStorageSync: () => '', getAccountInfoSync: () => ({ miniProgram: { appId: 'touristappid' } }) };
function loadPage(name) {
  let definition;
  global.Page = value => { definition = value; };
  const build = compileProduction(`miniprogram/pages/${name}/index.ts`);
  require(build.entry);
  const data = definition.data;
  build.cleanup();
  return data;
}
let cardDefinition;
global.Component = value => { cardDefinition = value; };
const compiledCard = compileProduction('miniprogram/components/content-card/index.ts');
require(compiledCard.entry);
const common = { authorId: 23, authorName: '不要熬夜', authorAvatar: avatar, quantaBatch: '2025', quantaDepartment: '后端部', likeCount: 24, commentCount: 6, createTime: '2026-10-07 18:20:00' };
const list = [
  { ...common, contentId: 98001, contentType: 1, title: '傍晚绕校园走了一圈', content: '风吹过操场，晚霞刚好落在楼间。', images: [photo('local-28'), photo('local-54')] },
  { ...common, contentId: 98002, contentType: 2, title: 'Java 线程池参数怎么选？', content: '从接口耗时和任务类型出发，整理线程数与队列容量的选择。', images: [photo('dev1')] },
];
const cards = {};
for (const item of list) {
  const defaults = Object.fromEntries(Object.entries(cardDefinition.properties).map(([key, prop]) => [key, prop.value]));
  const component = { ...cardDefinition.methods, data: { ...cardDefinition.data, ...defaults, item, theme: 'quanta', layout: 'assets' }, setData(patch) { Object.assign(this.data, patch); } };
  component.applyItem();
  component.data.searchAuthorTime = '昨天 18:20';
  cards[item.contentId] = component.data;
}
compiledCard.cleanup();
const profile = { ...loadPage('user-profile'), loading: false, profile: { userId: 23, nickname: '不要熬夜', avatarUrl: avatar, authStatus: 2, authStatusText: '已认证', quantaDepartment: '后端部', quantaBatch: '2025', followingCount: 11, followerCount: 2, contentCount: 31, isFollowed: false, isSelf: false }, list };
const edit = { ...loadPage('profile-edit'), pageLoading: false, nickName: '不要熬夜', images: [avatar] };
const uploader = { variant: 'avatar', theme: 'quanta', slots: [{ id: 'preview', displaySrc: avatar, status: 'done' }], canAdd: false, canReplace: true };
const icons = {};
for (const name of ['like', 'like-active', 'comment', 'bookmark', 'bookmark-active']) icons['/images/quanta-search/' + name + '.svg'] = asset(path.join(miniRoot, 'images/quanta-search', name + '.svg'));
const templates = { profile: template('pages/user-profile/index'), edit: template('pages/profile-edit/index'), card: template('components/content-card/index'), nav: template('components/quanta-navbar/index'), uploader: template('components/media-uploader/index') };
const css = ['app', 'styles/my-assets-shared', 'components/quanta-navbar/index', 'components/content-card/index', 'components/media-uploader/index', 'pages/user-profile/index', 'pages/profile-edit/index'].map(name => fs.readFileSync(path.join(miniRoot, name + '.wxss'), 'utf8').replace(/@import[^;]+;/g, '').replace(/(?<![\w-])page(?![\w-])/g, '.phone').replace(/(-?[\d.]+)rpx/g, (_, value) => Number(value) * 390 / 750 + 'px')).join('\n');
// Reuse the existing preview's native-tag renderer without changing its source.
const previousPreview = fs.readFileSync(path.join(__dirname, 'my-assets-quanta-preview.cjs'), 'utf8');
let renderer = previousPreview.slice(previousPreview.indexOf('  function expression'), previousPreview.indexOf('  names.forEach'));
renderer = renderer.replace('const value = interpolate(attr.value, context);', "const value = interpolate(attr.value, context); if (attr.name === 'disabled' && value === 'false') continue;");
renderer = renderer.replace("const child = document.createElement(tag === 'image' ? 'img' : tag === 'text' ? 'span' : 'div');", `
        if (tag === 'quanta-navbar') { fragment.append(render(templates.nav, { title: context.navTitle || '用户主页', variant: 'detail', totalHeight: 91, statusBarHeight: 47, navBarHeight: 44, navContentWidth: 264 })); continue; }
        if (tag === 'content-card') { fragment.append(render(templates.card, cards[context.item.contentId])); continue; }
        if (tag === 'media-uploader') { fragment.append(render(templates.uploader, uploader)); continue; }
        if (tag === 'page-list-footer') continue;
        const child = document.createElement(tag === 'image' ? 'img' : tag === 'text' ? 'span' : ['input','button'].includes(tag) ? tag : 'div');`);
const bootstrap = `function build({ templates, profile, edit, cards, uploader, icons }) {${renderer}
  for (const [name, label, source, data] of [['user-profile','用户主页',templates.profile,profile],['profile-edit','编辑资料',templates.edit,edit]]) {
    const section = document.createElement('section'); section.innerHTML = '<p class="label">'+label+'</p><div class="phone" id="'+name+'"><div class="preview-status"><b>9:41</b><span>▮▮▮　◔　▰</span></div><div class="capsule">•••　│　⊙</div><div class="indicator"></div></div>';
    section.querySelector('.phone').append(render(source,data)); document.querySelector('.screens').append(section);
  }
}`;
const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>用户相关两页 · 实现预览</title><style>
${css}
*{box-sizing:border-box}body{margin:0;background:#e9ecf1;color:#20243a;font-family:"Microsoft YaHei","PingFang SC",sans-serif}.board{width:850px;padding:24px;margin:auto}.heading{font-size:20px;margin:0 0 8px}.note{font-size:12px;color:#747b8a;margin:0 0 18px}.screens{display:flex;gap:22px}.label{font-size:14px;margin:0 0 12px;color:#747b8a}.phone{position:relative;transform:translateZ(0);width:390px;height:844px;overflow:hidden;border-radius:24px;border:1px solid #dfe3e9}.preview-status{position:absolute;top:14px;left:24px;right:24px;display:flex;justify-content:space-between;font-size:13px;z-index:110}.capsule{position:absolute;top:55px;right:10px;z-index:110;padding:4px 12px;border:1px solid #e5e1dd;border-radius:22px;font-size:13px;background:#ffffff88}.indicator{position:absolute;bottom:7px;left:calc(50% - 55px);width:110px;height:4px;border-radius:4px;background:#20243a;z-index:100}img{object-fit:cover}button,input{font-family:inherit}input{display:block}button{cursor:pointer}.pe__save-bar{padding-bottom:34px}.cc__stat-img{object-fit:contain}
</style><div class="board"><h1 class="heading">用户相关两页 · 实现预览</h1><p class="note">读取生产 WXML / WXSS；示例数据；浏览器渲染，非微信或真机截图。</p><div class="screens"></div></div><script>(${bootstrap})(${JSON.stringify({ templates, profile, edit, cards, uploader, icons }).replace(/<\//g, '<\\/')})</script></html>`;
fs.writeFileSync(path.join(out, 'index.html'), html);
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 870, height: 990 }, deviceScaleFactor: 2 });
    page.on('pageerror', error => { console.error(error); process.exitCode = 1; });
    await page.goto(require('node:url').pathToFileURL(path.join(out, 'index.html')).href);
    await page.screenshot({ path: path.join(out, 'overview.png'), fullPage: true });
    for (const name of ['user-profile', 'profile-edit']) await page.locator('#' + name).screenshot({ path: path.join(out, name + '.png') });
    console.log(path.join(out, 'overview.png'));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
