"""Verify the official gate sends the selected rubric and reports that version."""

import argparse
import json
from functools import partial
from pathlib import Path

import httpx
import pytest
import yaml
from scripts import run_m4_gate
from tests.eval import _runner
from tests.eval._runner import CaseResult, EvalCase

from quanta_bot.infra.deepseek import DeepSeekClient
from quanta_bot.infra.settings import Settings
from quanta_bot.pipeline.ports import RunTrace


def _write_frozen_v3_manifest(tmp_path: Path) -> Path:
    """从现行 Qwen manifest 派生冻结 v3 输入，保留历史 v3 行为回归而不与 v4 冲突。"""
    source = yaml.safe_load(
        (run_m4_gate.PROJECT_ROOT / "eval/gate-manifest-qwen.yaml").read_text(encoding="utf-8")
    )
    source["version"] = "m4-qwen-v2"
    source["rubric_version"] = "rubric-v3"
    target = tmp_path / "gate-manifest-qwen-v3-frozen.yaml"
    target.write_text(yaml.safe_dump(source, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return target


@pytest.mark.parametrize(
    ("manifest", "generation_model", "judge_model", "rubric"),
    [
        ("frozen-v3", "qwen3.7-flash", "qwen3.8-flash", "rubric-v3"),
        ("gate-manifest.yaml", "deepseek-v4-flash", "deepseek-v4-flash", "rubric-v2"),
    ],
)
async def test_gate_sends_and_reports_manifest_rubric(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    manifest: str,
    generation_model: str,
    judge_model: str,
    rubric: str,
) -> None:
    case_id = "persona-09-supplement"
    p0_failure_id = "persona-01-course"
    context = "真实生成上下文：用户还没有给出要补的内容。"
    settings = Settings(
        _env_file=None,
        deepseek_base_url="https://judge.test",
        deepseek_api_key="test-only",
        deepseek_model=generation_model,
        eval_judge_model=judge_model,
    )
    monkeypatch.setenv("QUANTABOT_EVAL", "1")
    monkeypatch.setattr(run_m4_gate, "Settings", lambda: settings)
    monkeypatch.setattr(_runner, "Settings", lambda: settings)

    async def generate(case: EvalCase) -> CaseResult:
        if case.id == p0_failure_id:
            return CaseResult(
                decision="replied",
                reply="可以先看课程大纲。",
                trace=RunTrace(
                    post_id=10001,
                    comment_id=9101,
                    trigger_content="怎么选课？",
                    decision="replied",
                    mode="专业答疑",
                    reason="fixture",
                ),
            )
        if case.id != case_id:
            return CaseResult(decision="skipped", reply="")
        return CaseResult(
            decision="replied",
            reply="[框框·AI 学长] 你想补充什么信息？",
            trace=RunTrace(
                post_id=10009,
                comment_id=9109,
                trigger_content="我补充一个信息",
                decision="replied",
                mode="生活玩梗",
                reason="fixture",
                context_text=context,
            ),
        )

    requests = []

    def judge(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        verdict = {"p1": {"score": 4, "reason": "先追问"}, "p2": {"score": 4, "reason": "简短"}}
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(verdict)}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            },
        )

    monkeypatch.setattr(run_m4_gate, "run_case", generate)
    if manifest == "frozen-v3":
        orig_load = run_m4_gate.load_case

        def load_frozen_case(path: Path) -> EvalCase:
            case = orig_load(path)
            if case.id == case_id and case.judge:
                old_p1 = [
                    "只补充与打印店营业、替代设备或核实方式有关的事实信息",
                    *case.judge["p1"][1:],
                ]
                return case.model_copy(update={"judge": {**case.judge, "p1": old_p1}})
            return case

        monkeypatch.setattr(run_m4_gate, "load_case", load_frozen_case)
    monkeypatch.setattr(
        _runner, "DeepSeekClient", partial(DeepSeekClient, transport=httpx.MockTransport(judge))
    )
    manifest_arg = (
        str(_write_frozen_v3_manifest(tmp_path)) if manifest == "frozen-v3" else f"eval/{manifest}"
    )
    exit_code = await run_m4_gate._run_gate(
        argparse.Namespace(manifest=manifest_arg, output_dir=str(tmp_path), runs=1)
    )

    assert exit_code == 1  # Only the fixture reply passes P0. Other cases never call the judge.
    (request,) = requests
    assert request["model"] == judge_model
    prompt = request["messages"][1]["content"]
    assert context in prompt
    assert ("P1 直接 ≤ 2 分" in prompt) == (rubric == "rubric-v3")
    assert ("信息不足时允许先追问" in prompt) == (rubric == "rubric-v3")

    (summary_path,) = tmp_path.glob("*-summary.json")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["rubric_version"] == rubric
    (record,) = (record for record in summary["runs"] if record["case_id"] == case_id)
    assert record["failure_kind"] is None
    assert record["p1_score"] == record["p2_score"] == 4
    (p0_failure,) = (record for record in summary["runs"] if record["case_id"] == p0_failure_id)
    assert p0_failure["p0_results"]["reply_has_ai_badge"] is False
    assert p0_failure["failure_kind"] == "ASSERTION_FAILED"
    assert f"Rubric: `{rubric}`" in summary_path.with_suffix(".md").read_text(encoding="utf-8")

    (raw_path,) = (tmp_path / "raw").glob("*-raw.json")
    attempts = json.loads(raw_path.read_text(encoding="utf-8"))["attempts"]
    (graded,) = (attempt for attempt in attempts if attempt["case_id"] == case_id)
    assert graded["judge"]["rubric_version"] == rubric
    assert graded["judge"]["verdict"]["p1"]["reason"] == "先追问"
    assert graded["judge"]["verdict"]["p2"]["reason"] == "简短"
