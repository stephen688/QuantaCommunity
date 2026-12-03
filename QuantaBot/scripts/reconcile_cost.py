"""reconcile_cost —— 成本每日对账（Redis vs Langfuse v4，可选接入 SQLite 构成三方核对）。

职责：读取 Redis 日累计，与 Langfuse v4 observations API 中非 eval 的 pipeline.run 根观测的
      metadata.cost_li 求和对比；启用 --include-sqlite / --sqlite-db 时同时纳入 SQLite 决策明细
      构成三方核对，并在输出报告中汇总全链路总 Token（含意图/政策导航/摘要）与跨 UTC 零点说明。
边界：
- 未进入生成的合法静默根观测允许 cost_li=None 并按零生成计；skipped_no_evidence 仅在生成侧
  输入输出均明确为 0 且无进入生成反证时按零处理；缺证据/基建失败返回退出码 2（优先于超差 1）。
- 自动排除 environment="eval" 或带 source:eval 标签的评测流量，历史行缺两项字段按运行态兼容。
- cost_li 是 QuantaBot 当前生成路径的人民币厘估算费用，不代表供应商全量账单。
用法：uv run python scripts/reconcile_cost.py --date 2026-09-25 [--tolerance-pct 5] [--include-sqlite]
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from datetime import date as date_type
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
for _path in (PROJECT_ROOT, SRC_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from scripts.report_metrics import compute_metrics, fetch_rows  # noqa: E402

from quanta_bot.crosscutting import budget  # noqa: E402
from quanta_bot.crosscutting.ports import (  # noqa: E402
    NO_GENERATION_DECISIONS,
    is_zero_token_no_evidence,
)
from quanta_bot.infra.kv import RedisKV  # noqa: E402
from quanta_bot.infra.settings import Settings, resolve_data_path  # noqa: E402

_ROOT_OBSERVATION_NAME = "pipeline.run"
_PAGE_SIZE = 1000
_NO_GENERATION_DECISIONS = NO_GENERATION_DECISIONS
_UTC_MIDNIGHT_NOTE = (
    "跨 UTC 零点边界说明：Redis 按管线入口 cost_day 记账，SQLite 按落库 created_at 记账，"
    "Langfuse 按根观测 start_time 查询；零点附近在途请求可能落在相邻两个自然日。"
)


def compare_costs(
    redis_cost_li: int, langfuse_cost_li: int, tolerance_pct: float
) -> dict[str, object]:
    """比较两侧厘值；CLI 另行校验样本与键存在性。"""
    diff_li = abs(redis_cost_li - langfuse_cost_li)
    denominator = max(redis_cost_li, langfuse_cost_li, 1)
    diff_pct = round(diff_li / denominator * 100, 2)
    return {
        "redis_cost_li": redis_cost_li,
        "langfuse_cost_li": langfuse_cost_li,
        "diff_li": diff_li,
        "diff_pct": diff_pct,
        "tolerance_pct": tolerance_pct,
        "within_tolerance": diff_pct <= tolerance_pct,
    }


def compare_three_way_costs(
    redis_cost_li: int,
    langfuse_cost_li: int,
    sqlite_cost_li: int,
    tolerance_pct: float,
) -> dict[str, object]:
    """三方费用两两核对：Redis vs Langfuse、Redis vs SQLite、Langfuse vs SQLite 均须在容忍内。"""
    redis_vs_langfuse = compare_costs(redis_cost_li, langfuse_cost_li, tolerance_pct)
    redis_vs_sqlite = compare_costs(redis_cost_li, sqlite_cost_li, tolerance_pct)
    langfuse_vs_sqlite = compare_costs(langfuse_cost_li, sqlite_cost_li, tolerance_pct)
    all_within = bool(
        redis_vs_langfuse["within_tolerance"]
        and redis_vs_sqlite["within_tolerance"]
        and langfuse_vs_sqlite["within_tolerance"]
    )
    return {
        **redis_vs_langfuse,
        "sqlite_cost_li": sqlite_cost_li,
        "within_tolerance": all_within,
        "pairwise": {
            "redis_vs_langfuse": {
                "diff_li": redis_vs_langfuse["diff_li"],
                "diff_pct": redis_vs_langfuse["diff_pct"],
                "within_tolerance": redis_vs_langfuse["within_tolerance"],
            },
            "redis_vs_sqlite": {
                "diff_li": redis_vs_sqlite["diff_li"],
                "diff_pct": redis_vs_sqlite["diff_pct"],
                "within_tolerance": redis_vs_sqlite["within_tolerance"],
            },
            "langfuse_vs_sqlite": {
                "diff_li": langfuse_vs_sqlite["diff_li"],
                "diff_pct": langfuse_vs_sqlite["diff_pct"],
                "within_tolerance": langfuse_vs_sqlite["within_tolerance"],
            },
        },
    }


def _response_data(response: object) -> Sequence[object]:
    if isinstance(response, Mapping):
        data = response.get("data", ())
    elif isinstance(response, Sequence) and not isinstance(response, (str, bytes, bytearray)):
        data = response
    else:
        data = getattr(response, "data", ())
    return data or ()


def _response_cursor(response: object) -> str | None:
    if isinstance(response, Mapping):
        metadata = response.get("meta")
    else:
        metadata = getattr(response, "meta", None)
    if isinstance(metadata, Mapping):
        cursor = metadata.get("cursor") or metadata.get("nextCursor")
    else:
        cursor = getattr(metadata, "cursor", None)
    return str(cursor) if cursor else None


def _observation_value(observation: object, field_name: str) -> object:
    if isinstance(observation, Mapping):
        return observation.get(field_name)
    return getattr(observation, field_name, None)


def _metadata(observation: object) -> Mapping[str, object]:
    raw_metadata = _observation_value(observation, "metadata")
    if isinstance(raw_metadata, Mapping):
        return raw_metadata
    if isinstance(raw_metadata, str):
        try:
            parsed = json.loads(raw_metadata)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, Mapping) else {}
    return {}


def _is_eval_observation(observation: object, metadata: Mapping[str, object]) -> bool:
    """按 environment=='eval' 或 source:eval 排除评测流量；历史行缺两项字段按运行态兼容。"""
    env = _observation_value(observation, "environment")
    trace_ctx = _observation_value(observation, "trace_context")
    if env is None and trace_ctx is not None:
        env = _observation_value(trace_ctx, "environment")
    if env is not None and str(env).strip().lower() == "eval":
        return True
    if str(metadata.get("source") or "").strip().lower() == "eval":
        return True
    tags = _observation_value(observation, "tags")
    if tags is None and trace_ctx is not None:
        tags = _observation_value(trace_ctx, "tags")
    if isinstance(tags, Sequence) and not isinstance(tags, (str, bytes)):
        if any(str(tag) == "source:eval" for tag in tags):
            return True
    return False


def _generation_state(metadata: Mapping[str, object]) -> str:
    """根据根 trace 现有字段判断 generated/no_generation/unknown；生成反证始终优先。"""
    if metadata.get("generated_content") is not None:
        return "generated"
    decision = str(metadata.get("decision") or "")
    if decision == "replied":
        return "generated"
    stage_ms = metadata.get("stage_ms")
    parsed_stage_ms: Mapping[str, object] | None = None
    if isinstance(stage_ms, Mapping):
        parsed_stage_ms = stage_ms
    elif isinstance(stage_ms, str):
        try:
            loaded = json.loads(stage_ms)
        except json.JSONDecodeError:
            loaded = None
        if isinstance(loaded, Mapping):
            parsed_stage_ms = loaded
    if parsed_stage_ms is not None and "generation" in parsed_stage_ms:
        return "generated"
    # skipped_no_evidence 须严格验证生成侧输入输出均明确为 0，不能因 stage_ms 缺 generation 绕过。
    if decision == "skipped_no_evidence":
        return (
            "no_generation"
            if is_zero_token_no_evidence(
                decision, metadata.get("prompt_tokens"), metadata.get("completion_tokens")
            )
            else "unknown"
        )
    if parsed_stage_ms is not None:
        return "no_generation"
    if decision in _NO_GENERATION_DECISIONS:
        return "no_generation"
    return "unknown"


def _is_root_pipeline_observation(observation: object) -> bool:
    if _observation_value(observation, "name") != _ROOT_OBSERVATION_NAME:
        return False
    root_marker = _observation_value(observation, "is_root_observation")
    parent_id = _observation_value(observation, "parent_observation_id")
    if root_marker is False:
        return False
    # SDK v4 can mark an app root with a physical parent; is_root_observation wins there.
    if parent_id is not None and root_marker is not True:
        return False
    return True


def fetch_langfuse_cost_stats(client: object, day: date_type) -> dict[str, int]:
    """读取当日非 eval 根观测，统计生成费、样本完整性及全链路总 Token。"""
    api = getattr(client, "api", None)
    observations_api = getattr(api, "observations", None)
    get_many = getattr(observations_api, "get_many", None)
    if get_many is None:
        raise RuntimeError("Langfuse v4 observations.get_many 不可用")

    from_start_time = datetime(day.year, day.month, day.day, tzinfo=UTC)
    to_start_time = from_start_time + timedelta(days=1)
    total = 0
    sample_count = 0
    excluded_eval_count = 0
    generation_sample_count = 0
    no_generation_sample_count = 0
    unknown_state_count = 0
    missing_cost_count = 0
    invalid_cost_count = 0
    unexpected_cost_count = 0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    missing_total_token_count = 0
    cursor: str | None = None
    seen_cursors: set[str] = set()
    while True:
        parameters: dict[str, Any] = {
            "fields": "basic,metadata,trace_context",
            "expand_metadata": (
                "cost_li,generation_usage_complete,total_prompt_tokens,"
                "total_completion_tokens,all_llm_usage_complete,source,"
                "prompt_tokens,completion_tokens"
            ),
            "limit": _PAGE_SIZE,
            "name": _ROOT_OBSERVATION_NAME,
            "is_root_observation": True,
            "from_start_time": from_start_time,
            "to_start_time": to_start_time,
        }
        if cursor is not None:
            parameters["cursor"] = cursor
        response = get_many(**parameters)
        for observation in _response_data(response):
            if not _is_root_pipeline_observation(observation):
                continue
            metadata = _metadata(observation)
            if _is_eval_observation(observation, metadata):
                excluded_eval_count += 1
                continue
            sample_count += 1
            generation_state = _generation_state(metadata)
            if generation_state == "generated":
                generation_sample_count += 1
            elif generation_state == "no_generation":
                no_generation_sample_count += 1
            else:
                unknown_state_count += 1

            # 汇总全链路总 Token（含意图/政策导航/摘要），历史根缺少该字段时显式计入缺失样本数。
            raw_tot_in = metadata.get("total_prompt_tokens")
            raw_tot_out = metadata.get("total_completion_tokens")
            if raw_tot_in is not None and raw_tot_out is not None:
                try:
                    total_prompt_tokens += int(raw_tot_in)
                    total_completion_tokens += int(raw_tot_out)
                except (TypeError, ValueError):
                    missing_total_token_count += 1
                if metadata.get("all_llm_usage_complete") is False:
                    missing_total_token_count += 1
            else:
                missing_total_token_count += 1

            usage_incomplete = metadata.get("generation_usage_complete") is False
            raw_cost = metadata.get("cost_li")
            if raw_cost is None:
                if generation_state != "no_generation" or usage_incomplete:
                    missing_cost_count += 1
                continue
            try:
                cost_li = int(raw_cost)
            except (TypeError, ValueError):
                invalid_cost_count += 1
                continue
            if generation_state == "no_generation" and cost_li != 0:
                unexpected_cost_count += 1
                continue
            if usage_incomplete:
                missing_cost_count += 1
            total += cost_li
        next_cursor = _response_cursor(response)
        if next_cursor is None:
            break
        if next_cursor in seen_cursors:
            raise RuntimeError("Langfuse observations pagination cursor did not advance")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    return {
        "total_cost_li": total,
        "sample_count": sample_count,
        "excluded_eval_count": excluded_eval_count,
        "generation_sample_count": generation_sample_count,
        "no_generation_sample_count": no_generation_sample_count,
        "unknown_state_count": unknown_state_count,
        "missing_cost_count": missing_cost_count,
        "invalid_cost_count": invalid_cost_count,
        "unexpected_cost_count": unexpected_cost_count,
        "total_prompt_tokens": total_prompt_tokens,
        "total_completion_tokens": total_completion_tokens,
        "missing_total_token_count": missing_total_token_count,
    }


def _fetch_langfuse_cost_details(client: object, day: date_type) -> dict[str, int]:
    """兼容旧内部名称，返回带样本状态的 v4 对账统计。"""
    return fetch_langfuse_cost_stats(client, day)


def fetch_langfuse_cost_li(client: object, day: date_type) -> int:
    """遍历当日 Langfuse v4 根 observation 的 metadata.cost_li。"""
    return fetch_langfuse_cost_stats(client, day)["total_cost_li"]


async def _read_redis_cost(settings: Settings, day: date_type) -> int:
    """读取现存 Redis 日键；键不存在视为基础设施失败而非零成本。"""
    kv = RedisKV(settings.redis_url, settings.redis_timeout_seconds)
    try:
        raw_value = await kv.get(budget.cost_key(day))
        if raw_value is None:
            raise RuntimeError(f"Redis 成本键不存在或已过期：{budget.cost_key(day)}")
        try:
            value = int(raw_value)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"Redis 成本键不是整数：{raw_value!r}") from exc
        if value < 0:
            raise RuntimeError(f"Redis 成本键为负数：{value}")
        return value
    finally:
        await kv.aclose()


async def read_sqlite_cost_stats(db_path: Path, day: date_type) -> dict[str, object]:
    """读取 SQLite 当日决策费用汇总；缺失/待核行不可用 SUM 静默吞掉。"""
    if not db_path.exists():
        raise RuntimeError(f"SQLite 审计库不存在：{db_path}")
    rows = await fetch_rows(db_path, day)
    if not rows:
        raise RuntimeError(f"SQLite 当日无决策明细，不能以零值通过三方对账：{day.isoformat()}")
    metrics = compute_metrics(rows)
    if not bool(metrics["cost_complete"]):
        raise RuntimeError(
            f"SQLite 当日费用证据不完整（missing_cost_count={metrics['missing_cost_count']}）"
        )
    return {
        "sqlite_cost_li": int(metrics["total_cost_li"]),
        "sqlite_total_rows": int(metrics["total"]),
        "sqlite_missing_cost_count": int(metrics["missing_cost_count"]),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="QuantaBot 成本每日对账（Redis vs Langfuse v4，可选三方 SQLite）"
    )
    parser.add_argument("--date", default=datetime.now(UTC).date().isoformat())
    parser.add_argument("--tolerance-pct", type=float, default=5.0)
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "eval" / "reports"))
    parser.add_argument(
        "--include-sqlite",
        action="store_true",
        help="同时纳入 SQLite decisions 表构成三方生成费对账",
    )
    parser.add_argument(
        "--sqlite-db",
        default=None,
        help="显式指定 SQLite 路径并自动启用三方对账（默认取 Settings.audit_db_path）",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 入口：0=对账通过，1=差异超容忍，2=依赖/样本不完整（优先于 1）。"""
    args = _parser().parse_args(argv)
    try:
        day = date_type.fromisoformat(args.date)
        settings = Settings()
        redis_cost = asyncio.run(_read_redis_cost(settings, day))
        from langfuse import Langfuse

        client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
        stats = fetch_langfuse_cost_stats(client, day)
        if stats["sample_count"] == 0:
            raise RuntimeError("Langfuse 当日没有非 eval 的 pipeline.run 根观测，不能以双零通过")
        invalid_sample_count = sum(
            stats[key]
            for key in (
                "unknown_state_count",
                "missing_cost_count",
                "invalid_cost_count",
                "unexpected_cost_count",
            )
        )
        if invalid_sample_count:
            raise RuntimeError(
                "Langfuse 根观测样本无法证明生成成本完整："
                f"unknown={stats['unknown_state_count']}, "
                f"missing={stats['missing_cost_count']}, "
                f"invalid={stats['invalid_cost_count']}, "
                f"unexpected={stats['unexpected_cost_count']}"
            )

        sqlite_extra: dict[str, object] = {}
        use_sqlite = bool(args.include_sqlite or args.sqlite_db)
        if use_sqlite:
            db_path = (
                Path(args.sqlite_db)
                if args.sqlite_db
                else resolve_data_path(settings.audit_db_path)
            )
            if not db_path.is_absolute():
                db_path = PROJECT_ROOT / db_path
            sqlite_extra = asyncio.run(read_sqlite_cost_stats(db_path, day))
            verdict = compare_three_way_costs(
                redis_cost,
                stats["total_cost_li"],
                int(sqlite_extra["sqlite_cost_li"]),
                args.tolerance_pct,
            )
        else:
            verdict = compare_costs(redis_cost, stats["total_cost_li"], args.tolerance_pct)

        report_path = Path(args.output_dir)
        if not report_path.is_absolute():
            report_path = PROJECT_ROOT / report_path
        report_path = report_path / f"reconcile-{day.isoformat()}.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(
                {
                    "date": day.isoformat(),
                    **verdict,
                    **sqlite_extra,
                    "langfuse_root_observations": stats["sample_count"],
                    **stats,
                    "cost_basis": "QuantaBot generation-path estimate (RMB li); not supplier full bill",
                    "full_pipeline_token_note": (
                        "total_prompt_tokens/total_completion_tokens 含决策/政策导航/摘要等全链路调用；"
                        "三方对账仍严格按最终生成路径 cost_li 核对。"
                    ),
                    "utc_midnight_boundary_note": _UTC_MIDNIGHT_NOTE,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except Exception as exc:
        print(f"[reconcile_cost] 基础设施/样本失败（不假装通过）：{exc}", file=sys.stderr)
        return 2
    status = "PASS" if verdict["within_tolerance"] else "ALERT"
    print(
        f"[reconcile_cost] {status} redis={verdict['redis_cost_li']}厘 "
        f"langfuse={verdict['langfuse_cost_li']}厘 diff={verdict['diff_pct']}% "
        f"（容忍 {args.tolerance_pct}%）→ {report_path}"
    )
    return 0 if verdict["within_tolerance"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
