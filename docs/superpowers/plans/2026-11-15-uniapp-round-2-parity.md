# 第二轮 · 补齐旧版功能

**目标**：新版覆盖现有微信小程序全部 20 个页面和用户可见流程，导入第三轮的候选版本。

**架构**：继续在 `demo0-uniapp` 内迁移，沿用第一轮请求、路由、会话、列表和提交恢复逻辑。保留现有业务权限与 API 合同，迁入剩余页面和第一轮延后的动作。

**技术栈**：uni-app、Vue 3、TypeScript、Vite、微信开发者工具。沿用第一轮已锁定的项目依赖。

**入口条件**：[第一轮计划](2026-11-15-uniapp-round-1-mvp.md)已验收。继续执行该计划的三轮共同约定，包括旧小程序和管理端只读、UI 对照、原 AppID 预览和独立测试数据。

## 任务 1 · AI 搜索和来源跳转

**新项目文件**：`demo0-uniapp/src/pages/search-ai-detail/index.vue`、`src/components/AiSummaryCard.vue`、`src/api/rag.service.ts`、`src/features/ai-summary-text.ts`。调整 `src/pages/search-result/index.vue`、`src/navigation/routes.ts`、`src/pages.json`。

**旧端对照**：`demo0-miniprogram/miniprogram/pages/search-result/`、`pages/search-ai-detail/`、`components/ai-summary-card/`、`services/rag.service.ts`、`utils/ai-summary-text.ts`、`demo0-miniprogram/tests/search-result-pages.test.cjs`。下文新项目路径以 `demo0-uniapp/` 为根，旧端业务源以 `demo0-miniprogram/miniprogram/` 为根。

- [ ] 用旧端 `buildRagSearchRequest` 和响应映射对接 `/rag/search`，迁移结果页摘要卡片、AI 详情、摘要段落、相关来源和引用跳转。保留关键词、内容类型、空结果、超时和重试状态。搜索失败时保留已经得到的普通结果。
- [ ] 给搜索请求绑定当前关键词、类型与请求批次。模拟「开始搜索甲 → 切到乙 → 乙先返回 → 甲后返回」，断言摘要、来源和下一页都对应乙。再用真实测试服务验证至少一个带引用的结果能打开原帖。
- [ ] 在真机核对普通搜索与 AI 搜索的切换、结果返回、正文滚动及错误提示。测试服务未启用真实 AI 时，记录界面模拟结果及服务实测所缺的配置。

## 任务 2 · 我的资产和资料全量对齐

**新项目文件**：`src/pages/my-liked/index.vue`、`src/pages/browse-history/index.vue`。调整 `src/pages/{mine,my-content,my-collect,profile-edit,user-profile}/index.vue`、`src/api/{user,user-auth,user-content}.service.ts`、`src/pages.json`。

**旧端对照**：同名页面、`services/user-content.service.ts`、`services/user-auth.service.ts`、`demo0-miniprogram/tests/my-assets-navigation.test.cjs`、`tests/user-pages-layout.test.cjs`。

- [ ] 接入我的点赞与浏览历史，按旧端使用列表分页和 `/user/browse/history/clear`，绘制空态、失败重试和清空确认。核对点赞取消后返回列表、浏览后历史更新和清空后的列表与分页状态。
- [ ] 按旧端补齐我的发布类型与审核状态、首次发布引导、关注与公开资料；确认头像上传、资料更新、在校生/校友的两条实名认证分支，以及待审、通过和失败状态。沿用服务端审核结果。
- [ ] 在真机分别进入四类资产列表（发布、点赞、收藏、浏览记录），点开内容后返回，对照页面保留的筛选、滚动位置、列表状态和类型分流。切换账号，验证个人数据按当前账号重取。

## 任务 3 · 详情、内容治理与互动边界

**新项目文件**：调整 `src/pages/{home,user-profile,detail-life,detail-pro,answer-detail,publish,publish-answer}/index.vue`、`src/components/{ContentCard,CommentList,CommentComposer,DetailActionBar,MediaUploader}.vue`、`src/api/{content,answer,comment,upload}.service.ts`。以 `src/features/report-flow.ts` 承载旧端可共用的举报选项与处理。

**旧端对照**：`utils/report-flow.ts`、`utils/content-actions.ts`、`components/comment-composer/`、`pages/home/components/feed-card/`、`demo0-miniprogram/tests/{bot-comment,content-actions,professional-qa-layout}.test.cjs`。

- [ ] 按旧端入口补齐内容和评论举报、本人内容和评论删除、回答点赞及删除、提问者采纳。同一操作在列表、详情和回答页使用相同接口语义。服务端拒绝时保留可理解的失败信息，操作成功后刷新受影响视图。
- [ ] 补齐已有的评论回复、助手提及及内容回显，保留格式、图片和被回复账号。旧端通过 `mentionBot` 传给 `/comment/send`，新版保持该字段和原交互。联调用测试账号与测试助手配置。
- [ ] 验证发布、回复和采纳后的跨页同步。用内容作者、其他已授权用户、未登录用户分别核对按钮展示与真实接口结果。模拟删除或举报请求失败，检查列表仍保留原内容及可重试反馈。

## 任务 4 · 通知导航与现有入口逐项对齐

**新项目文件**：调整 `src/pages/{notification,notification-interaction,detail-life,detail-pro,answer-detail}/index.vue`、`src/navigation/notification-target.ts`、`src/navigation/routes.ts`、`src/components/QuantaTabBar.vue` 和 `src/pages.json`。

**旧端对照**：`services/notification-interaction.service.ts`、`utils/{notification-category,notification-comment-focus}.ts`、`demo0-miniprogram/tests/{notification-page,notification-interaction,notification-comment-focus}.test.cjs`。

- [ ] 对照旧端逐个核齐现有消息分类、操作和未读状态。补齐评论与回复定位、回答详情跳转、关注通知跳用户主页，以及原消息缺字段、目标删除或请求失败时的反馈。沿用旧端路由参数及一次性定位记录。
- [ ] 比对 `demo0-miniprogram/miniprogram/app.json` 与新版 `src/pages.json` 的全量页面路径、首屏、四个 Tab 和可见入口。核对第一轮暂缓的入口已接入对应页面。对原页面逐个核对 `onLoad` 参数、返回路径、分享可用路径、滚动和触底事件，按原有能力验收。
- [ ] 用真实通知验至少一条跟帖回复和一条回答评论。验证目标内容跨页后定位到正确评论，缺目标时能返回当前详情或看到提示。切换账号后旧未读数和旧页面数据不会继续显示。

## 第二轮验收

- [ ] 在 `demo0-uniapp` 执行 `npm ci`、`npm run typecheck`、第一轮与第二轮的定向验证、`npm run build:mp-weixin`。记录构建产物和测试环境。
- [ ] 核验已注册 20 个旧版对应页面，且第二轮补齐的 AI 详情、点赞、浏览历史以及通知、认证和治理扩展操作均可进入。复走第一轮双账号闭环。给第三轮列出具体的界面偏差、迁移回归与尚缺的真实服务验收证据。
- [ ] 比对旧小程序和管理端的目录状态和内容，保存本轮候选构建和已验证行为，交接[第三轮计划](2026-11-15-uniapp-round-3-acceptance.md)。

## 2026-11-16 本机进展

- 注册与旧版完全一致的 20 个页面、4 个底栏入口和首页。恢复搜索结果页入口加载普通结果，并接入 AI 摘要、详情和来源。第三轮已用本地模型生成的摘要验证编译产物中的摘要卡、AI 详情和来源跳转。正式模型的摘要质量和手机触控待验。
- 我的点赞和浏览历史已接入。登录后可退出并清会话、资料缓存。定向检查覆盖取消点赞后返回列表、历史清空后迟到分页、普通搜索游客分支、旧 AI 与旧分页响应不能覆盖新搜索。
- 验证了回复通知和回答评论通知的实际路由目标，补齐只有回答 ID 的审核通知。真实 API 验证通过取消点赞和收藏、清空历史、评论回复、回答评论和采纳；真实微信账号与设备验收仍待进行。
- `@框框` 已在隔离环境验证到真实 QuantaBot 投递和回复。评论 510 触发回复 511，人工审核通过后新版楼中楼读取到回复及 AI 标识。云审核和真机展示待验。
- 产物和证据见[迁移验收记录](../../../demo0-uniapp/docs/migration-acceptance.md)。第三轮先做本机可完成的验证，缺少的服务和设备证据继续保留在验收清单。
