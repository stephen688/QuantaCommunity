"""双路并行、政策优先与写前护栏的不变量。"""

import asyncio
from datetime import date

import pytest

from quanta_bot.pipeline import decision, knowledge
from quanta_bot.pipeline.context import PreparedContext
from quanta_bot.pipeline.pipeline import PipelineDeps, _retrieve_evidence, _RunHealth
from quanta_bot.pipeline.ports import KnowledgeDocument, PolicyLookupResult


def _doc(kind, number, **updates):
    base = dict(
        doc_kind=kind,
        doc_id=f"{kind}:{number}",
        source_version="v1",
        content_id=number if kind == "ANSWER" else None,
        answer_id=number,
        title="辅修",
        content="辅修可以跨院申请。",
    )
    return KnowledgeDocument(**(base | updates))


@pytest.mark.parametrize("route", ["policy", "experience", "hybrid"])
async def test_dual_retrieval_only_runs_selected_routes_and_hybrid_overlaps(route) -> None:
    started = {"policy": asyncio.Event(), "experience": asyncio.Event()}
    policy = _doc("POLICY", 1)
    answer = _doc("ANSWER", 2)

    class Policy:
        async def lookup_policies(self, query, **kwargs):
            started["policy"].set()
            if route == "hybrid":
                await started["experience"].wait()
            return PolicyLookupResult(documents=(policy,))

    class Experience:
        async def search_experiences(self, query, *, limit, exclude_post_id):
            assert exclude_post_id == 99 and limit > 3
            started["experience"].set()
            if route == "hybrid":
                await started["policy"].wait()
            return (answer,)

    class Resolver:
        async def resolve_knowledge(self, candidates):
            assert [doc.key for doc in candidates] == [policy.key]
            return (policy,)

    deps = PipelineDeps(
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        policy_navigator=Policy(),
        experience_retriever=Experience(),
        knowledge_source=Resolver(),
    )
    classified = decision.DecisionResult(
        should_reply=True,
        mode="专业答疑",
        reason="查证",
        campus_fact=route != "experience",
        retrieval_route=route,
    )
    async with asyncio.timeout(1):
        evidence = await _retrieve_evidence(
            classified,
            "辅修可以跨院申请吗",
            99,
            PreparedContext("", "", "辅修"),
            deps,
            _RunHealth(),
        )
    expected = {"policy": [policy], "experience": [answer], "hybrid": [policy, answer]}[route]
    assert [doc.key for doc in evidence.documents] == [doc.key for doc in expected]
    assert started["policy"].is_set() == (route != "experience")
    assert started["experience"].is_set() == (route != "policy")


def test_conflicts_are_checked_before_limit_and_answers_cannot_claim_policy() -> None:
    policy = _doc("POLICY", 1, scope="本科")
    conflict = _doc("POLICY", 2, scope="本科", content="辅修不允许跨院申请。")
    expired = _doc("POLICY", 3, validity_invalid=True)
    answer = _doc("ANSWER", 4, content="上届同学在系统提交申请。")
    selected = knowledge.select_dual_evidence(
        [policy, conflict, expired],
        [answer],
        question="辅修是否可以跨院申请？",
        today=date(2026, 11, 30),
        max_docs=1,
    )
    assert [doc.doc_id for doc in selected] == ["ANSWER:4"]
    assert (
        knowledge.enforce_campus_policy_guard(
            "模型自行宣称明天截止",
            entry_kind="post",
            campus_fact=True,
            cited_valid_policies=[],
            cited_valid_experiences=selected,
        )
        is None
    )
    comment = knowledge.enforce_campus_policy_guard(
        "模型自行宣称明天截止",
        entry_kind="comment",
        campus_fact=True,
        cited_valid_policies=[],
        cited_valid_experiences=selected,
    )
    assert comment.startswith(
        "现行校规/政策无法确认，请以学校最新官方通知为准。以下仅整理社区历史经验供参考："
    )
    assert "模型自行宣称" not in comment
    assert "上届同学在系统提交申请" in comment and "采纳回答 #4" in comment


async def test_report_metrics_fetch_rows_reads_tokens_for_skipped_no_evidence(tmp_path) -> None:
    import sys
    from datetime import UTC, datetime
    from pathlib import Path

    from quanta_bot.crosscutting.ports import DecisionLogEntry
    from quanta_bot.infra.audit_db import SQLiteAudit

    scripts_dir = str(Path(__file__).resolve().parents[3] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import report_metrics

    db_path = tmp_path / "metrics.db"
    audit = SQLiteAudit(str(db_path))
    day = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    await audit.record(
        DecisionLogEntry(
            comment_id=0,
            post_id=1,
            entry_kind="post",
            decision="skipped_no_evidence",
            reason="生成前无证据",
            created_at=day,
            cost_li=None,
            tokens_in=0,
            tokens_out=0,
        )
    )
    rows_zero = await report_metrics.fetch_rows(db_path, day.date())
    assert report_metrics.compute_metrics(rows_zero)["cost_complete"] is True

    await audit.record(
        DecisionLogEntry(
            comment_id=0,
            post_id=2,
            entry_kind="post",
            decision="skipped_no_evidence",
            reason="生成后复核失败但缺费用",
            created_at=day,
            cost_li=None,
            tokens_in=12,
            tokens_out=3,
        )
    )
    rows_missing = await report_metrics.fetch_rows(db_path, day.date())
    metrics = report_metrics.compute_metrics(rows_missing)
    assert metrics["cost_complete"] is False
    assert metrics["missing_cost_count"] == 1
