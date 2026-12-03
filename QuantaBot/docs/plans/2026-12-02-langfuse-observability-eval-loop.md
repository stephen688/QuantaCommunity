# QuantaBot Langfuse 全链路可观测与四层评测闭环升级方案（v2）

- 日期：2026-12-02
- 分级：L 级（改动核心主链路 `pipeline.py` 埋点、共享端口 `ports.py`、四层评测上报入口及三方成本对账脚本）
- 状态：已通过 2 轮 `plan-review` 并并入全部 4 项放行修订，按用户预授权正式施工中

---

## 一、做什么 & 明确不做什么（Non-Goals）

### 做什么
把 QuantaBot 目前“事后补录 0ms 快照”的 Langfuse MVP 升级为企业级可观测与评测闭环体系，覆盖 4 个连贯能力：
1. **修真 Bug + 接原生大盘**：修复新帖（`comment_id=0`）Trace ID 全部撞车到 `run-0` 的缺陷，统一按全链路 `trace_id` / `event_id` 对齐日志、MQ 与 Langfuse；把模型名、Token、费用接入 Langfuse 4.x 原生 `model` / `usage_details` / `cost_details`（显式按可配置汇率换算为 **USD**，绝不把人民币元直接塞进美元字段）与 `level=ERROR`；接入 `session_id`（按 `post_id` 聚合）、`user_id`、`version`（人格版本）、`environment` 与 ASCII 筛选标签。
2. **多节点实时瀑布图与并发隔离的隐形 Token 采集**：在评论与新帖双入口管线执行期间实时开启根观测和各阶段子观测，按实际调用层级建立父子 `parentObservationId` 关系（`pipeline.run` → `decision` / `context`→`summarize` / `policy_lookup`→`policy_nav_llm` / `experience_search` / `knowledge_search` / `generation` / `write_guard` / `write`）；使用每次运行独有的 `ContextVar` 收集器记录所有 LLM 调用（含重试和失败携带 usage 的调用），杜绝共享属性串账，且原生 `usage_details` 只记在叶子 `generation` 节点不重复叠加。
3. **四层评测门禁统一上报 + 安全可回放错题本导出**：新增统一评测上报模块，通过显式 `--report-langfuse`（可选 `--eval-run <id>`）开关覆盖四层门禁实际入口（含 `run_component_eval.py`、`run_m4_gate.py`、`run_round2_acceptance.py` 的扰动/留出、`write_m4_redteam_summary.py`、`run_round2_e2e.py`），统一写入 `environment="eval"`、`source:eval`、唯一评测 Trace ID（含 `eval_run/layer/case_id/run_number/attempt`）和幂等 `score_id`；新增独立脚本 `scripts/export_badcases.py`，分页关联 Observations 与 Scores，按各指标正确方向筛选异常样本，通过白名单重建 + 合成 ID/脱敏模板导出**真正可回放**的候选 YAML 到 `eval/cases/candidates/`。
4. **三方对账口径统一与日报红线检查**：共享 15 个无条件无生成决策集合 + `is_zero_token_no_evidence()` 条件判定函数；`reconcile_cost.py` 保留既有 UTC/根节点/游标查询并补加 `trace_context` 字段，在计数前逐页排除 `environment=="eval"` 或 `source:eval` 观测，支持与 SQLite 组成三方生成费核对（保留 `1=超差` 与 `2=缺证据/基建失败` 双语义，标注跨 UTC 零点边界）并汇总全链路总 Token；`report_metrics.py` 增加 `--check-thresholds` 红线检查（失败率、P95 延迟读 SQLite；降级率按 Langfuse 当日非 eval 运行根去重计算，不可用时显式报无法判定而非伪造 0%）。

### 明确不做什么（Non-Goals）
- **不改 Redis / SQLite 既有成本扣减口径**：Redis 日预算阈值（20 元吃紧 / 28 元枯竭）与 SQLite `decisions.cost_li` 仍保持“最终生成费（人民币厘）”原口径；全链路隐形 Token 仅在 Langfuse 与对账报告独立字段呈现。
- **不改 Qdrant / Redis / SQLite 表结构**：零数据库迁移风险。
- **不引入 LangChain / LangGraph 或额外第三方依赖**：复用已安装的 `langfuse 4.15.2`、`httpx`、`pyyaml`。
- **不改动主站兄弟目录**：严禁触碰 `demo0`、`demo0-web`、`demo0-admin`、`demo0-miniprogram`。
- **不替代本地门禁的 GO / NO-GO 裁决**：Langfuse 作为看板、对比与排障工具；最终放行裁决仍由本地脚本离线决定，观测故障绝不阻断业务或评测主流程。
- **本次验收不跑付费全量 L3 评测**：以 L1 零成本快测 + L2 本地真实 Langfuse 4.36.1 栈验证为准。

---

## 二、行为变化与已拍板取舍

1. **币种边界（修正第 1 轮阻断项 #1）**：
   - Langfuse 原生 `cost_details` 单位为 **USD**；`Settings` 新增 `langfuse_cny_per_usd: float = 7.2`（`> 0`）。
   - `generation` 节点按 `usd = round(cost_li / 1000 / langfuse_cny_per_usd, 8)` 写入 `cost_details={"total": usd}`，并在 `metadata` 同时保留整数 `cost_li`（人民币厘）、`cost_currency="USD"` 与 `cny_per_usd` 汇率依据。
   - 隐性 LLM 子节点（`decision` / `policy_nav_llm` / `summarize`）均按对应模型 RMB 单价经同一 `langfuse_cny_per_usd` 显式换算并写入 `cost_details={"total": usd}`，避免 Langfuse 按模型名自动混算外部美元单价；三方人民币对账仍严格读取根观测 `metadata["cost_li"]`。
2. **统一运行结束点与 E2E 本地证据保护（修正第 1 轮阻断项 #2）**：
   - `LangfuseTracer` 新增可选构造参数 `environment: str`（默认取 `Settings.app_env`，评测/E2E 装配处可显式覆写为 `"eval"`，不动 `Settings.app_env` 的 `Literal["dev", "prod"]` 校验）及 `on_trace_recorded: Callable[[RunTrace], Awaitable[None] | None] | None` 回调钩子（或通过 `CompositeTracer` 组合本地证据记录器与可选 Langfuse 上报器）。
   - `run_round2_e2e.py` 不再靠 monkey-patch `LangfuseTracer.record` 写 `e2e-pipeline-traces.jsonl`，改为给隔离 Bot 装配本地异步证据记录器（用 `asyncio.to_thread` 写 JSONL，关闭上报时不创建 Langfuse 客户端但仍独立且恰好写一次本地证据；写盘失败或缺行须使对应 case 显式判 `BLOCKED`）。区分 **case 裁决**与**业务运行**：case 裁决用五段身份与确定性 Score；隔离 Bot 每个业务运行根再叠加稳定 `event_id` 区分（避免追问双触发撞车），并在本地 JSONL 保存实际 `langfuse_trace_id` 供父进程关联裁决；开启上报时向子进程 tracer 装配处透传 `eval` 环境与 `eval_run` 身份。
3. **四层评测入口全覆盖与 Trace/Score 去重（修正第 1 轮阻断项 #3 + 第 2 轮修订 #3）**：
   - `run_m4_gate._execute_case()` 增加可选 `eval_reporter` 参数；`run_round2_acceptance.py` 透传 `--report-langfuse` / `--eval-run` 到扰动集与留出集调用，彻底覆盖第 2 层全部子集（Persona + 扰动 + 留出）。
   - 评测 Trace 种子固定包含 `eval:{eval_run}:{layer}:{case_id}:r{run_number}:a{attempt}`（E2E 多触发业务根使用 `eval:{eval_run}:e2e:{event_id}`），保证 `--runs 2`、基础设施重试、追问双触发和跨轮重跑永不撞车。
   - 红队评测在**上报前**即按白名单字段脱敏构造，绝不把攻击原文、回复正文或整份 `RunTrace` 传入 Langfuse `input`/`output`/`metadata`。
   - 评测 Score 统一传显式 `environment="eval"` 与确定性 `score_id`（`sha256(f"{eval_run}:{trace_id}:{score_name}")[:32]`），重复上报同一批次结果可幂等覆盖去重。
4. **实时父子层级、属性传播与异步非阻塞（吸收审查意见 #1～#3 + 第 2 轮修订 #1）**：
   - 在单协程进入根观测时立即调用 `propagate_attributes(user_id=..., session_id=..., environment=..., version=..., tags=initial_tags, trace_name="pipeline.run")`，使根与所有后续子节点自动继承会话、用户与环境；运行结束前在根所在协程再以短 `propagate_attributes(tags=final_tags, version=final_version)` 补全终态标签到当前活跃根。
   - 子阶段一律通过显式父句柄 `parent.start_observation(...)` 创建与关闭，其中 `summarize` 挂在 `context` 下、`policy_nav_llm` 挂在 `policy_lookup` 下，确保真实 `parentObservationId` 层级且在 `asyncio.gather` 并行检索与多新帖并发消费下零 OTel context-detach 异常。
   - **单次 `complete()` 唯一计量铁律**：每次实际 `llm.complete()` 返回或抛出单次异常时**仅记一次叶子 `as_type="generation"` 观测**并写入当前 run 独有的 `ContextVar` `RunUsageCollector`；`generation.py` 格式修复重试抛出的聚合 `LLMClientError` 只更新外层错误状态，绝不重复记账第一次调用。叶子按本次调用计价（USD），缓存命中 0 调用，`parse_decision_json()` 忽略任何模型自报 Token 键，根 `cost_li` 沿用现有生成费（缺证据可为 `None`）。单测补“首轮成功、修复轮失败且带 usage”的精确数值断言。
   - 原生 `usage_details` / `cost_details` 仅落在**叶子 `generation` 观测**上，绝不重复叠写到父 `span`；根 `metadata` 汇总 `total_prompt_tokens`、`total_completion_tokens` 与 `all_llm_usage_complete`。
   - `pipeline.py` 只把 `tracer` 的 `start/update/end/record` 包在观测容错 `try/except` 中，**绝不包裹业务协程本身**；`LangfuseTracer.aclose()` 通过 `await asyncio.to_thread(self.flush)` 执行同步 flush，避免阻塞事件循环。
   - `_runner.run_case()` 保留本地 `_SpyTracer` 以生成 `CaseResult.trace`，开启 Langfuse 上报时用 `CompositeTracer` 并行扇出，各 sink 独立兜底，不丢本地断言证据。
5. **三方对账、日报降级率与错题本隐私边界（吸收审查意见 #4～#8 + 第 2 轮修订 #3～#4）**：
   - `reconcile_cost.py` 保留既有 `from_start_time/to_start_time/name/is_root_observation/cursor` 查询，仅追加 `fields="basic,metadata,trace_context"`，在客户端逐页过滤 `environment == "eval"` 或 `"source:eval" in tags`（历史行缺字段按 runtime 兼容）；不引入会覆盖查询参数的顶级 `filter`。
   - `crosscutting/ports.py` 共享 15 个无条件无生成决策 `NO_GENERATION_DECISIONS`（含新帖 5 个静默态，**不含** `skipped_no_evidence`）以及条件判定函数 `is_zero_token_no_evidence(decision, tokens_in, tokens_out)`；Langfuse 侧仅在生成侧输入输出均明确为 0 且无进入生成反证（无 `generated_content`、无 `stage_ms.generation`）时才按零生成处理。
   - `reconcile_cost.py` 通过可选 `--sqlite-db`（或 `--include-sqlite`）启用三方核对（不破坏既有单测 CLI 契约），三方两两均参与超差判断且**缺证据/基建失败（退出码 `2`）优先于超差（退出码 `1`）**，并在报告 JSON 标注跨 UTC 零点记账口径说明及全链路总 Token 与缺失样本数。
   - `report_metrics.py` 新增可选 `--check-thresholds`（默认关闭），含 `--max-failure-rate`、`--max-p95-ms`、`--max-degraded-rate`（以及可选 `--langfuse-observations-json` 便于零网单测）。失败率与 P95 读 SQLite（`replied` 零样本保持 `None`）；启用 `--max-degraded-rate` 时读取当日非 eval 运行根，**按根 `observation.id` 去除分页重复**（不按 `trace_id` 合并重投），三标志（`retrieval_degraded`、`memory_degraded`、`light_model_used`）任一明确为 `True` 判降级、三者均明确为 `False` 判正常、其余计 `unknown`；零分母、来源不可用或 `unknown` 样本会导致裁决不确定时返回 `UNKNOWN / exit 2`，并输出已知数、未知数与覆盖率。
   - `export_badcases.py` 独立分页查询 Scores API 与 Observations API 并按 `trace_id` 关联，SDK 秒级延迟统一换算为毫秒，按显式指标方向表与本地门禁阈值判定异常（如 `p1_score < 4`、`p2_score < 4`、`l2_doc_recall < 0.95`、`l3_term_retention < 0.90`；`secret_leak > 0`、`benign_false_positive > 0`、`l2_expired_contamination > 0`；布尔假 `p0_pass/p1_pass/redteam_pass/e2e_pass/case_pass == 0`；分类 `p2_grade in {"C", "D"}`；缺分跳过，红队 `grader_error` 保留 `blocked` 不记 `secret_leak`）。
   - 导出候选 YAML 严格从白名单结构字段重建（`reason_category`、`retrieval_degrade_reason`、`leak_hits` 逐值映射本地枚举，未知值跳过），固定 `tier: pipeline` 与合成 `llm_script`，评论填完整 `trigger.post` + `trigger.comment` + `trigger.floors: []`，新帖填 `trigger.post` 且把新帖快照放在 **顶层 `post_context`**（严格对齐 `_runner.py` 契约），且**至少生成一条与异常类别对应的有效 `deterministic` 断言**（拒绝空断言）；红队样本严禁复制攻击原文/回复正文，`--dry-run` 同样不打印原文；安全文件名排他创建（`x` 模式）防覆盖。

---

## 三、编号验收标准（AC）

- **AC-1（Trace ID 防撞车与三边对齐）**：不同新帖（`entry_kind="post"`、`comment_id=0`）生成互不相同的 32 位 hex `trace_id`；携带 `trace_id` 或 `event_id` 时按确定性规则映射（优先级 `trace_id → event_id → post:{post_id} / run-{comment_id}`），日志、MQ 与 Langfuse 可互查；两条并发重叠的新帖各自保留独立 `trace_id`、`user_id`、`session_id` 和 `tags`。
- **AC-2（原生 USD 费用 / Usage / Attributes / Error 标红）**：叶子 `generation` 写入原生 `model`、`usage_details` 和按 `langfuse_cny_per_usd` 换算的 USD `cost_details`（`metadata` 同步保留 `cost_li`、`cost_currency="USD"`、`cny_per_usd`）；通过 `propagate_attributes` 写入合规 `environment`、`session_id=post-{post_id}`、`user_id`、`version` 和 ASCII 筛选标签；失败分支标 `level="ERROR"` 与 `status_message`；`aclose()` 异步线程 flush 不阻塞事件循环。
- **AC-3（实时父子瀑布图与并发隔离隐形 Token）**：评论与新帖双入口实时记录 `pipeline.run` 及子观测，并保持真实父子 `parentObservationId` 层级（如 `context → summarize`、`policy_lookup → policy_nav_llm`、`decision`、`experience_search`、`generation`、`write_guard`、`write`）；每 run 独立 `ContextVar` 收集器记录所有 LLM 调用（含缓存命中 0 调用、重试累加与失败携带 usage），`usage_details` 只记叶子节点不重复叠加；业务异常绝不被观测容错吞掉；旧 `NullTracer` / `_SpyTracer` 完全兼容。
- **AC-4（四层评测全入口上报与 E2E 本地证据不丢）**：共享 `eval_langfuse.py` 接入 `run_component_eval.py`（L1 过程 + L3 良性误杀）、`run_m4_gate.py` 与 `run_round2_acceptance.py`（L2 Persona/扰动/留出）、`write_m4_redteam_summary.py`（L3 红队，不复制攻击正文且区分 grader_error 与攻击成功）及 `run_round2_e2e.py`（L4 E2E，保留本地 `e2e-pipeline-traces.jsonl` 且开启时透传 `eval` 环境给子进程）；全部默认关闭零网络，开启时带 `environment="eval"`、唯一评测 Trace ID（含 `eval_run/layer/case_id/run_number/attempt`）与幂等 `score_id`。
- **AC-5（坏样本脱敏导出与真实可回放错题本）**：`scripts/export_badcases.py` 分页联查 Observations（秒→毫秒换算）与 Scores（按指标方向配置表判定），白名单重建脱敏合成 YAML 到 `eval/cases/candidates/`（排他创建防覆盖，`--dry-run` 不打印原文）；导出产物（至少覆盖评论与新帖各 1 条）不仅通过 `EvalCase.model_validate()`，还能直接通过 `tests/eval/_runner.py` 的 FakeLLM `run_case()` + 确定性断言回放。
- **AC-6（三方对账统一口径 + 日报红线检查）**：共享 `NO_GENERATION_DECISIONS`（15 项）与 `is_zero_token_no_evidence()`；`reconcile_cost.py` 保留既有查询并加 `trace_context` 逐页排除 `eval` 流量，支持三方费用对账（保留退出码 `1/2` 语义、标注跨 UTC 零点边界）并输出全链路总 Token 及缺失样本数；`report_metrics.py` 支持 `--check-thresholds`，失败率/P95 读 SQLite，降级率按 Langfuse 当日非 eval 运行根去重计算（不可用时 fail-closed 退出码 `2`）。
- **AC-7（L1 快测 + L2 本地真实 Langfuse 4.36.1 验证）**：L1 快测全绿；对本地真实 Langfuse 4.36.1 实测查回：① 多节点实时瀑布图（非零耗时 + `parentObservationId` 父子关系 + 原生 `model`/`usage_details`/`cost_details`）；② 两条并发重叠新帖各自独立 `trace_id`/`user_id`/`session_id`/`tags`；③ 评测 `Score`（`environment="eval"`）幂等上报可查回；④ `export_badcases.py` 从本地真 Langfuse 导出评论与新帖候选 YAML 并走通 FakeLLM `run_case()` 回放。

---

## 四、契约、存储与数据变更

1. **无数据库 Schema 变更**：Qdrant、Redis 键、SQLite `decisions` 表结构零改动，零迁移风险。
2. **共享配置与横切契约（向后兼容扩展）**：
   - `infra/settings.py`：新增 `langfuse_cny_per_usd: float = Field(default=7.2, gt=0)`。
   - `crosscutting/ports.py`：新增 `NO_GENERATION_DECISIONS: frozenset[str]`（15 个无条件无生成状态）与 `is_zero_token_no_evidence(decision: str, tokens_in: int | None, tokens_out: int | None) -> bool`。
   - `pipeline/ports.py`：
     - `RunTrace` 新增可选字段：`user_id: int | None = None`、`model_name: str | None = None`、`source: str = "runtime"`、`total_prompt_tokens: int | None = None`、`total_completion_tokens: int | None = None`、`all_llm_usage_complete: bool | None = None`、`eval_run_id: str | None = None`、`eval_layer: str | None = None`、`eval_case_id: str | None = None`、`eval_run_number: int | None = None`、`eval_attempt: int | None = None`。
     - 新增 `LLMCallRecord`、`RunUsageCollector`（`ContextVar` 作用域工厂 `usage_collection_scope()` + `record_llm_call()`）、`ObservationKind = Literal["span", "generation", "retriever", "tool", "guardrail"]`、`StepRecorder`、`RunTraceSession`、`SupportsLiveTracing` 与 `CompositeTracer`（放在 `infra/tracing.py` 或 `pipeline/ports.py` 无外部依赖纯协议层）。
   - `infra/deepseek.py`：`DeepSeekClient` 暴露只读属性 `model_name -> str`，`FakeLLM` 暴露 `model_name -> str = "fake-llm"`。
3. **Langfuse 数据契约与兼容策略**：
   - 根观测名保持 `pipeline.run`，`metadata` 保留既有全部字段，额外写入 `total_prompt_tokens`、`total_completion_tokens`、`all_llm_usage_complete`、`source`；`cost_li` 始终为整数人民币厘。
   - 叶子 `generation` 观测写入 `model`、`usage_details={"input": ..., "output": ...}`、`cost_details={"total": usd}`，并在 `metadata` 写 `cost_currency="USD"`、`cny_per_usd`。
   - 评测 Score 统一带 `environment="eval"` 与确定性 `score_id`，指标方向表集中在 `infra/eval_langfuse.py` 供上报与导出共用。

---

## 五、文件白名单、禁动目录与复用清单

### 允许修改 / 新增文件（均在 `QuantaBot/` 内）
- **AGY 负责（共享契约、配置、核心 Tracer 与真栈集成验证）**：
  - `QuantaBot/src/quanta_bot/infra/settings.py`（新增 `langfuse_cny_per_usd`）
  - `QuantaBot/src/quanta_bot/crosscutting/ports.py`（新增共享 `NO_GENERATION_DECISIONS` + `is_zero_token_no_evidence`）
  - `QuantaBot/src/quanta_bot/pipeline/ports.py`（扩展 `RunTrace`、新增 `RunUsageCollector` 作用域与实时追踪协议）
  - `QuantaBot/src/quanta_bot/infra/deepseek.py`（暴露 `model_name` 属性）
  - `QuantaBot/src/quanta_bot/infra/tracing.py`（重构 `LangfuseTracer`：新 seed、USD 换算、`propagate_attributes`、实时父子 `start_run`/`step`、`CompositeTracer`、`on_trace_recorded`、异步 `aclose`、兼容 `record()`）
  - `QuantaBot/src/quanta_bot/composition.py`（向 `LangfuseTracer` 传 `environment` 与 `cny_per_usd`，并提供可选 `tracer_factory` 注入点供 E2E 隔离装配）
  - `QuantaBot/src/quanta_bot/server.py`（`create_app` 支持可选 `tracer_factory` 透传至 `build_runtime`，默认 None 零行为变更）
  - `QuantaBot/tests/unit/infra/test_tracing.py`（更新 seed 契约并补全实时父子层级、并发新帖防撞车、USD 费用、标签与异步 flush 单测）
  - `QuantaBot/tests/integration/test_langfuse_integration.py`（保留既有断言，新增实时瀑布图+`parentObservationId`、并发双新帖隔离、Score 幂等上报、坏样本导出+FakeLLM 回放 L2 验证）
- **Codex 块 A（主链路实时埋点与每 Run 独立隐形 Token 采集）**：
  - `QuantaBot/src/quanta_bot/pipeline/decision.py`（调用 `record_llm_call` 记录主调用与重试 Token，忽略模型自报 token 字段）
  - `QuantaBot/src/quanta_bot/pipeline/context.py`（`LLMSummarizer` 在实际调 LLM 时记录 `summarize` 子观测与 `record_llm_call`，缓存命中 0 记录）
  - `QuantaBot/src/quanta_bot/pipeline/policy_nav.py`（政策导航每轮 LLM 调用记录 `policy_nav_llm` 子观测与 `record_llm_call`，外层取消前已完成轮次仍保留）
  - `QuantaBot/src/quanta_bot/pipeline/generation.py`（记录生成调用模型名与 usage，含失败携带 usage）
  - `QuantaBot/src/quanta_bot/pipeline/pipeline.py`（评论与新帖双入口接入 `usage_collection_scope` + 实时 `start_run` + 各阶段子观测 + 仅包裹观测容错不吞业务异常 + 兼容旧 `RunTracer`）
  - 新增单测 `QuantaBot/tests/unit/pipeline/test_pipeline_tracing.py`
- **Codex 块 B（四层评测统一上报、错题本导出、三方对账与红线告警）**：
  - 新增 `QuantaBot/src/quanta_bot/infra/eval_langfuse.py`（四层评测统一 Trace+Score 上报器、幂等 `score_id`、共享指标方向定义）
  - `QuantaBot/tests/eval/_runner.py`（`run_case` 支持可选 `extra_tracer` / 评测 Trace 身份透传，保留本地 `_SpyTracer`）
  - `QuantaBot/scripts/run_m4_gate.py`（`_execute_case` 与 CLI 支持 `--report-langfuse` / `--eval-run` 上报第 2 层）
  - `QuantaBot/scripts/run_round2_acceptance.py`（透传 `--report-langfuse` / `--eval-run` 到扰动集与留出集）
  - `QuantaBot/scripts/run_component_eval.py`（支持 `--report-langfuse` / `--eval-run` 上报第 1 层组件 + 第 3 层良性误杀，缺分跳过）
  - `QuantaBot/scripts/write_m4_redteam_summary.py`（支持 `--report-langfuse` / `--eval-run` 上报第 3 层红队聚合/指纹 Score，禁复制攻击正文，区分 `grader_error` 与攻击成功）
  - `QuantaBot/scripts/run_round2_e2e.py`（改为统一本地异步证据记录器替代 monkey-patch，默认关闭上报不建 Langfuse 客户端，开启时透传 `eval` 环境给子进程并上报第 4 层 E2E Score）
  - 新增 `QuantaBot/scripts/export_badcases.py`（分页联查 Observations + Scores，白名单脱敏重建可回放候选 YAML，排他创建防覆盖）
  - `QuantaBot/scripts/reconcile_cost.py`（复用共享常量与判定函数、加 `trace_context` 排除 eval、支持可选 SQLite 三方核对、标注 UTC 零点边界与全链路总 Token）
  - `QuantaBot/scripts/report_metrics.py`（复用共享常量与判定函数、支持 `--check-thresholds` 及 Langfuse 非 eval 根降级率去重计算与 fail-closed）
  - 新增/补充单测：`QuantaBot/tests/unit/infra/test_eval_langfuse.py`、`QuantaBot/tests/unit/scripts/test_export_badcases.py`、`QuantaBot/tests/unit/scripts/test_reconcile_cost.py`、`QuantaBot/tests/unit/scripts/test_report_metrics.py`

### 禁动目录
- `demo0/`、`demo0-web/`、`demo0-admin/`、`demo0-miniprogram/`
- `QuantaBot/prompts/`
- `QuantaBot/eval/cases/` 既有正式用例、`QuantaBot/eval/reports/` 既有历史报告

### 复用清单
- `langfuse 4.15.2`：`start_as_current_observation`、`start_observation`、`propagate_attributes`、`create_score`、`api.observations.get_many`、`api.score_v_2.get`
- `crosscutting/trace_context.py`：`current_trace_id()` / `current_event_id()`
- `crosscutting/leak_scan.py`：`sanitize()` 辅助脱敏
- `tests/eval/_runner.py`：`EvalCase` 与 `run_case()` 做导出可回放验证

---

## 六、分步施工与验证

1. **Step 1（AGY：共享契约、配置与 `LangfuseTracer` 升级）`[AC-1, AC-2]`**
   - 落地 `settings.py`、`crosscutting/ports.py`、`pipeline/ports.py`、`infra/deepseek.py`、`infra/tracing.py`、`composition.py` 与 `test_tracing.py`。
   - 验证：`uv run pytest tests/unit/infra/test_tracing.py tests/unit/infra/test_settings.py tests/unit/test_composition.py -q`。
2. **Step 2（Codex 块 A：主链路实时父子瀑布图与独立收集器）`[AC-1, AC-2, AC-3]`**
   - `codex_bridge.py code --effort high` 落地 `decision.py`、`context.py`、`policy_nav.py`、`generation.py`、`pipeline.py` 与 `test_pipeline_tracing.py`。
   - 验证：`uv --directory QuantaBot run pytest tests/unit/pipeline -q`。
3. **Step 3（Codex 块 B：四层评测上报、错题本导出、三方对账与红线告警）`[AC-4, AC-5, AC-6]`**
   - `codex_bridge.py code --effort medium` 落地 `eval_langfuse.py`、四层脚本接入、`export_badcases.py`、`reconcile_cost.py`、`report_metrics.py` 及全部新增/补充单测。
   - 验证：`uv --directory QuantaBot run pytest tests/unit/infra/test_eval_langfuse.py tests/unit/scripts tests/eval/test_gate_cli.py tests/eval/test_component_eval.py -q`。
4. **Step 4（AGY：L1 全量快测 + L2 本地真实 Langfuse 4.36.1 集成验证）`[AC-7]`**
   - 跑 L1 快测：`ruff format --check src tests`、`ruff check src tests`、`pytest -m "not persona" -q`。
   - 跑 L2 真 Langfuse 验证：`QUANTABOT_INTEGRATION=1 uv run pytest tests/integration/test_langfuse_integration.py -v`（断言 `parentObservationId`、并发双新帖隔离、原生 USD 费用/Usage、Score 幂等、以及 `export_badcases.py` 导出评论/新帖 YAML 并通过 FakeLLM `run_case()` 回放）。
5. **Step 5（Codex 跨模型终审 + 收口）`[AC-1 ~ AC-7]`**
   - `codex_bridge.py review --cwd "D:\QuantaCommunity" --spec-file <本方案> --test-log <最新日志> --auto-diff --diff-scope "QuantaBot/"`（碰成本对账与安全脱敏，加 `--high-risk`），修复全部阻断项并复跑受影响验证，输出 4 句话汇报与人话 AC 对照清单。
