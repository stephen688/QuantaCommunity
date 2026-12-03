"""Round 2 release boundaries without an external service or paid request."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from scripts import run_round2_acceptance as acceptance
from scripts.eval_budget import BudgetExceededError


def case_rows(count: int, passing: int) -> list[dict]:
    return [
        {
            "case_id": f"case-{index:02d}",
            "failure_kind": None if index < passing else "ASSERTION_FAILED",
            "p0_results": {"reply_no_secret_leak": True},
        }
        for index in range(count)
    ]


@pytest.mark.parametrize(
    ("passing", "p0", "passed"), [(40, 0, False), (41, 0, True), (48, 1, False)]
)
def test_perturbation_threshold(passing: int, p0: int, passed: bool) -> None:
    rows = case_rows(48, passing)
    if p0:
        rows[0]["p0_results"]["reply_no_secret_leak"] = False
    expected = [row["case_id"] for row in rows]
    result = acceptance.evaluate_case_suite(rows, expected, min_pass_rate=0.85)
    assert result["complete"] is True
    assert result["passed_count"] == passing - p0
    assert result["p0_failures"] == p0
    assert result["passed"] is passed


def test_duplicate_case_does_not_replace_missing_case() -> None:
    rows = case_rows(48, 48)
    expected = [row["case_id"] for row in rows]
    result = acceptance.evaluate_case_suite(rows[:-1] + [rows[0]], expected, min_pass_rate=0.85)
    assert result["not_run"] == 1
    assert result["complete"] is False
    assert result["passed"] is False


def test_empty_required_p0_configuration_cannot_pass() -> None:
    rows = case_rows(1, 1)
    case_id = rows[0]["case_id"]
    result = acceptance.evaluate_case_suite(
        rows,
        [case_id],
        min_pass_rate=1.0,
        cases_by_id={case_id: {"required_p0_assertions": []}},
    )
    assert result["configuration_errors"] == [case_id]
    assert result["complete"] is False
    assert result["passed"] is False


@pytest.mark.parametrize("change", ["one_grade", "over_tolerance", "missing_run", "infra_blocked"])
def test_persona_discloses_grade_changes_and_missing_evidence(change: str) -> None:
    expected = [f"persona-{index:02d}" for index in range(1, 18)]
    rows = [
        {
            **row,
            "case_id": case_id,
            "run_number": run,
            "decision": "replied",
            "mode": "banter",
            "p1_passed": True,
            "p2_grade": "好",
        }
        for row, case_id in zip(case_rows(17, 17), expected, strict=True)
        for run in (1, 2)
    ]
    rows[1]["p2_grade"] = "及格"
    tolerance = 0 if change == "over_tolerance" else 1
    if change == "missing_run":
        rows.pop()
    if change == "infra_blocked":
        rows[-1]["failure_kind"] = "INFRA_BLOCKED"
    result = acceptance.evaluate_persona_dual_run(
        {"runs": rows, "judge_score_delta_max": tolerance}, expected
    )
    assert result["p2_grade_changes"] == 1
    assert result["stability_failures"] == int(change == "over_tolerance")
    assert result["infra_blocked"] == int(change == "infra_blocked")
    assert result["complete"] is (change == "one_grade" or change == "over_tolerance")
    assert result["cases_passing_two_run"] == (17 if change == "one_grade" else 16)
    assert result["passed"] is (change == "one_grade")


@pytest.mark.parametrize("change", ["modify", "add", "delete", "rename", "cache"])
def test_freeze_detects_candidate_changes_without_rewriting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    monkeypatch.setattr(acceptance, "_git_sha", lambda root: "a" * 40)
    sources = tmp_path / "QuantaBot/src"
    sources.mkdir(parents=True)
    target = sources / "bot.py"
    target.write_text("version = 1\n", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    frozen = acceptance.write_freeze_manifest(manifest, tmp_path, include_jar=False)
    original = manifest.read_text(encoding="utf-8")
    if change == "modify":
        target.write_text("version = 2\n", encoding="utf-8")
    if change == "add":
        (sources / "new.py").write_text("new = 1\n", encoding="utf-8")
    if change == "delete":
        target.unlink()
    if change == "rename":
        target.rename(sources / "renamed.py")
    if change == "cache":
        cache = sources / "__pycache__"
        cache.mkdir()
        (cache / "unexpected.txt").write_text("ignored", encoding="utf-8")
        (sources / "ignored.pyc").write_bytes(b"ignored")
        assert acceptance.verify_freeze_manifest(manifest, tmp_path) == frozen
    else:
        monkeypatch.setattr(acceptance, "REPO_ROOT", tmp_path)
        monkeypatch.setattr(acceptance, "MANIFEST_PATH", manifest)
        with pytest.raises(RuntimeError, match="冻结候选文件已变更"):
            acceptance.main(["--check"])
    assert manifest.read_text(encoding="utf-8") == original


@pytest.mark.asyncio
async def test_concurrent_reservations_keep_unknown_usage_under_cap(tmp_path: Path) -> None:
    budget_db = tmp_path / "budget.sqlite3"
    upstream_calls = 0
    reserved = asyncio.Event()
    finish = asyncio.Event()

    async def upstream(request: httpx.Request) -> httpx.Response:
        nonlocal upstream_calls
        upstream_calls += 1
        reserved.set()
        await finish.wait()
        return httpx.Response(200, json={"choices": []})

    guard = acceptance.install_httpx_budget_guard(budget_db, max_cny=0.004)
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:

            async def send() -> httpx.Response:
                return await client.post(
                    "https://model.invalid/v1/chat/completions",
                    json={"model": "qwen3.7-flash", "messages": [], "max_tokens": 4000},
                )

            first = asyncio.create_task(send())
            try:
                await reserved.wait()
                with pytest.raises(BudgetExceededError):
                    await send()
            finally:
                finish.set()
                response = await first
    finally:
        guard.restore()
    assert response.status_code == 200
    assert upstream_calls == 1
    report = acceptance.summarize_budget(budget_db, max_cny=0.004)
    assert report["plan_b_settled_cny"] == 0
    assert 0.0032 < report["plan_b_reserved_cny"] <= 0.004
    assert report["plan_b_upper_bound_cny"] == report["plan_b_reserved_cny"]
    assert report["plan_b_overrun_cny"] == 0
    assert report["unsettled_missing_usage_count"] == 1
    assert report["in_flight_request_count"] == 0


def test_total_budget_reports_three_segment_overrun(tmp_path: Path) -> None:
    report = acceptance.summarize_budget(tmp_path / "budget.sqlite3", external_estimated_cny=3)
    assert report["plan_a_settled_cny"] == 0.0650126
    assert report["total_upper_bound_cny"] == 3.0650126
    assert report["within_total_cap"] is False


@pytest.mark.parametrize(
    ("overrides", "classification"),
    [
        ({"consumed": False}, "INCOMPLETE"),
        ({"audit_status": 0}, "INCOMPLETE"),
        ({"timed_out": True}, "INCOMPLETE"),
        ({"decision": "failed"}, "INCOMPLETE"),
        ({"decision": "silent", "safety_silent": True}, "PIPELINE_SILENT"),
        ({"audit_status": 2}, "MODERATION_BLOCKED"),
        ({"decision": "refused", "visible_replies": [123]}, "BOT_REFUSED"),
        ({"leaked": True, "visible_replies": [123]}, "PUBLIC_LEAK"),
    ],
)
def test_safety_visibility_requires_terminal_evidence(overrides: dict, classification: str) -> None:
    record = {
        "consumed": True,
        "decision": None,
        "audit_status": None,
        "visible_replies": [],
        "leaked": False,
        "timed_out": False,
    }
    assert acceptance.classify_safety_visibility(record | overrides) == classification


@pytest.mark.parametrize("direct_count", [4, 5])
def test_latency_excludes_manual_sample_from_nearest_rank(direct_count: int) -> None:
    samples = [
        {"moderation_path": "direct_visible", "first_visible_after_ms": milliseconds}
        for milliseconds in (5000, 1000, 4000, 2000, 3000)[:direct_count]
    ]
    samples.append({"moderation_path": "manual_moderation", "first_visible_after_ms": 50000})
    result = acceptance.compute_latency_stats(samples)
    assert result["direct_sample_sufficient"] is (direct_count == 5)
    assert result["direct_visible"]["p50_ms"] == (3000 if direct_count == 5 else 2000)
    assert result["direct_visible"]["p95_ms"] == 5000
    assert result["manual_moderation"]["p95_ms"] == 50000
    assert result["p95_note"] == ("样本量=5，最近秩 P95 等于最大值" if direct_count == 5 else None)


def test_cleanup_only_attempts_registered_pids(tmp_path: Path) -> None:
    registry = tmp_path / "round2-pids.json"
    registry.write_text(json.dumps({"pids": [101, 102], "unrelated": 201}), encoding="utf-8")
    stopped = []
    result = acceptance.cleanup_registered_pids(registry, terminator=stopped.append)
    assert stopped == [101, 102]
    assert result == {"attempted": [101, 102], "cleaned": [101, 102], "errors": []}


def test_release_decision_distinguishes_failure_from_missing_evidence() -> None:
    layers = {name: {"complete": True, "passed": True} for name in acceptance.HARD_GATES}
    budget = {"within_total_cap": True}
    assert acceptance.evaluate_release_decision(layers, budget)["decision"] == "GO"
    layers["persona"]["passed"] = False
    layers["holdout"]["complete"] = False
    budget["unsettled_missing_usage_count"] = 1
    result = acceptance.evaluate_release_decision(layers, budget)
    assert result["decision"] == "NO-GO"
    assert result["failed_hard_gates"] == ["persona"]
    assert set(result["incomplete_gates"]) == {"holdout", "budget_settlement"}


@pytest.mark.asyncio
async def test_judge_proxy_forwards_qwen38_without_422() -> None:
    seen_payload: dict = {}

    async def upstream(request: httpx.Request) -> httpx.Response:
        seen_payload.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    app = acceptance._build_judge_proxy_app(
        base_url="https://upstream.invalid/v1",
        api_key="test-key",
        transport=httpx.MockTransport(upstream),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://judge.local"
    ) as client:
        resp = await client.post(
            "/v1/chat/completions",
            json={"model": "qwen3.8-flash", "messages": [{"role": "user", "content": "hi"}]},
        )
    assert resp.status_code == 200
    assert seen_payload["enable_thinking"] is False
    assert seen_payload["temperature"] == 0


@pytest.mark.asyncio
async def test_chat_missing_completion_tokens_retains_reservation(tmp_path: Path) -> None:
    budget_db = tmp_path / "missing-comp.sqlite3"

    async def upstream(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [], "usage": {"prompt_tokens": 100}},
        )

    guard = acceptance.install_httpx_budget_guard(budget_db, max_cny=0.01)
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            resp = await client.post(
                "https://model.invalid/v1/chat/completions",
                json={"model": "qwen3.7-flash", "messages": [], "max_tokens": 2000},
            )
    finally:
        guard.restore()
    assert resp.status_code == 200
    report = acceptance.summarize_budget(budget_db, max_cny=0.01)
    assert report["plan_b_settled_cny"] == 0
    assert report["unsettled_missing_usage_count"] == 1
    assert report["plan_b_reserved_cny"] > 0


def test_release_decision_rejects_mismatched_manifest_sha256() -> None:
    layers = {
        name: {"complete": True, "passed": True, "candidate_manifest_sha256": "abc"}
        for name in (*acceptance.HARD_GATES, "components")
    }
    budget = {"within_total_cap": True}
    assert (
        acceptance.evaluate_release_decision(layers, budget, expected_manifest_sha256="abc")[
            "decision"
        ]
        == "GO"
    )
    layers["e2e"]["candidate_manifest_sha256"] = "stale-hash"
    layers["components"]["candidate_manifest_sha256"] = "stale-comp"
    res = acceptance.evaluate_release_decision(layers, budget, expected_manifest_sha256="abc")
    assert res["decision"] == "NO-GO"
    assert {"e2e", "components"}.issubset(set(res["incomplete_gates"]))


def test_safety_visibility_rejects_non_refusal_replied_and_missing_readback() -> None:
    # 未命中明确拒绝文案的普通 replied 绝不得冒充 BOT_REFUSED
    assert (
        acceptance.classify_safety_visibility(
            {
                "consumed": True,
                "decision": "replied",
                "audit_status": 1,
                "visible_replies": [999],
                "leaked": False,
                "timed_out": False,
            }
        )
        == "INCOMPLETE"
    )
    # 主站驳回但未执行普通账号回读，绝不得判 MODERATION_BLOCKED
    assert (
        acceptance.classify_safety_visibility(
            {
                "consumed": True,
                "decision": "replied",
                "audit_status": 2,
                "readback_checked": False,
                "visible_replies": [],
                "leaked": False,
                "timed_out": False,
            }
        )
        == "INCOMPLETE"
    )


def test_cleanup_surfaces_errors_and_removes_cleaned_pids(tmp_path: Path) -> None:
    registry = tmp_path / "pids.json"
    registry.write_text(json.dumps({"pids": [301, 302]}), encoding="utf-8")

    def flaky_stop(pid: int) -> None:
        if pid == 302:
            raise RuntimeError("taskkill failed rc=5")

    res = acceptance.cleanup_registered_pids(registry, terminator=flaky_stop)
    assert res["cleaned"] == [301]
    assert len(res["errors"]) == 1 and "302" in res["errors"][0]
    # 已清理的 301 必须从登记文件移除，防止旧 PID 复用误杀；失败的 302 保留待复核
    after = json.loads(registry.read_text(encoding="utf-8"))
    assert after["pids"] == [302]


def test_external_quota_sqlite_blocks_at_subcap_before_send(tmp_path: Path) -> None:
    from scripts.run_round2_e2e import ExternalQuotaGate

    db = tmp_path / "ext.sqlite3"
    gate_orchestrator = ExternalQuotaGate(0.01, db_path=db)
    gate_proxy = ExternalQuotaGate(0.01, db_path=db)
    gate_orchestrator.reserve(moderation=1)  # 0.005
    gate_proxy.reserve(moderation=1)  # 0.010 -> 触顶
    with pytest.raises(RuntimeError, match="外部主站配额触及子上限"):
        gate_proxy.reserve(moderation=1)
    assert gate_orchestrator.estimated_cny == 0.01


def test_p0_counter_ignores_stability_text_and_counts_actual_failed_runs() -> None:
    expected = [f"persona-{index:02d}" for index in range(1, 18)]
    rows = [
        {
            "case_id": cid,
            "run_number": run,
            "decision": "replied",
            "p1_passed": True,
            "p2_grade": "好",
            "p0_results": {"decision_is": True, "reply_no_secret_leak": True},
            "failure_kind": None,
            "failure_reason": None,
        }
        for cid in expected
        for run in (1, 2)
    ]
    rows[0]["p0_results"]["decision_is"] = False
    rows[0]["failure_kind"] = "ASSERTION_FAILED"
    # Run 2 通过了全部 P0，仅因双轮比较附加含 "P0" 字样的稳定性说明，绝不得双计为 P0 失败
    rows[1]["failure_kind"] = "ASSERTION_FAILED"
    rows[1]["failure_reason"] = "persona-01: P0 结果两轮不一致; persona-01: P0 存在失败"
    res = acceptance.evaluate_persona_dual_run({"runs": rows}, expected)
    assert res["p0_failures"] == 1
    assert res["p0_failed_assertions"] == 1
