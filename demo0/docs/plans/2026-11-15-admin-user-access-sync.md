# 管理端封禁与解封同步实施计划

**目标** MySQL 账号状态和成功审计同事务提交，提交后才同步 Redis。同步可重试，管理端能区分「同步中」和「已生效」。

**现状** 最早可追溯的仓库提交 `e13b98e` 已包含事务内 Redis 写入。后来 `bd58e8a` 为用户读缓存补上了提交后失效，Redis 登录态和封禁标记仍在事务内直接修改。现有封禁回滚测试验证本地认证快照、作者缓存和认证状态键，覆盖范围需要补到登录态、封禁标记和排行键。[封禁实现](../../src/main/java/com/quanta/demo0/user/service/impl/AdminUserServiceImpl.java) · [已有测试](../../src/test/java/com/quanta/demo0/user/service/impl/UserReadCacheWritePathTest.java)

**已确认范围** 允许 MySQL 提交到 Redis 同步之间有短暂窗口，同步期间后台重试。同步完成后的新 HTTP 认证和新 WebSocket 连接使用既有 Redis 会话及封禁检查。已建立的连接继续沿用现有行为。复用项目的 Outbox、Inbox 与 RabbitMQ，不新增第二套重试存储。[待办](../后续优化待办.md) · [可靠事件约定](../outbox-plan.md)

## 第 1 步 · 将账号状态、审计和同步任务放进一个事务

- **前置依赖** 现有封禁和解封接口、事务内成功审计及 Outbox 写入能力。
- **改动文件** `demo0/src/main/java/com/quanta/demo0/user/service/impl/AdminUserServiceImpl.java`、`demo0/src/main/java/com/quanta/demo0/user/service/AdminUserService.java`、`demo0/src/main/java/com/quanta/demo0/user/mapper/UserMapper.java`、`demo0/src/main/resources/mapper/user/UserMapper.xml`。新增 user 域 `mq/producer/UserAccessSyncProducer.java`、`mq/message/UserAccessSyncMessage.java`，并在 `demo0/src/main/java/com/quanta/demo0/platform/mq/enums/OutboxEventType.java` 注册事件类型。
- [x] **实施** 在目标用户行锁下读取旧状态并执行封禁或解封。将账号状态、成功审计以及同步事件一起提交，事件记录用户 ID、状态转换和稳定事件 ID。保留独立的失败审计。去掉封禁事务内删除登录态、写封禁标记和移除粉丝排行的操作，以及解封事务内删除标记的操作。已有提交后失效继续负责认证快照、作者缓存和热榜缓存。
- [x] **验收** 先扩展 `demo0/src/test/java/com/quanta/demo0/user/service/impl/UserReadCacheWritePathTest.java`，复现「SQL 更新成功、随后审计失败或事务回滚，Redis 却已变化」。通过后验证封禁、解封提交各有状态、成功审计和可重试事件，回滚后无成功审计或同步事件，登录态、封禁标记和排行均保留操作前状态。排行失效回归 `AdminUserServiceImplTrendingCacheTest`。

## 第 2 步 · 提交后同步 Redis，支持失败重试与交错操作

- **前置依赖** 第 1 步能生成随业务事务提交的事件，数据库状态是唯一依据。
- **改动文件** 新增 user 域 `mq/config/UserAccessSyncMQConfig.java`、`mq/consumer/UserAccessSyncConsumer.java`、`service/impl/UserAccessSyncService.java` 和 `demo0/src/main/resources/lua/user-access-sync.lua`。在 `RedisConstants.java` 登记已应用顺序号键，补齐 `OutboxRouteRegistry.java`、`OutboxEventMapper.java`、`OutboxEventMapper.xml` 的路由与按用户查最新事件。更新 `UserController.java`、`SessionService.java` 和 `SessionServiceImpl.java`，普通退出只撤销本次请求的令牌，保留封禁标记与并发新会话。独立预热的认证缓存实例复现了旧封禁快照，已定向调整 `TokenAuthenticationServiceImpl.java` 的重读分支。
- [x] **实施** 复用现有 Inbox 去重、租约、重试和死信流程。消费时按用户串行校验 MySQL 最新状态和该用户最新的同步事件。封禁原子写标记和撤销 Redis 登录态，再按现有规则移除粉丝排行。解封清标记。若此前封禁仍未撤销旧登录态，解封同步需一并撤销，等同步完成后重新登录。用最近一次应用的事件顺序号与 Redis 写入原子提交，重复通知、重试或迟到的旧事件都不会再次撤销新登录态或覆盖较新的封禁结果。记录实际同步结果后才确认消费成功。
- [x] **验收** 在 MySQL、Redis、RabbitMQ 隔离环境补 `demo0/src/test/java/com/quanta/demo0/reliability/UserAccessSyncRuntimeIntegrationTests.java`，覆盖 Redis 短时不可写后恢复、同事件重复送达、封禁后立即解封且封禁消息迟到、紧接着重新登录。用真实 JWT 验证同步完成后受保护 HTTP 和新 WebSocket 的 STOMP CONNECT 拒绝旧会话。预热另一实例的封禁快照，验证解封后新登录可用。若仍读到旧封禁快照，只在 Redis 已无封禁标记且快照仍判封禁时重新查一次 MySQL。Redis 恢复后重试不新增成功审计，已连接的 WebSocket 行为维持现状。

## 第 3 步 · 管理端显示同步结果并联调

- **前置依赖** 第 2 步能查询某用户最新事件的投递与消费结果。
- **改动文件** `demo0/src/main/java/com/quanta/demo0/user/controller/admin/AdminUserController.java`、`demo0/src/main/java/com/quanta/demo0/user/service/AdminUserService.java`、`demo0/src/main/java/com/quanta/demo0/user/service/impl/AdminUserServiceImpl.java`，新增 user 域 `vo/UserAccessSyncVO.java`。`InboxEventService.java`、`InboxEventServiceImpl.java`、`OutboxEventService.java`、`OutboxEventServiceImpl.java` 补充状态查询和消费所需方法，`InboxEventMapper.xml`、`OutboxEventMapper.xml` 保留当前结果。管理端更新 `src/api/user.js`、`src/api/request.js`、`src/views/user/UserList.vue`，新增 `src/utils/user-access-sync.js`。
- [x] **实施** 保留两个 POST 的原路径、权限和成功状态码，返回同步状态所需信息。提供同权限的 `GET /admin/user/{userId}/access-sync` 供管理端读取最新结果。仍在投递、消费或重试时显示「同步中」，消费者确认 Redis 已完成才显示「已生效」。投递或消费进入死信时显示「同步失败」，现有事件管理入口可定位与重放。结果以该用户最新操作为准，旧轮询回包不会覆盖新操作。离开页面停止轮询，重新打开详情时读最新状态。
- [x] **验收** 增补 `AdminMethodSecurityTests` 和 `demo0-admin/tests/user-access-sync.test.mjs`，覆盖无权限、同步中到完成、重试失败提示、旧回包和离开页面。后端在 `demo0` 执行 `mvn '-Dtest=UserReadCacheWritePathTest,AdminUserServiceImplTrendingCacheTest,UserAccessSyncRuntimeIntegrationTests,AdminMethodSecurityTests' test`。管理端在 `demo0-admin` 执行 `node --test tests/user-access-sync.test.mjs tests/user-list-detail-race.test.mjs`。按 [管理端接口验收](../api-test/cases/05-admin.http) 使用第二测试账号联调，在后台核对账号状态、成功审计、Redis 和 Inbox，再将实测结果写入 `demo0/docs/api-test/RESULTS.md`。

**回退边界** 先停止新的封禁和解封操作，确认已提交的同步事件完成，或按 MySQL 最新状态人工核对未完成事件，再下线新事件消费者及管理端改动。部署与回退时保留正在处理的事件记录。

**2026-11-16 复核结果。** 后端定向 36 项、补充认证及读缓存回归 22 项、共享 MQ 回归 18 项、分层检查 5 项、管理端 18 项及构建通过。隔离环境验证了事务回滚、Redis 暂停后重试、乱序及重复消息、错误目标拒收、死信重放、HTTP 认证和 STOMP 连接边界。[验收记录](../api-test/RESULTS.md#管理端封禁与解封同步2026-11-15)
