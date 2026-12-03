# 推荐流分页重构与分支对比实施计划

**目标** 普通续页只处理当前需要的一段候选。通过同负载对比判断，省下的回查和排序是否值得把部分工作提前到首屏与补候选时。

**现状** 推荐发现会话已保存已发 ID、每页结果和下一页游标。新页仍会回查剩余候选，过滤可见性和近期曝光后重排。会话锁和带所有者校验的 Redis 提交已存在。[会话构页](../../src/main/java/com/quanta/demo0/feed/service/impl/RecommendSessionServiceImpl.java) · [会话存储](../../src/main/java/com/quanta/demo0/feed/service/impl/RecommendSessionStore.java) · [讨论结论](../后续优化待办.md#推荐流分页重构待评估2026-11-14)

**范围和规则** 在 `codex/recommend-pagination-ab` 做实验，基线用已提交的 `main` `0b0c401`。沿用推荐发现协议、会话范围、既有重排和探索规则。游标继续对客户端保持不透明，服务端按队列位置消费。首页刷新失败处理和 `SEARCHING` 自动续查是各自的待修项，A/B 使用同一个后端请求协议。

## 第 1 步 · 首屏排好队列，普通续页按位置消费

- **前置依赖** 实验分支和基线工作区已就绪。候选查询、排序、曝光检查和会话存储复用现有代码。
- **文件** `demo0/src/main/java/com/quanta/demo0/feed/service/impl/RecommendSessionServiceImpl.java`、`demo0/src/main/java/com/quanta/demo0/feed/vo/RecommendSessionSnapshot.java`、`demo0/src/test/java/com/quanta/demo0/feed/service/impl/RecommendSessionServiceImplTest.java`。
- [x] **实施** 首屏沿用热度池和最新池，先去重、过滤，再重排一批候选。组批时按页分配探索位，保存最终有序 ID，延续会话绑定的分类、开始时间和曝光规则。普通续页从队头分段批查 MySQL，对可见候选继续做近期曝光过滤，主动再看沿用现有例外。已发出或判定无效的 ID 推进位置，查到但未发出的可用 ID 留在队列里。沿用已提交页的重放逻辑，重放时复核可见性并返回原下一页游标。已有格式的会话先保留已提交页，未排序队列在首次生成新页时整理一次。
- [x] **验收** 先用单测复现「第二页又回查并重排整批」再改实现。队列 `A、B、C、D、E、F` 每页两条，首屏发出 `A、B`，随后 `C` 下架。第二页应返回 `D、E`，下一页从 `F` 开始。同游标重试保持下一页游标，普通续页不再调用整批重排。

## 第 2 步 · 按需补候选并验证会话并发

- **前置依赖** 第 1 步已能沿同一队列继续读取和重放。
- **文件** `demo0/src/main/java/com/quanta/demo0/feed/service/impl/RecommendSessionServiceImpl.java`、`demo0/src/test/java/com/quanta/demo0/feed/service/impl/RecommendSessionServiceImplTest.java`、`demo0/src/test/java/com/quanta/demo0/feed/controller/user/RecommendDiscoveryHttpIntegrationTests.java`。复用 `demo0/src/main/java/com/quanta/demo0/feed/service/impl/RecommendSessionStore.java` 的锁和提交接口。
- [x] **实施** 下一次触底时如果队列可发的候选不足一页，才扩热度和最新的召回窗口，仍不足就按原来的 `create_time + content_id` 从 MySQL 接着扫。和本轮已排及已发 ID 去重，用本次最新画像排序后追加队尾。更新候选队列、源游标和页结果放在一次现有 Redis 提交里。本次空页且仍有候选可查时返回 `SEARCHING`，候选来源和队列确实读完才返回 `EXHAUSTED`。
- [x] **验收** 测试「上一页发完并未补，下一页不满才补」「补进来的高分帖子追加到队尾」「同游标并发只推进一次且重试可重放」。用现有 MySQL/Redis 隔离测试回归删帖、曝光过滤、探索位及真正耗尽。进入压测前从 `demo0` 执行 `mvn '-Dtest=RecommendSessionServiceImplTest,RecommendDiscoverySelectorTest,RecommendDiscoveryRedisIntegrationTests,RecommendDiscoveryHttpIntegrationTests' test`，并按 [推荐发现用例](../api-test/cases/09-recommend-discovery.http) 对真实接口跑首屏、续页、重试这条短链。

## 第 3 步 · 同一脚本压测两个分支

- **前置依赖** 第 1、2 步通过。两版都在隔离环境打开 `QUANTA_RECOMMEND_DISCOVERY_ENABLED`，各自用空会话状态开始。候选、分类、画像、数据库种子和预热一致。
- **文件** 新建 `demo0/perf/compare-recommend-pagination.py` 作为两版共用的 HTTP 压测脚本。实际环境、样本数和结果记入 `demo0/docs/api-test/RESULTS.md`。
- [x] **实施** 复用 `09-recommend-discovery.http` 的请求参数。用有固定兴趣画像的测试账号走登录后的推荐路径，每条会话链使用独立的会话 ID，按返回的 `nextCursor` 连续翻页，检查响应码、协议状态和重复 ID。两边用相同的页大小、会话数、并发和翻页深度，轮换运行顺序。先用小样本核对会话的召回窗口和 MySQL 续扫游标，确认哪些页实际补了候选。按场景读取隔离 MySQL 的 `performance_schema` 摘要差值，记录业务 `SELECT` 次数，并统计批量帖子快照查询返回的行数作为候选回查量。
- [x] **验收** 分别给出首屏、普通续页和实际发生补候选的续页的样本数、错误率、P95、查询次数和候选回查量。进入续页前的会话准备不计入该页延迟。如果两版在不同页发生补候选，同时保留按相同翻页深度的比较。对比结果和已知差异记录后，再讨论首屏代价与合入决定。实验回退时停掉候选服务即可。

**2026-11-15 执行结果。** 候选分支定向 20 项通过，两版共 320 次正式 HTTP 请求无错误。同深度普通续页的批量回查量从 2060 行降至 320 行，P95 从 93.13 ms 降至 79.54 ms，首屏 P95 从 97.24 ms 升至 122.12 ms。完整结果记入实验工作区的 `demo0/docs/api-test/RESULTS.md`。
