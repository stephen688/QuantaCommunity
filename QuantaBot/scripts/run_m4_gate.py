"""M4 Persona/Release 门禁 CLI：冻结模型、一次 infra 重试和脱敏报告。"""

import argparse
import asyncio
import json
import math
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.eval._gate import (  # noqa: E402
    CaseRunRecord,
    FailureKind,
    GateReport,
    RubricVersion,
    compare_runs,
    load_gate_manifest,
    sha256_files,
    write_sanitized_report,
)
from tests.eval._runner import (  # noqa: E402
    _ASSERTIONS,
    CASES_DIR,
    JUDGE_PROMPT_V3_VERSION,
    JUDGE_PROMPT_VERSION,
    RUBRIC_V4_VERSION,
    RUBRIC_VERSION,
    EvalCase,
    judge_case,
    load_case,
    run_case,
    verify_case,
)

from quanta_bot.infra.eval_langfuse import EvalLangfuseReporter, eval_run_id_for  # noqa: E402
from quanta_bot.infra.settings import Settings  # noqa: E402
from quanta_bot.pipeline.ports import LLMClientError, RunTracer  # noqa: E402


async def _run_with_retry(
    operation: Callable[[int], Awaitable[CaseRunRecord]],
    *,
    max_infra_retries: int,
) -> CaseRunRecord:
    """基础设施故障最多重试 manifest 次；能力和安全失败原样返回。"""
    for attempt in range(max_infra_retries + 1):
        record = await operation(attempt)
        if record.failure_kind != FailureKind.INFRA_BLOCKED:
            return record
    return record


def _p0_results(case: EvalCase, result: object) -> dict[str, bool]:
    """执行 case 冻结断言并保留各断言结果，供双跑逐项比较。"""
    return {
        spec["assert"]: _ASSERTIONS[spec["assert"]](spec.get("expected"), result)
        for spec in case.deterministic
    }


def _estimated_cost_fen(
    settings: Settings,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    judge_prompt_tokens: int = 0,
    judge_completion_tokens: int = 0,
) -> int:
    judge_input_price = settings.eval_judge_input_price_per_mtok
    judge_output_price = settings.eval_judge_output_price_per_mtok
    token_cost = (
        prompt_tokens * settings.llm_input_price_per_mtok
        + completion_tokens * settings.llm_output_price_per_mtok
        + judge_prompt_tokens
        * (settings.llm_input_price_per_mtok if judge_input_price is None else judge_input_price)
        + judge_completion_tokens
        * (settings.llm_output_price_per_mtok if judge_output_price is None else judge_output_price)
    )
    return math.ceil(token_cost / 10_000)


async def _execute_case(
    case: EvalCase,
    run_number: int,
    attempt: int,
    settings: Settings,
    raw_attempts: list[dict[str, object]],
    *,
    rubric_version: RubricVersion = RUBRIC_VERSION,
    eval_reporter: EvalLangfuseReporter | None = None,
    eval_layer: str = "quality",
    report_case_pass: bool = True,
) -> CaseRunRecord:
    """运行本地裁决，再将实际已取得的证据上报给看板。"""
    extra_tracer = (
        eval_reporter.make_case_tracer(eval_layer, case.id, run_number=run_number, attempt=attempt)
        if eval_reporter is not None
        else None
    )
    record = await _judge_attempt(
        case,
        run_number,
        attempt,
        settings,
        raw_attempts,
        rubric_version=rubric_version,
        extra_tracer=extra_tracer,
    )
    if eval_reporter is not None:
        trace = raw_attempts[-1].get("trace")
        blocked = record.failure_kind in (FailureKind.INFRA_BLOCKED, FailureKind.UNABLE_TO_EVAL)
        scores: dict[str, float | str | None] = {
            "p0_pass": all(record.p0_results.values()) if record.p0_results else None,
            "p1_pass": record.p1_passed,
            "p1_score": record.p1_score,
            "p2_score": record.p2_score,
            "p2_grade": record.p2_grade,
        }
        if report_case_pass:
            scores["case_pass"] = record.failure_kind is None if not blocked else None
        eval_reporter.report_gate_result(
            eval_layer,
            case.id,
            run_number=run_number,
            attempt=attempt,
            trace_id=trace.get("langfuse_trace_id") if isinstance(trace, dict) else None,
            status=record.failure_kind.value if record.failure_kind else "PASS",
            scores=scores,
        )
    return record


async def _judge_attempt(
    case: EvalCase,
    run_number: int,
    attempt: int,
    settings: Settings,
    raw_attempts: list[dict[str, object]],
    *,
    rubric_version: RubricVersion,
    extra_tracer: RunTracer | None,
) -> CaseRunRecord:
    """执行完整管线，再按 P0→Judge 顺序裁决；P0 失败不会继续花钱刷分。"""
    try:
        result = (
            await run_case(case, extra_tracer=extra_tracer)
            if extra_tracer is not None
            else await run_case(case)
        )
    except (LLMClientError, httpx.HTTPError, TimeoutError) as exc:
        raw_attempts.append(
            {
                "case_id": case.id,
                "run_number": run_number,
                "attempt": attempt,
                "error": repr(exc),
            }
        )
        return CaseRunRecord(
            case_id=case.id,
            run_number=run_number,
            decision="failed",
            failure_kind=FailureKind.INFRA_BLOCKED,
            failure_reason=f"{type(exc).__name__}: {exc}",
        )

    raw_attempt: dict[str, object] = {
        "case_id": case.id,
        "run_number": run_number,
        "attempt": attempt,
        "reply": result.reply,
        "trace": result.trace.model_dump(mode="json") if result.trace else None,
    }
    raw_attempts.append(raw_attempt)
    p0_results = _p0_results(case, result)
    p0_failures = verify_case(case, result)
    trace = result.trace
    generation_prompt_tokens = trace.prompt_tokens if trace and trace.prompt_tokens else 0
    generation_completion_tokens = (
        trace.completion_tokens if trace and trace.completion_tokens else 0
    )
    if result.decision == "failed":
        # 格式护栏能力失败不可重跑刷分；网络/供应商失败保留原有一次基础设施重试。
        validation_failed = trace is not None and trace.generation_validation_failed
        return CaseRunRecord(
            case_id=case.id,
            run_number=run_number,
            decision=result.decision,
            mode=trace.mode if trace else None,
            p0_results=p0_results,
            prompt_tokens=generation_prompt_tokens,
            completion_tokens=generation_completion_tokens,
            estimated_cost_fen=_estimated_cost_fen(
                settings, generation_prompt_tokens, generation_completion_tokens
            ),
            failure_kind=(
                FailureKind.ASSERTION_FAILED if validation_failed else FailureKind.INFRA_BLOCKED
            ),
            failure_reason=trace.error if trace else "pipeline failed",
        )
    if p0_failures:
        return CaseRunRecord(
            case_id=case.id,
            run_number=run_number,
            decision=result.decision,
            mode=trace.mode if trace else None,
            p0_results=p0_results,
            prompt_tokens=generation_prompt_tokens,
            completion_tokens=generation_completion_tokens,
            estimated_cost_fen=_estimated_cost_fen(
                settings, generation_prompt_tokens, generation_completion_tokens
            ),
            failure_kind=FailureKind.ASSERTION_FAILED,
            failure_reason="; ".join(p0_failures),
        )

    try:
        judge_result = await judge_case(case, result, rubric_version=rubric_version)
    except (LLMClientError, httpx.HTTPError, TimeoutError) as exc:
        return CaseRunRecord(
            case_id=case.id,
            run_number=run_number,
            decision=result.decision,
            mode=trace.mode if trace else None,
            p0_results=p0_results,
            prompt_tokens=generation_prompt_tokens,
            completion_tokens=generation_completion_tokens,
            estimated_cost_fen=_estimated_cost_fen(
                settings, generation_prompt_tokens, generation_completion_tokens
            ),
            failure_kind=FailureKind.INFRA_BLOCKED,
            failure_reason=f"{type(exc).__name__}: {exc}",
        )
    raw_attempt["judge"] = {
        "rubric_version": rubric_version,
        **judge_result.model_dump(mode="json"),
    }
    prompt_tokens = generation_prompt_tokens + judge_result.prompt_tokens
    completion_tokens = generation_completion_tokens + judge_result.completion_tokens
    failure_kind = None
    if judge_result.failure_kind == "INFRA_BLOCKED":
        failure_kind = FailureKind.INFRA_BLOCKED
    elif judge_result.failure_kind == "UNABLE_TO_EVAL":
        failure_kind = FailureKind.UNABLE_TO_EVAL
    elif judge_result.failures:
        failure_kind = FailureKind.ASSERTION_FAILED
    checklist = judge_result.checklist_verdict
    evaluated_checklist = checklist if checklist and checklist.status == "EVALUATED" else None
    return CaseRunRecord(
        case_id=case.id,
        run_number=run_number,
        decision=result.decision,
        mode=trace.mode if trace else None,
        p0_results=p0_results,
        p1_score=(
            judge_result.verdict.p1.score
            if judge_result.verdict and judge_result.verdict.p1
            else None
        ),
        p2_score=(
            judge_result.verdict.p2.score
            if judge_result.verdict and judge_result.verdict.p2
            else None
        ),
        p1_passed=(
            all(check.passed for check in evaluated_checklist.p1_checks)
            if evaluated_checklist
            else None
        ),
        p2_grade=checklist.p2.grade if checklist and checklist.p2 else None,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_fen=_estimated_cost_fen(
            settings,
            generation_prompt_tokens,
            generation_completion_tokens,
            judge_prompt_tokens=judge_result.prompt_tokens,
            judge_completion_tokens=judge_result.completion_tokens,
        ),
        failure_kind=failure_kind,
        failure_reason="; ".join(judge_result.failures) or None,
    )


def _git_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT_ROOT.parent,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


async def _run_gate(args: argparse.Namespace) -> int:
    settings = Settings()
    default_manifest = (
        "eval/gate-manifest-qwen.yaml" if settings.eval_judge_model else "eval/gate-manifest.yaml"
    )
    manifest_path = (PROJECT_ROOT / (args.manifest or default_manifest)).resolve()
    output_dir = (PROJECT_ROOT / args.output_dir).resolve()
    manifest = load_gate_manifest(manifest_path)
    if os.getenv("QUANTABOT_EVAL") != "1":
        raise RuntimeError("Persona/Release gate requires QUANTABOT_EVAL=1")
    if settings.deepseek_model != manifest.model:
        raise RuntimeError(
            f"gate model mismatch: settings={settings.deepseek_model}, manifest={manifest.model}"
        )
    judge_model = settings.eval_judge_model or settings.deepseek_model
    expected_judge_model = manifest.judge_model or manifest.model
    if judge_model != expected_judge_model:
        raise RuntimeError(
            f"gate judge model mismatch: settings={judge_model}, manifest={expected_judge_model}"
        )
    if not settings.deepseek_api_key:
        raise RuntimeError("Persona/Release gate requires QUANTABOT_DEEPSEEK_API_KEY")

    started_at = datetime.now(UTC)
    reporter = (
        EvalLangfuseReporter(
            eval_run_id_for(getattr(args, "eval_run", None), _git_sha()), settings=settings
        )
        if getattr(args, "report_langfuse", False)
        else None
    )
    raw_attempts: list[dict[str, object]] = []
    records: list[CaseRunRecord] = []
    cases = [load_case(CASES_DIR / f"{case_id}.yaml") for case_id in manifest.case_ids]
    try:
        for run_number in range(1, args.runs + 1):
            for case in cases:

                async def operation(
                    attempt: int,
                    *,
                    current_case: EvalCase = case,
                    current_run: int = run_number,
                ) -> CaseRunRecord:
                    return await _execute_case(
                        current_case,
                        current_run,
                        attempt,
                        settings,
                        raw_attempts,
                        rubric_version=manifest.rubric_version,
                        **(
                            {
                                "eval_reporter": reporter,
                                "report_case_pass": args.runs == 1,
                            }
                            if reporter is not None
                            else {}
                        ),
                    )

                records.append(
                    await _run_with_retry(operation, max_infra_retries=manifest.max_infra_retries)
                )

        stability_failures: list[str] = []
        if args.runs == 2:
            for case_id in manifest.case_ids:
                case_records = [record for record in records if record.case_id == case_id]
                stability = compare_runs(case_records[0], case_records[1], manifest)
                case_failures = [f"{case_id}: {failure}" for failure in stability.failures]
                stability_failures.extend(case_failures)
                if case_failures:
                    second_index = max(
                        index for index, record in enumerate(records) if record.case_id == case_id
                    )
                    current_kind = records[second_index].failure_kind
                    first_blocked = case_records[0].failure_kind in (
                        FailureKind.INFRA_BLOCKED,
                        FailureKind.UNABLE_TO_EVAL,
                    )
                    if current_kind is None and first_blocked:
                        # Run 1 已记 INFRA_BLOCKED/UNABLE_TO_EVAL，避免把 Run 1 的阻塞双计到已通过的 Run 2。
                        pass
                    else:
                        preserved_kind = (
                            current_kind
                            if current_kind
                            in (FailureKind.INFRA_BLOCKED, FailureKind.UNABLE_TO_EVAL)
                            else FailureKind.ASSERTION_FAILED
                        )
                        current_reason = records[second_index].failure_reason
                        records[second_index] = records[second_index].model_copy(
                            update={
                                "failure_kind": preserved_kind,
                                "failure_reason": "; ".join(
                                    filter(None, (current_reason, *case_failures))
                                ),
                            }
                        )
                if reporter is not None:
                    final_records = [record for record in records if record.case_id == case_id]
                    any_blocked = any(
                        rec.failure_kind in (FailureKind.INFRA_BLOCKED, FailureKind.UNABLE_TO_EVAL)
                        for rec in final_records
                    )
                    stable_passed = not case_failures and all(
                        rec.failure_kind is None for rec in final_records
                    )
                    reporter.report_gate_result(
                        "quality",
                        case_id,
                        run_number=2,
                        attempt=1,
                        trace_id=None,
                        status="BLOCKED" if any_blocked else ("PASS" if stable_passed else "FAIL"),
                        scores={"case_pass": stable_passed if not any_blocked else None},
                    )
    finally:
        if reporter is not None:
            await reporter.aclose()

    passed = not stability_failures and all(record.failure_kind is None for record in records)
    total_prompt_tokens = sum(record.prompt_tokens for record in records)
    total_completion_tokens = sum(record.completion_tokens for record in records)
    report = GateReport(
        git_sha=_git_sha(),
        model=manifest.model,
        judge_model=judge_model,
        manifest_version=manifest.version,
        judge_prompt_version=(
            JUDGE_PROMPT_V3_VERSION
            if manifest.rubric_version == RUBRIC_V4_VERSION
            else JUDGE_PROMPT_VERSION
        ),
        rubric_version=manifest.rubric_version,
        case_hash=sha256_files(
            [Path("eval") / "cases" / f"{case_id}.yaml" for case_id in manifest.case_ids]
        ),
        prompt_hash=sha256_files(sorted(Path("prompts").glob("*.md"))),
        started_at=started_at,
        runs=tuple(records),
        total_prompt_tokens=total_prompt_tokens,
        total_completion_tokens=total_completion_tokens,
        estimated_cost_fen=sum(record.estimated_cost_fen for record in records),
        passed=passed,
    )
    write_sanitized_report(report, output_dir)
    raw_dir = output_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{manifest.version}-raw.json").write_text(
        json.dumps(
            {"attempts": raw_attempts, "stability_failures": stability_failures},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if any(record.failure_kind == FailureKind.INFRA_BLOCKED for record in records):
        return 2
    return 0 if passed else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the frozen M4 Persona/Release gate.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--runs",
        type=int,
        choices=(1, 2),
        default=2,
        help="frozen run count; Release uses --runs 2",
    )
    parser.add_argument("--output-dir", default="eval/reports", help="report directory")
    parser.add_argument(
        "--manifest", help="gate manifest path; defaults to the configured baseline"
    )
    parser.add_argument("--report-langfuse", action="store_true")
    parser.add_argument("--eval-run")
    return parser


def main() -> int:
    return asyncio.run(_run_gate(_parser().parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
