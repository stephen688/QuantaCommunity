"""context 组装测试：M3 B 通道（父链分区/保真截断）+ C 摘要与四通道总装（build_context 旧路径已随 Task 9 删除）。"""

import json

import pytest

from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.infra.kv import InMemoryKV
from quanta_bot.infra.main_service import FakeCommentTreeFetcher
from quanta_bot.pipeline import context
from quanta_bot.pipeline.context import (
    TOTAL_CONTEXT_BUDGET,
    LLMSummarizer,
    SummaryError,
    assemble,
    build_channel_c,
)
from quanta_bot.pipeline.ports import (
    AnswerSummary,
    CommentFetchError,
    CommentNode,
    LLMClientError,
    PostSummary,
    PostThread,
)
from quanta_bot.pipeline.trigger import TriggerEvent

_SUMMARY_FIVE_KEYS = '{"topic": "选课", "conclusions": [], "disputes": [], "unanswered_questions": [], "key_facts": []}'


def _event() -> TriggerEvent:
    return TriggerEvent(
        event_id="evt-11",
        comment_id=11,
        post_id=22,
        commenter_user_id=5,
        content="@框框 hi",
        mentioned_bot=True,
    )


def _floor(
    comment_id: int,
    parent_id: int | None = None,
    content: str = "楼层内容",
    user_id: int = 7,
    create_time: str = "",
) -> CommentNode:
    return CommentNode(
        commentId=comment_id,
        parentId=parent_id,
        userId=user_id,
        content=content,
        createTime=create_time,
    )


def test_waterline_falls_back_to_comment_id_when_time_is_missing() -> None:
    """缺少 createTime 时按触发 comment_id 收口，未知后发楼层宁可丢弃。"""
    event = TriggerEvent(
        event_id="evt-100",
        comment_id=100,
        post_id=22,
        commenter_user_id=5,
        content="@框框 水位测试",
        mentioned_bot=True,
    )
    trigger_node = _floor(100, content="@框框 水位测试")
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="水位", content="讨论"),
        chain=(trigger_node,),
    )
    floors = (
        _floor(99, content="触发前"),
        _floor(100, content="触发评论"),
        _floor(101, content="触发后"),
    )

    filtered = context.filter_floors_at_waterline(event, thread, floors)

    assert [node.comment_id for node in filtered] == [99, 100]


def test_waterline_uses_timestamp_before_comment_id_when_both_are_known() -> None:
    """时间齐全时以真实先后为准；ID 只用于缺时间兼容，不能误删旧楼或放入新楼。"""
    event = TriggerEvent(
        event_id="evt-100",
        comment_id=100,
        post_id=22,
        commenter_user_id=5,
        content="@框框 水位测试",
        mentioned_bot=True,
    )
    trigger_node = CommentNode(
        commentId=100,
        parentId=None,
        userId=5,
        content="@框框 水位测试",
        createTime="2026-09-19T10:00:00+00:00",
    )
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="水位", content="讨论"),
        chain=(trigger_node,),
    )
    older_with_larger_id = CommentNode(
        commentId=101,
        parentId=None,
        userId=7,
        content="实际更早",
        createTime="2026-09-19T09:59:00+00:00",
    )
    newer_with_smaller_id = CommentNode(
        commentId=99,
        parentId=None,
        userId=7,
        content="实际更晚",
        createTime="2026-09-19T10:01:00+00:00",
    )

    filtered = context.filter_floors_at_waterline(
        event, thread, (older_with_larger_id, newer_with_smaller_id)
    )

    assert [node.comment_id for node in filtered] == [101]


def test_waterline_same_second_later_floor_excluded_by_comment_id() -> None:
    """同秒并发：时间同秒时以 comment_id 决胜——后发楼层（id 更大）不得穿越进上下文。

    2026-09-24 轨道 B 真实链路复现：触发 404 与楼层 405 同秒落库，405 进近区上下文，
    回复 406 复述了仅存在于 405 的词面（与 S14 机审污染同源）。DB create_time 只有
    秒级精度，同秒内 comment_id 自增序=插入序，是唯一可靠的决胜依据。
    """
    event = TriggerEvent(
        event_id="evt-404",
        comment_id=404,
        post_id=22,
        commenter_user_id=5,
        content="@框框 水位测试",
        mentioned_bot=True,
    )
    trigger_node = _floor(
        404, content="@框框 水位测试", user_id=5, create_time="2026-09-24T22:05:41+00:00"
    )
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="水位", content="讨论"),
        chain=(trigger_node,),
    )
    floors = (
        _floor(402, content="早一秒", create_time="2026-09-24T22:05:40+00:00"),
        _floor(403, content="同秒先发", create_time="2026-09-24T22:05:41+00:00"),
        trigger_node,  # 触发评论自身：同秒同 id，必须保留
        _floor(405, content="同秒后发", create_time="2026-09-24T22:05:41+00:00"),
    )

    filtered = context.filter_floors_at_waterline(event, thread, floors)

    assert [node.comment_id for node in filtered] == [402, 403, 404]


def test_waterline_same_second_missing_time_falls_back_to_id_gate() -> None:
    """同秒并发且后发楼层缺 createTime：回退 comment_id 门，id 大于触发的楼层宁可丢弃。"""
    event = TriggerEvent(
        event_id="evt-404",
        comment_id=404,
        post_id=22,
        commenter_user_id=5,
        content="@框框 水位测试",
        mentioned_bot=True,
    )
    trigger_node = _floor(
        404, content="@框框 水位测试", user_id=5, create_time="2026-09-24T22:05:41+00:00"
    )
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="水位", content="讨论"),
        chain=(trigger_node,),
    )
    floors = (
        _floor(403, content="同秒先发", create_time="2026-09-24T22:05:41+00:00"),
        _floor(405, content="同秒后发但缺时间"),  # create_time 缺失（空串→不可解析）
    )

    filtered = context.filter_floors_at_waterline(event, thread, floors)

    assert [node.comment_id for node in filtered] == [403]


def test_build_channel_b_labels_comment_author_user_id() -> None:
    """评论作者 ID 显式标注为用户，避免被模型误解为楼层号。"""
    thread = PostThread(
        post=PostSummary(postId=1, userId=2, title="t", content="主楼"),
        chain=(_floor(4, 3, "祖先评论", user_id=17),),
    )
    text, _ = context.build_channel_b(thread)
    assert "用户#17：" in text
    assert "】17：" not in text


def test_truncate_head_tail_keeps_both_ends() -> None:
    """掐中间后头尾原样、长度=预算（截断标记计入预算）；未超限原样返回。"""
    text = "头" + "中" * 1000 + "尾"
    truncated = context.truncate_head_tail(text, 100)
    assert truncated.startswith("头")  # 开头定话题——原样保留
    assert truncated.endswith("尾")  # 结尾常带结论——原样保留
    assert "（中间截断）" in truncated  # 掐掉的中间留可读标记
    assert len(truncated) == 100  # 截断后长度=预算（含标记）
    assert context.truncate_head_tail("短文本", 100) == "短文本"  # 未超限不动


async def test_fake_fetcher_injectable_data() -> None:
    """FakeCommentTreeFetcher 构造参数可注入：fetch_context/fetch_floors 返回注入数据。"""
    post = PostSummary(postId=1, userId=2, title="注入主楼", content="注入内容")
    chain = (CommentNode(commentId=11, parentId=None, userId=5, content="注入链"),)
    floors = (CommentNode(commentId=12, parentId=None, userId=6, content="注入楼层"),)
    bot_history = (CommentNode(commentId=13, parentId=None, userId=9001, content="注入历史"),)
    fetcher = FakeCommentTreeFetcher(post=post, chain=chain, floors=floors, bot_history=bot_history)
    thread = await fetcher.fetch_context(_event())
    assert thread.post == post  # 注入主楼原样返回（不走占位形态）
    assert thread.chain == chain
    assert thread.bot_history == bot_history
    assert await fetcher.fetch_floors(22) == floors  # 注入楼层原样返回


async def test_summarizer_non_dict_retry_raises_summary_error() -> None:
    """retry 返回非 dict JSON（list）：SummaryError 降级信号而非 AttributeError 逃逸。

    reviewer 实证缺陷：逃逸会击穿 build_channel_c 的 except SummaryError 降级与管线
    failed 分支，落进 consumer 兜底 → 整条回复静默丢弃，违背「摘要失败=丢远区照常回复」契约。
    """
    llm = FakeLLM(responses=["坏JSON", '["topic"]'])
    with pytest.raises(SummaryError):
        await LLMSummarizer(llm).summarize((_floor(1),))


async def test_summarizer_retry_missing_fields_raises_summary_error() -> None:
    """retry 返回 dict 但缺字段：与首次同样严格校验（原 retry 路径不校验五字段——reviewer 实证）。"""
    llm = FakeLLM(responses=["坏JSON", '{"topic": "选课"}'])
    with pytest.raises(SummaryError):
        await LLMSummarizer(llm).summarize((_floor(1),))


async def test_summarizer_first_non_dict_retries_and_succeeds() -> None:
    """首次返回 list（合法 JSON 非 object）：形状校验进自愈环——喂回重试成功后正常渲染。"""
    llm = FakeLLM(responses=['["topic"]', _SUMMARY_FIVE_KEYS])
    text = await LLMSummarizer(llm).summarize((_floor(1),))
    assert "选课" in text


def test_summary_cache_key_covers_all_floor_ids() -> None:
    """缓存 key 覆盖全部楼层 id（review I-2 回归）：首尾相同、中段不同 → key 必须不同。

    原缺陷：key 只取首-尾两点，不同触发评论的 chain 吃掉中段楼层后 remote 首尾不变、
    中段不同——B 命中 A 的摘要，注入与现场不符的旧集合。
    """
    from quanta_bot.pipeline.context import _summary_cache_key

    base = [_floor(i, None, f"楼{i}") for i in range(1, 6)]
    set_a = base
    set_b = [node for node in base if node.comment_id != 3]
    key_a = _summary_cache_key(10, set_a, "pv")
    key_b = _summary_cache_key(10, set_b, "pv")
    edited = [set_a[0].model_copy(update={"content": "更正后的审核正文"}), *set_a[1:]]
    assert _summary_cache_key(10, edited, "pv") != key_a
    assert key_a != key_b


async def test_channel_c_summarizes_with_cache_reuse() -> None:
    """C 通道：五项清单摘要+缓存复用（同帖第二条 @ 不再调 LLM）；from_cache 观测标记诚实。"""
    llm = FakeLLM(
        responses=[
            '{"topic":"选课","conclusions":[],"disputes":[],'
            '"unanswered_questions":["几号出课表"],"key_facts":["6月30号截止"]}'
        ]
    )
    summarizer = LLMSummarizer(llm)
    cache = InMemoryKV()
    remote = [_floor(i, None, f"远区{i}谈选课") for i in range(100, 120)]
    first, _, cache_hit_first = await build_channel_c(
        remote, summarizer, cache, post_id=10, persona_version="v1", summary_cache_ttl_hours=24
    )
    assert "6月30号截止" in first and "几号出课表" in first  # 清单关键项进摘要
    assert "仅供参考，以触发评论与父链原文为准" in first  # 非授权声明（蓝图 §5.3）
    assert cache_hit_first is False  # 首次=新摘要非缓存
    second, _, cache_hit_second = await build_channel_c(
        remote, summarizer, cache, post_id=10, persona_version="v1", summary_cache_ttl_hours=24
    )
    assert len(llm.calls) == 1  # 缓存命中，零额外调用
    assert first == second
    assert cache_hit_second is True  # 二次=缓存命中（used_summary_cache 观测口径）


async def test_channel_c_malformed_retries_then_drops() -> None:
    """摘要畸形喂回一次→仍畸形→丢弃远区+留痕（静默优于乱回）；from_cache=False。"""
    llm = FakeLLM(responses=["坏JSON", "还是坏"])
    summarizer = LLMSummarizer(llm)
    text, truncations, cache_hit = await build_channel_c(
        [_floor(1, None, "远区")], summarizer, InMemoryKV(), 10, "v1", 24
    )
    assert text == "" and cache_hit is False
    assert any("远区丢弃" in t.reason for t in truncations)


async def test_channel_c_llm_failure_drops_remote_and_continues() -> None:
    """摘要 LLM 超时/限流时丢弃远区，不让异常击穿整条回复。"""

    class FailingLLM:
        async def complete(
            self,
            system: str,
            user: str,
            *,
            json_mode: bool = False,
            max_tokens: int | None = None,
        ) -> None:
            raise LLMClientError("摘要请求超时")

    text, truncations, cache_hit = await build_channel_c(
        [_floor(1, None, "远区")],
        LLMSummarizer(FailingLLM()),
        InMemoryKV(),
        10,
        "v1",
        24,
    )
    assert text == "" and cache_hit is False
    assert any("远区丢弃" in truncation.reason for truncation in truncations)


async def test_assemble_reserves_trigger_and_whole_evidence_at_total_limit() -> None:
    trigger = _floor(11, content="询" * 11_000)
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="完整标题", content="主楼内容" * 2000),
        chain=(trigger,),
    )
    evidence = "[资料1] 申请截止于期末。" + "注" * 400
    result = await assemble(
        _event(),
        thread,
        (),
        LLMSummarizer(FakeLLM()),
        InMemoryKV(),
        "v1",
        24,
        retrieval_lines=(evidence,),
    )
    assert len(result.user_text) <= TOTAL_CONTEXT_BUDGET
    assert result.user_text.endswith(f"触发评论：{trigger.content}")
    assert evidence in result.user_text.splitlines()
    assert "完整标题" in result.user_text
    assert any(record.what == "主楼" for record in result.truncations)


async def test_assemble_rejects_trigger_too_large_to_preserve() -> None:
    trigger = _floor(11, content="询" * TOTAL_CONTEXT_BUDGET)
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="标题", content="讨论"),
        chain=(trigger,),
    )
    with pytest.raises(CommentFetchError, match="触发评论.*超"):
        await assemble(_event(), thread, (), LLMSummarizer(FakeLLM()), InMemoryKV(), "v1", 24)


async def test_assemble_keeps_trigger_that_exactly_fills_budget() -> None:
    trigger = _floor(11, content="询" * (TOTAL_CONTEXT_BUDGET - len("触发评论：")))
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="标题", content="讨论"),
        chain=(trigger,),
    )
    result = await assemble(
        _event(),
        thread,
        (),
        LLMSummarizer(FakeLLM()),
        InMemoryKV(),
        "v1",
        24,
        retrieval_lines=("[资料1] 一份完整资料",),
    )
    assert result.user_text == f"触发评论：{trigger.content}"
    assert result.evidence_count == 0
    assert result.truncations


async def test_summary_cache_outage_still_summarizes_visible_comments() -> None:
    class OfflineCache(InMemoryKV):
        async def get(self, key: str) -> str | None:
            raise ConnectionError("摘要缓存读取失败")

        async def set(self, key: str, value: str, ttl_seconds: int) -> None:
            raise ConnectionError("摘要缓存写入失败")

    result, _, from_cache = await build_channel_c(
        (_floor(1),),
        LLMSummarizer(FakeLLM(responses=[_SUMMARY_FIVE_KEYS])),
        OfflineCache(),
        22,
        "v1",
        24,
    )
    assert "选课" in result and not from_cache


async def test_summary_cache_excludes_previous_instruction_version() -> None:
    floors = (_floor(1, content="建议提前发通知"),)
    cache = InMemoryKV()
    _, _, _, fingerprint = context._summary_cache_key(22, floors, "v1").split(":", 3)
    old_key = f"quantabot:summary:v2:{fingerprint}"
    await cache.set(old_key, "已确定提前发通知", 60)
    result, _, from_cache = await build_channel_c(
        floors, LLMSummarizer(FakeLLM(responses=[_SUMMARY_FIVE_KEYS])), cache, 22, "v1", 24
    )
    assert "选课" in result and not from_cache


def test_long_branch_keeps_recent_ancestor_and_drops_oldest() -> None:
    post = PostSummary(post_id=9, author_user_id=1, title="线索", content="讨论主题")
    oldest = _floor(1, content="最早评论开头\n" + "旧" * 6500 + "\n最早评论尾行")
    chain = (oldest, *(_floor(index, 1, f"祖先{index} " + "旧" * 440) for index in range(2, 10)))
    text, truncations = context.build_channel_b(PostThread(post=post, chain=chain))
    assert chain[-1].content in text
    assert "【评论#1】" not in text
    assert "最早评论尾行" not in text
    assert len(text) <= context.CHANNEL_B_BUDGET
    assert any(item.what == "回复链" for item in truncations)


async def test_trigger_comment_kept_once() -> None:
    trigger = _floor(11, 4, "@框框 请解释这一段").model_copy(update={"reply_comment_id": 4})
    parent = _floor(4, content=trigger.content)
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="标题", content="讨论"), chain=(parent, trigger)
    )
    result = await assemble(
        _event(), thread, (parent, trigger), LLMSummarizer(FakeLLM()), InMemoryKV(), "v1", 24
    )
    assert result.user_text.count(trigger.content) == 2
    assert f"【评论#4】用户#7：{parent.content}" in result.user_text
    assert "评论#11】" not in result.user_text
    assert result.user_text.endswith(f"触发评论：{trigger.content}")


async def test_answer_excerpt_keeps_middle_step() -> None:
    step = "第二步｜提交申请表和成绩单"
    instruction = "请带纸质材料到四楼 403 办理。"
    related = "提交申请表后按页面状态查询补件要求。"
    direct = _floor(6, 4, "我问的是提交申请表这一段。")
    trigger = _floor(11, 4, "第二步要带什么？").model_copy(update={"reply_comment_id": 6})
    chain = (_floor(4, content="更早的回复"), direct, trigger)
    thread = PostThread(
        post=PostSummary(
            postId=22,
            userId=1,
            title="申请问题完整标题",
            content=f"{'背景' * 4000}\n\n{related}\n\n{'末尾' * 4000}",
        ),
        answer=AnswerSummary(
            answerId=7,
            questionId=22,
            userId=8,
            content=f"{'头部' * 2200}\n{step}\n{instruction}\n{'尾部' * 2200}",
        ),
        chain=chain,
    )
    result = await assemble(
        _event().model_copy(update={"answer_id": 7}),
        thread,
        (),
        LLMSummarizer(FakeLLM()),
        InMemoryKV(),
        "v1",
        24,
    )
    short_context, _ = result.user_text.rsplit("\n触发评论：", 1)
    answer = short_context.split("【当前回答#7】", 1)[1].split("\n【评论#", 1)[0]
    assert step in answer
    assert instruction in answer
    assert "尾部" not in answer
    assert len("【当前回答#7】" + answer) <= 3500
    assert direct.content in short_context
    assert "申请问题完整标题" in short_context
    assert related in short_context
    assert len(short_context) <= 7000


async def test_thread_summary_respects_input_budget_on_retry() -> None:
    trigger = _floor(40, content="@框框 请总结整帖")
    comments = tuple(
        _floor(index, content=f"评论开头{index}\n" + "讨论" * 450 + f"\n评论结尾{index}")
        for index in range(1, 18)
    )
    visible_ai = comments[1].model_copy(update={"is_ai": True})
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="标题", content="讨论"),
        chain=(comments[0], trigger),
    )
    event = _event().model_copy(update={"comment_id": trigger.comment_id})
    floors = (
        trigger,
        *reversed(comments[2:]),
        visible_ai,
        comments[0],
        _floor(41, content="水位后"),
    )
    llm = FakeLLM(
        responses=[
            "坏格式" * 6_000,
            json.dumps(
                {
                    "topic": "选课",
                    "conclusions": ["保留第一个完整结论", "超长条目" * 900],
                    "disputes": [],
                    "unanswered_questions": [],
                    "key_facts": ["六点开始"],
                },
                ensure_ascii=False,
            ),
        ],
    )
    result = await assemble(
        event,
        thread,
        floors,
        LLMSummarizer(llm),
        InMemoryKV(),
        "v1",
        24,
        summarize_thread=True,
    )
    first, retry = llm.calls
    assert len(first["user"]) <= 12_000
    assert first["user"] == retry["user"]
    assert first["user"].index(comments[0].content) < first["user"].index(visible_ai.content)
    assert "[AI]" in first["user"]
    assert comments[12].content in first["user"]
    assert "评论开头14" not in first["user"]
    assert trigger.content not in first["user"] and "水位后" not in first["user"]
    assert result.summary_notice == "本次摘要覆盖最早的 13 条可见评论，共 17 条。"
    summary = result.user_text.split("—— 楼层摘要", 1)[1].rsplit("\n触发评论：", 1)[0]
    assert len("—— 楼层摘要" + summary) <= 2500
    assert "保留第一个完整结论" in summary and "超长条目" not in summary
    assert "六点开始" in summary and "摘要超限截断" in summary


async def test_summary_cache_uses_selected_comments_and_recounts_coverage() -> None:
    trigger = _floor(40, content="@框框 总结整帖")
    thread = PostThread(
        post=PostSummary(postId=22, userId=1, title="标题", content="讨论"),
        chain=(trigger,),
    )
    event = _event().model_copy(update={"comment_id": 40})
    comments = tuple(
        _floor(index, content=f"第{index}条：" + "原文" * 460) for index in range(1, 16)
    )
    llm = FakeLLM(responses=[_SUMMARY_FIVE_KEYS] * 3)
    cache, summarizer = InMemoryKV(), LLMSummarizer(llm)

    async def summarize(floors: tuple[CommentNode, ...]):
        return await assemble(
            event, thread, floors, summarizer, cache, "v1", 24, summarize_thread=True
        )

    first = await summarize(comments)
    again = await summarize((*comments, _floor(16, content="截断后追加")))
    assert not first.used_summary_cache and again.used_summary_cache
    assert first.summary_notice == "本次摘要覆盖最早的 12 条可见评论，共 15 条。"
    assert again.summary_notice == "本次摘要覆盖最早的 12 条可见评论，共 16 条。"
    first_edit = comments[0].model_copy(update={"content": "修正：" + comments[0].content})
    assert not (await summarize((first_edit, *comments[1:]))).used_summary_cache
    assert not (await summarize(comments[1:])).used_summary_cache
    assert len(llm.calls) == 3


async def test_summarizer_rejects_mistyped_fields() -> None:
    wrong_topic = _SUMMARY_FIVE_KEYS.replace('"选课"', "5")
    wrong_list = _SUMMARY_FIVE_KEYS.replace('"key_facts": []', '"key_facts": [1]')
    llm = FakeLLM(responses=[wrong_topic, wrong_list])
    with pytest.raises(SummaryError):
        await LLMSummarizer(llm).summarize((_floor(1),))
