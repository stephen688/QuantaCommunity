# 个人内容四页 Quanta 改版 Implementation Plan

> 用户已确认四屏效果图，当前会话直接执行；保留未提交的其他改动，不提交或推送。

**Goal:** 我的发布、我的收藏、我的点赞、浏览历史与批准的橙白效果图统一。

**Architecture:** 四页复用 quanta-navbar；content-card 增加 opt-in `theme="quanta" layout="assets"`，复用已有 Quanta 作者行、图标和操作处理器。页面共用局部 WXSS，保持服务、审核筛选、刷新分页、交互回写及清空确认逻辑。

**Tech Stack:** 原生小程序 TypeScript / WXML / WXSS、Node test、微信官方编译器与开发者工具。

**Spec:** 用户确认的 `C:/Users/dwc12/.codex/generated_images/01a11b20-1319-7572-81ea-3e8d76c15597/exec-b06f8df3-bbfa-43b9-9b1b-cd74551fbb90.png`；既有设计说明 `design-system/校友社区/secondary-pages/my-assets.md`。

## Global Constraints

- 仅四页与所需共享组件的可选展示模式；不修改全局主题或其他页面默认展示。用户后续明确授权补齐四个个人列表的后端图片投影，仅展示装配，不调整业务逻辑。
- #F6F7F9 背景、#FFFFFF 卡片、#20243A 主文本、#747B8A 次文本、#FF6700 / #C94F00 品牌色；浅杏导航，白色圆角卡片，二级页无底部主导航。
- 发布保留全部 / 审核中 / 已通过 / 已驳回；收藏点赞不增加筛选；历史保留清空全部及确认。
- 真数据来自现有服务，不写入效果图的示例数据；验证 fixture 仅临时存在于页面内存并恢复。
- 尺寸检查与真机证据分别说明，不执行全量测试或压测。

## Task 1: 四页与共享卡片

Files: `miniprogram/pages/{my-content,my-collect,my-liked,browse-history}/index.{ts,js,json,wxml,wxss}`、`miniprogram/styles/my-assets-shared.wxss`、`miniprogram/components/content-card/index.{ts,wxml,wxss}`、`tests/search-result-card.test.cjs`。

- [x] 在现有真实 TS 编译测试中增加 assets 模式：生活保留大图布局、专业保留回答入口、作者/交互/审核状态保留、无搜索高亮；运行并确认 RED。
- [x] 增加 assets 展示开关，复用 Quanta 作者行和图标；生活双图及额外数量，专业缩略图，收藏只显示书签；其他模式默认不变。
- [x] 四页接入导航指标与返回处理，直接入口回到我的页；导航固定，内容留出动态高度；本地主题及四页结构保持原事件绑定。
- [x] 定向卡片测试、typecheck、官方 WXML/WXSS 编译；不为颜色或静态 CSS 编写镜像测试。

## Task 2: 可复核交付

Files: `docs/verification/2026-10-08-my-assets/*`。

- [x] 开发者工具读取四页真实数据，测量导航、卡片、审核筛选、双图；临时 fixture 已恢复，不发送清空/点赞/收藏写操作。截图 API 超时，改用生产 WXML/WXSS 的浏览器预览并标注来源。
- [x] 四页返回/无效导航高度由生产 TS 行为测试覆盖，实际直接入口返回通过；原生正常往返不稳定，列为未通过完整验收。审核徽章及图片由 fixture 尺寸和实现预览核对。
- [x] 使用只读 reviewer 检查本轮与起始快照的差异，修正重要问题，记录证据及验收边界。

## Task 3: 用户追加授权的图片展示装配

Files: `../demo0/src/main/java/com/quanta/demo0/content/service/impl/ContentQueryServiceImpl.java`、`../demo0/src/test/java/com/quanta/demo0/content/service/impl/ContentQueryServiceImplPersonalListTest.java`。

- [x] 先运行新测试确认图片缺失的 RED：6 项中 5 项预期失败，无测试错误。
- [x] 三个个人列表 opt-in 批量补图，历史在原可见性过滤后补图；公开资料保持原投影，无逐帖图片查询。
- [x] 13 项定向测试通过；按原启动参数重新加载本地服务，验证四个真实列表 HTTP / 业务均 200，所有行具备 images 数组，抽查返回的照片 HTTP 200。
- [x] 后端展示投影的独立只读复查无 Critical / Important / Minor 回归。

## Task 4: 用户追加的主页面顶部一致性

Files: `miniprogram/components/quanta-navbar/index.{ts,wxml,wxss}`、`miniprogram/pages/mine/index.{ts,js,json,wxml,wxss}`、`miniprogram/pages/follow/index.{wxml,wxss}`。

- [x] quanta-navbar 新增 opt-in brand 模式，保留 detail 默认；mine 接入自定义导航和动态占位；follow 标题改关注动态并移除重复大标题。
- [x] 两项新行为检查先 RED 后 GREEN；41 项定向检查和 typecheck 通过；官方模板/样式编译通过。
- [x] 原生 mine/follow 容器实测 top=0、390×91px；独立只读复查无确认问题。原生截图及真机依旧未验证。
