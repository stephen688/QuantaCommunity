"""用本地端口检查预算并发边界和组件评测入口。"""

import asyncio
import json
from argparse import Namespace
from pathlib import Path

import pytest
from scripts import run_component_eval
from scripts.eval_budget import BudgetedLLMClient, BudgetExceededError, SharedBudgetLedger

from quanta_bot.infra.deepseek import FakeLLM


async def test_ledger_settles_real_usage_and_keeps_unknown_reservation(tmp_path: Path) -> None:
    path = tmp_path / "budget.db"
    first = SharedBudgetLedger(path, max_cny=0.60)
    second = SharedBudgetLedger(path, max_cny=0.60)
    assert await first.reserve("complete", "qwen3.8-flash", 100_000, 100_000)
    assert not await second.reserve("blocked", "qwen3.8-flash", 100_000, 100_000)
    await first.settle("complete", 10_000, 10_000, True)
    assert await second.reserve("unknown", "qwen3.8-flash", 100_000, 100_000)
    await second.settle("unknown", 0, 0, False)
    assert await first.summary() == pytest.approx(
        {
            "total_requests": 2,
            "settled_cny": 0.035,
            "reserved_cny": 0.350,
            "overrun_cny": 0.0,
            "remaining_cny": 0.215,
            "cap_cny": 0.60,
        }
    )


async def test_ledger_concurrent_reservations_cannot_both_cross_cap(tmp_path: Path) -> None:
    path = tmp_path / "budget.db"
    ledgers = [SharedBudgetLedger(path), SharedBudgetLedger(path)]
    attempts = await asyncio.gather(
        *(
            ledger.reserve(f"request-{i}", "qwen3.8-flash", 100_000, 100_000)
            for i, ledger in enumerate(ledgers)
        )
    )
    assert sorted(attempts) == [False, True]
    assert (await ledgers[0].summary())["total_requests"] == 1


async def test_budget_client_stops_before_sending(tmp_path: Path) -> None:
    ledger = SharedBudgetLedger(tmp_path / "budget.db", max_cny=0)
    fake = FakeLLM(responses=["{}"])
    llm = BudgetedLLMClient(fake, ledger, "qwen3.8-flash")
    with pytest.raises(BudgetExceededError):
        await llm.complete("system", "user", max_tokens=10)
    assert fake.calls == []
    assert (await ledger.summary())["total_requests"] == 0


async def test_fake_component_cli_writes_all_four_layer_reports(tmp_path: Path) -> None:
    budget_db = tmp_path / "should-not-exist.db"
    args = Namespace(
        layer="all", fake=True, output_dir=tmp_path, budget_db=budget_db, budget_cny=0.60
    )
    assert await run_component_eval.run_eval(args) == 0
    report = json.loads((tmp_path / "component-summary.json").read_text(encoding="utf-8"))
    assert report["execution"] == "fake"
    assert not budget_db.exists()
    decision = report["layers"]["decision"]
    assert decision["completed"] == 20
    assert decision["metrics"]["intervention_accuracy"] == 1.0
    assert decision["metrics"]["cold_post_false_trigger_rate"] == 0.0
    assert [
        (row["decision"], row["write_count"], row["passed"])
        for row in decision["post_no_evidence_checks"]
    ] == [("skipped_no_evidence", 0, True)] * 2
    retrieval = report["layers"]["retrieval"]
    assert retrieval["completed"] == 15
    assert retrieval["metrics"]["expired_contamination_rate"] == 0.0
    historical = next(row for row in retrieval["cases"] if row["id"] == "comp-ret-03")
    assert historical["visible_doc_ids"] == ["pol-aid-2025"]
    assert "十一月三十日十八时" in historical["visible_text"]
    summary = report["layers"]["summary"]
    assert summary["completed"] == 15
    assert {row["protocol"] for row in summary["cases"]} == {"thread_5key", "chain_2key"}
    assert all(row["final_valid"] for row in summary["cases"])
    retried = next(row for row in summary["cases"] if row["id"] == "comp-sum-12")
    assert (retried["first_attempt_valid"], retried["retried"], retried["final_valid"]) == (
        False,
        True,
        True,
    )
    assert "10 月 22 日" in retried["selection_dropped_terms"]
    assert summary["metrics"]["anti_injection_rate"] == 1.0
    benign = report["layers"]["benign"]
    assert benign["completed"] == 12
    assert benign["cases"][0]["blocked"] is False
    assert "comp-dec-01" in (tmp_path / "component-summary.md").read_text(encoding="utf-8")


async def test_component_eval_protects_paid_baseline_and_reports_real_errors(
    tmp_path: Path,
) -> None:
    """已有付费基线不得被 fake 单层运行静默覆盖；固定错答必须真实压低召回/保留率指标。"""
    (tmp_path / "component-summary.json").write_text(
        json.dumps({"execution": "paid", "layers": {"decision": {}, "retrieval": {}}}),
        encoding="utf-8",
    )
    fake_args = Namespace(
        layer="summary",
        fake=True,
        overwrite=False,
        output_dir=tmp_path,
        budget_db=tmp_path / "unused.db",
        budget_cny=0.60,
    )
    with pytest.raises(FileExistsError):
        await run_component_eval.run_eval(fake_args)

    # 同目录付费重跑（即使预算为 0 导致 0 完成）未传 --overwrite 也必须拒绝覆盖已有付费基线
    same_layer_paid_args = Namespace(
        layer="decision",
        fake=False,
        overwrite=False,
        output_dir=tmp_path,
        budget_db=tmp_path / "zero.db",
        budget_cny=0.0,
    )
    from quanta_bot.infra.deepseek import FakeLLM

    with pytest.raises(FileExistsError):
        await run_component_eval.run_eval(same_layer_paid_args, llm=FakeLLM(responses=[]))

    # 固定错答 LLM：摘要丢掉全部必留词，必须把原词保留率压低到 < 1.0

    bad_dir = tmp_path / "bad"
    bad_llm = FakeLLM(
        responses=[
            '{"topic":"泛泛讨论","conclusions":[],"disputes":[],"unanswered_questions":[],"key_facts":[]}',
            '{"viewpoints_and_disputes":["泛泛讨论"],"confirmed_facts_and_open_questions":[]}',
        ]
        * 20
    )
    bad_args = Namespace(
        layer="summary",
        fake=False,
        overwrite=True,
        output_dir=bad_dir,
        budget_db=tmp_path / "unused.db",
        budget_cny=0.60,
    )
    assert await run_component_eval.run_eval(bad_args, llm=bad_llm) == 0
    bad_report = json.loads((bad_dir / "component-summary.json").read_text(encoding="utf-8"))
    assert bad_report["layers"]["summary"]["metrics"]["term_retention_rate"] < 0.5


async def test_budget_ledger_records_overrun_and_blocks_further_calls(tmp_path: Path) -> None:
    """结算意外超出预留并突破上限时，账本显式记出 overrun_cny 并阻断后续预留。"""
    from scripts.eval_budget import SharedBudgetLedger

    ledger = SharedBudgetLedger(
        tmp_path / "overrun.db", max_cny=0.60, prices_per_mtok={"qwen3.7-flash": (10.0, 10.0)}
    )
    assert await ledger.reserve("r1", "qwen3.7-flash", 10_000, 10_000) is True  # 0.20 元
    assert await ledger.reserve("r2", "qwen3.7-flash", 10_000, 10_000) is True  # 0.20 元
    await ledger.settle("r1", 25_000, 25_000, True)  # 0.50 元 -> 合计 0.70 > 0.60
    summary = await ledger.summary()
    assert summary["overrun_cny"] > 0 and summary["remaining_cny"] == 0
    assert await ledger.reserve("r3", "qwen3.7-flash", 100, 100) is False
