# 热帖详情缓存击穿实施计划

**目标** 在热点帖子详情的缓存真正到期前完成异步刷新。Redis 已经没有值时，合并同一帖子的跨实例回源。

**现状** Caffeine 合并单实例内的同键加载。Redis 到期或遇到失效墓碑时，不同实例各自回查 MySQL。现有 Lua 条件回填可以阻止旧值覆盖墓碑，但各实例仍可能先发起查询。[缓存实现](../../src/main/java/com/quanta/demo0/content/service/impl/ContentDetailCacheServiceImpl.java) · [讨论结论](../后续优化待办.md#缓存击穿待处理)

**范围和规则** 先做帖子详情公共快照。逻辑过期只用于 `FOUND` 快照。负缓存继续用短 TTL，删帖和下架继续在事务提交后主动失效。异步任务调用现有 `ContentDetailDataLoader`，点赞、收藏和浏览记录继续由请求线程处理。延长旧值的展示时间只适用于自然过期的缓冲期，主动失效沿用现有跨实例 L1 可见性边界。

## 第 1 步 · 为详情快照增加逻辑过期

- **前置依赖** 当前详情缓存和 Redis 失效逻辑。
- **文件** `demo0/src/main/java/com/quanta/demo0/content/service/impl/ContentDetailCacheServiceImpl.java`、`demo0/src/main/java/com/quanta/demo0/content/vo/ContentDetailCacheEntry.java`、`demo0/src/main/java/com/quanta/demo0/platform/redis/properties/ReadPathCacheProperties.java`、`demo0/src/main/resources/application.yml`。在 `demo0/src/test/java/com/quanta/demo0/content/service/impl/ContentDetailCacheServiceImplTest.java` 增加定向用例。
- [x] **实施** 为 `FOUND` 快照记录逻辑过期与物理过期时间。沿用现有带抖动的 Redis TTL，从本次实际物理过期时间往前扣除刷新提前量。旧格式快照继续正常读取，下一次有效回填时写入时间字段。L1 命中也能发现逻辑过期，到点后读取 Redis 确认当前快照或墓碑。L1 的保存期限受现有 L1 上限与快照物理过期时间约束。
- [x] **验收** 用可控时钟先复现「Redis 仍有值、逻辑过期已到、L1 保持命中」的场景，再验证该请求仍能拿到旧快照，并进入刷新判断。覆盖未过期命中、旧 JSON 读取和负缓存短 TTL。配置校验保证提前量小于最短物理 TTL，`0` 关闭逻辑刷新。

## 第 2 步 · 合并后台刷新和真正过期时的回源

- **前置依赖** 第 1 步可区分有效快照、逻辑过期快照、物理过期和墓碑。
- **文件** `demo0/src/main/java/com/quanta/demo0/content/service/impl/ContentDetailCacheServiceImpl.java`、`demo0/src/main/java/com/quanta/demo0/platform/redis/constant/RedisConstants.java`。新增详情专用提交脚本 `demo0/src/main/resources/lua/content-detail-cache-commit.lua`。在 `demo0/src/test/java/com/quanta/demo0/content/service/impl/ContentDetailCacheRedisIntegrationTests.java` 增加两个实例共享 Redis 的用例。
- [x] **实施** 逻辑过期后的请求返回旧快照，拿到同键 Redis 租约的实例用有界线程池后台回源。真正过期或遇到墓碑时用同一把租约同步回源，其他实例短等后重读。获锁后先重读 Redis，防止刚回填完又查一次。提交时原子核对租约所有者和回源前的 Redis 值。任务失败或被拒绝时释放自己的租约，旧值保持原物理过期时间。Redis 不可用或短等耗尽时沿用本实例合并回源，降级结果跳过 Redis 回填并记录原因。
- [x] **验收** 两个缓存实例同时访问同一键。逻辑过期时，调用方在阻塞测试加载器的情况下仍能收到旧快照，加载器只执行一次。物理过期时，等待方重读到同一份新值。刷新过程中写入删除或下架墓碑，旧任务即使晚到也写不回旧快照。租约失效后的旧持有者不能提交或释放新租约。

## 第 3 步 · 跑定向回归并确认缓冲时长

- **前置依赖** 第 1、2 步完成，Docker 和隔离验收环境可用。
- **文件** 回归 `demo0/src/test/java/com/quanta/demo0/content/service/impl/ContentDetailCacheWritePathTest.java`，用 `demo0/src/test/java/com/quanta/demo0/reliability/ReadPathCacheRuntimeIntegrationTests.java` 中的详情读链作为真实接口验收参考。实际结果记入 `demo0/docs/api-test/RESULTS.md`。
- [x] 在 `demo0` 下执行 `mvn '-Dtest=ContentDetailCacheServiceImplTest,ContentDetailCacheRedisIntegrationTests,ContentDetailCacheWritePathTest' test`，确认读缓存、事务后失效与多实例并发路径。用 [详情请求](../api-test/cases/03-read.http) 在隔离环境回归真实接口，对本轮创建的帖子走一次删帖再读详情，确认 MySQL 状态、Redis 墓碑和 L1 到期后的可见性结果一致。
- [x] 同一热帖在两个实例上分别测逻辑过期和物理过期瞬间，记录回源次数、请求延迟和错误数。用实测重建耗时确定刷新提前量和短等时间。区分真实 Redis 加受控加载器的并发结果与真实 MySQL 接口结果。回退时可先将提前量设为 `0` 关闭异步刷新，再按需回退详情缓存改动。

**2026-11-15 执行结果。** 定向 59 项、配置 4 项、运行态详情 6 项均通过。初始配置为提前 30 秒刷新、跨实例竞争轮询预算 200 ms。并发时延、MySQL 重建耗时和配置依据已记入[验收结果](../api-test/RESULTS.md#热帖详情缓存击穿2026-11-15)。
