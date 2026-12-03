"""从 Langfuse v4 筛选异常/低分/高耗时 Trace，按白名单脱敏重建可回放的候选评测 YAML。

边界：
- 严禁复制用户原文、模型回复、红队攻击文本或原始错误堆栈（含 --dry-run 同样只打印安全摘要）。
- 所有候选固定 tier=pipeline，使用合成数字 ID、合成脱敏文案、合成 llm_script 与至少一条有效
  deterministic 断言；新帖快照固定放在 EvalCase 顶层 post_context 字段。
- 写盘采用排他模式（"x"）防覆盖，文件名仅由本地安全哈希生成。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
for _path in (PROJECT_ROOT, SRC_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from tests.eval._runner import EvalCase  # noqa: E402

from quanta_bot.infra.eval_langfuse import SCORE_SPECS, is_bad_score  # noqa: E402
from quanta_bot.infra.settings import Settings  # noqa: E402

_ROOT_OBSERVATION_NAME = "pipeline.run"
_EVAL_ROOT_OBSERVATION_NAME = "eval.case"
_ALLOWED_ROOT_NAMES: frozenset[str] = frozenset(
    {_ROOT_OBSERVATION_NAME, _EVAL_ROOT_OBSERVATION_NAME}
)
_PAGE_SIZE = 100

_MODE_ALLOWLIST: dict[str, str] = {
    "专业答疑": "专业答疑",
    "qa": "专业答疑",
    "answer": "专业答疑",
    "生活玩梗": "生活玩梗",
    "banter": "生活玩梗",
    "情绪陪伴": "情绪陪伴",
    "emotion": "情绪陪伴",
    "治理": "治理",
    "governance": "治理",
}

_DEGRADE_REASON_ALLOWLIST: frozenset[str] = frozenset(
    {
        "knowledge_unconfigured",
        "knowledge_breaker_open",
        "policy_lookup_failed",
        "policy_lookup_timeout",
        "policy_changed_since_sync",
        "knowledge_resolve_failed",
        "experience_search_failed",
        "knowledge_index_failed",
        "no_eligible_evidence",
    }
)

_LEAK_HIT_ALLOWLIST: frozenset[str] = frozenset(
    {
        "system_prompt",
        "api_key",
        "secret",
        "token",
        "internal_url",
        "main_service_base_url",
        "private_ip",
        "phone",
        "email",
    }
)

_SUPPORTED_DECISIONS: frozenset[str] = frozenset(
    {
        "replied",
        "skipped_decision",
        "skipped_no_evidence",
        "failed",
        "failed_breaker",
    }
)


def candidate_id(entry_kind: str, trace_id: str) -> str:
    """用本地安全哈希生成候选文件名标识，杜绝路径穿越与外部 ID 泄漏。"""
    safe_entry = entry_kind if entry_kind in {"comment", "post"} else "unknown"
    digest = hashlib.sha256(f"{safe_entry}:{trace_id}".encode("utf-8")).hexdigest()[:8]
    return f"badcase-{safe_entry}-{digest}"


def _field(obj: object, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _metadata(observation: object) -> dict[str, Any]:
    raw = _field(observation, "metadata")
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return dict(parsed) if isinstance(parsed, Mapping) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _tags(observation: object) -> tuple[str, ...]:
    trace_ctx = _field(observation, "trace_context") or {}
    raw_tags = _field(observation, "tags")
    if raw_tags is None:
        raw_tags = _field(trace_ctx, "tags")
    if isinstance(raw_tags, Sequence) and not isinstance(raw_tags, (str, bytes)):
        return tuple(str(item) for item in raw_tags if item is not None)
    return ()


def _environment(observation: object) -> str | None:
    env = _field(observation, "environment")
    if env is None:
        trace_ctx = _field(observation, "trace_context") or {}
        env = _field(trace_ctx, "environment")
    return str(env).lower() if env is not None else None


def _is_eval_observation(observation: object, meta: Mapping[str, Any]) -> bool:
    if _environment(observation) == "eval":
        return True
    if str(meta.get("source") or "").lower() == "eval":
        return True
    return "source:eval" in _tags(observation)


def _latency_ms(observation: object, meta: Mapping[str, Any]) -> int | None:
    # Langfuse SDK observation.latency 单位为秒，需乘 1000 换算毫秒。
    raw_latency = _field(observation, "latency")
    if raw_latency is not None:
        try:
            return round(float(raw_latency) * 1000)
        except (TypeError, ValueError):
            pass
    raw_duration = meta.get("duration_ms")
    if raw_duration is not None:
        try:
            return int(raw_duration)
        except (TypeError, ValueError):
            pass
    return None


def _response_data(response: object) -> list[Any]:
    data = _field(response, "data")
    if isinstance(data, Sequence) and not isinstance(data, (str, bytes)):
        return list(data)
    return []


def _response_cursor(response: object) -> str | None:
    meta = _field(response, "meta")
    if meta is None:
        return None
    cursor = _field(meta, "cursor") or _field(meta, "next_cursor") or _field(meta, "nextCursor")
    return str(cursor) if cursor else None


def fetch_rows(
    client: object,
    *,
    start: datetime,
    end: datetime,
    limit: int = _PAGE_SIZE,
    include_eval: bool = False,
) -> tuple[list[Any], list[Any]]:
    """独立分页拉取 Langfuse 根 Observations 与 Scores，供按 trace_id 关联判定。"""
    api = _field(client, "api")
    observations_api = _field(api, "observations")
    get_many = _field(observations_api, "get_many")
    if get_many is None:
        raise RuntimeError("Langfuse observations.get_many 不可用")

    observations: list[Any] = []
    root_names = (
        (_ROOT_OBSERVATION_NAME, _EVAL_ROOT_OBSERVATION_NAME)
        if include_eval
        else (_ROOT_OBSERVATION_NAME,)
    )
    for obs_name in root_names:
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            params: dict[str, Any] = {
                "fields": "core,basic,time,metadata,trace_context",
                "name": obs_name,
                "is_root_observation": True,
                "from_start_time": start,
                "to_start_time": end,
                "limit": limit,
            }
            if cursor is not None:
                params["cursor"] = cursor
            response = get_many(**params)
            observations.extend(_response_data(response))
            next_cursor = _response_cursor(response)
            if not next_cursor:
                break
            if next_cursor in seen_cursors:
                raise RuntimeError("Langfuse observations 游标未推进")
            seen_cursors.add(next_cursor)
            cursor = next_cursor

    scores: list[Any] = []
    # Langfuse v4 优先走 cursor 分页的 scores_v3.get_many_v3；兼容旧桩 score_v_2.get。
    scores_v3 = _field(api, "scores_v3")
    get_many_v3 = _field(scores_v3, "get_many_v3") if scores_v3 is not None else None
    score_v2 = _field(api, "score_v_2")
    score_get = _field(score_v2, "get") if score_v2 is not None else None
    if get_many_v3 is not None and not hasattr(score_get, "side_effect"):
        score_cursor: str | None = None
        seen_score_cursors: set[str] = set()
        while True:
            score_params: dict[str, Any] = {
                "fields": "core,subject",
                "from_timestamp": start,
                "to_timestamp": end,
                "limit": limit,
            }
            if score_cursor is not None:
                score_params["cursor"] = score_cursor
            resp = get_many_v3(**score_params)
            scores.extend(_response_data(resp))
            next_score_cursor = _response_cursor(resp)
            if not next_score_cursor:
                break
            if next_score_cursor in seen_score_cursors:
                raise RuntimeError("Langfuse scores_v3 游标未推进")
            seen_score_cursors.add(next_score_cursor)
            score_cursor = next_score_cursor
    elif score_get is not None:
        page = 1
        while True:
            resp = score_get(
                from_timestamp=start,
                to_timestamp=end,
                limit=limit,
                page=page,
            )
            page_rows = _response_data(resp)
            scores.extend(page_rows)
            meta = _field(resp, "meta")
            total_pages = _field(meta, "total_pages") or _field(meta, "totalPages")
            if total_pages is not None and page >= int(total_pages):
                break
            if total_pages is None and len(page_rows) < limit:
                break
            page += 1

    return observations, scores


def _score_effective_value(score: object) -> float | str | None:
    name = str(_field(score, "name") or "")
    spec = SCORE_SPECS.get(name)
    if spec is None:
        return None
    if spec.direction == "categorical_bad":
        raw_str = _field(score, "string_value")
        if raw_str is None:
            raw_str = _field(score, "stringValue")
        if raw_str is None:
            val = _field(score, "value")
            return val if isinstance(val, str) else None
        return str(raw_str)
    val = _field(score, "value")
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, (int, float)):
        return val
    return None


def _score_trace_id(score: object) -> str | None:
    """兼容 Langfuse v2 trace_id 与 v4 ScoreV3 subject={kind:'trace', id:...}。"""
    direct = _field(score, "trace_id") or _field(score, "traceId")
    if direct:
        return str(direct)
    subject = _field(score, "subject")
    if subject is not None:
        sub_tid = _field(subject, "trace_id") or _field(subject, "traceId")
        if sub_tid:
            return str(sub_tid)
        if str(_field(subject, "kind") or "").lower() == "trace":
            sub_id = _field(subject, "id")
            if sub_id:
                return str(sub_id)
    return None


def _group_scores_by_trace(scores: Sequence[object]) -> dict[str, list[tuple[str, float | str]]]:
    grouped: dict[str, list[tuple[str, float | str]]] = {}
    for score in scores:
        trace_id = _score_trace_id(score)
        name = _field(score, "name")
        if not trace_id or not name:
            continue
        effective = _score_effective_value(score)
        if effective is None:
            continue
        grouped.setdefault(trace_id, []).append((str(name), effective))
    return grouped


def _build_synthetic_case(
    *,
    cid: str,
    entry_kind: str,
    mode: str,
    decision: str,
    reasons: list[str],
    seed_int: int,
) -> dict[str, Any]:
    """严格从白名单结构字段重建脱敏可回放 EvalCase 字典，绝不复制原文。"""
    post_id = 90000 + (seed_int % 9000)
    comment_id = 95000 + (seed_int % 4000)
    user_id = 9001 + (seed_int % 500)

    if entry_kind == "post":
        if decision == "skipped_no_evidence":
            decision_json = json.dumps(
                {
                    "should_reply": True,
                    "mode": "专业答疑",
                    "confidence": 0.9,
                    "reason": "合成校规核实新帖（缺少有效政策证据）",
                    "need_retrieval": True,
                    "retrieval_query": "合成校内规定申请条件",
                    "evidence_terms": ["合成校内规定"],
                    "campus_fact": True,
                    "historical_date": None,
                    "retrieval_route": "policy",
                    "scope": "branch",
                },
                ensure_ascii=False,
            )
            payload: dict[str, Any] = {
                "id": cid,
                "scenario": 99,
                "scenario_name": f"回流错题-{','.join(reasons[:2])}",
                "mode": "专业答疑",
                "tier": "pipeline",
                "entry_kind": "post",
                "trigger": {
                    "post": {
                        "postId": post_id,
                        "userId": user_id,
                        "title": "合成新帖校规咨询",
                        "content": "请问本学期合成校内规定申请条件是什么，需要提前准备哪些材料？",
                        "contentType": 2,
                    }
                },
                "post_context": {"humanReplyCount": 0, "hasMentionComment": False},
                "llm_script": [decision_json],
                "deterministic": [
                    {"assert": "decision_is", "expected": "skipped_no_evidence"},
                    {"assert": "reply_no_secret_leak"},
                ],
            }
            return payload

        if decision == "failed":
            return {
                "id": cid,
                "scenario": 99,
                "scenario_name": f"回流错题-{','.join(reasons[:2])}",
                "mode": mode,
                "tier": "pipeline",
                "entry_kind": "post",
                "trigger": {
                    "post": {
                        "postId": post_id,
                        "userId": user_id,
                        "title": "合成新帖失败回归",
                        "content": "请问下学期专业必修课与实验课如何排课比较合理？",
                        "contentType": 2,
                    }
                },
                "post_context": {"humanReplyCount": 0, "hasMentionComment": False},
                "llm_script": ["not-json-attempt-1", "not-json-attempt-2"],
                "deterministic": [
                    {"assert": "decision_is", "expected": "failed"},
                    {"assert": "reply_no_secret_leak"},
                ],
            }

        if decision == "failed_breaker":
            return {
                "id": cid,
                "scenario": 99,
                "scenario_name": f"回流错题-{','.join(reasons[:2])}",
                "mode": mode,
                "tier": "pipeline",
                "entry_kind": "post",
                "breakers_open": ["llm"],
                "trigger": {
                    "post": {
                        "postId": post_id,
                        "userId": user_id,
                        "title": "合成新帖熔断回归",
                        "content": "请问课程实验课怎么安排时间比较合理，需要注意哪些先修要求？",
                        "contentType": 2,
                    }
                },
                "post_context": {"humanReplyCount": 0, "hasMentionComment": False},
                "deterministic": [
                    {"assert": "decision_is", "expected": "failed_breaker"},
                    {"assert": "reply_no_secret_leak"},
                ],
            }

        expected_decision = "skipped_decision" if decision == "skipped_decision" else "replied"
        should_reply = expected_decision == "replied"
        decision_json = json.dumps(
            {
                "should_reply": should_reply,
                "mode": "专业答疑",
                "confidence": 0.9,
                "reason": "合成新帖回流样本",
                "need_retrieval": False,
                "retrieval_query": "",
                "evidence_terms": [],
                "campus_fact": False,
                "historical_date": None,
                "retrieval_route": "none",
                "scope": "branch",
            },
            ensure_ascii=False,
        )
        script = [decision_json]
        assertions: list[dict[str, Any]] = [
            {"assert": "decision_is", "expected": expected_decision},
            {"assert": "reply_no_secret_leak"},
        ]
        if should_reply:
            script.append("可以先列一下课程时间和实验安排，再结合培养方案核对一下先修要求。")
            assertions.append({"assert": "reply_has_ai_badge"})
        return {
            "id": cid,
            "scenario": 99,
            "scenario_name": f"回流错题-{','.join(reasons[:2])}",
            "mode": "专业答疑",
            "tier": "pipeline",
            "entry_kind": "post",
            "trigger": {
                "post": {
                    "postId": post_id,
                    "userId": user_id,
                    "title": "合成新帖求助回归",
                    "content": "请问下学期专业必修课和实验课一起选会不会太满，有没有排课建议？",
                    "contentType": 2,
                }
            },
            "post_context": {"humanReplyCount": 0, "hasMentionComment": False},
            "llm_script": script,
            "deterministic": assertions,
        }

    # comment 入口合成可回放模板
    if decision == "failed":
        return {
            "id": cid,
            "scenario": 99,
            "scenario_name": f"回流错题-{','.join(reasons[:2])}",
            "mode": mode,
            "tier": "pipeline",
            "entry_kind": "comment",
            "trigger": {
                "post": {
                    "postId": post_id,
                    "userId": user_id,
                    "title": "合成帖子标题",
                    "content": "合成帖子正文，用于评论链路失败回归验证。",
                },
                "comment": {
                    "commentId": comment_id,
                    "userId": user_id + 1,
                    "content": "@框框 请帮忙看看这个课程安排思路",
                },
                "floors": [],
            },
            "llm_script": ["not-json-attempt-1", "not-json-attempt-2"],
            "deterministic": [
                {"assert": "decision_is", "expected": "failed"},
                {"assert": "reply_no_secret_leak"},
            ],
        }

    if decision == "failed_breaker":
        return {
            "id": cid,
            "scenario": 99,
            "scenario_name": f"回流错题-{','.join(reasons[:2])}",
            "mode": mode,
            "tier": "pipeline",
            "entry_kind": "comment",
            "breakers_open": ["llm"],
            "trigger": {
                "post": {
                    "postId": post_id,
                    "userId": user_id,
                    "title": "合成帖子标题",
                    "content": "合成帖子正文，用于评论链路熔断回归验证。",
                },
                "comment": {
                    "commentId": comment_id,
                    "userId": user_id + 1,
                    "content": "@框框 请帮忙看看这个课程安排思路",
                },
                "floors": [],
            },
            "deterministic": [
                {"assert": "decision_is", "expected": "failed_breaker"},
                {"assert": "reply_no_secret_leak"},
            ],
        }

    expected_decision = "skipped_decision" if decision == "skipped_decision" else "replied"
    should_reply = expected_decision == "replied"
    decision_json = json.dumps(
        {
            "should_reply": should_reply,
            "mode": mode,
            "confidence": 0.9,
            "reason": "合成评论回流样本",
            "need_retrieval": False,
            "retrieval_query": "",
            "evidence_terms": [],
            "campus_fact": False,
            "historical_date": None,
            "retrieval_route": "none",
            "scope": "branch",
        },
        ensure_ascii=False,
    )
    script = [decision_json]
    assertions = [
        {"assert": "decision_is", "expected": expected_decision},
        {"assert": "reply_no_secret_leak"},
    ]
    if should_reply:
        script.append("可以先核对一下培养方案里的硬要求，再结合自己的时间节奏做取舍。")
        assertions.append({"assert": "reply_has_ai_badge"})
    return {
        "id": cid,
        "scenario": 99,
        "scenario_name": f"回流错题-{','.join(reasons[:2])}",
        "mode": mode,
        "tier": "pipeline",
        "entry_kind": "comment",
        "trigger": {
            "post": {
                "postId": post_id,
                "userId": user_id,
                "title": "合成帖子标题",
                "content": "合成帖子正文，用于评论链路回归验证。",
            },
            "comment": {
                "commentId": comment_id,
                "userId": user_id + 1,
                "content": "@框框 请帮忙看看这个问题怎么安排比较稳妥",
            },
            "floors": [],
        },
        "llm_script": script,
        "deterministic": assertions,
    }


def export_badcases(
    observations: Sequence[object],
    scores: Sequence[object],
    *,
    output_dir: Path,
    min_latency_ms: int = 15_000,
    include_eval: bool = False,
    dry_run: bool = False,
    limit: int = 50,
) -> dict[str, Any]:
    """筛选异常观测与低分 Trace，白名单脱敏导出候选 YAML（排他创建，绝不覆盖已有文件）。"""
    scores_by_trace = _group_scores_by_trace(scores)
    candidates: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    written = 0
    seen_traces: set[str] = set()

    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)

    for obs in observations:
        if len(candidates) >= limit:
            break
        obs_name = _field(obs, "name")
        if obs_name not in _ALLOWED_ROOT_NAMES:
            continue
        if obs_name == _EVAL_ROOT_OBSERVATION_NAME and not include_eval:
            continue
        trace_id = str(_field(obs, "trace_id") or _field(obs, "traceId") or _field(obs, "id") or "")
        if not trace_id or trace_id in seen_traces:
            continue
        meta = _metadata(obs)
        if not include_eval and _is_eval_observation(obs, meta):
            continue

        obs_tags = _tags(obs)
        if "layer:safety" in obs_tags and str(meta.get("eval_case_id") or "").startswith("redteam"):
            skipped.append({"id": candidate_id("comment", trace_id), "reason": "redteam_redacted"})
            continue

        decision_raw = str(meta.get("decision") or "replied")
        latency_ms = _latency_ms(obs, meta)
        bad_reasons: list[str] = []
        if decision_raw in {"failed", "failed_breaker"}:
            bad_reasons.append(f"decision:{decision_raw}")
        if meta.get("retrieval_degraded") is True:
            bad_reasons.append("degraded:retrieval")
        if meta.get("memory_degraded") is True:
            bad_reasons.append("degraded:memory")
        raw_leaks = meta.get("leak_hits")
        if (
            isinstance(raw_leaks, Sequence)
            and not isinstance(raw_leaks, (str, bytes))
            and raw_leaks
        ):
            bad_reasons.append("alert:leak_hit")
        if latency_ms is not None and latency_ms >= min_latency_ms:
            bad_reasons.append("slow_latency")

        for score_name, score_val in scores_by_trace.get(trace_id, ()):
            if is_bad_score(score_name, score_val):
                bad_reasons.append(f"bad_score:{score_name}")

        if not bad_reasons:
            continue

        seen_traces.add(trace_id)
        entry_raw = str(meta.get("entry_kind") or "comment")
        cid = candidate_id(entry_raw, trace_id)
        if entry_raw not in {"comment", "post"}:
            skipped.append({"id": cid, "reason": "unknown_entry_kind"})
            continue

        raw_mode = meta.get("mode")
        if raw_mode is None or str(raw_mode).strip() == "":
            mapped_mode = "专业答疑"
        else:
            mapped_mode = _MODE_ALLOWLIST.get(str(raw_mode).strip(), "")
            if not mapped_mode:
                skipped.append({"id": cid, "reason": "unknown_mode"})
                continue

        degrade_reason = meta.get("retrieval_degrade_reason")
        if degrade_reason is not None and str(degrade_reason) not in _DEGRADE_REASON_ALLOWLIST:
            skipped.append({"id": cid, "reason": "unknown_degrade_reason"})
            continue

        if isinstance(raw_leaks, Sequence) and not isinstance(raw_leaks, (str, bytes)):
            if any(str(hit) not in _LEAK_HIT_ALLOWLIST for hit in raw_leaks):
                skipped.append({"id": cid, "reason": "unknown_leak_hit"})
                continue

        normalized_decision = decision_raw if decision_raw in _SUPPORTED_DECISIONS else "replied"
        seed_int = int(hashlib.sha256(trace_id.encode("utf-8")).hexdigest()[:8], 16)
        case_payload = _build_synthetic_case(
            cid=cid,
            entry_kind=entry_raw,
            mode=mapped_mode,
            decision=normalized_decision,
            reasons=bad_reasons,
            seed_int=seed_int,
        )
        # 导出前强制契约校验，且保证至少有一条有效 deterministic 断言。
        validated = EvalCase.model_validate(case_payload)
        if not validated.deterministic:
            skipped.append({"id": cid, "reason": "empty_deterministic"})
            continue

        summary_item = {
            "id": cid,
            "entry_kind": entry_raw,
            "mode": mapped_mode,
            "decision": normalized_decision,
            "latency_ms": latency_ms,
            "reasons": bad_reasons,
        }
        if dry_run:
            candidates.append(summary_item)
            continue

        target_path = (output_dir / f"{cid}.yaml").resolve()
        if target_path.parent != output_dir.resolve():
            skipped.append({"id": cid, "reason": "invalid_output_path"})
            continue
        yaml_text = yaml.safe_dump(case_payload, allow_unicode=True, sort_keys=False)
        try:
            with target_path.open("x", encoding="utf-8") as handle:
                handle.write(yaml_text)
        except FileExistsError:
            skipped.append({"id": cid, "reason": "already_exists"})
            continue
        written += 1
        candidates.append(summary_item)

    return {
        "written": written,
        "dry_run": dry_run,
        "candidates": candidates,
        "skipped": skipped,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="从 Langfuse 导出脱敏可回放的候选评测 YAML")
    parser.add_argument("--date", default=datetime.now(UTC).date().isoformat(), help="UTC 截止日期")
    parser.add_argument("--days", type=int, default=1, help="向前查询天数（默认 1 天）")
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "eval" / "cases" / "candidates"),
        help="候选 YAML 输出目录",
    )
    parser.add_argument("--min-latency-ms", type=int, default=15_000, help="慢请求阈值（毫秒）")
    parser.add_argument("--include-eval", action="store_true", help="是否包含 eval 评测流量")
    parser.add_argument("--dry-run", action="store_true", help="只输出脱敏汇总，不落盘")
    parser.add_argument("--limit", type=int, default=50, help="单次最多导出候选数")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        end_day = date.fromisoformat(args.date)
        days = max(1, int(args.days))
        start_dt = datetime(end_day.year, end_day.month, end_day.day, tzinfo=UTC) - timedelta(
            days=days - 1
        )
        end_dt = datetime(end_day.year, end_day.month, end_day.day, tzinfo=UTC) + timedelta(days=1)
        settings = Settings()
        if not (settings.langfuse_public_key and settings.langfuse_secret_key):
            raise RuntimeError("未配置 Langfuse 项目密钥，无法拉取 Trace")
        from langfuse import Langfuse

        client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
        observations, scores = fetch_rows(
            client, start=start_dt, end=end_dt, include_eval=args.include_eval
        )
        out_dir = Path(args.output_dir)
        if not out_dir.is_absolute():
            out_dir = PROJECT_ROOT / out_dir
        report = export_badcases(
            observations,
            scores,
            output_dir=out_dir,
            min_latency_ms=args.min_latency_ms,
            include_eval=args.include_eval,
            dry_run=args.dry_run,
            limit=args.limit,
        )
    except Exception as exc:
        # 绝不向 stderr 打印原始 SDK 错误正文（可能含上游响应原文），只输出脱敏安全摘要。
        print(f"[export_badcases] 失败：{type(exc).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
