"""reconcile_cost v2 扩展测试：eval 隔离、新帖静默态、三方对账、缺证据优先级与全链路总 Token。"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from scripts.reconcile_cost import (
    compare_three_way_costs,
    fetch_langfuse_cost_stats,
    read_sqlite_cost_stats,
)


def _page(items: list[dict], cursor: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(data=items, meta=SimpleNamespace(cursor=cursor))


class _StubLangfuse:
    def __init__(self, pages: list[SimpleNamespace]) -> None:
        self.calls: list[dict] = []
        self._pages = list(pages)
        self.api = SimpleNamespace(observations=SimpleNamespace(get_many=self._get_many))

    def _get_many(self, **kwargs):
        self.calls.append(kwargs)
        return self._pages.pop(0) if self._pages else _page([])


def test_reconcile_excludes_eval_traffic_and_counts_post_silent_and_total_tokens() -> None:
    """排除 environment=eval 与 source:eval；新帖静默态与零 Token skipped_no_evidence 免生成费；汇总全链路 Token。"""
    client = _StubLangfuse(
        [
            _page(
                [
                    {
                        "id": "obs-eval-env",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "environment": "eval",
                        "metadata": {"decision": "replied", "cost_li": 999},
                    },
                    {
                        "id": "obs-eval-tag",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "trace_context": {"tags": ["source:eval", "entry:comment"]},
                        "metadata": {"decision": "replied", "cost_li": 888},
                    },
                    {
                        "id": "obs-post-silent",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "metadata": {
                            "decision": "skipped_image_heavy",
                            "cost_li": None,
                            "total_prompt_tokens": 0,
                            "total_completion_tokens": 0,
                            "all_llm_usage_complete": True,
                        },
                    },
                    {
                        "id": "obs-no-ev-zero",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "metadata": {
                            "decision": "skipped_no_evidence",
                            "prompt_tokens": 0,
                            "completion_tokens": 0,
                            "cost_li": None,
                            "total_prompt_tokens": 40,
                            "total_completion_tokens": 10,
                            "all_llm_usage_complete": True,
                        },
                    },
                    {
                        "id": "obs-replied",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "metadata": {
                            "decision": "replied",
                            "cost_li": 12,
                            "total_prompt_tokens": 600,
                            "total_completion_tokens": 150,
                            "all_llm_usage_complete": True,
                        },
                    },
                ]
            )
        ]
    )

    stats = fetch_langfuse_cost_stats(client, date(2026, 12, 2))
    assert "trace_context" in client.calls[0]["fields"]
    assert stats["excluded_eval_count"] == 2
    assert stats["sample_count"] == 3
    assert stats["total_cost_li"] == 12
    assert stats["no_generation_sample_count"] == 2
    assert stats["generation_sample_count"] == 1
    assert stats["missing_cost_count"] == 0
    assert stats["unknown_state_count"] == 0
    assert stats["total_prompt_tokens"] == 640
    assert stats["total_completion_tokens"] == 160
    assert stats["missing_total_token_count"] == 0


def test_skipped_no_evidence_with_generation_evidence_is_not_treated_as_zero() -> None:
    """skipped_no_evidence 若存在进入生成反证（stage_ms.generation）或缺失 token，绝不按零放行。"""
    client = _StubLangfuse(
        [
            _page(
                [
                    {
                        "id": "obs-missing-tok",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "metadata": {"decision": "skipped_no_evidence", "cost_li": None},
                    },
                    {
                        "id": "obs-entered-gen",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "metadata": {
                            "decision": "skipped_no_evidence",
                            "stage_ms": {"generation": 120},
                            "prompt_tokens": 0,
                            "completion_tokens": 0,
                            "cost_li": None,
                        },
                    },
                ]
            )
        ]
    )
    stats = fetch_langfuse_cost_stats(client, date(2026, 12, 2))
    assert stats["unknown_state_count"] == 1
    assert stats["generation_sample_count"] == 1
    assert stats["missing_cost_count"] == 2


def test_skipped_no_evidence_with_non_gen_stage_ms_still_requires_explicit_zero_tokens() -> None:
    """即使 stage_ms 仅含 decision，skipped_no_evidence 缺 token 或非零 token 仍必须判 unknown。"""
    client = _StubLangfuse(
        [
            _page(
                [
                    {
                        "id": "obs-stage-missing-tok",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "metadata": {
                            "decision": "skipped_no_evidence",
                            "stage_ms": {"decision": 45},
                            "cost_li": None,
                        },
                    },
                    {
                        "id": "obs-stage-nonzero-tok",
                        "name": "pipeline.run",
                        "is_root_observation": True,
                        "metadata": {
                            "decision": "skipped_no_evidence",
                            "stage_ms": {"decision": 45},
                            "prompt_tokens": 23,
                            "completion_tokens": 0,
                            "cost_li": None,
                        },
                    },
                ]
            )
        ]
    )
    stats = fetch_langfuse_cost_stats(client, date(2026, 12, 2))
    assert stats["unknown_state_count"] == 2
    assert stats["no_generation_sample_count"] == 0
    assert stats["missing_cost_count"] == 2


def test_compare_three_way_costs_checks_all_pairs() -> None:
    """三方对账：任意一对超容忍即不通过。"""
    ok = compare_three_way_costs(100, 102, 99, tolerance_pct=5.0)
    assert ok["within_tolerance"] is True
    assert ok["sqlite_cost_li"] == 99

    bad = compare_three_way_costs(100, 101, 80, tolerance_pct=5.0)
    assert bad["within_tolerance"] is False
    assert bad["pairwise"]["redis_vs_langfuse"]["within_tolerance"] is True
    assert bad["pairwise"]["redis_vs_sqlite"]["within_tolerance"] is False
    assert bad["pairwise"]["langfuse_vs_sqlite"]["within_tolerance"] is False


async def test_read_sqlite_cost_stats_fails_closed_on_missing_cost(tmp_path: Path) -> None:
    """SQLite 存在缺失费用行时抛出异常（对应 CLI 退出码 2 优于超差 1），不能 SUM 忽略 NULL。"""
    db_path = tmp_path / "decisions.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE decisions ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, decision TEXT, created_at TEXT, "
            "duration_ms INTEGER, cost_li INTEGER, tokens_in INTEGER, tokens_out INTEGER)"
        )
        conn.execute(
            "INSERT INTO decisions (decision, created_at, duration_ms, cost_li, tokens_in, tokens_out) "
            "VALUES ('replied', '2026-12-02T01:00:00+00:00', 500, NULL, 100, 20)"
        )
        conn.commit()
    try:
        await read_sqlite_cost_stats(db_path, date(2026, 12, 2))
    except RuntimeError as exc:
        assert "不完整" in str(exc)
    else:
        raise AssertionError("应拒绝缺失费用的 SQLite 汇总")
