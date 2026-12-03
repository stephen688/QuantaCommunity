# Quanta Web 用户端改进实施计划

> 执行时按 [仓库编码工作流](../../../demo0/AGENTS.md#6-编码工作流一个任务一个计划文件从开始到结束的动作序列) §6 逐项推进。行为变更先让针对性测试因预期原因失败，再做最小实现。每轮验收通过后记录证据，再推进依赖它的任务。

**目标** 让 Web 用户端的浏览、搜索、扫码登录、发布和通知流程能用真实数据走通。

**方案** 复用 Spring Boot 的用户、审核、推荐、搜索和通知链路。后端新增范围集中在扫码会话与一个可按话题筛选的帖子列表。排序、分页和提交恢复从现有接口接入。

**技术栈** Vue 3、TypeScript、Pinia、Vite、微信小程序、Spring Boot、MyBatis、MySQL、Redis、Elasticsearch、RabbitMQ、WebSocket/STOMP。

**范围依据** 2026-12-02 的用户端审查及后续确认。本节为同一份计划的需求基线。

**状态** 待实施。各项验收结果在执行后记录。

## 已确认范围

| 轮次 | 可观察结果 |
| --- | --- |
| 1 · 浏览和登录 | 真实关键词能搜到。首页帖子直接接在热门分区下方。游客能扫码登录并回到原页面。首页、问答和生活默认列表能翻页。 |
| 2 · 话题和过滤 | 点话题能按 ID 看到真实帖子。问答、生活分类及问答状态在分页前生效。搜索排序覆盖完整结果，详情和个人列表可续页。演示数据退出正式页面。 |
| 3 · 提交和交互 | 发帖、回答和评论超时后可以恢复原提交。通知红点能实时刷新，回复通知能定位。桌面键盘操作和错误反馈清楚。 |
| 4 · 发布验收 | 用同一版构建完成桌面与微信真机联调，写出可复核的测试结果、已知限制和发布回退入口。 |

- 首页保留顶部主导航和热门分区。移除下方的「关注／推荐／问答／生活／精华」及「综合／最新／最热」。
- 话题首版复用两侧已有的 26 个相同 ID，接真实帖子。关注跨设备同步、发帖手选话题入库、关注人数和趋势榜列作后续候选。窄屏适配、框架和依赖升级暂缓。
- 用户端为主。小程序改动限扫码确认和浏览历史分页兼容。复用现有鉴权、审核、限流、幂等和事件机制，接口在原行为上兼容扩展。

## 2026-12-03 本地执行状态

| 轮次 | 已实测 | 尚待验收 |
| --- | --- | --- |
| 1 | 主站 Elasticsearch 恢复，首页去掉重复入口并实测续页。扫码用测试微信码验证单次兑换和替换手机会话。 | 发布包含确认页的小程序版本后做真机扫码与原页回跳。 |
| 2 | 话题深链接、空列表、问答筛选与真实 MySQL 续页通过。搜索全局排序和翻页通过。浏览历史空页续翻有回归测试。 | 存量标签覆盖和正式数据量下的查询开销。 |
| 3 | 两账号实测回复、去重、Outbox、Inbox、STOMP 和定位。浏览器模拟丢失提交响应并刷新找回评论。灯箱和空标题用键盘通过。 | 按发布环境核对正式上传和审核。 |
| 4 | Web 构建和 Node 测试、小程序类型检查、Maven 全量通过。候选通过本地同源 HTTP 及 WebSocket 升级测试。 | 正式 HTTPS、真实微信和外部服务的同版本验收。 |

[本次 API 与浏览器验收记录](../../../demo0/docs/api-test/RESULTS.md)

## 实施前核对

- 执行前按路径查看工作区和生效环境。当前 `demo0-web/` 尚未被 Git 跟踪，提交范围按显式文件清单处理。环境恢复、正式发布和实际测试结果分别记录。
- **扫码会话规则已确认。** 同一账号只保留一个会话。网页兑换成功后替换手机会话，手机确认页显示这项提示。
- 每轮从仓库根目录检查工作区，运行对应测试并记录命令、版本、结果和阻塞。在仓库工作流下独立验证 Web、后端与真机，只有实际跑通的步骤才勾选。

## 主要文件

| 职责 | 入口与改动归属 |
| --- | --- |
| Web 首页和分类列表 | `demo0-web/src/views/HomeView.vue`、`QaView.vue`、`LifeView.vue`，以及 `src/api/index.ts` 和 `src/types/models.ts` |
| 扫码会话 | `demo0/src/main/java/com/quanta/demo0/user/controller/user/` 的 Web 登录门面，复用 `platform/security/service/SessionService.java`。Web 的 `LoginView.vue`、`stores/auth.ts`。小程序的 `miniprogram/services/auth.service.ts` 和确认页 |
| 话题和帖子读模型 | `demo0/src/main/resources/recommend-topics.json`、内容域 `ContentController`、`ContentQueryServiceImpl`、`ContentMapper.xml`，Web 的 `TopicsView.vue` 和 `constants/topics.ts` |
| 全局搜索排序 | `SearchDTO`、`ContentSearchServiceImpl`、`ContentIndexServiceImpl`、`ContentDocumentMapper`、`ElasticsearchQueryFactory`，Web 的 `SearchView.vue` |
| 提交恢复、详情与通知 | `demo0-web/src/views/PublishView.vue`、`DetailView.vue`、`NotificationsView.vue`、`ProfileView.vue`、`App.vue`、`components/layout/AppTopbar.vue`，以及既有 `/submission/status` 与 `/ws` |
| 发布与证据 | `demo0-web/vite.config.ts`、`demo0/docker-deploy-plan.md`、`demo0/docs/api-test/TEST_PLAN.md` 和 `RESULTS.md` |

## 第 1 轮 · 浏览和登录

### 1.1 恢复普通搜索

**作用范围** `demo0/src/main/resources/application.yml` 的 ES 连接，`demo0-web/src/views/SearchView.vue` 的加载、失败和空结果。配置以生效实例为准，索引和分词器核对 [现有 ES 迁移计划](../../../demo0/docs/plans/2026-09-26-elasticsearch-8-java-client-migration.md)。

- [ ] **基线** 用 `docker inspect --format '{{.State.Status}} {{json .HostConfig.PortBindings}} {{json .Mounts}}' demo0-es` 查看运行状态、端口和卷，用 `docker logs --tail 100 demo0-es` 核对启动失败。上次本地实例退出，另有隔离测试 ES 使用 `63390`。先查当前进程实际连接的实例。
- [ ] **恢复** 修复主服务专用实例的启动或地址。保留数据卷，使用主服务能访问的专用地址。恢复后核对 ES 版本、IK 分词器和内容索引。仅在隔离环境确认索引缺失或为空时，用仓库已有重建入口从 MySQL 校准。
- [ ] **RED → GREEN** 用可见种子帖「Spring Boot 启动慢」/搜索词 `Spring` 和无结果词 `QuantaWebNoMatch20261202` 验证。使用隔离实例复现 ES 断开。连接正常且无匹配时显示「暂无匹配」。连接失败或返回业务错误时显示「搜索暂不可用」和「重试」，隐藏「找到 0 条」，游客也能重试。普通搜索先出结果，AI 摘要的等待和失败单独显示。
- [ ] **验收** 本地请求 `Invoke-RestMethod 'http://127.0.0.1:5174/api/search/content?keyword=Spring&pageSize=2'`，检查 `code=200`、预期帖子 ID 和可见性，再在浏览器复现。回退时恢复上一个生效的 ES 地址或实例；保留索引数据和 Docker 卷。

### 1.2 正式扫码与回到原页

**文件** 新增 `demo0/src/main/java/com/quanta/demo0/user/controller/user/WebLoginController.java`、`user/service/WebLoginService.java` 和 `user/utils/WeChatMiniProgramCodeClient.java`。改 `platform/security/config/SecurityConfiguration.java`、`demo0-web/src/api/index.ts`、`src/stores/auth.ts`、`src/views/LoginView.vue`、`DetailView.vue`、`PublishView.vue`。新增小程序 `demo0-miniprogram/miniprogram/pages/web-login-confirm/index` 页面并在 `app.json` 注册，复用 `services/auth.service.ts`。

| 请求 | 参数与返回 |
| --- | --- |
| `POST /user/web-login/challenges` | 网页创建。返回 `id`、`browserProof`、`expiresAt`、`qrImage`。 |
| `POST /user/web-login/challenges/{id}/confirm` | 已登录小程序用户点击确认。用户 ID 从认证上下文读取，返回 `CONFIRMED`。 |
| `POST /user/web-login/challenges/{id}/exchange` | 网页带 `browserProof` 查询并领取。返回 `PENDING`、`EXPIRED` 或一次 `SUCCEEDED` 和现有 `UserLoginVO`。 |

- [ ] **前置** 确认单会话取舍。用测试 AppID 和可达的测试 HTTPS API 验证微信能生成指向确认页的小程序码。二维码只携带短会话 ID，凭证留在服务端和发起网页。真机验证放在实际实现阶段。 [微信小程序码接口](https://developers.weixin.qq.com/miniprogram/dev/OpenApiDoc/qrcode-link/qr-code/getUnlimitedQRCode.html)
- [ ] **RED** 新增 `demo0/src/test/java/com/quanta/demo0/user/controller/user/WebLoginHttpIntegrationTests.java`。测试游客不可确认、未确认或凭证错误不可领取、旧码过期、两个领取请求只有一个获得 JWT、封禁或删除账号不可签发、有效 JWT 可读取真实用户资料。
- [ ] **实现服务** 复用 Redis 和现有会话签发。服务端生成随机挑战 ID 和独立浏览器凭证，有效期 5 分钟，浏览器凭证以摘要保存。小程序码由服务端用现有微信配置请求，账号确认校验普通用户 JWT。确认与领取用原子状态推进，重复确认同一账号幂等。创建、确认和领取各用现有限流，待确认时网页每 2 秒读取一次并受服务端限流约束。领取前复核账号状态。响应禁止缓存，日志只记状态及脱敏标识。签发失败或成功响应丢失时提示刷新二维码。
- [ ] **接客户端** Web 显示等待、过期、重试和明确失败。小程序复用真实登录，用户点击确认后才授权。Web 成功后只回到受支持的站内路径，保留帖子、发布类型或通知定位参数。游客进入详情看到登录引导。发布构建使用正式扫码入口，开发入口由环境隔离。
- [ ] **验收** 在 `demo0/` 执行 `mvn '-Dtest=WebLoginHttpIntegrationTests,SecurityFilterChainTests' test`。浏览器从真实帖子进入登录，手机确认后回到原帖。验证取消、超时、重复领取和旧二维码恢复。灰度关闭入口即可回退，Redis 挑战自然过期。

### 1.3 精简首页并接真实续页

**文件** Web 的 `HomeView.vue`、`QaView.vue`、`LifeView.vue`、`src/api/index.ts` 和 `src/types/models.ts`。复用小程序 `miniprogram/services/content.service.ts` 与 `pages/home/index.ts` 的游标处理思路。

- [ ] **RED** 首页浏览器断言主导航、六个热门分区和首屏帖子存在，首页内部分类及排序按钮计数为零。用每页三条的种子数据实测旧接口第二页重复，记录首尾帖子 ID。
- [ ] **精简** 首页帖子直接接在热门分区下。去掉整排内部分类和排序、关联状态及静态页码，改成「加载更多」。首页初版继续走推荐。问答和生活默认列表只看各自现有 `contentType`。
- [ ] **续页** 推荐用现有 `GET /content/recommend`。首屏带稳定的 `X-Guest-Id` 与新的 `feedSessionId`，后续传回 `nextCursor` 为 `pageCursor`。同页失败重试用原游标，登录身份或筛选变化重开会话，忽略上一次会话的响应。空页标为 `SEARCHING` 且给出新游标时允许继续，`EXHAUSTED` 时结束。问答和生活现有热度入口传回 `minScore` 为 `lastScore`、传回 `offset`。生活关注流请求带 `contentType=1`，传回 `minScore` 时间戳为 `lastId`、传回 `offset`，使用 `hasMore` 判定结束。
- [ ] **验收** 在隔离环境启用 `QUANTA_RECOMMEND_DISCOVERY_ENABLED`，走 [09 推荐发现](../../../demo0/docs/api-test/cases/09-recommend-discovery.http) 的首屏、续页与重试。首页、问答、生活各翻两页，断言帖子 ID 去重、切分类清页、错误可重试。旧服务只返回首批时隐藏继续加载并记录能力差异。执行 `npm run build`。

用 Codex 的浏览器接口绑定首页 `tab` 后运行同一段断言，记录 RED 与 GREEN。

```ts
const main = tab.playwright.getByRole('main')
const nav = tab.playwright.getByRole('navigation', { name: '主导航' })
const zones = main.getByRole('region', { name: '热门分区' }).getByRole('link')
const duplicate = main.getByRole('button', { name: /^(关注|推荐|问答|生活|精华|综合|最新|最热)$/ })
await main.locator('article.feed-row').first().waitFor({ state: 'visible' })
if (!(await nav.isVisible()) || (await zones.count()) !== 6 || (await duplicate.count()) !== 0) {
  throw new Error('首页应展示主导航、热门分区和帖子，移除重复分类和排序')
}
```

## 第 2 轮 · 话题、数据和筛选

### 2.1 话题读帖与问答、生活过滤

**文件** 新增内容域 `dto/ContentBrowseQueryDTO.java`。改 `ContentController.java`、`ContentQueryService.java`、`ContentQueryServiceImpl.java`、`ContentMapper.java`、`resources/mapper/content/ContentMapper.xml`、`SecurityConfiguration.java`。前端改 `TopicsView.vue`、`constants/topics.ts`、`QaView.vue`、`LifeView.vue`、`src/api/index.ts`。

```http
GET /content/browse?topicId=career_internship&contentType=2&answerStatus=ALL&sort=NEW&current=1&size=12
```

- 请求至少传 `topicId` 或 `contentType`。`topicId` 使用 `TopicCatalog` 的 ID。`contentType=1` 为生活，`2` 为问答。`answerStatus=ALL|UNANSWERED|ACCEPTED`，后两种只用于问答。`sort=NEW|HOT`，用现有 `PageVO<ContentVO>` 返回 `list`、`pageNum`、`hasMore`。默认每页 12 条，上限 20 条。
- [ ] **RED** 新增 `demo0/src/test/java/com/quanta/demo0/content/controller/user/ContentBrowseHttpIntegrationTests.java`。给「求职实习」准备三条过审匹配、待审和已删各一条及另一个话题的帖子。每页两条时，断言两页只返回三条匹配，游客能读、非法话题与非法类型返回参数错误。给问答准备无回答、只有待审回答、只有 Bot 补充、已有可见回答、已有可见采纳回答五条，分别断言状态筛选。
- [ ] **接后端** 内容域读模型先过滤未审核、已删除及其他类型，用 `JSON_CONTAINS(c.tags, JSON_QUOTE(#{topicId}))` 精确筛话题。问答状态用 `tb_question_answer` 可见记录的 `EXISTS` 条件，在分页前判断。「待首答」按无可见校友回答计算。「已采纳」按存在可见采纳回答计算。沿用内容读模型的批量组装。按发布时间、内容 ID 稳定排序，热度先比较现有点赞数。用真实 MySQL `EXPLAIN` 检查代表性查询。
- [ ] **接前端** `/topics?topic=<id>` 选中话题并读真实列表。首页入口按同一 ID 跳转，展示词与实际话题含义对齐。问答、生活分类映射到现有词表，分类变化重置页码。话题页的关注仍走浏览器状态，动态区显示当前所选话题的真实帖子。
- [ ] **验收** `mvn '-Dtest=ContentBrowseHttpIntegrationTests,ContentQueryServiceImplPersonalListTest,SecurityFilterChainTests' test`。浏览器验证话题深链接、空列表、两页结果以及待首答/已采纳。抽样核对存量标签覆盖，缺标时使用现有管理回填。回退到前一版 Web 和后端即可，沿用现有 `tb_content.tags` 和审核打标任务。

### 2.2 搜索全局排序和分页

**文件** `demo0/src/main/java/com/quanta/demo0/search/` 下的 `dto/SearchDTO.java`、`service/impl/ContentSearchServiceImpl.java`、`service/ContentIndexService.java` 及实现、`es/mapper/ContentDocumentMapper.java`、`es/query/ElasticsearchQueryFactory.java`。Web 改 `SearchView.vue` 和 `src/api/index.ts`。

- [ ] **RED** 新增 `demo0/src/test/java/com/quanta/demo0/search/es/query/ElasticsearchQueryFactoryTest.java`。断言旧请求保留 `_score → createTime`，显式 `latest` 的第一排序字段为 `createTime`，`hot` 的第一排序字段为 `liked`。另用两个真实 ES 页验证第二页原本藏着的高赞帖，在热度排序后出现在第一页。
- [ ] **实现** 现有 `GET /search/content` 接可选 `orderBy=relevance|latest|hot`。缺省和旧 `sortType` 保持原排序，RAG 走原相关度召回。新增排序在 ES 执行，时间和点赞并列用 `contentId` 作为稳定末级排序。热度按索引点赞数，点赞事件沿用现有搜索同步链路更新，验收等索引同步后再断言顺序。
- [ ] **接前端** 将 `q`、内容类型、`orderBy` 和页码纳入页面状态。改关键词、类型或排序后从第一页开始，按 `hasMore` 全局翻页。移除对当前页按点赞数或 ID 的二次重排。AI 摘要和普通结果各走自己的加载状态。
- [ ] **验收** 从 `demo0/` 跑 `mvn '-Dtest=ElasticsearchQueryFactoryTest,ContentIndexServiceImplTest,ContentSearchServiceImplImagesTest' test`。对照 [03 读接口](../../../demo0/docs/api-test/cases/03-read.http) 验证普通搜索、排序、翻页和旧请求。发布优先上线兼容后端，再发布使用 `orderBy` 的 Web。

### 2.3 清理展示数据，补详情与个人列表分页

**文件** Web 的 `HomeView.vue`、`QaView.vue`、`LifeView.vue`、`HotView.vue`、`TopicsView.vue`、`SearchView.vue`、`PublishView.vue`、`ProfileView.vue`、`NotificationsView.vue`、`DetailView.vue` 和 `components/layout/AppShell.vue`。历史分页仅在现有接口内修正 `ContentQueryServiceImpl.java`。

- [ ] **RED** 浏览器核对游客首页、话题热度和空结果。用两页评论、两页回复、个人收藏和历史记录验证目前页码与结束状态。历史第一页所有帖子已下架、第二页仍有可见记录时，继续按钮应可用。
- [ ] **收口数据** 热门问答和搜索热词复用 `/search/trending`，校园热帖复用现有热度接口。游客显示登录引导。暂无真实数据的关注人数、今日新增和榜单占位退出正式页面。话题搜索只显示真实名称命中，样例数据由明确的演示模式隔离。
- [ ] **分页** 详情用 `/comment/list`、`/comment/replyList` 的 `pageNum`、`hasMore`，每个回答及楼层分别记当前位置。个人内容、收藏、点赞和历史使用现有 `PageVO`。浏览历史 `hasMore` 按原始历史分页判断，允许跳过当页全部下架记录。发布、审核或删除后刷新受影响列表，切标签或身份时丢弃旧请求。
- [ ] **验收** 执行 `npm run build`，复测游客、认证账号、空结果和接口失败。在 `ContentQueryServiceImplPersonalListTest` 加入「空页仍有下一页」样例，运行 `mvn '-Dtest=ContentQueryServiceImplPersonalListTest' test`。复核旧小程序按条数提前结束的兼容性，Web 恢复续页处使用服务端的 `hasMore`。

## 第 3 轮 · 发布、通知和桌面交互

### 3.1 恢复超时的提交

**文件** 新增 `demo0-web/src/utils/submission.ts`。改 `src/api/index.ts`、`src/types/models.ts`、`PublishView.vue`、`DetailView.vue`。参考小程序 `miniprogram/utils/submission.ts` 与 [08 提交幂等](../../../demo0/docs/api-test/cases/08-submission-idempotency.http)。

- [ ] **RED** 对发帖、回答、一级评论和楼层回复分别模拟服务端已提交、浏览器未收到响应。刷新后查询应找回原内容 ID、回答 ID 或评论 ID，重复点击只产生一份记录。切换账号或回答后旧草稿和凭证不能误用。
- [ ] **实现** 首次提交前保存当前账号、场景、目标上下文、同一 `Idempotency-Key` 和冻结的请求内容。上传仍交给既有接口。进入页面或发生超时后调用现有 `GET /submission/status`，场景用 `scene` 查询参数，凭证放请求头。场景沿用 `content-publish`、`answer-publish`、`comment-send`。`SUCCEEDED` 恢复原结果和审核状态。`UNCONFIRMED` 显示待确认，原内容重试复用同一键。`EXPIRED` 后保留草稿并给出核对入口，按现有 7 天保留期清理过期凭证。
- [ ] **验收** 执行 08 中的成功、重试、冲突及跨账号用例，验证真写入只发生一次，审核待审状态如实显示。浏览器覆盖刷新恢复、上传失败、主动修改草稿和会话切换。执行 `npm run build`。

### 3.2 通知红点与回复定位

**文件** 在 `demo0-web/src/App.vue` 管理连接，新增 `src/utils/notificationTarget.ts` 解析通知位置，改 `src/components/layout/AppTopbar.vue`、`src/views/NotificationsView.vue`、`src/views/DetailView.vue`、`vite.config.ts`。后端补 `demo0/src/main/java/com/quanta/demo0/comment/service/impl/CommentAuditServiceImpl.java` 的跳转数据，复用现有 WebSocket 和小程序的有界定位思路。

- [ ] **RED** 用两个测试账号产生实际回复。接收者在线时红点刷新，无关账号收不到。点击通知进入真实帖子与目标回答或回复，断线后能从已有未读接口补查。切账号或登出后旧连接停用，已撤销的凭证无法重连。
- [ ] **接推送** 复用 `/ws` 和 `/user/queue/notifications`。认证凭证在 STOMP CONNECT 头里发送，域名沿用 HTTP/WebSocket 白名单。在 Web 缺少 STOMP 实现时使用 `@stomp/stompjs` 处理订阅、重连和停用，成本为 Web 增加一个依赖及对应锁文件变更。推送到达后用 `/notification/unreadCounts` 回查，断线保留 HTTP 刷新。切换登录时关闭旧连接并丢弃旧回调。 [StompJS 客户端文档](https://stomp-js.github.io/guide/stompjs/using-stompjs-v5.html)
- [ ] **接定位** 从通知 `payload` 读取 `contentId`、`answerId`、`commentId`。新回复沿用 `CommentAuditServiceImpl` 组装，在 `COMMENT_REPLY` 的 `payload` 补可选 `answerId` 和根楼层 `parentId`。有楼层就用已有回复分页定位，进入详情后展开对应回答或评论，再滚动并高亮目标。旧通知缺上下文时复用小程序的有界分页查找思路，未找到时落在对应帖子或已知回答并说明。
- [ ] **验收** 本地配置 Vite 的 WebSocket 代理，使用真实 HTTP 登录、通知落库与 STOMP 订阅核对接收者身份。跑 `mvn '-Dtest=WebSocketAuthenticationTests,NotificationServiceImplTest,NotificationConsumerReliabilityTest' test`。暂停推送时 HTTP 列表仍可加载，旧通知仍可打开。

### 3.3 桌面键盘和表单反馈

**文件** `demo0-web/src/components/layout/AppTopbar.vue`、`src/components/common/ImageLightbox.vue`、`LoginView.vue`、`PublishView.vue` 和 `src/styles/base.css`。

- [ ] **RED** 用桌面浏览器只操作 Tab、Enter、Esc。验证红点有「消息通知」的可读名称，图片弹窗打开后焦点在弹窗内并可关闭，关闭回到原图按钮，提交错误能定位到对应字段。
- [ ] **实现并验收** 保留清楚的焦点样式。预览加弹窗名称、焦点限制和返回焦点。通知入口保留可读名称及未读数。表单错误贴近对应输入，提交中的状态可读。用同一键盘路线复验并执行 `npm run build`。

## 第 4 轮 · 发布验收

**文件** `demo0/src/test/java/com/quanta/demo0/reliability/ReadPathCacheRuntimeIntegrationTests.java`、`demo0-web/vite.config.ts`、实际部署的静态路由与反代配置、`demo0/docs/api-test/TEST_PLAN.md`、`RESULTS.md`。路由要求同步到已有的 `demo0/docker-deploy-plan.md`，方便确认部署归属。

- [ ] **修测试前置条件** 缓存运行态测试依赖开发登录。隔离副本全量测试的 9 个失败都卡在登录 403；仅为该测试类打开开关后 12 项通过。将 `quanta.security.dev-login-enabled=true` 显式配置在该类测试上下文，再跑 `mvn '-Dtest=ReadPathCacheRuntimeIntegrationTests,AdminPasswordLoginIntegrationTests' test`，同时保留关闭开发登录的用例。
- [x] **本地同源验证** 用社区候选 `a551f35` 验证受信任的本地 TLS、`/api/**`、认证 WSS 握手与 `/post/<id>`、`/topics` 的 SPA 回退。构建指纹、隔离数据及服务替身记录见 [API 结果](../../../demo0/docs/api-test/RESULTS.md)。
- [ ] **锁定部署候选** 记录前端和后端构建、微信小程序版本与配置开关。用实际部署域名复验同源 HTTPS、真实 API、WSS 和深链接刷新。
- [ ] **复测** 在隔离环境执行 `npm run build`、`mvn test`，结合 [API 测试计划](../../../demo0/docs/api-test/TEST_PLAN.md) 跑受影响的 01、02、03、04、08、09 系列。接口验收检查 `Result.code`、实际业务记录、权限和最终可见性。涉及审核、通知或幂等的真实链路检查 Outbox、Inbox 与重复投递的最终记录。
- [ ] **同版验收** 游客逛首页并点原帖 → 微信真机扫码确认 → 浏览和搜索翻页 → 上传并发布 → 管理审核 → 另一账号回答或评论 → 通知到达并定位 → 超时恢复原提交。真实微信、OSS、搜索、审核、通知依赖分别记录；实际依赖未就绪时标为阻塞。
- [ ] **审查和回退** 跨模块、权限、公开契约、SQL 变更按 §6 做独立审查。每轮只检查本次 diff 和受影响调用链。同一问题两次定向处理后仍失败，先保留日志和差异并停止继续重跑。发布顺序为兼容后端、需要的确认页、Web。回退用上一版 Web 及服务，扫码可关闭入口，话题查询沿用现有数据。执行结果集中回写 `RESULTS.md`。
