"""report_metrics —— 指标基线日报（提交成功率、管线 P95、成本与可选健康红线检查）。

职责：从 SQLite decisions 表聚合当日指标并落 JSON+Markdown 双产物；
      显式启用 --check-thresholds 时检查失败率、P95 延迟及（可选）Langfuse 非 eval 根降级率。
口径：提交成功率 = replied / 处理事件日志数；管线 P95 只取 replied 的 duration_ms（零样本留 None）。
      rejected_moderation 归入 skipped_total。真实审核通过成功率与触发至最终可见延迟
      需要 demo0 终审回传，日报先明确标记待联调。
边界：默认只读 SQLite；仅在显式设置 --max-degraded-rate 时读取当日非 eval 运行根（按根
      observation.id 去重，三标志未知影响裁决或来源不可用时 fail-closed 返回退出码 2）。
用法：uv run python scripts/report_metrics.py --date 2026-09-25 [--check-thresholds]
"""

import argparse
import asyncio
import json
import math
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from datetime import date as date_type
from pathlib import Path
from typing import Any

import aiosqlite

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
for _path in (PROJECT_ROOT, SRC_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from quanta_bot.crosscutting.ports import (  # noqa: E402
    NO_GENERATION_DECISIONS,
    is_zero_token_no_evidence,
)
from quanta_bot.infra.settings import Settings, resolve_data_path  # noqa: E402

_REPLIED = "replied"
_SKIPPED_PREFIX = "skipped_"
_REJECTED_MODERATION = "rejected_moderation"
_NO_GENERATION_DECISIONS = NO_GENERATION_DECISIONS
_COST_COMPLETENESS_UNKNOWN_DECISIONS = frozenset({"failed"})
_ROOT_OBSERVATION_NAME = "pipeline.run"
_DEGRADED_FLAGS = ("retrieval_degraded", "memory_degraded", "light_model_used")


def _is_zero_token_no_evidence(decision: str, row: Mapping[str, object]) -> bool:
    """委托共享条件判定：仅生成侧输入输出明确为 0 时免生成费。"""
    return is_zero_token_no_evidence(decision, row.get("tokens_in"), row.get("tokens_out"))


def compute_metrics(rows: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """按日报口径聚合决策行；cost_complete 仅指费用字段无缺失/待核，不证明 usage 完整。"""
    total = len(rows)
    decision_counts: dict[str, int] = {}
    replied_durations: list[int] = []
    total_cost_li = 0
    missing_cost_count = 0
    for row in rows:
        decision = str(row["decision"])
        decision_counts[decision] = decision_counts.get(decision, 0) + 1
        cost_li = row.get("cost_li")
        if cost_li is None:
            if decision not in _NO_GENERATION_DECISIONS and not _is_zero_token_no_evidence(
                decision, row
            ):
                missing_cost_count += 1
        else:
            total_cost_li += int(cost_li)
            if decision in _COST_COMPLETENESS_UNKNOWN_DECISIONS:
                # SQLite 不带 generation_usage_complete；failed 的已知费用只能待核。
                missing_cost_count += 1
        if decision == _REPLIED and row.get("duration_ms") is not None:
            replied_durations.append(int(row["duration_ms"]))

    replied = decision_counts.get(_REPLIED, 0)
    failed = decision_counts.get("failed", 0) + decision_counts.get("failed_breaker", 0)
    p95 = _percentile_95(replied_durations)
    average = round(sum(replied_durations) / len(replied_durations)) if replied_durations else None
    skipped_total = sum(
        count
        for decision, count in decision_counts.items()
        if decision.startswith(_SKIPPED_PREFIX) or decision == _REJECTED_MODERATION
    )
    return {
        "total": total,
        "replied": replied,
        "failed": failed,
        "failure_rate": round(failed / total, 4) if total else 0.0,
        "skipped_total": skipped_total,
        "decision_counts": decision_counts,
        "success_rate": round(replied / total, 4) if total else 0.0,
        "p95_duration_ms": p95,
        "avg_duration_ms": average,
        "duration_sample_count": len(replied_durations),
        "total_cost_li": total_cost_li,
        "missing_cost_count": missing_cost_count,
        "cost_complete": missing_cost_count == 0,
    }


def _percentile_95(values: Sequence[int]) -> int | None:
    """P95 序统计量：ceil(0.95n) 位置的样本值（非插值）。"""
    if not values:
        return None
    ordered = sorted(values)
    index = min(math.ceil(0.95 * len(ordered)), len(ordered)) - 1
    return ordered[index]


def _obs_field(obs: object, name: str, default: Any = None) -> Any:
    if isinstance(obs, Mapping):
        return obs.get(name, default)
    return getattr(obs, name, default)


def _obs_metadata(obs: object) -> Mapping[str, object]:
    raw = _obs_field(obs, "metadata")
    if isinstance(raw, Mapping):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, Mapping) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _is_eval_root(obs: object, meta: Mapping[str, object]) -> bool:
    env = _obs_field(obs, "environment")
    trace_ctx = _obs_field(obs, "trace_context")
    if env is None and trace_ctx is not None:
        env = _obs_field(trace_ctx, "environment")
    if env is not None and str(env).strip().lower() == "eval":
        return True
    if str(meta.get("source") or "").strip().lower() == "eval":
        return True
    tags = _obs_field(obs, "tags")
    if tags is None and trace_ctx is not None:
        tags = _obs_field(trace_ctx, "tags")
    if isinstance(tags, Sequence) and not isinstance(tags, (str, bytes)):
        if any(str(tag) == "source:eval" for tag in tags):
            return True
    return False


def _is_root_obs(obs: object) -> bool:
    if _obs_field(obs, "name") != _ROOT_OBSERVATION_NAME:
        return False
    root_marker = _obs_field(obs, "is_root_observation")
    parent_id = _obs_field(obs, "parent_observation_id")
    if root_marker is False:
        return False
    if parent_id is not None and root_marker is not True:
        return False
    return True


def compute_degraded_stats(observations: Sequence[object]) -> dict[str, object]:
    """按根 observation.id 去重计算降级率（三标志任一 True 判降级，三者均 False 判正常，其余计未知）。"""
    seen_ids: set[str] = set()
    degraded_count = 0
    normal_count = 0
    unknown_count = 0
    excluded_eval_count = 0
    duplicate_count = 0

    for idx, obs in enumerate(observations):
        if not _is_root_obs(obs):
            continue
        meta = _obs_metadata(obs)
        if _is_eval_root(obs, meta):
            excluded_eval_count += 1
            continue
        obs_id = _obs_field(obs, "id")
        dedup_key = str(obs_id) if obs_id is not None else f"__anon_{idx}"
        if dedup_key in seen_ids:
            duplicate_count += 1
            continue
        seen_ids.add(dedup_key)

        flag_values = [meta.get(flag) for flag in _DEGRADED_FLAGS]
        if any(value is True for value in flag_values):
            degraded_count += 1
        elif all(value is False for value in flag_values):
            normal_count += 1
        else:
            unknown_count += 1

    known_count = degraded_count + normal_count
    total_roots = known_count + unknown_count
    coverage = round(known_count / total_roots, 4) if total_roots > 0 else 0.0
    rate = round(degraded_count / known_count, 4) if known_count > 0 else None
    min_possible_rate = round(degraded_count / total_roots, 4) if total_roots > 0 else None
    max_possible_rate = (
        round((degraded_count + unknown_count) / total_roots, 4) if total_roots > 0 else None
    )
    return {
        "total_roots": total_roots,
        "known_count": known_count,
        "unknown_count": unknown_count,
        "degraded_count": degraded_count,
        "normal_count": normal_count,
        "coverage": coverage,
        "degraded_rate": rate,
        "min_possible_rate": min_possible_rate,
        "max_possible_rate": max_possible_rate,
        "excluded_eval_count": excluded_eval_count,
        "duplicate_roots_skipped": duplicate_count,
    }


def fetch_langfuse_day_roots(client: object, day: date_type) -> list[object]:
    """分页拉取当日 Langfuse 根观测（含 trace_context 用于排除 eval）。"""
    api = getattr(client, "api", None)
    obs_api = getattr(api, "observations", None)
    get_many = getattr(obs_api, "get_many", None)
    if get_many is None:
        raise RuntimeError("Langfuse observations.get_many 不可用")
    from_start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    to_start = from_start + timedelta(days=1)
    rows: list[object] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    while True:
        params: dict[str, Any] = {
            "fields": "basic,metadata,trace_context",
            "expand_metadata": "retrieval_degraded,memory_degraded,light_model_used,source",
            "name": _ROOT_OBSERVATION_NAME,
            "is_root_observation": True,
            "from_start_time": from_start,
            "to_start_time": to_start,
            "limit": 1000,
        }
        if cursor is not None:
            params["cursor"] = cursor
        resp = get_many(**params)
        data = _obs_field(resp, "data") or ()
        rows.extend(data)
        meta = _obs_field(resp, "meta")
        next_cursor = (
            _obs_field(meta, "cursor") or _obs_field(meta, "nextCursor")
            if meta is not None
            else None
        )
        if not next_cursor:
            break
        if str(next_cursor) in seen_cursors:
            raise RuntimeError("Langfuse observations 游标未推进")
        seen_cursors.add(str(next_cursor))
        cursor = str(next_cursor)
    return rows


def evaluate_thresholds(
    metrics: Mapping[str, object],
    *,
    max_failure_rate: float = 0.05,
    max_p95_ms: int = 15_000,
    max_degraded_rate: float | None = None,
    degraded_stats: Mapping[str, object] | None = None,
    degraded_source_error: str | None = None,
) -> dict[str, object]:
    """评估日报健康红线；返回 status（PASS / ALERT / UNKNOWN）与对应退出码（0 / 1 / 2）。"""
    alerts: list[str] = []
    unknowns: list[str] = []

    total = int(metrics["total"])
    failed = int(metrics.get("failed", 0))
    # 裁决使用未舍入的精确比值，避免 500/9999（5.0005%）舍入成 0.05 后误判 PASS。
    exact_failure_rate = (failed / total) if total > 0 else 0.0
    if total > 0 and exact_failure_rate > max_failure_rate:
        alerts.append(f"failure_rate={exact_failure_rate:.6f} > {max_failure_rate:.4f}")

    p95 = metrics.get("p95_duration_ms")
    if p95 is not None and int(p95) > max_p95_ms:
        alerts.append(f"p95_duration_ms={int(p95)} > {max_p95_ms}")

    degraded_status: str | None = None
    if max_degraded_rate is not None:
        if degraded_source_error:
            degraded_status = "UNKNOWN"
            unknowns.append(f"degraded_rate 不可判定（来源不可用：{degraded_source_error}）")
        elif degraded_stats is None or int(degraded_stats.get("total_roots", 0)) == 0:
            degraded_status = "UNKNOWN"
            unknowns.append("degraded_rate 不可判定（当日非 eval 根观测为空，分母为 0）")
        else:
            total_roots = int(degraded_stats["total_roots"])
            degraded_count = int(degraded_stats["degraded_count"])
            unknown_count = int(degraded_stats["unknown_count"])
            exact_min_rate = degraded_count / total_roots
            exact_max_rate = (degraded_count + unknown_count) / total_roots
            if exact_min_rate > max_degraded_rate:
                degraded_status = "ALERT"
                alerts.append(
                    f"degraded_rate>={exact_min_rate:.6f} > {max_degraded_rate:.4f} "
                    f"(known={degraded_stats['known_count']}, unknown={unknown_count})"
                )
            elif unknown_count > 0 and exact_max_rate > max_degraded_rate:
                degraded_status = "UNKNOWN"
                unknowns.append(
                    f"degraded_rate 区间 [{exact_min_rate:.6f}, {exact_max_rate:.6f}] 跨越阈值 "
                    f"{max_degraded_rate:.4f}（known={degraded_stats['known_count']}, "
                    f"unknown={unknown_count}, coverage={degraded_stats['coverage']}）"
                )
            else:
                degraded_status = "PASS"

    # 未知/缺证据（退出码 2）优先于明确超阈值（退出码 1）。
    if unknowns:
        status = "UNKNOWN"
        exit_code = 2
    elif alerts:
        status = "ALERT"
        exit_code = 1
    else:
        status = "PASS"
        exit_code = 0

    return {
        "status": status,
        "exit_code": exit_code,
        "alerts": alerts,
        "unknowns": unknowns,
        "thresholds": {
            "max_failure_rate": max_failure_rate,
            "max_p95_ms": max_p95_ms,
            "max_degraded_rate": max_degraded_rate,
        },
        "degraded_status": degraded_status,
        "degraded_stats": dict(degraded_stats) if degraded_stats is not None else None,
    }


async def fetch_rows(db_path: Path, day: date_type) -> list[dict[str, object]]:
    """读取当日决策行；M4 旧库没有 M5 两列时返回显式 None。"""
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute("PRAGMA table_info(decisions)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "decision" not in columns or "created_at" not in columns:
            return []
        duration_column = "duration_ms" if "duration_ms" in columns else "NULL"
        cost_column = "cost_li" if "cost_li" in columns else "NULL"
        has_tokens = "tokens_in" in columns and "tokens_out" in columns
        tokens_in_column = "tokens_in" if has_tokens else "NULL"
        tokens_out_column = "tokens_out" if has_tokens else "NULL"
        cursor = await db.execute(
            "SELECT decision, "
            f"{duration_column} AS duration_ms, {cost_column} AS cost_li, "
            f"{tokens_in_column} AS tokens_in, {tokens_out_column} AS tokens_out "
            "FROM decisions WHERE created_at LIKE ? ORDER BY id",
            (f"{day.isoformat()}%",),
        )
        rows = await cursor.fetchall()
    result: list[dict[str, object]] = []
    for row in rows:
        item: dict[str, object] = {"decision": row[0], "duration_ms": row[1], "cost_li": row[2]}
        if has_tokens:
            item["tokens_in"] = row[3]
            item["tokens_out"] = row[4]
        result.append(item)
    return result


def write_report(
    metrics: Mapping[str, object],
    output_dir: Path,
    day: date_type,
    *,
    threshold_verdict: Mapping[str, object] | None = None,
) -> tuple[Path, Path]:
    """落 JSON（机器读）与 Markdown（人读）双产物。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"metrics-{day.isoformat()}.json"
    markdown_path = output_dir / f"metrics-{day.isoformat()}.md"
    payload: dict[str, object] = {"date": day.isoformat(), **metrics}
    if threshold_verdict is not None:
        payload["threshold_check"] = dict(threshold_verdict)
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    total = int(metrics["total"])
    replied = int(metrics["replied"])
    p95 = metrics["p95_duration_ms"]
    average = metrics["avg_duration_ms"]
    total_cost_li = int(metrics["total_cost_li"])
    missing_cost_count = int(metrics["missing_cost_count"])
    cost_note = (
        "SQLite费用字段齐全；不证明生成usage完整"
        if bool(metrics["cost_complete"])
        else f"费用缺失或待核 {missing_cost_count} 条，合计值不可视为完整对账"
    )
    lines = [
        f"# 指标基线日报 {day.isoformat()}",
        "",
        f"- 处理事件日志数：{total}",
        f"- 提交成功率：{float(metrics['success_rate']):.1%}（replied {replied} / {total}）",
        f"- 管线耗时 P95：{p95 if p95 is not None else 'N/A'} ms",
        f"- 管线平均耗时：{average if average is not None else 'N/A'} ms",
        "- 真实审核通过成功率：待联调验证（demo0 终审回传未接入）",
        "- 触发至最终可见延迟：待联调验证（跨 MQ/终审链路未接入）",
        f"- 当日成本：{total_cost_li} 厘（{total_cost_li / 1000:.2f} 元；{cost_note}）",
        f"- 静默分桶：skipped {int(metrics['skipped_total'])} / failed {int(metrics['failed'])}",
        f"- 决策明细：{metrics['decision_counts']}",
    ]
    if threshold_verdict is not None:
        lines.append(f"- 健康红线状态：{threshold_verdict['status']}")
        if threshold_verdict.get("alerts"):
            lines.append(f"- 红线告警：{'; '.join(str(a) for a in threshold_verdict['alerts'])}")
        if threshold_verdict.get("unknowns"):
            lines.append(
                f"- 无法判定项：{'; '.join(str(u) for u in threshold_verdict['unknowns'])}"
            )
    lines.extend(
        [
            "",
            "> 举报率口径：被举报 AI 回复 / AI 总回复数——数据在 demo0 侧，人工导出（M5 不动 demo0）。",
        ]
    )
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, markdown_path


def _resolve_cli_path(path_value: str | Path) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="QuantaBot 指标基线日报（M5 口径 + 红线检查）")
    parser.add_argument("--db", default=None, help="SQLite 路径；缺省读取 Settings.audit_db_path")
    parser.add_argument(
        "--date",
        default=datetime.now(UTC).date().isoformat(),
        help="UTC 日期 YYYY-MM-DD",
    )
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "eval" / "reports"))
    parser.add_argument(
        "--check-thresholds",
        action="store_true",
        help="启用健康红线检查（超线返回 1，降级率等缺证据返回 2）",
    )
    parser.add_argument("--max-failure-rate", type=float, default=0.05)
    parser.add_argument("--max-p95-ms", type=int, default=15_000)
    parser.add_argument(
        "--max-degraded-rate",
        type=float,
        default=None,
        help="可选降级率上限（启用时读取 Langfuse 非 eval 运行根或本地 JSON）",
    )
    parser.add_argument(
        "--langfuse-observations-json",
        default=None,
        help="可选预拉取的 Langfuse 根观测 JSON 文件路径（供离线验证/单测使用）",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 入口：0=报告完成/红线通过；1=红线超标；2=数据库/配置/降级源不可判定。"""
    args = _parser().parse_args(argv)
    try:
        settings = Settings()
        db_path = (
            _resolve_cli_path(args.db) if args.db else resolve_data_path(settings.audit_db_path)
        )
        day = date_type.fromisoformat(args.date)
        rows = asyncio.run(fetch_rows(db_path, day))
        metrics = compute_metrics(rows)

        threshold_verdict: dict[str, object] | None = None
        if args.check_thresholds:
            degraded_stats: dict[str, object] | None = None
            degraded_error: str | None = None
            if args.max_degraded_rate is not None:
                try:
                    if args.langfuse_observations_json:
                        obs_path = _resolve_cli_path(args.langfuse_observations_json)
                        obs_rows = json.loads(obs_path.read_text(encoding="utf-8"))
                    else:
                        if not (settings.langfuse_public_key and settings.langfuse_secret_key):
                            raise RuntimeError("未配置 Langfuse 项目密钥")
                        from langfuse import Langfuse

                        lf_client = Langfuse(
                            public_key=settings.langfuse_public_key,
                            secret_key=settings.langfuse_secret_key,
                            host=settings.langfuse_host,
                        )
                        obs_rows = fetch_langfuse_day_roots(lf_client, day)
                    degraded_stats = compute_degraded_stats(obs_rows)
                except Exception as exc:
                    degraded_error = str(exc)

            threshold_verdict = evaluate_thresholds(
                metrics,
                max_failure_rate=args.max_failure_rate,
                max_p95_ms=args.max_p95_ms,
                max_degraded_rate=args.max_degraded_rate,
                degraded_stats=degraded_stats,
                degraded_source_error=degraded_error,
            )

        json_path, markdown_path = write_report(
            metrics,
            _resolve_cli_path(args.output_dir),
            day,
            threshold_verdict=threshold_verdict,
        )
    except Exception as exc:
        print(f"[report_metrics] 基础设施失败：{exc}", file=sys.stderr)
        return 2
    print(
        f"[report_metrics] {day.isoformat()}: submission_rate={metrics['success_rate']:.1%} "
        f"p95={metrics['p95_duration_ms']}ms cost={metrics['total_cost_li']}厘"
    )
    print(f"[report_metrics] 产物：{json_path} / {markdown_path}")
    if threshold_verdict is not None:
        print(f"[report_metrics] 红线检查：{threshold_verdict['status']}")
        return int(threshold_verdict["exit_code"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
