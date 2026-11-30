"""pipeline/ports —— pipeline 消费的端口（协议）定义。

职责：ReplyWriter（写库）端口；M2 增 CommentTreeFetcher（评论树/帖子详情）；
      M3 增 Summarizer（远区摘要——LLMSummarizer 实现在 pipeline/context.py）。
边界：crosscutting 消费的端口在 crosscutting/ports.py（分层归属，勿混——AGENTS.md §4.1）；
      本文件零实现，infra 提供实现、composition 注入。
"""

from collections.abc import Sequence
from datetime import date
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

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

    comment_id: int
    post_id: int
    trace_id: str | None = None
    event_id: str | None = None
    trigger_content: str
    decision: Decision
    mode: str | None = None
    reason: str
    context_text: str | None = None
    generated_content: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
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
