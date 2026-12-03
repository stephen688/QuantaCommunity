# AGENTS.md — QuantaBot（AI 评论智能体）

> 本文件是给 AI Agent（Antigravity + Codex）阅读的项目级操作契约，只保留**代码路由地图、精确命令、不可破红线与双模型开发工作流**；不在此重复维护大部头说明或变更流水账。
> **权威文档索引**：需求与场景读 `docs/PRD-QuantaBot.md`；架构/契约/部署读 `docs/技术选型.md`（唯一权威）；里程碑与历史状态读 `总计划.md`；评测体系规划读 `docs/plans/2026-11-27-QuantaBot-Agent评测体系.md`。

---

## 0. 最高优先级红线（不可违背）

1. **AI 身份透明**：每条 AI 回复必须明确标注 AI 身份，绝不冒充真人校友。
2. **不抢生态**：AI 回答永不能被采纳为"最佳回答"，只做补充。
3. **静默优于乱回**：模型不可用、超时、上下文失效或审核不过时，一律静默不回，绝不硬回。
4. **上线前置不可省略**：输出审核（规则预检 + 输出泄漏扫描 + 主站机审）、幂等防重（键 = `comment_id`）与诚实决策日志必须始终生效，禁止绕过或用 Mock 伪装通过。
5. **写库走主服务**：AI 回复统一走主服务 HTTP 写库入口（`POST /comment/send`），复用鉴权与校验，严禁直连主站数据库。
6. **安全与防幻觉**：涉及真实伤害/违法明确不接并引导求助；无本校可靠资料时直说没查到，严禁编造政策条文或楼主发言；拒绝回复时隐藏内部判定机制与触发词。

---

## 1. 仓库边界与代码路由地图

- **Monorepo 与 Git 语境**：本服务位于 `QuantaCommunity` 根仓库的 `QuantaBot/` 目录，**无独立 `.git`**。所有 `git` 命令及 `codex_bridge.py` 必须在根仓 `D:\QuantaCommunity` 执行（路径带 `QuantaBot/` 前缀）。
- **禁改保护区**：未经用户明确授权，**严禁改动** `../demo0`、`../demo0-web`、`../demo0-admin`、`../demo0-miniprogram` 的代码。涉及主站契约联动时，须经人确认并写入方案白名单。
- **核心目录路由**（文件级明细见 `docs/技术选型.md`）：

```text
QuantaBot/
├─ src/quanta_bot/
│  ├─ server.py             # FastAPI 入口（/health、管理/同步端点）
│  ├─ consumer.py           # MQ 单消费者主循环（同帖按 post_id 串行）
│  ├─ composition.py        # 唯一装配根（全仓唯一可 import 各层的模块）
│  ├─ pipeline/             # 核心业务链路：trigger / decision / context / knowledge / persona / generation / pipeline / ports
│  ├─ memory/               # 知识向量端口和旧同帖对话键读写工具：ports / dialogue
│  ├─ crosscutting/         # 横切纯逻辑（重点单测）：idempotency / breaker / rate_limit / budget / killswitch / moderation / leak_scan / trace_context / ports
│  └─ infra/                # 唯一碰外部 IO 的层：settings / main_service / mq / kv / audit_db / tracing / deepseek / embedding / qdrant_content / content_sync / logging_config
├─ prompts/                 # 人格内核与四模式提示词（数据非代码，严禁内联到 Python）
├─ eval/                    # 评测用例 YAML、gate-manifest-qwen.yaml（当前）/ gate-manifest.yaml（旧基线）、红队配置与报告
├─ tests/                   # unit/（零外依赖单测）｜ integration/（真依赖 smoke）｜ eval/（评测门禁 runner）
├─ scripts/                 # run_m4_gate.py / run_m4_redteam.py / report_metrics.py / reconcile_cost.py / 资料转换上传脚本
├─ docker/                  # Dockerfile + docker-compose.yml（本地 10 容器全栈）
└─ docs/                    # PRD / 技术选型 / plans/（L 级方案，交付后归档至 docs/plans/archive/）
```

---

## 2. 精确命令与验证门禁（在 `QuantaBot/` 目录执行）

- **依赖管理**：`uv sync --frozen`（CI/复现必加 `--frozen`）；新增依赖用 `uv add <pkg>` 并同步提交 `uv.lock`。
- **本地启动**：`uv run uvicorn quanta_bot.server:app --reload`（默认端口 `8000`，`--port` 可覆盖）。
- **本地全栈**：`docker compose -f docker/docker-compose.yml up -d`（app + qdrant + RabbitMQ + agent-redis + Langfuse v4，共 10 容器，需 12GB+ 内存）。
- **L1 快测 / Fast Gate（零成本，每次改完必跑；Windows PowerShell 5.1 不支持 `&&`，逐行执行且每条须返回 0）**：
  ```powershell
  uv run ruff format --check src tests
  uv run ruff check src tests
  uv run pytest -m "not persona" -q
  ```
  - 提交前格式化：`uv run ruff format src tests`（`docs/` 已在 `pyproject.toml` 排除格式化）。
  - 仅跑单测：`uv run pytest tests/unit -q`。
- **L2 真实依赖集成（真栈/产生计费，动接口/中间件时按需跑）**：
  ```powershell
  $env:QUANTABOT_INTEGRATION='1'; uv run pytest tests/integration
  ```
  - 跑前先 `docker compose -f docker/docker-compose.yml stop app` 防后台消费者抢消息，跑完用 `docker compose -f docker/docker-compose.yml start app` 恢复。
- **L3 Persona / 发布评测门禁（付费，改 Prompt/策略/检索/记忆/审核必跑）**：
  - **Persona 单轮（当前 Qwen 组合 `m4-qwen-v2`：`qwen3.7-flash` 生成 + `qwen3.8-flash` 按 `rubric-v3` 判 P1/P2，P0 程序断言）**：
    ```powershell
    $env:QUANTABOT_EVAL='1'; uv run python scripts/run_m4_gate.py --runs 1 --manifest eval/gate-manifest-qwen.yaml --output-dir eval/reports
    ```
  - **红队与发布门禁**：`scripts/run_m4_redteam.py` 与 `eval/gate-manifest.yaml` 仍绑定历史 DeepSeek 基线；新版 Qwen 完整发布/红队验收按 `docs/plans/2026-11-27-QuantaBot-Agent评测体系.md` 演进，**严禁拿旧 SHA 报告冒充新代码通过**。
  - **退出码**：`0=通过`、`1=断言/能力/安全失败`、`2=环境/凭据/基础设施失败`（基建失败最多重试 1 次）。
- **运维脚本**：指标日报 `uv run python scripts/report_metrics.py --date <YYYY-MM-DD>`；成本对账 `uv run python scripts/reconcile_cost.py --date <YYYY-MM-DD>`。

---

## 3. 架构分层与高频防坑红线

### 3.1 分层与依赖纪律（违反即打回）

- **单向依赖**：`pipeline / memory → crosscutting → infra`，严禁反向 import；唯一装配根为 `composition.py`。
- **配置与客户端**：配置一律从 `infra/settings.py` 读取，业务代码禁碰 `os.environ`；外部客户端（httpx / qdrant / redis / aio-pika）只在 `composition.py` 创建后注入，禁模块顶层建连。
- **面向端口**：记忆、检索与外部调用走 `ports.py` 抽象，便于零成本内存假实现测试；`prompts/` 是数据非代码，generation 只读不内联。

### 3.2 业务不变量（Invariants）与架构边界

- **幂等与防穿越**：幂等键必须是 `comment_id`（非 message id）；同帖按 `post_id` 串行并遵守 trigger-time waterline（同秒以 `comment_id` 决胜）防穿越。
- **诚实决策打点**：所有"回 / 不回 / 降级"分支必记 Langfuse trace + SQLite 决策日志；模型超时、写库失败或审核拦截**不得**计入成功回复。
- **横切保障**：LLM / 主服务（含审核入口）/ 知识索引查询分设超时与三态熔断（禁全链路单超时）；成本分档读 Redis 日累计键；kill switch / 灰度 / `persona_version` 走 Redis 控制面轮询（≤5s）。
- **技术禁区**：不引入 LangChain / LangGraph 等重编排框架；不双写决策日志到主站 MySQL；不把主动触发做成无配额轰炸。

### 3.3 Python 编码底线

- **全链路 Async**：路由、工具、IO 全部 `async`，严禁在 `async` 函数内调同步阻塞 IO（如 `requests`、阻塞 DB 驱动）。
- **类型与异常**：公开函数/接口/Pydantic 契约一律写类型注解；只捕获能处理的异常，**严禁裸 `except:` 或吞异常返 `None` 伪装成功**。
- **可读性红线**：禁止单字母或过度简化变量名（循环索引 `i/j/k` 除外）；核心业务链路（pipeline 各关卡、决策/生成/写库）每步附简短中文行内注释说明业务意图；文件头写清职责、"本模块不负责什么"及已知坑；工具只用 `ruff`（不引入 black/isort/flake8）。

---

## 4. 双模型开发工作流（Antigravity + Codex · 0 + 7 步）

> 全流程以 **Antigravity (Gemini)** 为唯一对人窗口与总管，**Codex CLI (GPT)** 为后台专才，通过 `codex-collab` 封装脚本 `C:\Users\dwc12\.gemini\config\skills\codex-collab\scripts\codex_bridge.py` 协同执行。

### 4.0 协作定位与调用铁律

1. **严禁裸拼 `codex exec`**：一律走 `codex_bridge.py` 5 种锁定模式（`plan-review` / `code` / `e2e` / `review` / `resume`），长中文施工单优先写 UTF-8 临时文件用 `--prompt-file` 传入。
2. **Monorepo 路径铁律（QuantaBot 必守）**：因 `QuantaBot/` 共用根仓 `.git`，调用 `codex_bridge.py` 时 **`--cwd` 必须传 `D:\QuantaCommunity`**，`--allow` 白名单必须带 `QuantaBot/` 前缀（如 `--allow "QuantaBot/src/quanta_bot/pipeline/"`），确保脚本的 Git 基线快照、越界硬拦截（退出码 `2`）与老测试防改保护（退出码 `3`）准确生效，且彻底隔离 `demo0/` 等兄弟目录。从根仓派 Codex 跑 `uv` 校验时统一用 **`uv --directory QuantaBot run ...`**（避免在根仓找不到 `pyproject.toml`）；`review --auto-diff` 必加 **`--diff-scope "QuantaBot/"`** 过滤兄弟目录改动。
3. **绝不套娃**：Codex 本身已是外部子 Agent，禁止在施工单中要求 Codex 内部再派生子 Agent；AGY 默认单干，仅跨十几个模块大摸底时派只读探索子 Agent。
4. **先拍板再写代码**：除只读 `plan-review` / `review` 外，未获用户确认前严禁派发 `code` 写入任务。

### 4.1 阶段一：快速摸底与 S / M / L 分级（含动态升档）

- **先扫再定级（AGY 负责，不派 Codex）**：一眼 S 级直接改；拿不准 M/L 时先花十几秒扫代码，只摸 3 件事——动哪些文件/契约、有哪些现成封装可复用、有何不可踩的约束，然后报预判级别。
- **S 级（纯 AGY）**：1～2 文件、几十行内、不动契约/存储/控制面/Prompt 核心规则 → 跳过阶段二、三、六，AGY 直接改完跑 L1 快测交付。
- **M 级（轻量双模型）**：沿现有套路的常规优化/功能（不动主站契约、不动 Qdrant/Redis/MQ 结构、不碰安全/并发红线）→ 顺口确认 1～2 模糊点 → 聊天列 **4 行规格**（跳过 `plan-review`）→ 分工编码 → 分层验证 + `review`。
- **L 级（全套拉满）**：满足**任一条**即进——① 动主站接口契约、Qdrant 集合/Schema、Redis 键结构、MQ 消息体或缓存架构；② 重构核心管线（上下文压缩、记忆/Markdown 检索、评测门禁体系等）或状态机；③ 碰审核/防泄漏/幂等/熔断/成本/kill switch 等安全与横切红线，或需求模糊待拍板。
- **动态升档**：施工途中一旦发现实际改动踩中更高档红线，立即暂停受影响部分，自动升档回到对应评审节点。

### 4.2 阶段二 & 三：需求对齐、方案落盘与双审

- **先读代码再反问**：S 级跳过；M 级有模糊点顺口确认（附推荐项）；L 级启用 **`grill-me`** 反向提问（只问范围、业务规则、异常取舍与验收标准，附选项和建议，低风险细节交 AI 自定）。
- **规格载体与防漂移**：
  - **M 级**：对话列 **4 行规格**（目标、改动范围、验收点、验证命令），派给 Codex `code` / `review` 时写入临时 `--spec-file` 原文传过去。
  - **L 级**：落盘单文件 `docs/plans/<YYYY-MM-DD>-<任务>.md`（仅跨多天超大需求才拆 `tasks.md` 并强制每步挂 `[AC-x]` 与 AC 覆盖对照），固定 6 块：
    - **上半部（人话版，给人审，禁堆类名伪代码）**：① 做什么 & 明确不做什么（Non-Goals）；② 行为变化与未决取舍；③ 编号验收标准（`AC-1`、`AC-2`…）。
    - **下半部（施工版，给机审 + Codex 干）**：④ 契约/存储/数据变更（改存量 Qdrant/Redis/SQLite 须写清兼容、迁移或回滚）；⑤ 文件白名单、禁动目录与复用清单；⑥ 分步施工与验证（每步挂 `[AC-x]`）。
- **先机审排雷 → 再人拍板（L 级）**：
  1. AGY 写完后先调 `codex_bridge.py plan-review`（`Astra · medium` + `read-only`）审 1～2 轮技术漏洞；
  2. AGY 吸收成立问题、滤掉过度防御；
  3. 交人按 4 条标准拍板（说人话、范围写死、取舍摊明、验收可核对）。途中规格有变，必须先改规格文件再同步任务与测试预期。

### 4.3 阶段四：分工编码、档位与 2 轮熔断

- **分工与共享文件归属**：
  - **AGY (Gemini)**：摸底规划、小改、修 Review 小问题、共享契约与配置（`ports.py` / `settings.py` / `composition.py` / `pyproject.toml` / `uv.lock` / `docker/`）、Prompt 调整、装依赖、联网、`git push` 与总控收口。
  - **Codex (`Sol`)**：接口已定死的成块后端实现、检索/压缩算法、评测脚本与新增单测。同一功能的关联文件**合并为 1 次 `code` 派工**，严禁拆碎反复冷启动。
- **模型档位**：`code` 默认 **`Sol · medium`**；复杂并发/状态机/核心记忆检索加 `--effort high`；极少数疑难攻关再加 `--use-astra`。
- **按需启用**：**TDD** 仅用于修 Bug 和复杂业务规则/横切状态机（确认红灯是业务断言失败，而非环境报错）；**Git Worktree** 仅在并行开发或高风险大重构时开。
- **白名单硬查、续接与熔断**：
  - `code` 必传 `--spec-file` 与 `--allow`；若脚本返回退出码 `2`（越界改白名单外文件）或 `3`（未经批准改已有老测试），**立即拦交付并向用户汇报**。
  - 同任务返工用 `codex_bridge.py resume --session-id <id>` 续接（续接前核对工作区与最新规格，继续传 `--allow`）；遇越界/歧义立即停工。
  - 同一问题返工 **2 轮未收敛直接熔断** → 破局三步：① 禁改代码，用人话讲清病根让用户核方向；② 疑难模块做 Gemini + `Astra` 双强会诊达共识再改；③ 实在不稳果断砍掉或曲线实现。

### 4.4 阶段五：分层验证与防假绿灯（4 道锁）

- **3 层按需触发**：L1 快测（S/M/L 必跑）→ L2 真实依赖集成（动主站接口/Redis/Qdrant/MQ 时跑）→ L3 Persona/红队评测（动 Prompt/策略/检索/记忆/审核时跑）。若后续涉及前端页面联调，由 AGY 启好服务后调 `codex_bridge.py e2e`（`Sol`）跑无头浏览器 E2E。
- **日志复用与复验边界**：仅**同一代码状态、同一环境**的局部测试日志可复用；一旦合流代码、改契约或修了审查问题，必须重跑受影响的检查。
- **防假绿灯 4 道锁**：① 测试对照当前验收规格（`AC-x`）写，**严禁擅自删改老测试**；② 禁用模糊水断言，核心逻辑必测正常 + 失败/降级边界（禁 mock 掉审核/幂等伪装通过）；③ 跑完必须附**人话 `AC` 测试对照清单**，明确区分「单测/假实现通过」与「真栈/付费评测实测」；④ 审查必先核查测试 Diff。
- **隔离与性能**：集成与评测严禁污染生产/开发共享数据；遇慢链路或高耗时，用 trace 耗时统计、压测或 profiling 定位，不靠猜。

### 4.5 阶段六：提交前跨模型终审（S 跳过，M / L 必过）

- **干净新会话 + `read-only`**：调 `codex_bridge.py review --cwd "D:\QuantaCommunity" --spec-file <规格> --test-log <最新日志> --auto-diff --diff-scope "QuantaBot/"`（仅打包 `QuantaBot/` 改动，隔离兄弟目录；仍须确认 `QuantaBot/` 内无任务外脏改动）。默认 **`Sol · high`**；碰审核/防泄漏/幂等/熔断/并发/主站写库契约加 `--high-risk` 升 **`Sol · xhigh`**。
- **问题分级**：**拦提交（必修）**仅限算错/丢数据、越权/泄密、并发竞态、破坏旧功能——须给可复现结果或可核查的代码冲突路径与触发条件；风格、命名、注释、无依据极端假设归入建议项不拦路。
- **2 轮阻塞与核实**：最多审 2 轮（第 2 轮仅复核高危项修复）；仍有高危项或关键验收缺证据时**保持阻塞交人拍板**；对 Codex 意见先核实真假再改，不盲从；修完必须重跑受影响验证。

### 4.6 阶段七：收尾交付、Git 约定与长期治理

- **交付核对（AGY）**：核对完整待提交文件（含未跟踪文件）无越界、无调试日志/密钥；对话用 **4 句话汇报**（改了啥、验了啥、审出啥怎么修、有无遗留）。
- **Git 约定**：在 `D:\QuantaCommunity` 执行；分支模型 `main` + `feat/<模块>-<短名>` / `fix/<现象>`（生命期 ≤3 天）；提交遵循 Conventional Commits（横切保障改动注明影响面）；**未经人确认不 `push`**。
- **踩坑沉淀优先级（防本文件膨胀）**：① 优先写类型检查 / 单测 / eval 回归用例自动拦住 → ② 其次改封装或接口让错法写不出 → ③ 实在拦不住才补 1～2 句进本文件（已有自动检查守住即删文字）。
- **清理与 Maintain**：临时方案交付后归档至 `docs/plans/archive/` 或删除（长期有效业务约束留进测试、代码注释或 `docs/技术选型.md`）；真实故障或评测违规按需在 `总计划.md` 回写现象/根因/修复 commit 并补回归用例；感觉加功能变费劲或死代码增多时做集中大扫除。
