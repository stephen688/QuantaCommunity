"""评论与新帖共用查证和写前检查；各入口负责触发、配额和提交恢复。"""

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from typing import TypeVar
from uuid import uuid4

from quanta_bot.crosscutting import budget, idempotency, leak_scan, moderation, rate_limit
from quanta_bot.crosscutting.breaker import BreakerOpenError, BreakerSet
from quanta_bot.crosscutting.killswitch import ControlPlane
from quanta_bot.crosscutting.ports import (
    Decision,
    DecisionAudit,
    DecisionLogEntry,
    KeyValueStore,
    TruncationRecord,
)
from quanta_bot.crosscutting.trace_context import current_event_id, current_trace_id
from quanta_bot.pipeline import context, decision, generation, knowledge, trigger
from quanta_bot.pipeline.persona import PersonaLibrary
from quanta_bot.pipeline.policy_nav import PolicyMarkdownNavigator
from quanta_bot.pipeline.ports import (
    CommentFetchError,
    CommentTreeFetcher,
    ExperienceRetriever,
    KnowledgeCandidate,
    KnowledgeDocument,
    KnowledgeResolver,
    KnowledgeRetriever,
    LLMClient,
    LLMClientError,
    ObservationKind,
    PolicyLookupResult,
    PolicyNavigator,
    PostContextFetcher,
    PostContextSnapshot,
    PostThread,
    ReplyWriteError,
    ReplyWriter,
    RunTrace,
    RunTracer,
    RunTraceStart,
    StepRecorder,
    SubmissionStatusChecker,
    Summarizer,
    SupportsLiveTracing,
    current_step_recorder,
    current_trace_session,
    current_usage_collector,
    step_recorder_scope,
    trace_session_scope,
    usage_collection_scope,
)
from quanta_bot.pipeline.trigger import PostTriggerEvent, TriggerEvent

logger = logging.getLogger(__name__)


@dataclass
class PipelineDeps:
    """管线依赖（composition 装配注入；测试可自组；数值参数带默认值便于测试）。"""

    kv: KeyValueStore  # 幂等、成本和摘要缓存
    audit: DecisionAudit  # 决策审计
    reply_writer: ReplyWriter  # 回复写入器
    llm: LLMClient  # LLM 客户端
    tracer: RunTracer  # 运行跟踪器
    control_plane: ControlPlane  # kill switch 控制平面
    comment_tree: CommentTreeFetcher  # 评论树获取器
    persona: PersonaLibrary  # 人格库（A 通道 system prompt + persona_version 指纹）
    summarizer: Summarizer  # 远区楼层摘要器（C 通道）
    # 成本折算参数（composition 从 Settings 注入；默认=技术选型 §4.3 口径）
    llm_input_price_per_mtok: float = 12.0  # LLM 输入 token 价格
    llm_output_price_per_mtok: float = 24.0  # LLM 输出 token 价格
    cost_key_ttl_hours: int = 48  # 成本键 TTL 小时数
    # M3 链路参数（composition 从 Settings 注入；retriever=None=检索降级）
    retriever: KnowledgeRetriever | None = None
    knowledge_source: KnowledgeResolver | None = None
    rag_fragment_limit: int = 3  # RAG 检索片段数上限（计入预留预算）
    summary_cache_ttl_hours: int = 24  # 远区摘要缓存 TTL 小时数
    leak_extra_patterns: tuple[tuple[str, str], ...] = ()  # 防泄露附加模式（Task 19 消费，占位）
    # M5 横切（composition 注入 Settings 档；缺省=共识默认档 closed 全放行——既有测试/eval 组装零改动）
    breakers: BreakerSet = field(
        default_factory=BreakerSet
    )  # 三份熔断器（llm/memory/main_service）
    llm_light: "LLMClient | None" = None  # M5 轻模型（吃紧档生成专用；None=未配置回落主模型）
    light_llm_input_price_per_mtok: float = (
        0.8  # 技术选型 §4.3 Qwen3.5-Plus；输出价实施期以官方页校准
    )
    light_llm_output_price_per_mtok: float = 4.8
    cost_tight_threshold_li: int = 20000  # 吃紧阈值（厘）= 20 元
    cost_exhausted_threshold_li: int = 28000  # 枯竭阈值（厘）= 28 元
    post_reply_limit: int = 3  # 同帖共享尝试配额，非成功回复计数
    post_rate_window_hours: int = 48  # 每次尝试刷新静默期
    user_daily_limit: int = 5  # 同用户跨帖尝试配额，静默24h恢复
    chain_summary_timeout_seconds: float = 5.0  # 同链旧楼摘要的独立超时
    policy_navigator: PolicyNavigator | None = None
    experience_retriever: ExperienceRetriever | None = None
    post_context_fetcher: PostContextFetcher | None = None
    submission_status_checker: SubmissionStatusChecker | None = None
    policy_lookup_max_rounds: int = 2
    policy_lookup_timeout_seconds: float = 8.0
    experience_search_timeout_seconds: float = 5.0
    human_priority_window_seconds: float = 300.0
    post_lease_ttl_seconds: int = 30
    post_lease_renew_seconds: float = 10.0
    post_life_user_cooldown_hours: int = 24
    post_idempotency_ttl_days: int = 30
    post_min_text_chars: int = 10
    post_image_heavy_min_text_chars: int = 15
    clock: Callable[[], datetime] | None = None
    sleeper: Callable[[float], Awaitable[None]] | None = None
    bot_user_id: int | None = None


@dataclass
class _Outcome:
    """单分支执行结果（决策明细 + trace 的公共字段载体）。"""

    decision: Decision
    reason: str
    mode: str | None = None
    context_text: str | None = None
    generated_content: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    generation_usage_complete: bool | None = None
    generation_validation_failed: bool = False
    cost_li: int | None = None
    daily_cost_li_after: int | None = None
    error: str | None = None
    # M3 扩展（观测对质与归因——RunTrace 透传字段）
    truncations: tuple[TruncationRecord, ...] = ()
    persona_version: str | None = None
    retrieval_degraded: bool = False
    retrieval_degrade_reason: str | None = None
    knowledge_source_ids: tuple[str, ...] = ()
    leak_hits: tuple[str, ...] = ()
    memory_degraded: bool = False  # 知识索引熔断或查询失败，沿用原观测字段
    cost_tier: str | None = None  # M5：本次 run 的成本档位
    light_model_used: bool = False  # M5：生成是否走了轻模型（吃紧档切换留痕）
    stage_ms: dict[str, int] = field(default_factory=dict)


@dataclass
class _RunHealth:
    """依赖在本 run 内的调用与失败状态；全部调用结束后只结算一次。"""

    llm_used: bool = False
    llm_failed: bool = False
    memory_used: bool = False
    memory_failed: bool = False
    main_service_used: bool = False
    main_service_failed: bool = False
    stage_ms: dict[str, int] = field(default_factory=dict)


ResultType = TypeVar("ResultType")


@contextmanager
def _timed_step(
    stages: dict[str, int], name: str, as_type: ObservationKind = "span"
) -> Iterator[StepRecorder | None]:
    """绑定明确的父句柄；并行检索只改自己协程的活跃阶段。"""
    session = current_trace_session()
    step = None
    if session is not None:
        try:
            step = session.start_step(name, as_type=as_type, parent=current_step_recorder())
        except Exception as exc:
            logger.warning("阶段观测创建失败 stage=%s: %s", name, exc)
    started = time.monotonic()
    try:
        with step_recorder_scope(step):
            yield step
    except BaseException as exc:
        if step is not None:
            try:
                step.update(level="ERROR", status_message=(str(exc) or type(exc).__name__)[:300])
            except Exception as trace_exc:
                logger.warning("阶段观测错误更新失败 stage=%s: %s", name, trace_exc)
        raise
    finally:
        stages[name] = round((time.monotonic() - started) * 1000)
        if step is not None:
            try:
                step.end()
            except Exception as exc:
                logger.warning("阶段观测关闭失败 stage=%s: %s", name, exc)


def _step_output(result: object) -> dict[str, object]:
    """阶段节点只写状态和数量，原生用量留给真实 LLM 调用的叶子。"""
    if isinstance(result, decision.DecisionResult):
        return {"should_reply": result.should_reply, "mode": result.mode, "scope": result.scope}
    if isinstance(result, context.PreparedContext):
        return {
            "used_summary_cache": result.used_summary_cache,
            "has_summary": bool(result.summary),
        }
    if isinstance(result, PolicyLookupResult):
        return {
            "result_count": len(result.documents),
            "rounds_used": result.rounds_used,
            "timed_out": result.timed_out,
        }
    if isinstance(result, generation.GenerationOutput):
        return {"fallback": result.is_fallback, "citation_count": len(result.cited_indices)}
    if isinstance(result, _WriteCheck):
        return {"leak_hits": result.leak_hits, "skip": result.skip, "reason": result.reason}
    if isinstance(result, (list, tuple)):
        return {"result_count": len(result)}
    return {"completed": True}


def _update_step_output(step: StepRecorder | None, name: str, result: object) -> None:
    if step is not None:
        try:
            step.update(output=_step_output(result))
        except Exception as exc:
            logger.warning("阶段观测结果更新失败 stage=%s: %s", name, exc)


async def _timed(
    stages: dict[str, int],
    name: str,
    operation: Awaitable[ResultType],
    *,
    as_type: ObservationKind = "span",
) -> ResultType:
    with _timed_step(stages, name, as_type) as step:
        result = await operation
        _update_step_output(step, name, result)
        return result


def _trace_start(event: TriggerEvent | PostTriggerEvent, deps: PipelineDeps) -> RunTraceStart:
    is_comment = isinstance(event, TriggerEvent)
    return RunTraceStart(
        post_id=event.post_id,
        comment_id=event.comment_id if is_comment else 0,
        user_id=event.commenter_user_id if is_comment else event.author_user_id,
        entry_kind="comment" if is_comment else "post",
        trace_id=current_trace_id(),
        event_id=current_event_id() or event.event_id or None,
        trigger_content=event.content,
        persona_version=deps.control_plane.snapshot.persona_version or deps.persona.persona_version,
    )


@contextmanager
def _run_tracing(deps: PipelineDeps, start: RunTraceStart) -> Iterator[None]:
    """根和收集器与业务处于同一协程；只有观测的进出受容错保护。"""
    with usage_collection_scope(
        input_price_per_mtok=deps.llm_input_price_per_mtok,
        output_price_per_mtok=deps.llm_output_price_per_mtok,
    ):
        stack = ExitStack()
        live_session = None
        tracer = deps.tracer
        if isinstance(tracer, SupportsLiveTracing):
            try:
                live_session = stack.enter_context(tracer.start_run(start))
            except Exception as exc:
                logger.warning("运行观测创建失败: %s", exc)
        try:
            with trace_session_scope(live_session):
                yield
        finally:
            try:
                stack.close()
            except Exception as exc:
                logger.warning("运行观测关闭失败: %s", exc)


async def run(event: TriggerEvent, deps: PipelineDeps) -> Decision:
    """跑一条触发事件的完整被动链路，返回终态决策值（单出口统一审计+上报）。"""
    started_at = time.monotonic()  # ① 管线计时：不包含MQ排队和主服务异步终审
    start = _trace_start(event, deps)
    with _run_tracing(deps, start):
        outcome = await _execute(event, deps)
        return await _record_outcome(start, deps, outcome, started_at)


async def _record_outcome(
    start: RunTraceStart,
    deps: PipelineDeps,
    outcome: _Outcome,
    started_at: float,
) -> Decision:
    duration_ms = round((time.monotonic() - started_at) * 1000)
    logger.info(
        "bot_pipeline_result entry=%s postId=%s commentId=%s traceId=%s eventId=%s "
        "decision=%s durationMs=%s stageMs=%s",
        start.entry_kind,
        start.post_id,
        start.comment_id,
        start.trace_id,
        start.event_id,
        outcome.decision,
        duration_ms,
        outcome.stage_ms,
    )
    await deps.audit.record(  # 记录决策日志
        DecisionLogEntry(
            comment_id=start.comment_id,
            post_id=start.post_id,
            entry_kind=start.entry_kind,
            decision=outcome.decision,
            mode=outcome.mode,
            reason=outcome.reason,
            duration_ms=duration_ms,
            cost_li=outcome.cost_li,
            tokens_in=outcome.prompt_tokens,
            tokens_out=outcome.completion_tokens,
        )
    )
    collector = current_usage_collector()
    model_name = None
    total_prompt_tokens = total_completion_tokens = usage_complete = None
    if collector is not None and collector.calls:
        model_name = next(
            (
                call.model_name
                for call in reversed(collector.calls)
                if call.stage == "generation_llm"
            ),
            None,
        )
        total_prompt_tokens = collector.total_prompt_tokens
        total_completion_tokens = collector.total_completion_tokens
        usage_complete = collector.all_complete
    live_session = current_trace_session()
    langfuse_trace_id = None
    if live_session is not None:
        try:
            langfuse_trace_id = live_session.langfuse_trace_id
        except Exception as exc:
            logger.warning("读取运行观测 ID 失败: %s", exc)
    error = outcome.error
    if error is None and outcome.decision in ("failed", "failed_breaker"):
        error = outcome.reason
    trace = RunTrace(
        comment_id=start.comment_id,
        post_id=start.post_id,
        user_id=start.user_id,
        entry_kind=start.entry_kind,
        trace_id=start.trace_id,
        event_id=start.event_id,
        langfuse_trace_id=langfuse_trace_id,
        trigger_content=start.trigger_content,
        decision=outcome.decision,
        mode=outcome.mode,
        reason=outcome.reason,
        context_text=outcome.context_text,
        generated_content=outcome.generated_content,
        model_name=model_name,
        prompt_tokens=outcome.prompt_tokens,
        completion_tokens=outcome.completion_tokens,
        total_prompt_tokens=total_prompt_tokens,
        total_completion_tokens=total_completion_tokens,
        all_llm_usage_complete=usage_complete,
        generation_usage_complete=outcome.generation_usage_complete,
        generation_validation_failed=outcome.generation_validation_failed,
        cost_li=outcome.cost_li,
        daily_cost_li_after=outcome.daily_cost_li_after,
        error=error,
        truncations=outcome.truncations,
        persona_version=outcome.persona_version or start.persona_version,
        retrieval_degraded=outcome.retrieval_degraded,
        retrieval_degrade_reason=outcome.retrieval_degrade_reason,
        knowledge_source_ids=outcome.knowledge_source_ids,
        leak_hits=outcome.leak_hits,
        memory_degraded=outcome.memory_degraded,
        cost_tier=outcome.cost_tier,
        light_model_used=outcome.light_model_used,
        duration_ms=duration_ms,
        stage_ms=outcome.stage_ms,
    )
    if live_session is None:
        try:
            await deps.tracer.record(trace)
        except Exception as exc:
            logger.warning("运行轨迹上报失败: %s", exc)
    else:
        try:
            live_session.finish(trace)
        except Exception as exc:
            logger.warning("运行观测终态更新失败: %s", exc)
        try:
            notify = getattr(live_session, "notify_record_only", None)
            if notify is not None:
                await notify(trace)
        except Exception as exc:
            logger.warning("终态证据记录失败: %s", exc)
    return outcome.decision


async def _execute(event: TriggerEvent, deps: PipelineDeps) -> _Outcome:
    """结算本次调用过的依赖；域内任一关键调用失败即记一次失败。"""
    health = _RunHealth()
    try:
        outcome = await _execute_inner(event, deps, health)
        outcome.stage_ms = health.stage_ms
        return outcome
    finally:
        _settle_health(deps, health)


def _settle_health(deps: PipelineDeps, health: _RunHealth) -> None:
    for domain in ("llm", "memory", "main_service"):
        if getattr(health, f"{domain}_used"):
            breaker = getattr(deps.breakers, domain)
            if getattr(health, f"{domain}_failed"):
                breaker.record_failure()
            else:
                breaker.record_success()


def _nearby_digest(thread: PostThread, trigger_content: str) -> str:
    remaining = 3_000
    nearest = []
    for node in reversed(thread.chain[:-1]):
        line = context.format_text_with_images(f"{node.user_id}：{node.content}", node.images)
        size = len(line) + bool(nearest)
        if size > remaining:
            break
        nearest.append(line)
        remaining -= size
    parts = list(reversed(nearest))
    answer_header = "【当前回答】"
    answer_room = remaining - len(answer_header) - bool(parts)
    if thread.answer and answer_room > 0:
        excerpt = context.excerpt_for_reply(thread.answer.content, answer_room, trigger_content)
        parts.insert(0, answer_header + excerpt)
    return "\n".join(parts)


async def _execute_inner(event: TriggerEvent, deps: PipelineDeps, health: _RunHealth) -> _Outcome:
    """执行 M3 链路各分支（不负责打点——run 统一出口处理）。"""
    # ⓪ kill switch 短路（G5 止血）
    if deps.control_plane.snapshot.kill:
        return _Outcome("skipped_killswitch", "kill switch 置位，链路短路不回")
    # 主站可能把 Bot 回复里引用的 @ 当成触发，自身发言不得占用同帖配额或再次回复。
    if event.commenter_user_id == deps.bot_user_id:
        return _Outcome("skipped_decision", "忽略 Bot 自身发布的评论")
    # ① 触发检测（结构化标记主判定 + 文本兜底）
    if not event.mentioned_bot and not trigger.detect_mention(event.content):
        return _Outcome("skipped_not_mentioned", "未命中 @")
    # ② 幂等（重复投递静默跳过）
    if not await idempotency.check_and_mark(deps.kv, event.comment_id):
        return _Outcome("skipped_idempotent", "重复投递，幂等拦截")
    # ②.5 灰度：空名单全量，非空名单仅放行指定用户
    graylist = deps.control_plane.snapshot.graylist
    if graylist and event.commenter_user_id not in graylist:
        return _Outcome("skipped_graylist", "灰度名单未放行该用户")
    # ②.6 尝试配额：同帖共享；超限尝试也刷新静默期，存储故障fail-open
    try:
        allowed, rate_reason = await rate_limit.check_and_count(
            deps.kv,
            post_id=event.post_id,
            user_id=event.commenter_user_id,
            post_limit=deps.post_reply_limit,
            post_window_hours=deps.post_rate_window_hours,
            user_daily_limit=deps.user_daily_limit,
        )
    except Exception as exc:
        logger.warning("频率键读写失败，放行（fail-open）：%s", exc)
        allowed, rate_reason = True, ""
    if not allowed:
        return _Outcome("skipped_rate_limit", rate_reason)
    # ③ 审核预检（红线：违规一律不出）
    verdict = await moderation.precheck(event.content)
    if not verdict.passed:
        return _Outcome("rejected_moderation", verdict.reason)
    # ④ 硬规则低价值过滤（零成本，拉取前拦截——§5.6 ①）
    low_value_reason = decision.hard_low_value(event.content)
    if low_value_reason is not None:
        return _Outcome("skipped_low_value", low_value_reason)

    # ④.5 成本读档（M5：所有 LLM 调用前判档；读失败 fail-open 按充足——成本是预算控制非安全红线）
    cost_tier: budget.CostTier = "sufficient"
    cost_day = datetime.now(UTC).date()  # 本 run 判档与累加使用同一 UTC 日键。
    try:
        daily_cost_li = await budget.read_cost(deps.kv, cost_day)
        cost_tier = budget.classify_tier(
            daily_cost_li, deps.cost_tight_threshold_li, deps.cost_exhausted_threshold_li
        )
    except Exception as exc:
        logger.warning("成本键读取失败，按充足档继续（fail-open，事后对账可见）：%s", exc)
    if cost_tier == "exhausted":
        return _Outcome(
            "skipped_cost_exhausted",
            "当日成本已到枯竭阈值，规则兜底不调模型",
            cost_tier=cost_tier,
        )

    decision_result: decision.DecisionResult | None = (
        None  # failed 归因锚（决策成功后链路炸时携带 mode）
    )
    leak_hits: tuple[str, ...] = ()
    # ⑤ 拉取现场（M5：main_service 熔断前置判定——open=failed 静默，写库=审核入口承接 PRD"审核"档）
    try:
        deps.breakers.main_service.before_call()
    except BreakerOpenError:
        return _Outcome("failed", "主服务熔断 open（连续失败≥阈值），静默不回", cost_tier=cost_tier)
    memory_degraded = False
    retrieval_reason = None
    used_documents: list[KnowledgeDocument] = []
    cost_li: int | None = None
    cost_after: int | None = None
    light_model_used = False
    generation_input_price = deps.llm_input_price_per_mtok
    generation_output_price = deps.llm_output_price_per_mtok
    generation_attempted = False
    generation_usage_complete: bool | None = None
    assembled: context.AssembledContext | None = None
    retrieval_trunc: tuple[TruncationRecord, ...] = ()
    health.main_service_used = True
    try:
        thread = await deps.comment_tree.fetch_context(event)
        answer = thread.answer
        if (answer.answer_id if answer else None) != event.answer_id or (
            answer is not None and answer.question_id != event.post_id
        ):
            raise CommentFetchError("当前回答不可用或与触发事件不匹配")
        if not thread.chain or thread.chain[-1].comment_id != event.comment_id:
            raise CommentFetchError("可见回复链缺少本次触发评论")
        current = thread.chain[-1]
        context.trigger_line(current)  # 触发原文超过总预算时在模型调用前归入读取失败
        event = event.model_copy(
            update={"content": current.content, "parent_id": current.parent_id}
        )
        persona_version = (
            deps.control_plane.snapshot.persona_version or deps.persona.persona_version
        )
        # ⑦ 判断是否回复、回复模式及查证需求。LLM 熔断时静默。
        try:
            deps.breakers.llm.before_call()
        except BreakerOpenError:
            return _Outcome(
                "failed_breaker",
                "LLM 熔断 open（连续失败≥阈值），静默不回",
                memory_degraded=memory_degraded,
                cost_tier=cost_tier,
            )
        post_digest = context.format_text_with_images(
            f"{thread.post.title}：{thread.post.content[:1000]}", thread.post.images
        )
        nearby_digest = _nearby_digest(thread, event.content)
        display_event = event.model_copy(
            update={"content": context.format_text_with_images(current.content, current.images)}
        )
        health.llm_used = True
        decision_result = await _timed(
            health.stage_ms,
            "decision",
            decision.decide(display_event, deps.llm, post_digest, nearby_digest),
        )
        if not decision_result.should_reply:
            return _Outcome(
                "skipped_decision",
                decision_result.reason,
                mode=decision_result.mode,
                cost_tier=cost_tier,
                memory_degraded=memory_degraded,
                persona_version=persona_version,
            )
        # 仅在决定回复且本次范围确为整帖时读取全帖楼层。
        summarize_thread = (
            decision_result.scope == "thread"
            and not decision.restricts_thread_summary_scope(event.content)
        )
        floors = None
        if summarize_thread:
            try:
                floors = await deps.comment_tree.fetch_floors(event.post_id)
            except CommentFetchError as exc:
                logger.warning(
                    "全帖楼层读取失败，沿用当前回复链 commentId=%s: %s", event.comment_id, exc
                )
                health.main_service_failed = True
        # 显式整帖摘要进入答疑模式，保留治理和情绪陪伴的优先级。
        if summarize_thread and decision_result.mode == "生活玩梗":
            decision_result = decision_result.model_copy(
                update={
                    "mode": "专业答疑",
                    "reason": f"{decision_result.reason}（明确整帖摘要按专业答疑）",
                }
            )
        needs_evidence = _needs_evidence(decision_result)
        # 短期段和整帖摘要只准备一次，资料按实际剩余空间接入。
        prepared = await _timed(
            health.stage_ms,
            "context",
            context.prepare_context(
                event,
                thread,
                floors,
                deps.summarizer,
                deps.kv,
                persona_version,
                deps.summary_cache_ttl_hours,
                summarize_thread=summarize_thread,
                reserve_baseline_evidence=needs_evidence,
                chain_summary_timeout_seconds=deps.chain_summary_timeout_seconds,
            ),
        )
        evidence = await _retrieve_evidence(
            decision_result,
            event.content,
            event.post_id,
            prepared,
            deps,
            health,
        )
        assembled = evidence.assembled
        documents = evidence.documents
        retrieval_reason = evidence.reason
        retrieval_trunc = evidence.truncations
        memory_degraded = health.memory_failed or retrieval_reason == "knowledge_breaker_open"
        # ⑩ 生成（M5：吃紧档仅切生成——决策/摘要保持主模型保判断质量；轻模型未配置回落主模型）
        generation_llm = deps.llm
        light_model_used = False
        if cost_tier == "tight":
            if deps.llm_light is not None:
                generation_llm = deps.llm_light
                generation_input_price = deps.light_llm_input_price_per_mtok
                generation_output_price = deps.light_llm_output_price_per_mtok
                light_model_used = True
                logger.warning("成本吃紧档：生成切换轻模型")
            else:
                logger.warning("成本吃紧但轻模型未配置，生成沿用主模型")
        generation_attempted = True
        output = await _timed(
            health.stage_ms,
            "generation",
            generation.generate(
                event,
                decision_result,
                generation_llm,
                assembled.user_text,
                deps.persona,
                evidence_available=bool(documents),
                summary_notice=assembled.summary_notice,
                input_price_per_mtok=generation_input_price,
                output_price_per_mtok=generation_output_price,
            ),
        )
        generation_usage_complete = output.usage_complete
        cost_li = budget.estimate_cost_li(
            output.prompt_tokens,
            output.completion_tokens,
            generation_input_price,
            generation_output_price,  # 按实际调用模型的单价折算（轻模型按自身价）
        )
        try:
            cost_after = await budget.add_cost(deps.kv, cost_li, cost_day, deps.cost_key_ttl_hours)
        except Exception as exc:  # M5：记账失败不吞回复（对账缺口事后可见）
            logger.warning("成本累加失败（回复照常，对账可见缺口）：%s", exc)
            cost_after = None
        write_check = await _timed(
            health.stage_ms,
            "write_guard",
            _prepare_for_write(
                output,
                decision_result,
                evidence,
                event.post_id,
                deps,
                health,
                max_units=1_000 if event.answer_id is not None else 500,
            ),
            as_type="guardrail",
        )
        retrieval_reason = write_check.reason
        used_documents = write_check.used
        leak_hits = write_check.leak_hits
        await _timed(
            health.stage_ms, "write", deps.reply_writer.write_reply(output.reply), as_type="tool"
        )
    except (CommentFetchError, LLMClientError, ReplyWriteError) as exc:
        # 已知失败类型静默不回（红线 §0.3）；决策已成功时携带 mode 归因（M2 口径保持）。
        # 2026-09-17 review I-1：拉取异常原裸逃 _execute 击穿 run() 单出口（无 RunTrace/
        # 无归因，consumer 兜底丢观测）——HTTPCommentTreeFetcher 现统一包装 CommentFetchError。
        if isinstance(exc, LLMClientError):  # M5：LLM 域失败（决策/生成任一）
            health.llm_failed = True
            if generation_attempted:
                generation_usage_complete = getattr(exc, "usage_complete", False)
                known_prompt_tokens = getattr(exc, "prompt_tokens", None)
                known_completion_tokens = getattr(exc, "completion_tokens", None)
                if known_prompt_tokens is not None and known_completion_tokens is not None:
                    cost_li = budget.estimate_cost_li(
                        known_prompt_tokens,
                        known_completion_tokens,
                        generation_input_price,
                        generation_output_price,
                    )
                    try:
                        cost_after = await budget.add_cost(
                            deps.kv, cost_li, cost_day, deps.cost_key_ttl_hours
                        )
                    except Exception as cost_exc:  # 成本记账失败仍保持静默失败，但留痕
                        logger.warning("失败生成成本累加失败（对账可见缺口）：%s", cost_exc)
                        cost_after = None
        else:  # M5：拉取/写库域失败（main_service 承接）
            health.main_service_failed = True
        logger.warning(
            "bot_pipeline_dependency_failed commentId=%s exceptionType=%s stageMs=%s",
            event.comment_id,
            type(exc).__name__,
            health.stage_ms,
        )
        return _Outcome(
            "failed",
            f"链路异常静默不回：{exc}",
            mode=decision_result.mode if decision_result is not None else None,
            error=str(exc),
            context_text=assembled.user_text if assembled else None,
            truncations=(*(assembled.truncations if assembled else ()), *retrieval_trunc),
            retrieval_degraded=retrieval_reason is not None,
            retrieval_degrade_reason=retrieval_reason,
            knowledge_source_ids=tuple(f"{doc.doc_kind}:{doc.doc_id}" for doc in used_documents),
            leak_hits=leak_hits,
            memory_degraded=memory_degraded,
            cost_tier=cost_tier,
            prompt_tokens=(
                getattr(exc, "prompt_tokens", None)
                if isinstance(exc, LLMClientError) and generation_attempted
                else None
            ),
            completion_tokens=(
                getattr(exc, "completion_tokens", None)
                if isinstance(exc, LLMClientError) and generation_attempted
                else None
            ),
            generation_usage_complete=generation_usage_complete,
            generation_validation_failed=(
                getattr(exc, "validation_failed", False)
                if isinstance(exc, LLMClientError) and generation_attempted
                else False
            ),
            cost_li=cost_li,
            daily_cost_li_after=cost_after,
            light_model_used=light_model_used,
        )

    return _Outcome(
        "replied",
        f"链路完整（决策：{decision_result.reason}；模式 {decision_result.mode}；"
        f"本次成本 {cost_li} 厘，"
        f"日累计 {cost_after if cost_after is not None else '记账失败'} 厘）",
        mode=decision_result.mode,
        context_text=assembled.user_text,
        generated_content=output.reply.content,
        prompt_tokens=output.prompt_tokens,
        completion_tokens=output.completion_tokens,
        generation_usage_complete=generation_usage_complete,
        cost_li=cost_li,
        daily_cost_li_after=cost_after,
        truncations=(*assembled.truncations, *retrieval_trunc),
        persona_version=persona_version,
        retrieval_degraded=retrieval_reason is not None,
        retrieval_degrade_reason=retrieval_reason,
        knowledge_source_ids=tuple(f"{doc.doc_kind}:{doc.doc_id}" for doc in used_documents),
        leak_hits=leak_hits,
        memory_degraded=memory_degraded,
        cost_tier=cost_tier,
        light_model_used=light_model_used,
    )


@dataclass
class _Evidence:
    assembled: context.AssembledContext
    documents: list[KnowledgeDocument] = field(default_factory=list)
    truncations: tuple[TruncationRecord, ...] = ()
    reason: str | None = None


def _needs_evidence(result: decision.DecisionResult) -> bool:
    return (
        result.need_retrieval
        or result.campus_fact
        or decision.resolve_retrieval_route(result) != "none"
    )


async def _resolve_current(
    deps: PipelineDeps,
    health: _RunHealth,
    candidates: Sequence[KnowledgeCandidate],
    stage: str,
) -> tuple[KnowledgeDocument, ...] | None:
    if not candidates:
        return ()
    if deps.knowledge_source is None:
        return None
    health.main_service_used = True
    try:
        return await _timed(
            health.stage_ms,
            stage,
            deps.knowledge_source.resolve_knowledge(candidates),
            as_type="retriever",
        )
    except Exception:
        health.main_service_failed = True
        logger.warning("主站资料回源失败 stage=%s", stage, exc_info=True)
        return None


async def _retrieve_evidence(
    result: decision.DecisionResult,
    content: str,
    post_id: int,
    prepared: context.PreparedContext,
    deps: PipelineDeps,
    health: _RunHealth,
) -> _Evidence:
    """按路由取数，校验所有候选后才分配生成预算。"""
    route = decision.resolve_retrieval_route(result)
    if route == "none":
        reason = "no_eligible_evidence" if _needs_evidence(result) else None
        return _Evidence(context.finalize_context(prepared), reason=reason)
    if not (deps.policy_navigator or deps.experience_retriever or deps.retriever):
        return _Evidence(context.finalize_context(prepared), reason="knowledge_unconfigured")
    try:
        deps.breakers.memory.before_call()
    except BreakerOpenError:
        return _Evidence(context.finalize_context(prepared), reason="knowledge_breaker_open")
    health.memory_used = True
    query = (result.retrieval_query.strip() or content)[:1_000]
    on_date = result.historical_date or knowledge.campus_date()
    limit = min(50, max(10, deps.rag_fragment_limit * 4))

    async def policy() -> tuple[Sequence[KnowledgeDocument], str | None]:
        navigator = deps.policy_navigator
        # 装配可能让导航使用轻模型；观测价格按实际客户端计算，与生成预算独立。
        prices = {}
        if isinstance(navigator, PolicyMarkdownNavigator) and navigator.llm is deps.llm_light:
            prices = {
                "input_price_per_mtok": deps.light_llm_input_price_per_mtok,
                "output_price_per_mtok": deps.light_llm_output_price_per_mtok,
            }
        try:
            async with asyncio.timeout(deps.policy_lookup_timeout_seconds):
                lookup = await _timed(
                    health.stage_ms,
                    "policy_lookup",
                    navigator.lookup_policies(
                        query,
                        evidence_terms=result.evidence_terms,
                        max_rounds=min(2, deps.policy_lookup_max_rounds),
                        timeout_seconds=deps.policy_lookup_timeout_seconds,
                        **prices,
                    ),
                    as_type="retriever",
                )
        except Exception:
            health.memory_failed = True
            logger.warning("政策导航失败 postId=%s", post_id, exc_info=True)
            return (), "policy_lookup_failed"
        if lookup.timed_out:
            health.memory_failed = True
        local = tuple(doc for doc in lookup.documents if doc.doc_kind == "POLICY")
        current = await _resolve_current(deps, health, local, "policy_resolve")
        if current is None:
            return (), "knowledge_resolve_failed"
        documents = knowledge.eligible_evidence(local, current, post_id, on_date)
        # 有效期等适用条件会过滤同版本的资料，来源变更须独立核对文档键和版本。
        current_versions = {doc.key: doc.source_version for doc in current}
        reason = (
            "policy_lookup_timeout"
            if lookup.timed_out
            else "policy_changed_since_sync"
            if any(current_versions.get(doc.key) != doc.source_version for doc in local)
            else None
        )
        return documents, reason

    async def experience() -> tuple[Sequence[KnowledgeDocument], str | None]:
        health.main_service_used = True
        try:
            async with asyncio.timeout(deps.experience_search_timeout_seconds):
                documents = await _timed(
                    health.stage_ms,
                    "experience_search",
                    deps.experience_retriever.search_experiences(
                        query,
                        limit=min(limit, 25),
                        exclude_post_id=post_id,
                    ),
                    as_type="retriever",
                )
        except Exception:
            health.main_service_failed = True
            health.memory_failed = True
            logger.warning("主站经验检索失败 postId=%s", post_id, exc_info=True)
            return (), "experience_search_failed"
        return tuple(doc for doc in documents if doc.doc_kind == "ANSWER"), None

    async def legacy() -> tuple[Sequence[KnowledgeDocument], str | None]:
        if deps.retriever is None or deps.knowledge_source is None:
            return (), "knowledge_unconfigured"
        try:
            candidates = await _timed(
                health.stage_ms,
                "knowledge_search",
                deps.retriever.retrieve_candidates(query, limit=limit),
                as_type="retriever",
            )
        except Exception:
            health.memory_failed = True
            logger.warning("旧知识索引失败 postId=%s", post_id, exc_info=True)
            return (), "knowledge_index_failed"
        current = await _resolve_current(deps, health, candidates, "knowledge_resolve")
        if current is None:
            return (), "knowledge_resolve_failed"
        return knowledge.eligible_evidence(candidates, current, post_id, on_date), None

    operations = []
    if route in ("policy", "hybrid") and deps.policy_navigator is not None:
        operations.append(policy())
    if route in ("experience", "hybrid") and deps.experience_retriever is not None:
        operations.append(experience())
    missing_policy = route in ("policy", "hybrid") and deps.policy_navigator is None
    missing_experience = route in ("experience", "hybrid") and deps.experience_retriever is None
    # 旧决策脚本没有 route 字段，且仅装配旧索引时，保留原来的混合候选与预算。
    legacy_compat = not operations and result.retrieval_route is None

    async def legacy_for_missing_routes() -> tuple[Sequence[KnowledgeDocument], str | None]:
        documents, reason = await legacy()
        return [
            doc
            for doc in documents
            if legacy_compat
            or (doc.doc_kind == "POLICY" and missing_policy)
            or (doc.doc_kind == "ANSWER" and missing_experience)
        ], reason

    if missing_policy or missing_experience:
        operations.append(legacy_for_missing_routes())
    batches = await asyncio.gather(*operations) if len(operations) > 1 else [await operations[0]]
    candidates = [doc for documents, _ in batches for doc in documents]
    reason = next((reason for _, reason in batches if reason is not None), None)
    eligible = knowledge.eligible_evidence(
        candidates,
        candidates,
        post_id,
        on_date,
        prefer_policy=True,
        query=query,
        evidence_terms=result.evidence_terms,
    )
    policy_hit = (result.campus_fact or not legacy_compat) and any(
        doc.doc_kind == "POLICY" for doc in eligible
    )
    evidence_budget = context.compute_evidence_budget(prepared, policy_hit=policy_hit)
    documents, lines, truncations = knowledge.render_evidence(
        eligible,
        deps.rag_fragment_limit,
        query=query,
        evidence_terms=result.evidence_terms,
        budget=evidence_budget,
    )
    if (
        policy_hit
        and not any(doc.doc_kind == "POLICY" for doc in documents)
        and (evidence_budget > context.RESERVED_BUDGET)
    ):
        # 政策因冲突或附件等条件淘汰后，经验回到常态额度。
        answers = [doc for doc in eligible if doc.doc_kind == "ANSWER"]
        documents, lines, answer_truncations = knowledge.render_evidence(
            answers,
            deps.rag_fragment_limit,
            query=query,
            evidence_terms=result.evidence_terms,
            budget=context.RESERVED_BUDGET,
        )
        answer_keys = {f"来源 {doc.doc_id}" for doc in answers}
        truncations = (
            *(item for item in truncations if item.what not in answer_keys),
            *answer_truncations,
        )
    assembled = context.finalize_context(prepared, retrieval_lines=lines)
    documents = documents[: assembled.evidence_count]
    return _Evidence(
        assembled,
        documents,
        truncations,
        reason or (None if documents else "no_eligible_evidence"),
    )


@dataclass
class _WriteCheck:
    used: list[KnowledgeDocument]
    reason: str | None
    leak_hits: tuple[str, ...] = ()
    skip: bool = False


_EXPERIENCE_MENTION = re.compile(
    r"(?:有)?(?:(?:往届|上届|以前的)?同学|学[长姐])(?:也|曾经?|之前|以前)?"
    r"(?:提到|提过|提及|分享|说)"
    r"|(?:往届|上届)同学(?:一般|通常|当时|会|先|都是)"
    r"|(?:据|根据|按(?:照)?|参考|结合)(?:往届|上届|社区|办理)经验"
    r"|(?:往届|上届|社区|办理)经验(?:里|中|是|提到|显示|表明|来看|[:：])"
)
_NEGATED_EXPERIENCE_PREFIX = re.compile(
    r"(?:没(?:有|看到|听到|听过|听说|发现|查到)?|未(?:见|看到|听到|听过|听说|发现|查到|有)?"
    r"|暂无|无|不(?:曾|能|应|该|宜|可|要|必|建议)?|找不到|缺乏|(?:不能|无法)确认|是否|如果|假设)"
    r"[ \t]*(?:有|任何|相关|类似)*[ \t]*$"
)
_NEGATED_EXPERIENCE_SUFFIX = re.compile(
    r"^[ \t]*(?:目前|暂时|还|也|都)*[ \t]*(?:暂无|没有|未见|查不到|找不到|吗)"
)


def _affirms_community_experience(text: str) -> bool:
    for clause in re.findall(r"[^，,。；;！？!?\r\n]+[！!？?]?", text):
        if clause.rstrip().endswith(("?", "？")):
            continue
        for match in _EXPERIENCE_MENTION.finditer(clause):
            # 否定只约束相邻的经验表述，同一句其他分句仍可肯定引用。
            if not (
                _NEGATED_EXPERIENCE_PREFIX.search(clause[: match.start()])
                or _NEGATED_EXPERIENCE_SUFFIX.match(clause[match.end() :])
            ):
                return True
    return False


async def _prepare_for_write(
    output: generation.GenerationOutput,
    result: decision.DecisionResult,
    evidence: _Evidence,
    post_id: int,
    deps: PipelineDeps,
    health: _RunHealth,
    *,
    max_units: int,
) -> _WriteCheck:
    """先复核所有生成输入，再按入口和实际引用判定是否允许写。"""
    reason = evidence.reason
    used = knowledge.used_evidence(output.cited_indices, evidence.documents)
    recheck_failed = False
    if evidence.documents:
        current = await _resolve_current(deps, health, evidence.documents, "knowledge_recheck")
        still_valid = knowledge.eligible_evidence(
            evidence.documents,
            current or (),
            post_id,
            result.historical_date or knowledge.campus_date(),
            query=result.retrieval_query,
        )
        valid_keys = {doc.key for doc in still_valid}
        used = [doc for doc in used if doc.key in valid_keys]
        answers = [doc for doc in evidence.documents if doc.doc_kind == "ANSWER"]
        # 已引用有效政策，且上下文只有一份有效经验时，才补齐肯定引用漏掉的出处。
        if (
            len(answers) == 1
            and answers[0].key in valid_keys
            and answers[0] not in used
            and any(doc.doc_kind == "POLICY" for doc in used)
            and _affirms_community_experience(output.reply.content)
        ):
            used.append(answers[0])
        recheck_failed = len(still_valid) != len(evidence.documents)
        if recheck_failed:
            reason = (
                "knowledge_recheck_failed" if current is None else "source_changed_before_submit"
            )
    if not used and reason is None and evidence.documents and _needs_evidence(result):
        reason = "no_cited_evidence"
    is_post = output.reply.entry_kind == "post"
    if is_post and (output.is_fallback or recheck_failed or (_needs_evidence(result) and not used)):
        return _WriteCheck([], reason or "no_cited_evidence", skip=True)

    policies = [doc for doc in used if doc.doc_kind == "POLICY"]
    experiences = [doc for doc in used if doc.doc_kind == "ANSWER"][:1]
    guarded = knowledge.enforce_campus_policy_guard(
        output.reply.content,
        entry_kind=output.reply.entry_kind,
        campus_fact=result.campus_fact,
        cited_valid_policies=policies,
        cited_valid_experiences=experiences,
        max_utf16_len=max_units - len(generation.AI_BADGE) - 1
        if result.campus_fact and not policies
        else max_units,
        query=result.retrieval_query,
    )
    if guarded is None:
        return _WriteCheck([], reason or "no_cited_policy", skip=True)
    notice = ""
    if result.campus_fact and not policies:
        used = experiences
        reason = reason or "no_cited_policy"
        text = f"{generation.AI_BADGE} {guarded}"
    elif recheck_failed:
        used = []
        text = generation.unavailable_evidence(result.campus_fact, result.retrieval_query)
    elif output.is_fallback:
        text = output.reply.content
    else:
        notice = evidence.assembled.summary_notice
        text = knowledge.format_citations(
            guarded,
            used,
            notice=notice,
            max_units=max_units,
            remove_labels=bool(evidence.documents),
        )

    # 程序生成的兜底和正常草稿均经过同一出口脱敏与主站字数限制。
    sanitized = leak_scan.sanitize(text, deps.leak_extra_patterns)
    text = sanitized.content
    if len(text.encode("utf-16-le")) > max_units * 2:
        body, separator, note = text.rpartition("\n\n")
        if separator and (used or notice) and len(note.encode("utf-16-le")) < (max_units - 3) * 2:
            text = knowledge.fit_reply(body, note, max_units)
        else:
            text = (
                text.encode("utf-16-le")[: (max_units - 1) * 2]
                .decode("utf-16-le", errors="ignore")
                .rstrip()
                + "…"
            )
    output.reply.content = text
    return _WriteCheck(used, reason, sanitized.hits)


class PostRetryError(RuntimeError):
    """新帖处理未达终态，由消费者延迟重试。"""

    def __init__(self, message: str, outcome: _Outcome | None = None) -> None:
        super().__init__(message)
        self.outcome = outcome


class PostLeaseConflict(PostRetryError):
    """租约由其他执行者持有，独立于业务故障计数。"""


async def run_post(event: PostTriggerEvent, deps: PipelineDeps) -> Decision:
    """处理公开新帖，终态和可重试故障均留下入口审计记录。"""
    started_at = time.monotonic()
    start = _trace_start(event, deps)
    health = _RunHealth()
    with _run_tracing(deps, start):
        try:
            outcome = await _execute_post(event, deps, health)
        except PostRetryError as exc:
            outcome = exc.outcome or _Outcome("failed", str(exc))
            outcome.decision = "failed"
            outcome.reason = str(exc)
            outcome.error = outcome.error or str(exc)
            outcome.stage_ms = health.stage_ms
            await _record_outcome(start, deps, outcome, started_at)
            raise
        finally:
            _settle_health(deps, health)
        outcome.stage_ms = health.stage_ms
        return await _record_outcome(start, deps, outcome, started_at)


async def _post_has_replied(event: PostTriggerEvent, deps: PipelineDeps) -> bool:
    if await idempotency.is_post_done(deps.kv, event.post_id):
        return True
    persisted = getattr(deps.audit, "has_post_replied", None)
    return persisted is not None and await persisted(event.post_id)


def _now(deps: PipelineDeps) -> datetime:
    return deps.clock() if deps.clock is not None else datetime.now(UTC)


async def _mark_post_done(post_id: int, deps: PipelineDeps, status: str) -> None:
    await idempotency.mark_post_done(
        deps.kv,
        post_id,
        status,
        ttl_seconds=deps.post_idempotency_ttl_days * 86_400,
    )


async def _post_budget_gate(deps: PipelineDeps) -> _Outcome | None:
    try:
        cost = await budget.read_cost(deps.kv, _now(deps).date())
    except Exception as exc:
        raise PostRetryError("新帖成本档读取失败") from exc
    tier = budget.classify_tier(
        cost, deps.cost_tight_threshold_li, deps.cost_exhausted_threshold_li
    )
    if tier == "tight":
        return _Outcome("skipped_cost_tight", "成本吃紧，留给被动点名", cost_tier=tier)
    if tier == "exhausted":
        return _Outcome("skipped_cost_exhausted", "当日成本已到枯竭阈值", cost_tier=tier)
    return None


async def _post_text_gate(event: PostTriggerEvent, deps: PipelineDeps) -> _Outcome | None:
    if deps.control_plane.snapshot.kill:
        return _Outcome("skipped_killswitch", "kill switch 置位")
    graylist = deps.control_plane.snapshot.graylist
    if graylist and event.author_user_id not in graylist:
        return _Outcome("skipped_graylist", "灰度名单未放行该用户")
    verdict = await moderation.precheck(f"{event.title}\n{event.content}")
    if not verdict.passed:
        return _Outcome("rejected_moderation", verdict.reason)
    low_value = decision.hard_low_value_post(
        event.title,
        event.content,
        event.images,
        deps.post_min_text_chars,
        deps.post_image_heavy_min_text_chars,
    )
    if low_value:
        return _Outcome(low_value, "新帖图片或文本未通过零成本检查")
    if event.content_type not in (1, 2):
        return _Outcome("skipped_decision", "未知帖子类型")
    return None


async def _read_post_context(
    event: PostTriggerEvent,
    deps: PipelineDeps,
    health: _RunHealth,
    stage: str,
    *,
    mark_done: bool = True,
) -> tuple[PostTriggerEvent | None, _Outcome | None]:
    if deps.post_context_fetcher is None:
        return None, _Outcome("failed", "新帖现场读取未装配")
    if not health.main_service_used:
        try:
            deps.breakers.main_service.before_call()
        except BreakerOpenError as exc:
            raise PostRetryError("主服务熔断，延后检查新帖") from exc
        health.main_service_used = True
    try:
        snapshot = await _timed(
            health.stage_ms,
            stage,
            deps.post_context_fetcher.fetch_post_context(event.post_id),
        )
        if snapshot is not None and snapshot.post.post_id != event.post_id:
            raise CommentFetchError("新帖现场与事件不匹配")
    except CommentFetchError as exc:
        health.main_service_failed = True
        raise PostRetryError("新帖现场暂不可用") from exc
    if snapshot is None:
        return None, _Outcome("skipped_decision", "帖子已不可见")
    if stop := await _post_activity_gate(snapshot, deps, mark_done=mark_done):
        return None, stop
    post = snapshot.post
    live = event.model_copy(
        update={
            "author_user_id": post.author_user_id,
            "content_type": post.content_type,
            "title": post.title,
            "content": post.content,
            "images": post.images,
        }
    )
    return live, await _post_text_gate(live, deps)


async def _post_activity_gate(
    snapshot: PostContextSnapshot, deps: PipelineDeps, *, mark_done: bool = True
) -> _Outcome | None:
    if snapshot.bot_ever_replied:
        outcome = _Outcome("skipped_idempotent", "主站确认该帖已有 Bot 公开回复")
    elif snapshot.has_mention_comment:
        outcome = _Outcome("skipped_post_has_mention", "交给被动点名入口")
    elif snapshot.human_reply_count > 0:
        outcome = _Outcome("skipped_human_replied", "现场已有真人回复")
    else:
        return None
    if mark_done:
        await _mark_post_done(snapshot.post.post_id, deps, outcome.decision)
    return outcome


async def _keep_post_lease(
    event: PostTriggerEvent,
    deps: PipelineDeps,
    owner: str,
    loss: asyncio.Event,
) -> None:
    interval = min(deps.post_lease_renew_seconds, deps.post_lease_ttl_seconds / 2)
    while True:
        await asyncio.sleep(interval)
        try:
            held = await idempotency.renew_post_lease(
                deps.kv,
                event.post_id,
                owner,
                deps.post_lease_ttl_seconds,
            )
        except Exception:
            logger.warning("新帖租约续期失败 postId=%s", event.post_id, exc_info=True)
            held = False
        if not held:
            loss.set()
            return


async def _confirm_post_lease(
    event: PostTriggerEvent,
    deps: PipelineDeps,
    owner: str,
    loss: asyncio.Event,
) -> None:
    if loss.is_set() or not await idempotency.renew_post_lease(
        deps.kv,
        event.post_id,
        owner,
        deps.post_lease_ttl_seconds,
    ):
        raise PostLeaseConflict("新帖租约已失效")


async def _execute_post(
    event: PostTriggerEvent, deps: PipelineDeps, health: _RunHealth
) -> _Outcome:
    if deps.control_plane.snapshot.kill:
        return _Outcome("skipped_killswitch", "kill switch 置位")
    if await _post_has_replied(event, deps):
        return _Outcome("skipped_idempotent", "新帖已有终态或持久回复记录")
    pending = await idempotency.load_pending_submission(deps.kv, event.post_id)
    if pending is None:
        if stop := await _post_budget_gate(deps):
            return stop

    owner = uuid4().hex
    if not await idempotency.acquire_post_lease(
        deps.kv, event.post_id, owner, deps.post_lease_ttl_seconds
    ):
        raise PostLeaseConflict("新帖正在被其他消费者处理")
    loss = asyncio.Event()
    renewal = asyncio.create_task(_keep_post_lease(event, deps, owner, loss))
    try:
        # 拿到租约后再次读持久状态，避免另一执行者刚结束就重新生成。
        if await _post_has_replied(event, deps):
            return _Outcome("skipped_idempotent", "新帖已有终态或持久回复记录")
        pending = await idempotency.load_pending_submission(deps.kv, event.post_id)
        if pending is not None:
            return await _recover_post_submission(event, deps, health, pending, owner, loss)
        occurred = _now(deps)
        if event.occurred_at:
            try:
                occurred = datetime.fromisoformat(event.occurred_at)
            except ValueError:
                logger.warning("新帖事件时间无法解析，使用完整窗口 postId=%s", event.post_id)
            if occurred.tzinfo is None:
                # 主站 LocalDateTime 均为校园本地时间（UTC+8），无时区偏移时不得误按 UTC 解析。
                occurred = occurred.replace(tzinfo=timezone(timedelta(hours=8)))
        remaining = max(
            0.0, deps.human_priority_window_seconds - (_now(deps) - occurred).total_seconds()
        )
        if remaining:
            await _timed(
                health.stage_ms, "human_priority_window", (deps.sleeper or asyncio.sleep)(remaining)
            )
        live, stop = await _read_post_context(event, deps, health, "post_context")
        if stop is not None:
            return stop
        assert live is not None
        if stop := await _post_budget_gate(deps):
            return stop
        if live.content_type == 1 and await idempotency.is_life_user_in_cooldown(
            deps.kv,
            live.author_user_id,
        ):
            return _Outcome("skipped_post_cooldown", "生活区作者仍在冷却")
        return await _generate_for_post(live, deps, health, owner, loss)
    finally:
        renewal.cancel()
        await asyncio.gather(renewal, return_exceptions=True)
        try:
            await idempotency.release_post_lease(deps.kv, event.post_id, owner)
        except Exception:
            logger.warning(
                "新帖租约释放失败，将按 TTL 到期 postId=%s", event.post_id, exc_info=True
            )


async def _post_generation_cost(
    deps: PipelineDeps,
    outcome: _Outcome,
    prompt_tokens: int,
    completion_tokens: int,
    on_date: date,
) -> None:
    outcome.prompt_tokens = prompt_tokens
    outcome.completion_tokens = completion_tokens
    outcome.cost_li = budget.estimate_cost_li(
        prompt_tokens,
        completion_tokens,
        deps.llm_input_price_per_mtok,
        deps.llm_output_price_per_mtok,
    )
    try:
        outcome.daily_cost_li_after = await budget.add_cost(
            deps.kv,
            outcome.cost_li,
            on_date,
            deps.cost_key_ttl_hours,
        )
    except Exception:
        logger.warning("新帖生成成本累加失败", exc_info=True)


async def _generate_for_post(
    event: PostTriggerEvent,
    deps: PipelineDeps,
    health: _RunHealth,
    owner: str,
    loss: asyncio.Event,
) -> _Outcome:
    cost_day = _now(deps).date()
    try:
        deps.breakers.llm.before_call()
    except BreakerOpenError:
        return _Outcome("failed_breaker", "LLM 熔断，主动回复静默")
    # 专业区冷场全部进入共享决策，风险门槛由决策器和程序共同执行。
    digest = context.format_text_with_images(
        context.truncate_head_tail(f"{event.title}\n{event.content}", 4_000),
        event.images,
    )
    persona_version = deps.control_plane.snapshot.persona_version or deps.persona.persona_version
    outcome = _Outcome(
        "failed", "新帖生成未完成", cost_tier="sufficient", persona_version=persona_version
    )
    health.llm_used = True
    generation_attempted = False
    try:
        result = await _timed(
            health.stage_ms,
            "decision",
            decision.decide(event, deps.llm, digest, "", entry_kind="post"),
        )
        outcome.mode = result.mode
        if not result.should_reply:
            outcome.decision, outcome.reason = "skipped_decision", result.reason
            return outcome

        # 新帖只组装公开主楼，没有评论摘要调用。
        with _timed_step(health.stage_ms, "context") as step:
            prepared = context.PreparedContext(b_text=f"公开新帖：{digest}", summary="", trigger="")
            _update_step_output(step, "context", prepared)
        evidence = await _retrieve_evidence(result, digest, event.post_id, prepared, deps, health)
        outcome.context_text = evidence.assembled.user_text
        outcome.truncations = (*evidence.assembled.truncations, *evidence.truncations)
        outcome.retrieval_degraded = evidence.reason is not None
        outcome.retrieval_degrade_reason = evidence.reason
        outcome.memory_degraded = (
            health.memory_failed or evidence.reason == "knowledge_breaker_open"
        )
        has_valid_policy = any(doc.doc_kind == "POLICY" for doc in evidence.documents)
        if _needs_evidence(result) and (
            not evidence.documents or (result.campus_fact and not has_valid_policy)
        ):
            outcome.decision = "skipped_no_evidence"
            outcome.reason = (
                "新帖涉及现行校规，生成前没有有效政策依据"
                if result.campus_fact and not has_valid_policy
                else "新帖需要查证，生成前没有可用资料"
            )
            outcome.prompt_tokens = outcome.completion_tokens = 0
            return outcome
        generation_attempted = True
        output = await _timed(
            health.stage_ms,
            "generation",
            generation.generate(
                event,
                result,
                deps.llm,
                evidence.assembled.user_text,
                deps.persona,
                evidence_available=bool(evidence.documents),
                input_price_per_mtok=deps.llm_input_price_per_mtok,
                output_price_per_mtok=deps.llm_output_price_per_mtok,
            ),
        )
    except LLMClientError as exc:
        health.llm_failed = True
        outcome.error = str(exc)
        if generation_attempted:
            outcome.generation_usage_complete = exc.usage_complete
            outcome.generation_validation_failed = exc.validation_failed
            if exc.prompt_tokens is not None and exc.completion_tokens is not None:
                await _post_generation_cost(
                    deps, outcome, exc.prompt_tokens, exc.completion_tokens, cost_day
                )
        return outcome
    await _post_generation_cost(
        deps, outcome, output.prompt_tokens, output.completion_tokens, cost_day
    )
    outcome.generation_usage_complete = output.usage_complete
    write_check = await _timed(
        health.stage_ms,
        "write_guard",
        _prepare_for_write(
            output,
            result,
            evidence,
            event.post_id,
            deps,
            health,
            max_units=1_000 if event.content_type == 2 else 500,
        ),
        as_type="guardrail",
    )
    outcome.retrieval_degrade_reason = write_check.reason
    outcome.retrieval_degraded = write_check.reason is not None
    outcome.leak_hits = write_check.leak_hits
    outcome.knowledge_source_ids = tuple(f"{doc.doc_kind}:{doc.doc_id}" for doc in write_check.used)
    if write_check.skip:
        outcome.decision, outcome.reason = "skipped_no_evidence", "新帖回复缺少有效引用或复核失败"
        return outcome

    # 生成期间可能已有真人回答、点名或编辑。现场未变才允许占冷却。
    try:
        live, stop = await _read_post_context(event, deps, health, "post_context_before_write")
        if stop:
            outcome.decision, outcome.reason = stop.decision, stop.reason
            return outcome
        assert live is not None
        if live != event or (
            decision.is_high_risk_post_conflict(live.title, live.content)
            and not (
                result.mode == "治理"
                and decision.is_obvious_recruitment_scam(live.title, live.content)
            )
        ):
            outcome.decision, outcome.reason = (
                "skipped_decision",
                "写前检查发现主帖已变更或存在争议",
            )
            return outcome
        await _confirm_post_lease(event, deps, owner, loss)
    except PostRetryError as exc:
        exc.outcome = outcome
        raise

    reply = output.reply.model_copy(update={"idempotency_key": str(uuid4())})
    scene, payload = reply.submission()
    cooldown_token = uuid4().hex if event.content_type == 1 else None
    pending: dict[str, object] = {
        "idempotency_key": reply.idempotency_key,
        "scene": scene,
        "payload": payload,
        "cooldown_token": cooldown_token,
        "author_user_id": event.author_user_id,
        "content_type": event.content_type,
        "post_title": live.title,
        "post_content": live.content,
        "mode": result.mode,
        "campus_fact": result.campus_fact,
        "needs_evidence": _needs_evidence(result),
        "cited_candidates": [
            {
                "doc_kind": doc.doc_kind,
                "doc_id": doc.doc_id,
                "source_version": doc.source_version,
            }
            for doc in write_check.used
        ],
        "fed_candidates": [
            {
                "doc_kind": doc.doc_kind,
                "doc_id": doc.doc_id,
                "source_version": doc.source_version,
            }
            for doc in evidence.documents
        ],
    }
    # 将租约核对、原请求保存和冷却占位放在同一次原子操作内，过期执行者不能覆盖新凭证。
    try:
        claim = await idempotency.save_pending_submission(
            deps.kv,
            event.post_id,
            pending,
            lease_owner=owner,
            cooldown_ttl_seconds=deps.post_life_user_cooldown_hours * 3_600,
        )
    except Exception as exc:
        raise PostRetryError("保存待提交凭证失败", outcome) from exc
    if claim == "lease_conflict":
        raise PostLeaseConflict("租约已失效或已有待确认提交", outcome)
    if claim == "cooldown":
        outcome.decision, outcome.reason = "skipped_post_cooldown", "写前生活区冷却已被占用"
        return outcome
    outcome.generated_content = reply.content
    return await _submit_post(event, deps, health, pending, reply, outcome, recovering=False)


async def _delete_pending_if_match(
    post_id: int,
    deps: PipelineDeps,
    pending: dict[str, object],
) -> None:
    key = f"{idempotency.POST_PENDING_SUBMIT_PREFIX}{post_id}"
    raw = await deps.kv.get(key)
    if raw:
        try:
            loaded = json.loads(raw)
        except ValueError:
            loaded = None
        if loaded == pending or (
            isinstance(loaded, dict)
            and loaded.get("idempotency_key") == pending.get("idempotency_key")
        ):
            await deps.kv.delete_if_equals(key, raw)


async def _query_post_submission(
    deps: PipelineDeps,
    health: _RunHealth,
    pending: dict[str, object],
) -> str:
    query = (
        deps.submission_status_checker.query_submission_status
        if deps.submission_status_checker is not None
        else getattr(deps.reply_writer, "query_submission_status", None)
    )
    if query is None:
        return ""
    health.main_service_used = True
    try:
        status = await _timed(
            health.stage_ms,
            "submission_status",
            query(pending["scene"], pending["idempotency_key"]),
        )
    except Exception:
        health.main_service_failed = True
        logger.warning("主站提交状态暂不可查询", exc_info=True)
        return ""
    if status is None:
        return ""
    return "SUCCEEDED" if status.committed else status.status.upper()


async def _finish_post_submission(
    event: PostTriggerEvent,
    deps: PipelineDeps,
    pending: dict[str, object],
    outcome: _Outcome,
    *,
    committed: bool,
) -> _Outcome:
    # 已提交先持久化终态；未提交只释放本次持有的冷却。
    if committed:
        await _mark_post_done(event.post_id, deps, "replied")
        outcome.decision, outcome.reason = "replied", "主站已确认提交"
        if outcome.cost_li is None:
            outcome.cost_li = outcome.prompt_tokens = outcome.completion_tokens = 0
    else:
        if pending["cooldown_token"]:
            await idempotency.release_life_user_cooldown(
                deps.kv,
                pending["author_user_id"],
                pending["cooldown_token"],
            )
        outcome.decision, outcome.reason = "failed", "主站明确未提交新帖回复"
    await _delete_pending_if_match(event.post_id, deps, pending)
    return outcome


async def _reverify_pending_evidence(
    deps: PipelineDeps,
    health: _RunHealth,
    pending: dict[str, object],
) -> bool:
    """补交前复核曾送入生成的全部资料及引用资料是否仍有效、未改版且未撤回。"""
    raw_cited = pending.get("cited_candidates")
    raw_fed = pending.get("fed_candidates")
    campus_fact = bool(pending.get("campus_fact", False))
    needs_evidence = bool(pending.get("needs_evidence", False))
    combined_raw: list[object] = []
    if isinstance(raw_fed, list):
        combined_raw.extend(raw_fed)
    if isinstance(raw_cited, list):
        combined_raw.extend(raw_cited)
    if not combined_raw:
        return not (campus_fact or needs_evidence)
    seen_keys: set[tuple[str, str]] = set()
    candidates_list: list[KnowledgeCandidate] = []
    for item in combined_raw:
        cand = KnowledgeCandidate.model_validate(item)
        if cand.key not in seen_keys:
            seen_keys.add(cand.key)
            candidates_list.append(cand)
    candidates = tuple(candidates_list)
    if deps.knowledge_source is None:
        return False
    current = await _resolve_current(deps, health, candidates, "knowledge_recheck_before_resubmit")
    if current is None:
        return False
    by_key = {doc.key: doc for doc in current}
    on_date = knowledge.campus_date()
    for candidate in candidates:
        doc = by_key.get(candidate.key)
        if (
            doc is None
            or doc.source_version != candidate.source_version
            or doc.validity_invalid
            or not knowledge.is_policy_applicable(doc, on_date, "")
        ):
            return False
    if campus_fact:
        cited_keys = (
            {KnowledgeCandidate.model_validate(item).key for item in raw_cited}
            if isinstance(raw_cited, list)
            else seen_keys
        )
        valid_cited_policies = sum(
            1 for key in cited_keys if (doc := by_key.get(key)) and doc.doc_kind == "POLICY"
        )
        if valid_cited_policies == 0:
            return False
    return True


async def _recover_post_submission(
    event: PostTriggerEvent,
    deps: PipelineDeps,
    health: _RunHealth,
    pending: dict[str, object],
    owner: str,
    loss: asyncio.Event,
) -> _Outcome:
    payload = pending.get("payload")
    scene = pending.get("scene")
    key = pending.get("idempotency_key")
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("content"), str)
        or scene not in ("comment-send", "answer-publish")
        or not isinstance(key, str)
        or not isinstance(pending.get("author_user_id"), int)
        or not isinstance(pending.get("cooldown_token"), (str, type(None)))
    ):
        raise PostRetryError("待提交凭证格式无效")
    try:
        reply = generation.GeneratedReply(
            post_id=event.post_id,
            content=payload["content"],
            entry_kind="post",
            is_post_answer=scene == "answer-publish",
            idempotency_key=key,
        )
    except ValueError as exc:
        raise PostRetryError("待提交凭证 UUID 无效") from exc
    if reply.submission() != (scene, payload):
        raise PostRetryError("待提交凭证与当前帖子不一致")
    outcome = _Outcome("failed", "待恢复新帖提交", generated_content=reply.content)
    status = await _query_post_submission(deps, health, pending)
    if status in ("COMPLETED", "SUCCEEDED", "FAILED"):
        return await _finish_post_submission(
            event,
            deps,
            pending,
            outcome,
            committed=status != "FAILED",
        )
    if status != "UNCONFIRMED" or deps.control_plane.snapshot.kill:
        raise PostRetryError("待提交结果仍未知，保留原凭证与冷却", outcome)

    # 复检只能决定是否补交。首包仍可能落库，凭证和冷却由主站的终态结果结算。
    live, stop = await _read_post_context(
        event, deps, health, "post_context_before_resubmit", mark_done=False
    )
    if stop is not None:
        raise PostRetryError(f"{stop.reason}，停止补交并等待原提交确认", outcome)
    assert live is not None
    saved_title = pending.get("post_title")
    saved_content = pending.get("post_content")
    saved_mode = pending.get("mode")
    if (
        (isinstance(saved_title, str) and live.title != saved_title)
        or (isinstance(saved_content, str) and live.content != saved_content)
        or (
            decision.is_high_risk_post_conflict(live.title, live.content)
            and not (
                saved_mode == "治理"
                and decision.is_obvious_recruitment_scam(live.title, live.content)
            )
        )
    ):
        raise PostRetryError("主帖已变更或存在争议，停止补交并等待原提交确认", outcome)
    if not await _reverify_pending_evidence(deps, health, pending):
        raise PostRetryError("引用资料已失效或版本变化，停止补交并等待原提交确认", outcome)

    # 兼容旧格式中尚未占用冷却的凭证。遇到其他帖占用时只等原提交结果。
    cooldown_token = pending.get("cooldown_token")
    if scene == "comment-send" and isinstance(cooldown_token, str):
        cooldown_key = f"{idempotency.POST_COOLDOWN_KEY_PREFIX}{pending['author_user_id']}"
        holder = await deps.kv.get(cooldown_key)
        if holder != cooldown_token:
            acquired = await idempotency.try_acquire_life_user_cooldown(
                deps.kv,
                int(pending["author_user_id"]),
                cooldown_token,
                ttl_seconds=deps.post_life_user_cooldown_hours * 3_600,
            )
            if not acquired:
                raise PostRetryError("生活区冷却已被其他帖子占用，等待原提交确认", outcome)

    await _confirm_post_lease(event, deps, owner, loss)
    # 复检通过后，用原 UUID v4 和原请求体安全补交。
    return await _submit_post(event, deps, health, pending, reply, outcome, recovering=True)


async def _submit_post(
    event: PostTriggerEvent,
    deps: PipelineDeps,
    health: _RunHealth,
    pending: dict[str, object],
    reply: generation.GeneratedReply,
    outcome: _Outcome,
    *,
    recovering: bool,
) -> _Outcome:
    try:
        await _timed(health.stage_ms, "write", deps.reply_writer.write_reply(reply), as_type="tool")
    except ReplyWriteError as exc:
        outcome.error = str(exc)
        if getattr(exc, "definite_not_committed", False):
            if recovering:
                # 补交被拒无法单独证明首包未落库，必须查主站凭证：仅确认 FAILED 才释冷却与删凭证。
                status = await _query_post_submission(deps, health, pending)
                if status in ("COMPLETED", "SUCCEEDED"):
                    return await _finish_post_submission(
                        event, deps, pending, outcome, committed=True
                    )
                if status == "FAILED":
                    return await _finish_post_submission(
                        event, deps, pending, outcome, committed=False
                    )
                raise PostRetryError("补交被拒但原提交状态未决，保留原凭证与冷却", outcome) from exc
            return await _finish_post_submission(event, deps, pending, outcome, committed=False)
        health.main_service_failed = True
        status = await _query_post_submission(deps, health, pending)
        if status in ("COMPLETED", "SUCCEEDED", "FAILED"):
            return await _finish_post_submission(
                event,
                deps,
                pending,
                outcome,
                committed=status != "FAILED",
            )
        raise PostRetryError("新帖写入结果未知，保留原凭证与冷却", outcome) from exc
    return await _finish_post_submission(event, deps, pending, outcome, committed=True)
