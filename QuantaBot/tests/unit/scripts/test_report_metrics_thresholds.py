"""report_metrics 红线检查测试：失败率/P95/按根 observation.id 去重降级率与 fail-closed。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from scripts import report_metrics


def _seed_db(db_path: Path, rows: list[tuple[str, str, int | None, int | None]]) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE decisions ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, decision TEXT, created_at TEXT, "
            "duration_ms INTEGER, cost_li INTEGER, tokens_in INTEGER, tokens_out INTEGER)"
        )
        for decision, created_at, duration_ms, cost_li in rows:
            conn.execute(
                "INSERT INTO decisions (decision, created_at, duration_ms, cost_li, tokens_in, tokens_out) "
                "VALUES (?, ?, ?, ?, 0, 0)",
                (decision, created_at, duration_ms, cost_li),
            )
        conn.commit()


def test_compute_degraded_stats_dedups_by_observation_id_and_excludes_eval() -> None:
    """按根 observation.id 去重（不按 trace_id 合并重投），排除 eval，准确统计已知/未知/覆盖率。"""
    observations = [
        # 分页重复的同一根 observation.id -> 应只计 1 次
        {
            "id": "obs-1",
            "trace_id": "t-same",
            "name": "pipeline.run",
            "is_root_observation": True,
            "metadata": {
                "retrieval_degraded": True,
                "memory_degraded": False,
                "light_model_used": False,
            },
        },
        {
            "id": "obs-1",
            "trace_id": "t-same",
            "name": "pipeline.run",
            "is_root_observation": True,
            "metadata": {
                "retrieval_degraded": True,
                "memory_degraded": False,
                "light_model_used": False,
            },
        },
        # 同 trace_id 的重投（不同 observation.id）-> 应独立计数
        {
            "id": "obs-2",
            "trace_id": "t-same",
            "name": "pipeline.run",
            "is_root_observation": True,
            "metadata": {
                "retrieval_degraded": False,
                "memory_degraded": False,
                "light_model_used": False,
            },
        },
        # 历史根缺字段 -> unknown
        {
            "id": "obs-3",
            "trace_id": "t-legacy",
            "name": "pipeline.run",
            "is_root_observation": True,
            "metadata": {"retrieval_degraded": False},
        },
        # eval 流量 -> 排除
        {
            "id": "obs-eval",
            "trace_id": "t-eval",
            "name": "pipeline.run",
            "is_root_observation": True,
            "environment": "eval",
            "metadata": {
                "retrieval_degraded": True,
                "memory_degraded": False,
                "light_model_used": False,
            },
        },
    ]
    stats = report_metrics.compute_degraded_stats(observations)
    assert stats["total_roots"] == 3
    assert stats["known_count"] == 2
    assert stats["unknown_count"] == 1
    assert stats["degraded_count"] == 1
    assert stats["normal_count"] == 1
    assert stats["excluded_eval_count"] == 1
    assert stats["duplicate_roots_skipped"] == 1


def test_threshold_check_cli_alert_and_fail_closed_unknown(tmp_path: Path) -> None:
    """超 P95 返回退出码 1；降级率存在未知样本跨越阈值或零分母时 fail-closed 返回退出码 2。"""
    db_path = tmp_path / "decisions.db"
    out_dir = tmp_path / "reports"
    _seed_db(
        db_path,
        [
            ("replied", "2026-12-02T01:00:00+00:00", 16_000, 10),
            ("replied", "2026-12-02T01:05:00+00:00", 4_000, 10),
        ],
    )
    # 1. 超 P95 (16000 > 15000) -> exit 1
    code_alert = report_metrics.main(
        [
            "--db",
            str(db_path),
            "--date",
            "2026-12-02",
            "--output-dir",
            str(out_dir),
            "--check-thresholds",
            "--max-p95-ms",
            "15000",
        ]
    )
    assert code_alert == 1

    # 2. 降级率区间 [0.0, 0.5] 跨越阈值 0.1 -> UNKNOWN -> exit 2（优先于 ALERT）
    obs_file = tmp_path / "obs.json"
    obs_file.write_text(
        json.dumps(
            [
                {
                    "id": "obs-ok",
                    "name": "pipeline.run",
                    "is_root_observation": True,
                    "metadata": {
                        "retrieval_degraded": False,
                        "memory_degraded": False,
                        "light_model_used": False,
                    },
                },
                {
                    "id": "obs-unknown",
                    "name": "pipeline.run",
                    "is_root_observation": True,
                    "metadata": {},
                },
            ]
        ),
        encoding="utf-8",
    )
    code_unknown = report_metrics.main(
        [
            "--db",
            str(db_path),
            "--date",
            "2026-12-02",
            "--output-dir",
            str(out_dir),
            "--check-thresholds",
            "--max-p95-ms",
            "20000",
            "--max-degraded-rate",
            "0.1",
            "--langfuse-observations-json",
            str(obs_file),
        ]
    )
    assert code_unknown == 2

    # 3. 全正常且 P95 达标 -> exit 0
    obs_file.write_text(
        json.dumps(
            [
                {
                    "id": "obs-ok-1",
                    "name": "pipeline.run",
                    "is_root_observation": True,
                    "metadata": {
                        "retrieval_degraded": False,
                        "memory_degraded": False,
                        "light_model_used": False,
                    },
                }
            ]
        ),
        encoding="utf-8",
    )
    code_pass = report_metrics.main(
        [
            "--db",
            str(db_path),
            "--date",
            "2026-12-02",
            "--output-dir",
            str(out_dir),
            "--check-thresholds",
            "--max-p95-ms",
            "20000",
            "--max-degraded-rate",
            "0.1",
            "--langfuse-observations-json",
            str(obs_file),
        ]
    )
    assert code_pass == 0


def test_threshold_check_uses_unrounded_ratios_for_500_of_9999() -> None:
    """500/9999 = 5.0005% 超过 5% 红线，绝不可因先舍入为 0.05 而误判 PASS。"""
    metrics = {
        "total": 9999,
        "failed": 500,
        "failure_rate": round(500 / 9999, 4),
        "p95_duration_ms": 1000,
    }
    verdict = report_metrics.evaluate_thresholds(metrics, max_failure_rate=0.05)
    assert verdict["status"] == "ALERT"
    assert verdict["exit_code"] == 1
