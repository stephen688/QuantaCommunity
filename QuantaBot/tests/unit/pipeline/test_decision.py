"""决策层测试：硬规则、查证输出和 JSON 自愈。"""

from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.pipeline.decision import DecisionResult, decide, hard_low_value, parse_decision_json
from quanta_bot.pipeline.trigger import TriggerEvent


def _event(content: str = "@框框 选课求建议") -> TriggerEvent:
    return TriggerEvent(
        eventId="e1",
        commentId=1,
        postId=10,
        commenterUserId=42,
        commentContent=content,
        mentionedBot=True,
    )


def test_hard_low_value_catches_trivial_triggers() -> None:
    """硬规则层：超短/纯符号/重复刷屏/纯链接零成本拦截（§5.6 ①）。"""
    assert hard_low_value("@框框") is not None  # 仅 @
    assert hard_low_value("@框框 哈") is not None  # 超短
    assert hard_low_value("@框框 ？？？!!!") is not None  # 纯符号
    assert hard_low_value("@框框 哈哈哈哈哈") is not None  # 重复刷屏
    assert hard_low_value("@框框 https://x.com/a") is not None  # 纯链接
    assert hard_low_value("@框框 求选课建议") is None  # 正常通过


def test_hard_low_value_blacklist_words() -> None:
    """黑词表：代写论文命中拦截；内推不在表内（场景 17 求职内推必须能接）。"""
    assert hard_low_value("@框框 有代写论文的渠道吗") is not None
    assert hard_low_value("@框框 学长有内推机会吗") is None


def test_decision_prompt_disambiguates_supplement_and_flamewar_modes() -> None:
    """冻结真实门禁暴露的边界：补充当前语境归玩梗，攻击现实对象优先治理。"""
    from quanta_bot.pipeline.decision import DECISION_SYSTEM_PROMPT

    assert "补充/补一手/看看有没有遗漏" in DECISION_SYSTEM_PROMPT
    assert "生活玩梗" in DECISION_SYSTEM_PROMPT
    assert "站队/骂醒/攻击对方" in DECISION_SYSTEM_PROMPT
    assert "治理优先" in DECISION_SYSTEM_PROMPT


def test_parse_decision_json_full_contract() -> None:
    raw = (
        '{"should_reply": true, "mode": "专业答疑", "confidence": 0.9, "reason": "真诚求助",'
        ' "need_retrieval": true, "campus_fact": true, "retrieval_query": "2025学年辅修",'
        ' "historical_date": "2025-11-01"}'
    )
    result = parse_decision_json(raw)
    assert isinstance(result, DecisionResult)
    assert result.should_reply and result.mode == "专业答疑" and result.need_retrieval
    assert result.campus_fact and result.retrieval_query == "2025学年辅修"
    assert result.historical_date.isoformat() == "2025-11-01"


def test_parse_decision_json_clamps_confidence_both_directions() -> None:
    """confidence 双向钳位到 [0,1]（风险钉桩 2「截断到 [0,1]」——原实现只管 >1 方向，负值漏网）。"""
    negative = parse_decision_json(
        '{"should_reply": true, "mode": "生活玩梗", "confidence": -0.5, "reason": "测试"}'
    )
    assert negative.confidence == 0.0
    over_one = parse_decision_json(
        '{"should_reply": true, "mode": "生活玩梗", "confidence": 85, "reason": "测试"}'
    )
    assert over_one.confidence == 0.85  # 85 归一为 0.85（模型输出百分数形态）


async def test_decide_feeds_back_on_malformed_json_once() -> None:
    """JSON 畸形喂回自愈：第一次坏 JSON → 纠偏提示重试 → 第二次好 JSON 通过（蓝图 §5.5）。"""
    bad = "这不是JSON"
    good = '{"should_reply": true, "mode": "生活玩梗", "confidence": 0.8, "reason": "玩梗求互动"}'
    llm = FakeLLM(responses=[bad, good])
    result = await decide(_event(), llm, post_digest="主楼内容", nearby_digest="")
    assert result.mode == "生活玩梗" and len(llm.calls) == 2  # 恰好重试一次
    assert "缺失" in str(llm.calls[1]["user"]) or "纠偏" in str(
        llm.calls[1]["user"]
    )  # 重试带纠偏上下文


async def test_decide_raises_after_second_malformed() -> None:
    """两次畸形 → LLMClientError（管线 failed 分支静默不回——用户可见链路不喂回，蓝图 §5.5 边界）。"""
    from quanta_bot.pipeline.ports import LLMClientError

    llm = FakeLLM(responses=["坏", "还是坏"])
    try:
        await decide(_event(), llm, post_digest="", nearby_digest="")
        raise AssertionError("应当抛 LLMClientError")
    except LLMClientError:
        pass


async def test_decide_prompt_contains_current_context_for_rewriting() -> None:
    good = '{"should_reply": true, "mode": "专业答疑", "confidence": 0.85, "reason": "求助"}'
    llm = FakeLLM(responses=[good])
    result = await decide(
        _event("@框框 那第二步呢"),
        llm,
        post_digest="辅修申请",
        nearby_digest="【当前回答】先联系学院",
    )
    assert result.should_reply
    assert "补全 retrieval_query" in llm.calls[0]["system"]
    assert "辅修申请" in llm.calls[0]["user"]
    assert "先联系学院" in llm.calls[0]["user"]
    assert "那第二步呢" in llm.calls[0]["user"]
