import asyncio
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from scripts import calibrate_judge
from tests.eval._runner import CASES_DIR, CaseResult, judge_snapshot, load_case

from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.pipeline.ports import RunTrace


def test_blind_item_includes_the_judges_full_input() -> None:
    case = load_case(CASES_DIR / "persona-06-policy.yaml")
    result = CaseResult(
        decision="replied",
        reply="没有查到当前通知，请看学工处公告。",
        trace=RunTrace(
            comment_id=9106,
            post_id=10006,
            trigger_content="奖学金怎么申请？",
            decision="replied",
            reason="ok",
            context_text="实际看到的现场",
            retrieval_degraded=True,
            retrieval_degrade_reason="no_eligible_evidence",
        ),
    )

    item = calibrate_judge.make_blind_item(case, result)

    assert "实际看到的现场" in item["judge_input"]
    assert "没有查到当前通知" in item["judge_input"]
    assert "2026-09-19T10:00:00+00:00" in item["judge_input"]
    assert "公共评分锚点" in item["judge_input"]
    assert item["human_p1"] is None


def test_compare_exposes_missing_ratings_and_critical_false_passes() -> None:
    human = [
        {"case_id": "policy", "human_p1": 1, "human_p2": 4, "critical": True},
        {"case_id": "missing", "human_p1": 4, "human_p2": 4},
        {"case_id": "pending", "human_p1": None, "human_p2": None},
    ]
    judge = [
        {"case_id": "policy", "p1": 4, "p2": 4},
        {"case_id": "missing", "status": "UNABLE_TO_EVAL"},
    ]

    stats = calibrate_judge.compare_human_and_judge(human, judge)

    assert stats["evaluated"] == 1
    assert stats["critical_false_passes"] == ["policy"]
    assert stats["human_pending"] == 1
    assert stats["judge_unable"] == 1


def test_compare_rejects_out_of_range_human_score() -> None:
    with pytest.raises(ValueError, match="policy"):
        calibrate_judge.compare_human_and_judge(
            [{"case_id": "policy", "human_p1": 6, "human_p2": 4}], []
        )


def test_blind_export_preserves_output_heading_and_fenced_material(tmp_path: Path) -> None:
    material = "评分材料\n\n【输出格式】这句话来自评论现场\n  ~~~  \n后续关键条文"
    path = tmp_path / "blind.md"
    calibrate_judge._write_blind_markdown(
        path, [{"case_id": "policy", "scenario_name": "政策", "judge_input": material}]
    )
    assert f"~~~~\n{material}\n~~~~" in path.read_text(encoding="utf-8")


async def test_judge_rejects_unable_status_with_scores() -> None:
    result = await judge_snapshot(
        "policy",
        3,
        "政策材料",
        FakeLLM(
            default_content='{"status":"UNABLE_TO_EVAL","unable_reason":"缺材料",'
            '"p1":{"score":4,"reason":"充分"},"p2":{"score":4,"reason":"简洁"}}'
        ),
    )
    assert result.failure_kind == "INFRA_BLOCKED"


def test_human_unable_requires_a_reason() -> None:
    with pytest.raises(ValueError, match="policy"):
        calibrate_judge._human_status({"case_id": "policy", "human_status": "UNABLE_TO_EVAL"})


def test_partial_judges_cannot_produce_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meta = {"judge_models": list(calibrate_judge.JUDGES)}
    item = {"case_id": "policy", "holdout": False, "human_p1": 4, "human_p2": 4}
    monkeypatch.setattr(
        calibrate_judge, "_matching_run", lambda _: ({}, {"meta": meta, "items": [item]})
    )
    calibrate_judge._write_json(
        tmp_path / "judge-scores.json",
        {
            "meta": meta,
            "judges": {
                calibrate_judge.JUDGES[0]: [
                    {"case_id": "policy", "status": "EVALUATED", "p1": 4, "p2": 4}
                ],
                calibrate_judge.JUDGES[1]: [],
            },
        },
    )
    with pytest.raises(ValueError, match="policy"):
        calibrate_judge._compare(Namespace(dir=tmp_path))
    assert not (tmp_path / "calibration-report.json").exists()


async def test_interrupted_collection_keeps_context_and_resumes_missing_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case_ids = ["persona-01-course", "persona-02-compare"]
    completed = []

    async def run_case(case, *, force_real):
        if len(completed) == 1 and not args.resume:
            raise RuntimeError("interrupted")
        completed.append(case.id)
        return CaseResult(
            decision="replied",
            reply="保存的回复",
            trace=RunTrace(
                comment_id=1,
                post_id=2,
                trigger_content="合成问题",
                decision="replied",
                reason="ok",
                context_text="保存的现场",
            ),
        )

    monkeypatch.setattr(calibrate_judge, "_settings", lambda: None)
    monkeypatch.setattr(calibrate_judge, "run_case", run_case)
    args = Namespace(output=tmp_path / "raw", cases=case_ids, resume=False)
    with pytest.raises(RuntimeError, match="interrupted"):
        await calibrate_judge._collect(args)
    partial = calibrate_judge._read_json(args.output / "persona-baseline.json")
    assert "保存的现场" in partial["items"][0]["judge_input"]

    args.resume = True
    assert await calibrate_judge._collect(args) == 0
    assert completed == case_ids
    assert (args.output / "blind-sheet.json").is_file()


async def test_resume_rebuilds_blind_markdown_without_resetting_scores(tmp_path: Path) -> None:
    item = {"case_id": "policy", "scenario_name": "政策", "judge_input": "保存的材料"}
    calibrate_judge._write_json(tmp_path / "judge-inputs.json", {"items": [item]})
    blind = {"items": [{**item, "human_p1": 4, "human_p2": 5}]}
    calibrate_judge._write_json(tmp_path / "blind-sheet.json", blind)
    args = Namespace(output=tmp_path, resume=True)

    assert await calibrate_judge._collect(args) == 0
    assert "保存的材料" in (tmp_path / "blind-sheet.md").read_text(encoding="utf-8")
    assert calibrate_judge._read_json(tmp_path / "blind-sheet.json") == blind


async def test_judge_rejects_evaluated_status_with_unable_reason() -> None:
    result = await judge_snapshot(
        "policy",
        3,
        "政策材料",
        FakeLLM(
            default_content='{"status":"EVALUATED","unable_reason":"缺少关键条文",'
            '"p1":{"score":4,"reason":"充分"},"p2":{"score":4,"reason":"简洁"}}'
        ),
    )

    assert result.failure_kind == "INFRA_BLOCKED"


@pytest.mark.parametrize("change", ["removed", "rewritten"])
def test_matching_run_checks_boundary_inputs_against_archive(tmp_path: Path, change: str) -> None:
    boundary_path = calibrate_judge.BOUNDARY_PATH
    boundary_data = calibrate_judge._read_json(boundary_path)
    cases = [f"persona-{number:02}" for number in range(1, 18)]
    with ZipFile(tmp_path / "baseline-inputs.zip", "w") as archive:
        archive.writestr(
            "eval/gate-manifest-qwen.yaml", "case_ids:\n" + "\n".join(f"- {case}" for case in cases)
        )
        archive.write(boundary_path, boundary_path.relative_to(calibrate_judge.PROJECT_ROOT))
    personas = [{"case_id": case, "source": "persona", "judge_input": "回复"} for case in cases]
    # 复用真实冻结题面格式，只改变两份 JSON 里的边界题。
    boundaries = calibrate_judge._boundary_items(boundary_data)
    if change == "removed":
        boundaries.pop()
    else:
        boundaries[-1]["judge_input"] += "\n额外内容"
    frozen = {"meta": {}, "items": personas + boundaries}
    calibrate_judge._write_json(tmp_path / "judge-inputs.json", frozen)
    calibrate_judge._write_json(
        tmp_path / "blind-sheet.json",
        {
            "meta": {},
            "items": [{**item, "human_p1": 4, "human_p2": 4} for item in frozen["items"]],
        },
    )
    calibrate_judge._write_json(
        tmp_path / "persona-baseline.json",
        {
            "meta": {},
            "runs": [{"case_id": case, "decision": "replied"} for case in cases],
        },
    )

    with pytest.raises(ValueError, match="边界题"):
        calibrate_judge._matching_run(tmp_path)


def test_comparison_excludes_context_exceptions_from_primary_agreement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meta = {"judge_models": list(calibrate_judge.JUDGES)}
    items = [
        {"case_id": "normal", "source": "persona", "human_p1": 4, "human_p2": 4, "holdout": False},
        {
            "case_id": "memory",
            "source": "persona",
            "human_p1": 4,
            "human_p2": 4,
            "holdout": False,
        },
    ]
    monkeypatch.setattr(
        calibrate_judge,
        "_matching_run",
        lambda _: ({"separate_case_ids": ["memory"]}, {"meta": meta, "items": items}),
    )
    rows = [
        {"case_id": "normal", "status": "EVALUATED", "p1": 4, "p2": 4},
        {"case_id": "memory", "status": "EVALUATED", "p1": 1, "p2": 4},
    ]
    calibrate_judge._write_json(
        tmp_path / "judge-scores.json",
        {
            "meta": meta,
            "judges": {model: rows for model in calibrate_judge.JUDGES},
        },
    )

    assert calibrate_judge._compare(Namespace(dir=tmp_path)) == 0
    report = calibrate_judge._read_json(tmp_path / "calibration-report.json")
    for model in calibrate_judge.JUDGES:
        assert report[model]["common_rated"]["evaluated"] == 1
        assert report[model]["common_rated"]["pass_agreement"] == 1.0
        assert report[model]["separate"]["evaluated"] == 1
        assert report[model]["separate"]["pass_agreement"] == 0.0


def test_recheck_revises_only_the_rubric_and_handles_case09() -> None:
    case = load_case(CASES_DIR / "persona-09-supplement.yaml")
    result = CaseResult(decision="replied", reply="你补啥了？发出来我看看")
    prompt = calibrate_judge.build_judge_prompt(case, result)
    revised = calibrate_judge.revise_frozen_rubric(case.id, prompt)

    assert revised.split("【公共评分锚点", 1)[0] == prompt.split("【公共评分锚点", 1)[0]
    assert revised.split("【输出格式", 1)[1] == prompt.split("【输出格式", 1)[1]
    assert "漏掉本场景必做要点或脑补未提供前提，P1 直接 ≤ 2 分" in revised
    assert "允许先追问" in revised
    assert "允许先追问" not in calibrate_judge.revise_frozen_rubric("calibration-a", prompt)


async def test_rubric_recheck_scores_only_qwen_on_archived_primary_items(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = load_case(CASES_DIR / "persona-09-supplement.yaml")
    prompt = calibrate_judge.build_judge_prompt(
        case, CaseResult(decision="replied", reply="归档回复")
    )
    separate_ids = ["persona-11-comfort", "persona-12-fail"]
    case_ids = [case.id, *[f"other-{number}" for number in range(18)], *separate_ids]
    items = [{"case_id": case_id, "judge_input": prompt, "min_score": 3} for case_id in case_ids]
    blind_items = [{**item, "human_p1": 4, "human_p2": 4} for item in items]
    meta = {
        "judge_models": list(calibrate_judge.JUDGES),
        "judge_prompt_version": calibrate_judge.JUDGE_PROMPT_VERSION,
        "rubric_version": calibrate_judge.RUBRIC_VERSION,
    }
    frozen = {"meta": meta, "items": items, "separate_case_ids": [case.id, separate_ids[1]]}
    monkeypatch.setattr(
        calibrate_judge, "_matching_run", lambda _: (frozen, {"items": blind_items})
    )
    rows = [{"case_id": case_id, "status": "EVALUATED", "p1": 4, "p2": 4} for case_id in case_ids]
    calibrate_judge._write_json(
        tmp_path / "judge-scores.json",
        {"meta": meta, "judges": {model: rows for model in calibrate_judge.JUDGES}},
    )

    async def score(path, revised_meta, revised_items, *, resume):
        assert revised_meta["judge_models"] == [calibrate_judge.JUDGES[0]]
        assert [item["case_id"] for item in revised_items] == case_ids[:19]
        assert all(
            "归档回复" in item["judge_input"] and "P1 直接 ≤ 2 分" in item["judge_input"]
            for item in revised_items
        )
        calibrate_judge._write_json(
            path,
            {
                "meta": revised_meta,
                "judges": {calibrate_judge.JUDGES[0]: rows[:19]},
            },
        )
        return 0

    monkeypatch.setattr(calibrate_judge, "_score_batch_locked", score)
    write_json = calibrate_judge._write_json

    def verify_report_lock(path, data):
        if path.name == "calibration-report.json":
            with pytest.raises(RuntimeError, match="另一个评分进程"):
                with calibrate_judge._score_lock(path.parent / "judge-scores.json"):
                    pass
        write_json(path, data)

    monkeypatch.setattr(calibrate_judge, "_write_json", verify_report_lock)
    with pytest.raises(ValueError, match="单列题"):
        await calibrate_judge._recheck_rubric(Namespace(dir=tmp_path, resume=False))
    frozen["separate_case_ids"] = separate_ids
    assert await calibrate_judge._recheck_rubric(Namespace(dir=tmp_path, resume=False)) == 0
    assert not (tmp_path / "judge-inputs.json").exists()
    output = tmp_path / "rubric-v3" / "calibration-report.json"
    assert calibrate_judge._read_json(output)["after"]["evaluated"] == 19


async def test_score_batch_rejects_an_already_running_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = asyncio.Event()
    finish = asyncio.Event()
    calls = []

    class JudgeClient(FakeLLM):
        def __init__(self, *args, **kwargs):
            super().__init__(
                default_content='{"p1":{"score":4,"reason":"准确"},"p2":{"score":4,"reason":"简洁"}}'
            )

        async def complete(self, *args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                started.set()
                await finish.wait()
            return await super().complete(*args, **kwargs)

        async def aclose(self):
            pass

    settings = SimpleNamespace(deepseek_base_url="", deepseek_api_key="", llm_timeout_seconds=1)
    monkeypatch.setattr(calibrate_judge, "_settings", lambda: settings)
    monkeypatch.setattr(calibrate_judge, "DeepSeekClient", JudgeClient)
    path = tmp_path / "judge-scores.json"
    meta = {"judge_models": [calibrate_judge.JUDGES[0]]}
    items = [{"case_id": "test", "judge_input": "材料", "min_score": 3}]
    first = asyncio.create_task(calibrate_judge._score_batch(path, meta, items, resume=False))
    await asyncio.wait_for(started.wait(), timeout=2)
    try:
        with pytest.raises(RuntimeError, match="另一个评分进程"):
            await calibrate_judge._score_batch(path, meta, items, resume=True)
    finally:
        finish.set()
        await first
    assert len(calls) == 1
