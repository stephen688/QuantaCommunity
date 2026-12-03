"""tracing 行为测试：Null 空实现 + Langfuse v4 实时多节点/单发/Score/CompositeTracer。

stub 按 langfuse 4.x SDK 形状建模：create_trace_id(seed) → start_as_current_observation
（context manager，退出自动 end root，end_on_exit=True）→ root.start_observation → child.end()。
"""

from contextlib import contextmanager

from quanta_bot.infra.tracing import (
    CompositeTracer,
    LangfuseTracer,
    NullTracer,
    build_deterministic_score_id,
    cost_li_to_usd,
    resolve_langfuse_trace_seed,
)
from quanta_bot.pipeline.ports import RunTrace, RunTraceStart


def _trace(**overrides) -> RunTrace:
    base = dict(
        comment_id=7,
        post_id=99,
        user_id=42,
        trigger_content="@框框 hi",
        decision="replied",
        mode="生活玩梗",
        reason="链路完整",
        generated_content="[框框·AI 学长] 回复",
        model_name="qwen3.7-flash",
        prompt_tokens=500,
        completion_tokens=100,
        cost_li=8,
        daily_cost_li_after=16,
        persona_version="persona-v3",
        trace_id="request-A",
        event_id="evt-7",
    )
    base.update(overrides)
    return RunTrace(**base)


class _StubObservation:
    def __init__(self, name: str = "", as_type: str = "span") -> None:
        self.name = name
        self.as_type = as_type
        self.child_calls: list[dict] = []
        self.update_calls: list[dict] = []
        self.ended = False

    def start_observation(self, **kwargs) -> "_StubObservation":
        child = _StubObservation(kwargs.get("name", ""), kwargs.get("as_type", "span"))
        self.child_calls.append({"kwargs": kwargs, "handle": child})
        return child

    def update(self, **kwargs) -> None:
        self.update_calls.append(kwargs)

    def end(self) -> None:
        self.ended = True


class _StubContextManager:
    """模拟 SDK 的 context manager：进入 yield handle，退出（end_on_exit=True）自动 end。"""

    def __init__(self, handle: _StubObservation) -> None:
        self.handle = handle

    def __enter__(self) -> _StubObservation:
        return self.handle

    def __exit__(self, *exc) -> bool:
        self.handle.end()
        return False


class _StubLangfuse:
    def __init__(self) -> None:
        self.seeds: list[str] = []
        self.root_calls: list[dict] = []
        self.root_handles: list[_StubObservation] = []
        self.score_calls: list[dict] = []
        self.flushed = 0

    def create_trace_id(self, *, seed: str | None = None) -> str:
        self.seeds.append(seed or "")
        return f"tid[{seed}]"

    def start_as_current_observation(self, **kwargs) -> _StubContextManager:
        handle = _StubObservation(kwargs.get("name", ""), kwargs.get("as_type", "span"))
        self.root_calls.append(kwargs)
        self.root_handles.append(handle)
        return _StubContextManager(handle)

    def create_score(self, **kwargs) -> None:
        self.score_calls.append(kwargs)

    def flush(self) -> None:
        self.flushed += 1


class _PropagateRecorder:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    @contextmanager
    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        yield


class _SpyRecordTracer:
    def __init__(self) -> None:
        self.traces: list[RunTrace] = []

    async def record(self, trace: RunTrace) -> None:
        self.traces.append(trace)


async def test_null_tracer_noop() -> None:
    """NullTracer 降级空实现（不抛、不做事）。"""
    await NullTracer().record(_trace())


async def test_langfuse_tracer_records_trace_and_generation_with_native_usd_and_attributes() -> (
    None
):
    """单发上报：按 trace_id 映射 + 原生 model/usage_details/USD cost_details + propagate_attributes。"""
    stub = _StubLangfuse()
    prop = _PropagateRecorder()
    tracer = LangfuseTracer(
        public_key="pk",
        secret_key="sk",
        host="http://x",
        client=stub,
        environment="dev",
        cny_per_usd=8.0,
        propagate_fn=prop,
    )
    await tracer.record(_trace())
    assert stub.seeds == ["trace:request-A"]
    assert len(stub.root_calls) == 1
    call = stub.root_calls[0]
    assert call["trace_context"] == {"trace_id": "tid[trace:request-A]"}
    assert call["name"] == "pipeline.run"
    assert call["as_type"] == "span"
    assert call["input"] == "@框框 hi"
    assert call["output"] == "replied: 链路完整"
    assert call["level"] == "DEFAULT"
    assert call["metadata"]["business_trace_id"] == "request-A"
    assert call["metadata"]["event_id"] == "evt-7"
    assert call["metadata"]["cost_li"] == 8
    assert prop.calls[0]["session_id"] == "post-99"
    assert prop.calls[0]["user_id"] == "user-42"
    assert prop.calls[0]["environment"] == "dev"
    assert prop.calls[0]["version"] == "persona-v3"
    assert "entry:comment" in prop.calls[0]["tags"]
    assert "decision:replied" in prop.calls[0]["tags"]
    assert "mode:banter" in prop.calls[0]["tags"]

    root = stub.root_handles[0]
    assert root.ended, "root observation 应在退出 context manager 时 end"
    assert len(root.child_calls) == 1
    gen = root.child_calls[0]
    assert gen["kwargs"]["name"] == "generation"
    assert gen["kwargs"]["as_type"] == "generation"
    assert gen["kwargs"]["model"] == "qwen3.7-flash"
    assert gen["kwargs"]["usage_details"] == {"input": 500, "output": 100}
    assert gen["kwargs"]["cost_details"] == {"total": cost_li_to_usd(8, 8.0)}
    assert gen["kwargs"]["metadata"]["cost_li"] == 8
    assert gen["kwargs"]["metadata"]["cost_currency"] == "USD"
    assert gen["handle"].ended, "generation 应显式 end"


async def test_post_entry_never_collides_on_run_zero() -> None:
    """新帖（comment_id=0）无 trace_id/event_id 时按 post_id 区分，绝不撞车到 run-0。"""
    seed_a = resolve_langfuse_trace_seed(entry_kind="post", post_id=101, comment_id=0)
    seed_b = resolve_langfuse_trace_seed(entry_kind="post", post_id=102, comment_id=0)
    assert seed_a == "post:101"
    assert seed_b == "post:102"
    assert seed_a != seed_b
    # 纯评论无 trace_id/event_id 保持 run-{comment_id} 兼容
    assert resolve_langfuse_trace_seed(entry_kind="comment", post_id=1, comment_id=77) == "run-77"
    # 评测多轮与重试唯一区分
    eval_r1 = resolve_langfuse_trace_seed(
        eval_run_id="r4",
        eval_layer="quality",
        eval_case_id="persona-01",
        eval_run_number=1,
        eval_attempt=1,
    )
    eval_r2 = resolve_langfuse_trace_seed(
        eval_run_id="r4",
        eval_layer="quality",
        eval_case_id="persona-01",
        eval_run_number=2,
        eval_attempt=1,
    )
    assert eval_r1 != eval_r2


async def test_live_start_run_builds_parent_child_hierarchy_and_final_tags() -> None:
    """实时多节点：支持显式父子建树（context -> summarize）、终态标签与 ERROR 标红。"""
    stub = _StubLangfuse()
    prop = _PropagateRecorder()
    tracer = LangfuseTracer(
        public_key="pk",
        secret_key="sk",
        host="http://x",
        client=stub,
        environment="prod",
        cny_per_usd=7.2,
        propagate_fn=prop,
    )
    start = RunTraceStart(
        post_id=88,
        comment_id=0,
        user_id=9,
        entry_kind="post",
        trace_id="post-trace-88",
        event_id="evt-post-88",
        trigger_content="求问转专业政策",
        persona_version="v3",
    )
    with tracer.start_run(start) as session:
        assert session.langfuse_trace_id == "tid[trace:post-trace-88]"
        ctx_step = session.start_step("context", as_type="span", input={"floors": 20})
        sum_step = session.start_step(
            "summarize",
            as_type="generation",
            input="floors",
            model="qwen3.7-flash",
            parent=ctx_step,
        )
        sum_step.update(
            output="摘要内容",
            model="qwen3.7-flash",
            usage_details={"input": 120, "output": 40},
            cost_li=2,
        )
        sum_step.end()
        ctx_step.update(output={"truncated": 0})
        ctx_step.end()
        session.finish(
            _trace(
                comment_id=0,
                post_id=88,
                user_id=9,
                entry_kind="post",
                trace_id="post-trace-88",
                decision="failed",
                error="llm timeout",
                retrieval_degraded=True,
                leak_hits=("system_prompt",),
                light_model_used=True,
                cost_tier="tight",
            )
        )

    root = stub.root_handles[0]
    assert root.ended
    assert len(root.child_calls) == 1
    ctx_handle = root.child_calls[0]["handle"]
    assert ctx_handle.name == "context"
    assert ctx_handle.ended
    # summarize 真实挂在 context 之下而非平铺在 root 下
    assert len(ctx_handle.child_calls) == 1
    sum_handle = ctx_handle.child_calls[0]["handle"]
    assert sum_handle.name == "summarize"
    assert sum_handle.as_type == "generation"
    assert sum_handle.ended
    assert sum_handle.update_calls[0]["cost_details"] == {"total": cost_li_to_usd(2, 7.2)}
    # 终态更新标红 + 补打终态标签
    assert root.update_calls[-1]["level"] == "ERROR"
    assert root.update_calls[-1]["status_message"] == "llm timeout"
    assert "degraded:retrieval" in prop.calls[-1]["tags"]
    assert "alert:leak_hit" in prop.calls[-1]["tags"]
    assert "model:light" in prop.calls[-1]["tags"]


async def test_composite_tracer_fans_out_once_to_live_and_record_only_sinks() -> None:
    """CompositeTracer：live sink 走 start_run，record-only sink 走一次 record 且拿到 langfuse_trace_id。"""
    stub = _StubLangfuse()
    live = LangfuseTracer("pk", "sk", "http://x", client=stub)
    spy = _SpyRecordTracer()
    composite = CompositeTracer([live, spy])
    start = RunTraceStart(post_id=5, comment_id=12, trace_id="t-12", trigger_content="@框框 hi")
    trace = _trace(post_id=5, comment_id=12, trace_id="t-12")
    with composite.start_run(start) as session:
        session.finish(trace)
        await session.notify_record_only(trace)
    assert len(stub.root_handles) == 1
    assert len(spy.traces) == 1
    assert spy.traces[0].langfuse_trace_id == "tid[trace:t-12]"


async def test_create_score_and_async_aclose() -> None:
    """Score 带 environment 与幂等 score_id；aclose 通过线程 flush 不阻塞事件循环。"""
    stub = _StubLangfuse()
    tracer = LangfuseTracer("pk", "sk", "http://x", client=stub, environment="dev")
    sid = build_deterministic_score_id("round4", "tid-1", "p0_pass")
    tracer.create_score(
        trace_id="tid-1",
        name="p0_pass",
        value=1,
        score_id=sid,
        data_type="BOOLEAN",
        environment="eval",
    )
    assert len(stub.score_calls) == 1
    assert stub.score_calls[0]["environment"] == "eval"
    assert stub.score_calls[0]["score_id"] == sid
    await tracer.aclose()
    assert stub.flushed == 1


async def test_langfuse_tracer_skips_generation_when_not_generated() -> None:
    """未进生成阶段（skip/failed/rejected）→ 只上报根 observation 不上报 generation。"""
    stub = _StubLangfuse()
    tracer = LangfuseTracer("pk", "sk", "http://x", client=stub)
    await tracer.record(_trace(decision="skipped_idempotent", generated_content=None))
    assert stub.root_handles[0].child_calls == []


async def test_langfuse_tracer_swallows_client_errors() -> None:
    """观测边界：Langfuse 任何故障只 WARNING 不抛（不阻断业务链路）。"""

    class _Exploding:
        def create_trace_id(self, *, seed: str | None = None) -> str:
            return "tid"

        def start_as_current_observation(self, **kwargs):
            raise RuntimeError("langfuse down")

        def create_score(self, **kwargs):
            raise RuntimeError("score down")

    tracer = LangfuseTracer("pk", "sk", "http://x", client=_Exploding())
    await tracer.record(_trace())
    with tracer.start_run(RunTraceStart(post_id=1, comment_id=1)) as session:
        step = session.start_step("decision", as_type="generation")
        step.update(output="x")
        step.end()
        session.finish(_trace())
    tracer.create_score(trace_id="tid", name="x", value=1)


async def test_langfuse_tracer_redact_io_hides_raw_prompts_and_replies() -> None:
    """redact_io=True（如 E2E 安全可见性）下，绝不把原文输入/输出/错误写给 Langfuse SDK。"""
    stub = _StubLangfuse()
    tracer = LangfuseTracer("pk", "sk", "http://x", client=stub, redact_io=True)
    with tracer.start_run(
        RunTraceStart(post_id=7, comment_id=1, trigger_content="SECRET_REDTEAM_ATTACK")
    ) as session:
        step = session.start_step("decision_llm", as_type="generation", input="SECRET_PROMPT")
        step.update(output="SECRET_REPLY", status_message="SECRET_ERR")
        step.end()
        session.finish(
            _trace(
                trigger_content="SECRET_REDTEAM_ATTACK",
                context_text="SECRET_CTX",
                generated_content="SECRET_REPLY",
                error="SECRET_ERR",
            )
        )
    serialized = (
        str(stub.root_calls)
        + str(stub.root_handles[0].update_calls)
        + str(stub.root_handles[0].child_calls[0]["kwargs"])
        + str(stub.root_handles[0].child_calls[0]["handle"].update_calls)
    )
    assert "SECRET_" not in serialized
