"""infra/tracing —— RunTracer 端口实现（Langfuse v4 实时多节点上报 / NullTracer / CompositeTracer）。

职责：
1. 把管线执行上报为 Langfuse v4 实时多节点观测树（pipeline.run 根 span + 各阶段子观测 + 叶子 generation）。
2. 通过 resolve_langfuse_trace_seed 保证新帖（comment_id=0）与评测多轮重试绝不撞车。
3. 通过 propagate_attributes 写入合法 ASCII 的 session_id/user_id/environment/version/tags；
   叶子 generation 写入原生 model/usage_details 与按可配置汇率换算的 USD cost_details
   （三方人民币对账仍以根 metadata 整数 cost_li 为唯一口径）。
4. 提供 CompositeTracer，使实时 LangfuseTracer 与仅实现 record() 的本地 Spy/JSONL 证据记录器
   在同一 run 内各自恰好执行一次，互不干扰。

边界：
- 观测边界：Langfuse 任何故障均 WARNING 留痕、绝不抛出，绝不阻断业务或评测主流程。
- 异步边界：aclose() 通过 asyncio.to_thread 执行同步 flush，不阻塞事件循环。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from typing import Any, Literal

from langfuse import Langfuse, propagate_attributes

from quanta_bot.pipeline.ports import (
    ObservationKind,
    RunTrace,
    RunTracer,
    RunTraceSession,
    RunTraceStart,
    StepRecorder,
    SupportsLiveTracing,
)

logger = logging.getLogger(__name__)

_DEFAULT_CNY_PER_USD = 7.2
_ENV_PATTERN = re.compile(r"^[a-z0-9_-]{1,40}$")
_MODE_TAG_MAP: dict[str, str] = {
    "专业答疑": "qa",
    "生活玩梗": "banter",
    "情绪陪伴": "emotion",
    "治理": "governance",
}


def sanitize_environment(value: str | None, *, fallback: str = "dev") -> str:
    """规范化 Langfuse environment（小写字母/数字/_/-，≤40 字符，不以 langfuse 开头）。"""
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", (value or "").strip().lower()).strip("-_")[:40]
    if not cleaned or cleaned.startswith("langfuse") or not _ENV_PATTERN.fullmatch(cleaned):
        return fallback
    return cleaned


def _ascii_token(value: str | None, *, max_len: int = 200) -> str | None:
    if not value:
        return None
    normalized = value.strip()
    if not normalized:
        return None
    ascii_only = normalized.encode("ascii", errors="ignore").decode("ascii").strip()
    if not ascii_only:
        return None
    return ascii_only[:max_len]


def _safe_tag(prefix: str, raw_value: str | None) -> str | None:
    if raw_value is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9_.:/-]+", "_", str(raw_value).strip()).strip("_")
    if not cleaned:
        return None
    tag = f"{prefix}:{cleaned}"
    return tag[:200]


def cost_li_to_usd(cost_li: int | None, cny_per_usd: float = _DEFAULT_CNY_PER_USD) -> float | None:
    """把人民币厘折算为 USD（Langfuse 原生 cost_details 单位为 USD）。"""
    if cost_li is None:
        return None
    rate = cny_per_usd if cny_per_usd > 0 else _DEFAULT_CNY_PER_USD
    return round((cost_li / 1000.0) / rate, 8)


def resolve_langfuse_trace_seed(
    *,
    trace_id: str | None = None,
    event_id: str | None = None,
    entry_kind: str = "comment",
    post_id: int = 0,
    comment_id: int = 0,
    eval_run_id: str | None = None,
    eval_layer: str | None = None,
    eval_case_id: str | None = None,
    eval_run_number: int | None = None,
    eval_attempt: int | None = None,
) -> str:
    """按稳定优先级生成不撞车的 Langfuse trace seed。

    - 评测态（带 eval_run_id）：优先包含 (eval_run, layer, case_id, run_number, attempt)；
      E2E 多触发业务根无 case_id 时按 (eval_run, layer, event_id/trace_id) 区分。
    - 运行态：trace_id > event_id > post:{post_id}（新帖防 run-0 撞车）> run-{comment_id}。
    """
    if eval_run_id:
        layer = eval_layer or "eval"
        if eval_case_id:
            run_no = eval_run_number if eval_run_number is not None else 1
            attempt_no = eval_attempt if eval_attempt is not None else 1
            return f"eval:{eval_run_id}:{layer}:{eval_case_id}:r{run_no}:a{attempt_no}"
        if event_id:
            return f"eval:{eval_run_id}:{layer}:event:{event_id}"
        if trace_id:
            return f"eval:{eval_run_id}:{layer}:trace:{trace_id}"
        return f"eval:{eval_run_id}:{layer}:post:{post_id}:comment:{comment_id}"

    if trace_id:
        return f"trace:{trace_id}"
    if event_id:
        return f"event:{event_id}"
    if entry_kind == "post":
        return f"post:{post_id}"
    return f"run-{comment_id}"


def build_deterministic_score_id(eval_run_id: str, trace_id: str, score_name: str) -> str:
    """生成幂等 score_id，重复上传同一批次评测分数时覆盖去重。"""
    material = f"{eval_run_id}:{trace_id}:{score_name}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:32]


def _dedup_tags(candidates: Sequence[str | None]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def build_initial_tags(
    start: RunTraceStart,
    *,
    default_source: str = "runtime",
    default_eval_run_id: str | None = None,
    default_eval_layer: str | None = None,
) -> list[str]:
    source = start.source if start.source != "runtime" else default_source
    eval_run_id = start.eval_run_id or default_eval_run_id
    eval_layer = start.eval_layer or default_eval_layer
    return _dedup_tags(
        [
            _safe_tag("entry", start.entry_kind),
            _safe_tag("source", source),
            _safe_tag("eval_run", eval_run_id),
            _safe_tag("layer", eval_layer),
        ]
    )


def build_final_tags(
    trace: RunTrace,
    *,
    default_source: str = "runtime",
    default_eval_run_id: str | None = None,
    default_eval_layer: str | None = None,
) -> list[str]:
    source = trace.source if trace.source != "runtime" else default_source
    eval_run_id = trace.eval_run_id or default_eval_run_id
    eval_layer = trace.eval_layer or default_eval_layer
    mapped_mode = _MODE_TAG_MAP.get(trace.mode or "", trace.mode)
    return _dedup_tags(
        [
            _safe_tag("entry", trace.entry_kind),
            _safe_tag("source", source),
            _safe_tag("eval_run", eval_run_id),
            _safe_tag("layer", eval_layer),
            _safe_tag("decision", trace.decision),
            _safe_tag("mode", mapped_mode) if mapped_mode else None,
            _safe_tag("tier", trace.cost_tier) if trace.cost_tier else None,
            "degraded:retrieval" if trace.retrieval_degraded else None,
            "degraded:memory" if trace.memory_degraded else None,
            "model:light" if trace.light_model_used else None,
            "alert:leak_hit" if trace.leak_hits else None,
        ]
    )


def _is_error_trace(trace: RunTrace) -> bool:
    return bool(trace.error) or trace.decision in ("failed", "failed_breaker")


def _root_metadata(
    trace: RunTrace,
    *,
    effective_source: str,
    effective_eval_run_id: str | None,
    effective_eval_layer: str | None,
    cny_per_usd: float,
    redact_io: bool = False,
) -> dict[str, Any]:
    payload = trace.model_dump(mode="json")
    if redact_io:
        for secret_key in ("trigger_content", "context_text", "generated_content", "error"):
            if payload.get(secret_key) is not None:
                payload[secret_key] = "[redacted]"
        payload["reason"] = "[redacted]"
    payload["source"] = effective_source
    if effective_eval_run_id and not payload.get("eval_run_id"):
        payload["eval_run_id"] = effective_eval_run_id
    if effective_eval_layer and not payload.get("eval_layer"):
        payload["eval_layer"] = effective_eval_layer
    payload["business_trace_id"] = trace.trace_id
    payload["event_id"] = trace.event_id
    payload["cny_per_usd"] = cny_per_usd
    return payload


class NullTracer:
    """空实现（fake_mode / Langfuse 未配置时降级）。"""

    async def record(self, trace: RunTrace) -> None:
        return None


class _LangfuseStepHandle:
    """包装单个 Langfuse 子观测句柄，显式挂接父子节点，异常全兜底为 WARNING。"""

    def __init__(self, observation: Any, *, cny_per_usd: float, redact_io: bool = False) -> None:
        self._observation = observation
        self._cny_per_usd = cny_per_usd
        self._redact_io = redact_io
        self._ended = False

    def update(
        self,
        *,
        output: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
        usage_details: dict[str, int] | None = None,
        cost_li: int | None = None,
        level: Literal["DEBUG", "DEFAULT", "WARNING", "ERROR"] | None = None,
        status_message: str | None = None,
    ) -> None:
        if self._observation is None or self._ended:
            return
        update_fn = getattr(self._observation, "update", None)
        if update_fn is None:
            return
        kwargs: dict[str, Any] = {}
        if output is not None:
            kwargs["output"] = "[redacted]" if self._redact_io else output
        meta = dict(metadata) if metadata else {}
        if cost_li is not None:
            usd_cost = cost_li_to_usd(cost_li, self._cny_per_usd)
            if usd_cost is not None:
                kwargs["cost_details"] = {"total": usd_cost}
                meta["cost_li"] = cost_li
                meta["cost_currency"] = "USD"
                meta["cny_per_usd"] = self._cny_per_usd
        if meta:
            kwargs["metadata"] = meta
        if model is not None:
            kwargs["model"] = model
        if usage_details is not None:
            kwargs["usage_details"] = usage_details
        if level is not None:
            kwargs["level"] = level
        if status_message is not None:
            kwargs["status_message"] = "[redacted]" if self._redact_io else status_message
        if not kwargs:
            return
        try:
            update_fn(**kwargs)
        except Exception as exc:
            logger.warning("Langfuse 子观测 update 失败（已忽略）：%s", exc)

    def start_child(
        self,
        name: str,
        *,
        as_type: ObservationKind = "span",
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
    ) -> StepRecorder:
        if self._observation is None:
            return _LangfuseStepHandle(
                None, cny_per_usd=self._cny_per_usd, redact_io=self._redact_io
            )
        kwargs: dict[str, Any] = {"name": name, "as_type": as_type}
        if input is not None:
            kwargs["input"] = "[redacted]" if self._redact_io else input
        if metadata is not None:
            kwargs["metadata"] = metadata
        if model is not None and as_type == "generation":
            kwargs["model"] = model
        try:
            child_obs = self._observation.start_observation(**kwargs)
            return _LangfuseStepHandle(
                child_obs, cny_per_usd=self._cny_per_usd, redact_io=self._redact_io
            )
        except Exception as exc:
            logger.warning("Langfuse 子观测创建失败 name=%s（已忽略）：%s", name, exc)
            return _LangfuseStepHandle(
                None, cny_per_usd=self._cny_per_usd, redact_io=self._redact_io
            )

    def end(self) -> None:
        if self._observation is None or self._ended:
            return
        self._ended = True
        try:
            self._observation.end()
        except Exception as exc:
            logger.warning("Langfuse 子观测 end 失败（已忽略）：%s", exc)


class _LangfuseRunSession:
    """一次实时管线 run 的根观测会话；子观测显式挂在父句柄下，并发安全。"""

    def __init__(
        self,
        *,
        root_observation: Any,
        langfuse_trace_id: str | None,
        default_source: str,
        default_eval_run_id: str | None,
        default_eval_layer: str | None,
        cny_per_usd: float,
        propagate_fn: Any,
        redact_io: bool = False,
    ) -> None:
        self._root = root_observation
        self._langfuse_trace_id = langfuse_trace_id
        self._default_source = default_source
        self._default_eval_run_id = default_eval_run_id
        self._default_eval_layer = default_eval_layer
        self._cny_per_usd = cny_per_usd
        self._propagate_fn = propagate_fn
        self._redact_io = redact_io
        self._finished = False

    @property
    def langfuse_trace_id(self) -> str | None:
        return self._langfuse_trace_id

    def start_step(
        self,
        name: str,
        *,
        as_type: ObservationKind = "span",
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
        parent: StepRecorder | None = None,
    ) -> StepRecorder:
        if isinstance(parent, _LangfuseStepHandle):
            return parent.start_child(
                name,
                as_type=as_type,
                input=input,
                metadata=metadata,
                model=model,
            )
        if self._root is None:
            return _LangfuseStepHandle(
                None, cny_per_usd=self._cny_per_usd, redact_io=self._redact_io
            )
        kwargs: dict[str, Any] = {"name": name, "as_type": as_type}
        if input is not None:
            kwargs["input"] = "[redacted]" if self._redact_io else input
        if metadata is not None:
            kwargs["metadata"] = metadata
        if model is not None and as_type == "generation":
            kwargs["model"] = model
        try:
            obs = self._root.start_observation(**kwargs)
            return _LangfuseStepHandle(
                obs, cny_per_usd=self._cny_per_usd, redact_io=self._redact_io
            )
        except Exception as exc:
            logger.warning("Langfuse 阶段观测创建失败 name=%s（已忽略）：%s", name, exc)
            return _LangfuseStepHandle(
                None, cny_per_usd=self._cny_per_usd, redact_io=self._redact_io
            )

    def finish(self, trace: RunTrace) -> None:
        if self._finished or self._root is None:
            return
        self._finished = True
        effective_source = trace.source if trace.source != "runtime" else self._default_source
        effective_eval_run_id = trace.eval_run_id or self._default_eval_run_id
        effective_eval_layer = trace.eval_layer or self._default_eval_layer
        final_tags = build_final_tags(
            trace,
            default_source=self._default_source,
            default_eval_run_id=self._default_eval_run_id,
            default_eval_layer=self._default_eval_layer,
        )
        final_version = _ascii_token(trace.persona_version)
        try:
            # 在当前活跃根协程补打终态标签与版本，确保根观测带完整筛选维度。
            if self._propagate_fn is not None and (final_tags or final_version):
                prop_kwargs: dict[str, Any] = {}
                if final_tags:
                    prop_kwargs["tags"] = final_tags
                if final_version:
                    prop_kwargs["version"] = final_version
                with self._propagate_fn(**prop_kwargs):
                    pass
        except Exception as exc:
            logger.warning("Langfuse 终态标签补打失败（已忽略）：%s", exc)

        update_fn = getattr(self._root, "update", None)
        if update_fn is None:
            return
        metadata = _root_metadata(
            trace,
            effective_source=effective_source,
            effective_eval_run_id=effective_eval_run_id,
            effective_eval_layer=effective_eval_layer,
            cny_per_usd=self._cny_per_usd,
            redact_io=self._redact_io,
        )
        update_kwargs: dict[str, Any] = {
            "output": (
                f"{trace.decision}" if self._redact_io else f"{trace.decision}: {trace.reason}"
            ),
            "metadata": metadata,
            "level": "ERROR" if _is_error_trace(trace) else "DEFAULT",
        }
        if trace.error:
            update_kwargs["status_message"] = "[redacted]" if self._redact_io else trace.error[:300]
        if final_version:
            update_kwargs["version"] = final_version
        try:
            update_fn(**update_kwargs)
        except Exception as exc:
            logger.warning("Langfuse 根观测终态更新失败（已忽略）：%s", exc)


class LangfuseTracer:
    """Langfuse v4 真实现（支持实时多节点 start_run + 兼容单发 record + 幂等 create_score）。"""

    def __init__(
        self,
        public_key: str,
        secret_key: str,
        host: str,
        client: Any | None = None,
        *,
        environment: str = "dev",
        cny_per_usd: float = _DEFAULT_CNY_PER_USD,
        default_source: str = "runtime",
        default_eval_run_id: str | None = None,
        default_eval_layer: str | None = None,
        propagate_fn: Any | None = None,
        redact_io: bool = False,
    ) -> None:
        self._environment = sanitize_environment(environment)
        self._cny_per_usd = cny_per_usd if cny_per_usd > 0 else _DEFAULT_CNY_PER_USD
        self._default_source = default_source
        self._default_eval_run_id = default_eval_run_id
        self._default_eval_layer = default_eval_layer
        self._redact_io = redact_io
        self._propagate_fn = (
            propagate_fn
            if propagate_fn is not None
            else (propagate_attributes if client is None else None)
        )
        self._langfuse = client or Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            host=host,
            environment=self._environment,
        )

    @property
    def client(self) -> Any:
        return self._langfuse

    @property
    def environment(self) -> str:
        return self._environment

    @contextmanager
    def start_run(self, start: RunTraceStart) -> Iterator[RunTraceSession]:
        """开启单协程根观测与属性传播上下文；观测侧任何异常降级为空会话，不阻断业务。"""
        effective_source = start.source if start.source != "runtime" else self._default_source
        effective_eval_run_id = start.eval_run_id or self._default_eval_run_id
        effective_eval_layer = start.eval_layer or self._default_eval_layer
        effective_env = (
            "eval"
            if effective_source == "eval" or effective_eval_run_id is not None
            else self._environment
        )
        seed = resolve_langfuse_trace_seed(
            trace_id=start.trace_id,
            event_id=start.event_id,
            entry_kind=start.entry_kind,
            post_id=start.post_id,
            comment_id=start.comment_id,
            eval_run_id=effective_eval_run_id,
            eval_layer=effective_eval_layer,
            eval_case_id=start.eval_case_id,
            eval_run_number=start.eval_run_number,
            eval_attempt=start.eval_attempt,
        )
        stack = ExitStack()
        root: Any = None
        lf_trace_id: str | None = None
        try:
            lf_trace_id = self._langfuse.create_trace_id(seed=seed)
            root_kwargs: dict[str, Any] = {
                "trace_context": {"trace_id": lf_trace_id},
                "name": "pipeline.run",
                "as_type": "span",
                "input": "[redacted]" if self._redact_io else start.trigger_content,
                "metadata": {
                    "post_id": start.post_id,
                    "comment_id": start.comment_id,
                    "entry_kind": start.entry_kind,
                    "source": effective_source,
                    "business_trace_id": start.trace_id,
                    "event_id": start.event_id,
                },
                "end_on_exit": True,
            }
            safe_version = _ascii_token(start.persona_version)
            if safe_version:
                root_kwargs["version"] = safe_version
            root = stack.enter_context(self._langfuse.start_as_current_observation(**root_kwargs))
            if self._propagate_fn is not None:
                prop_kwargs: dict[str, Any] = {
                    "session_id": f"post-{start.post_id}",
                    "environment": effective_env,
                    "trace_name": "pipeline.run",
                    "tags": build_initial_tags(
                        start,
                        default_source=self._default_source,
                        default_eval_run_id=self._default_eval_run_id,
                        default_eval_layer=self._default_eval_layer,
                    ),
                }
                if start.user_id is not None:
                    prop_kwargs["user_id"] = f"user-{start.user_id}"
                if safe_version:
                    prop_kwargs["version"] = safe_version
                stack.enter_context(self._propagate_fn(**prop_kwargs))
        except Exception as exc:
            logger.warning("Langfuse 实时根观测启动失败（已降级，业务不受影响）：%s", exc)
            try:
                stack.close()
            except Exception:
                pass
            root = None

        session = _LangfuseRunSession(
            root_observation=root,
            langfuse_trace_id=lf_trace_id,
            default_source=self._default_source,
            default_eval_run_id=self._default_eval_run_id,
            default_eval_layer=self._default_eval_layer,
            cny_per_usd=self._cny_per_usd,
            propagate_fn=self._propagate_fn,
            redact_io=self._redact_io,
        )
        try:
            yield session
        finally:
            try:
                stack.close()
            except Exception as exc:
                logger.warning("Langfuse 实时根观测关闭失败（已忽略）：%s", exc)

    async def record(self, trace: RunTrace) -> None:
        """兼容单发模式：上报根观测 +（若进生成阶段）叶子 generation；一切异常兜底为 WARNING。"""
        effective_source = trace.source if trace.source != "runtime" else self._default_source
        effective_eval_run_id = trace.eval_run_id or self._default_eval_run_id
        effective_eval_layer = trace.eval_layer or self._default_eval_layer
        effective_env = (
            "eval"
            if effective_source == "eval" or effective_eval_run_id is not None
            else self._environment
        )
        try:
            seed = resolve_langfuse_trace_seed(
                trace_id=trace.trace_id,
                event_id=trace.event_id,
                entry_kind=trace.entry_kind,
                post_id=trace.post_id,
                comment_id=trace.comment_id,
                eval_run_id=effective_eval_run_id,
                eval_layer=effective_eval_layer,
                eval_case_id=trace.eval_case_id,
                eval_run_number=trace.eval_run_number,
                eval_attempt=trace.eval_attempt,
            )
            lf_trace_id = self._langfuse.create_trace_id(seed=seed)
            root_meta = _root_metadata(
                trace,
                effective_source=effective_source,
                effective_eval_run_id=effective_eval_run_id,
                effective_eval_layer=effective_eval_layer,
                cny_per_usd=self._cny_per_usd,
            )
            root_kwargs: dict[str, Any] = {
                "trace_context": {"trace_id": lf_trace_id},
                "name": "pipeline.run",
                "as_type": "span",
                "input": trace.trigger_content,
                "output": f"{trace.decision}: {trace.reason}",
                "metadata": root_meta,
                "level": "ERROR" if _is_error_trace(trace) else "DEFAULT",
                "end_on_exit": True,
            }
            if trace.error:
                root_kwargs["status_message"] = trace.error[:300]
            safe_version = _ascii_token(trace.persona_version)
            if safe_version:
                root_kwargs["version"] = safe_version

            final_tags = build_final_tags(
                trace,
                default_source=self._default_source,
                default_eval_run_id=self._default_eval_run_id,
                default_eval_layer=self._default_eval_layer,
            )
            with ExitStack() as stack:
                root = stack.enter_context(
                    self._langfuse.start_as_current_observation(**root_kwargs)
                )
                if self._propagate_fn is not None:
                    prop_kwargs: dict[str, Any] = {
                        "session_id": f"post-{trace.post_id}",
                        "environment": effective_env,
                        "trace_name": "pipeline.run",
                        "tags": final_tags,
                    }
                    if trace.user_id is not None:
                        prop_kwargs["user_id"] = f"user-{trace.user_id}"
                    if safe_version:
                        prop_kwargs["version"] = safe_version
                    stack.enter_context(self._propagate_fn(**prop_kwargs))

                if trace.generated_content is not None:
                    gen_meta: dict[str, Any] = {
                        "prompt_tokens": trace.prompt_tokens,
                        "completion_tokens": trace.completion_tokens,
                        "cost_li": trace.cost_li,
                        "daily_cost_li_after": trace.daily_cost_li_after,
                        "mode": trace.mode,
                    }
                    gen_kwargs: dict[str, Any] = {
                        "name": "generation",
                        "as_type": "generation",
                        "input": trace.context_text,
                        "output": trace.generated_content,
                        "metadata": gen_meta,
                    }
                    if trace.model_name:
                        gen_kwargs["model"] = trace.model_name
                    if trace.prompt_tokens is not None and trace.completion_tokens is not None:
                        gen_kwargs["usage_details"] = {
                            "input": trace.prompt_tokens,
                            "output": trace.completion_tokens,
                        }
                    usd_cost = cost_li_to_usd(trace.cost_li, self._cny_per_usd)
                    if usd_cost is not None:
                        gen_kwargs["cost_details"] = {"total": usd_cost}
                        gen_meta["cost_currency"] = "USD"
                        gen_meta["cny_per_usd"] = self._cny_per_usd
                    gen = root.start_observation(**gen_kwargs)
                    gen.end()
        except Exception as exc:  # 观测边界：Langfuse 故障不得阻断业务（WARNING 留痕）
            logger.warning("Langfuse 上报失败（已忽略，业务不受影响）：%s", exc)

    def create_score(
        self,
        *,
        trace_id: str,
        name: str,
        value: float | str,
        score_id: str | None = None,
        data_type: Literal["NUMERIC", "CATEGORICAL", "BOOLEAN"] | None = None,
        comment: str | None = None,
        metadata: dict[str, Any] | None = None,
        environment: str | None = None,
    ) -> None:
        """上报评测分数（显式带 environment 与可选幂等 score_id），失败只 WARNING。"""
        try:
            kwargs: dict[str, Any] = {
                "trace_id": trace_id,
                "name": name,
                "value": value,
                "environment": sanitize_environment(environment or self._environment),
            }
            if score_id is not None:
                kwargs["score_id"] = score_id
            if data_type is not None:
                kwargs["data_type"] = data_type
            if comment is not None:
                kwargs["comment"] = comment[:500]
            if metadata is not None:
                kwargs["metadata"] = metadata
            self._langfuse.create_score(**kwargs)
        except Exception as exc:
            logger.warning("Langfuse score 上报失败 name=%s（已忽略）：%s", name, exc)

    def flush(self) -> None:
        """强制清空上报队列（shutdown / integration 验证用）。"""
        try:
            self._langfuse.flush()
        except Exception as exc:
            logger.warning("Langfuse flush 失败（已忽略）：%s", exc)

    async def aclose(self) -> None:
        """收尾：放到工作线程执行同步 flush，避免阻塞事件循环。"""
        await asyncio.to_thread(self.flush)


class _CompositeStepHandle:
    def __init__(self, handles: list[StepRecorder]) -> None:
        self._handles = handles

    def update(
        self,
        *,
        output: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
        usage_details: dict[str, int] | None = None,
        cost_li: int | None = None,
        level: Literal["DEBUG", "DEFAULT", "WARNING", "ERROR"] | None = None,
        status_message: str | None = None,
    ) -> None:
        for handle in self._handles:
            try:
                handle.update(
                    output=output,
                    metadata=metadata,
                    model=model,
                    usage_details=usage_details,
                    cost_li=cost_li,
                    level=level,
                    status_message=status_message,
                )
            except Exception as exc:
                logger.warning("CompositeTracer 子节点 update 失败（已忽略）：%s", exc)

    def start_child(
        self,
        name: str,
        *,
        as_type: ObservationKind = "span",
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
    ) -> StepRecorder:
        children: list[StepRecorder] = []
        for handle in self._handles:
            try:
                children.append(
                    handle.start_child(
                        name,
                        as_type=as_type,
                        input=input,
                        metadata=metadata,
                        model=model,
                    )
                )
            except Exception as exc:
                logger.warning("CompositeTracer 子节点创建失败（已忽略）：%s", exc)
        return _CompositeStepHandle(children)

    def end(self) -> None:
        for handle in self._handles:
            try:
                handle.end()
            except Exception as exc:
                logger.warning("CompositeTracer 子节点 end 失败（已忽略）：%s", exc)


class _CompositeRunSession:
    def __init__(
        self,
        live_sessions: list[RunTraceSession],
        record_only_tracers: list[RunTracer],
    ) -> None:
        self._live_sessions = live_sessions
        self._record_only_tracers = record_only_tracers
        self._finished = False

    @property
    def langfuse_trace_id(self) -> str | None:
        for session in self._live_sessions:
            if session.langfuse_trace_id:
                return session.langfuse_trace_id
        return None

    def start_step(
        self,
        name: str,
        *,
        as_type: ObservationKind = "span",
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        model: str | None = None,
        parent: StepRecorder | None = None,
    ) -> StepRecorder:
        handles: list[StepRecorder] = []
        parent_list = parent._handles if isinstance(parent, _CompositeStepHandle) else None
        for index, session in enumerate(self._live_sessions):
            sub_parent = (
                parent_list[index]
                if parent_list is not None and index < len(parent_list)
                else parent
            )
            try:
                handles.append(
                    session.start_step(
                        name,
                        as_type=as_type,
                        input=input,
                        metadata=metadata,
                        model=model,
                        parent=sub_parent,
                    )
                )
            except Exception as exc:
                logger.warning("CompositeTracer start_step 失败（已忽略）：%s", exc)
        return _CompositeStepHandle(handles)

    def finish(self, trace: RunTrace) -> None:
        if self._finished:
            return
        self._finished = True
        enriched = (
            trace.model_copy(update={"langfuse_trace_id": self.langfuse_trace_id})
            if self.langfuse_trace_id and not trace.langfuse_trace_id
            else trace
        )
        for session in self._live_sessions:
            try:
                session.finish(enriched)
            except Exception as exc:
                logger.warning("CompositeTracer live finish 失败（已忽略）：%s", exc)

    async def notify_record_only(self, trace: RunTrace) -> None:
        enriched = (
            trace.model_copy(update={"langfuse_trace_id": self.langfuse_trace_id})
            if self.langfuse_trace_id and not trace.langfuse_trace_id
            else trace
        )
        for tracer in self._record_only_tracers:
            try:
                await tracer.record(enriched)
            except Exception as exc:
                logger.warning("CompositeTracer record-only 上报失败（已忽略）：%s", exc)


class CompositeTracer:
    """多目标扇出追踪器：实时 tracer 走 start_run，record-only tracer（Spy/JSONL）走 record。

    各 sink 互相隔离，单次 run 内每个 sink 恰好收到一次终态通知，绝不双发。
    """

    def __init__(self, tracers: Sequence[RunTracer]) -> None:
        self._tracers = tuple(tracers)

    @contextmanager
    def start_run(self, start: RunTraceStart) -> Iterator[_CompositeRunSession]:
        stack = ExitStack()
        live_sessions: list[RunTraceSession] = []
        record_only: list[RunTracer] = []
        for tracer in self._tracers:
            if isinstance(tracer, SupportsLiveTracing):
                try:
                    live_sessions.append(stack.enter_context(tracer.start_run(start)))
                except Exception as exc:
                    logger.warning("CompositeTracer start_run 单个 sink 失败（已忽略）：%s", exc)
            else:
                record_only.append(tracer)
        session = _CompositeRunSession(live_sessions, record_only)
        try:
            yield session
        finally:
            try:
                stack.close()
            except Exception as exc:
                logger.warning("CompositeTracer 退出单个 sink 失败（已忽略）：%s", exc)

    async def record(self, trace: RunTrace) -> None:
        for tracer in self._tracers:
            try:
                await tracer.record(trace)
            except Exception as exc:
                logger.warning("CompositeTracer record 单个 sink 失败（已忽略）：%s", exc)

    async def aclose(self) -> None:
        for tracer in self._tracers:
            closer = getattr(tracer, "aclose", None)
            if closer is not None:
                try:
                    await closer()
                except Exception as exc:
                    logger.warning("CompositeTracer aclose 单个 sink 失败（已忽略）：%s", exc)
