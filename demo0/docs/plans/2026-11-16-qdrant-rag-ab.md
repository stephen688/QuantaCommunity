# 主服务 RAG 迁移 Qdrant 与三组对比计划

**状态** 三组实验已完成，用户选定 A。三组实验命令适用于 `codex/qdrant-rag-ab`。A 的迁移和上线步骤见本文末尾。

**业务范围** 主服务的 RAG 向量索引迁到独立 Qdrant 集合。两种候选方案共用该集合、同一份分块和稠密向量。普通搜索和 QuantaBot 不参加切换。

| 对比组 | 关键词召回 | 语义召回 | 结果融合 |
| --- | --- | --- | --- |
| 原始基线（`0b0c401`） | Elasticsearch + IK | SimpleVectorStore | Java 现有融合 |
| A（迁移后，沿用双路） | Elasticsearch + IK | Qdrant 稠密向量 | Java 现有融合 |
| B（迁移后，库内混合） | Qdrant 中文 BM25 稀疏向量 | Qdrant 稠密向量 | Qdrant RRF |

**验收标准** Qdrant 能写入、查询和删除帖子及回答块，按分类检索。B 保留排序结果，按父帖子去重并组装参考片段。三组分别对照召回质量、纯检索耗时、开启 AI 后的整链路耗时和错误率。保留本地旧索引及可回退配置。

**已核实** 本地 Qdrant 1.18.2 可运行自托管 `qdrant/bm25` 多语言 tokenizer、命名稠密/稀疏向量和 RRF。该版本的 payload 原生 BM25 文本查询返回 400，实验使用稀疏 BM25 接口。原 ES 服务用 IK 中文分词，Qdrant 分词的质量差异是本轮 A/B 要验证的内容。

## 第 1 步 · 接入 Qdrant 存储

- **前置依赖** 用户确认计划。实验在 `codex/qdrant-rag-ab` 开展，使用隔离 Qdrant 和当前 `EmbeddingModel`、`VectorStore` 契约。
- **改动文件** `rag/config/VectorStoreConfig.java`、`rag/config/RagConfig.java`、`rag/properties/RagProperties.java`、`rag/vector/QdrantVectorStore.java`、`rag/vector/ContentVectorSyncService.java`、`rag/vector/AnswerVectorSyncService.java`、`rag/vector/VectorStorePersistenceService.java`、`rag/vector/VectorStoreInitializer.java` 和 `application.yml`。
- [x] 先测试切换配置会选中 Qdrant。复用帖子与回答分块，原文档 ID 生成稳定 UUID，元数据进入 payload，同点写稠密向量和 BM25。Qdrant 使用独立集合和同步写入，跳过本地 JSON 持久化。旧模式保留回退入口。
- [x] 在真实 Qdrant 验证中英文检索、分类过滤、重复写入、替换更短文档以及删除。初始化现有集合时核对向量维数与距离配置。

## 第 2 步 · 接入两种召回方式并验证真实接口

- **前置依赖** 两种路径共用已建立的 Qdrant 集合与相同 Qwen 模型。
- **改动文件** `src/main/java/com/quanta/demo0/rag/retrieval/RagRetrieveFacade.java`、`src/main/java/com/quanta/demo0/rag/retrieval/VectorRecallService.java`、`src/main/java/com/quanta/demo0/rag/retrieval/RagFusionService.java`、`src/main/java/com/quanta/demo0/rag/generation/RagSearchService.java`。Qdrant 定向测试新增 `src/test/java/com/quanta/demo0/rag/vector/QdrantVectorStoreTests.java`，复用 `RagSearchServiceImagesTest` 和现有 RAG 请求用例验证兼容性。`RagSummaryCacheKeyBuilder.java` 将实际参考材料加入缓存指纹，`RagRetrieveFacadeTests.java` 和 `RagSummaryCacheKeyBuilderTests.java` 补充排序与审核回归。
- [x] A 保留现有 ES 调用和排序规则。B 用一次 Qdrant Query API 完成两路召回及 RRF，Java 只做父帖归并、材料组装和可见性校验。保留旧接口和默认策略的控制项。核查已删除或未审核的事实不会进入返回或总结。
- [x] 在隔离 Elasticsearch 8.18.8 + IK、Qdrant 1.18.2 中验证真实 API。覆盖分区、回答片段、删帖或审核驳回、同一父帖多个片段的归并。测量前先确认 A 确实走 ES 与 Java 融合、B 确实执行 Qdrant 两路预查与 RRF，避免把空结果或降级当成性能收益。

## 第 3 步 · 同一套数据对比原始版和两个候选版

- **前置依赖** 第 1、2 步通过。原始基线单独运行；A 和 B 在实验分支使用同一份 Qdrant 集合。各组从同一个隔离 MySQL 数据集建索引，使用相同问题、分区、Top K 和模型设置。
- **改动文件** 新增 `perf/compare-rag-retrieval.py` 作为共用压测脚本，`perf/rag-retrieval-fixture.json` 保存合成语料和标注。实际结果记入 `docs/api-test/RESULTS.md`。
- [x] **召回质量** 事先标注一组中文问题对应的帖子或回答，覆盖精确词、口语问法、信息在回答里和分区过滤。按业务返回的前 10 项统计命中与排名，逐条查看有差异的题，特别是短词、课程号和专业词。
- [x] **检索速度** 关闭 AI 走真实 `/rag/search`，对三组做同负载预热和轮换顺序的压测。报告检索及融合阶段、无 AI 的 HTTP 全程各自的 P50、P95、样本数和错误率。
- [x] **整链路速度** 开启 AI，三组都确保实际调用模型且测量时未命中总结缓存。用同一小批问题轮换测到完整回答返回的时间，记录检索耗时、生成耗时、引用数和错误。样本少就列逐次值和中位数，不用小样本 P95 作结论。B 更换了关键词引擎和融合方式，比较的是两套完整实现的效果。

## 三组实验复现与回退

1. 在隔离 MySQL 加载 `src/test/resources/db/submission-runtime-schema.sql` 和 `src/main/resources/db/V_trace_id_logging.sql`。运行 `python perf/compare-rag-retrieval.py seed-sql` 导出合成数据并导入。三个进程分别占用回环端口，连接同一隔离 MySQL、ES 与同一组模型配置。Redis 用独立库，实验凭据由进程私有配置注入。
2. 分别打包 `0b0c401` 和实验分支，设置 `rag.summary-cache-enabled=false`、`rag.ai-enabled=true`。基线用独立且尚未生成的 `rag.vector-file-path`，第一次启动设置 `rag.bootstrap-enabled=true`。A/B 设置 `RAG_VECTOR_STORE=qdrant`、`RAG_QDRANT_URL`、`RAG_QDRANT_COLLECTION` 为相同的隔离环境。A 设置 `RAG_RETRIEVAL_STRATEGY=java-fusion` 并用 `rag.bootstrap-enabled=true` 从 MySQL 导入空集合，B 设置 `RAG_RETRIEVAL_STRATEGY=qdrant-rrf` 直接读取已建集合。日常启动用 `rag.bootstrap-enabled=false`。实验期间由一个进程执行写入。
3. ES 安装与 8.18.8 对应的 IK 插件及词典。待主服务建出 `content`、`answer` 的 IK 映射后，执行 `python perf/compare-rag-retrieval.py seed-es <隔离 ES URL>`。使用隔离应用的本地测试登录，或通过环境变量 `RAG_AB_TOKEN` 提供测试凭据。
4. 执行 `python perf/compare-rag-retrieval.py compare --urls <基线> <A> <B> --logs <基线应用日志> <A 应用日志> <B 应用日志> --output <输出 JSON> --warmup 1 --rounds 3 --workers 2`。应用日志沿用默认 ISO 时间戳和 `traceId` 格式。压测脚本按请求核查实际执行路径，把双路降级和缺失 AI 生成计为错误。

本次结果见 [三组实验与验证记录](../api-test/RESULTS.md#qdrant-rag-ab-20261116)。

- **B 回到 A** 保持 Qdrant 集合配置，设 `RAG_RETRIEVAL_STRATEGY=java-fusion` 后重启。
- **A/B 回到本地 JSON** 设置 `RAG_VECTOR_STORE=simple` 和 `RAG_RETRIEVAL_STRATEGY=java-fusion`。为 `rag.vector-file-path` 指定新的文件路径，再使用 `rag.bootstrap-enabled=true` 从当前 MySQL 导入，保留旧文件用于对账。
- **Qdrant 重建或修复** 用新集合名从当前 MySQL 导入并验证，保留旧集合。启动导入限定空集合，导入失败会中止启动。增量更新在 Qdrant 传输或服务端出错时重试一次，持续失败沿用原有提交后同步的错误日志。读路径按 MySQL 事实过滤失效候选。跨实例并发写入和长期故障恢复待合入前验证。

## 2026-11-16 · A 迁移验收

用户选定 A。主服务在启用 Qdrant 后写入和检索稠密向量，关键词召回继续走 ES + IK，Java 继续使用原融合规则。实验中的 BM25、RRF 和切换项留在实验分支。

- [x] 移植 A 的向量存储和写入路径。用真实 Qdrant 检查集合只含稠密向量、非负相似度边界与旧版一致。保留 SIMPLE 回退。
- [x] 参考最近记录的 206 帖规模，在隔离 MySQL 上构造同量级语料，分别重建基线和 A 向量索引。让两个版本使用同一个隔离 ES 索引和相同 Qwen 模型。用真实 `/rag/search` 对照 18 题的排名、错误率与检索和 HTTP 耗时，AI 总结关闭。
- [x] 补充实际切换、回退和失败恢复步骤，完成真实审核、删帖与普通搜索验收。实测完成后进入本地合并。

### A 的部署与回退

1. 部署专用 Qdrant 1.18.2，挂载持久卷到 `/qdrant/storage`。容器部署时将 Qdrant 和主服务接入同一个私有网络，由主服务访问 6333。预留单写入应用实例。
2. 备份旧 JSON 向量文件。切换窗口内暂停会变更帖子、回答及审核状态的写入，等待相关队列处理完毕。以当前 MySQL 为事实源，用空集合引导。
3. 给主服务设置 `RAG_VECTOR_STORE=qdrant`、`RAG_QDRANT_URL=http://qdrant:6333`、`RAG_QDRANT_COLLECTION=quanta_main_rag_dense`。按部署环境由私有配置注入 `RAG_QDRANT_API_KEY`。首次引导只加一次 `--rag.bootstrap-enabled=true`。服务检查命名向量 `dense` 的维数与余弦距离，写入已过审帖子和回答的现有分块。
4. 待日志出现 `Qdrant 集合初始化完成`，核对集合点数与导入日志。用 `/rag/search` 验证关键词、语义与分区查询，确认同一请求的 ES 召回、Qdrant 稠密召回及 Java 融合日志。通过后恢复业务写入。后续启动以默认值 `rag.bootstrap-enabled=false` 使用已导入集合。

持续写入故障可通过新集合名重建并核对。重建时走同样的写入窗口，旧集合用于核对。回退用 `RAG_VECTOR_STORE=simple`，将 `rag.vector-file-path` 指到新的文件，再用 `--rag.bootstrap-enabled=true` 从当前 MySQL 生成 JSON。核对召回后再恢复业务写入。多实例并发写入和持续故障后的自动对账尚未验收。

### A 的规模复测命令

先从隔离 MySQL 创建同一份数据，按本文的初始化做法启动基线与 A。ES 两个索引由应用先建好 IK 映射。

```text
python perf/compare-rag-retrieval.py scale-fixture --posts 206 --answers 24 --output scale.json
python perf/compare-rag-retrieval.py --fixture scale.json seed-sql
python perf/compare-rag-retrieval.py --fixture scale.json seed-es <隔离ES>
python perf/compare-rag-retrieval.py --fixture scale.json compare --urls <基线> <A> --logs <基线应用日志> <A应用日志> --output comparison.json --warmup 1 --rounds 3 --workers 2 --no-ai
```

执行结果见 [A 规模复测](../api-test/RESULTS.md#qdrant-rag-a-scale-20261116)。
