# 第一轮 · 跑通社区 MVP

**目标**：交付可用原 AppID 在微信真机预览的社区 MVP。两个微信账号能完成生活帖、专业问答和互动通知的完整流程。

**架构**：新建独立的 `demo0-uniapp`，以 `demo0-miniprogram` 当前工作区作为功能和 UI 对照。沿用 Java 后端现有接口，用 Vue 3 页面和组件承载交互，通过 uni-app 接入微信小程序能力。

**技术栈**：uni-app（DCloud Vue 3 + TypeScript 模板）、Vite、npm、微信开发者工具。用 Vue 的响应式状态承载页面逻辑，按需提取旧端已经验证过的纯函数和类型。

## 三轮共同约定

- 原 `demo0-miniprogram` 和管理端 `demo0-admin` 的源码、资源、配置和已有改动均只读。迁移所需的代码、素材复制到新项目，构建产物和依赖也放在新项目。新版运行不依赖旧目录。
- 现有 UI 是所有迁移页面的验收底线。对照页面结构、配色、字号层级、控件位置、及加载、空白、失败、登录拦截等状态。可微调对齐、间距及适配细节，保留原页面和关键操作路径。
- 只交付微信小程序构建。使用原 AppID 在微信开发者工具里预览，正式线上版本继续服务。三轮的终点是新版可在真机验收的迁移结果。H5 和正式发布均在本计划范围外。
- 复用后端代码和 API 合同。真实写入全部使用测试环境中的独立数据。核实后端实例所连数据库、Redis、搜索索引和对象存储的隔离情况，并确认微信登录、请求与上传在手机上可用。可复用已有隔离环境，或者用现有后端配置启动测试实例。认证及内容审核沿用测试环境已有流程。
- 每轮交付可构建的小程序和对应检查结果。记录命令、结果、构建版本、环境和设备。区分自动检查、开发者工具预览、测试服务联调与真机验收。回归失败按全局工作规则定位和重试。
- 开工记录 `demo0-miniprogram` 和 `demo0-admin` 的现有状态，包含已修改和新增的文件。每轮收尾比对两个目录的状态和文件内容。一轮一个可回看的版本，提交时只暂存本轮点名的新项目或计划内容。

## 页面归属

下表路径都使用 `pages/<名称>/index`，Vue 文件写在 `demo0-uniapp/src/`。前一轮的页面在后续轮次继续验收。

| 轮次 | 首次纳入的页面 | 本轮产出 |
| --- | --- | --- |
| 第一轮 | `home`、`follow`、`notification`、`notification-interaction`、`mine`、`search`、`search-result`、`publish`、`detail-life`、`detail-pro`、`publish-answer`、`answer-detail`、`profile-edit`、`my-content`、`my-collect`、`user-profile`、`login` | 17 个页面的社区核心流程。资料页完成认证所需路径，普通搜索可用 |
| 第二轮 | `search-ai-detail`、`my-liked`、`browse-history` | 20 个页面全部迁入，补齐第一轮页面中的延后功能 |
| 第三轮 | 无新增页面 | 20 个页面逐一验收，修复迁移回归，交付可重复构建的微信预览版本 |

## 任务 1 · 新项目和真实联调入口

**新项目文件**：`demo0-uniapp/package.json`、`package-lock.json`、`.gitignore`、`src/manifest.json`、`src/pages.json`、`src/App.vue`、`src/main.ts`、`src/uni.scss`、`src/config/api.ts`。这些简写路径均相对 `demo0-uniapp/`，以下同。

- [ ] 从仓库根目录用 [DCloud Vue 3 + TypeScript 模板](https://uniapp.dcloud.net.cn/quickstart-cli.html)建项目。删除新模板里不用的示例入口。记录可用的 Node/npm 版本，固定依赖和锁文件，在 `package.json` 保留 `dev:mp-weixin`、`build:mp-weixin`，并用模板兼容的 `vue-tsc --noEmit` 提供 `typecheck`。

  ```powershell
  npx degit dcloudio/uni-preset-vue#vite-ts demo0-uniapp
  Set-Location demo0-uniapp
  npm install
  npm run build:mp-weixin
  ```

- [ ] 在新版的 `manifest.json` 中配置原小程序 AppID。微信开发者工具单独导入 `demo0-uniapp/dist/build/mp-weixin`。原 AppID 仅用于预览和连接对应的测试登录配置。记录手机是否能够请求测试 HTTPS 地址及上传入口。
- [x] 用本地环境变量 `VITE_QUANTA_API_BASE_URL` 注入测试接口地址。启动时显式报缺失配置，避免回落到旧端硬编码地址。AppSecret、测试账号信息、访问令牌和环境凭据只通过现有安全渠道配置。客户端缓存使用新版项目自己的键名前缀，避免同 AppID 调试时覆盖旧端会话、提交记录和访客标识。
- [ ] 开工先验证旧端可以使用的两名测试微信用户及实名状态、测试索引可搜索、测试图片可上传和查看。联调资源暂缺时先完成本地迁移，真实写入与真机验收以测试资源恢复为前提。

## 任务 2 · 会话、请求和应用外壳

**新项目文件**：`src/api/request.ts`、`src/api/auth.service.ts`、`src/state/session.ts`、`src/navigation/routes.ts`、`src/components/QuantaNavbar.vue`、`src/components/QuantaTabBar.vue`、`src/components/LoginSheet.vue`、`src/pages/login/index.vue`。**旧端对照**：`miniprogram/utils/request.ts`、`utils/storage.ts`、`services/auth.service.ts`、`constants/route.ts`、`app.json`、`custom-tab-bar/` 和 `components/login-sheet/`。

- [ ] 新版请求层采用 `request<T>(options: RequestOptions): Promise<RequestResult<T>>`，结果保留 `ok` 判别字段、数据和错误分类。沿用响应体 `code/msg/data`，令牌按旧端 `authorization` 头发送。迁移 HTTP 和业务 401、403、429 与提交相关的 409 处理，保留 `Retry-After` 和待确认、凭证冲突、过期状态。
- [ ] 小程序端用 `uni.login({ provider: 'weixin' })` 获取真实登录 code，接 `/user/login`，按旧端传参和保存登录结果，登录失效转登录入口一次，退出清会话并让依赖会话的视图刷新。测试环境显式区分模拟登录和真机登录。
- [ ] 按原路由、顺序和样式实现首页、关注、消息、我的四个 Tab，自定义导航栏、发帖入口、未读角标及底部安全区。确认微信返回、Tab 切换、遮罩层和键盘弹出均能正常定位和关闭。
- [ ] 验证矩阵覆盖真实登录、冷启动会话恢复、游客点击受保护操作、两个并发 401、403 不清会话、429 显示对应等待反馈。请求结果映射和多次跳登录这类容易回归的状态写自动检查。测试输入为同一会话两次 401，预期只触发一次登录导航。

## 任务 3 · 首页、关注、关键词搜索和用户页

**新项目文件**：`src/pages/home/index.vue`、`src/pages/follow/index.vue`、`src/pages/search/index.vue`、`src/pages/search-result/index.vue`、`src/pages/user-profile/index.vue`，对应的 `src/api/content.service.ts`、`follow.service.ts`、`search.service.ts`、`user.service.ts`，以及 `src/components/ContentCard.vue`、`StateBlock.vue`、`PageListFooter.vue`。**旧端对照**：同名页面 `index.ts/wxml/wxss/json`、`services/` 和 `utils/recommend-*`。

- [ ] 迁移首页 Tab、生活与专业卡片、关注流、个人主页和关注/取关。使用现有 `/content/recommend`、`/follow/feed`、`/follow/{userId}` 及用户公开资料、内容接口。按旧端查询语义迁移推荐会话、访客身份、游标、真实可见后曝光上报与重复曝光去重，保留原有发现分支开关。热点、分类切换、下拉刷新和触底分页沿用当前契约。
- [ ] 接通 `/search/content`、`/search/trending` 和搜索历史接口。对照搜索框、热词、历史、类型筛选、高亮、列表状态和结果跳转。第一轮普通结果页使用完整的关键词能力，AI 入口随第二轮接入。
- [x] 对会话隔离和异步回包加定向检查。用固定请求序列跑「旧游标翻页请求未结束 → 刷新成功并产生新游标 → 旧响应才返回」，验收列表与游标仍属于刷新后的状态。模拟曝光观测覆盖“接口返回但卡片未可见”和“可见后重复观测”两个场景。
- [ ] 真机验首页首屏、连续翻页、回到原卡片位置，验证从关键词结果、关注流和用户页进入对应生活或专业详情。以测试数据的搜索可见性验发帖后查询，保留索引本身已有的延迟表现。

## 任务 4 · 生活、专业和回答的读写闭环

**新项目文件**：`src/pages/{detail-life,detail-pro,publish,publish-answer,answer-detail,profile-edit}/index.vue`、`src/api/{answer,comment,interaction,submission,upload,user-auth}.service.ts`、`src/components/{CommentComposer,CommentList,DetailActionBar,MediaUploader}.vue`、`src/features/submission.ts`。**旧端对照**：同名页、`services/real-name.service.ts`、`utils/submission.ts`、`tests/submission*.test.cjs`、`tests/detail-reading.test.cjs`。

- [ ] 对照旧端详情类型分流、回答列表和回答详情，迁移图片预览、收藏、点赞、评论、回复和回答入口。按约定透传问题、回答、评论及父评论的 ID，评论发出后在对应线程刷新。
- [ ] 接入生活帖与专业问题表单、图片选择和上传、发布回答。上传沿用 `/common/upload` 的 `file` 字段，保留上传中、失败后重试和移除反馈。保留现有实名限制及提示，用资料页接通编辑基础资料和 `/user/auth/status`、`/user/auth/add`。真机用测试实名认证状态验证限制与通过两条路径。
- [ ] 发帖、发回答和评论沿用 `Idempotency-Key` 和 `/submission/status`，按原场景及内容保存待确认记录。结果未知时查询原提交，原账号提交同一内容时复用原凭证。测试先让服务端写入成功后丢弃响应，再恢复或重启，预期查到原记录且内容只新增一次。切换账号时拒绝恢复他人记录。凭证冲突、过期和待确认都保留可识别反馈。
- [ ] 在测试库用 A 发一条带图生活帖、提出一个专业问题，B 发布评论和回答。验证三种写入结果、详情更新及失败后恢复。采纳、删除、举报、助手等扩展操作在第二轮核齐。

## 任务 5 · 消息与个人资产

**新项目文件**：`src/pages/notification/index.vue`、`notification-interaction/index.vue`、`mine/index.vue`、`my-content/index.vue`、`my-collect/index.vue`，相应的 `src/api/notification.service.ts`、`user-content.service.ts` 与 `src/navigation/notification-target.ts`。**旧端对照**：同名页、`services/notification-interaction.service.ts`、`utils/notification-category.ts`、`utils/notification-comment-focus.ts`、`tests/notification-comment-focus.test.cjs`。

- [ ] 迁移消息概览、互动列表、未读角标、单条已读与一键已读，解析旧通知的目标 ID。收到生活帖评论或专业回答通知可进入正确内容，旧消息缺目标时用现有提示策略。
- [ ] 迁移我的首页、我的发布、收藏列表、退出和资料入口。详情发生点赞、收藏或关注变化后，按旧端刷新规则同步入口列表。后续轮次补入的页面与动作在首轮只开放已实现的路径，避免点击进入空页。
- [ ] A 使用第二台手机或同一台设备切换到自己的微信账号，打开真实通知，跳回 B 互动的内容。核对未读数字的前后变化。A 能在我的发布找到内容，B 能在收藏找到收藏对象；切换账号后列表重新加载。

## 第一轮验收

- [x] 在 `demo0-uniapp` 用 `npm ci`、`npm run typecheck`、针对新增高风险逻辑的自动检查、`npm run build:mp-weixin`。记录结果、输出目录和构建版本。
- [ ] 对照已迁的 17 页，在开发者工具覆盖主要状态，并在真机对照首页、详情、发帖、评论、登录、消息的布局、触控和键盘表现。至少用一台真机、两个真实测试微信账号跑完双向闭环。
- [ ] 验收交付：登录，A 发带图生活帖；B 搜索、点赞、收藏并评论；A 从消息返回帖子。A 提专业问题，B 发布回答，A 从问题详情找到该回答，B 收到该回答的审核结果。记录测试内容 ID、设备和构建信息用于复测。
- [ ] 比对 `demo0-miniprogram` 与 `demo0-admin` 的状态和内容，确认构建和真机预览都从新项目操作。核对第一轮剩余项全部落在[第二轮计划](2026-11-15-uniapp-round-2-parity.md)，再进入第二轮。

## 2026-11-16 本机联调记录

- Node v24.15.0、npm 11.15.0、uni-app Vue 3 编译器 5.34。依赖安装、类型检查、8 项自动检查和微信构建均通过。构建目录为 `D:/QuantaCommunity/demo0-uniapp/dist/build/mp-weixin`，检查覆盖 17 个页面、4 个底栏入口、组件和素材路径以及 AppID 匹配。
- 复用 Java 后端本机已有构建，API 监听 `127.0.0.1:19191`。MySQL 只复用本机库的表结构，另起 MySQL、Redis、RabbitMQ 和 Elasticsearch 容器，使用两个合成账号和新建数据。搜索依赖本机已有 IK 词典。
- 通过新版请求和业务模块验证两个测试账号登录、发帖、重复提交返回同一帖子、关键词搜索、点赞、收藏、评论、回答、查收藏、消息定位与已读。复测数据为生活帖 208、问题 209、评论 506、回答 109、评论通知 883。连续发帖时也观察到 429 和等待时间提示。
- 实测 A 可以查看 B 的回答，也能从评论通知定位原帖评论。回答审核通知发送给答主 B。现有后端没有给提问者发送新回答通知的流程，验收项按现有接口调整。
- 用户已在开发者工具导入新版。模拟器的视觉和触控、真机微信登录、上传和云审核仍待验。本机联调没有使用远端存储。
- 第二和第三轮补充了隔离身份下的失败恢复、真实推荐请求、本机图片上传及其待审结果，详见[迁移验收记录](../../../demo0-uniapp/docs/migration-acceptance.md)。以上未替代设备验收。
