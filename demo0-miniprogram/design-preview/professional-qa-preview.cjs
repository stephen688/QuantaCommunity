// Browser fixture preview rendered from production WXML/WXSS and component data.
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('C:/Users/dwc12/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const { compileProduction } = require('../tests/production-compiler.cjs');
const mini = path.resolve(__dirname, '../miniprogram');
const out = path.join(__dirname, 'professional-qa');
fs.mkdirSync(out, { recursive: true });
global.wx = { getStorageSync: () => '', getAccountInfoSync: () => ({ miniProgram: { appId: 'touristappid' } }) };
function definition(name, isPage = false) {
  let config;
  global[isPage ? 'Page' : 'Component'] = value => { config = value; };
  const build = compileProduction(`miniprogram/${isPage ? 'pages' : 'components'}/${name}/index.ts`);
  require(build.entry); build.cleanup(); return config;
}
const definitions = Object.fromEntries(['author-row', 'comment-list', 'detail-action-bar'].map(name => [name, definition(name)]));
function component(name, props) {
  const c = definitions[name];
  const defaults = Object.fromEntries(Object.entries(c.properties).map(([key, property]) => [key, property.value]));
  const instance = { ...c.methods, data: { ...structuredClone(c.data), ...defaults, ...props }, setData(patch) { Object.assign(this.data, patch); } };
  c.lifetimes?.attached.call(instance); return instance.data;
}
const asset = file => `data:image/${path.extname(file) === '.svg' ? 'svg+xml' : 'jpeg'};base64,${fs.readFileSync(file).toString('base64')}`;
const avatar = id => asset(path.resolve(mini, `../../output/seed-20261007/avatars-web/avatar-web-${id}.jpg`));
const question = { contentId: 157, authorId: 23, authorName: '不要熬夜', authorAvatar: avatar(23), createTime: '2026-10-08 14:02:00',
  title: 'Java 线程池参数怎么选？', content: '项目里有数据库查询和接口调用。核心线程数、最大线程数和队列容量应该怎样配合设置？',
  contentType: 2, quantaDepartment: '后端部', quantaBatch: '2025', images: [], likeCount: 8, collectCount: 5, commentCount: 3 };
const answer = { answerId: 1, authorId: 24, authorName: '林同学', authorAvatar: avatar(2), createTime: '2026-10-08 15:10:00',
  content: '可以先区分任务是 CPU 密集型还是 I/O 密集型。\n\nCPU 密集型以处理器核心数为起点；I/O 密集型再结合等待时间和处理时间调整。\n\n队列容量和最大线程数需要通过压测验证，同时观察响应时间、队列长度和拒绝次数。',
  quantaBatch: '2024', isAccepted: true, liked: true, likeCount: 12, commentCount: 3 };
const second = { ...answer, answerId: 2, authorId: 26, authorName: '陈同学', authorAvatar: avatar(26), quantaBatch: '', isAccepted: false, liked: false,
  content: '建议先设置有界队列，避免任务堆积。还要根据业务选择合适的拒绝策略。', createTime: '2026-10-08 16:20:00', likeCount: 5, commentCount: 2 };
const replies = [1, 2, 3].map((id) => ({ commentId: 100 + id, userId: 24, nickName: '林同学', content: id === 1 ? '可以先根据峰值流量和可接受的等待时间估算。' : '后续结合压测结果调整。',
  avatarUrl: answer.authorAvatar, createTime: '2026-10-08 16:05:00', likeCount: 0, liked: false }));
const comments = [{ commentId: 100, userId: 23, nickName: '不要熬夜', avatarUrl: question.authorAvatar, content: '有界队列的容量一般从多少开始比较合适？',
  createTime: '2026-10-08 15:32:00', likeCount: 0, liked: false, replies, replyCount: 3 }];
const labels = { 'detail-pro': '专业详情', 'answer-detail': '回答详情', 'publish-answer': '发布回答' };
const pages = Object.fromEntries(Object.keys(labels).map(name => [name, { ...definition(name, true).data, navTitle: labels[name] }]));
Object.assign(pages['detail-pro'], { detail: question, answers: [answer, second], loading: false });
Object.assign(pages['answer-detail'], { questionDetail: question, pinnedAnswer: answer, comments, loading: false, answerCommentCount: 3 });
Object.assign(pages['publish-answer'], { questionId: 157, questionTitle: question.title, questionMeta: '后端部 · 2025', body: answer.content, submitDisabled: false, loadingSummary: false });
const authors = {};
for (const person of [question, answer, second]) for (const compact of [false, true]) {
  authors[person.authorName + '|' + compact] = component('author-row', { nickname: person.authorName, avatarUrl: person.authorAvatar, time: person.createTime,
    quantaBatch: person.quantaBatch || '', quantaDepartment: person.quantaDepartment || '', userId: person.authorId, clickable: true, compact });
}
const discussion = component('comment-list', { readingLayout: true, items: comments, defaultReplyLimit: 2 });
const bars = {
  'detail-pro': component('detail-action-bar', { ...question, likeCount: 8, collectCount: 5, commentCount: 3, composerPlaceholder: '在回答下评论…', fixed: true, readingLayout: true }),
  'answer-detail': component('detail-action-bar', { ...answer, showCollect: false, composerPlaceholder: '写评论…', fixed: true, readingLayout: true }),
};
const componentFiles = ['quanta-navbar', 'author-row', 'comment-list', 'detail-action-bar'];
const templates = Object.fromEntries([...Object.keys(labels).map(name => [name, `pages/${name}/index`]), ...componentFiles.map(name => [name, `components/${name}/index`])]
  .map(([key, name]) => [key, fs.readFileSync(path.join(mini, name + '.wxml'), 'utf8')]));
const icons = {};
for (const folder of ['images/detail-action-bar', 'pages/home/components/feed-card/assets']) {
  for (const file of fs.readdirSync(path.join(mini, folder)).filter(file => file.endsWith('.svg'))) icons['/' + folder + '/' + file] = asset(path.join(mini, folder, file));
}
function css(name) {
  return fs.readFileSync(path.join(mini, name + '.wxss'), 'utf8').replace(/@import[^;]+;/g, '').replace(/(?<![\w-])page(?![\w-])/g, '.phone')
    .replace(/(-?[\d.]+)rpx/g, (_, value) => Number(value) * 390 / 750 + 'px').replace(/100vh/g, '844px');
}
const commonCss = ['app', 'styles/detail-page-shared', 'styles/professional-qa-shared', ...componentFiles.map(name => `components/${name}/index`)].map(css).join('\n');
function renderBoard({ pages, labels, templates, authors, discussion, bars, icons }) {
  function expression(value, scope) { return Function('scope', `with(scope) { return (${value}); }`)(scope); }
  function interpolate(value, scope) { return value.replace(/{{([\s\S]*?)}}/g, (_, code) => String(expression(code, scope) ?? '')); }
  function render(source, scope, pageName) {
    const parsed = document.createElement('template');
    parsed.innerHTML = source.replace(/<(\/?)(view|text|image|block|textarea)(?=[\s/>])/g, '<$1wx-$2').replace(/<([\w-]+)([^<>]*?)\/>/g, '<$1$2></$1>');
    const walk = (parent, context) => {
      const fragment = document.createDocumentFragment(); let active = false;
      for (const node of parent.childNodes) {
        if (node.nodeType === Node.TEXT_NODE) { fragment.append(document.createTextNode(interpolate(node.textContent, context))); continue; }
        if (node.nodeType !== Node.ELEMENT_NODE) continue;
        const condition = node.getAttribute('wx:if'), elif = node.getAttribute('wx:elif');
        if (condition !== null) { active = Boolean(expression(condition.slice(2, -2), context)); if (!active) continue; }
        else if (elif !== null) { if (active) continue; active = Boolean(expression(elif.slice(2, -2), context)); if (!active) continue; }
        else if (node.hasAttribute('wx:else')) { if (active) continue; active = true; }
        else active = false;
        if (node.hasAttribute('wx:for')) {
          const values = expression(node.getAttribute('wx:for').slice(2, -2), context);
          values.forEach((item, index) => {
            const clone = node.cloneNode(true); for (const attr of ['wx:for', 'wx:if', 'wx:elif', 'wx:else']) clone.removeAttribute(attr);
            const holder = document.createElement('div'); holder.append(clone);
            fragment.append(walk(holder, { ...context, [node.getAttribute('wx:for-item') || 'item']: item, [node.getAttribute('wx:for-index') || 'index']: index }));
          }); continue;
        }
        const tag = node.tagName.toLowerCase().replace(/^wx-/, '');
        if (tag === 'quanta-navbar') { fragment.append(render(templates[tag], { title: labels[pageName], variant: 'detail', statusBarHeight: 47, navBarHeight: 44, totalHeight: 91 }, pageName)); continue; }
        if (tag === 'author-row') {
          const nick = interpolate(node.getAttribute('nickname'), context), compact = node.hasAttribute('compact');
          const data = { ...authors[nick + '|' + compact] };
          if (node.getAttribute('time') === '') data.timeText = '';
          if (!node.hasAttribute('quantabatch') && !node.hasAttribute('quantadepartment')) data.subtitleText = '';
          const wrapper = document.createElement('author-row'); wrapper.append(render(templates[tag], data, pageName)); fragment.append(wrapper); continue;
        }
        if (tag === 'comment-list') { fragment.append(render(templates[tag], discussion, pageName)); continue; }
        if (tag === 'detail-action-bar') { fragment.append(render(templates[tag], bars[pageName], pageName)); continue; }
        if (['auth-intercept-modal', 'page-list-footer'].includes(tag)) continue;
        const child = document.createElement(tag === 'image' ? 'img' : tag === 'text' ? 'span' : ['textarea', 'button'].includes(tag) ? tag : 'div');
        for (const attr of node.attributes) {
          if (attr.name.startsWith('wx:') || /^(bind|catch|hover|mode|lazy|aria-hidden)/.test(attr.name)) continue;
          const value = interpolate(attr.value, context);
          if (attr.name === 'disabled' && value === 'false') continue;
          child.setAttribute(attr.name, attr.name === 'src' && icons[value] ? icons[value] : value);
        }
        if (tag === 'block') fragment.append(walk(node, context));
        else { if (tag === 'textarea') child.value = interpolate(node.getAttribute('value') || '', context); else if (tag !== 'image') child.append(walk(node, context)); fragment.append(child); }
      }
      return fragment;
    }; return walk(parsed.content, scope);
  }
  for (const [name, data] of Object.entries(pages)) {
    const section = document.createElement('section'); section.innerHTML = `<p class="label">${labels[name]}</p><div class="phone" id="${name}"><div class="status"><b>9:41</b><span>▮▮▮　◔　▰</span></div><div class="capsule">•••　│　⊙</div><div class="indicator"></div></div>`;
    const phone = section.querySelector('.phone'); phone.append(render(templates[name], data, name)); document.querySelector('.screens').append(section);
  }
}
const styles = Object.keys(labels).map(name => `<style>${css(`pages/${name}/index`)}</style>`).join('');
const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>专业问答三页 · 实现预览</title><style>${commonCss}
*{box-sizing:border-box}body{margin:0;font-family:"Microsoft YaHei","PingFang SC",sans-serif;background:#e9ecf1;color:#20243a}.board{width:1282px;margin:auto;padding:24px}.heading{margin:0 0 8px;font-size:20px}.note{margin:0 0 18px;font-size:12px;color:#747b8a}.screens{display:flex;gap:22px}.label{font-size:14px;color:#747b8a;margin:0 0 12px}.phone{position:relative;transform:translateZ(0);width:390px;height:844px;overflow:hidden;border-radius:24px;border:1px solid #dfe3e9}.status{position:absolute;top:14px;left:24px;right:24px;display:flex;justify-content:space-between;font-size:13px;z-index:110}.capsule{position:absolute;top:55px;right:10px;z-index:110;padding:4px 12px;border:1px solid #e5e1dd;border-radius:22px;font-size:13px;background:#ffffff88}.indicator{position:absolute;bottom:7px;left:calc(50% - 55px);width:110px;height:4px;border-radius:4px;background:#20243a;z-index:110}span{display:inline-block}img{object-fit:cover}button,textarea{font-family:inherit}textarea{resize:none;border:0;padding:0;background:transparent}button{cursor:pointer}.content-reveal{animation:none;transform:none}.dab--qa.dab--fixed{padding-bottom:42px}.qa-write-answer{bottom:109px}.pa__submit-bar{padding-bottom:44px}
</style>${styles}<style>.phone .pa__submit-bar{padding-bottom:44px}</style><div class="board"><h1 class="heading">专业问答三页 · 实现预览</h1><p class="note">生产 WXML / WXSS 和组件计算数据；示例内容，浏览器预览，非原生或真机截图。</p><div class="screens"></div></div><script>(${renderBoard.toString()})(${JSON.stringify({ pages, labels, templates, authors, discussion, bars, icons }).replace(/<\//g, '<\\/')})</script></html>`;
fs.writeFileSync(path.join(out, 'index.html'), html);
(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1282, height: 990 }, deviceScaleFactor: 2 });
    page.on('pageerror', error => { console.error(error.message); process.exitCode = 1; });
    await page.goto(pathToFileURL(path.join(out, 'index.html')).href);
    await page.screenshot({ path: path.join(out, 'overview.png'), fullPage: true });
    for (const name of Object.keys(labels)) await page.locator('#' + name).screenshot({ path: path.join(out, name + '.png') });
    console.log(path.join(out, 'overview.png'));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
