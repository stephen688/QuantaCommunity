"""被动回复的入口，统一记录决策和运行轨迹。"""

import logging
import time
from collections.abc import Awaitable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TypeVar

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
from quanta_bot.pipeline.ports import (
    CommentFetchError,
    CommentTreeFetcher,
    KnowledgeDocument,
    KnowledgeResolver,
    KnowledgeRetriever,
    LLMClient,
    LLMClientError,
    PostThread,
    ReplyWriteError,
    ReplyWriter,
    RunTrace,
    RunTracer,
    Summarizer,
)
from quanta_bot.pipeline.trigger import TriggerEvent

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


async def _timed(stages: dict[str, int], name: str, operation: Awaitable[ResultType]) -> ResultType:
    """记录实际执行阶段的处理耗时，失败也保留该阶段时长。"""
    started = time.monotonic()
    try:
        return await operation
    finally:
        stages[name] = round((time.monotonic() - started) * 1000)


async def run(event: TriggerEvent, deps: PipelineDeps) -> Decision:
    """跑一条触发事件的完整被动链路，返回终态决策值（单出口统一审计+上报）。"""
    started_at = time.monotonic()  # ① 管线计时：不包含MQ排队和主服务异步终审
    outcome = await _execute(event, deps)  # 执行链路各分支
    duration_ms = round((time.monotonic() - started_at) * 1000)
    logger.info(
        "bot_pipeline_result commentId=%s decision=%s durationMs=%s stageMs=%s",
        event.comment_id,
        outcome.decision,
        duration_ms,
        outcome.stage_ms,
    )
    await deps.audit.record(  # 记录决策日志
        DecisionLogEntry(
            comment_id=event.comment_id,
            decision=outcome.decision,
            mode=outcome.mode,
            reason=outcome.reason,
            duration_ms=duration_ms,
            cost_li=outcome.cost_li,
        )
    )
    await deps.tracer.record(  # 上报运行跟踪
        RunTrace(
            comment_id=event.comment_id,
            post_id=event.post_id,
            trace_id=current_trace_id(),
            event_id=current_event_id() or event.event_id,
            trigger_content=event.content,
            decision=outcome.decision,
            mode=outcome.mode,
            reason=outcome.reason,
            context_text=outcome.context_text,
            generated_content=outcome.generated_content,
            prompt_tokens=outcome.prompt_tokens,
            completion_tokens=outcome.completion_tokens,
            generation_usage_complete=outcome.generation_usage_complete,
            generation_validation_failed=outcome.generation_validation_failed,
            cost_li=outcome.cost_li,
            daily_cost_li_after=outcome.daily_cost_li_after,
            error=outcome.error,
            truncations=outcome.truncations,
            persona_version=outcome.persona_version,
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
    )
    return outcome.decision


async def _execute(event: TriggerEvent, deps: PipelineDeps) -> _Outcome:
    """结算本次调用过的依赖；域内任一关键调用失败即记一次失败。"""
    health = _RunHealth()
    try:
        outcome = await _execute_inner(event, deps, health)
        outcome.stage_ms = health.stage_ms
        return outcome
    finally:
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
        floors = None
        summarize_thread = decision.requests_thread_summary(event.content)
        if summarize_thread:
            try:
                floors = await deps.comment_tree.fetch_floors(event.post_id)
            except CommentFetchError as exc:
                logger.warning(
                    "全帖楼层读取失败，沿用当前回复链 commentId=%s: %s", event.comment_id, exc
                )
                health.main_service_failed = True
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
        documents: list[KnowledgeDocument] = []
        retrieval_lines: list[str] = []
        needs_evidence = decision_result.need_retrieval or decision_result.campus_fact
        # 短期段和整帖摘要只准备一次，资料额度按渲染后的剩余空间计算。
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
        if needs_evidence:
            retrieval_query = (decision_result.retrieval_query.strip() or event.content)[:1000]
            if deps.retriever is None or deps.knowledge_source is None:
                retrieval_reason = "knowledge_unconfigured"
            else:
                try:
                    deps.breakers.memory.before_call()
                    health.memory_used = True
                    candidates = await _timed(
                        health.stage_ms,
                        "knowledge_search",
                        deps.retriever.retrieve_candidates(
                            retrieval_query,
                            limit=min(50, max(10, deps.rag_fragment_limit * 4)),
                        ),
                    )
                except BreakerOpenError:
                    memory_degraded = True
                    retrieval_reason = "knowledge_breaker_open"
                except Exception as exc:
                    logger.warning("知识索引查询失败 commentId=%s: %s", event.comment_id, exc)
                    memory_degraded = True
                    health.memory_failed = True
                    retrieval_reason = "knowledge_index_failed"
                else:
                    try:
                        resolved = (
                            await _timed(
                                health.stage_ms,
                                "knowledge_resolve",
                                deps.knowledge_source.resolve_knowledge(candidates),
                            )
                            if candidates
                            else ()
                        )
                    except Exception as exc:
                        logger.warning("知识回源失败 commentId=%s: %s", event.comment_id, exc)
                        health.main_service_failed = True
                        retrieval_reason = "knowledge_resolve_failed"
                    else:
                        eligible = knowledge.eligible_evidence(
                            candidates,
                            resolved,
                            event.post_id,
                            decision_result.historical_date or knowledge.campus_date(),
                            prefer_policy=decision_result.campus_fact,
                            query=retrieval_query,
                            evidence_terms=decision_result.evidence_terms,
                        )
                        policy_hit = decision_result.campus_fact and any(
                            doc.doc_kind == "POLICY" for doc in eligible
                        )
                        evidence_budget = context.compute_evidence_budget(
                            prepared, policy_hit=policy_hit
                        )
                        documents, retrieval_lines, retrieval_trunc = knowledge.render_evidence(
                            eligible,
                            deps.rag_fragment_limit,
                            query=retrieval_query,
                            evidence_terms=decision_result.evidence_terms,
                            budget=evidence_budget,
                        )
                        if (
                            policy_hit
                            and not any(doc.doc_kind == "POLICY" for doc in documents)
                            and len("\n".join(retrieval_lines)) > context.RESERVED_BUDGET
                        ):
                            # 政策全部被淘汰时，用全部社区候选按 1,000 基线重排，并保留首轮政策淘汰/冲突留痕。
                            answers = [doc for doc in eligible if doc.doc_kind != "POLICY"]
                            documents, retrieval_lines, answer_trunc = knowledge.render_evidence(
                                answers,
                                deps.rag_fragment_limit,
                                query=retrieval_query,
                                evidence_terms=decision_result.evidence_terms,
                                budget=min(context.RESERVED_BUDGET, evidence_budget),
                            )
                            answer_labels = {f"来源 {doc.doc_id}" for doc in answers}
                            retrieval_trunc = (
                                *(
                                    record
                                    for record in retrieval_trunc
                                    if record.what not in answer_labels
                                ),
                                *answer_trunc,
                            )
                        if not documents:
                            retrieval_reason = "no_eligible_evidence"
        assembled = context.finalize_context(prepared, retrieval_lines=retrieval_lines)
        if assembled.evidence_count < len(documents):
            documents = documents[: assembled.evidence_count]
            if not documents:
                retrieval_reason = "evidence_exceeds_context_budget"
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
        if documents and deps.knowledge_source is not None and not output.is_fallback:
            used_documents = knowledge.used_evidence(output.cited_indices, documents)
            if decision_result.campus_fact and not used_documents:
                retrieval_reason = "no_cited_evidence"
                output.reply.content = generation.unavailable_evidence(
                    True, decision_result.retrieval_query
                )
                output.is_fallback = True
            else:
                # 模型可能依赖未声明的原文。复核全部输入，出处只显示模型明确选择的项。
                try:
                    current = await _timed(
                        health.stage_ms,
                        "knowledge_recheck",
                        deps.knowledge_source.resolve_knowledge(documents),
                    )
                except Exception as exc:
                    logger.warning("知识提交前复核失败 commentId=%s: %s", event.comment_id, exc)
                    health.main_service_failed = True
                    retrieval_reason = "knowledge_recheck_failed"
                    current = ()
                still_eligible = knowledge.eligible_evidence(
                    documents,
                    current,
                    event.post_id,
                    decision_result.historical_date or knowledge.campus_date(),
                )
                if len(still_eligible) != len(documents):
                    retrieval_reason = retrieval_reason or "source_changed_before_submit"
                    used_documents = []
                    output.reply.content = generation.unavailable_evidence(
                        decision_result.campus_fact, decision_result.retrieval_query
                    )
                    output.is_fallback = True
        notice = "" if output.is_fallback else assembled.summary_notice
        comment_limit = 1_000 if event.answer_id is not None else 500
        if not output.is_fallback and (documents or notice):
            output.reply.content = knowledge.format_citations(
                output.reply.content,
                used_documents,
                notice=notice,
                max_units=comment_limit,
                remove_labels=bool(documents),
            )
        # ⑪ 泄漏扫描（第三道审核，写库前）→ 命中替换但不断流
        sanitized = leak_scan.sanitize(output.reply.content, deps.leak_extra_patterns)
        if sanitized.hits:
            logger.warning("输出泄漏扫描命中（已脱敏）：%s", sanitized.hits)
        output.reply.content = sanitized.content
        if used_documents or notice:
            # 脱敏可能增加长度，给已经扫描过的出处与覆盖提示保留同样的空间。
            body, separator, note = output.reply.content.rpartition("\n\n")
            if separator:
                output.reply.content = knowledge.fit_reply(body, note, comment_limit)
        leak_hits = sanitized.hits
        await _timed(health.stage_ms, "write", deps.reply_writer.write_reply(output.reply))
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
