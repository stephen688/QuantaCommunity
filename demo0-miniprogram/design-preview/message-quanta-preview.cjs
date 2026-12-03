const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');
const mini = path.resolve(__dirname, '../miniprogram');
const out = path.join(__dirname, 'message-quanta');
fs.mkdirSync(out, { recursive: true });
const reference = fs.readFileSync(path.join(__dirname, 'follow-quanta/preview.html'), 'utf8');
const sharedCSS = reference.match(/<style>([\s\S]*?)<\/style>/)[1];
const asset = (file, type) => `data:image/${type};base64,${fs.readFileSync(file).toString('base64')}`;
const logo = asset(path.join(mini, 'images/quanta-mark-ref.png'), 'png');
const tabIcon = name => asset(path.join(mini, 'assets/tabbar', name + '.svg'), 'svg+xml');
const messageIcon = 'data:image/svg+xml;base64,' + Buffer.from(fs.readFileSync(path.join(mini, 'assets/tabbar/message-active.svg'), 'utf8').replace('#1e5a4c', '#ff6700')).toString('base64');
const svg = body => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
const icons = {
  comment: svg('<path d="M20 11.5a8 8 0 0 1-8 8H7l-4 3v-6a8 8 0 1 1 17-5Z"/><path d="M7.5 9h9M7.5 13h6"/>'),
  like: svg('<path d="M7 10v11H3V10h4Zm0 0 5-7c1 0 2 1 2 2v5h5c2 0 2 1 2 3l-2 6c0 1-1 2-2 2H7"/>'),
  follow: svg('<circle cx="9" cy="7" r="3.5"/><path d="M3 21v-2a6 6 0 0 1 12 0v2M19 8v6M16 11h6"/>'),
  system: svg('<path d="M14 3H5v18h14V8l-5-5Z"/><path d="M14 3v5h5M8 12h7M8 16h5"/>'),
  accepted: svg('<path d="m12 2 8 4v6c0 5-8 10-8 10S4 17 4 12V6l8-4Z"/><path d="m8 12 3 3 5-6"/>'),
  check: svg('<path d="m5 12 4 4L19 6"/>'),
};
const notifications = [
  { kind:'comment', title:'回复了你的评论', text:'林同学回复了你：我也遇到过这个问题，可以试试事务提交后再删除缓存。', time:'5分钟前', unread:true },
  { kind:'like', title:'点赞了你的内容', text:'不要熬夜点赞了你的内容「傍晚绕校园走了一圈，今天的晚霞值得留住」。', time:'20分钟前', unread:true },
  { kind:'follow', title:'关注了你', text:'小周关注了你，以后可以在关注页看到你分享的内容。', time:'1小时前', unread:true },
  { kind:'system', title:'内容审核结果', text:'你发布的「第一次准备 Java 实习面试」已通过审核，可以在社区中查看。', time:'昨天 14:20' },
  { kind:'accepted', title:'你的回答被采纳', text:'你在「Redis 缓存和数据库，怎么保证数据一致性？」下的回答被采纳了。', time:'10月5日' },
];
function nav(hasUnread) {
  return `<nav><div><img src="${tabIcon('home')}"><span>首页</span></div><div><img src="${tabIcon('follow')}"><span>关注</span></div><div><span class="publish">＋</span></div><div class="active"><span class="message"><img src="${messageIcon}">${hasUnread ? '<i></i>' : ''}</span><span>消息</span></div><div><img src="${tabIcon('mine')}"><span>我的</span></div></nav><div class="home-indicator"></div>`;
}
function item(n, readAll) {
  const unread = n.unread && !readAll;
  return `<article class="notice ${unread ? 'unread' : ''}"><div class="notice-icon ${n.kind}">${icons[n.kind]}</div><div class="notice-body"><div class="notice-head"><h3>${n.title}</h3><span class="notice-time">${n.time}</span></div><p>${n.text}</p>${unread ? '<span class="unread-label"><i></i>未读</span>' : ''}</div></article>`;
}
function phone(state) {
  const empty = state === 'empty', readAll = state === 'read';
  const hasUnread = !empty && !readAll;
  const subtitle = empty ? '互动与系统通知都在这里' : readAll ? '消息已全部读完' : '你有 3 条未读消息';
  return `<div class="phone" id="${state}"><div class="ambient"><i></i></div><div class="status"><b>9:41</b><span>▮▮▮ <span class="wifi">◔</span> <span class="battery"></span></span></div><header><img src="${logo}"><b>Quanta 社区</b><div class="capsule"><span>•••</span><i></i><span class="circle"></span></div></header><section class="intro"><div class="title-row"><h2>消息中心</h2>${hasUnread ? `<button class="mark-read">${icons.check}全部已读</button>` : ''}</div><p>${subtitle}</p></section><main>${empty ? `<div class="empty"><div class="envelope-art"><div class="envelope"><svg viewBox="0 0 92 64" aria-hidden="true"><rect x="2" y="2" width="88" height="60" rx="10" fill="#fffaf5" stroke="#efcdb4" stroke-width="1.5"/><path d="m4 6 36 27a10 10 0 0 0 12 0L88 6" fill="none" stroke="#efcdb4" stroke-width="1.5"/><path d="m4 57 25-23m59 23L63 34" fill="none" stroke="#f1d8c5" stroke-width="1.5"/></svg></div><span class="letter"><i></i><i></i></span><span class="envelope-dot"></span></div><h3>暂时没有新消息</h3><p>评论、点赞和系统通知，<br>都会在这里提醒你。</p></div>` : notifications.map(n => item(n, readAll)).join('') + '<p class="end">已显示全部消息</p>'}</main>${nav(hasUnread)}</div>`;
}
const overrides = `
.board-title h1{font-size:25px}.ambient{height:225px}.intro{padding:22px 18px 23px}.intro p{margin-top:9px;font-size:12px}.title-row{display:flex;align-items:center;justify-content:space-between;gap:12px}.intro h2{font-size:23px}.mark-read{display:flex;align-items:center;gap:4px;padding:8px 0 8px 8px;font:500 12px "Microsoft YaHei",sans-serif;color:#c94f00;border:0;background:transparent;cursor:pointer}.mark-read svg{width:16px;height:16px}main{gap:10px;padding:0 10px}.notice{display:flex;align-items:flex-start;gap:12px;background:#fff;padding:15px 14px;border:1px solid #5b677c0b;border-radius:13px;box-shadow:0 3px 14px #2c354806}.notice-icon{display:flex;align-items:center;justify-content:center;width:40px;height:40px;border-radius:12px;flex-shrink:0;background:#fff0e4;color:#bf702e}.notice-icon svg{width:23px;height:23px}.notice-icon.comment{background:#fff0e4;color:#c97535}.notice-icon.like{background:#fff0ef;color:#c96d60}.notice-icon.follow{background:#f1f0fa;color:#8b81b2}.notice-icon.system{background:#eef2f7;color:#7a8ba2}.notice-icon.accepted{background:#eef5f1;color:#729c87}.notice-body{min-width:0;flex:1}.notice-head{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:20px}.notice-head h3{font-size:13px;font-weight:500;line-height:1.45;margin:0;color:#33394b}.notice.unread h3{font-weight:600;color:#20243a}.notice-time{font-size:10px;color:#9399a5;white-space:nowrap}.notice-body p{margin:7px 0 0;font-size:12px;line-height:1.75;color:#747b8a;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;word-break:break-word}.unread-label{display:inline-flex;align-items:center;gap:4px;background:#fff1e7;color:#b96a2c;font-size:9px;padding:3px 6px;margin-top:8px;border-radius:6px;line-height:1.2}.unread-label i{width:4px;height:4px;border-radius:50%;background:#e7975c}.end{margin:12px 0 0;font-size:10px;color:#959ba6}.empty{padding:112px 20px 60px}.empty h3{font-size:17px}.empty p{font-size:13px;line-height:1.85;margin-top:12px}.envelope-art{width:146px;height:116px;position:relative;margin-bottom:29px;background:radial-gradient(ellipse,#ffe9d9 0,#fff0e680 50%,#fff0e600 72%)}.envelope{position:absolute;width:84px;height:59px;left:30px;top:34px;transform:rotate(-7deg);z-index:2}.envelope svg{width:100%;height:100%}.letter{position:absolute;left:45px;top:19px;width:48px;height:49px;border:1.5px solid #efcdb4;border-radius:7px;background:#fff9f2;transform:rotate(5deg);padding:10px 8px}.letter i{display:block;height:2px;background:#e9c3a6;border-radius:1px;margin:5px 0}.letter i:last-child{width:70%}.envelope-dot{position:absolute;right:20px;top:18px;border:4px solid #fff6ee;width:14px;height:14px;border-radius:50%;background:#f7bc90}.phone{height:852px} .note{line-height:1.6}
`;
const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Quanta 消息页效果图</title><style>${sharedCSS}${overrides}</style><div class="board"><div class="board-title"><h1>Quanta · 消息中心</h1><p>统一品牌头部 · 类型图标 · 轻量未读标记</p></div><div class="screens"><div><p class="label">消息列表 <span>未读与已读</span></p>${phone('unread')}</div><div><p class="label">全部已读 <span>清晰、安静的阅读状态</span></p>${phone('read')}</div><div><p class="label">空状态 <span>浅杏色信封插画</span></p>${phone('empty')}</div></div><p class="note">设计预览 · 消息内容、昵称与数字均为示例 · 尚未修改消息页面代码</p></div></html>`;
fs.writeFileSync(path.join(out, 'preview.html'), html);
(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width:1304, height:1000 }, deviceScaleFactor:2 });
    await page.goto(pathToFileURL(path.join(out, 'preview.html')).href);
    await page.evaluate(async () => { await document.fonts.ready; await Promise.all([...document.images].map(img => img.decode())); });
    await page.screenshot({ path:path.join(out, 'message-overview.png'), fullPage:true });
    for (const state of ['unread', 'read', 'empty']) await page.locator('#'+state).screenshot({ path:path.join(out, `message-${state}.png`) });
    console.log(out);
  } finally { await browser.close(); }
})();
