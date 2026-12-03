"""离线验收管线与 Langfuse 接口之间的实时观测契约。"""

import asyncio
import hashlib
import json
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from tests.unit.infra.test_tracing import _PropagateRecorder, _StubLangfuse
from tests.unit.pipeline.test_context_orchestration import (
    _CHAIN_SUMMARY,
    _CITED,
    _DECISION,
    _POLICY_DECISION,
    _QUERY,
    _REPLY,
    _deep_thread,
    _Knowledge,
    _policy,
    _thread,
)
from tests.unit.pipeline.test_context_orchestration import _deps as _comment_deps
from tests.unit.pipeline.test_context_orchestration import _event as _comment_event
from tests.unit.pipeline.test_multi_entry_post_pipeline import _DECISION as _POST_DECISION
from tests.unit.pipeline.test_multi_entry_post_pipeline import _deps as _post_deps
from tests.unit.pipeline.test_multi_entry_post_pipeline import _event as _post_event

from quanta_bot.crosscutting import budget
from quanta_bot.crosscutting.trace_context import trace_scope
from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.infra.main_service import FakeCommentTreeFetcher
from quanta_bot.infra.policy_markdown import PolicyMarkdownStore
from quanta_bot.infra.tracing import CompositeTracer, LangfuseTracer
from quanta_bot.pipeline.pipeline import PostRetryError, run, run_post
from quanta_bot.pipeline.policy_nav import PolicyMarkdownNavigator
from quanta_bot.pipeline.ports import (
    KnowledgeDocument,
    LLMClientError,
    LLMResult,
    RunUsageCollector,
    current_usage_collector,
)


class _SDKStub(_StubLangfuse):
    def create_trace_id(self, *, seed: str | None = None) -> str:
        self.seeds.append(seed or "")
        return hashlib.sha256((seed or "").encode()).hexdigest()[:32]


class _ScriptedLLM:
    def __init__(self, *script: LLMResult | LLMClientError, model: str = "scripted-llm") -> None:
        self.script = iter(script)
        self.model_name = model
        self.collectors: list[RunUsageCollector | None] = []

    async def complete(self, system: str, user: str, **options) -> LLMResult:
        self.collectors.append(current_usage_collector())
        result = next(self.script)
        if isinstance(result, LLMClientError):
            raise result
        return result


def _tracing(record_only=None):
    sdk, propagation = _SDKStub(), _PropagateRecorder()
    live = LangfuseTracer(
        "pk", "sk", "http://unused", client=sdk, cny_per_usd=5, propagate_fn=propagation
    )
    return (CompositeTracer([live, record_only]) if record_only else live), sdk, propagation


def _children(observation):
    return {child["handle"].name: child["handle"] for child in observation.child_calls}


def _one_child(observation, name):
    (child,) = [
        item["handle"] for item in observation.child_calls if item["kwargs"]["name"] == name
    ]
    return child


class _EmptyExperience:
    async def search_experiences(
        self, query: str, *, limit: int, exclude_post_id: int
    ) -> tuple[KnowledgeDocument, ...]:
        return ()


@pytest.mark.parametrize("entry_kind", ["comment", "post"])
async def test_live_pipeline_parents_and_leaf_usage(tmp_path, entry_kind, caplog) -> None:
    policy = _policy("policy-1", "2025级转专业申请截止于11月20日17:00。")
    store = PolicyMarkdownStore(tmp_path / "policy")
    await store.publish_full([policy], None, 0)
    async with store.read_snapshot() as snapshot:
        (document_id,) = snapshot.docs_md
    navigation_llm = FakeLLM(json.dumps({"doc_ids": [document_id], "done": True}), model="nav")
    navigator = PolicyMarkdownNavigator(store, navigation_llm)
    if entry_kind == "comment":
        thread = _deep_thread(content=f"@框框 {_QUERY}？")
        llm = FakeLLM(responses=[_POLICY_DECISION, _CHAIN_SUMMARY, _CITED])
        deps, spy = _comment_deps(thread, llm)
        event, entry = _comment_event(thread), run
        tracer, sdk, propagation = _tracing(spy)
        user_id, total = 42, 2000
    else:
        event = _post_event(content=f"{_QUERY}？想知道申请的截止时间")
        llm = FakeLLM(responses=[_POLICY_DECISION, _CITED])
        tracer, sdk, propagation = _tracing()
        deps = _post_deps(tmp_path, event, llm=llm)
        entry, user_id, total = run_post, 12, 1500
    deps.tracer = tracer
    deps.policy_navigator = navigator
    deps.knowledge_source = _Knowledge(policy)
    deps.experience_retriever = _EmptyExperience()
    deps.llm_light = navigation_llm
    deps.light_llm_input_price_per_mtok = 10
    deps.light_llm_output_price_per_mtok = 20
    caplog.set_level("INFO", logger="quanta_bot.pipeline.pipeline")

    with trace_scope("request-id", "outbox-id"):
        assert await entry(event, deps) == "replied"

    assert "traceId=request-id eventId=outbox-id" in caplog.text
    (root,) = sdk.root_handles
    assert root.name == "pipeline.run"
    assert sdk.seeds == ["trace:request-id"]
    metadata = root.update_calls[-1]["metadata"]
    assert (metadata["trace_id"], metadata["event_id"], metadata["user_id"]) == (
        "request-id",
        "outbox-id",
        user_id,
    )
    assert metadata["total_prompt_tokens"] == total
    assert metadata["all_llm_usage_complete"] is True
    assert root.ended is True
    initial = propagation.calls[0]
    assert initial["environment"] == "dev"
    assert initial["session_id"] == f"post-{event.post_id}"
    assert initial["user_id"] == f"user-{user_id}"
    assert initial["version"] == deps.persona.persona_version
    assert initial["tags"] == [f"entry:{entry_kind}", "source:runtime"]
    assert "decision:replied" in propagation.calls[-1]["tags"]

    stages = _children(root)
    assert stages["decision"].as_type == stages["context"].as_type == "span"
    assert stages["generation"].as_type == "span"
    assert stages["policy_lookup"].as_type == stages["policy_resolve"].as_type == "retriever"
    assert stages["experience_search"].as_type == "retriever"
    assert stages["write_guard"].as_type == "guardrail"
    assert stages["write"].as_type == "tool"
    assert stages["write_guard"].update_calls[-1]["output"] == {
        "leak_hits": (),
        "skip": False,
        "reason": None,
    }
    for parent, name, model, cost_li, usd in (
        ("decision", "decision_llm", "fake-llm", 8, 0.0016),
        ("policy_lookup", "policy_nav_llm", "nav", 7, 0.0014),
        ("generation", "generation_llm", "fake-llm", 8, 0.0016),
    ):
        leaf = _one_child(stages[parent], name)
        assert leaf.as_type == "generation" and leaf.ended
        update = leaf.update_calls[-1]
        assert update["model"] == model
        assert update["usage_details"] == {"input": 500, "output": 100}
        assert update["cost_details"] == {"total": usd}
        assert update["metadata"]["cost_li"] == cost_li
        assert update["metadata"]["cost_currency"] == "USD"
        assert update["metadata"]["cny_per_usd"] == 5
    for parent in (root, *stages.values()):
        assert parent.ended
        assert all("usage_details" not in update for update in parent.update_calls)
        assert all("cost_details" not in update for update in parent.update_calls)
    if entry_kind == "comment":
        assert _one_child(stages["context"], "summarize").as_type == "generation"
        (trace,) = spy.traces
        assert trace.langfuse_trace_id == sdk.root_calls[0]["trace_context"]["trace_id"]
    else:
        assert stages["context"].child_calls == []


async def test_format_repair_with_usage_counts_two_generation_calls_once_each() -> None:
    thread = _thread(content="@框框 帮我看看提交作业的问题")
    decision_llm = _ScriptedLLM(
        LLMResult(content="不是 JSON", prompt_tokens=7, completion_tokens=2),
        LLMResult(
            content=_DECISION[:-1] + ',"prompt_tokens":99999,"completion_tokens":99999}',
            prompt_tokens=11,
            completion_tokens=3,
        ),
    )
    generation_llm = _ScriptedLLM(
        LLMResult(content="你今晚就要交？能等到明天吗？", prompt_tokens=500, completion_tokens=100),
        LLMClientError(
            "repair failed", prompt_tokens=200, completion_tokens=50, usage_complete=True
        ),
        model="light-test",
    )
    deps, spy = _comment_deps(thread, decision_llm)
    deps.tracer, sdk, _ = _tracing(spy)
    deps.llm_light = generation_llm
    deps.light_llm_input_price_per_mtok = 10
    deps.light_llm_output_price_per_mtok = 20
    await deps.kv.set(budget.cost_key(datetime.now(UTC).date()), "21000", 60)

    assert await run(_comment_event(thread), deps) == "failed"
    assert deps.reply_writer.written == []
    (trace,) = spy.traces
    assert (trace.prompt_tokens, trace.completion_tokens, trace.cost_li) == (700, 150, 10)
    assert trace.model_name == "light-test"
    assert (trace.total_prompt_tokens, trace.total_completion_tokens) == (718, 155)
    assert trace.all_llm_usage_complete is True
    assert await deps.kv.get(budget.cost_key(datetime.now(UTC).date())) == "21010"
    first, second = generation_llm.collectors
    assert first is not None and first is second is decision_llm.collectors[0]
    assert [
        (call.stage, call.prompt_tokens, call.completion_tokens)
        for call in first.calls
        if call.stage == "generation_llm"
    ] == [("generation_llm", 500, 100), ("generation_llm", 200, 50)]
    (root,) = sdk.root_handles
    generation = _one_child(root, "generation")
    assert [item["kwargs"]["name"] for item in generation.child_calls] == [
        "generation_llm",
        "generation_llm",
    ]
    first_leaf, second_leaf = [item["handle"].update_calls[-1] for item in generation.child_calls]
    assert first_leaf["usage_details"] == {"input": 500, "output": 100}
    assert first_leaf["cost_details"] == {"total": 0.0014}
    assert second_leaf["usage_details"] == {"input": 200, "output": 50}
    assert second_leaf["cost_details"] == {"total": 0.0006}
    assert second_leaf["level"] == "ERROR"
    assert second_leaf["status_message"] == "repair failed"
    assert generation.update_calls[-1]["level"] == root.update_calls[-1]["level"] == "ERROR"
    assert "usage_details" not in generation.update_calls[-1]
    decision = _one_child(root, "decision")
    assert [item["handle"].update_calls[-1]["usage_details"] for item in decision.child_calls] == [
        {"input": 7, "output": 2},
        {"input": 11, "output": 3},
    ]


async def test_summary_cache_hit_creates_no_leaf_or_extra_usage() -> None:
    thread = _deep_thread()
    llm = FakeLLM(responses=[_DECISION, _CHAIN_SUMMARY, _REPLY, _DECISION, _REPLY])
    deps, spy = _comment_deps(thread, llm)
    deps.tracer, sdk, _ = _tracing(spy)
    assert await run(_comment_event(thread), deps) == "replied"

    event = _comment_event(thread).model_copy(update={"comment_id": 201, "event_id": "evt-201"})
    current = thread.chain[-1].model_copy(update={"comment_id": event.comment_id})
    deps.comment_tree = FakeCommentTreeFetcher(
        post=thread.post, chain=(*thread.chain[:-1], current), answer=thread.answer
    )
    assert await run(event, deps) == "replied"

    miss, hit = [_one_child(root, "context") for root in sdk.root_handles]
    assert _one_child(miss, "summarize").ended
    assert hit.child_calls == []
    assert hit.update_calls[-1]["output"]["used_summary_cache"] is True
    assert len(llm.calls) == 5
    assert sdk.seeds == ["event:evt-200", "event:evt-201"]
    assert [trace.total_prompt_tokens for trace in spy.traces] == [1500, 1000]


async def test_policy_timeout_keeps_completed_round_usage_and_ends_cancelled_leaf(tmp_path) -> None:
    policy = _policy("policy-1", "2025级转专业申请截止于11月20日17:00。")
    store = PolicyMarkdownStore(tmp_path / "policy")
    await store.publish_full([policy], None, 0)
    async with store.read_snapshot() as snapshot:
        (topic_id,) = snapshot.topic_entries

    class TimedOutNavigation:
        model_name = "timed-out-nav"

        def __init__(self):
            self.calls = 0

        async def complete(self, system, user, **options):
            self.calls += 1
            if self.calls == 1:
                return LLMResult(
                    content=json.dumps({"topics": [topic_id], "done": False}),
                    prompt_tokens=120,
                    completion_tokens=15,
                )
            await asyncio.Event().wait()
            raise AssertionError("第二轮应被超时取消")

    model = TimedOutNavigation()
    event = _post_event(content=f"{_QUERY}？想知道申请的截止时间")
    tracer, sdk, _ = _tracing()
    deps = _post_deps(tmp_path, event, tracer=tracer, llm=FakeLLM(_POLICY_DECISION))
    deps.policy_navigator = PolicyMarkdownNavigator(store, model)
    deps.policy_lookup_timeout_seconds = 0.2
    deps.experience_retriever = _EmptyExperience()

    assert await run_post(event, deps) == "skipped_no_evidence"
    assert model.calls == 2
    assert deps.reply_writer.written == []
    (root,) = sdk.root_handles
    assert root.update_calls[-1]["metadata"]["total_prompt_tokens"] == 620
    assert root.update_calls[-1]["metadata"]["total_completion_tokens"] == 115
    assert root.update_calls[-1]["metadata"]["all_llm_usage_complete"] is False
    lookup = _one_child(root, "policy_lookup")
    first, cancelled = [item["handle"] for item in lookup.child_calls]
    assert first.name == cancelled.name == "policy_nav_llm"
    assert first.update_calls[-1]["usage_details"] == {"input": 120, "output": 15}
    assert cancelled.update_calls[-1]["level"] == "ERROR"
    assert cancelled.update_calls[-1]["metadata"]["usage_complete"] is False
    assert "usage_details" not in cancelled.update_calls[-1]
    assert first.ended and cancelled.ended and lookup.ended


async def test_concurrent_new_posts_keep_isolated_trace_attributes_and_usage(tmp_path) -> None:
    first = _post_event(event_id="")
    second = _post_event(event_id="", post_id=71, author_user_id=13, title="编程实践")
    tracer, sdk, propagation = _tracing()
    dependencies = [
        _post_deps(tmp_path / str(event.post_id), event, tracer=tracer) for event in (first, second)
    ]
    barrier = asyncio.Barrier(2)

    class OverlappingLLM:
        model_name = "overlap"

        async def complete(self, system, user, *, max_tokens=None, **options):
            if max_tokens == 4000:
                await barrier.wait()
                assert len(sdk.root_handles) == 2
                assert all(not root.ended for root in sdk.root_handles)
                return LLMResult(content=_POST_DECISION, prompt_tokens=30, completion_tokens=5)
            tokens = 170 if "编程实践" in user else 70
            return LLMResult(content="可以先列出最小可运行流程。", prompt_tokens=tokens)

    llm = OverlappingLLM()
    for deps in dependencies:
        deps.llm = llm
    assert await asyncio.wait_for(
        asyncio.gather(run_post(first, dependencies[0]), run_post(second, dependencies[1])), 3
    ) == ["replied", "replied"]

    assert set(sdk.seeds) == {"post:70", "post:71"}
    by_post = {
        root.update_calls[-1]["metadata"]["post_id"]: root.update_calls[-1]["metadata"]
        for root in sdk.root_handles
    }
    assert {
        post: (metadata["user_id"], metadata["total_prompt_tokens"])
        for post, metadata in by_post.items()
    } == {70: (12, 100), 71: (13, 200)}
    trace_ids = {metadata["langfuse_trace_id"] for metadata in by_post.values()}
    assert trace_ids == {
        hashlib.sha256(b"post:70").hexdigest()[:32],
        hashlib.sha256(b"post:71").hexdigest()[:32],
    }
    assert {
        (entry["user_id"], entry["session_id"], tuple(entry["tags"]))
        for entry in propagation.calls
        if "user_id" in entry
    } == {
        ("user-12", "post-70", ("entry:post", "source:runtime")),
        ("user-13", "post-71", ("entry:post", "source:runtime")),
    }
    assert current_usage_collector() is None


async def test_legacy_tracer_receives_one_complete_terminal_trace() -> None:
    thread = _deep_thread()
    llm = FakeLLM(responses=[_DECISION, _CHAIN_SUMMARY, _REPLY], model="configured-model")
    deps, spy = _comment_deps(thread, llm)
    assert await run(_comment_event(thread), deps) == "replied"
    (trace,) = spy.traces
    assert (trace.user_id, trace.model_name, trace.total_prompt_tokens) == (
        42,
        "configured-model",
        1500,
    )
    assert (trace.langfuse_trace_id, trace.total_completion_tokens) == (None, 300)


class _FailingLiveTracer:
    langfuse_trace_id = "d" * 32

    def __init__(self) -> None:
        self.traces = []
        self.closed = False

    @contextmanager
    def start_run(self, start):
        try:
            yield self
        finally:
            self.closed = True

    def start_step(self, name, **kwargs):
        raise RuntimeError("start_step offline")

    def finish(self, trace):
        self.traces.append(trace)
        raise RuntimeError("finish offline")

    async def record(self, trace):
        pytest.fail("实时会话打开后不得重复调用 record")


async def test_start_step_and_finish_failures_do_not_break_reply(caplog) -> None:
    thread = _deep_thread()
    llm = FakeLLM(responses=[_DECISION, _CHAIN_SUMMARY, _REPLY])
    deps, _ = _comment_deps(thread, llm)
    tracer = deps.tracer = _FailingLiveTracer()

    assert await run(_comment_event(thread), deps) == "replied"

    (reply,) = deps.reply_writer.written
    assert reply.content.endswith(_REPLY)
    (trace,) = tracer.traces
    assert trace.total_prompt_tokens == 1500
    assert tracer.closed is True
    assert "start_step offline" in caplog.text and "finish offline" in caplog.text


async def test_post_retry_error_survives_observation_failure(tmp_path) -> None:
    original = PostRetryError("post context unavailable")

    class FailingFetch:
        async def fetch_post_context(self, post_id):
            raise original

    event = _post_event()
    tracer = _FailingLiveTracer()
    deps = _post_deps(tmp_path, event, tracer=tracer, post_context_fetcher=FailingFetch())

    with pytest.raises(PostRetryError) as caught:
        await run_post(event, deps)

    assert caught.value is original
    assert deps.reply_writer.written == []
    (trace,) = tracer.traces
    assert (trace.decision, trace.reason, trace.error) == ("failed", str(original), str(original))
    assert trace.total_prompt_tokens is None
    assert trace.all_llm_usage_complete is None
    assert tracer.closed is True


async def test_post_decision_llm_error_does_not_charge_generation_budget(tmp_path) -> None:
    """新帖决策阶段抛带 token 的 LLMClientError，绝不扣减 Redis 生成预算或写入 cost_li。"""
    event = _post_event(event_id="evt-dec-err", post_id=79)

    class _Spy:
        def __init__(self) -> None:
            self.traces = []

        async def record(self, trace) -> None:
            self.traces.append(trace)

    spy = _Spy()
    deps = _post_deps(tmp_path / "dec-err", event, tracer=spy)

    class _DecisionFailLLM:
        model_name = "fail-dec"

        async def complete(self, system, user, **kwargs):
            raise LLMClientError("bad decision", prompt_tokens=500, completion_tokens=100)

    deps.llm = _DecisionFailLLM()
    assert await run_post(event, deps) == "failed"
    trace = spy.traces[-1]
    assert trace.cost_li is None
    assert trace.daily_cost_li_after is None
    assert await budget.read_cost(deps.kv, datetime.now(UTC).date()) == 0
