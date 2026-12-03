# 用户、IP 与场景总额度限流实施计划

> 日期：2026-10-07。状态：实现及定向功能验收完成，正式启用待核对代理与额度。按用户批准的三步计划执行，使用核心、IP、真实栈验收及独立审查子 agent；不做全量回归或性能压测。
> 执行依据：`demo0/AGENTS.md`；本文件同时作为本次需求与实现约束。沿用仓库 `docs/plans` 目录，只分三个步骤，后续实现和验收继续回写本文件。

**目标**：在现有 `@RateLimit + AOP + Redis Lua` 上，为普通用户发帖、回答、评论及回复、上传增加 IP 和场景共享额度，限制多个账号叠加后的业务请求量。

**架构**：现有认证与用户计数保留；AOP 对明确标记的入口读取可信 IP 和场景配置，调用一次多维度 Lua。所有启用维度共同决定是否放行，业务 Service、事务、审核和 Outbox/MQ 不改。

**技术栈**：现有 Java 17、Spring Boot 3.5.11、Spring Security、Spring AOP、StringRedisTemplate、Redis Lua、JUnit 5、Mockito、Testcontainers；不增加生产依赖或修改 pom/CI。

## 1. 范围与当前事实

当前 `RateLimitAspect` 以用户 ID 调用 `RateLimitService.check`，Key 为 `security:rate-limit:<scene>:<userId>`。`rate_limit.lua` 将 INCR、首次 EXPIRE 和判定放在一次脚本执行中，拒绝请求也增加用户计数；不是滚动时间窗口。

| 入口 | scene | 原用户额度／60 秒 | 本轮新增 |
|---|---|---:|---|
| `POST /content/publish` | `content-publish` | 5 | IP、场景共享额度 |
| `POST /answer/publish` | `answer-publish` | 10 | IP、场景共享额度 |
| `POST /comment/send`（评论与回复） | `comment-send` | 10；Bot 6，独立 scene | 普通用户 IP、场景共享额度 |
| `POST /common/upload` | `file-upload` | 10 | IP、场景共享额度 |

管理端登录已有独立 IP／账号限制，保持原直接调用。举报、提交状态查询、Bot 读与政策文档写、点赞收藏关注、搜索、Feed、匿名接口均维持原方案；本轮不扩展覆盖、不更换鉴权框架、不增加设备指纹或账号风控。

Bot 按认证结果中的角色识别，不能使用客户端请求字段判断。现有 `botLimit` 分档优先执行；所有 BOT 身份本轮继续走原单维度路径，不消耗普通用户 IP／场景共享池。Bot 的共享容量保护另行评估，本轮不声称已经覆盖。

这是进入业务前的容量保护，不能识别恶意账号或保证正常用户公平获得额度。AOP 位于 HTTP 认证与请求解析之后，不能保护连接接收、JWT 校验或 multipart 接收成本；不增加 Nginx/WAF 或入口 Filter。

## 2. 确定的行为与配置

### 注解和开关

在 `RateLimit` 末尾新增 `boolean multiDimension() default false`。仅表中四个方法设置 `multiDimension = true`；原 `scene/limit/windowSeconds/botLimit/failClosed` 保持不变。

新增 `RateLimitProperties`，绑定 `quanta.security.rate-limit`，包含 `enabled`、`trusted-proxies` 和 `scenes`。每个 scene 包含 `ip-limit`、`scene-limit`，共用注解的 `windowSeconds`，首轮均为 60 秒。额度 `-1` 表示该维度关闭；`0` 或小于 `-1` 属于配置错误，启动校验失败；正数启用。四个已标记场景必须有显式配置，不静默退化成缺失共享保护。

新功能默认关闭，验证时显式开启；关闭时直接执行原 `check` 和旧 Lua，兼容旧计数语义。只开一个新增维度时仍与用户额度共同检查；两个新增维度都为 `-1` 时走原路径。开关不是自动热更新，修改环境变量后需要重启加载。

```yaml
quanta:
  security:
    rate-limit:
      enabled: ${RATE_LIMIT_MULTI_ENABLED:false}
      # 仅填写实际单层代理的连接来源地址；默认不信任任何转发头。
      trusted-proxies: ${RATE_LIMIT_TRUSTED_PROXIES:}
      scenes:
        content-publish:
          ip-limit: ${RATE_LIMIT_CONTENT_IP_LIMIT:50}
          scene-limit: ${RATE_LIMIT_CONTENT_SCENE_LIMIT:100}
        answer-publish:
          ip-limit: ${RATE_LIMIT_ANSWER_IP_LIMIT:100}
          scene-limit: ${RATE_LIMIT_ANSWER_SCENE_LIMIT:200}
        comment-send:
          ip-limit: ${RATE_LIMIT_COMMENT_IP_LIMIT:100}
          scene-limit: ${RATE_LIMIT_COMMENT_SCENE_LIMIT:300}
        file-upload:
          ip-limit: ${RATE_LIMIT_UPLOAD_IP_LIMIT:50}
          scene-limit: ${RATE_LIMIT_UPLOAD_SCENE_LIMIT:100}
```

上述数字仅为联调候选，未经过容量验证，不作为生产安全容量承诺。IP 额度显著宽于单用户额度；校园出口多人共享，正式启用前核对真实流量与误拒绝。场景总量为允许进入该业务的上限，不是外部调用次数、成功写库次数或并发数；固定窗口仍允许边界附近的集中突发，本轮不引入令牌桶。

### IP 来源

新增 `platform/security/utils/ClientIpResolver`，供本次 AOP 使用，不借机修改审计或管理员登录取 IP 的逻辑。接口：`String resolve(HttpServletRequest request)`。

- 默认使用 `request.getRemoteAddr()`；不信任任意 `X-Forwarded-For`／`Forwarded`／`X-Real-IP`。
- 仅当连接对端属于 `trusted-proxies` 的明确地址列表时，接受代理覆盖写入的单个 `X-Real-IP`。必须是合法数字 IPv4／IPv6，规范化后作计数主体；空值、逗号列表、非法值回退到连接来源，不进行 DNS 查询。
- 首轮只支持单层可信代理，代理必须覆盖而非透传客户端提供的 `X-Real-IP`；多层代理链与 CIDR 暂不实现。启用前核对容器/NAT 后服务实际看到的对端，以及容器或 Spring 是否提前改写了 `remoteAddr`。无法证明来源时不启用 IP 维度，仍可单独开启场景总额度。
- IP 维度开启但请求上下文／连接来源缺失时，按写入口故障拒绝并记录原因，不能临时使用用户 ID 冒充 IP。

### Key、扣减与拒绝

```text
用户：security:rate-limit:<scene>:<userId>            # 保留旧键
IP：  security:rate-limit:v1:<scene>:ip:<normalizedIp>
场景：security:rate-limit:v1:<scene>:total
```

多维度脚本为新增 `lua/rate_limit_multi.lua`，旧脚本保留。调用一次提交用户 Key 和实际启用的 IP／场景 Key，维度顺序固定为 USER、IP、SCENE。Java 校验参数后再调用；TTL 只在首次创建计数时设置，拒绝不延长窗口。

```text
1. 用户 INCR，首次 EXPIRE（兼容现有尝试计数）。
2. 读取已启用 IP／场景计数和 TTL，检查用户是否 > limit、共享计数是否 >= limit。
3. 任一维度超限：返回拒绝，不增加 IP／场景计数。
4. 全部通过：增加 IP／场景计数，首次 EXPIRE，返回允许。
```

用户计数统计到达限流切面的尝试；IP／场景统计允许进入业务的请求。因此用户超限或 IP 超限不会继续耗费场景额度，但共享维度拒绝仍增加用户计数。业务校验失败、事务回滚和幂等重放也不退还已放行额度，防止重试无限免费进入业务。本轮不另做拒绝尝试的 IP 黑名单或计数器。

多项同时超限时，内部拒绝原因取 USER → IP → SCENE 的首项；`Retry-After` 取所有已超限维度剩余 TTL 的最大值，至少 1 秒。放行时 `remaining` 返回所有启用维度中的最小剩余额度。新增内部 `RateLimitDimension`（NONE、USER、IP、SCENE、INFRASTRUCTURE）用于结果及日志，不增加响应字段。

保持 `RateLimitDecision` 原三参数构造兼容，再增加带拒绝维度的构造；原直接调用不改。`RateLimitExceededException` 与 `GlobalExceptionHandler` 继续返回 HTTP/body 429 和现有 `Retry-After`。日志只记 scene、拒绝维度及重试秒数，不打印 Token 或完整请求体。

Redis 异常沿用 `failClosed`：本轮四个写入口均拒绝，不能只做用户检查后放行；未纳入本轮的 `failClosed=false` Bot 读路径维持旧行为。Lua 参数／返回格式异常也按同一故障策略处理。

本轮按当前 Redis 单机部署执行，多 Key Lua 不直接承诺适用于 Redis Cluster；以后迁 Cluster 必须重新处理同槽 Key 与旧用户键兼容，不能在本轮悄悄迁移用户 Key。

## 3. 三步实施

路径均相对 `demo0/`。生产新增类沿用 `@RequiredArgsConstructor + private final`、模块职责／边界文件头和必要 Javadoc，不做无关格式化。

### 步骤一：多维度核心与可信 IP

**修改**：

- `src/main/java/com/quanta/demo0/platform/security/service/RateLimitService.java`
- `src/main/java/com/quanta/demo0/platform/security/service/impl/RateLimitServiceImpl.java`
- `src/main/java/com/quanta/demo0/platform/security/model/RateLimitDecision.java`

**新增**：

- `src/main/java/com/quanta/demo0/platform/security/properties/RateLimitProperties.java`
- `src/main/java/com/quanta/demo0/platform/security/utils/ClientIpResolver.java`
- `src/main/java/com/quanta/demo0/platform/security/enums/RateLimitDimension.java`
- `src/main/resources/lua/rate_limit_multi.lua`
- `src/test/java/com/quanta/demo0/platform/security/RateLimitRedisIntegrationTests.java`
- `src/test/java/com/quanta/demo0/platform/security/ClientIpResolverTests.java`
- `src/test/java/com/quanta/demo0/platform/security/RateLimitServiceFailureTests.java`

保留旧 `check`，新增接口如下；禁用维度传 `-1`，IP 禁用时允许 `clientIp` 为 null。

```java
RateLimitDecision checkMultiDimension(
        String scene, String subject, String clientIp,
        int userLimit, int ipLimit, int sceneLimit,
        int windowSeconds, boolean failClosed);
```

- [x] 先写并执行本步边界用例确认 RED，再实现配置校验、IP 解析、脚本和结果解析；旧脚本与旧直接调用保留。
- [x] 定向验证：相同 IP 的不同账号共享 IP 额度，不同 IP／账号共享场景额度，不同 scene 隔离；用户拒绝不占共享额度、IP 拒绝不占场景额度；超限返回原因／TTL、窗口过期恢复。
- [x] 真实 Redis 用 Testcontainers 临时 `redis:7.2-alpine`，两组各 20 次并发分别验证 IP 上限 5、场景上限 5，用户额度设高且 Key 独立；断言恰好 5 次放行及共享计数为 5。只证明脚本原子性，不作为性能压测。
- [x] IP 参数化用例覆盖伪造转发头、可信代理单值、非法头回退与 IPv4／IPv6 规范化；配置校验直接调用生产 `validate()` 验证非法额度/代理及缺失场景，真实栈启动验证有效配置绑定。未另启动非法配置的完整应用。TTL 用测试短窗口和有界等待。

关键扣减用例按以下断言落地，测试类 `service` 字段使用生产 `RateLimitServiceImpl`，`redisTemplate` 连接上述临时 Redis；沿用既有 Redis 集成测试的连接工厂初始化方式，每个用例使用独立 scene。

```java
@Test
void userRejectionDoesNotConsumeSharedQuota() {
    String scene = "test-" + java.util.UUID.randomUUID();
    assertThat(service.checkMultiDimension(scene, "1", "192.0.2.1",
            1, 100, 100, 60, true).isAllowed()).isTrue();
    RateLimitDecision rejected = service.checkMultiDimension(scene, "1", "192.0.2.1",
            1, 100, 100, 60, true);
    assertThat(rejected.isAllowed()).isFalse();
    assertThat(rejected.getRejectedDimension()).isEqualTo(RateLimitDimension.USER);
    assertThat(service.checkMultiDimension(scene, "2", "192.0.2.1",
            1, 100, 100, 60, true).isAllowed()).isTrue();
    assertThat(redisTemplate.opsForValue().get("security:rate-limit:" + scene + ":1")).isEqualTo("2");
    assertThat(redisTemplate.opsForValue().get("security:rate-limit:v1:" + scene + ":total")).isEqualTo("2");
    assertThat(redisTemplate.opsForValue().get("security:rate-limit:v1:" + scene + ":ip:192.0.2.1")).isEqualTo("2");
}
```

### 步骤二：四个入口接入并保留兼容

**修改**：

- `src/main/java/com/quanta/demo0/platform/security/annotation/RateLimit.java`
- `src/main/java/com/quanta/demo0/platform/security/aop/RateLimitAspect.java`
- `src/main/java/com/quanta/demo0/content/controller/user/ContentController.java`
- `src/main/java/com/quanta/demo0/answer/controller/user/AnswerController.java`
- `src/main/java/com/quanta/demo0/comment/controller/user/CommentController.java`
- `src/main/java/com/quanta/demo0/platform/web/controller/CommonController.java`
- `src/main/resources/application.yml`、`.env.example`
- `src/test/java/com/quanta/demo0/platform/security/aop/RateLimitAspectBotLimitTest.java`

**新增**：`src/test/java/com/quanta/demo0/platform/security/aop/RateLimitAspectMultiDimensionTests.java`。

- [x] 先补 AOP 用例确认 RED，然后只标记四个目标方法并接入新检查；新增注解属性使现有匿名注解测试实现需补一个返回值，同步调整不删除或放宽原断言。
- [x] AOP 分支固定为：获取原认证身份 → 原 botLimit 分档 → BOT／未标记／开关关闭／新增维度全关闭走旧 check → 其他调用多维度检查 → 拒绝抛原异常 → 放行 proceed。不改方法级授权顺序，不在 MQ 或内部 Service 增加切面。
- [x] 参数化覆盖开关关闭、开启、单维度关闭、未标记入口、BOT 保留旧路径、429 拒绝时 proceed 不执行。模拟 Redis 调用异常验证新增多维度接口的 fail-closed/fail-open；旧 Bot 读路径依据未修改的 `check` 源码保持原故障策略，没有新增其 Redis 故障 HTTP 验收，不停止本机 Redis。

### 步骤三：有限验收、审查与回写

**文档**：更新 `docs/api-test/cases/02-upload-publish.http`、`docs/api-test/cases/04-write.http` 的受影响案例，结果仅写 `docs/api-test/RESULTS.md`（S-RATE-MULTI）；同步本文件与 `docs/后续demo0优化总方案.md` 第 8 项。

**新增验收文件**：`src/test/java/com/quanta/demo0/reliability/RateLimitRuntimeIntegrationTests.java`。复用现有 `db/submission-runtime-schema.sql`；HTTP 使用随机端口，MySQL、Redis、RabbitMQ 使用临时 Testcontainers，外部云审核和 OSS 使用受控替身。

- [x] 先确认 Java/Maven/Docker，执行下列定向命令；不跑 JMeter、不做全量 Maven/API 回归，只有失败或新改动才复跑相关用例。

```powershell
# 在 demo0/ 执行；详细结果见 S-RATE-MULTI。
java -version
mvn -version
docker info
mvn "-Dtest=RateLimitRedisIntegrationTests,RateLimitServiceFailureTests,ClientIpResolverTests,RateLimitAspectBotLimitTest,RateLimitAspectMultiDimensionTests,RateLimitRuntimeIntegrationTests" test
```

- [x] HTTP 使用测试身份、隔离数据和明确的联调配置；四个入口各一次额度内正常操作。评论场景用三个有权限账号、同一真实来源 IP，联调额度 IP=2、场景=10，各尝试一次，第三次拒绝；再用独立窗口 IP=-1、场景=2 重复该组，验证第三个账号仍被共享总量拒绝。已有用户额度拒绝由定向测试覆盖，不在 HTTP 重复大量刷请求。
- [x] 核对 HTTP/body 429 和有效 Retry-After，拒绝评论不增加业务行或 Outbox；成功评论检查 Outbox SENT、Inbox SUCCESS、最终审核通过／公开可见性和同一事件经真实 RabbitMQ 再投一次的幂等。上传仅验证额度内 HTTP 操作和受控 OSS 调用，未验证真实云对象或上传超限后的对象数量。
- [x] 检查未登录／无权请求仍遵循 401／403，原 Bot 分档的现有定向断言保持通过；管理员登录限流未改接口／脚本，检查调用兼容，不新增其 HTTP 刷登录测试；不运行真实 LLM 大套件。
- [x] 按仓库安全改动要求做一次独立审查；新增关键安全断言在临时副本中改错一项验证会变红，随后恢复，不引入自动变异框架。2026-10-08 独立只读审查完成，无 Critical／Important／Minor 发现，核对 IP 信任、Lua 扣减、关闭开关和 BOT 分支。
- [x] 回写真实命令、退出码、已验证和未验证边界。Git 操作在仓库根目录，保留用户现有修改，不自动提交、push、重启共享服务或启用正式环境开关。

## 4. 回滚与完成标准

回滚首选设置 `RATE_LIMIT_MULTI_ENABLED=false` 并重启对应实例，恢复原 check／Lua；旧用户 Key、Token、会话不迁移。IP／场景 Key 按原 TTL 自然过期，不扫描删除 Redis。代码回滚只恢复本次文件的改动，不能覆盖现有业务与其他任务修改；多实例开关混用期间不能声称已具备完整共享保护。

实现完成需：四个入口正确接入，多账号 IP／场景共享及有限并发边界通过；关闭开关与旧 Bot／用户额度兼容；429 和拒绝无业务副作用有证据。正式启用另需核对可信代理与正常流量／候选额度，不将原子性测试当作容量证据。

**执行记录（2026-10-07 验收，2026-10-08 收尾）**：45 项定向检查退出码 0；修复异步测试的调度与队列隔离后，仅重跑 3 项真实栈验收，退出码 0。关键计数断言的临时错误副本按预期失败，删除临时副本后原用例恢复通过。完整命令、环境、日志路径／哈希与未覆盖边界已回写 RESULTS 的 S-RATE-MULTI。

独立审查原 agent 因额度限制未返回结论，2026-10-08 补齐只读审查，无阻塞问题；审查没有修改文件或重跑 Maven。默认开关仍关闭；本任务未重启共享服务、启用正式环境或提交／推送代码。pom/CI/.gitignore 无本轮改动，保留工作区其他任务的修改。
