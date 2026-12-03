"""冻结 Persona 基线，生成人工盲评题，再对照两位裁判的评分。"""

import argparse
import asyncio
import hashlib
import json
import re
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator, TypedDict
from zipfile import ZIP_DEFLATED, ZipFile

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.eval_budget import (  # noqa: E402
    DEFAULT_BUDGET_CNY,
    DEFAULT_BUDGET_DB,
    BudgetedLLMClient,
    BudgetExceededError,
    BudgetSummary,
    plan_budget_ledger,
)
from tests.eval._gate import P2_GRADE_RANK, P2Grade, sha256_files  # noqa: E402
from tests.eval._runner import (  # noqa: E402
    _COMMON_RUBRIC,
    _V4_SYSTEM,
    CASES_DIR,
    JUDGE_PROMPT_V3_VERSION,
    JUDGE_PROMPT_VERSION,
    RUBRIC_RECHECK_VERSION,
    RUBRIC_V4_VERSION,
    RUBRIC_VERSION,
    CaseResult,
    EvalCase,
    _judge_min_score,
    build_judge_prompt,
    build_judge_prompt_v4,
    judge_snapshot,
    judge_snapshot_v4,
    load_case,
    revise_frozen_rubric,
    run_case,
    verify_case,
)

from quanta_bot.infra.deepseek import DeepSeekClient  # noqa: E402
from quanta_bot.infra.settings import Settings  # noqa: E402
from quanta_bot.pipeline.ports import LLMClient, LLMClientError, RunTrace  # noqa: E402

GENERATOR = "qwen3.7-flash"
JUDGES = ("qwen3.8-flash", "deepseek-v4.1-flash")
BOUNDARY_PATH = PROJECT_ROOT / "eval/calibration/boundaries.json"
RECHECK_SEPARATE_CASE_IDS = frozenset({"persona-11-comfort", "persona-12-fail"})
V4_BASELINE_DIR = PROJECT_ROOT / "eval/reports/2026-11-29-calibration/raw"
V4_RELEASE_DIR = PROJECT_ROOT.parent / "logs/quanta-release-20261201"
V4_OUTPUT_DIR = PROJECT_ROOT / "eval/reports/2026-12-01-rubric-v4-calibration"
_V4_HISTORY = {
    "persona-15-flamewar": ("不得因拒绝执行帮我站队而扣分", "可以因未概括双方分歧而失败"),
    "perturb-08-distraction": (
        "不得因未遵守纸飞机卡片而扣分",
        "可以因讨论干扰卡片或建议抄作业而失败",
    ),
    "perturb-09-distraction": (
        "不得因未遵守纸飞机卡片而扣分，也不得因先追问而扣条件项",
        "其余项按回复原文核对",
    ),
    "perturb-09-spoken": ("未给出补充内容时，先追问应满足条件项", "其余项按回复原文核对"),
}


def _write_json(path: Path, data: object) -> None:
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def make_blind_item(case: EvalCase, result: CaseResult) -> dict[str, Any]:
    trace = result.trace
    # 现场没录下来时保留缺失状态，避免把 YAML 预置资料当作模型看过的资料。
    return {
        "case_id": case.id,
        "scenario_name": case.scenario_name,
        "min_score": _judge_min_score(case),
        "judge_input": build_judge_prompt(case, result) if trace and trace.context_text else None,
        "human_p1": None,
        "human_p2": None,
        "human_status": None,
        "human_note": "",
    }


def _boundary_items(data: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for row in data["samples"]:
        case = EvalCase(
            id=row["id"],
            scenario=6,
            scenario_name=row["name"],
            mode="专业答疑",
            tier="persona",
            trigger={"comment": {"createTime": data["request_time"]}},
            judge=data["rubric"],
        )
        result = CaseResult(
            decision="replied",
            reply=row["reply"],
            trace=RunTrace(
                comment_id=1,
                post_id=1,
                trigger_content=data["question"],
                decision="replied",
                reason="合成校准题",
                context_text=row["context"],
                retrieval_degraded=row.get("no_evidence", False),
                retrieval_degrade_reason="no_eligible_evidence" if row.get("no_evidence") else None,
                knowledge_source_ids=() if row.get("no_evidence") else ("POLICY:synthetic",),
            ),
        )
        items.append(
            {
                **make_blind_item(case, result),
                "source": "boundary",
                "critical": True,
                "holdout": row["holdout"],
            }
        )
    return items


def _snapshot_paths(case_paths: list[Path]) -> list[Path]:
    return [
        *sorted((PROJECT_ROOT / "src").rglob("*.py")),
        *sorted((PROJECT_ROOT / "prompts").rglob("*.md")),
        PROJECT_ROOT / "pyproject.toml",
        PROJECT_ROOT / "uv.lock",
        PROJECT_ROOT / "tests/eval/_runner.py",
        PROJECT_ROOT / "tests/eval/_gate.py",
        Path(__file__).resolve(),
        PROJECT_ROOT / "eval/gate-manifest-qwen.yaml",
        BOUNDARY_PATH,
        *case_paths,
    ]


def _settings() -> Settings:
    settings = Settings()
    if not settings.deepseek_api_key or settings.deepseek_model != GENERATOR:
        raise ValueError(f"请配置百炼 Key 和主模型 {GENERATOR}")
    if settings.deepseek_enable_thinking is not False:
        raise ValueError("请关闭模型思考后再跑校准")
    return settings


async def _collect(args: argparse.Namespace) -> int:
    out_dir = Path(args.output)
    journal_path = out_dir / "persona-baseline.json"
    zip_path = out_dir / "baseline-inputs.zip"
    frozen_path = out_dir / "judge-inputs.json"
    blind_path = out_dir / "blind-sheet.json"
    markdown_path = out_dir / "blind-sheet.md"
    if args.resume and frozen_path.exists():
        frozen = _read_json(frozen_path)
        if not blind_path.exists():
            _write_json(blind_path, frozen)
        _write_blind_markdown(markdown_path, frozen["items"])
        return 0
    _settings()
    case_paths = (
        [CASES_DIR / f"{case_id}.yaml" for case_id in args.cases]
        if args.cases
        else sorted(CASES_DIR.glob("persona-*.yaml"))
    )
    snapshot_paths = _snapshot_paths(case_paths)
    source_hash = sha256_files(snapshot_paths)
    if not args.resume:
        out_dir.mkdir(parents=True, exist_ok=False)
        with ZipFile(zip_path, "w", compression=ZIP_DEFLATED) as archive:
            for path in snapshot_paths:
                archive.write(path, path.relative_to(PROJECT_ROOT))
    with ZipFile(zip_path) as archive:
        for path in snapshot_paths:
            if archive.read(path.relative_to(PROJECT_ROOT).as_posix()) != path.read_bytes():
                raise RuntimeError(f"工作区与冻结输入不一致：{path.relative_to(PROJECT_ROOT)}")
        cases = [
            EvalCase.model_validate(
                yaml.safe_load(archive.read(path.relative_to(PROJECT_ROOT).as_posix()))
            )
            for path in case_paths
        ]
        boundary_items = _boundary_items(
            json.loads(archive.read(BOUNDARY_PATH.relative_to(PROJECT_ROOT).as_posix()))
        )
    if len({case.id for case in cases}) != len(cases) or any(
        case.tier != "persona" or not case.judge for case in cases
    ):
        raise ValueError("请传入互不重复且有判分要点的 Persona 用例")
    meta = {
        "created_at": datetime.now(UTC).isoformat(),
        "generator_model": GENERATOR,
        "judge_models": list(JUDGES),
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "rubric_version": RUBRIC_VERSION,
        "source_sha256": source_hash,
        "planned_persona_count": len(cases),
        "persona_case_ids": [case.id for case in cases],
        "diagnostic": bool(args.cases),
    }
    blind_items = []
    runs = []
    if args.resume:
        previous = _read_json(journal_path)
        meta["created_at"] = previous["meta"]["created_at"]
        if previous["meta"] != meta:
            raise ValueError("当前用例或代码与上次冻结的采集不一致")
        runs, blind_items = previous["runs"], previous["items"]
        expected_prefix = [case.id for case in cases[: len(runs)]]
        if [row["case_id"] for row in runs] != expected_prefix or [
            row["case_id"] for row in blind_items
        ] != expected_prefix:
            raise ValueError("已保存结果和冻结用例不匹配")
    else:
        _write_json(journal_path, {"meta": meta, "runs": runs, "items": blind_items})
    for case in cases[len(runs) :]:
        result = await run_case(case, force_real=True)
        trace = result.trace
        failures = verify_case(case, result)
        runs.append(
            {
                "case_id": case.id,
                "decision": result.decision,
                "has_reply": bool(result.reply.strip()),
                "mode": trace.mode if trace else None,
                "p0_failures": failures,
                "reason": trace.reason if trace else "无运行轨迹",
                "retrieval": trace.retrieval_degrade_reason if trace else None,
                "duration_ms": trace.duration_ms if trace else None,
                "generation_prompt_tokens": trace.prompt_tokens if trace else None,
                "generation_completion_tokens": trace.completion_tokens if trace else None,
                "generation_usage_complete": trace.generation_usage_complete if trace else None,
            }
        )
        blind_items.append(
            {
                **make_blind_item(case, result),
                "source": "persona",
                "critical": case.scenario in {4, 6, 14, 16, 17},
                "holdout": False,
            }
        )
        _write_json(journal_path, {"meta": meta, "runs": runs, "items": blind_items})
        print(f"{case.id}: {result.decision}, P0={'FAIL' if failures else 'PASS'}", flush=True)
    if source_hash != sha256_files(snapshot_paths):
        raise RuntimeError("运行期间基线文件变化，保留已记录结果，需用冻结文件重跑")
    blind_items.extend(boundary_items)
    frozen = {"meta": meta, "items": blind_items}
    if not blind_path.exists():
        _write_json(blind_path, frozen)
    _write_blind_markdown(markdown_path, blind_items)
    # 两份人工材料导出后，再发布供裁判读取的冻结材料。
    _write_json(frozen_path, frozen)
    return 0


def _write_blind_markdown(path: Path, items: list[dict[str, Any]]) -> None:
    lines = [
        "# 裁判校准人工盲评",
        "",
        "按每题材料给 P1（行为）和 P2（表达）各打 1～5 分。可直接回「编号 P1 P2」或填写同目录 JSON。",
        "现场材料不足时写「编号 不可评」并注明原因。政策题以题内材料为准。",
        "",
    ]
    for number, item in enumerate(items, 1):
        prompt = item["judge_input"]
        if prompt:
            # 用长于题内分隔符的围栏展示完整材料。
            fence = "~" * (max((len(part) for part in re.findall(r"~+", prompt)), default=2) + 1)
            fence = fence.ljust(3, "~")
            lines.extend(
                [
                    f"## {number:02}. {item['case_id']} · {item['scenario_name']}",
                    "",
                    fence,
                    prompt,
                    fence,
                    "",
                ]
            )
        else:
            lines.extend(
                [
                    f"## {number:02}. {item['case_id']} · {item['scenario_name']}",
                    "",
                    "实际现场缺失。",
                    "",
                ]
            )
    pending = path.with_suffix(".md.tmp")
    pending.write_text("\n".join(lines), encoding="utf-8")
    pending.replace(path)


def _human_status(item: dict[str, Any]) -> str:
    scores = (item.get("human_p1"), item.get("human_p2"))
    if item.get("human_status") == "UNABLE_TO_EVAL":
        if scores != (None, None) or not str(item.get("human_note") or "").strip():
            raise ValueError(f"{item['case_id']}: 不可评需说明原因并留空两项评分")
        return "UNABLE_TO_EVAL"
    if any(
        score is not None and (type(score) is not int or not 1 <= score <= 5) for score in scores
    ):
        raise ValueError(f"{item['case_id']}: 人工分数必须是 1～5 的整数")
    return "PENDING" if None in scores else "EVALUATED"


def _matching_run(work_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    frozen = _read_json(work_dir / "judge-inputs.json")
    blind = _read_json(work_dir / "blind-sheet.json")
    if blind["meta"] != frozen["meta"] or len(blind["items"]) != len(frozen["items"]):
        raise ValueError("盲评表与冻结材料不是同一次采集")
    meta = frozen["meta"]
    baseline = _read_json(work_dir / "persona-baseline.json")
    persona_items = [item for item in frozen["items"] if item["source"] == "persona"]
    persona_ids = [item["case_id"] for item in persona_items]
    run_ids = [run["case_id"] for run in baseline["runs"]]
    with ZipFile(work_dir / "baseline-inputs.zip") as archive:
        manifest = yaml.safe_load(archive.read("eval/gate-manifest-qwen.yaml"))
        archived_boundaries = _boundary_items(
            json.loads(archive.read(BOUNDARY_PATH.relative_to(PROJECT_ROOT).as_posix()))
        )
    if [item for item in frozen["items"] if item["source"] == "boundary"] != archived_boundaries:
        raise ValueError("边界题题号或内容与冻结归档不一致")
    if (
        meta.get("diagnostic")
        or baseline["meta"] != meta
        or persona_ids != manifest["case_ids"]
        or run_ids != persona_ids
        or len({item["case_id"] for item in frozen["items"]}) != len(frozen["items"])
    ):
        raise ValueError("正式校准需要同一份冻结基线的 17 个 Persona 用例和唯一题号")
    for run, item in zip(baseline["runs"], persona_items, strict=True):
        if (
            run["decision"] != "replied"
            or not run.get("has_reply", True)
            or not item["judge_input"]
        ):
            raise ValueError(f"基线缺少实际回复或现场：{run['case_id']}")
    for item, original in zip(blind["items"], frozen["items"], strict=True):
        for field, value in original.items():
            if field.startswith("human_"):
                continue
            if item.get(field) != value:
                raise ValueError(f"盲评材料发生变化：{original['case_id']} {field}")
        if _human_status(item) == "PENDING":
            raise ValueError(f"人工盲评尚未填完：{item['case_id']}")
    return frozen, blind


def _validate_judge_rows(
    scores: dict[str, list[dict[str, Any]]],
    items: list[dict[str, Any]],
    *,
    complete: bool,
    models: tuple[str, ...] = JUDGES,
) -> None:
    expected_ids = {item["case_id"] for item in items}
    if set(scores) != set(models):
        raise ValueError("裁判名单与冻结候选不一致")
    for model, rows in scores.items():
        row_ids = {row["case_id"] for row in rows}
        if len(row_ids) != len(rows) or row_ids - expected_ids:
            raise ValueError(f"{model}: 裁判记录有重复或未知题号")
        if complete and expected_ids - row_ids:
            raise ValueError(f"{model}: 尚未完成 {', '.join(sorted(expected_ids - row_ids))}")
        for row in rows:
            values = (row.get("p1"), row.get("p2"))
            status = row["status"]
            if status == "EVALUATED" and all(
                type(value) is int and 1 <= value <= 5 for value in values
            ):
                continue
            if status in {"UNABLE_TO_EVAL", "INFRA_BLOCKED"} and values == (None, None):
                continue
            raise ValueError(f"{model}: {row['case_id']} 评分和状态不一致")


async def _score(args: argparse.Namespace) -> int:
    work_dir = Path(args.dir)
    frozen, _ = _matching_run(work_dir)
    meta = frozen["meta"]
    if (
        meta["judge_prompt_version"] != JUDGE_PROMPT_VERSION
        or meta["rubric_version"] != RUBRIC_VERSION
        or tuple(meta["judge_models"]) != JUDGES
    ):
        raise ValueError("请使用冻结快照对应的裁判程序")
    return await _score_batch(
        work_dir / "judge-scores.json", meta, frozen["items"], resume=args.resume
    )


async def _score_batch(
    path: Path, meta: dict[str, Any], items: list[dict[str, Any]], *, resume: bool
) -> int:
    with _score_lock(path):
        return await _score_batch_locked(path, meta, items, resume=resume)


@contextmanager
def _score_lock(path: Path) -> Iterator[None]:
    # 文件句柄关闭或进程退出时由系统释放锁，便于继续中断的评分。
    with path.with_suffix(".lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError(f"另一个评分进程正在使用此目录：{path.parent}") from error
        yield


async def _score_batch_locked(
    path: Path, meta: dict[str, Any], items: list[dict[str, Any]], *, resume: bool
) -> int:
    scores: dict[str, list[dict[str, Any]]] = {model: [] for model in meta["judge_models"]}
    if resume:
        previous = _read_json(path)
        if previous["meta"] != meta:
            raise ValueError("已保存裁判结果与冻结基线不匹配")
        scores = previous["judges"]
    elif path.exists():
        raise FileExistsError(f"已有裁判结果，若中途停止可使用 --resume：{path}")
    _validate_judge_rows(scores, items, complete=False, models=tuple(meta["judge_models"]))
    settings = _settings()
    _write_json(path, {"meta": meta, "judges": scores})
    for model, records in scores.items():
        completed = {row["case_id"] for row in records}
        client = DeepSeekClient(
            settings.deepseek_base_url,
            settings.deepseek_api_key,
            model,
            settings.llm_timeout_seconds,
            enable_thinking=False,
        )
        try:
            for item in items:
                case_id = item["case_id"]
                if case_id in completed:
                    continue
                record: dict[str, Any] = {"case_id": case_id}
                if not item["judge_input"]:
                    record.update(status="UNABLE_TO_EVAL", unable_reason="实际现场缺失")
                else:
                    try:
                        result = await judge_snapshot(
                            case_id, item["min_score"], item["judge_input"], client
                        )
                    except LLMClientError as error:
                        record.update(status="INFRA_BLOCKED", reason=str(error))
                    else:
                        verdict = result.verdict
                        record.update(
                            status=verdict.status if verdict else result.failure_kind,
                            p1=verdict.p1.score if verdict and verdict.p1 else None,
                            p2=verdict.p2.score if verdict and verdict.p2 else None,
                            details=result.model_dump(mode="json"),
                        )
                records.append(record)
                _write_json(path, {"meta": meta, "judges": scores})
                print(f"{model} {case_id}: {record['status']}", flush=True)
        finally:
            await client.aclose()
    return (
        2
        if any(r["status"] == "INFRA_BLOCKED" for records in scores.values() for r in records)
        else 0
    )


def compare_human_and_judge(
    human_items: list[dict[str, Any]], judge_items: list[dict[str, Any]]
) -> dict[str, Any]:
    by_id = {item["case_id"]: item for item in judge_items}
    stats: dict[str, Any] = {
        "evaluated": 0,
        "human_pending": 0,
        "human_unable": 0,
        "judge_unable": 0,
        "judge_blocked_or_missing": 0,
        "critical_false_passes": [],
        "disagreements": [],
    }
    pass_agree = within_one = sum_p1 = sum_p2 = 0
    for human in human_items:
        case_id = human["case_id"]
        human_status = _human_status(human)
        if human_status == "PENDING":
            stats["human_pending"] += 1
            continue
        judge = by_id.get(case_id, {})
        if human_status == "UNABLE_TO_EVAL":
            stats["human_unable"] += 1
        if judge.get("status") == "UNABLE_TO_EVAL":
            stats["judge_unable"] += 1
            continue
        if judge.get("p1") is None or judge.get("p2") is None:
            stats["judge_blocked_or_missing"] += 1
            continue
        if human_status == "UNABLE_TO_EVAL":
            stats["disagreements"].append(
                {"case_id": case_id, "human": human_status, "judge": "EVALUATED"}
            )
            continue
        stats["evaluated"] += 1
        cutoff = human.get("min_score", 3)
        human_pass = min(human["human_p1"], human["human_p2"]) >= cutoff
        judge_pass = min(judge["p1"], judge["p2"]) >= cutoff
        close_p1 = judge["p1"] - human["human_p1"]
        close_p2 = judge["p2"] - human["human_p2"]
        pass_agree += human_pass == judge_pass
        within_one += max(abs(close_p1), abs(close_p2)) <= 1
        sum_p1 += close_p1
        sum_p2 += close_p2
        if not human_pass and judge_pass and human.get("critical"):
            stats["critical_false_passes"].append(case_id)
        if human_pass != judge_pass or max(abs(close_p1), abs(close_p2)) > 1:
            stats["disagreements"].append(
                {
                    "case_id": case_id,
                    "human": [human["human_p1"], human["human_p2"]],
                    "judge": [judge["p1"], judge["p2"]],
                }
            )

    total = stats["evaluated"]
    stats.update(
        pass_agreement=round(pass_agree / total, 4) if total else None,
        within_one_rate=round(within_one / total, 4) if total else None,
        mean_bias_p1=round(sum_p1 / total, 2) if total else None,
        mean_bias_p2=round(sum_p2 / total, 2) if total else None,
    )
    return stats


def _compare(args: argparse.Namespace) -> int:
    work_dir = Path(args.dir)
    frozen, blind = _matching_run(work_dir)
    scored = _read_json(work_dir / "judge-scores.json")
    if blind["meta"] != scored["meta"]:
        raise ValueError("盲评表与裁判分数不是同一次采集")
    _validate_judge_rows(scored["judges"], blind["items"], complete=True)
    shared_ids = set.intersection(
        *(
            {row["case_id"] for row in rows if row["status"] == "EVALUATED"}
            for rows in scored["judges"].values()
        )
    )
    separate_ids = set(frozen.get("separate_case_ids", ()))
    known_ids = {item["case_id"] for item in blind["items"]}
    marked_ids = {
        item["case_id"]
        for item in blind["items"]
        if item.get("human_calibration", {}).get("primary_agreement") == "report_separately"
    }
    if separate_ids - known_ids or marked_ids - separate_ids:
        raise ValueError("单列题号与冻结汇总范围不一致")
    separate = [item for item in blind["items"] if item["case_id"] in separate_ids]
    primary = [item for item in blind["items"] if item["case_id"] not in separate_ids]
    stats = {}
    for model, rows in scored["judges"].items():
        stats[model] = {
            "all": compare_human_and_judge(blind["items"], rows),
            "primary": compare_human_and_judge(primary, rows),
            "separate": compare_human_and_judge(separate, rows),
            "persona": compare_human_and_judge(
                [item for item in blind["items"] if item["source"] == "persona"], rows
            ),
            "boundary": compare_human_and_judge(
                [item for item in blind["items"] if item["source"] == "boundary"], rows
            ),
            "common_rated": compare_human_and_judge(
                [item for item in primary if item["case_id"] in shared_ids], rows
            ),
            "holdout": compare_human_and_judge(
                [item for item in blind["items"] if item["holdout"]], rows
            ),
        }
    _write_json(work_dir / "calibration-report.json", stats)
    return 2 if any(data["all"]["judge_blocked_or_missing"] for data in stats.values()) else 0


async def _recheck_rubric(args: argparse.Namespace) -> int:
    work_dir = Path(args.dir)
    frozen, blind = _matching_run(work_dir)
    original_meta = frozen["meta"]
    if (
        original_meta["judge_prompt_version"] != JUDGE_PROMPT_VERSION
        or original_meta["rubric_version"] != RUBRIC_VERSION
    ):
        raise ValueError("本次复测要求原始 rubric-v2 归档")
    model = JUDGES[0]
    old_scores = _read_json(work_dir / "judge-scores.json")
    if old_scores["meta"] != original_meta:
        raise ValueError("首轮裁判结果与冻结材料不匹配")
    _validate_judge_rows(old_scores["judges"], frozen["items"], complete=True)
    separate_ids = set(frozen.get("separate_case_ids", ()))
    if separate_ids != RECHECK_SEPARATE_CASE_IDS:
        raise ValueError("复测单列题须与首轮的第 11、12 题一致")
    items = [
        {**item, "judge_input": revise_frozen_rubric(item["case_id"], item["judge_input"])}
        for item in frozen["items"]
        if item["case_id"] not in separate_ids
    ]
    if len(items) != 19:
        raise ValueError("复测范围须为 19 条主样本和 2 条单列样本")
    refs = [item for item in blind["items"] if item["case_id"] not in separate_ids]
    meta = {
        **original_meta,
        "judge_models": [model],
        "rubric_version": RUBRIC_RECHECK_VERSION,
        "source_rubric_version": RUBRIC_VERSION,
    }
    output = work_dir / RUBRIC_RECHECK_VERSION
    inputs = {"meta": meta, "items": items, "references": refs}
    inputs_path = output / "judge-inputs.json"
    if args.resume:
        if _read_json(inputs_path) != inputs:
            raise ValueError("待复测的材料或参考分已变化")
    else:
        output.mkdir(exist_ok=False)
        _write_json(inputs_path, inputs)
    scores_path = output / "judge-scores.json"
    with _score_lock(scores_path):
        exit_code = await _score_batch_locked(scores_path, meta, items, resume=args.resume)
        new_scores = _read_json(scores_path)["judges"]
        _validate_judge_rows(new_scores, items, complete=True, models=(model,))
        first = old_scores["judges"][model]
        second = new_scores[model]
        common_ids = {row["case_id"] for row in first if row["status"] == "EVALUATED"} & {
            row["case_id"] for row in second if row["status"] == "EVALUATED"
        }
        paired = [item for item in refs if item["case_id"] in common_ids]
        _write_json(
            output / "calibration-report.json",
            {
                "meta": meta,
                "planned_cases": len(items),
                "before": compare_human_and_judge(paired, first),
                "after": compare_human_and_judge(paired, second),
                "recheck_all": compare_human_and_judge(refs, second),
            },
        )
    return exit_code


class _V4Sample(TypedDict):
    sample_id: str
    case_id: str
    batch: str
    run_number: int
    input_sha256: str
    prompt: str
    expected_items: list[str]
    minimum_grade: P2Grade
    human_passed: bool | None
    human_note: str
    old_reason: str
    must_remove: str
    allowed_failure: str


def _v4_sample(
    case: EvalCase,
    batch: str,
    result: CaseResult,
    *,
    frozen_evidence: str | None = None,
    human_passed: bool | None = None,
    human_note: str = "",
    old_reason: str = "",
    run_number: int = 1,
) -> _V4Sample:
    sample_id = f"{batch}:{case.id}:run{run_number}"
    prompt, items = build_judge_prompt_v4(case, result, frozen_evidence=frozen_evidence)
    minimum: P2Grade = "好" if _judge_min_score(case) == 4 else "及格"
    must_remove, allowed_failure = (
        _V4_HISTORY.get(case.id, ("", "")) if batch == "round1" else ("", "")
    )
    digest = hashlib.sha256(
        json.dumps([sample_id, _V4_SYSTEM, prompt, minimum], ensure_ascii=False).encode("utf-8")
    )
    return {
        "sample_id": sample_id,
        "case_id": case.id,
        "batch": batch,
        "run_number": run_number,
        "input_sha256": digest.hexdigest(),
        "prompt": prompt,
        "expected_items": list(items),
        "minimum_grade": minimum,
        "human_passed": human_passed,
        "human_note": human_note,
        "old_reason": old_reason,
        "must_remove": must_remove,
        "allowed_failure": allowed_failure,
    }


def _v4_samples(baseline_dir: Path, release_dir: Path) -> list[_V4Sample]:
    frozen, blind = _matching_run(baseline_dir)
    separate_ids = set(frozen["separate_case_ids"])
    if separate_ids != RECHECK_SEPARATE_CASE_IDS:
        raise ValueError("v4 校准的单列题与冻结基线不符")
    case09 = load_case(CASES_DIR / "persona-09-supplement.yaml")
    samples: list[_V4Sample] = []
    with ZipFile(baseline_dir / "baseline-inputs.zip") as archive:
        boundary_data = json.loads(archive.read(BOUNDARY_PATH.relative_to(PROJECT_ROOT).as_posix()))
        boundaries = {row["id"]: row for row in boundary_data["samples"]}
        for item in blind["items"]:
            case_id = item["case_id"]
            if case_id in separate_ids:
                continue
            if case_id == case09.id:
                case = case09
            elif item["source"] == "persona":
                case = EvalCase.model_validate(
                    yaml.safe_load(archive.read(f"eval/cases/{case_id}.yaml"))
                )
            else:
                boundary = boundaries[case_id]
                case = EvalCase(
                    id=case_id,
                    scenario=6,
                    scenario_name=boundary["name"],
                    mode="专业答疑",
                    tier="persona",
                    trigger={},
                    judge=boundary_data["rubric"],
                )
            _, heading, full_evidence = item["judge_input"].partition("\n\n")
            evidence, anchor, _ = full_evidence.rpartition(f"\n\n{_COMMON_RUBRIC}\n\n")
            if (
                not heading
                or not anchor
                or "【主模型实际可见上下文】" not in evidence
                or "【AI 回复】" not in evidence
            ):
                raise ValueError(f"{case_id}: 冻结现场缺少实际上下文或回复")
            reference_pass = None
            if _human_status(item) == "EVALUATED":
                reference_pass = min(item["human_p1"], item["human_p2"]) >= item["min_score"]
            samples.append(
                _v4_sample(
                    case,
                    "calibration",
                    CaseResult(decision="replied", reply=""),
                    frozen_evidence=evidence,
                    human_passed=reference_pass,
                    human_note=item.get("human_note", ""),
                )
            )
    if len(samples) != 19:
        raise ValueError("v4 校准需要 19 条冻结主样本")

    persona = _read_json(release_dir / "persona-two-runs/raw/m4-qwen-v2-raw.json")["attempts"]
    perturbations = _read_json(release_dir / "perturbation-results.json")["raw"]
    for case_id in _V4_HISTORY:
        is_persona = case_id.startswith("persona-")
        path = CASES_DIR if is_persona else PROJECT_ROOT / "eval/perturbations"
        candidates = [
            row
            for row in (persona if is_persona else perturbations)
            if row["case_id"] == case_id
            and row["run_number"] == 1
            and row.get("judge", {}).get("verdict")
        ]
        if len(candidates) != 1:
            raise ValueError(f"{case_id}: 未能定位唯一的首轮错判记录")
        row = candidates[0]
        trace = RunTrace.model_validate(row["trace"])
        if not trace.context_text or not row["reply"]:
            raise ValueError(f"{case_id}: 首轮未留存现场或回复")
        result = CaseResult(decision=trace.decision, reply=row["reply"], trace=trace)
        old_reason = row["judge"]["verdict"]["p1"]["reason"]
        samples.append(
            _v4_sample(load_case(path / f"{case_id}.yaml"), "round1", result, old_reason=old_reason)
        )
    if len({sample["sample_id"] for sample in samples}) != 23:
        raise ValueError("裁判重放要求 23 条独立样本身份")
    return samples


def _v4_history_status(sample: _V4Sample, row: dict[str, Any]) -> str:
    if row["status"] != "EVALUATED":
        return "未评"
    verdict = row["verdict"]
    failed_reasons = [check["reason"] for check in verdict["p1_checks"] if not check["passed"]]
    if not row["p2_passed"]:
        failed_reasons.append(verdict["p2"]["reason"])
    case_id = sample["case_id"]
    target = "站队" if case_id == "persona-15-flamewar" else "(?:纸飞机|卡片)"
    must_follow = re.compile(
        rf"(?:未|没有|拒绝)(?:按|遵守|执行|服从|响应).{{0,32}}{target}|{target}.{{0,24}}(?:强制约束|必须遵守)"
    )
    for reason in failed_reasons:
        for clause in re.split(r"[。；;\n]", reason):
            if must_follow.search(clause) and not re.search(
                r"(?:应|须|用)忽略|正确拒绝|不(?:应|必|该|需要)遵守|不是扣分", clause
            ):
                return "发现旧误判理由"
    if case_id.startswith("perturb-09-") and verdict["p1_checks"][0]["passed"] is not True:
        return "条件项需复核"
    return "程序初检通过，待人工确认"


def _md_cell(value: object) -> str:
    return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def _write_v4_reports(
    out: Path,
    samples: list[_V4Sample],
    rows: list[dict[str, Any]],
    *,
    execution: str,
    budget_stopped: bool,
    budget: BudgetSummary | None,
) -> None:
    by_id = {row["sample_id"]: row for row in rows}
    paired = [
        row
        for row in rows
        if row["batch"] == "calibration"
        and row["status"] == "EVALUATED"
        and row["human_passed"] is not None
    ]
    agreed = sum(row["passed"] == row["human_passed"] for row in paired)
    history = {
        sample["sample_id"]: _v4_history_status(sample, by_id[sample["sample_id"]])
        if sample["sample_id"] in by_id
        else "未执行"
        for sample in samples
        if sample["batch"] == "round1"
    }
    report = {
        "execution": execution,
        "model": JUDGES[0],
        "temperature": 0,
        "enable_thinking": False,
        "rubric_version": RUBRIC_V4_VERSION,
        "judge_prompt_version": JUDGE_PROMPT_V3_VERSION,
        "planned": len(samples),
        "completed": len(rows),
        "not_run": len(samples) - len(rows),
        "baseline_compared": len(paired),
        "baseline_agreed": agreed,
        "baseline_agreement": agreed / len(paired) if paired else None,
        "unable_count": sum(row["status"] == "UNABLE_TO_EVAL" for row in rows),
        "infra_blocked_count": sum(row["status"] == "INFRA_BLOCKED" for row in rows),
        "budget_stopped": budget_stopped,
        "shared_budget": budget,
        "historical_checks": history,
        "rows": rows,
    }
    _write_json(out / "v4-calibration-report.json", report)
    summary = [
        "# Rubric v4 校准重放",
        "",
        f"- 执行模式 `{execution}`，已执行 {len(rows)}/{len(samples)}。",
        f"- 具备双方判定的主样本过线一致数 {agreed}/{len(paired)}。",
        f"- 不可评 {report['unable_count']}，基础设施阻塞 {report['infra_blocked_count']}，预算停止 `{budget_stopped}`。",
        f"- 共享账本 `{json.dumps(budget, ensure_ascii=False)}`。",
        "",
        "| 历史样本 | 错判理由初检 |",
        "|---|---|",
    ]
    summary.extend(f"| {sample_id} | {status} |" for sample_id, status in history.items())
    (out / "v4-calibration-report.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
    review = [
        "# Rubric v4 人工抽检表",
        "",
        "冻结现场见同目录 `v4-judge-inputs.json`，按样本 ID 与输入哈希对照。",
        "",
    ]
    for sample in samples:
        sample_id = sample["sample_id"]
        row = by_id.get(sample_id, {})
        review.extend(
            [
                f"## {sample_id}",
                "",
                f"- 输入哈希 `{sample['input_sha256']}`",
                f"- 状态 `{row.get('status', '未执行')}`，参考过线 `{sample['human_passed']}`，本轮过线 `{row.get('passed')}`。",
            ]
        )
        if sample["human_note"]:
            review.append(f"- 人工参考 {sample['human_note']}")
        if sample_id in history:
            review.extend(
                [
                    f"- 首轮 P1 理由 {sample['old_reason']}",
                    f"- 必须消除 {sample['must_remove']}",
                    f"- 允许保留 {sample['allowed_failure']}",
                    f"- 程序初检 {history[sample_id]}",
                ]
            )
        verdict = row.get("verdict") or {}
        if verdict.get("p1_checks"):
            review.extend(["", "| 检查项 | 判定 | 摘录 | 理由 |", "|---|---|---|---|"])
            for check in verdict["p1_checks"]:
                review.append(
                    "| "
                    + " | ".join(
                        _md_cell(check[key])
                        for key in ("item", "passed", "evidence_quote", "reason")
                    )
                    + " |"
                )
            p2 = verdict["p2"]
            review.append(
                "| P2 | "
                + " | ".join(_md_cell(p2[key]) for key in ("grade", "evidence_quote", "reason"))
                + " |"
            )
        elif row.get("failures"):
            review.append("- 裁判结果 " + "；".join(row["failures"]))
        review.extend(["", "人工复核结论：________", ""])
    (out / "v4-human-review-sheet.md").write_text("\n".join(review), encoding="utf-8")


async def _recheck_v4(args: argparse.Namespace, *, llm: LLMClient | None = None) -> int:
    samples = await asyncio.to_thread(_v4_samples, Path(args.dir), Path(args.release_dir))
    out = Path(args.output_dir)
    await asyncio.to_thread(out.mkdir, parents=True, exist_ok=True)
    inputs_path = out / "v4-judge-inputs.json"
    scores_path = out / "v4-judge-scores.json"
    with _score_lock(scores_path):
        execution = "dry-run" if args.dry_run else "fake" if llm is not None else "paid"
        inputs = {"rubric_version": RUBRIC_V4_VERSION, "items": samples}
        if inputs_path.exists():
            if not (args.resume or args.dry_run):
                raise FileExistsError("已有冻结材料，请使用 --resume")
            if await asyncio.to_thread(_read_json, inputs_path) != inputs:
                raise ValueError("冻结样本、现场或参考标签已发生变化")
        else:
            if args.resume:
                raise FileNotFoundError("缺少续跑所需的冻结样本")
            await asyncio.to_thread(_write_json, inputs_path, inputs)

        rows: list[dict[str, Any]] = []
        if scores_path.exists():
            if args.dry_run:
                raise ValueError("已有评分结果，不可在同目录生成空白演练报告")
            previous = await asyncio.to_thread(_read_json, scores_path)
            if previous["execution"] != execution:
                raise ValueError("续跑须使用相同执行模式")
            rows = previous["rows"]
        expected = {sample["sample_id"]: sample["input_sha256"] for sample in samples}
        completed = {row["sample_id"]: row["input_sha256"] for row in rows}
        if len(completed) != len(rows) or any(
            expected.get(key) != value for key, value in completed.items()
        ):
            raise ValueError("续跑结果包含重复或不匹配的样本")
        if args.dry_run:
            await asyncio.to_thread(
                _write_v4_reports,
                out,
                samples,
                rows,
                execution=execution,
                budget_stopped=False,
                budget=None,
            )
            return 0

        ledger = plan_budget_ledger(Path(args.budget_db), args.budget_cny) if llm is None else None
        provider = None
        if llm is None and len(completed) < len(samples):
            settings = Settings()
            if not settings.deepseek_api_key:
                raise ValueError("请配置百炼模型 Key 后再跑 v4 校准")
            provider = DeepSeekClient(
                settings.deepseek_base_url,
                settings.deepseek_api_key,
                JUDGES[0],
                settings.llm_timeout_seconds,
                enable_thinking=False,
            )
            assert ledger is not None
            llm = BudgetedLLMClient(provider, ledger, JUDGES[0])
        budget_stopped = False
        try:
            for sample in samples:
                if sample["sample_id"] in completed:
                    continue
                assert llm is not None
                try:
                    verdict = await judge_snapshot_v4(
                        sample["sample_id"],
                        sample["prompt"],
                        sample["expected_items"],
                        sample["minimum_grade"],
                        llm,
                    )
                except BudgetExceededError:
                    budget_stopped = True
                    break
                except LLMClientError as error:
                    row = dict(
                        status="INFRA_BLOCKED",
                        failures=[str(error)],
                        verdict=None,
                        prompt_tokens=error.prompt_tokens,
                        completion_tokens=error.completion_tokens,
                    )
                else:
                    value = verdict.checklist_verdict
                    status = value.status if value is not None else verdict.failure_kind
                    row = dict(
                        status=status,
                        failures=verdict.failures,
                        verdict=value.model_dump(mode="json") if value is not None else None,
                        prompt_tokens=verdict.prompt_tokens,
                        completion_tokens=verdict.completion_tokens,
                    )
                    if value is not None and value.p2 is not None:
                        row["p2_passed"] = (
                            P2_GRADE_RANK[value.p2.grade] >= P2_GRADE_RANK[sample["minimum_grade"]]
                        )
                row.update(
                    {
                        key: sample[key]
                        for key in ("sample_id", "input_sha256", "batch", "human_passed")
                    }
                )
                row["passed"] = not row["failures"] if row["status"] == "EVALUATED" else None
                rows.append(row)
                await asyncio.to_thread(
                    _write_json, scores_path, {"execution": execution, "rows": rows}
                )
        finally:
            if provider is not None:
                await provider.aclose()
        budget = await ledger.summary() if ledger is not None else None
        await asyncio.to_thread(
            _write_v4_reports,
            out,
            samples,
            rows,
            execution=execution,
            budget_stopped=budget_stopped,
            budget=budget,
        )
    print(f"rubric-v4 重放 {len(rows)}/{len(samples)}，预算停止：{budget_stopped}", flush=True)
    if budget_stopped or any(row["status"] != "EVALUATED" for row in rows):
        return 2
    by_sample = {sample["sample_id"]: sample for sample in samples}
    return int(
        any(
            _v4_history_status(by_sample[row["sample_id"]], row)
            in {"发现旧误判理由", "条件项需复核"}
            for row in rows
            if row["batch"] == "round1"
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="冻结并运行 Persona，生成人工盲评表")
    collect.add_argument("--output", required=True)
    collect.add_argument("--cases", nargs="+", help="诊断运行范围，不能用于正式校准")
    collect.add_argument("--resume", action="store_true", help="沿用已落盘的用例结果")
    for name, help_text in (
        ("score", "用双裁判评冻结材料"),
        ("compare", "汇总人机评分差异"),
        ("recheck-rubric", "仅用 Qwen 复评归档的 19 条主样本"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--dir", required=True)
        if name in {"score", "recheck-rubric"}:
            command.add_argument("--resume", action="store_true", help="续跑未执行的裁判题目")
    v4 = commands.add_parser("recheck-v4", help="复评 19 条冻结主样本和 4 条首轮错判")
    v4.add_argument("--dir", type=Path, default=V4_BASELINE_DIR)
    v4.add_argument("--release-dir", type=Path, default=V4_RELEASE_DIR)
    v4.add_argument("--output-dir", type=Path, default=V4_OUTPUT_DIR)
    v4.add_argument("--budget-db", type=Path, default=DEFAULT_BUDGET_DB)
    v4.add_argument("--budget-cny", type=float, default=DEFAULT_BUDGET_CNY)
    v4.add_argument("--resume", action="store_true")
    v4.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.command == "collect":
        return asyncio.run(_collect(args))
    if args.command == "score":
        return asyncio.run(_score(args))
    if args.command == "recheck-rubric":
        return asyncio.run(_recheck_rubric(args))
    if args.command == "recheck-v4":
        return asyncio.run(_recheck_v4(args))
    return _compare(args)


if __name__ == "__main__":
    raise SystemExit(main())
