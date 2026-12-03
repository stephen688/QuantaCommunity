# 首页 Quanta 样式还原 Implementation Plan

> 按用户授权在当前任务执行；视觉参考为第一版白色卡片加官方 QT 标识的三张首页图。只改首页，其他页面不动。

**Goal:** 微信小程序首页还原 QT 品牌头部、低饱和光晕、整行搜索、分类与推荐/热度、白色卡片及首页橙色导航。

**Architecture:** 重写首页 WXML/WXSS，新增首页私有 feed-card 组件；保留已验证的推荐/曝光/分页业务链。共享 tabbar 通过首页 selected=0 分支渲染全新首页外观，其他分支原样保留。不改全局主题或共用 content-card。

**Tech Stack:** 现有原生 WXML/WXSS/TypeScript，无运行时依赖新增。

**Spec:** 用户本轮要求与已确认三张生成图（首图 exec-cb7bfdf4-15fb-44bb-9157-9ce4a417b50a.png）。生成图仅为布局/样式参考，真实接口数据不伪装为示例帖。

**2026-10-07 补充范围：** 用户要求“默认”改“推荐”，确认首页接后端推荐流并修复图片。前端已有 `/content/recommend` 会话调用；本地后端 discovery 开关关闭，需启用现有协议。后端 `FeedQueryServiceImpl.assembleSnapshotVOs` 补一次批量图片查询及 `images` 返回，不改排序、审核或数据库数据。另按用户截图重写首页空状态，其他页共用空状态保持原样。

- 图片修复验证：在既有推荐服务测试补返回图片/无图/一次批量查询断言，RED/GREEN 后验证真实 HTTP 与小程序图片。
- 推荐验证：本地开启 discovery，检查真实返回 `feedSessionId/recommendationState` 及空内容时的再看入口；不清除曝光记录，不改生产开关默认值。

## Global Constraints

- 首页导航使用真实微信胶囊与设备导航尺寸，不绘制假的状态栏或胶囊。
- 新视觉层独立编写；业务服务、身份校验和推荐会话继续使用现有真实链路。
- 白色阅读卡片，#FF6700 品牌重点、#C94F00 小字、#20243A 标题、#F6F7F9 页面底；仅头部低透明杏/珊瑚光晕。
- 保留其他页面、全局 app.wxss、已有 content-card 和用户未提交变更。
- 少量定向交互验证、typecheck 和开发者工具真实渲染；不全量测试、不压测、不提交。

## Task 1：首页专用卡片

Files: `miniprogram/pages/home/components/feed-card/index.{ts,json,wxml,wxss}`，新 SVG 图标放同组件 assets；`tests/home-feed-card.test.cjs`。

- [x] 先补 3 项定向验证：真实组件数据投影，连续点赞/收藏状态以服务返回为准，失败释放锁且不回写假成功；确认空实现行为断言导致 RED。
- [x] 编写全新卡片。消费 ContentCardModel；输出 cardtap、tapauthor、interactionchange，继续使用 setContentLike/setContentCollect 与 ensureLoggedIn。生活图文按两列展示最多两图，更多图片可进入详情；专业回答入口未知数量时只显示“查看回答”。
- [x] 卡片保留作者跳转、数字、图片和阅读层级；不新增无行为的更多菜单。

## Task 2：首页布局与导航

Files: `pages/home/index.{ts,json,wxml,wxss}`、`custom-tab-bar/index.wxml`，新首页 tabbar 样式独立 `home.wxss` 及组件专用 SVG。

- [x] `navigationStyle=custom`；getWindowInfo/getMenuButtonBoundingClientRect 计算安全区，QT直接使用 /images/quanta-mark-ref.png，真实胶囊右侧留位。
- [x] 重写首页结构与样式；保持 .home__observed-card 和既有事件绑定，推荐排序使用 recommend 语义；首页作用域单独覆写主题变量，其他页面不受影响。
- [x] 首页导航 selected=0 单独新 WXML/样式，其他页使用原 WXML。保持未读/实名认证/切换原处理；消息红点与无数字书签按批准图片展示，数量保留在数据及 aria 中；静止为主，局部缓慢光点及点击反馈，兼容减少动效偏好。

## Task 3：验证与收尾

- [x] `node --test tests/home-feed-card.test.cjs tests/recommend-discovery.test.cjs` 与 `npm run typecheck`。
- [x] 微信官方 wcc/wcsc 编译通过；开发者工具实际验证推荐/热度/分类、搜索与详情跳转，并取得真实图片截图。关注页往返自动化发生 SDK 超时，未标为通过；非首页旧分支经源码复核保留。未进行本机之外的真机验收。
- [x] 独立只读复审、范围 diff 和截图对照，记录结论；仅补后端推荐图片装配，其他页面不改，不提交或推送。

## 最终补充记录

- 首页空状态采用浅杏图形、正常文字间距及浅橙圆角按钮，原事件与推荐状态判断保留。
- 最新滚动要求：QT 品牌导航固定；搜索与分类随内容滚走，保留透明磨砂。曝光视口只扣固定品牌导航高度。
- 已运行：卡片/推荐原定向测试 11 项通过；新增滚动视口测试 RED/GREEN 通过；typecheck 通过；后端图片装配测试 RED/GREEN 通过；后端 compile 通过。
- 真实 HTTP：推荐首屏与下一页各 5 条，同会话重放 ID 一致、两页不重复；推荐和热度返回图片数组，图片请求 HTTP 200。
- 本地 application-local-secret.yml 开启现有 discovery；后端 PID 19652 使用当前 target/classes 重启。生产开关默认配置未修改。
