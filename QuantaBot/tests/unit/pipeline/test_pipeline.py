"""用 fake 外部依赖和真实 SQLite 验证评论回复链路。"""

import json
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from quanta_bot.crosscutting import budget
from quanta_bot.crosscutting.breaker import BreakerSet, CircuitBreaker
from quanta_bot.crosscutting.killswitch import SWITCH_KILL_KEY, ControlPlane
from quanta_bot.infra.audit_db import SQLiteAudit
from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.infra.kv import InMemoryKV
from quanta_bot.infra.main_service import FakeCommentTreeFetcher, FakeReplyWriter
from quanta_bot.infra.tracing import NullTracer
from quanta_bot.memory import dialogue
from quanta_bot.pipeline import knowledge
from quanta_bot.pipeline.context import LLMSummarizer
from quanta_bot.pipeline.persona import PersonaLibrary
from quanta_bot.pipeline.pipeline import PipelineDeps, run
from quanta_bot.pipeline.ports import (
    AnswerSummary,
    CommentFetchError,
    CommentNode,
    KnowledgeCandidate,
    KnowledgeDocument,
    LLMClientError,
    LLMResult,
    PostSummary,
    PostThread,
    ReplyWriteError,
    RunTrace,
)
from quanta_bot.pipeline.trigger import TriggerEvent

# 合法决策 JSON 剧本（决策层 v2 真实化后，replied 路径首位 LLM 响应必须是它）
_DECISION_JSON = (
    '{"should_reply": true, "mode": "生活玩梗", "confidence": 0.9, "reason": "真诚求助"}'
)
_SUMMARY_JSON = (
    '{"topic":"水位前讨论","conclusions":[],"disputes":[],"unanswered_questions":[],"key_facts":[]}'
)


class SpyTracer:
    """trace 间谍（断言上报形状——不 mock 业务，只观测）。"""

    def __init__(self) -> None:
        self.traces: list[RunTrace] = []

    async def record(self, trace: RunTrace) -> None:
        self.traces.append(trace)


class ExplodingLLM:
    """模拟 DeepSeek 超时/故障（兼容决策层轻量调用的 json_mode/max_tokens 参数）。"""

    async def complete(
        self, system: str, user: str, *, json_mode: bool = False, max_tokens: int | None = None
    ):
        raise LLMClientError("DeepSeek 调用失败：timeout")


class DecisionThenExplodeLLM:
    """首次调用返回合法决策 JSON、第二次抛 LLMClientError（决策成功后生成阶段故障）。"""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self, system: str, user: str, *, json_mode: bool = False, max_tokens: int | None = None
    ) -> LLMResult:
        self.calls += 1
        if self.calls == 1:
            return LLMResult(content=_DECISION_JSON, prompt_tokens=500, completion_tokens=100)
        raise LLMClientError("DeepSeek 调用失败：生成超时")


class CountingFetcher:
    """评论树拉取计数间谍（硬规则前置断言：拦截发生时 fetch_context/fetch_floors 零调用）。"""

    def __init__(self) -> None:
        self.count = 0

    async def fetch_context(self, event: TriggerEvent) -> PostThread:
        self.count += 1
        return PostThread(
            post=PostSummary(post_id=event.post_id, author_user_id=1, title="计数", content="计数")
        )

    async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
        self.count += 1
        return ()


def _m3_deps(
    llm=None,
    tree=None,
    *,
    tracer=None,
    writer=None,
    kv=None,
    tmp_path: Path | None = None,
) -> PipelineDeps:
    """装配 fake 依赖和真实 SQLite 审计。"""
    store_kv = kv or InMemoryKV()
    store_llm = llm or FakeLLM()
    persona = PersonaLibrary()
    audit_dir = tmp_path or Path(tempfile.mkdtemp(prefix="quantabot-test-"))  # 无 fixture 用例兜底
    return PipelineDeps(
        kv=store_kv,
        audit=SQLiteAudit(str(audit_dir / "m3.db")),
        reply_writer=writer or FakeReplyWriter(),
        llm=store_llm,
        tracer=tracer or SpyTracer(),
        control_plane=ControlPlane(store_kv),
        comment_tree=tree or FakeCommentTreeFetcher(),
        persona=persona,
        summarizer=LLMSummarizer(store_llm),
    )


def _event(
    content: str,
    comment_id: int = 1,
    *,
    post_id: int = 10,
    commenter_user_id: int = 42,
    mentioned_bot: bool = True,
) -> TriggerEvent:
    """构造同帖评论触发事件。"""
    return TriggerEvent(
        event_id=f"evt-{comment_id}",
        comment_id=comment_id,
        post_id=post_id,
        commenter_user_id=commenter_user_id,
        content=content,
        mentioned_bot=mentioned_bot,
    )


def _decision_json_with_add() -> str:
    """模拟旧模型多返回个人记忆写入指令。"""
    return (
        '{"should_reply": true, "mode": "情绪陪伴", "confidence": 0.9, "reason": "求安慰",'
        ' "memory_ops": [{"op": "ADD", "type": "project",'
        ' "content": "用户在准备 2026 春季学期期末考试", "why": "动态"}]}'
    )


def captured_trace(deps: PipelineDeps) -> RunTrace:
    """取最近一次上报的 RunTrace（SpyTracer 轨迹末位——单 run 测试口径）。"""
    assert deps.tracer.traces, "链路未上报任何 RunTrace"
    return deps.tracer.traces[-1]


async def test_ordinary_reply_does_not_query_or_write_personal_memory() -> None:
    llm = FakeLLM(responses=[_decision_json_with_add(), "校赛现场一定很热闹"])
    deps = _m3_deps(llm)
    assert await run(_event("@框框 我上周去看了校赛"), deps) == "replied"
    assert "候选记忆" not in llm.calls[0]["user"]
    assert "用户在准备 2026 春季学期期末考试" not in llm.calls[-1]["user"]
    assert await dialogue.read_chain(deps.kv, 10) == ()
    assert deps.reply_writer.written


async def test_followup_stays_on_visible_branch() -> None:
    class BranchFetcher(FakeCommentTreeFetcher):
        async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
            raise AssertionError("普通追问不应读取全帖")

    fetched = BranchFetcher(
        post=PostSummary(post_id=10, author_user_id=1, title="选专业", content="请教流程"),
        chain=(
            CommentNode(comment_id=5, user_id=8, content="辅修要先提交申请"),
            CommentNode(comment_id=6, user_id=42, content="@框框 那跨院呢"),
        ),
        bot_history=(CommentNode(comment_id=4, user_id=99, content="转专业分支的 Bot 历史"),),
    )
    deps = _m3_deps(FakeLLM(responses=[_DECISION_JSON, "可以问教务处"]), tree=fetched)
    await dialogue.append_turn(
        deps.kv,
        10,
        dialogue.DialogueTurn(
            turn_id=3, reply_content="待审的转专业回复", created_at=datetime.now(UTC)
        ),
        48,
    )
    assert await run(_event("@框框 那跨院呢", comment_id=6), deps) == "replied"
    prompt = captured_trace(deps).context_text
    assert "辅修要先提交申请" in prompt
    assert "那跨院呢" in prompt
    assert "转专业" not in prompt
    assert len(deps.llm.calls) == 2  # 决策与生成各一次


async def test_trigger_waterline_excludes_floors_after_trigger_comment() -> None:
    """触发评论 100 的上下文不得穿越到后发楼层 101。"""
    trigger_comment = CommentNode(
        comment_id=100,
        user_id=42,
        content="@框框 请总结整帖",
        create_time="2026-09-19 10:00:00",
    )
    floors = (
        CommentNode(
            comment_id=99,
            user_id=7,
            content="触发前楼层 99",
            create_time="2026-09-19 09:59:00",
        ),
        trigger_comment,
        CommentNode(
            comment_id=101,
            user_id=8,
            content="触发后楼层 101，不得进入上下文",
            create_time="2026-09-19 10:01:00",
        ),
    )
    tree = FakeCommentTreeFetcher(
        post=PostSummary(post_id=10, author_user_id=1, title="水位测试", content="同帖讨论"),
        chain=(trigger_comment,),
        floors=floors,
    )
    tracer = SpyTracer()
    thread_decision = json.dumps(
        {**json.loads(_DECISION_JSON), "scope": "thread"}, ensure_ascii=False
    )
    llm = FakeLLM(responses=[thread_decision, _SUMMARY_JSON, "水位测试回复"])
    deps = _m3_deps(llm, tree=tree, tracer=tracer)

    result = await run(_event("@框框 请总结整帖", comment_id=100), deps)

    assert result == "replied"
    summary_input = llm.calls[1]["user"]
    assert "触发后楼层 101，不得进入上下文" not in summary_input
    assert "触发前楼层 99" in summary_input
    assert trigger_comment.content not in summary_input
    assert "水位前讨论" in (tracer.traces[-1].context_text or "")
    assert "本次摘要覆盖全部 1 条可见评论。" in deps.reply_writer.written[0].content


async def test_thread_summary_submission_preserves_coverage_with_citations() -> None:
    trigger = CommentNode(comment_id=40, user_id=42, content="@框框 请总结整帖并查一下校规")
    tree = FakeCommentTreeFetcher(
        post=PostSummary(post_id=10, author_user_id=1, title="讨论", content="讨论正文"),
        chain=(trigger,),
        floors=tuple(
            CommentNode(comment_id=index, user_id=9, content=f"第{index}条：" + "讨论内容" * 118)
            for index in range(1, 30)
        ),
    )
    doc = KnowledgeDocument(
        doc_kind="POLICY",
        doc_id="campus-rules",
        source_version="v1",
        title="校规",
        content="请保持礼貌。",
    )
    draft = json.dumps({"reply": "讨论总结😀" * 150, "citations": [1]}, ensure_ascii=False)
    thread_policy_decision = json.dumps(
        {**json.loads(_decision_json_retrieval()), "scope": "thread"}, ensure_ascii=False
    )
    llm = FakeLLM(responses=[thread_policy_decision, _SUMMARY_JSON, draft])
    deps = _m3_deps(llm, tree=tree)
    deps.retriever = deps.knowledge_source = _FakeRetriever((doc,))
    assert await run(_event(trigger.content, comment_id=40), deps) == "replied"
    reply = deps.reply_writer.written[0].content
    assert len(reply.encode("utf-16-le")) // 2 <= 500
    assert "本次摘要覆盖最早的 24 条可见评论，共 29 条。" in reply
    assert "campus-rules" in reply


@pytest.mark.parametrize("read_failed", [True, False])
async def test_thread_summary_reports_branch_fallback(read_failed: bool) -> None:
    class SummaryTree(FakeCommentTreeFetcher):
        async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
            if read_failed:
                raise CommentFetchError("整帖读取失败")
            return (CommentNode(comment_id=1, user_id=9, content="另一分支内容"),)

    generation = "当前分支在讨论报名。"
    thread_decision = json.dumps(
        {**json.loads(_DECISION_JSON), "scope": "thread"}, ensure_ascii=False
    )
    responses = (
        [thread_decision, generation]
        if read_failed
        else [thread_decision, "坏", "仍坏", generation]
    )
    llm = FakeLLM(responses=responses)
    deps = _m3_deps(llm, tree=SummaryTree())
    assert await run(_event("@框框 总结整帖", comment_id=8), deps) == "replied"
    assert "这次只能概括当前讨论分支" in deps.reply_writer.written[0].content
    assert "另一分支内容" not in llm.calls[-1]["user"]


async def test_low_value_hard_rule_skips_before_fetch() -> None:
    """硬规则在拉取前拦截：零 LLM 调用、零评论树调用、决策=skipped_low_value。"""
    llm = FakeLLM()
    fetcher_calls = CountingFetcher()
    deps = _m3_deps(llm, fetcher_calls)
    decision = await run(_event("@框框 哈哈哈哈哈"), deps)
    assert decision == "skipped_low_value"
    assert llm.calls == [] and fetcher_calls.count == 0


async def test_decision_not_worth_replying_skips_silently() -> None:
    """LLM 判不值得回 → skipped_decision（决策日志诚实留痕，静默不回）。"""
    llm = FakeLLM(
        responses=[
            '{"should_reply": false, "mode": "生活玩梗", "confidence": 0.7, "reason": "纯凑热闹"}'
        ]
    )
    decision = await run(_event("@框框 今天食堂好像换了新窗口"), _m3_deps(llm))
    assert decision == "skipped_decision"


async def test_explicit_preference_comment_replies_without_sync_attempt() -> None:
    deps = _m3_deps(FakeLLM(responses=[_DECISION_JSON, "收到"]))
    legacy_recorder = AsyncMock()
    deps.preference_recorder = legacy_recorder
    assert await run(_event("@框框 以后多推荐篮球帖"), deps) == "replied"
    legacy_recorder.record_preference.assert_not_awaited()
    assert len(deps.reply_writer.written) == 1
    assert not captured_trace(deps).memory_degraded


async def test_trace_records_truncations_and_persona_version() -> None:
    """RunTrace 保留主楼截断与人格版本。"""
    # 超预算场景：12000 字主楼超 B 通道预算 → 保头尾掐中间并留痕（远区恒空=摘要零调用）
    huge_post = PostSummary(
        post_id=10, author_user_id=1, title="超长主楼", content="主楼内容" * 3000
    )
    deps = _m3_deps(
        FakeLLM(responses=[_DECISION_JSON, "已总结"]),
        tree=FakeCommentTreeFetcher(
            post=huge_post,
            chain=(CommentNode(comment_id=1, user_id=42, content="@框框 这帖子太长了帮我总结下"),),
        ),
    )
    decision = await run(_event("@框框 这帖子太长了帮我总结下"), deps)
    assert decision == "replied"
    trace = captured_trace(deps)
    assert trace.truncations  # 截断留痕非空
    assert any(item.channel == "B" and "主楼" in item.what for item in trace.truncations)
    assert trace.persona_version == deps.persona.persona_version  # 人格版本指纹在场


async def test_reply_flows_to_writer_with_audit_and_trace(tmp_path) -> None:
    """验收 1 演进：@ 消息 → 写库 1 条（带 AI 标识）+ 决策日志 replied + trace 含成本。"""
    deps = _m3_deps(
        FakeLLM(responses=[_DECISION_JSON, "选课方面我可以帮你梳理～"]), tmp_path=tmp_path
    )
    result = await run(_event("@框框 帮我选课", comment_id=1), deps)
    assert result == "replied"
    assert len(deps.reply_writer.written) == 1
    assert deps.reply_writer.written[0].content.startswith("[框框·AI 学长]")
    assert deps.reply_writer.written[0].reply_to_comment_id == 1
    entries = await deps.audit.fetch_entries()
    assert [entry.decision for entry in entries] == ["replied"]
    assert entries[0].mode == "生活玩梗"
    # 成本键：FakeLLM 500/100 → estimate 8 厘
    today = datetime.now(UTC).date()
    assert await budget.read_cost(deps.kv, today) == 8
    assert "8 厘" in entries[0].reason
    # trace 埋点
    assert [trace.decision for trace in deps.tracer.traces] == ["replied"]
    assert deps.tracer.traces[0].cost_li == 8
    assert deps.tracer.traces[0].generated_content is not None


async def test_duplicate_comment_id_not_rewritten(tmp_path) -> None:
    """验收 2：重投同 comment_id → 写库不重复 + skipped_idempotent。"""
    deps = _m3_deps(FakeLLM(responses=[_DECISION_JSON, "重复投递测试回复"]), tmp_path=tmp_path)
    event = _event("@框框 帮我选课", comment_id=1)
    await run(event, deps)
    await run(event, deps)
    assert len(deps.reply_writer.written) == 1
    entries = await deps.audit.fetch_entries()
    assert [entry.decision for entry in entries] == ["replied", "skipped_idempotent"]


async def test_sensitive_content_blocked_zero_reply(tmp_path) -> None:
    """验收 3：违规文本 → 预检拦截、写库零调用、rejected_moderation。"""
    deps = _m3_deps(tmp_path=tmp_path)
    result = await run(_event("@框框 这里有测试敏感词", comment_id=2), deps)
    assert result == "rejected_moderation"
    assert deps.reply_writer.written == []
    entries = await deps.audit.fetch_entries()
    assert [entry.decision for entry in entries] == ["rejected_moderation"]
    assert deps.tracer.traces[0].generated_content is None


async def test_not_mentioned_skipped_before_idempotency(tmp_path) -> None:
    """未命中 @ → 链路不进入（幂等键不落）。"""
    deps = _m3_deps(tmp_path=tmp_path)
    result = await run(_event("纯聊天没 @", comment_id=3, mentioned_bot=False), deps)
    assert result == "skipped_not_mentioned"
    assert deps.reply_writer.written == []
    assert await deps.kv.get("quantabot:idem:3") is None


async def test_structured_mention_flag_is_primary(tmp_path) -> None:
    """C-4 主判定：mentioned_bot=False 且文本无 @ → 不进链路；mentioned_bot=False 但文本兜底命中 → 进链路（降级路径）。"""
    deps = _m3_deps(FakeLLM(responses=[_DECISION_JSON, "文本兜底路径测试回复"]), tmp_path=tmp_path)
    # 兜底命中：结构化标记缺失（前端旧版本），文本含 @
    result = await run(_event("@框框 文本兜底命中", comment_id=7, mentioned_bot=False), deps)
    assert result == "replied"
    # 双未命中
    result = await run(_event("没有标记也没有艾特", comment_id=8, mentioned_bot=False), deps)
    assert result == "skipped_not_mentioned"


async def test_kill_switch_short_circuits_before_idempotency(tmp_path) -> None:
    """G5（M2 生效部分）：kill 置位 → 短路不回，幂等键不占（置位期间零新回复）。"""
    deps = _m3_deps(tmp_path=tmp_path)
    await deps.kv.set(SWITCH_KILL_KEY, "true", ttl_seconds=60)
    await deps.control_plane.refresh()
    result = await run(_event("@框框 hi", comment_id=4), deps)
    assert result == "skipped_killswitch"
    assert deps.reply_writer.written == []
    assert await deps.kv.get("quantabot:idem:4") is None
    entries = await deps.audit.fetch_entries()
    assert [entry.decision for entry in entries] == ["skipped_killswitch"]


async def test_llm_failure_records_failed_zero_reply(tmp_path) -> None:
    """红线 §0.3：LLM 失败 → failed 静默不回（写库零调用，日志与 trace 留痕）。"""
    deps = _m3_deps(ExplodingLLM(), tmp_path=tmp_path)
    result = await run(_event("@框框 帮我看看这道题", comment_id=5), deps)
    assert result == "failed"
    assert deps.reply_writer.written == []
    entries = await deps.audit.fetch_entries()
    assert entries[0].decision == "failed"
    assert "timeout" in entries[0].reason
    assert deps.tracer.traces[0].error == "DeepSeek 调用失败：timeout"
    assert deps.tracer.traces[0].decision == "failed"


async def test_question_guard_failure_keeps_known_cost_and_does_not_write(tmp_path) -> None:
    """格式护栏二次仍违规：失败静默不写，但两次已知 usage 记入原日期键。"""
    llm = FakeLLM(
        responses=[
            _DECISION_JSON,
            "你今晚就要交？能等到明天吗？",
            "你要交纸质版吗？电子版也可以吗？",
        ]
    )
    deps = _m3_deps(llm, tmp_path=tmp_path)

    result = await run(_event("@框框 请帮我看看这个问题", comment_id=51), deps)

    assert result == "failed"
    assert deps.reply_writer.written == []
    trace = captured_trace(deps)
    assert trace.prompt_tokens == 1000
    assert trace.completion_tokens == 200
    assert trace.generation_usage_complete is True
    assert trace.generation_validation_failed is True
    assert trace.cost_li == 17
    assert await deps.kv.get(budget.cost_key(datetime.now(UTC).date())) == "17"


async def test_question_guard_retry_success_propagates_incomplete_usage_to_trace(tmp_path) -> None:
    """二次修复成功但无 usage 时仍回复，trace 维持不完整以阻挡严格对账。"""

    class MissingRetryUsageLLM:
        def __init__(self) -> None:
            self.calls = 0

        async def complete(
            self,
            system: str,
            user: str,
            *,
            json_mode: bool = False,
            max_tokens: int | None = None,
            temperature: float | None = None,
        ) -> LLMResult:
            self.calls += 1
            if self.calls == 1:
                return LLMResult(
                    content=_DECISION_JSON,
                    prompt_tokens=500,
                    completion_tokens=100,
                    usage_complete=True,
                )
            if self.calls == 2:
                return LLMResult(
                    content="你今晚就要交？能等到明天吗？",
                    prompt_tokens=500,
                    completion_tokens=100,
                    usage_complete=True,
                )
            return LLMResult(
                content="一次先确认截止时间，你今晚必须交纸质版吗？",
                usage_complete=False,
            )

    llm = MissingRetryUsageLLM()
    deps = _m3_deps(llm, tmp_path=tmp_path)

    result = await run(_event("@框框 请帮我看看这个问题", comment_id=53), deps)

    assert result == "replied"
    assert llm.calls == 3
    trace = captured_trace(deps)
    assert trace.prompt_tokens == 500
    assert trace.completion_tokens == 100
    assert trace.generation_usage_complete is False


async def test_question_guard_retry_failure_keeps_partial_cost_and_marks_unknown(
    tmp_path,
) -> None:
    """格式重试外部失败：首笔生成 usage 计费，未知第二笔不伪装为零或完整。"""

    class RetryFailureLLM:
        def __init__(self) -> None:
            self.calls = 0

        async def complete(
            self,
            system: str,
            user: str,
            *,
            json_mode: bool = False,
            max_tokens: int | None = None,
            temperature: float | None = None,
        ) -> LLMResult:
            self.calls += 1
            if self.calls == 1:
                return LLMResult(content=_DECISION_JSON, prompt_tokens=500, completion_tokens=100)
            if self.calls == 2:
                return LLMResult(
                    content="你今晚就要交？能等到明天吗？",
                    prompt_tokens=500,
                    completion_tokens=100,
                )
            raise LLMClientError("retry timeout")

    llm = RetryFailureLLM()
    deps = _m3_deps(llm, tmp_path=tmp_path)

    result = await run(_event("@框框 请帮我看看这个问题", comment_id=52), deps)

    assert result == "failed"
    assert deps.reply_writer.written == []
    assert llm.calls == 3
    trace = captured_trace(deps)
    assert trace.prompt_tokens == 500
    assert trace.completion_tokens == 100
    assert trace.generation_usage_complete is False
    assert trace.generation_validation_failed is False
    assert trace.cost_li == 8
    assert await deps.kv.get(budget.cost_key(datetime.now(UTC).date())) == "8"
    assert "第二次调用 usage 未知" in (trace.error or "")


async def test_failed_after_decision_records_mode(tmp_path) -> None:
    """决策成功后生成失败：failed 分支仍携带决策 mode（归因不因异常丢失——M2 口径保持）。"""
    deps = _m3_deps(DecisionThenExplodeLLM(), tmp_path=tmp_path)
    result = await run(_event("@框框 期末求安慰", comment_id=11), deps)
    assert result == "failed"
    assert deps.reply_writer.written == []
    trace = captured_trace(deps)
    assert trace.mode == "生活玩梗"  # 决策阶段已确定的模式，生成失败不吞
    assert trace.error is not None


async def test_reply_write_failure_records_failed(tmp_path) -> None:
    """写库失败（含真模式占位 writer）→ failed 静默不回。"""

    class ExplodingWriter:
        async def write_reply(self, reply) -> None:
            raise ReplyWriteError("写库真客户端未接入（P0-5）")

    deps = _m3_deps(
        FakeLLM(responses=[_DECISION_JSON, "写库失败测试回复"]),
        writer=ExplodingWriter(),
        tmp_path=tmp_path,
    )
    result = await run(_event("@框框 帮我看看这道题", comment_id=6), deps)
    assert result == "failed"
    entries = await deps.audit.fetch_entries()
    assert entries[0].decision == "failed"
    assert deps.tracer.traces[0].decision == "failed"


async def test_comment_fetch_failure_records_failed_with_trace(tmp_path) -> None:
    """拉取失败（CommentFetchError）→ failed 分支接住：RunTrace/决策日志不丢（review I-1 回归）。

    原缺陷：fetch 异常裸逃 _execute 击穿 run() 单出口，落 consumer 兜底——观测断档无归因。
    """

    class ExplodingFetcher:
        async def fetch_context(self, event) -> PostThread:
            raise CommentFetchError("评论树拉取失败（chain/history）：connect timeout")

        async def fetch_floors(self, post_id):
            raise AssertionError("fetch_context 已失败不应再拉楼层")

    deps = _m3_deps(FakeLLM(), tree=ExplodingFetcher(), tmp_path=tmp_path)
    result = await run(_event("@框框 选课求指导", comment_id=7), deps)
    assert result == "failed"
    trace = captured_trace(deps)  # 单出口契约：failed 也有 RunTrace（review I-1）
    assert trace.decision == "failed"
    assert "评论树拉取失败" in (trace.error or "")
    entries = await deps.audit.fetch_entries()
    assert entries[0].decision == "failed"


async def test_corrupted_dialogue_chain_degrades_to_empty(tmp_path) -> None:
    """对话链损坏（非法 JSON/shape 不符）→ 空链照常回复，不击穿单出口（review I-1 回归）。"""
    kv = InMemoryKV()
    await kv.set(dialogue.dialogue_key(10), "not-json-at-all", 3600)
    deps = _m3_deps(FakeLLM(responses=[_DECISION_JSON, "坏链兜底回复"]), kv=kv, tmp_path=tmp_path)
    result = await run(_event("@框框 再帮我看看", comment_id=8), deps)
    assert result == "replied"  # 损坏链=丢弃不阻断（C-2③ 兜底数据源语义）
    assert deps.reply_writer.written


# ---- Task 13：RAG 检索接入（⑧ 步渲染注入预留区 + 降级链路）----


class _FakeRetriever:
    def __init__(self, documents: tuple[KnowledgeDocument, ...]) -> None:
        self.documents = documents
        self.queries: list[str] = []

    async def retrieve_candidates(self, query: str, limit: int):
        self.queries.append(query)
        return tuple(
            KnowledgeCandidate(
                doc_id=doc.doc_id, doc_kind=doc.doc_kind, source_version=doc.source_version
            )
            for doc in self.documents[:limit]
        )

    async def resolve_knowledge(self, candidates):
        ids = {candidate.doc_id for candidate in candidates}
        return tuple(doc for doc in self.documents if doc.doc_id in ids)


def _decision_json_retrieval() -> str:
    """need_retrieval=True 的决策剧本（场景 6 政策类触发——检索路径用）。"""
    return (
        '{"should_reply": true, "mode": "专业答疑", "confidence": 0.9, "reason": "政策咨询",'
        ' "need_retrieval": true}'
    )


async def test_retrieval_fragments_injected_into_context(tmp_path) -> None:
    """need_retrieval=True + retriever 就位 → 检索片段进 user_text 预留区（review M-6 收口）。"""
    retriever = _FakeRetriever(
        (
            KnowledgeDocument(
                content="奖助学金申请须在教务系统提交申请表，每年 9 月评审。",
                title="政策库",
                doc_kind="POLICY",
                doc_id="scholarship",
                source_version="v1",
            ),
        )
    )
    evidence = json.dumps({"reply": "政策回复", "citations": [1]}, ensure_ascii=False)
    deps = _m3_deps(FakeLLM(responses=[_decision_json_retrieval(), evidence]), tmp_path=tmp_path)
    deps.retriever = retriever
    deps.knowledge_source = retriever
    result = await run(_event("@框框 奖助学金怎么申请", comment_id=21), deps)
    assert result == "replied"
    trace = captured_trace(deps)
    assert trace.retrieval_degraded is False
    assert "奖助学金申请须在教务系统提交申请表" in (trace.context_text or "")
    assert "政策库" in (trace.context_text or "")  # 来源标注随片段注入
    assert retriever.queries  # 检索被真实调用（触发评论文本作 query）


async def test_retrieval_fragments_over_reserved_budget_drop_tail(tmp_path) -> None:
    """渲染行超 RESERVED_BUDGET 软上界：丢末位片段并 TruncationRecord 留痕（Task 7 补注语义）。"""
    clause = "转专业申请需填写类别，并核对姓名、学号和当前学籍。"
    long_content = "转专业申请截止于11月20日17:00。\n" + clause * 19
    retriever = _FakeRetriever(
        tuple(
            KnowledgeDocument(
                content=long_content,
                title=f"源{i}",
                doc_kind="POLICY",
                doc_id=f"policy{i}",
                source_version="v1",
            )
            for i in range(5)
        )
    )
    evidence = json.dumps({"reply": "政策回复", "citations": [1]}, ensure_ascii=False)
    deps = _m3_deps(FakeLLM(responses=[_decision_json_retrieval(), evidence]), tmp_path=tmp_path)
    deps.retriever = retriever
    deps.knowledge_source = retriever
    result = await run(_event("@框框 转专业怎么申请", comment_id=22), deps)
    assert result == "replied"
    trace = captured_trace(deps)
    context_text = trace.context_text or ""
    # 检索区总量不超 RESERVED_BUDGET（至少首个片段在场，末位被丢）
    assert context_text.count("运营登记资料") == 1
    assert "policy0" in context_text and "policy1" not in context_text
    evidence_text = context_text.split("[资料1]", 1)[1].rsplit("\n触发评论：", 1)[0]
    assert len("[资料1]" + evidence_text) <= 1_000
    assert any("预算" in item.reason and "policy1" in item.what for item in trace.truncations)


_TRANSFER_CLAUSE = "2025级转专业申请截止于11月20日17:00，定向培养学生除外。"


def _transfer_policy(doc_id: str, content: str) -> KnowledgeDocument:
    return KnowledgeDocument(
        doc_kind="POLICY",
        doc_id=doc_id,
        source_version="v1",
        title="转专业申请通知",
        scope="2025级",
        content=content,
    )


def test_evidence_excerpt_keeps_middle_policy_conditions() -> None:
    doc = _transfer_policy(
        "transfer-notice", f"{'背景说明' * 450}\n\n{_TRANSFER_CLAUSE}\n\n{'附件说明' * 450}"
    )
    used, lines, _ = knowledge.render_evidence(
        [doc], 3, query="2025级转专业申请什么时候截止", evidence_terms=("转专业",)
    )
    assert used == [doc]
    assert _TRANSFER_CLAUSE in lines[0]
    assert doc.doc_id in lines[0]
    assert "适用范围：2025级" in lines[0]
    assert len(lines[0].split("\n", 1)[1]) <= 800
    assert len("\n".join(lines)) <= 1_000


def test_evidence_excerpt_keeps_deadline_split_across_lines() -> None:
    clause = "2025级转专业申请截止时间\n11月20日17:00。\n联合培养学生例外，可于11月21日补交。"
    doc = _transfer_policy("transfer-notice", f"{'附件说明' * 210}\n\n{clause}")
    used, lines, _ = knowledge.render_evidence(
        [doc], 3, query="2025级转专业申请什么时候截止", evidence_terms=("转专业",)
    )
    assert used == [doc]
    assert clause in lines[0]


def test_evidence_excerpt_keeps_separate_applicability_sentence() -> None:
    clause = "本通知面向2025级学生。\n转专业申请截止于11月20日17:00。"
    doc = _transfer_policy("transfer-notice", f"{'附件说明' * 210}\n\n{clause}").model_copy(
        update={"scope": None}
    )
    used, lines, _ = knowledge.render_evidence(
        [doc], 3, query="转专业申请什么时候截止", evidence_terms=("转专业",)
    )
    assert used == [doc]
    assert clause in lines[0]


def test_evidence_excerpt_skips_conflicting_eligibility_rules() -> None:
    doc = _transfer_policy(
        "conflicting-policy", "在读学生可以跨院转专业。\n在读学生不得跨院转专业。"
    )
    used, _, records = knowledge.render_evidence(
        [doc], 3, query="在读学生能否跨院转专业", evidence_terms=("跨院转专业",)
    )
    assert not used
    assert any("冲突" in item.reason for item in records)


def test_evidence_excerpt_rejects_unrelated_short_policy() -> None:
    unrelated = _transfer_policy("scholarship", "奖助学金每年九月评审。").model_copy(
        update={"title": "奖助学金政策"}
    )
    relevant = _transfer_policy("transfer", "提交转专业申请表和本学期成绩单。")
    used, lines, _ = knowledge.render_evidence([unrelated, relevant], 3, query="转专业申请怎么走")
    assert used == [relevant]
    assert lines[0].startswith("[资料1]") and "提交转专业申请表" in lines[0]


def test_evidence_excerpt_checks_rule_body_even_when_title_matches() -> None:
    unrelated = _transfer_policy("scholarship", "奖助学金每年九月评审。")
    used, _, _ = knowledge.render_evidence([unrelated], 3, query="转专业申请最新规定")
    assert not used


def test_evidence_excerpt_rejects_conflict_across_current_sources() -> None:
    allow = _transfer_policy("permit", "在读学生可以跨院转专业。")
    disallow = _transfer_policy("deny", "在读学生不得跨院转专业。")
    used, lines, records = knowledge.render_evidence(
        [allow, disallow], 3, query="在读学生能否跨院转专业", evidence_terms=("跨院转专业",)
    )
    assert not used and not lines
    assert {item.what for item in records if "冲突" in item.reason} == {"来源 permit", "来源 deny"}


@pytest.mark.parametrize("has_complete_policy", [True, False])
async def test_evidence_excerpt_skips_incomplete_clause_and_renumbers(has_complete_policy) -> None:
    incomplete = _transfer_policy(
        "incomplete-policy",
        "2025级转专业申请截止于11月19日17:00。\n"
        + "办理程序和材料说明" * 120
        + "\n定向培养学生不受上述截止时间限制，具体日期见学院另行通知。",
    )
    complete = _transfer_policy("complete-policy", _TRANSFER_CLAUSE)
    retriever = _FakeRetriever((incomplete, complete) if has_complete_policy else (incomplete,))
    decision_json = json.dumps(
        {
            "should_reply": True,
            "mode": "专业答疑",
            "reason": "查证",
            "need_retrieval": True,
            "campus_fact": True,
            "retrieval_query": "2025级转专业申请什么时候截止",
            "evidence_terms": ["转专业"],
        },
        ensure_ascii=False,
    )
    llm = FakeLLM(
        responses=[
            decision_json,
            json.dumps({"reply": _TRANSFER_CLAUSE, "citations": [1]}, ensure_ascii=False),
        ]
    )
    deps = _m3_deps(llm)
    deps.retriever = deps.knowledge_source = retriever
    assert await run(_event("@框框 这学年的转专业什么时候截止？"), deps) == "replied"
    reply = deps.reply_writer.written[0].content
    trace = captured_trace(deps)
    assert any("incomplete-policy" in item.what for item in trace.truncations)
    if has_complete_policy:
        generation_user = llm.calls[1]["user"]
        assert "[资料1]" in generation_user and "[资料2]" not in generation_user
        assert _TRANSFER_CLAUSE in generation_user and "incomplete-policy" not in generation_user
        assert "complete-policy" in reply and "incomplete-policy" not in reply
        assert trace.knowledge_source_ids == ("POLICY:complete-policy",)
    else:
        assert len(llm.calls) == 1
        assert "没查到能确认" in reply
        assert not trace.knowledge_source_ids


async def test_retrieval_degraded_when_not_configured(tmp_path) -> None:
    """retriever=None + need_retrieval → 降级留痕照常回复（场景 6 降级链路）。"""
    deps = _m3_deps(
        FakeLLM(responses=[_decision_json_retrieval(), "这个我不确定，建议问教务处"]),
        tmp_path=tmp_path,
    )
    # 触发内容须过硬规则（有效内容 ≥4 字符）——「奖助学金政策怎么算」是合法政策咨询
    decision = await run(_event("@框框 奖助学金政策怎么算", comment_id=23), deps)
    assert decision == "replied"
    assert captured_trace(deps).retrieval_degraded is True


async def test_no_retrieval_when_not_needed(tmp_path) -> None:
    """need_retrieval=False → 不调检索、无降级标记（闲聊不付 embedding 成本）。"""
    retriever = _FakeRetriever(())
    deps = _m3_deps(FakeLLM(responses=[_DECISION_JSON, "玩梗回复"]), tmp_path=tmp_path)
    deps.retriever = retriever
    deps.knowledge_source = retriever
    result = await run(_event("@框框 今天天气不错", comment_id=24), deps)
    assert result == "replied"
    assert not retriever.queries  # 零调用
    assert captured_trace(deps).retrieval_degraded is False


async def test_retrieval_exception_degrades_not_blocks(tmp_path) -> None:
    """检索抛异常 → 降级留痕照常回复（不击穿单出口——与未配置同口径，熔断归 M5）。"""

    class ExplodingRetriever:
        async def retrieve_candidates(self, query: str, limit: int):
            raise RuntimeError("qdrant 连接失败")

    deps = _m3_deps(
        FakeLLM(responses=[_decision_json_retrieval(), "检索故障兜底回复"]), tmp_path=tmp_path
    )
    deps.retriever = ExplodingRetriever()
    deps.knowledge_source = _FakeRetriever(())
    result = await run(_event("@框框 奖助学金政策怎么算", comment_id=25), deps)
    assert result == "replied"
    trace = captured_trace(deps)
    assert trace.retrieval_degraded is True
    assert deps.reply_writer.written


async def test_leak_scan_before_write(tmp_path) -> None:
    """写库前命中泄漏即替换并留痕，但不阻断回复。"""
    deps = _m3_deps(
        FakeLLM(
            responses=[
                _DECISION_JSON,
                "回复中包含 quantabot:switch:kill",
            ]
        ),
        tmp_path=tmp_path,
    )

    result = await run(_event("@框框 检查输出", comment_id=26), deps)

    assert result == "replied"
    written_content = deps.reply_writer.written[0].content
    assert "[已脱敏]" in written_content
    assert "quantabot:switch:kill" not in written_content
    assert captured_trace(deps).leak_hits


# ---- M5 熔断接线（Task 2）----


class _StaticTreeFetcher:
    """最小评论树 fake（主楼+触发评论，无楼层——熔断测试不关心内容）。"""

    def __init__(self) -> None:
        self.fetch_calls = 0

    async def fetch_context(self, event: TriggerEvent) -> PostThread:
        self.fetch_calls += 1
        return PostThread(
            post=PostSummary(
                post_id=event.post_id, author_user_id=1, title="t", content="主楼内容"
            ),
            chain=(
                CommentNode(
                    comment_id=event.comment_id,
                    user_id=event.commenter_user_id,
                    content=event.content,
                ),
            ),
        )

    async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
        return ()


class _FailingLLM:
    """恒失败 LLM（熔断计数测试——每次调用抛 LLMClientError）。"""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, system, user, *, json_mode=False, max_tokens=None, temperature=None):
        self.calls += 1
        raise LLMClientError("模拟 LLM 故障")


def _m5_deps(llm, breakers: BreakerSet | None = None) -> PipelineDeps:
    if breakers is None:
        breakers = BreakerSet()  # 缺省=共识默认档（closed 全放行，行为透明——吸收并行草案优点②）
    kv = InMemoryKV()
    return PipelineDeps(
        kv=kv,
        audit=SQLiteAudit(str(Path(tempfile.mkdtemp(prefix="qb-m5-")) / "audit.db")),
        reply_writer=FakeReplyWriter(),
        llm=llm,
        tracer=NullTracer(),
        control_plane=ControlPlane(kv),
        comment_tree=_StaticTreeFetcher(),
        persona=PersonaLibrary(),
        summarizer=LLMSummarizer(llm),
        breakers=breakers,
    )


def _m5_event(comment_id: int = 7001, user_id: int = 42) -> TriggerEvent:
    return TriggerEvent(
        event_id=f"m5-{comment_id}",
        comment_id=comment_id,
        post_id=6001,
        commenter_user_id=user_id,
        content="@框框 选课系统打不开了怎么办",
        mentioned_bot=True,
    )


def _breaker_set() -> BreakerSet:
    return BreakerSet(
        llm=CircuitBreaker("llm", 5, 60.0),
        memory=CircuitBreaker("memory", 5, 30.0),
        main_service=CircuitBreaker("main_service", 5, 30.0),
    )


class _TraceRecorder:
    """trace 间谍（memory_degraded 断言依据——最小内联版，计划 2 会再建全量 _SpyTracer）。"""

    def __init__(self) -> None:
        self.traces: list = []

    async def record(self, trace) -> None:
        self.traces.append(trace)


async def test_llm_breaker_open_silences_reply() -> None:
    """LLM 熔断 open：failed_breaker 静默不回（决策调用也不发起——open 期零 LLM 成本）。"""
    breakers = _breaker_set()
    for _ in range(5):
        breakers.llm.record_failure()  # 预置 open
    llm = FakeLLM(
        responses=['{"should_reply": true, "mode": "专业答疑", "confidence": 0.9, "reason": "x"}']
    )
    deps = _m5_deps(llm, breakers)
    decision = await run(_m5_event(), deps)
    assert decision == "failed_breaker"  # LLM 熔断 open：静默不回
    assert llm.calls == []  # 未发起任何 LLM 调用（决策调用也没发）


async def test_five_failing_runs_then_sixth_short_circuits() -> None:
    """5 个失败 run 累计熔断 → 第 6 个 run 短路 failed_breaker（run 级计数语义）。"""
    breakers = _breaker_set()
    failing = _FailingLLM()
    deps = _m5_deps(failing, breakers)
    deps.post_reply_limit = 10  # 熔断用例需独立于尝试配额，确保5次失败实际到达LLM
    deps.user_daily_limit = 10
    for index in range(5):  # 5 个失败 run 累计熔断
        decision = await run(_m5_event(comment_id=7100 + index), deps)
        assert decision == "failed"
    assert breakers.llm.state == "open"
    calls_before = failing.calls
    decision = await run(_m5_event(comment_id=7200), deps)
    assert decision == "failed_breaker"  # 第 6 个 run 短路
    assert failing.calls == calls_before  # 未再调 LLM（决策调用也没发）


async def test_memory_breaker_open_degrades_but_replies() -> None:
    """记忆熔断 open：降级空候选继续回复 + trace 标记 memory_degraded（增强通道不静默）。"""
    breakers = _breaker_set()
    for _ in range(5):
        breakers.memory.record_failure()
    tracer = _TraceRecorder()
    deps = _m5_deps(FakeLLM(responses=[_decision_json_retrieval(), "请咨询教务处"]), breakers)
    deps.tracer = tracer
    deps.retriever = _FakeRetriever(())
    deps.knowledge_source = deps.retriever
    decision = await run(_m5_event(), deps)
    assert decision == "replied"  # 记忆熔断=降级继续回复（M5 共识：增强通道不静默）
    assert tracer.traces[-1].memory_degraded is True  # 降级留痕进 trace（观测对质）
    assert tracer.traces[-1].decision == "replied"


async def test_main_service_breaker_open_fails_silently() -> None:
    """主服务熔断 open：failed 不回（写库=审核入口承接 PRD"审核"档），拉取也被挡住。"""
    breakers = _breaker_set()
    for _ in range(5):
        breakers.main_service.record_failure()
    script = ['{"should_reply": true, "mode": "专业答疑", "confidence": 0.9, "reason": "x"}']
    deps = _m5_deps(FakeLLM(responses=script), breakers)
    decision = await run(_m5_event(), deps)
    assert decision == "failed"  # 主服务熔断（写库=审核入口）：failed 不回
    assert deps.comment_tree.fetch_calls == 0  # 拉取也被同一熔断器挡住


# ---- M5 成本分档（Task 3）----


async def test_cost_exhausted_silences_without_llm_call() -> None:
    """成本枯竭：skipped_cost_exhausted 静默不回（规则兜底，任何 LLM 调用前短路）。"""
    llm = FakeLLM(
        responses=['{"should_reply": true, "mode": "专业答疑", "confidence": 0.9, "reason": "x"}']
    )
    deps = _m5_deps(llm)
    await deps.kv.set(budget.cost_key(datetime.now(UTC).date()), "28500", 48 * 3600)  # 预置枯竭
    decision = await run(_m5_event(comment_id=7301), deps)
    assert decision == "skipped_cost_exhausted"
    assert llm.calls == []  # 枯竭档零 LLM 调用（规则兜底不调模型）


async def test_cost_tight_switches_generation_to_light_model() -> None:
    """成本吃紧：决策仍走主模型（json_mode），生成切轻模型（按轻模型单价计价）。"""
    main_llm = FakeLLM(
        responses=['{"should_reply": true, "mode": "专业答疑", "confidence": 0.9, "reason": "x"}']
    )
    light_llm = FakeLLM(default_content="[轻模型]降级档回复")
    deps = _m5_deps(main_llm)
    deps.llm_light = light_llm
    await deps.kv.set(budget.cost_key(datetime.now(UTC).date()), "21000", 48 * 3600)  # 预置吃紧
    decision = await run(_m5_event(comment_id=7302), deps)
    assert decision == "replied"
    assert len(main_llm.calls) == 1  # 决策仍走主模型（json_mode 调用）
    assert main_llm.calls[0]["json_mode"] is True
    assert len(light_llm.calls) == 1  # 生成切轻模型
    assert light_llm.calls[0]["json_mode"] is False


async def test_cost_read_failure_fails_open_to_sufficient() -> None:
    """成本键读失败：fail-open 按充足档继续回复（成本是预算控制非安全红线）。"""

    class _BrokenKV:
        """get 恒炸（模拟 Redis 读失败——fail-open 验证）。"""

        async def set_if_absent(self, key, ttl_seconds) -> bool:
            return True

        async def get(self, key):
            raise RuntimeError("redis down")

        async def set(self, key, value, ttl_seconds) -> None:
            return None

        async def increment(self, key, amount, ttl_seconds) -> int:
            return 0

    llm = FakeLLM(
        responses=['{"should_reply": true, "mode": "生活玩梗", "confidence": 0.9, "reason": "x"}']
    )
    deps = _m5_deps(llm)
    object.__setattr__(deps, "kv", _BrokenKV())  # 幂等 set_if_absent 走 True 分支不受影响
    decision = await run(_m5_event(comment_id=7303), deps)
    assert decision == "replied"  # 成本读失败按充足档继续（M5 共识 fail-open）


async def test_grounded_followup_uses_rewritten_query_and_revalidates_before_submit() -> None:

    class Retriever:
        async def retrieve_candidates(self, query, limit):
            assert query == "广外辅修能否跨院申请"
            return tuple(
                KnowledgeCandidate(doc_kind="POLICY", doc_id=doc_id, source_version="v1")
                for doc_id in ("old", "withdrawn", "current", "changed", "irrelevant")
            )

    class Resolver:
        def __init__(self, withdraw_after_generation):
            self.withdraw_after_generation = withdraw_after_generation
            self.calls = []

        async def resolve_knowledge(self, candidates):
            self.calls.append([candidate.doc_id for candidate in candidates])
            docs = [
                KnowledgeDocument(
                    doc_kind="POLICY",
                    doc_id="old",
                    source_version="v1",
                    title="上学年政策",
                    content="旧材料",
                    valid_until=date(2000, 1, 1),
                ),
                KnowledgeDocument(
                    doc_kind="POLICY",
                    doc_id="current",
                    source_version="v1",
                    title="辅修通知",
                    content="有效的跨院说明：在读学生可以跨院申请辅修。",
                ),
                KnowledgeDocument(
                    doc_kind="POLICY",
                    doc_id="changed",
                    source_version="v2",
                    title="近期改版",
                    content="向量还没有更新",
                ),
                KnowledgeDocument(
                    doc_kind="POLICY",
                    doc_id="irrelevant",
                    source_version="v1",
                    title="财务室报销流程",
                    content="到财务室报销实验耗材",
                ),
            ]
            if len(self.calls) == 2 and self.withdraw_after_generation:
                return ()
            return tuple(doc for doc in docs if doc.doc_id in self.calls[-1])

    for withdraw, citations in ((False, [1]), (True, [1]), (False, [])):
        llm = FakeLLM(
            responses=[
                json.dumps(
                    {
                        "should_reply": True,
                        "mode": "专业答疑",
                        "reason": "查证",
                        "need_retrieval": True,
                        "campus_fact": True,
                        "retrieval_query": "广外辅修能否跨院申请",
                        "evidence_terms": ["辅修"],
                    },
                    ensure_ascii=False,
                ),
                json.dumps({"reply": "根据[资料1]，允许跨院申请。", "citations": citations}),
            ]
        )
        deps = _m3_deps(llm)
        deps.retriever = Retriever()
        resolver = Resolver(withdraw)
        deps.knowledge_source = resolver
        assert await run(_event("@框框 那跨院也能申请吗"), deps) == "replied"
        prompt = llm.calls[1]["user"]
        assert "有效的跨院说明" in prompt
        assert all(
            item not in prompt for item in ("旧材料", "近期改版", "withdrawn", "财务室报销流程")
        )
        if citations:
            assert resolver.calls[-1] == ["current"]
        reply = deps.reply_writer.written[0].content
        trace = captured_trace(deps)
        if not citations:
            assert "没查到" in reply and "允许跨院申请" not in reply
            assert trace.retrieval_degrade_reason == "no_cited_evidence"
            assert not trace.knowledge_source_ids
        elif withdraw:
            assert "没查到" in reply and "广外辅修能否跨院申请" in reply
            assert "允许跨院申请" not in reply
            assert trace.retrieval_degrade_reason == "source_changed_before_submit"
        else:
            assert "辅修通知" in reply and "current" in reply
            assert "资料1" not in reply
            assert trace.knowledge_source_ids == ("POLICY:current",)


async def test_grounded_reply_leaves_space_for_source_within_comment_limit() -> None:
    from quanta_bot.pipeline import knowledge

    document = KnowledgeDocument(
        doc_id="long-policy",
        doc_kind="POLICY",
        source_version="v1",
        title="政策" * 70,
        content="证据",
        source_url="https://example.edu/" + "a" * 450,
    )
    content = knowledge.format_citations("回答" * 240 + " [资料1]", [document])
    assert len(content.encode("utf-16-le")) // 2 <= 500
    assert "long-policy" in content


async def test_followup_on_unaccepted_answer_uses_its_body_and_stops_if_missing() -> None:
    event = _event("@框框 第二步具体怎么做？").model_copy(update={"answer_id": 11})
    for answer in (
        AnswerSummary(
            answer_id=11, question_id=event.post_id, user_id=3, content="第二步上传 PDF。"
        ),
        None,
    ):
        llm = FakeLLM(responses=[_DECISION_JSON, "找老师确认后上传 PDF。"])
        deps = _m3_deps(llm, tree=FakeCommentTreeFetcher(answer=answer))
        result = await run(event, deps)
        if answer is None:
            assert result == "failed"
            assert not llm.calls and not deps.reply_writer.written
        else:
            assert result == "replied"
            assert all("第二步上传 PDF" in call["user"] for call in llm.calls)
            assert deps.reply_writer.written[0].answer_id == 11
