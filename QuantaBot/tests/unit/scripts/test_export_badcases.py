"""Export sanitized candidates and replay with the real local FakeLLM runner."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml
from scripts import export_badcases as exporter
from tests.eval._runner import EvalCase, run_case, verify_case

from quanta_bot.infra.eval_langfuse import is_bad_score


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("p1_score", 3, True),
        ("p1_score", 4, False),
        ("l2_doc_recall", 0.94, True),
        ("l3_term_retention", 0.90, False),
        ("secret_leak", 1, True),
        ("secret_leak", 0, False),
        ("case_pass", False, True),
        ("e2e_pass", 1, False),
        ("p2_grade", "D", True),
        ("p2_grade", "B", False),
        ("p2_grade", None, False),
        ("other", -100, False),
    ],
)
def test_score_direction_is_explicit(name, value, expected):
    assert is_bad_score(name, value) is expected


@pytest.mark.asyncio
async def test_exported_comments_and_posts_replay(tmp_path, capsys):
    rows = [
        {
            "trace_id": "a" * 32,
            "id": "first",
            "name": "pipeline.run",
            "latency": 15.125,
            "input": "RAW_USER",
            "output": "RAW_REPLY",
            "metadata": {"mode": "answer", "entry_kind": "comment", "decision": "replied"},
        },
        {
            "trace_id": "b" * 32,
            "id": "second",
            "name": "pipeline.run",
            "latency": 0.4,
            "metadata": {"mode": "answer", "entry_kind": "post", "decision": "skipped_no_evidence"},
        },
        {
            "trace_id": "c" * 32,
            "id": "third",
            "name": "pipeline.run",
            "latency": 20,
            "metadata": {"entry_kind": "comment", "mode": "RAW_ENUM"},
        },
        {
            "trace_id": "d" * 32,
            "id": "fourth",
            "name": "pipeline.run",
            "latency": 14.999,
            "metadata": {"entry_kind": "comment"},
        },
    ]
    client = Mock()
    client.api.observations.get_many.side_effect = [
        SimpleNamespace(data=rows[:1], meta=SimpleNamespace(cursor="next")),
        SimpleNamespace(data=rows[1:], meta=SimpleNamespace(cursor=None)),
    ]
    client.api.score_v_2.get.side_effect = [
        SimpleNamespace(
            data=[{"trace_id": "b" * 32, "name": "p2_grade", "string_value": "D", "value": 3}],
            meta=SimpleNamespace(page=1, total_pages=2),
        ),
        SimpleNamespace(data=[], meta=SimpleNamespace(page=2, total_pages=2)),
    ]
    now = datetime(2026, 12, 2, tzinfo=UTC)
    observations, scores = exporter.fetch_rows(client, start=now, end=now.replace(day=3))
    assert client.api.observations.get_many.call_args.kwargs["cursor"] == "next"
    assert client.api.score_v_2.get.call_args.kwargs["page"] == 2
    dry = exporter.export_badcases(observations, scores, output_dir=tmp_path, dry_run=True)
    print(json.dumps(dry))
    assert dry["candidates"][0]["latency_ms"] == 15125
    assert dry["skipped"] == [
        {"id": exporter.candidate_id("comment", "c" * 32), "reason": "unknown_mode"}
    ]
    assert "RAW_" not in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []

    report = exporter.export_badcases(observations, scores, output_dir=tmp_path)
    assert report["written"] == 2
    for candidate in report["candidates"]:
        path = tmp_path / f"{candidate['id']}.yaml"
        assert "RAW_" not in path.read_text(encoding="utf-8")
        case = EvalCase.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        result = await run_case(case)
        assert verify_case(case, result) == []
        assert (
            result.decision
            == {"comment": "replied", "post": "skipped_no_evidence"}[case.entry_kind]
        )
        if case.entry_kind == "post":
            assert case.post_context == {"humanReplyCount": 0, "hasMentionComment": False}
            assert "post_context" not in case.trigger

    path.write_text("existing evidence", encoding="utf-8")
    repeated = exporter.export_badcases(observations, scores, output_dir=tmp_path)
    assert repeated["written"] == 0
    assert sum(item["reason"] == "already_exists" for item in repeated["skipped"]) == 2
    assert path.read_text(encoding="utf-8") == "existing evidence"


@pytest.mark.asyncio
async def test_eval_case_low_score_and_failed_replay_and_redacted_error(tmp_path) -> None:
    """eval.case 低分在 include_eval=True 时能导出；failed 候选真回放为 failed；redact_io 脱敏原文。"""
    obs = [
        {
            "trace_id": "e" * 32,
            "id": "eval-obs",
            "name": "eval.case",
            "environment": "eval",
            "metadata": {"entry_kind": "comment", "mode": "专业答疑", "decision": "failed"},
        }
    ]
    scores = [{"trace_id": "e" * 32, "name": "l2_doc_recall", "value": 0.0}]
    res = exporter.export_badcases(obs, scores, output_dir=tmp_path, include_eval=True)
    assert res["written"] == 1
    case_path = tmp_path / f"{res['candidates'][0]['id']}.yaml"
    case = EvalCase.model_validate(yaml.safe_load(case_path.read_text(encoding="utf-8")))
    replayed = await run_case(case)
    assert replayed.decision == "failed"
    assert verify_case(case, replayed) == []
