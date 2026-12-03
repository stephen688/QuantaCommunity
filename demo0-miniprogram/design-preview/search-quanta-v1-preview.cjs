// Standalone design preview. No API calls or mini-program page changes.
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '..', '..');
const out = path.join(__dirname, 'search-quanta-v1');
fs.mkdirSync(out, { recursive: true });
const asset = (file) => `data:image/jpeg;base64,${fs.readFileSync(file).toString('base64')}`;
const avatars = [2, 23, 26, 27].map(id => asset(path.join(root, 'output/seed-20261007/avatars-web', `avatar-web-${id}.jpg`)));
const icon = (name, size = 18) => {
  const paths = {
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    back: '<path d="m14 5-7 7 7 7"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    trend: '<path d="M4 18V7m0 11h16M8 13l4-4 4 3 5-7m-5 0h5v5"/>',
    trash: '<path d="M4 6h16M9 6V3h6v3M6 6l1 14h10l1-14M10 10v6m4-6v6"/>',
    arrow: '<path d="m9 5 7 7-7 7"/>',
    like: '<path d="M8 10v11H4V10zm0 0 5-7c2 0 2 2 1 6h5c2 0 2 1 2 3l-2 7c0 1-1 2-3 2H8"/>',
  };
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
};
const history = `<div class="chip-row"><button class="chip">Java项目</button><button class="chip">Java</button><button class="chip">Redis</button></div><div class="chip-row"><button class="chip">线程池</button><button class="chip">Spring Boot</button><button class="chip">校园生活</button></div>`;
const keywords = `<div class="chip-row"><button class="chip hot">Spring Boot</button><button class="chip hot">Java</button><button class="chip hot">考研复习</button></div><div class="chip-row"><button class="chip hot">校园生活</button><button class="chip hot">API</button><button class="chip hot">小程序</button></div>`;
const questions = [
  ['Java 线程池参数如何设置，才能避免任务堆积？', 18],
  ['毕业之后，图书馆还能凭校友身份进入吗？', 0],
  ['Spring Boot 启动慢，应该从哪里开始排查？', 12],
];

function phone(id, typed) {
  return `<section class="phone" id="${id}" aria-label="${typed ? '输入状态' : '默认状态'}">
    <div class="ambient"><i></i></div>
    <div class="status"><b>9:41</b><span><span class="signal"><i></i><i></i><i></i></span><span class="wifi">◔</span><span class="battery"></span></span></div>
    <header><button class="back" aria-label="返回">${icon('back', 22)}</button><b>搜索</b><div class="capsule"><span>•••</span><i></i><span class="circle"></span></div></header>
    <div class="search-row"><label class="search-field">${icon('search', 19)}<input aria-label="搜索帖子、问题" placeholder="搜索帖子、问题" value="${typed ? 'Java' : ''}"/><button class="clear-input" aria-label="清除输入" ${typed ? '' : 'hidden'}>×</button></label><button class="search-action ${typed ? 'ready' : ''}">${typed ? '搜索' : '取消'}</button></div>
    <main>
      <section class="panel history-panel"><div class="section-head"><h2>${icon('clock', 17)}最近搜索</h2><button class="clear-history">${icon('trash', 14)}<span>清空</span></button></div><div class="history-chips">${history}<div class="chip-row extra" hidden><button class="chip">毕业论文</button><button class="chip">实习面试</button></div></div><button class="expand">展开全部 <span>⌄</span></button></section>
      <section class="panel discover-panel"><div class="section-head"><h2><span class="warm-icon">${icon('trend', 18)}</span>大家在搜</h2></div><div class="hot-chips">${keywords}</div><div class="divider"></div><h3>热门问题</h3><div class="questions">${questions.map(([title, likes]) => `<button class="question"><span class="question-body"><span class="question-title">${title}</span>${likes > 0 ? `<span class="question-meta">${icon('like', 13)}${likes} 赞</span>` : ''}</span><span class="chevron">${icon('arrow', 16)}</span></button>`).join('')}</div></section>
      <section class="panel alumni-panel"><div class="section-head"><h2>热门校友</h2></div><div class="alumni">${['林同学', '不要熬夜', '小周', '陈同学'].map((name, i) => `<button class="alumnus"><img src="${avatars[i]}" alt="${name}的头像"/><span>${name}</span></button>`).join('')}</div></section>
    </main><div class="home-indicator"></div>
  </section>`;
}

const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Quanta 搜索页设计预览</title><style>
:root{--bg:#f6f7f9;--text:#20243a;--muted:#747b8a;--brand:#c94f00;--orange:#ff6700;--soft:#fff1e6}
*{box-sizing:border-box}body{margin:0;font-family:"Microsoft YaHei","PingFang SC",sans-serif;background:#e9ecf1;color:var(--text)}button,input{font:inherit}button{border:0;background:none;color:inherit;padding:0;cursor:pointer}button:hover{opacity:.78}button:focus-visible,input:focus-visible{outline:2px solid var(--orange);outline-offset:3px}svg{flex-shrink:0}[hidden]{display:none!important}
.board{width:880px;margin:auto;padding:28px 30px 22px}.board-head{display:flex;justify-content:space-between;align-items:end;margin-bottom:22px}.board-head h1{font-size:23px;font-weight:600;margin:0}.board-head p{font-size:11px;color:var(--muted);margin:0 0 3px}.screens{display:flex;gap:28px}.screen-label{margin:0 0 11px 3px;font-size:13px;font-weight:600}.screen-label span{margin-left:9px;font-size:11px;font-weight:400;color:#89909b}
.phone{position:relative;width:394px;height:852px;border:1px solid white;border-radius:28px;background:var(--bg);overflow:hidden;box-shadow:0 12px 32px #26324c0b}.ambient{position:absolute;inset:0 0 auto;height:245px;pointer-events:none;background:radial-gradient(ellipse at 64% 8%,#ffd8b57b,transparent 64%),radial-gradient(ellipse at 99% 25%,#ffe3dd88,transparent 66%),linear-gradient(180deg,#fffaf7 0%,#fffaf7bb 48%,#f6f7f9 100%)}.ambient i{position:absolute;right:-44px;top:-53px;width:242px;height:210px;border:1px solid #ffffffbb;border-radius:50%;transform:rotate(-20deg)}
.status{position:relative;height:43px;display:flex;justify-content:space-between;align-items:center;padding:0 23px;font-size:12px;color:#262934}.status>span{display:flex;gap:7px;align-items:center}.signal{display:flex;gap:3px;align-items:end}.signal i{height:8px;width:4px;background:#444955}.signal i:nth-child(2){height:10px}.signal i:nth-child(3){height:12px}.wifi{font-size:16px}.battery{width:22px;height:10px;border:1px solid #444955;border-radius:3px;position:relative}.battery:before{content:'';position:absolute;inset:1.5px;background:#444955;border-radius:1px}.battery:after{content:'';position:absolute;right:-3px;top:2px;width:2px;height:4px;background:#444955;border-radius:1px}
header{position:relative;height:48px;display:flex;align-items:center;padding:0 16px;background:#fff8f350;backdrop-filter:blur(18px)}header>b{position:absolute;left:50%;transform:translateX(-50%);font-size:17px;font-weight:600}.back{width:35px;height:40px;display:flex;align-items:center}.capsule{margin-left:auto;display:flex;align-items:center;justify-content:space-evenly;width:87px;height:30px;border:1px solid #292e3d18;border-radius:20px;background:#fff7;gap:8px;color:#20232c}.capsule>span:first-child{font-size:17px;letter-spacing:1px;line-height:8px;margin-top:-4px}.capsule i{height:17px;border-left:1px solid #292e3d20}.circle{width:15px;height:15px;border:1.7px solid #282b31;border-radius:50%;position:relative}.circle:after{content:'';position:absolute;inset:3px;background:#282b31;border-radius:50%}
.search-row{position:relative;display:flex;gap:10px;align-items:center;margin:12px 16px 20px}.search-field{height:44px;flex:1;min-width:0;padding:0 14px;display:flex;gap:10px;align-items:center;background:#ffffffd6;border:1px solid #ffffff;border-radius:25px;color:#8b919e}.search-field:focus-within{border-color:#ffd2b5}.search-field input{min-width:0;width:100%;border:0;background:none;font-size:14px;color:var(--text);outline:none}.search-field input::placeholder{color:#8b919e}.clear-input{font-size:21px;color:#969ba6;width:24px;height:30px;flex-shrink:0}.search-action{height:44px;min-width:39px;font-size:14px;color:#697182}.search-action.ready{color:var(--brand);font-weight:600}
main{position:relative;padding:0 10px 28px;display:flex;flex-direction:column;gap:12px;height:652px;overflow:auto;scrollbar-width:none}main::-webkit-scrollbar{display:none}.panel{background:#fff;border:1px solid #5b677c0b;border-radius:13px;padding:17px 16px;box-shadow:0 3px 14px #2c354806}.section-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:15px}.section-head h2{display:flex;align-items:center;gap:7px;font-size:15px;font-weight:600;line-height:1.5;margin:0}.section-head h2>svg{color:#9298a5}.clear-history{display:flex;gap:5px;align-items:center;font-size:11px;color:#858c99;min-height:24px}.chip-row{display:flex;gap:8px}.chip-row+.chip-row{margin-top:9px}.chip{display:flex;align-items:center;justify-content:center;min-height:33px;padding:0 13px;border:1px solid #f0f1f4;border-radius:9px;background:#f6f7f9;color:#5d6576;font-size:12px;white-space:nowrap}.expand{display:flex;align-items:center;justify-content:center;gap:5px;color:#858c99;font-size:11px;width:100%;min-height:23px;margin:12px 0 -5px}.expand span{font-size:14px;line-height:1}.warm-icon{color:var(--brand);display:flex}.hot{background:#fff6ef;border-color:#ffead9;color:#a85422;border-radius:19px;padding:0 14px}.divider{height:1px;background:#f0f2f5;margin:19px 0 16px}.discover-panel h3{font-size:12px;color:#858c99;font-weight:400;margin:0 0 1px}.questions{display:flex;flex-direction:column}.question{display:flex;align-items:center;gap:12px;width:100%;padding:12px 0;text-align:left}.question+.question{border-top:1px solid #f2f3f6}.question-body{flex:1;min-width:0}.question-title{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:14px;line-height:1.65;font-weight:500}.question-meta{display:flex;align-items:center;gap:5px;font-size:10px;line-height:1.5;color:#9298a5;margin-top:5px}.chevron{color:#b6bdc8;display:flex}.discover-panel{padding-bottom:5px}.alumni-panel .section-head{margin-bottom:14px}.alumni{display:flex;justify-content:space-between;gap:12px}.alumnus{display:flex;flex-direction:column;align-items:center;gap:8px;min-width:0;flex:1}.alumnus img{width:40px;height:40px;object-fit:cover;border-radius:50%;background:#f1f2f5}.alumnus span{font-size:11px;color:#667082;max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.home-indicator{position:absolute;bottom:8px;left:50%;width:115px;height:4px;border-radius:4px;background:#25262d;transform:translateX(-50%)}.note{color:#89909b;font-size:11px;line-height:1.8;margin:17px 0 0}
.ambient{overflow:hidden}.panel{padding-top:15px;padding-bottom:15px}.section-head{margin-bottom:12px}.chip{min-height:31px}.chip-row+.chip-row{margin-top:8px}.expand{margin-top:8px}.divider{margin-top:16px;margin-bottom:13px}.question{padding-top:10px;padding-bottom:10px}.discover-panel{padding-bottom:5px}.alumni-panel .section-head{margin-bottom:12px}main{height:664px;overflow-x:hidden;padding-bottom:12px}
@media(max-width:880px){.board{width:100%;padding:20px 12px}.board-head{display:block}.board-head p{margin-top:8px}.screens{flex-wrap:wrap;justify-content:center}.phone{max-width:calc(100vw - 24px)}}
</style><div class="board"><div class="board-head"><h1>Quanta · 搜索页</h1><p>沿用首页 / 关注页的浅杏光晕、橙色强调与白色卡片</p></div><div class="screens"><div><p class="screen-label">默认状态<span>两行历史 · 六个热词 · 三条问题</span></p>${phone('default', false)}</div><div><p class="screen-label">输入状态<span>输入后右侧显示「搜索」</span></p>${phone('typing', true)}</div></div><p class="note">设计预览 · 内容、头像和点赞数为展示样例 · 推荐质量规则暂未实现 · 未修改小程序页面及后端逻辑</p></div>
<script>
document.querySelectorAll('.phone').forEach(phone=>{
 const input=phone.querySelector('input'),action=phone.querySelector('.search-action'),clear=phone.querySelector('.clear-input');
 function update(){const ready=!!input.value.trim();action.textContent=ready?'搜索':'取消';action.classList.toggle('ready',ready);clear.hidden=!input.value;}
 input.addEventListener('input',update);clear.addEventListener('click',()=>{input.value='';update();input.focus();});
 phone.querySelectorAll('.chip').forEach(chip=>chip.addEventListener('click',()=>{input.value=chip.textContent;update();}));
 phone.querySelector('.expand').addEventListener('click',e=>{const extra=phone.querySelector('.extra');extra.hidden=!extra.hidden;e.currentTarget.innerHTML=extra.hidden?'展开全部 <span>⌄</span>':'收起 <span>⌃</span>';});
 phone.querySelector('.clear-history').addEventListener('click',()=>{if(confirm('确认清空预览中的搜索历史吗？')){phone.querySelector('.history-chips').innerHTML='<p style="font-size:12px;color:#858c99">还没有搜索记录</p>';phone.querySelector('.expand').hidden=true;}});
});
</script></html>`;
fs.writeFileSync(path.join(out, 'preview.html'), html);

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ viewport: { width: 880, height: 1040 }, deviceScaleFactor: 2 });
    await page.goto(pathToFileURL(path.join(out, 'preview.html')).href);
    await page.evaluate(async () => { await document.fonts.ready; await Promise.all([...document.images].map(i => i.decode())); });
    await page.screenshot({ path: path.join(out, 'search-overview.png'), fullPage: true });
    for (const id of ['default', 'typing']) await page.locator('#' + id).screenshot({ path: path.join(out, `search-${id}.png`) });
    console.log(JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('.phone')].map(p => ({ id:p.id, horizontalOverflow:p.scrollWidth>p.clientWidth, historyRows:p.querySelectorAll('.history-chips .chip-row:not([hidden])').length, hotKeywords:p.querySelectorAll('.hot').length, questions:p.querySelectorAll('.question').length, zeroLikesShown:[...p.querySelectorAll('.question-meta')].some(x=>x.textContent.trim()==='0 赞'), alumniVisible:p.querySelector('.alumni-panel').getBoundingClientRect().bottom<=p.querySelector('main').getBoundingClientRect().bottom })))));
  } finally { await browser.close(); }
  console.log(out);
})().catch(error => { console.error(error); process.exitCode = 1; });
