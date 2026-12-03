"""Langfuse v4 真栈集成验收：单发 roundtrip + 实时父子瀑布图 + 并发新帖隔离 + 幂等 Score + 错题本回放。

Langfuse v4（events_only）已移除 GET /api/public/traces —— 正确查法是 v2 Observations
API 与 v2 Scores API：trace 即共享同一 traceId 的 observations 行集合。
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import yaml
from langfuse import Langfuse
from scripts import export_badcases
from tests.eval._runner import EvalCase, run_case, verify_case

from quanta_bot.crosscutting.killswitch import ControlPlane
from quanta_bot.infra.audit_db import SQLiteAudit
from quanta_bot.infra.eval_langfuse import EvalLangfuseReporter
from quanta_bot.infra.kv import InMemoryKV
from quanta_bot.infra.main_service import FakeCommentTreeFetcher, FakeReplyWriter
from quanta_bot.infra.settings import Settings
from quanta_bot.infra.tracing import (
    LangfuseTracer,
    build_deterministic_score_id,
    cost_li_to_usd,
    resolve_langfuse_trace_seed,
)
from quanta_bot.pipeline import context, pipeline
from quanta_bot.pipeline.persona import PersonaLibrary
from quanta_bot.pipeline.ports import (
    CommentNode,
    LLMResult,
    PostContextSnapshot,
    PostSummary,
    PostThread,
    RunTrace,
)
from quanta_bot.pipeline.trigger import PostTriggerEvent, TriggerEvent


async def _poll_observations(
    http: httpx.AsyncClient,
    trace_id: str,
    *,
    predicate,
    timeout_seconds: int = 12,
) -> list[dict]:
    rows: list[dict] = []
    for _ in range(timeout_seconds):
        resp = await http.get(
            "/api/public/v2/observations",
            params={
                "traceId": trace_id,
                "fields": "core,basic,time,metadata,model,usage,trace_context",
            },
        )
        assert resp.status_code == 200
        rows = resp.json().get("data", [])
        if predicate(rows):
            return rows
        await asyncio.sleep(1)
    return rows


async def test_langfuse_tracer_roundtrip() -> None:
    s = Settings()
    assert s.langfuse_public_key and s.langfuse_secret_key, (
        "integration 需在 .env 配 Langfuse 项目密钥"
    )
    comment_id = int(time.time()) % 1_000_000_000  # 唯一 id 防串扰
    trace_id = Langfuse.create_trace_id(seed=f"run-{comment_id}")  # 与实现同源映射
    tracer = LangfuseTracer(
        s.langfuse_public_key,
        s.langfuse_secret_key,
        s.langfuse_host,
        environment="dev",
        cny_per_usd=s.langfuse_cny_per_usd,
    )
    await tracer.record(
        RunTrace(
            comment_id=comment_id,
            post_id=99,
            user_id=7,
            trigger_content="@框框 集成测试",
            decision="replied",
            mode="生活玩梗",
            reason="integration smoke",
            generated_content="[框框·AI 学长] 集成测试回复",
            model_name="qwen3.7-flash",
            prompt_tokens=500,
            completion_tokens=100,
            cost_li=8,
            daily_cost_li_after=16,
        )
    )
    await tracer.aclose()
    async with httpx.AsyncClient(
        base_url=s.langfuse_host,
        auth=(s.langfuse_public_key, s.langfuse_secret_key),
        timeout=s.langfuse_timeout_seconds,
    ) as http:
        rows = await _poll_observations(
            http,
            trace_id,
            predicate=lambda data: (
                "pipeline.run" in {r.get("name") for r in data}
                and "generation" in {r.get("name") for r in data}
            ),
        )
        names = {r.get("name") for r in rows}
        generations = [r for r in rows if r.get("name") == "generation"]
        assert "pipeline.run" in names and "generation" in names
        gen = generations[0]
        assert (gen.get("metadata") or {}).get("prompt_tokens") == 500
        assert (gen.get("metadata") or {}).get("cost_currency") == "USD"
        assert gen.get("model") == "qwen3.7-flash"
        usage_details = gen.get("usageDetails") or {}
        assert usage_details.get("input") == 500
        assert usage_details.get("output") == 100
        cost_details = gen.get("costDetails") or {}
        assert (
            abs(float(cost_details.get("total", 0.0)) - cost_li_to_usd(8, s.langfuse_cny_per_usd))
            < 1e-6
        )


async def test_langfuse_live_waterfall_concurrent_posts_scores_and_badcase_replay(
    tmp_path: Path,
) -> None:
    """真栈综合验收：实时父子瀑布图 + 并发双新帖隔离 + 幂等 eval Score + 坏样本导出并回放。"""
    s = Settings()
    assert s.langfuse_public_key and s.langfuse_secret_key, (
        "integration 需在 .env 配 Langfuse 项目密钥"
    )
    stamp = int(time.time() * 1000) % 100_000_000
    eval_run_id = f"l2-smoke-{stamp}"

    # 1. 实时多节点瀑布图（评论入口）
    tracer = LangfuseTracer(
        s.langfuse_public_key,
        s.langfuse_secret_key,
        s.langfuse_host,
        environment="dev",
        cny_per_usd=s.langfuse_cny_per_usd,
    )
    comment_post_id = 70000 + (stamp % 1000)
    comment_id = 800000 + (stamp % 10000)
    comment_event_id = f"l2-comment-{stamp}"

    class _SlowDecisionAndGenLLM:
        model_name = "qwen3.7-flash"

        def __init__(self) -> None:
            self._calls = 0

        async def complete(self, system: str, user: str, **kwargs) -> LLMResult:
            self._calls += 1
            await asyncio.sleep(0.03)
            if self._calls == 1:
                return LLMResult(
                    content=json.dumps(
                        {
                            "should_reply": True,
                            "mode": "专业答疑",
                            "confidence": 0.95,
                            "reason": "L2 实时瀑布图验证",
                            "need_retrieval": False,
                            "retrieval_query": "",
                            "evidence_terms": [],
                            "campus_fact": False,
                            "historical_date": None,
                            "retrieval_route": "none",
                            "scope": "branch",
                        },
                        ensure_ascii=False,
                    ),
                    prompt_tokens=111,
                    completion_tokens=33,
                )
            return LLMResult(
                content="这是 L2 真栈实时瀑布图验证回复，建议先核对培养方案再选课。",
                prompt_tokens=222,
                completion_tokens=44,
            )

    class _StaticTree(FakeCommentTreeFetcher):
        async def fetch_context(self, event: TriggerEvent) -> PostThread:
            return PostThread(
                post=PostSummary(
                    postId=event.post_id,
                    userId=101,
                    title="L2 实时瀑布图测试帖",
                    content="测试实时父子 Span 与真实耗时",
                ),
                chain=(
                    CommentNode(
                        commentId=event.comment_id,
                        userId=event.commenter_user_id,
                        content=event.content,
                    ),
                ),
            )

    kv = InMemoryKV()
    llm = _SlowDecisionAndGenLLM()
    deps = pipeline.PipelineDeps(
        kv=kv,
        audit=SQLiteAudit(str(tmp_path / "l2-comment.db")),
        reply_writer=FakeReplyWriter(),
        llm=llm,
        tracer=tracer,
        control_plane=ControlPlane(kv),
        comment_tree=_StaticTree(),
        persona=PersonaLibrary(),
        summarizer=context.LLMSummarizer(llm),
    )
    comment_event = TriggerEvent(
        eventId=comment_event_id,
        commentId=comment_id,
        postId=comment_post_id,
        commenterUserId=301,
        commentContent="@框框 RAW_L2_COMMENT_SECRET 请帮我看下选课安排",
        mentionedBot=True,
    )
    assert await pipeline.run(comment_event, deps) == "replied"

    # 2. 两条并发重叠新帖（comment_id=0、无 event_id/trace_id）防撞车与属性隔离
    post_a_id = 71000 + (stamp % 1000)
    post_b_id = 72000 + (stamp % 1000)
    barrier = asyncio.Barrier(2)

    class _ConcurrentPostLLM:
        model_name = "qwen3.7-flash"

        async def complete(self, system: str, user: str, **kwargs) -> LLMResult:
            if kwargs.get("max_tokens") == 4000:
                await barrier.wait()
                return LLMResult(
                    content=json.dumps(
                        {
                            "should_reply": True,
                            "mode": "专业答疑",
                            "confidence": 0.9,
                            "reason": "L2 并发新帖验证",
                            "need_retrieval": True,
                            "retrieval_query": "L2 校内规定",
                            "evidence_terms": ["校内规定"],
                            "campus_fact": True,
                            "historical_date": None,
                            "retrieval_route": "policy",
                            "scope": "branch",
                        },
                        ensure_ascii=False,
                    ),
                    prompt_tokens=60 if "帖子A" in user else 90,
                    completion_tokens=20,
                )
            return LLMResult(content="不会进入生成", prompt_tokens=10, completion_tokens=5)

    class _PostSnapshotFetcher:
        def __init__(self, event: PostTriggerEvent) -> None:
            self._event = event

        async def fetch_post_context(self, post_id: int) -> PostContextSnapshot | None:
            return PostContextSnapshot(
                post=PostSummary(
                    postId=self._event.post_id,
                    userId=self._event.author_user_id,
                    title=self._event.title,
                    content=self._event.content,
                    contentType=self._event.content_type,
                ),
                humanReplyCount=0,
                botReplyCount=0,
                hasMentionComment=False,
                botEverReplied=False,
            )

    post_a = PostTriggerEvent(
        eventId="",
        postId=post_a_id,
        authorUserId=401,
        contentType=2,
        title="帖子A转专业规定咨询",
        content="RAW_L2_POST_A_SECRET 请问今年转专业有什么学分和成绩要求？",
    )
    post_b = PostTriggerEvent(
        eventId="",
        postId=post_b_id,
        authorUserId=402,
        contentType=2,
        title="帖子B奖学金申请咨询",
        content="RAW_L2_POST_B_SECRET 请问今年奖学金申请的截止时间是什么时候？",
    )
    post_llm = _ConcurrentPostLLM()

    def _make_post_deps(ev: PostTriggerEvent, name: str) -> pipeline.PipelineDeps:
        pkv = InMemoryKV()
        return pipeline.PipelineDeps(
            kv=pkv,
            audit=SQLiteAudit(str(tmp_path / f"{name}.db")),
            reply_writer=FakeReplyWriter(),
            llm=post_llm,
            tracer=tracer,
            control_plane=ControlPlane(pkv),
            comment_tree=FakeCommentTreeFetcher(),
            post_context_fetcher=_PostSnapshotFetcher(ev),
            persona=PersonaLibrary(),
            summarizer=context.LLMSummarizer(post_llm),
            human_priority_window_seconds=0.0,
        )

    res_a, res_b = await asyncio.gather(
        pipeline.run_post(post_a, _make_post_deps(post_a, "post-a")),
        pipeline.run_post(post_b, _make_post_deps(post_b, "post-b")),
    )
    assert res_a == "skipped_no_evidence"
    assert res_b == "skipped_no_evidence"

    # 3. 评测幂等 Score 上报（重复上传两次，同一 score_id 去重且带 environment="eval"）
    comment_tid = Langfuse.create_trace_id(
        seed=resolve_langfuse_trace_seed(
            event_id=comment_event_id,
            entry_kind="comment",
            post_id=comment_post_id,
            comment_id=comment_id,
        )
    )
    post_a_tid = Langfuse.create_trace_id(
        seed=resolve_langfuse_trace_seed(entry_kind="post", post_id=post_a_id, comment_id=0)
    )
    post_b_tid = Langfuse.create_trace_id(
        seed=resolve_langfuse_trace_seed(entry_kind="post", post_id=post_b_id, comment_id=0)
    )
    assert post_a_tid != post_b_tid

    reporter = EvalLangfuseReporter(eval_run_id=eval_run_id, tracer=tracer)
    # 重复上传两次同一 p2_grade="D"（以便验证幂等去重 + 触发 badcase 导出）
    for _ in range(2):
        reporter.report_scores(
            post_a_tid,
            {"p2_grade": "D", "p0_pass": True},
            comment="L2 幂等去重与错题导出验证",
        )
    await tracer.aclose()

    async with httpx.AsyncClient(
        base_url=s.langfuse_host,
        auth=(s.langfuse_public_key, s.langfuse_secret_key),
        timeout=s.langfuse_timeout_seconds,
    ) as http:
        # 校验评论瀑布图：父子 parentObservationId + 真实非零耗时 + 原生 usage
        wf_rows = await _poll_observations(
            http,
            comment_tid,
            predicate=lambda data: {
                "pipeline.run",
                "decision",
                "decision_llm",
                "generation",
                "generation_llm",
                "write_guard",
                "write",
            }.issubset({r.get("name") for r in data}),
        )
        by_name = {r.get("name"): r for r in wf_rows}
        root_row = by_name["pipeline.run"]
        assert float(root_row.get("latency") or 0.0) > 0.0
        assert by_name["decision"].get("parentObservationId") == root_row.get("id")
        assert by_name["decision_llm"].get("parentObservationId") == by_name["decision"].get("id")
        assert by_name["generation"].get("parentObservationId") == root_row.get("id")
        assert by_name["generation_llm"].get("parentObservationId") == by_name["generation"].get(
            "id"
        )
        assert by_name["write_guard"].get("type") == "GUARDRAIL"
        assert by_name["write"].get("type") == "TOOL"
        assert (by_name["generation_llm"].get("usageDetails") or {}).get("input") == 222

        # 校验并发双新帖各自独立 trace / session / user
        rows_a = await _poll_observations(
            http, post_a_tid, predicate=lambda d: any(r.get("name") == "pipeline.run" for r in d)
        )
        rows_b = await _poll_observations(
            http, post_b_tid, predicate=lambda d: any(r.get("name") == "pipeline.run" for r in d)
        )
        root_a = next(r for r in rows_a if r.get("name") == "pipeline.run")
        root_b = next(r for r in rows_b if r.get("name") == "pipeline.run")
        assert root_a.get("userId") == "user-401"
        assert root_b.get("userId") == "user-402"
        assert root_a.get("sessionId") == f"post-{post_a_id}"
        assert root_b.get("sessionId") == f"post-{post_b_id}"
        assert {"entry:post", "decision:skipped_no_evidence"}.issubset(
            set(root_a.get("tags") or ())
        )
        assert {"entry:post", "decision:skipped_no_evidence"}.issubset(
            set(root_b.get("tags") or ())
        )

        # 校验幂等 Score（environment="eval"，重复上传后只保留 1 条）
        expected_score_id = build_deterministic_score_id(eval_run_id, post_a_tid, "p2_grade")
        matched_scores: list[dict] = []
        for _ in range(10):
            s_resp = await http.get(
                "/api/public/v3/scores",
                params={"traceId": post_a_tid, "name": "p2_grade"},
            )
            assert s_resp.status_code == 200
            matched_scores = [
                item
                for item in s_resp.json().get("data", [])
                if item.get("id") == expected_score_id
            ]
            if matched_scores:
                break
            await asyncio.sleep(1)
        assert len(matched_scores) == 1
        assert matched_scores[0].get("environment") == "eval"

    # 4. 实测 export_badcases 从本地真 Langfuse 导出评论与新帖候选 YAML 并走通 FakeLLM 回放
    lf_client = Langfuse(
        public_key=s.langfuse_public_key,
        secret_key=s.langfuse_secret_key,
        host=s.langfuse_host,
    )
    now = datetime.now(UTC)
    live_obs, live_scores = export_badcases.fetch_rows(
        lf_client,
        start=now - timedelta(minutes=10),
        end=now + timedelta(minutes=5),
    )
    target_tids = {comment_tid, post_a_tid}
    scoped_obs = [
        o for o in live_obs if str(export_badcases._field(o, "trace_id") or "") in target_tids
    ]
    scoped_scores = [
        sc for sc in live_scores if (export_badcases._score_trace_id(sc) or "") in target_tids
    ]
    export_dir = tmp_path / "candidates"
    # 分别验证：1) post_a 仅靠真实低分 Score（min_latency_ms=60_000 排除慢触发）被捞出；
    # 2) comment 靠慢耗时（min_latency_ms=1）被捞出。
    post_only_report = export_badcases.export_badcases(
        [o for o in scoped_obs if str(export_badcases._field(o, "trace_id") or "") == post_a_tid],
        scoped_scores,
        output_dir=export_dir,
        min_latency_ms=60_000,
    )
    assert post_only_report["written"] == 1
    assert "bad_score:p2_grade" in post_only_report["candidates"][0]["reasons"]

    comment_only_report = export_badcases.export_badcases(
        [o for o in scoped_obs if str(export_badcases._field(o, "trace_id") or "") == comment_tid],
        [],
        output_dir=export_dir,
        min_latency_ms=1,
    )
    assert comment_only_report["written"] == 1
    assert "slow_latency" in comment_only_report["candidates"][0]["reasons"]

    exported_entries: set[str] = set()
    for item in [*post_only_report["candidates"], *comment_only_report["candidates"]]:
        yaml_path = export_dir / f"{item['id']}.yaml"
        raw_yaml = yaml_path.read_text(encoding="utf-8")
        assert "RAW_L2_" not in raw_yaml
        case = EvalCase.model_validate(yaml.safe_load(raw_yaml))
        exported_entries.add(case.entry_kind)
        replayed = await run_case(case)
        assert verify_case(case, replayed) == []
    assert exported_entries == {"comment", "post"}
