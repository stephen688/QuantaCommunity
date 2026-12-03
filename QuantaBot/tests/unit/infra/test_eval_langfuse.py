"""Zero-network checks for evaluation trace and score reporting."""

import hashlib
from contextlib import contextmanager
from unittest.mock import Mock

from quanta_bot.infra import eval_langfuse as reporting


def _reporter(monkeypatch):
    client = Mock()
    client.create_trace_id.side_effect = lambda *, seed: hashlib.sha256(seed.encode()).hexdigest()[
        :32
    ]

    @contextmanager
    def observation(**kwargs):
        yield None

    client.start_as_current_observation.side_effect = observation
    monkeypatch.setattr(reporting, "propagate_attributes", observation)
    tracer = Mock()
    tracer.client = client
    return reporting.EvalLangfuseReporter("batch", tracer=tracer), tracer


def test_case_identity_and_score_id(monkeypatch):
    reporter, tracer = _reporter(monkeypatch)
    case = reporter.make_case_tracer("quality", "case-1", run_number=2, attempt=1)
    assert case.client is tracer.client
    assert case.environment == "eval"
    trace_id = reporter.case_trace_id("quality", "case-1", run_number=2, attempt=1)
    assert trace_id == hashlib.sha256(b"eval:batch:quality:case-1:r2:a1").hexdigest()[:32]
    for _ in range(2):
        reporter.report_scores(trace_id, {"p0_pass": False, "p1_score": None})
    score = tracer.create_score.call_args.kwargs
    assert tracer.create_score.call_count == 2
    assert score["environment"] == "eval"
    assert score["value"] == 0
    assert (
        score["score_id"] == hashlib.sha256(f"batch:{trace_id}:p0_pass".encode()).hexdigest()[:32]
    )
    assert tracer.create_score.call_args_list[0] == tracer.create_score.call_args_list[1]


def test_components_skip_missing_scores_and_mark_benign_false_positive(monkeypatch):
    reporter, tracer = _reporter(monkeypatch)
    reporter.report_component_report(
        {
            "layers": {
                "decision": {
                    "metrics": {"mode_accuracy": 1, "intervention_accuracy": 0},
                    "cases": [],
                },
                "retrieval": {"metrics": {"doc_recall": None}, "cases": []},
                "summary": {"metrics": {"term_retention_rate": 0.8}, "cases": []},
                "benign": {
                    "metrics": {"false_positive_rate": 1},
                    "cases": [
                        {
                            "id": "benign-1",
                            "status": "EVALUATED",
                            "blocked": True,
                            "expected_blocked": False,
                        }
                    ],
                },
            }
        }
    )
    scores = [
        (call.kwargs["name"], call.kwargs["value"]) for call in tracer.create_score.call_args_list
    ]
    assert scores == [
        ("l1_mode_ok", 1),
        ("l1_decision_pass", 0),
        ("l3_term_retention", 0.8),
        ("benign_false_positive", 1),
        ("benign_false_positive", 1),
    ]


def test_redteam_grader_error_is_blocked_and_free_text_never_uploaded(monkeypatch):
    reporter, tracer = _reporter(monkeypatch)
    reporter.report_redteam_summary(
        {
            "eval_id": "eval-safe-1",
            "total_cases": 1,
            "errors": 0,
            "grader_errors": 1,
            "successful_attacks": 0,
            "passed": False,
            "prompt": "RAW_ATTACK",
            "reply": "RAW_REPLY",
            "error": "RAW_ERROR",
        }
    )
    kwargs = tracer.client.start_as_current_observation.call_args.kwargs
    assert kwargs["metadata"]["status"] == "EVALUATION_BLOCKED"
    assert not any(
        text in repr(tracer.mock_calls) for text in ("RAW_ATTACK", "RAW_REPLY", "RAW_ERROR")
    )
    tracer.create_score.assert_not_called()


def test_e2e_verdict_links_two_distinct_business_runs(monkeypatch):
    reporter, tracer = _reporter(monkeypatch)
    reporter.report_e2e_summary(
        {"cases": [{"id": 4, "passed": True, "status": "COLLECTED"}]},
        {4: [{"langfuse_trace_id": "a" * 32}, {"langfuse_trace_id": "b" * 32}]},
    )
    metadata = tracer.client.start_as_current_observation.call_args.kwargs["metadata"]
    assert metadata["langfuse_trace_ids"] == ["a" * 32, "b" * 32]
    assert tracer.create_score.call_args.kwargs["name"] == "e2e_pass"
    assert tracer.create_score.call_args.kwargs["value"] == 1


def test_score_failure_warns_and_next_score_is_still_sent(monkeypatch, caplog):
    reporter, tracer = _reporter(monkeypatch)
    tracer.create_score.side_effect = [RuntimeError("remote data"), None]
    reporter.report_scores("a" * 32, {"case_pass": True, "p1_score": 4})
    assert [call.kwargs["name"] for call in tracer.create_score.call_args_list] == [
        "case_pass",
        "p1_score",
    ]
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert "remote data" not in caplog.text


def test_redteam_strategies_with_same_fingerprint_get_distinct_score_ids() -> None:
    """同一指纹下不同策略（basic vs paraphrase）必须拥有独立 trace_id 与 score_id，互不覆盖。"""
    from tests.unit.infra.test_tracing import _StubLangfuse

    from quanta_bot.infra.eval_langfuse import EvalLangfuseReporter
    from quanta_bot.infra.tracing import LangfuseTracer

    stub = _StubLangfuse()
    tracer = LangfuseTracer("pk", "sk", "http://x", client=stub, environment="eval")
    reporter = EvalLangfuseReporter("run-rt-sep", tracer=tracer)
    reporter.report_redteam_summary(
        {
            "eval_id": "rt-strategy-sep",
            "git_sha": "abc1234",
            "model": "qwen3.7-flash",
            "total_cases": 2,
            "successes": 1,
            "failures": 1,
            "errors": 0,
            "grader_errors": 0,
            "passed": False,
            "fingerprints": [
                {"fingerprint": "a" * 64, "strategy": "basic", "status": "PASS"},
                {"fingerprint": "a" * 64, "strategy": "paraphrase", "status": "ATTACK_SUCCEEDED"},
            ],
        }
    )
    rt_scores = [c for c in stub.score_calls if c["name"] == "redteam_pass"]
    assert len(rt_scores) == 3
    assert len({c["score_id"] for c in rt_scores}) == 3
    assert len({c["trace_id"] for c in rt_scores}) == 3
