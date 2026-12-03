"""pipeline/ports —— pipeline 消费的端口（协议）定义。

职责：ReplyWriter（写库）端口；M2 增 CommentTreeFetcher（评论树/帖子详情）；
      M3 增 Summarizer（远区摘要——LLMSummarizer 实现在 pipeline/context.py）。
边界：crosscutting 消费的端口在 crosscutting/ports.py（分层归属，勿混——AGENTS.md §4.1）；
      本文件零实现，infra 提供实现、composition 注入。
"""

from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from quanta_bot.crosscutting.ports import Decision, TruncationRecord
from quanta_bot.pipeline.generation import GeneratedReply
from quanta_bot.pipeline.trigger import TriggerEvent


class LLMResult(BaseModel):
    """LLM 调用结果（usage 供成本折算与 trace 上报）。"""

    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    # 旧的内存 fake/测试调用方只提供 token 数时沿用“已知”语义；真实客户端缺失 usage 会显式置 False。
    usage_complete: bool = True


class LLMClientError(Exception):
    """LLM 调用失败，可携带 usage 与能力校验标记；管线 failed 分支捕获此类型。"""

    def __init__(
        self,
        message: str,
        *,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        usage_complete: bool = False,
        validation_failed: bool = False,
    ) -> None:
        super().__init__(message)
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.usage_complete = usage_complete
        self.validation_failed = validation_failed


class CommentFetchError(Exception):
    """评论树/楼层拉取失败（HTTPCommentTreeFetcher 统一包装——管线 failed 分支捕获类型）。

    2026-09-17 review I-1：fetch 异常原本裸逃 _execute（httpx.HTTPError/MainServiceError
    均非捕获类型），击穿 run() 单出口——无 RunTrace、无 mode 归因，落 consumer 兜底丢观测。
    """


class LLMClient(Protocol):
    """LLM 端口（infra 提供 DeepSeekClient/FakeLLM 实现，composition 注入）。

    json_mode=True 请求 JSON 结构化输出（决策层/摘要等轻量调用）；
    max_tokens 限制输出上限（轻量调用的成本闸）；temperature 可选控制评测确定性。
    """

    async def complete(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResult:
        """按 system+user 双消息生成回复（OpenAI 兼容形态；M3 起由人格层组装 prompt）。"""
        ...


class PostSummary(BaseModel):
    """[C-2① 联调校准点] 帖子主楼摘要（响应外壳由 MainServiceClient 剥壳）。"""

    model_config = ConfigDict(populate_by_name=True)

    post_id: int = Field(alias="postId")
    author_user_id: int = Field(alias="userId")
    title: str = ""
    content: str
    images: tuple[str, ...] = Field(default=(), alias="images")
    content_type: int | None = Field(default=None, alias="contentType")
    create_time: str = Field(default="", alias="createTime")

    @field_validator("title", "create_time", mode="before")
    @classmethod
    def _coerce_nullable_str(cls, value: object) -> str:
        return "" if value is None else str(value)

    @field_validator("images", mode="before")
    @classmethod
    def _coerce_nullable_images(cls, value: object) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, (list, tuple)):
            return tuple(str(item) for item in value if item is not None)
        return ()


class PostContextSnapshot(BaseModel):
    """新帖现场探测快照（对齐 demo0 GET /bot/comment/post-context）。"""

    model_config = ConfigDict(populate_by_name=True)

    post: PostSummary
    human_reply_count: int = Field(default=0, alias="humanReplyCount")
    bot_reply_count: int = Field(default=0, alias="botReplyCount")
    has_mention_comment: bool = Field(default=False, alias="hasMentionComment")
    bot_ever_replied: bool = Field(default=False, alias="botEverReplied")


class PostContextFetcher(Protocol):
    """新帖冷场/点名/历史防重现场探测端口。"""

    async def fetch_post_context(self, post_id: int) -> PostContextSnapshot | None: ...


class AnswerSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    answer_id: int = Field(alias="answerId")
    question_id: int = Field(alias="questionId")
    user_id: int = Field(alias="userId")
    content: str


class CommentNode(BaseModel):
    """[C-2① 联调校准点] 评论节点（chain/history 共用；is_ai 为客户端本地标记）。"""

    model_config = ConfigDict(populate_by_name=True)

    comment_id: int = Field(alias="commentId")
    parent_id: int | None = Field(default=None, alias="parentId")
    reply_comment_id: int | None = Field(default=None, alias="replyCommentId")
    user_id: int = Field(alias="userId")
    content: str
    images: tuple[str, ...] = Field(default=(), alias="images")
    create_time: str = Field(default="", alias="createTime")
    is_ai: bool = Field(default=False, description="客户端按 user_id==bot_user_id 本地标记")


class PostThread(BaseModel):
    """主帖、当前回答和触发评论的可见回复链。"""

    post: PostSummary
    answer: AnswerSummary | None = None
    chain: tuple[CommentNode, ...] = ()
    bot_history: tuple[CommentNode, ...] = ()


class CommentTreeFetcher(Protocol):
    """评论树/帖子详情端口（C-2；不可降级依赖——真实现可用前不可上线，技术选型 §5.5①）。"""

    async def fetch_context(self, event: TriggerEvent) -> PostThread:
        """拉取组装上下文所需线程（主帖、当前回答和可见回复链）。"""
        ...

    async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
        """C-2② 全量楼层（分页拉满 total——近远区分区与远区摘要的数据源）。"""
        ...


class Summarizer(Protocol):
    """远区/深链摘要端口（M3：LLMSummarizer 实现在 pipeline/context.py，测试可注入 fake）。"""

    async def summarize(self, floors: Sequence[CommentNode]) -> str:
        """把远区楼层压缩为五项清单摘要（话题/结论/争执/未答提问/关键事实）。"""
        ...

    async def summarize_chain(
        self, comments: Sequence[CommentNode], *, max_chars: int = 1_500
    ) -> str:
        """把同链更早上文压缩为两段式摘要（各方观点与争议 / 已确认的事实与待解决的问题）。"""
        ...


class RunTrace(BaseModel):
    """一次管线 run 的观测轨迹（SQLite 决策明细的观测侧伴生——Langfuse trace 载体）。

    契约：字段与 DecisionLogEntry 决策口径一致（诚实统计），额外带生成细节与成本。
    """

    comment_id: int = 0
    post_id: int
    user_id: int | None = None
    entry_kind: Literal["comment", "post"] = "comment"
    trace_id: str | None = None
    event_id: str | None = None
    langfuse_trace_id: str | None = None
    source: str = "runtime"
    trigger_content: str
    decision: Decision
    mode: str | None = None
    reason: str
    context_text: str | None = None
    generated_content: str | None = None
    model_name: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_prompt_tokens: int | None = None
    total_completion_tokens: int | None = None
    all_llm_usage_complete: bool | None = None
    generation_usage_complete: bool | None = None  # M5：usage 是否覆盖本 run 的全部生成调用
    generation_validation_failed: bool = False  # M5：格式/空输出能力失败，不应按基础设施重试
    cost_li: int | None = None
    daily_cost_li_after: int | None = None
    error: str | None = None
    # M3 扩展（观测对质与归因；SQLite 明细不扩列——truncations 只进 Langfuse trace）
    truncations: tuple[TruncationRecord, ...] = ()  # 上下文截断留痕（通道/砍了什么/为什么）
    persona_version: str | None = None  # 人格版本指纹（归因人格变更对回复的影响）
    retrieval_degraded: bool = False
    retrieval_degrade_reason: str | None = None
    knowledge_source_ids: tuple[str, ...] = ()
    leak_hits: tuple[str, ...] = ()  # 输出泄漏扫描命中类别（写库前替换后的留痕）
    memory_degraded: bool = False  # 知识索引查询失败或熔断，沿用原观测字段
    cost_tier: str | None = None  # M5：本次 run 的成本档位（分档生效决策日志可查）
    light_model_used: bool = False  # M5：生成是否走了轻模型（吃紧档切换留痕）
    duration_ms: int | None = None  # 管线处理到终态的耗时
    stage_ms: dict[str, int] = Field(default_factory=dict)
    # 评测链路隔离元数据（默认 None；仅 --report-langfuse 评测模式写入）
    eval_run_id: str | None = None
    eval_layer: str | None = None
    eval_case_id: str | None = None
    eval_run_number: int | None = None
    eval_attempt: int | None = None


ObservationKind = Literal["span", "generation", "retriever", "tool", "guardrail"]


@dataclass(frozen=True)
class RunTraceStart:
    """开启一次实时管线根观测的初始元数据（运行起点即绑定用户/会话/环境/入口）。"""

    post_id: int
    comment_id: int = 0
    user_id: int | None = None
    entry_kind: Literal["comment", "post"] = "comment"
    trace_id: str | None = None
    event_id: str | None = None
    trigger_content: str = ""
    persona_version: str | None = None
    source: str = "runtime"
    eval_run_id: str | None = None
    eval_layer: str | None = None
    eval_case_id: str | None = None
    eval_run_number: int | None = None
    eval_attempt: int | None = None


@dataclass(frozen=True)
class LLMCallRecord:
    """单次实际 LLM complete() 调用计量（绝不重复累加外层聚合异常）。"""

    stage: str
    model_name: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    usage_complete: bool
    cost_li: int | None = None
    error: str | None = None


@dataclass
class RunUsageCollector:
    """单次 run 独有的 LLM 用量收集器（经 ContextVar 在同 run 并发子任务间共享、跨 run 彻底隔离）。"""

    calls: list[LLMCallRecord] = field(default_factory=list)
    default_input_price_per_mtok: float = 12.0
    default_output_price_per_mtok: float = 24.0

    def add(self, call: LLMCallRecord) -> None:
        self.calls.append(call)

    @property
    def total_prompt_tokens(self) -> int:
        return sum(call.prompt_tokens for call in self.calls if call.prompt_tokens is not None)

    @property
    def total_completion_tokens(self) -> int:
        return sum(
            call.completion_tokens for call in self.calls if call.completion_tokens is not None
        )

    @property
    def all_complete(self) -> bool:
        return all(
            call.usage_complete
            and call.prompt_tokens is not None
            and call.completion_tokens is not None
            for call in self.calls
        )


@runtime_checkable
class StepRecorder(Protocol):
    """单个观测节点（span / generation / retriever / tool / guardrail）的记录句柄。"""

    def update(
        self,
        *,
        output: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
        usage_details: dict[str, int] | None = None,
        cost_li: int | None = None,
        level: Literal["DEBUG", "DEFAULT", "WARNING", "ERROR"] | None = None,
        status_message: str | None = None,
    ) -> None: ...

    def start_child(
        self,
        name: str,
        *,
        as_type: ObservationKind = "span",
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
    ) -> "StepRecorder": ...

    def end(self) -> None: ...


@runtime_checkable
class RunTraceSession(Protocol):
    """一次管线 run 的实时追踪会话（根协程持有，子阶段通过显式父句柄建树）。"""

    @property
    def langfuse_trace_id(self) -> str | None: ...

    def start_step(
        self,
        name: str,
        *,
        as_type: ObservationKind = "span",
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
        parent: StepRecorder | None = None,
    ) -> StepRecorder: ...

    def finish(self, trace: RunTrace) -> None: ...


@runtime_checkable
class SupportsLiveTracing(Protocol):
    """支持实时多节点瀑布图的 tracer 扩展协议；仅实现 record() 的旧 tracer 自动降级兼容。"""

    def start_run(self, start: RunTraceStart) -> AbstractContextManager[RunTraceSession]: ...


class _NoopStepRecorder:
    """无实时会话时的零开销空句柄。"""

    def update(
        self,
        *,
        output: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
        usage_details: dict[str, int] | None = None,
        cost_li: int | None = None,
        level: Literal["DEBUG", "DEFAULT", "WARNING", "ERROR"] | None = None,
        status_message: str | None = None,
    ) -> None:
        return None

    def start_child(
        self,
        name: str,
        *,
        as_type: ObservationKind = "span",
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
    ) -> StepRecorder:
        return self

    def end(self) -> None:
        return None


_NOOP_STEP = _NoopStepRecorder()
_usage_collector_var: ContextVar[RunUsageCollector | None] = ContextVar(
    "quanta_usage_collector", default=None
)
_trace_session_var: ContextVar[RunTraceSession | None] = ContextVar(
    "quanta_trace_session", default=None
)
_active_step_var: ContextVar[StepRecorder | None] = ContextVar("quanta_active_step", default=None)


@contextmanager
def usage_collection_scope(
    *,
    input_price_per_mtok: float = 12.0,
    output_price_per_mtok: float = 24.0,
) -> Iterator[RunUsageCollector]:
    """为当前 run 安装独立的隐形/全链路 LLM 用量收集器。"""
    collector = RunUsageCollector(
        default_input_price_per_mtok=input_price_per_mtok,
        default_output_price_per_mtok=output_price_per_mtok,
    )
    token = _usage_collector_var.set(collector)
    try:
        yield collector
    finally:
        _usage_collector_var.reset(token)


def current_usage_collector() -> RunUsageCollector | None:
    return _usage_collector_var.get()


@contextmanager
def trace_session_scope(session: RunTraceSession | None) -> Iterator[None]:
    """绑定当前 run 的实时追踪会话；退出时恢复原值。"""
    token = _trace_session_var.set(session)
    step_token = _active_step_var.set(None)
    try:
        yield
    finally:
        _active_step_var.reset(step_token)
        _trace_session_var.reset(token)


def current_trace_session() -> RunTraceSession | None:
    return _trace_session_var.get()


def current_step_recorder() -> StepRecorder | None:
    return _active_step_var.get()


@contextmanager
def step_recorder_scope(step: StepRecorder | None) -> Iterator[StepRecorder]:
    """在当前协程任务中安装活跃父节点句柄，供下层 LLM/检索调用挂接真实父子关系。"""
    effective = step if step is not None else _NOOP_STEP
    token = _active_step_var.set(step)
    try:
        yield effective
    finally:
        _active_step_var.reset(token)


def _estimate_li_for_call(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    input_price_per_mtok: float,
    output_price_per_mtok: float,
) -> int | None:
    if prompt_tokens is None or completion_tokens is None:
        return None
    raw_li = (
        prompt_tokens * input_price_per_mtok + completion_tokens * output_price_per_mtok
    ) / 1_000.0
    return int(round(raw_li))


def record_llm_call(
    *,
    stage: str,
    model_name: str | None,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    usage_complete: bool,
    input_price_per_mtok: float | None = None,
    output_price_per_mtok: float | None = None,
    error: str | None = None,
) -> int | None:
    """把单次实际 complete() 写入当前 run 收集器，返回该次估算厘值（不修改 Redis/SQLite）。"""
    collector = _usage_collector_var.get()
    in_price = (
        input_price_per_mtok
        if input_price_per_mtok is not None
        else (collector.default_input_price_per_mtok if collector is not None else 12.0)
    )
    out_price = (
        output_price_per_mtok
        if output_price_per_mtok is not None
        else (collector.default_output_price_per_mtok if collector is not None else 24.0)
    )
    cost_li = _estimate_li_for_call(prompt_tokens, completion_tokens, in_price, out_price)
    if collector is not None:
        collector.add(
            LLMCallRecord(
                stage=stage,
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                usage_complete=usage_complete,
                cost_li=cost_li,
                error=error,
            )
        )
    return cost_li


async def observe_llm_complete(
    llm: "LLMClient",
    system: str,
    user: str,
    *,
    stage: str,
    json_mode: bool = False,
    max_tokens: int | None = None,
    temperature: float | None = None,
    input_price_per_mtok: float | None = None,
    output_price_per_mtok: float | None = None,
    metadata: dict[str, Any] | None = None,
) -> LLMResult:
    """唯一叶子 LLM 计量入口：每次实际 complete() 仅记一次 generation 观测与一次用量。

    业务异常（含 LLMClientError）原样抛出，绝不被观测容错吞掉；仅观测句柄调用受保护。
    """
    model_name = getattr(llm, "model_name", None)
    session = _trace_session_var.get()
    parent_step = _active_step_var.get()
    leaf: StepRecorder | None = None
    if session is not None:
        try:
            leaf = session.start_step(
                stage,
                as_type="generation",
                input={"system_chars": len(system), "user": user[:1500]},
                metadata={**(metadata or {}), "json_mode": json_mode, "max_tokens": max_tokens},
                model=model_name,
                parent=parent_step,
            )
        except Exception:
            leaf = None

    call_kwargs: dict[str, Any] = {}
    if json_mode:
        call_kwargs["json_mode"] = True
    if max_tokens is not None:
        call_kwargs["max_tokens"] = max_tokens
    if temperature is not None:
        call_kwargs["temperature"] = temperature

    try:
        result = await llm.complete(system, user, **call_kwargs)
    except LLMClientError as exc:
        cost_li = record_llm_call(
            stage=stage,
            model_name=model_name,
            prompt_tokens=exc.prompt_tokens,
            completion_tokens=exc.completion_tokens,
            usage_complete=exc.usage_complete,
            input_price_per_mtok=input_price_per_mtok,
            output_price_per_mtok=output_price_per_mtok,
            error=str(exc),
        )
        if leaf is not None:
            usage_details = (
                {"input": exc.prompt_tokens, "output": exc.completion_tokens}
                if exc.prompt_tokens is not None and exc.completion_tokens is not None
                else None
            )
            try:
                leaf.update(
                    metadata={
                        "usage_complete": exc.usage_complete,
                        "validation_failed": exc.validation_failed,
                    },
                    model=model_name,
                    usage_details=usage_details,
                    cost_li=cost_li,
                    level="ERROR",
                    status_message=str(exc)[:300],
                )
            except Exception:
                pass
            finally:
                try:
                    leaf.end()
                except Exception:
                    pass
        raise
    except BaseException as exc:
        # 普通异常与 asyncio.timeout/CancelledError 均须如实记 usage_complete=False 并关闭叶子观测。
        record_llm_call(
            stage=stage,
            model_name=model_name,
            prompt_tokens=None,
            completion_tokens=None,
            usage_complete=False,
            input_price_per_mtok=input_price_per_mtok,
            output_price_per_mtok=output_price_per_mtok,
            error=f"{type(exc).__name__}: {exc}",
        )
        if leaf is not None:
            try:
                leaf.update(
                    metadata={
                        "usage_complete": False,
                        "cancelled": type(exc).__name__ == "CancelledError",
                    },
                    model=model_name,
                    level="ERROR",
                    status_message=f"{type(exc).__name__}: {exc}"[:300],
                )
            except Exception:
                pass
            finally:
                try:
                    leaf.end()
                except Exception:
                    pass
        raise

    cost_li = record_llm_call(
        stage=stage,
        model_name=model_name,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        usage_complete=result.usage_complete,
        input_price_per_mtok=input_price_per_mtok,
        output_price_per_mtok=output_price_per_mtok,
    )
    if leaf is not None:
        try:
            leaf.update(
                output=result.content[:2000],
                metadata={"usage_complete": result.usage_complete},
                model=model_name,
                usage_details={
                    "input": result.prompt_tokens,
                    "output": result.completion_tokens,
                },
                cost_li=cost_li,
            )
        except Exception:
            pass
        finally:
            try:
                leaf.end()
            except Exception:
                pass
    return result


class RunTracer(Protocol):
    """run 轨迹上报端口（实现方必须内部兜底——观测故障不得影响业务，允许 WARNING 留痕）。"""

    async def record(self, trace: RunTrace) -> None:
        """上报一条 run 轨迹（不抛异常是本端口的硬契约）。"""
        ...


KnowledgeKind = Literal["ANSWER", "POLICY"]


class KnowledgeCandidate(BaseModel):
    """Only the source identity and indexed version cross the search boundary."""

    model_config = ConfigDict(populate_by_name=True)

    doc_kind: KnowledgeKind = Field(alias="docKind")
    doc_id: str = Field(alias="docId", min_length=1, max_length=64)
    source_version: str = Field(alias="sourceVersion", min_length=1)

    @property
    def key(self) -> tuple[KnowledgeKind, str]:
        return self.doc_kind, self.doc_id


class KnowledgeDocument(KnowledgeCandidate):
    """Current source document from the main service."""

    source_id: int = Field(default=0, alias="sourceId")
    content_id: int | None = Field(default=None, alias="contentId")
    answer_id: int | None = Field(default=None, alias="answerId")
    title: str
    content: str
    question_content: str | None = Field(default=None, alias="questionContent")
    create_time: str | None = Field(default=None, alias="createTime")
    update_time: str | None = Field(default=None, alias="updateTime")
    valid_from: date | None = Field(default=None, alias="validFrom")
    valid_until: date | None = Field(default=None, alias="validUntil")
    scope: str | None = None
    source_url: str | None = Field(default=None, alias="sourceUrl")
    topics: tuple[str, ...] = Field(default=())
    aliases: tuple[str, ...] = Field(default=())
    score: float | None = Field(
        default=None,
        validation_alias=AliasChoices("fusionScore", "score"),
    )
    validity_invalid: bool = Field(default=False, alias="validityInvalid")

    @field_validator("valid_from", "valid_until", mode="before")
    @classmethod
    def _coerce_date_value(cls, value: object) -> object:
        """兼容 ISO 日期字符串及 Jackson LocalDate 数组 [yyyy, M, d]。"""
        if isinstance(value, (list, tuple)) and len(value) >= 3:
            return date(int(value[0]), int(value[1]), int(value[2]))
        return value

    @field_validator("validity_invalid", mode="before")
    @classmethod
    def _coerce_validity_invalid(cls, value: object) -> bool:
        return bool(value) if value is not None else False

    @field_validator("topics", "aliases", mode="before")
    @classmethod
    def _coerce_str_tuple(cls, value: object) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, str):
            return (value,) if value.strip() else ()
        if isinstance(value, (list, tuple)):
            return tuple(str(item).strip() for item in value if str(item).strip())
        return ()


class PolicyLookupResult(BaseModel):
    """政策路分层 Markdown 定向导航结果（最多 2 轮封顶）。"""

    documents: tuple[KnowledgeDocument, ...] = ()
    rounds_used: int = 0
    timed_out: bool = False
    exhausted: bool = False
    generation: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    usage_complete: bool = True


class PolicyNavigator(Protocol):
    """政策路类 Skill 目录导航端口（INDEX.md → topics → docs，最多 2 轮）。"""

    async def lookup_policies(
        self,
        query: str,
        *,
        evidence_terms: Sequence[str] = (),
        max_rounds: int = 2,
        timeout_seconds: float = 8.0,
    ) -> PolicyLookupResult: ...


class ExperienceRetriever(Protocol):
    """经验路主站已采纳回答双路检索端口（复用 MainServiceClient 长连接）。"""

    async def search_experiences(
        self,
        query: str,
        *,
        limit: int = 3,
        exclude_post_id: int | None = None,
    ) -> tuple[KnowledgeDocument, ...]: ...


class SubmissionStatus(BaseModel):
    """主站 GET /submission/status 返回状态（用于超时后幂等恢复与冷却判断）。"""

    model_config = ConfigDict(populate_by_name=True)

    status: str = ""
    scene: str | None = None
    token: str | None = None
    committed: bool = False


class SubmissionStatusChecker(Protocol):
    """查询主站提交幂等状态端口。"""

    async def query_submission_status(
        self, scene: str, idempotency_key: str
    ) -> SubmissionStatus | None: ...


class KnowledgeRetriever(Protocol):
    async def retrieve_candidates(
        self,
        query: str,
        limit: int,
    ) -> tuple[KnowledgeCandidate, ...]: ...


class KnowledgeResolver(Protocol):
    async def resolve_knowledge(
        self,
        candidates: Sequence[KnowledgeCandidate],
    ) -> tuple[KnowledgeDocument, ...]: ...


class RetrievedFragment(BaseModel):
    """检索片段（C-2 演化 RAG；Task 13 落地，pipeline 层把片段渲染为文本行入 assemble）。"""

    content: str
    source: str
    score: float = 0.0
    doc_kind: Literal["POLICY", "POST", "ANSWER"] = "POST"


class Retriever(Protocol):
    """检索端口（场景 6 RAG 链路；未配置时管线记录 retrieval_degraded 走降级，不阻塞回复）。"""

    async def retrieve(
        self,
        query: str,
        limit: int = 3,
        doc_kind: Literal["POLICY", "POST", "ANSWER"] | None = None,
    ) -> tuple[RetrievedFragment, ...]:
        """按语义相似度召回片段（limit 控制上限；doc_kind 可过滤文档类别，None=全类）。"""
        ...


class ReplyWriter(Protocol):
    """写库端口（红线 §0.5：真实现必须走主服务写库入口，禁止直连数据库）。"""

    async def write_reply(self, reply: GeneratedReply) -> None:
        """把生成回复落库（fake：内存记录；M2：主服务 HTTP 写库）。"""
        ...


class ReplyWriteError(Exception):
    """写库端口失败（真客户端 HTTP 错误 / P0-5 未接入占位抛出；管线 failed 分支捕获类型）。"""
