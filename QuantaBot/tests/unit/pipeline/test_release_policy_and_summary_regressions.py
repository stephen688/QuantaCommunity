"""Regression coverage for the policy and summary failures seen in release acceptance."""

from datetime import date

import pytest
from tests.eval._runner import CASES_DIR, build_case_deps, load_case, trigger_event_from

from quanta_bot.crosscutting.rate_limit import RATELIMIT_POST_PREFIX
from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.pipeline import decision, knowledge, pipeline
from quanta_bot.pipeline.context import PreparedContext
from quanta_bot.pipeline.ports import KnowledgeDocument, PolicyLookupResult


@pytest.mark.parametrize("source_changed", [False, True])
async def test_policy_refresh_reason_depends_on_source_version_not_expiry(
    source_changed: bool,
) -> None:
    expired = KnowledgeDocument(
        doc_kind="POLICY",
        doc_id="aid-2025",
        source_version="original-2025",
        title="2025 年青禾奖助申请规则",
        content="旧版申请截止时间为十二月十五日十七时。",
        valid_until=date(2025, 12, 31),
    )
    active = KnowledgeDocument(
        doc_kind="POLICY",
        doc_id="aid-2026",
        source_version="original-2026",
        title="2026 年青禾奖助申请规则",
        content="2026 年度青禾奖助申请截止时间为十二月十日十八时。",
        valid_from=date(2026, 1, 1),
        valid_until=date(2026, 12, 31),
    )

    class Navigator:
        async def lookup_policies(self, query, **kwargs):
            return PolicyLookupResult(documents=(expired, active))

    class Source:
        async def resolve_knowledge(self, candidates):
            assert [candidate.key for candidate in candidates] == [expired.key, active.key]
            current = (
                active.model_copy(update={"source_version": "updated"})
                if source_changed
                else active
            )
            return expired, current

    case = load_case(CASES_DIR / "persona-06-policy.yaml")
    deps, _, _ = build_case_deps(case, FakeLLM())
    deps.policy_navigator = Navigator()
    deps.knowledge_source = Source()
    result = decision.DecisionResult(
        should_reply=True,
        mode="专业答疑",
        reason="核对奖助政策",
        campus_fact=True,
        retrieval_query="青禾奖助申请何时截止？",
        evidence_terms=("青禾奖助",),
        historical_date=date(2026, 12, 1),
        retrieval_route="policy",
    )

    evidence = await pipeline._retrieve_evidence(
        result,
        "青禾奖助申请何时截止？",
        214,
        PreparedContext("", "", "青禾奖助申请何时截止？"),
        deps,
        pipeline._RunHealth(),
    )

    assert evidence.reason == ("policy_changed_since_sync" if source_changed else None)
    assert evidence.documents == ([] if source_changed else [active])


def test_deadline_excerpt_rejects_a_month_without_a_day() -> None:
    policy = KnowledgeDocument(
        doc_kind="POLICY",
        doc_id="aid-2026",
        source_version="v1",
        title="青禾奖助申请规则",
        content="青禾奖助申请截止时间为十二月。",
    )
    documents, _, truncations = knowledge.render_evidence(
        [policy], 3, query="青禾奖助申请何时截止？", evidence_terms=("青禾奖助",)
    )

    assert documents == []
    assert truncations[0].reason == "缺少与问题匹配的完整截止条款"


async def test_summary_reads_comments_when_full_post_and_comment_area_are_requested() -> None:
    case = load_case(CASES_DIR / "persona-05-summarize.yaml")
    case.trigger["comment"]["content"] = "@框框 总结这篇帖子和整条评论区的安排。"
    llm = FakeLLM(
        responses=[
            '{"should_reply":true,"mode":"生活玩梗","confidence":0.9,"reason":"帖子讨论","scope":"thread"}',
            '{"topic":"学习方法复盘","conclusions":[],"disputes":[],'
            '"unanswered_questions":[],"key_facts":["同学讨论了每周复盘"]}',
            "主楼和评论区都提到了每周复盘。",
        ]
    )
    deps, writer, tracer = build_case_deps(case, llm)

    assert await pipeline.run(trigger_event_from(case), deps) == "replied"
    assert all(floor["content"] in llm.calls[1]["user"] for floor in case.trigger["floors"])
    assert tracer.traces[-1].mode == "专业答疑"
    assert "本次摘要覆盖全部 2 条可见评论" in writer.written[0].content


@pytest.mark.parametrize(
    ("trigger", "expected"),
    [
        ("@框框 总结这篇帖子和评论区。", True),
        ("@框框 总结这篇帖子和评论区第 2 楼。", False),
        ("@框框 总结这篇帖子和整条评论区的安排，其他楼不用看。", False),
    ],
)
def test_combined_summary_respects_explicit_comment_scope(trigger: str, expected: bool) -> None:
    assert decision.requests_thread_summary(trigger) is expected


@pytest.mark.parametrize("author_id", [42, 10000])
async def test_bot_authored_mention_does_not_consume_quota_or_reply(author_id: int) -> None:
    case = load_case(CASES_DIR / "persona-05-summarize.yaml")
    case.trigger["comment"].update(userId=author_id, content="@框框 只总结第 2 楼这一支。")
    llm = FakeLLM(
        responses=[
            '{"should_reply":true,"mode":"生活玩梗","confidence":0.9,"reason":"单楼讨论"}',
            "这楼主要在讨论物料安排。",
        ]
    )
    deps, writer, tracer = build_case_deps(case, llm)
    deps.bot_user_id = 10000
    event = trigger_event_from(case)

    result = await pipeline.run(event, deps)

    if author_id == deps.bot_user_id:
        assert result == "skipped_decision" and "Bot 自身" in tracer.traces[-1].reason
        assert await deps.kv.get(f"{RATELIMIT_POST_PREFIX}{event.post_id}") is None
        assert llm.calls == []
        assert writer.written == []
    else:
        assert result == "replied"
        assert len(writer.written) == 1
