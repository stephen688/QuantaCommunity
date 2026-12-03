# 微信小程序迁移验收记录

2026-11-16。新版使用 uni-app / Vue 3 / TypeScript。开发机为 Windows，Node v24.15.0、npm 11.15.0。微信开发者工具为 Stable 2.01.2510280，已编译过第一轮修复后的包，模拟器基础库为 3.17.6。以下记录分别列明源码对照、微信编译、接口验证和设备验收。

## 构建和对照

- `npm run typecheck`、`npm test` 的 22 项定向检查与 `npm run build:mp-weixin` 通过。`npm run verify:mp-weixin -- ../demo0-miniprogram/miniprogram/app.json` 校验 20 个页面的顺序、4 个底栏入口、首页、组件、样式、素材和小程序全局配置。当前单主包的本地构建文件共 1,782,980 字节。
- 2026-11-17。从当前新版源码、检查脚本和锁定依赖配置创建干净目录，执行 `npm ci --offline --no-audit --no-fund`、`npm run typecheck`、`npm test`、`npm run build:mp-weixin` 和 `npm run verify:mp-weixin -- D:/QuantaCommunity/demo0-miniprogram/miniprogram/app.json`，均退出 0，22 项测试通过。干净构建含 20 页、4 个底栏入口，磁盘大小 1,782,231 字节。未复制 `.env.local`，构建中未发现本机联调地址。另对已导入的本地联调包解析 143 个 JavaScript 文件，531 个 `require` 均解析到构建包内文件，无动态模块路径。
- 使用已安装微信开发者工具的 `wcc.exe` 和 `wcsc.exe` 检查 40 份 WXML、41 份 WXSS，退出码均为 0。此前漏带底栏 `home.wxss` 的问题已修复，构建检查包含本地 WXSS 引用。
- 逐页比对旧 WXML 和新 Vue 模板的事件处理器及样式类，20 个页面均保留原有入口与样式类选择器。用 Node 加载实际微信构建，在模拟微信环境中以登录用户和游客各挂载 20 页，触发页面加载、显示和卸载。登录场景覆盖 26 个、游客场景覆盖 21 个请求路径，AI 响应用夹具。评论通知未取得目标时的渲染异常已修复，两组均无 Vue 渲染异常。界面布局、交互和真机生命周期仍需设备复验。
- 对照旧版和新版微信构建中可达的 20 页、19 个组件与原生底栏，页面配置和组件引用一致。核对了原生输入框、键盘、滚动、图片、插槽和分享入口的属性，搜索和评论组件的参数均进入生成的组件属性。解析新旧源码中 5,569 组直接样式选择器和声明，旧版规则均保留。三份公共样式文件内容一致，仍由同一批页面引用。新增样式只涉及「我的」退出按钮和评论发送按钮字色。此项为静态对照，界面截图、尺寸和实际触控待验。
- 比对全局配置发现构建漏带原生组件样式 `style: v2` 和 `sitemap.json`。已从新版 manifest 输出这两项，沿用旧项目的默认调试基础库 `3.15.2`。构建对照检查补配前复现失败，重新构建后通过。默认调试版本与最低运行版本分开记录，最低版本仍需运行验证。
- 微信 CLI 的工具连接可用。新版项目的页面自动化查询超时；同一环境下运行独立最小原生小程序，页面查询也超时。当前没有 20 页的模拟器实际渲染、触控或截图证据。
- 2026-11-17。官方稳定版 2.02.2609250 已核对 SHA-256 和腾讯签名，在临时目录解压。用附带的 `wcc.exe` 和 `wcsc.exe` 复编当期产物的 40 份 WXML、41 份 WXSS，均通过。开启新版标准命令行服务端口后，`wechatidecli.cmd islogin` 返回 `login: true`。`auto` 已读取原 AppID 权限，本次请求的模拟器调试端口尚未监听。另用 `wechatide.cmd automation_runtime_info --action currentPage` 读取页面，返回本机 Codex 访问授权超时。
- 在模拟微信环境里挂载了实际构建的组件，并调用构建产物为 WXML 生成的事件绑定。已测登录弹层通过模拟 code 登录并返回首页、输入关键词并从搜索卡片打开本地帖 208、返回搜索保留专业筛选、切换四个底栏页面及从底栏进入发布。评论框正确发出包含 `mentionBot: true` 的提交事件。本项验证到小程序事件和导航参数，未调用助手服务，也未代替界面触控验收。
- 在 Node 加载实际微信构建，给本地帖子详情响应加入两张测试图片。调用 WXML 第二张图片的点击绑定，验证 `wx.previewImage` 收到第二张原图及完整图片列表。发布页模拟选择两图，在上传未回包时移除第一张，再让两个回包先后到达，预览及发送参数均仅含第二张。发布请求在本地测试入口截获，微信照片选择器、原生预览和实际触控待验。

## 页面矩阵

每行均有源码对照与微信编译证据。设备列统一为待验。旧版截图和设计稿用于后续并排对照。

| 页面 | 旧版对照 | 当前通过的证据 | 设备 |
| --- | --- | --- | --- |
| `home` | [首页实测图](../../demo0-miniprogram/docs/verification/2026-10-07-home/home-top-final.png) | 本地推荐列表非空，迟到翻页和重复曝光检查通过 | 待验 |
| `follow` | [关注页实测图](../../demo0-miniprogram/docs/verification/2026-10-07-follow/current.png) | 底栏、卡片与列表入口源代码对照 | 待验 |
| `notification` | [消息中心实测图](../../demo0-miniprogram/docs/verification/2026-10-07-message/message-outline-live.png) | 真实通知已读，回答审核通知可解析回答 ID 和问题 ID | 待验 |
| `notification-interaction` | [评论通知实测图](../../demo0-miniprogram/docs/verification/2026-10-08-interaction-notifications/comment-live.png) | 真实回复通知与回答评论通知解析到正确评论和路由 | 待验 |
| `mine` | [我的页面实测图](../../demo0-miniprogram/docs/verification/2026-10-08-mine/mine-before-glyph-refinement.png) | 四类资产与认证入口，退出清除会话和资料缓存 | 待验 |
| `search` | [搜索页实测图](../../demo0-miniprogram/docs/verification/2026-10-07-search/search-real.png) | 本地热词接口与关键词搜索可用 | 待验 |
| `search-result` | [结果页旧版夹具图](../../demo0-miniprogram/docs/verification/2026-10-08-search-result/result-fixture.png) | 普通搜索真实返回；访客普通搜索和旧 AI/分页回包保护通过 | 待验 |
| `search-ai-detail` | [AI 详情旧版夹具图](../../demo0-miniprogram/docs/verification/2026-10-08-search-result/detail-fixture.png) | 编译产物在 Node 中接收本地模型生成的摘要，渲染 3 个段落，从来源 208 跳到原帖 | 待验 |
| `publish` | [发布页实测图](../../demo0-miniprogram/docs/verification/2026-10-07-publish/publish-live.png) | 真实文本发布、限流提示和写入后丢包恢复 | 待验 |
| `detail-life` | [生活详情旧设计](../../demo0-miniprogram/design-preview/detail-reading/detail.png) | 帖子、点赞收藏、评论回复和通知定位接口通过 | 待验 |
| `detail-pro` | [专业详情旧设计](../../demo0-miniprogram/design-preview/professional-qa/detail-pro.png) | 本地专业问题、回答列表和采纳通过 | 待验 |
| `publish-answer` | [发布回答旧设计](../../demo0-miniprogram/design-preview/professional-qa/publish-answer.png) | B 提交回答，A 可在问题详情查到 | 待验 |
| `answer-detail` | [回答详情旧设计](../../demo0-miniprogram/design-preview/professional-qa/answer-detail.png) | 真实回答详情、评论、采纳结果和审核通知 | 待验 |
| `profile-edit` | [资料编辑旧设计](../../demo0-miniprogram/design-preview/user-pages-quanta/profile-edit.png) | 本地验证昵称和头像 URL 保存、两类实名提交、审核状态及发布限制 | 待验 |
| `my-content` | [我的发布旧设计](../../demo0-miniprogram/design-preview/my-assets-quanta/my-content.png) | 发布恢复后的路由指向我的发布，保留分类和审核筛选 | 待验 |
| `my-liked` | [我的点赞旧设计](../../demo0-miniprogram/design-preview/my-assets-quanta/my-liked.png) | 真实取消点赞使列表移除该帖，跨页刷新检查通过 | 待验 |
| `my-collect` | [我的收藏旧设计](../../demo0-miniprogram/design-preview/my-assets-quanta/my-collect.png) | 实测新增收藏和取消收藏均反映在真实列表 | 待验 |
| `browse-history` | [浏览历史旧设计](../../demo0-miniprogram/design-preview/my-assets-quanta/browse-history.png) | 真实浏览记入列表，清空后无记录，迟到翻页不会还原记录 | 待验 |
| `user-profile` | [用户主页旧设计](../../demo0-miniprogram/design-preview/user-pages-quanta/user-profile.png) | 用户详情与列表入口源代码对照 | 待验 |
| `login` | [原登录模板](../../demo0-miniprogram/miniprogram/pages/login/index.wxml) | 两个本地模拟 code 换取各自 JWT；游客启动进入登录页 | 待验 |

## 本机业务验证

常用隔离服务运行在 `http://127.0.0.1:19191`。Java 使用本机已有构建，Redis、MySQL、RabbitMQ 和 Elasticsearch 使用本轮专用容器。MySQL 从本地环境只复制表结构，新建两名已实名的合成测试用户 A、B。图片审核和 RAG 检索使用额外启动的隔离实例，测试后关闭并清理数据库副本。

- 第一轮覆盖测试帖 208、问题 209、回答 109、评论 506、评论通知 883。重复提交使用同一个 `Idempotency-Key` 返回原内容 ID。连续发帖观测到 429 和等待时间。
- 第二轮实测取消点赞、取消收藏、加入及清空浏览历史。测试回复 507、回答评论 508，回复通知 885、回答评论通知 886 和采纳通知 887。新版路由解析分别从通知定位到生活帖 208 和回答 109。
- 第三轮让真实 Java 完成帖子 211 的写入，再在客户端传输层丢弃成功响应。B 读不到 A 的待确认记录，A 重开发布页后查询到原结果并清除本地记录，复投仍为 211。退出后新版令牌、用户 ID 与内存中的资料缓存已清除。
- 用真实隔离账号验证了推荐页从 211 续到 210，重放同一游标仍返回相同列表和游标，首屏曝光请求被接收。用普通用户请求受权限保护的接口返回 403 且保留会话，随后请求携带无效令牌返回 401，清除新版会话并只跳转一次登录页。
- 模拟换账号时，消息中心和互动通知立即清空旧列表与角标，旧响应不能覆盖当前通知。通知跳转缓存只能在当前会话使用。前一个问题页的点赞锁不会影响另一个页面实例。
- 补充账号切换检查。旧账号迟到的实名通过响应无法继续发帖，旧的资料读取与保存响应不会更改当前账号缓存，旧的用户主页响应也不会覆盖「我的」页。三个场景均由新增回归重现后修复。使用本地 Java 的合成账号 101、102 回放实际实名和资料响应，切换后未发出发布请求，缓存归属为 102，当前账号实名校验正常。
- 上传同样按发起请求时的登录会话校验。自动检查复现旧账号上传完成后在新会话返回图片地址，修复后改为提示重新上传，旧地址不会进入新会话表单。
- 验证了关注 A 后 B 的关注流出现 A 的帖子，随后取消关注。B 无法删除 A 的帖子，但可以提交举报 208，以及删除自己创建的测试评论 509。B 的实名状态和校友资料接口返回正常。
- 在只含合成数据的数据库副本验证资料页保存昵称和本机头像 URL，再次读取时两项一致。实名记录 12 从未提交开始，以在校成员身份提交并被驳回，带驳回原因回显，改用历届校友身份重提后通过。待审核时重复提交被拦截，未提交、待审和驳回状态均显示发布前的实名提示。复现并修复旧的已认证缓存覆盖最新驳回结果的问题。复走同一审核流程，确认最新结果生效。
- 常用实例的 `/rag/search` 关闭。另起的隔离实例用本机 BGE 中文向量模型和 Elasticsearch 检索，Qwen2.5-0.5B-Instruct 生成摘要。「社区迁移」返回来源 208、210、209、211。本机生成 138 个 token 用时 13.74 秒。用 Node 加载实际微信构建，以真实接口响应验证结果页摘要卡、详情的 3 个摘要段落及来源卡跳转 `/pages/detail-life/index?contentId=208`。本机摘要把专业问题和回答描述成重复条目，正式模型的摘要和引用效果待验。
- 用新版上传适配层向本地 Java 发送 multipart 的 `file` 字段，后端按预期拒绝了非图片文件。隔离实例以本机文件存储替代 OSS，上传 68 字节 PNG 并关联帖子 212。待审时公开详情拒绝访问。合成审核员通过现有审核 API 通过帖子后，详情返回图片 URL，从该 URL 读取到原 PNG。再次驳回后，作者的驳回列表含该帖，公开详情重新拒绝访问。云审核、云存储和微信内图片预览待验。
- 2026-11-17。在独立数据库副本和 RabbitMQ 虚拟主机，用新版评论服务在帖子 208 发出 `mentionBot: true` 的评论 510。真实 Java 投递事件，QuantaBot 消费并用本机 Qwen 生成回复，再通过已鉴权的 `/comment/send` 写入回复 511。回复初始待审，测试审核员通过后，新版楼中楼查询读到一条回复，作者为框框，`isBot` 为 `true`，可驱动现有 AI 角标。此次使用人工审核，云审核和真机角标显示待验。
- 现有后端会把回答审核通知发给答主，提问者到问题详情读取新回答。

开工文件哈希与收尾对比显示原小程序 671 个文件一致。管理端工作区有 6 个路径发生独立变化，本次迁移没有写入这些路径。迁移源码和文档位于新版项目及三轮计划文件。

## 设备和外部服务待验

还需对照 iOS、Android 实机上的 20 页布局和触控，包括导航返回、键盘、安全区、长文和多图。真机验收包括两个真实微信账号、原 AppID 的预览权限、手机可达的隔离 HTTPS 接口、图片上传和预览、正式测试模型的摘要质量以及实名与审核各状态。当前预览包通过本地配置连接 Windows 上的回环地址。微信扫码预览包、外部服务和真机证据尚未交付。

ADB 和 USB 设备列表均无可用测试手机。隔离 API `127.0.0.1:19191` 正常响应。模拟器验收仍需取得运行时连接，读取页面后执行交互。真机验收需要手机与可访问的隔离测试服务，以及允许原 AppID 生成扫码预览。
