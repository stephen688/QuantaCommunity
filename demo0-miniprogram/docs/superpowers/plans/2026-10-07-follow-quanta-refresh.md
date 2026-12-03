# 关注页 Quanta 样式 Implementation Plan

> 用户已确认效果图，当前会话直接执行。保持现有业务链，不提交或推送。

**Goal:** 关注页与已优化首页统一 QT 品牌头部、浅杏光晕、白色卡片、橙色筛选及底部导航。

**Architecture:** 关注页独立 WXML/WXSS 主题；注册复用首页 feed-card，沿用 ContentCardModel 和原有事件契约。底部新视觉仅扩展到 selected=1，消息和我的继续使用旧分支。

**Tech Stack:** 原生 WXML/WXSS/TypeScript，现有微信开发者工具和 node:test。

**Spec:** `design-preview/follow-quanta/preview.html`、`follow-overview.png`，用户“可以，就按这个来”。

## Global Constraints

- 固定 QT 品牌导航；真实微信状态栏、原生胶囊尺寸，页面不绘制假状态栏或胶囊。
- 页面 #F6F7F9、卡片 #FFFFFF、标题 #20243A、强调 #FF6700、小字 #C94F00。
- 关注动态标题、副标题、全部/生活/专业随内容滚走。
- 保留真实关注 API、筛选请求令牌、分页、下拉刷新、作者/详情跳转、点赞收藏回写。
- 卡片使用真实数据，不把效果图示例帖写入产品。
- 不修改首页业务、全局主题、共用 content-card、后端及无关已有变更。

## Task 1：关注页与底部导航

Files: `pages/follow/index.{ts,json,wxml,wxss}`、`custom-tab-bar/index.wxml`、`custom-tab-bar/home.wxss`、`custom-tab-bar/assets/follow-orange.svg`；test `tests/follow-page.test.cjs`。

- [x] 先验证设备状态栏/胶囊安全间距，以及缺失设备 API 时数据仍能加载；两项 RED 为缺失导航尺寸字段。
- [x] 增加关注页导航尺寸初始化，分类触摸适配到原有 onFilterChange；保留 emptyReason 分流。
- [x] 重写关注页布局和局部主题；复用首页卡片，独立空状态、骨架、真实错误重试与分页 footer。
- [x] 新导航分支扩展到首页和关注，selected=1 使用橙色关注图标；首页当前视觉不变。
- [x] 两项新增导航检查及三项原卡片检查 GREEN；typecheck 通过。

## Task 2：渲染与复审

- [x] 官方 WXML/WXSS 编译，开发者工具检查三类筛选、空状态操作、首页/关注往返及滚动。
- [x] 记录截图限制：App.captureScreenshot 在关注页超时，未取得关注页实际截图；预览图不作为真实渲染截图。
- [x] 按 requesting-code-review 检查项由主 agent 完成源码复核；已派发两名子 agent，但都因额度限制失败，无独立复审结论。
- [x] 更新本文件验证记录，不执行提交或推送。

## 验证记录

- `node --test tests/follow-page.test.cjs tests/home-feed-card.test.cjs`：5/5 通过；`npm run typecheck` 通过。
- 微信官方 `wcc.exe`、`wcsc.exe` 编译关注页、卡片及导航通过。
- 当前 DevTools 项目为本工作区 `demo0-miniprogram`；自动化已找到新 `.follow__category` 三个入口。全部、生活、专业各返回真实关注数据 10 条，errorType 为空。
- 关注页导航 selected=1，首页返回 selected=0。滚动 300px 后品牌栏页面坐标 top=300、scrollTop=300，即仍固定在视口 top=0。
- 空状态通过临时 setData 注入验证，未修改关注关系或数据库。分区空按钮返回全部并重新加载真实关注流，未关注空按钮导航到首页。最终留在关注页，恢复真实请求结果 10 条。
- SDK 截图接口在关注页超时；没有实际截图、没有手机真机验收。无全量测试、无压测、无写入互动数据。
- 原关注 API、请求令牌、分页、刷新逻辑及回写契约保持；只扩展底部新视觉分支到关注页。其他页产品文件与后端未由本任务修改。
- 详细行为结果：`docs/verification/2026-10-07-follow/runtime.json`。
