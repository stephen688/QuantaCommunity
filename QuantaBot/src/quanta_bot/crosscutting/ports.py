"""crosscutting/ports —— 横切层消费的端口（协议）定义。

职责：定义 KeyValueStore（幂等/开关/成本键的存储语义）与 DecisionAudit（决策日志）端口，
      供 crosscutting 与 pipeline（正向 import）依赖；infra 提供实现，composition 装配注入。
      另含 TruncationRecord（上下文截断留痕契约——pipeline 与 memory 共用，故放最底层端口文件）。
边界：本文件只含协议与端口数据类型，零实现（crosscutting 不 import infra，AGENTS.md §4.1）。
      pipeline 消费的端口（写库/评论树）在 pipeline/ports.py，勿混放。
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

# 决策结果枚举（诚实口径：为什么回/为什么没回同样完整，PRD F6）
Decision = Literal[
    "replied",  # 已回复（走完生成+写库）
    "skipped_not_mentioned",  # 未命中 @，链路未进入
    "skipped_idempotent",  # 重复投递，幂等拦截
    "skipped_killswitch",  # kill switch 置位，链路短路不回（G5 止血）
    "skipped_low_value",  # 硬规则低价值拦截（零成本前置：超短/纯符号/刷屏/纯链接/黑词，未进 LLM）
    "skipped_image_heavy",  # 新帖纯晒图/图多字少，零成本跳过（防看不见图已读乱回）
    "skipped_cost_tight",  # 新帖在成本吃紧档主动让位给被动 @框框，零成本跳过
    "skipped_post_cooldown",  # 生活区新帖触发 24h 单人冷却，零成本跳过
    "skipped_human_replied",  # 冷场窗口内已有真人回复，主动退让静默
    "skipped_post_has_mention",  # 帖下已有人 @框框，新帖入口避让给评论入口
    "skipped_no_evidence",  # 新帖需要查证/校规但无有效证据（或复核失败），绝不主动占一楼说不知道
    "skipped_decision",  # LLM 决策判不值得回（一车四用轻量调用后静默跳过）
    "rejected_moderation",  # 规则预检拦截（红线：违规不出）
    "failed",  # 链路异常（静默不回，决策日志留痕）
    "failed_breaker",  # M5：LLM 熔断 open，静默不回（连续失败≥阈值）
    "skipped_cost_exhausted",  # M5：当日成本枯竭，规则兜底不调模型
    "skipped_graylist",  # M5：灰度名单未放行
    "skipped_rate_limit",  # M5：尝试配额已耗尽
]

# 无条件不进入最终生成阶段的决策集合（report_metrics 与 reconcile_cost 共用；不含条件判定的 skipped_no_evidence）
NO_GENERATION_DECISIONS: frozenset[str] = frozenset(
    {
        "skipped_not_mentioned",
        "skipped_idempotent",
        "skipped_killswitch",
        "skipped_graylist",
        "skipped_rate_limit",
        "skipped_low_value",
        "skipped_image_heavy",
        "skipped_cost_tight",
        "skipped_post_cooldown",
        "skipped_human_replied",
        "skipped_post_has_mention",
        "skipped_decision",
        "rejected_moderation",
        "failed_breaker",
        "skipped_cost_exhausted",
    }
)


def is_zero_token_no_evidence(
    decision: str,
    tokens_in: object | None,
    tokens_out: object | None,
) -> bool:
    """新帖在生成前因无证据短路（显式记录生成侧 tokens 均为 0）时无生成费；缺失或非零按 fail-closed 处理。"""
    if decision != "skipped_no_evidence":
        return False
    if tokens_in is None or tokens_out is None:
        return False
    try:
        return int(tokens_in) == 0 and int(tokens_out) == 0
    except (TypeError, ValueError):
        return False


class DecisionLogEntry(BaseModel):
    """决策日志条目（SQLite 明细表结构；Langfuse trace 字段子集，M2 上报）。"""

    comment_id: int = 0  # 主服务评论 ID（新帖主动入口记 0）
    post_id: int | None = None  # 帖子 ID（新帖持久审计与回溯防重用）
    entry_kind: Literal["comment", "post"] = "comment"
    decision: Decision  # 决策结果
    mode: str | None = Field(default=None, description="表达模式；未进决策/生成阶段为 None")
    reason: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    duration_ms: int | None = None  # 管线处理耗时，不含排队与异步终审
    cost_li: int | None = None  # 当前生成路径估算费用，不代表供应商全量账单
    tokens_in: int | None = None
    tokens_out: int | None = None


class KeyValueStore(Protocol):
    """kv 存储（Redis 语义抽象；M1 内存 fake，M2 真 Redis，端口不变）。

    语义约定：value 一律 str（控制面/成本键读写方自行负责序列化）；
    increment 为 Redis INCR + EXPIRE 复合语义（每次累加后刷新 TTL，返回累加后的值）。
    """

    async def set_if_absent(self, key: str, ttl_seconds: int, value: str = "1") -> bool:
        """SETNX+TTL 语义：键不存在（或已过期）则设置并返回 True；否则 False。"""
        ...

    async def get(self, key: str) -> str | None:
        """读键值；键不存在或已过期返回 None。"""
        ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        """写键值并设 TTL（覆盖写）。"""
        ...

    async def increment(self, key: str, amount: int, ttl_seconds: int) -> int:
        """INCR+EXPIRE：累加整数值并刷新 TTL，返回累加后的值（键不存在从 0 起算）。"""
        ...

    async def delete_if_equals(self, key: str, expected_value: str) -> bool:
        """原子 compare-and-delete：仅当键值等于 expected_value 时删除并返回 True。"""
        ...

    async def refresh_if_equals(self, key: str, expected_value: str, ttl_seconds: int) -> bool:
        """原子 compare-and-expire：仅当键值等于 expected_value 时刷新 TTL 并返回 True。"""
        ...

    async def claim_if_unset(
        self, owner_key: str, owner_value: str, entries: Sequence[tuple[str, str, int]]
    ) -> str | None:
        """仅在 owner 匹配且目标键全为空时原子写入；失败返回第一个阻塞键。"""
        ...


class DecisionAudit(Protocol):
    """决策日志审计端口（M1：SQLite 明细；M2：+Langfuse 上报）。"""

    async def record(self, entry: DecisionLogEntry) -> None:
        """落一条决策明细（何回/何不回/何降级——统计口径诚实）。"""
        ...


class TruncationRecord(BaseModel):
    """上下文截断留痕（决策日志诚实口径在上下文层的延伸——用户质疑「没看到我前面说的话」可对质）。"""

    channel: Literal["B", "C", "D"]
    what: str  # 砍了什么（楼层 comment_id 范围 / 记忆 memory_id / 摘要条目）
    reason: str  # 为什么砍（超通道预算/超总预算/摘要失败丢弃）
    chars_dropped: int
