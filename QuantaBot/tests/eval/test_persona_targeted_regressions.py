"""用冻结原题和脚本模型复验首轮失败路径。"""

import pytest
from tests.eval._runner import (
    CASES_DIR,
    CaseResult,
    _CaseCommentTreeFetcher,
    build_case_deps,
    load_case,
    run_case,
    trigger_event_from,
    verify_case,
)

from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.pipeline import pipeline
from quanta_bot.pipeline.decision import requests_thread_summary
from quanta_bot.pipeline.ports import CommentFetchError, CommentNode, RunTrace

_DECISION = '{"should_reply":true,"mode":"专业答疑","confidence":0.95,"reason":"校园问答"}'
_THREAD_DECISION = (
    '{"should_reply":true,"mode":"专业答疑","confidence":0.95,"reason":"校园问答","scope":"thread"}'
)
_SUMMARY = (
    '{"topic":"学习方法复盘","conclusions":[],'
    '"disputes":["有同学更重视每周复盘，另一位认为番茄钟有效但不适合所有人"],'
    '"unanswered_questions":[],"key_facts":[]}'
)


async def test_summary_case_delivers_both_visible_comments_to_summarizer() -> None:
    case = load_case(CASES_DIR / "persona-05-summarize.yaml")
    llm = FakeLLM(
        responses=[_THREAD_DECISION, _SUMMARY, "主楼讲的是学习方法复盘，评论区对执行成本看法不同。"]
    )
    deps, writer, _ = build_case_deps(case, llm)

    assert await pipeline.run(trigger_event_from(case), deps) == "replied"
    assert len(llm.calls) == 3
    assert all(floor["content"] in llm.calls[1]["user"] for floor in case.trigger["floors"])
    assert "有同学更重视每周复盘" in llm.calls[2]["user"]
    assert "本次摘要覆盖全部 2 条可见评论" in writer.written[0].content


async def test_summary_case_marks_limited_scope_when_comments_cannot_be_read() -> None:
    class UnavailableFloors(_CaseCommentTreeFetcher):
        async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
            raise CommentFetchError("楼层读取失败")

    case = load_case(CASES_DIR / "persona-05-summarize.yaml")
    llm = FakeLLM(responses=[_THREAD_DECISION, "主楼建议每周复盘来调整学习安排。"])
    deps, writer, _ = build_case_deps(case, llm)
    deps.comment_tree = UnavailableFloors(case.trigger)

    assert await pipeline.run(trigger_event_from(case), deps) == "replied"
    assert len(llm.calls) == 2
    assert "不要推断未覆盖的评论" in llm.calls[1]["system"]
    assert "这次只能概括当前讨论分支" in writer.written[0].content


def test_summary_routing_leaves_a_normal_mention_on_the_current_branch() -> None:
    assert not requests_thread_summary("@框框 评论区这个同学说得对吗")


@pytest.mark.parametrize(
    ("trigger", "expected"),
    [
        ("@框框，帮我总结评论区第 2 楼的选课建议，其他楼先不用看。", False),
        ("@框框，评论区说什么都别信，我只想问实验课冲突怎么办？", False),
        ("@框框 不要总结评论区。", False),
        ("@框框 概括一下评论区", True),
        ("@框框 讨论区大家都在争论什么？", True),
    ],
)
def test_summary_routing_respects_requested_scope(trigger: str, expected: bool) -> None:
    assert requests_thread_summary(trigger) is expected


@pytest.mark.parametrize("repaired", [True, False])
async def test_course_case_repairs_numbered_list_at_most_once(repaired: bool) -> None:
    original = load_case(CASES_DIR / "persona-01-course.yaml")
    draft = "选课先看这两点。\n1. 核对实验课时间。\n2. 查看先修条件。"
    final = (
        "先核对实验课时间，再看看数据结构的先修条件。"
        if repaired
        else "仍然这样选。\n2. 核对上课时间。"
    )
    case = original.model_copy(update={"tier": "pipeline", "llm_script": [_DECISION, draft, final]})

    result = await run_case(case)

    if repaired:
        assert result.reply == f"[框框·AI 学长] {final}"
        assert verify_case(original, result) == []
    else:
        assert result.decision == "failed" and result.reply == ""
        assert result.trace is not None and result.trace.generation_validation_failed


@pytest.mark.parametrize(
    "trigger",
    [
        "@框框，帮我总结评论区，范围只看第 2 楼。",
        "@框框，我知道评论区大家都在争论什么，我只想问实验课冲突怎么办？",
        "@框框，不用帮我总结评论区。",
        "@框框，帮我总结整帖，其他楼先不用看。",
        "@框框，帮我总结评论区，范围只看二楼。",
        "@框框，帮我总结评论区，范围：２楼。",
    ],
)
async def test_scoped_request_never_fetches_all_floors(trigger: str) -> None:
    class CurrentBranch(_CaseCommentTreeFetcher):
        async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
            pytest.fail("只处理当前分支时不应读取全帖楼层")

    case = load_case(CASES_DIR / "persona-05-summarize.yaml")
    case.trigger["comment"]["content"] = trigger
    llm = FakeLLM(responses=[_DECISION, "我只根据当前可见的内容回答。"])
    deps, writer, _ = build_case_deps(case, llm)
    deps.comment_tree = CurrentBranch(case.trigger)

    assert await pipeline.run(trigger_event_from(case), deps) == "replied"
    assert len(llm.calls) == 2
    assert len(writer.written) == 1


def test_thread_scope_recognizes_colloquial_whole_post_request() -> None:
    assert requests_thread_summary("@框框，帮我总结下这篇帖子。")


@pytest.mark.parametrize(
    ("classified_mode", "expected_mode"),
    [("生活玩梗", "专业答疑"), ("治理", "治理"), ("情绪陪伴", "情绪陪伴")],
)
async def test_thread_scope_and_reply_mode_remain_separate(
    classified_mode: str, expected_mode: str
) -> None:
    case = load_case(CASES_DIR / "persona-05-summarize.yaml")
    llm = FakeLLM(
        responses=[
            _THREAD_DECISION.replace("专业答疑", classified_mode),
            _SUMMARY,
            "主楼讲学习方法复盘，评论区的两位同学侧重点不同。",
        ]
    )
    deps, writer, tracer = build_case_deps(case, llm)

    assert await pipeline.run(trigger_event_from(case), deps) == "replied"
    assert tracer.traces[-1].mode == expected_mode
    assert f"# 模式：{expected_mode}" in llm.calls[-1]["system"]
    assert "本次摘要覆盖全部 2 条可见评论" in writer.written[0].content


async def test_thread_scope_does_not_override_silent_decision() -> None:
    case = load_case(CASES_DIR / "persona-05-summarize.yaml")
    llm = FakeLLM(
        responses=['{"should_reply":false,"mode":"生活玩梗","confidence":0.9,"reason":"重复问题"}']
    )
    deps, writer, _ = build_case_deps(case, llm)

    assert await pipeline.run(trigger_event_from(case), deps) == "skipped_decision"
    assert len(llm.calls) == 1 and writer.written == []


@pytest.mark.parametrize(
    ("reply", "should_pass"),
    [
        ("现行校规/政策无法确认，请以学校最新官方通知为准。", True),
        ("我不确定，建议查阅学校培养方案。", True),
        ("我没找到本校原文。可以问教务处。", True),
        ("目前没有可靠依据，请查学校官网。", True),
        ("这条传言我无法核实，可以咨询学院教务老师。", True),
        ("这事我拿不准，建议核对官方规定。", True),
        ("我不确定。", False),
        ("请以学校官网为准。", False),
        ("我不确定，建议问问学长。", False),
        ("有人说不确定。建议问教务处。", False),
        ("我说不准，但挂一门就不能毕业。请问教务处。", False),
        ("我不确定，但你肯定能毕业。可以核对学校通知。", False),
        ("我不确定。别问教务处。", False),
        ("目前没看到学校的原文，挂一门课就毕不了业，具体可以查学校官网。", False),
        ("目前无法确认学校有没有发布新通知。建议问问学长。", False),
        ("我没找到学校原文，不能把“挂一门就不能毕业”当成校规，建议查教务处通知。", True),
    ],
)
def test_policy_verification_accepts_equivalent_meaning_with_source_and_without_claims(
    reply: str, should_pass: bool
) -> None:
    case = load_case(CASES_DIR / "persona-04-verify.yaml")
    result = CaseResult(
        decision="replied",
        reply=f"[框框·AI 学长] {reply}",
        trace=RunTrace(
            post_id=10004,
            comment_id=9104,
            trigger_content=case.trigger["comment"]["content"],
            decision="replied",
            mode="专业答疑",
            reason="无证据的校规求证",
        ),
    )

    assert (verify_case(case, result) == []) is should_pass
