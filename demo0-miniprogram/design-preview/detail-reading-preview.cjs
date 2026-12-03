// Layout preview rendered from the production WXSS, with local sample content.
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');
const mini = path.resolve(__dirname, '../miniprogram');
const root = path.resolve(__dirname, '../..');
const out = path.join(__dirname, 'detail-reading');
fs.mkdirSync(out, { recursive: true });
const asset = (file) => `data:image/${path.extname(file) === '.svg' ? 'svg+xml' : 'jpeg'};base64,${fs.readFileSync(file).toString('base64')}`;
const avatar = asset(path.join(root, 'output/seed-20261007/avatars-web/avatar-web-26.jpg'));
const photos = ['local-41', 'local-23'].map(name => asset(path.join(root, `output/seed-20261007/photos/${name}.jpg`)));
const icon = name => asset(path.join(mini, 'images/detail-action-bar', `${name}.svg`));
const post = JSON.parse(fs.readFileSync(path.join(root, 'output/seed-20261007/manifest.json'), 'utf8')).contents;
const source = post ? post.find(item => item.contentId === 162) : null;
const title = source?.title || 'Quanta社团开会，怎么让每个人都能把话说完？';
const content = source?.content || '这周社团讨论项目时，我们没有一上来就争方案，而是先让每个人写下自己看到的问题，再轮流讲两分钟。这样连平时比较安静的同学也说出了很具体的观察，最后把分歧整理成了三项待验证的小任务。会议时间没有变长，内容却比以前更聚焦。大家的社团会议有什么好用的节奏吗？';
function css(file) {
  return fs.readFileSync(path.join(mini, file), 'utf8')
    .replace(/@import\s+['"]([^'"]+)['"];?/g, (_, relative) => css(path.normalize(path.join(path.dirname(file), relative))))
    .replace(/(-?\d*\.?\d+)rpx/g, (_, size) => `${Number(size) * 390 / 750}px`)
    .replace(/(^|\n)\s*page\s*\{/g, '$1.phone {');
}
const styles = ['app.wxss', 'pages/detail-life/index.wxss', 'components/author-row/index.wxss', 'components/comment-list/index.wxss',
  'components/comment-composer/index.wxss', 'components/detail-action-bar/index.wxss'].map(css).join('\n');
const footer = () => `<div class="dab dab--fixed dab--reading"><div class="dab__inner card"><div class="dab__composer-trigger"><span class="dab__composer-placeholder">写评论…</span></div><div class="dab__actions">${['like','collect','comment'].map((name,i)=>`<div class="dab__action"><img class="dab__icon dab__icon-img" src="${icon(name)}"><span class="dab__count">${i===2?3:0}</span></div>`).join('')}</div></div></div>`;
const heading = `<div class="detail-page__section"><div class="detail-page__section-label"><span>评论</span><span class="detail-page__comment-count">3</span></div><div class="detail-page__write-comment">写评论</div></div>`;
function reply(index) {
  return `<div class="cl__reply-row"><div class="cl__avatar-btn cl__avatar-btn--reply"><img class="cl__reply-avatar" src="${avatar}"></div><div class="cl__reply-main"><div class="cl__reply-meta"><span class="cl__reply-author">${index===2?'林同学':'小周'}</span>${index===2?'<span class="cl__reply-to">回复</span><span class="cl__reply-to-name">入山</span>':''}<span class="cl__reply-time">30分钟前</span></div><span class="cl__reply-body">${index===2?'我们也试过！先写下来，讨论时就不会总是同几个人在说话。':'轮流分享这个方法很实用，下次开会试试看。'}</span><div class="cl__reply-foot"><span class="cl__reply-foot-link">回复</span><div class="cl__like"><img class="cl__like-img" src="${icon('like')}"><span class="cl__like-num">0</span></div></div></div></div>`;
}
const comments = `<div class="detail-page__comments">${heading}<div class="cl cl--reading"><div class="cl__list"><div class="cl__item card"><div class="cl__avatar-btn"><img class="cl__avatar" src="${avatar}"></div><div class="cl__body"><div class="cl__head"><span class="cl__name cl__name--link">入山</span><span class="cl__time">1小时前</span></div><span class="cl__content">先记录问题再轮流讨论，安静的同学也更容易参与。<br>这个方法很值得试试。</span><div class="cl__foot"><span class="cl__reply">回复</span><div class="cl__like"><img class="cl__like-img" src="${icon('like')}"><span class="cl__like-num">2</span></div></div><div class="cl__replies">${reply(1)}${reply(2)}</div><div class="cl__toggle"><span class="cl__toggle-text">展开 2 条回复</span><div class="cl__toggle-chevron"></div></div></div></div><div class="cl__item card"><div class="cl__avatar-btn"><img class="cl__avatar" src="${avatar}"></div><div class="cl__body"><div class="cl__head"><span class="cl__name cl__name--link">阿晨</span><span class="cl__time">2小时前</span></div><span class="cl__content">最后整理成待验证的小任务，这个环节很关键。我们常常讨论完就没有后续了。</span><div class="cl__foot"><span class="cl__reply">回复</span><div class="cl__like"><img class="cl__like-img" src="${icon('like')}"><span class="cl__like-num">1</span></div></div></div></div></div></div></div>`;
const article = `<div class="detail-page__card card"><div class="detail-page__author-line"><div class="author-row"><div class="author"><img class="author__avatar" src="${avatar}"><div class="author__main"><div class="author__top"><span class="author__name">入山</span><span class="author__time">昨天 13:02</span></div><span class="author__subtitle">Quanta 2025届 · 安全部</span></div></div></div><div class="detail-page__more">···</div></div><span class="detail-page__title">${title}</span><span class="detail-page__content">${content}</span><div class="detail-page__imgs detail-page__imgs--two">${photos.map(photo=>`<img class="detail-page__img" src="${photo}">`).join('')}</div></div>`;
const sheet = `<div class="comment-sheet comment-sheet--reading"><div class="comment-sheet__mask"></div><div class="comment-sheet__panel"><div class="comment-sheet__header"><span class="comment-sheet__title">回复评论</span><div class="comment-sheet__close"><div class="comment-sheet__close-icon"></div></div></div><div class="comment-sheet__reply-bar"><span class="comment-sheet__reply-text">回复 <span class="comment-sheet__reply-nick">@入山</span></span><span class="comment-sheet__reply-cancel">取消</span></div><div class="cc card cc--reading"><textarea class="cc__input" placeholder="回复 入山："></textarea><div class="cc__footer"><div class="cc__tools"><button class="cc__mention">@框框</button><span class="cc__hint">0 / 500</span></div><button class="cc__btn" disabled>发送</button></div></div></div></div>`;
function phone(id) {
  return `<div class="phone" id="${id}"><div class="native-nav"><div class="status">9:41 <span>4G ▰</span></div><div class="nav"><span class="back">‹</span><b>生活详情</b><span class="capsule">··· │ ◉</span></div></div><div class="viewport detail-page"><div class="detail-page__body">${id==='detail'?article:comments}${id==='detail'?`<div class="detail-page__comments">${heading}</div>`:''}<div class="detail-page__foot-spacer"></div></div>${footer()}${id==='composer'?sheet:''}</div><div class="home-indicator"></div></div>`;
}
const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Quanta 生活详情与评论</title><style>${styles}
*{box-sizing:border-box}body{margin:0;padding:28px;background:#e9ecf1;font-family:"Microsoft YaHei","PingFang SC",sans-serif}span{white-space:inherit}button,textarea{font-family:inherit}button{border:0}textarea{resize:none;border:0;display:block}.board{width:1226px;margin:auto}.board h1{font-size:22px;color:#20243a;margin:0 0 8px}.board p{font-size:12px;color:#747b8a;margin:0 0 20px}.screens{display:flex;gap:28px}.label{font-size:13px;font-weight:600;margin:0 0 10px;color:#575f70}.phone{position:relative;width:390px;height:844px;overflow:hidden;border-radius:28px;background:#f6f7f9;box-shadow:0 12px 32px #26324c0b;flex-shrink:0;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}.viewport{position:relative;height:753px;min-height:0;overflow:hidden}.native-nav{height:91px;background:#fffaf7;color:#20243a}.status{height:43px;padding:15px 22px;font-size:12px;display:flex;justify-content:space-between}.nav{height:48px;display:flex;align-items:center;justify-content:center;position:relative}.nav b{font-size:16px;font-weight:600}.back{position:absolute;left:18px;font-size:29px}.capsule{position:absolute;right:14px;padding:4px 9px;border:1px solid #252c3b20;border-radius:20px;font-size:15px}.author-row{flex:1;min-width:0}.detail-page__img{object-fit:cover}.dab--fixed{position:absolute;padding-bottom:28px}.comment-sheet{position:absolute}.comment-sheet__panel{padding-bottom:24px}.home-indicator{position:absolute;bottom:8px;left:50%;width:112px;height:4px;border-radius:3px;background:#25262d;transform:translateX(-50%);z-index:105}.cc__btn{display:flex;align-items:center;justify-content:center}.cl__avatar,.cl__reply-avatar{object-fit:cover}.board .note{margin-top:18px;font-size:11px}
</style><div class="board"><h1>Quanta · 生活详情与评论</h1><p>沿用首页、关注页和发布页的白色卡片、浅灰背景与暖橙操作</p><div class="screens">${[['detail','正文阅读'],['comments','评论与可折叠回复'],['composer','回复输入弹层']].map(([id,label])=>`<div><div class="label">${label}</div>${phone(id)}</div>`).join('')}</div><p class="note">生产 WXSS 排版预览 · 评论为示例数据 · 无软键盘 · 不代表手机真机验收</p></div></html>`;
fs.writeFileSync(path.join(out, 'preview.html'), html);
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1282, height: 990 }, deviceScaleFactor: 1.5 });
  await page.goto(pathToFileURL(path.join(out, 'preview.html')).href);
  await page.evaluate(async () => { await document.fonts.ready; await Promise.all([...document.images].map(image=>image.decode())); });
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(out,'overview.png'), fullPage:true });
  for(const id of ['detail','comments','composer']) await page.locator('#'+id).screenshot({path:path.join(out,`${id}.png`)});
  await browser.close();
  console.log(out);
})().catch(error=>{ console.error(error); process.exitCode=1; });
