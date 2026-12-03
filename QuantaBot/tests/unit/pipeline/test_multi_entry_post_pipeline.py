"""新帖窗口、持久提交恢复和消费者结算。"""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from quanta_bot.crosscutting import budget, idempotency
from quanta_bot.crosscutting.killswitch import ControlPlane
from quanta_bot.infra.audit_db import SQLiteAudit
from quanta_bot.infra.deepseek import FakeLLM
from quanta_bot.infra.kv import InMemoryKV
from quanta_bot.infra.main_service import FakeCommentTreeFetcher, FakeReplyWriter
from quanta_bot.infra.tracing import NullTracer
from quanta_bot.pipeline import pipeline
from quanta_bot.pipeline.context import LLMSummarizer
from quanta_bot.pipeline.persona import PersonaLibrary
from quanta_bot.pipeline.pipeline import PipelineDeps, PostLeaseConflict, PostRetryError, run_post
from quanta_bot.pipeline.ports import (
    PostContextSnapshot,
    PostSummary,
    ReplyWriteError,
    SubmissionStatus,
)
from quanta_bot.pipeline.trigger import PostTriggerEvent

_NOW = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
_DECISION = '{"should_reply": true, "mode":"专业答疑", "reason":"冷场求助"}'
_CONTENT = "刚开始做课程设计，想请教怎么安排实现顺序"


def _event(content_type=2, **changes):
    fields = dict(
        event_id="evt-post",
        post_id=70,
        author_user_id=12,
        occurred_at="2026-11-30T09:59:10Z",
        content_type=content_type,
        title="课程设计",
        content=_CONTENT,
    )
    return PostTriggerEvent(**(fields | changes))


def _deps(tmp_path, event, **options):
    post = PostSummary(
        post_id=event.post_id,
        author_user_id=event.author_user_id,
        content_type=event.content_type,
        title=event.title,
        content=event.content,
        images=event.images,
    )
    tree = FakeCommentTreeFetcher(post=post)
    kv, llm = InMemoryKV(), FakeLLM(responses=[_DECISION, "可以先列出最小可运行流程。"])
    fields = dict(
        kv=kv,
        audit=SQLiteAudit(str(tmp_path / "post.db")),
        reply_writer=FakeReplyWriter(),
        llm=llm,
        tracer=NullTracer(),
        control_plane=ControlPlane(kv),
        comment_tree=tree,
        persona=PersonaLibrary(),
        summarizer=LLMSummarizer(llm),
        post_context_fetcher=tree,
        clock=lambda: _NOW,
        human_priority_window_seconds=0,
    )
    return PipelineDeps(**(fields | options))


async def test_window_waits_only_for_remaining_time_and_professional_post_writes_once(
    tmp_path,
) -> None:
    event = _event()
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    deps = _deps(tmp_path, event, sleeper=sleep, human_priority_window_seconds=300)
    assert await run_post(event, deps) == "replied"
    assert waits == [250]
    (reply,) = deps.reply_writer.written
    assert reply.entry_kind == "post" and reply.is_post_answer and reply.reply_to_comment_id is None
    assert UUID(reply.idempotency_key).version == 4
    assert await deps.audit.has_post_replied(event.post_id)
    assert await run_post(event, deps) == "skipped_idempotent"
    assert len(deps.reply_writer.written) == 1


@pytest.mark.parametrize(
    ("state", "want", "reads"),
    [
        ({"human_reply_count": 1}, "skipped_human_replied", 1),
        ({"bot_ever_replied": True}, "skipped_idempotent", 1),
        ({"has_mention_comment": True}, "skipped_post_has_mention", 2),
    ],
)
async def test_post_rechecks_current_activity_before_writing(tmp_path, state, want, reads) -> None:
    event = _event()
    deps = _deps(tmp_path, event)
    default = await deps.comment_tree.fetch_post_context(event.post_id)

    class Fetch:
        count = 0

        async def fetch_post_context(self, post_id):
            self.count += 1
            return PostContextSnapshot(post=default.post, **(state if self.count == reads else {}))

    fetcher = Fetch()
    deps.post_context_fetcher = fetcher
    assert await run_post(event, deps) == want
    assert fetcher.count == reads and deps.reply_writer.written == []


async def test_lease_conflict_and_tight_budget_never_write(tmp_path) -> None:
    event = _event()
    deps = _deps(tmp_path, event)
    assert await idempotency.acquire_post_lease(deps.kv, event.post_id, "other")
    with pytest.raises(PostLeaseConflict):
        await run_post(event, deps)
    assert not await idempotency.is_post_done(deps.kv, event.post_id)
    await idempotency.release_post_lease(deps.kv, event.post_id, "other")
    await deps.kv.set(budget.cost_key(_NOW.date()), "21000", 3600)
    assert await run_post(event, deps) == "skipped_cost_tight"
    assert deps.reply_writer.written == []


async def test_unknown_then_unconfirmed_replays_same_payload_under_life_cooldown(tmp_path) -> None:
    event = _event(1)
    deps = _deps(tmp_path, event)
    sent, checks = [], []

    class Writer:
        async def write_reply(self, reply):
            sent.append(reply.model_dump())
            pending = await idempotency.load_pending_submission(deps.kv, event.post_id)
            assert pending["idempotency_key"] == reply.idempotency_key
            assert pending["payload"] == {"contentId": 70, "content": reply.content}
            if len(sent) == 1:
                err = ReplyWriteError("timeout")
                err.definite_not_committed = False
                raise err

        async def query_submission_status(self, scene, idempotency_key):
            checks.append((scene, idempotency_key))
            return SubmissionStatus(status="UNCONFIRMED")

    deps.reply_writer = deps.submission_status_checker = Writer()
    with pytest.raises(PostRetryError):
        await run_post(event, deps)
    assert await idempotency.is_life_user_in_cooldown(deps.kv, event.author_user_id)
    assert await run_post(event, deps) == "replied"
    assert sent[0] == sent[1]
    assert checks == [("comment-send", sent[0]["idempotency_key"])] * 2
    assert await idempotency.load_pending_submission(deps.kv, event.post_id) is None
    assert await idempotency.is_life_user_in_cooldown(deps.kv, event.author_user_id)


async def test_unconfirmed_recovery_keeps_pending_on_human_reply_and_on_429(
    tmp_path,
) -> None:
    kv = InMemoryKV()
    audit = SQLiteAudit(str(tmp_path / "recover.db"))
    writer = FakeReplyWriter()
    post = PostSummary(
        postId=881,
        userId=88,
        title="生活区提问",
        content="请问南门附近哪家打印店开得比较晚呀？",
        contentType=1,
    )
    context_box = {
        "snapshot": PostContextSnapshot(
            post=post,
            humanReplyCount=1,
            botReplyCount=0,
            hasMentionComment=False,
            botEverReplied=False,
        )
    }

    class DynamicFetcher:
        async def fetch_post_context(self, post_id: int) -> PostContextSnapshot | None:
            return context_box["snapshot"]

    status = "UNCONFIRMED"

    class StatusChecker:
        async def query_submission_status(self, scene: str, key: str) -> SubmissionStatus | None:
            return SubmissionStatus(status=status, scene=scene, token=key, committed=False)

    cooldown_token = uuid4().hex
    first_key = str(uuid4())
    assert await idempotency.acquire_post_lease(kv, 881, "seed")
    saved = await idempotency.save_pending_submission(
        kv,
        881,
        {
            "idempotency_key": first_key,
            "scene": "comment-send",
            "payload": {"contentId": 881, "content": "[框框·AI 学长] 建议看看南门打印店"},
            "cooldown_token": cooldown_token,
            "cooldown_acquired": True,
            "author_user_id": 88,
            "content_type": 1,
            "post_title": post.title,
            "post_content": post.content,
            "mode": "专业答疑",
            "campus_fact": False,
            "needs_evidence": False,
            "cited_candidates": [],
        },
        lease_owner="seed",
    )
    assert saved == "saved"
    assert await idempotency.release_post_lease(kv, 881, "seed")
    deps = PipelineDeps(
        kv=kv,
        audit=audit,
        reply_writer=writer,
        llm=FakeLLM(),
        tracer=NullTracer(),
        control_plane=ControlPlane(kv),
        comment_tree=FakeCommentTreeFetcher(post=post),
        persona=PersonaLibrary(),
        summarizer=LLMSummarizer(FakeLLM()),
        post_context_fetcher=DynamicFetcher(),
        submission_status_checker=StatusChecker(),
        human_priority_window_seconds=0.0,
    )
    event = PostTriggerEvent(
        eventId="ev-recover-1",
        postId=881,
        authorUserId=88,
        contentType=1,
        title=post.title,
        content=post.content,
    )
    with pytest.raises(PostRetryError, match="真人"):
        await run_post(event, deps)
    assert writer.written == []
    assert await idempotency.is_life_user_in_cooldown(kv, 88) is True
    pending = await idempotency.load_pending_submission(kv, 881)
    assert pending is not None and pending["idempotency_key"] == first_key

    status = "FAILED"
    assert await run_post(event, deps) == "failed"
    assert await idempotency.is_life_user_in_cooldown(kv, 88) is False
    assert await idempotency.load_pending_submission(kv, 881) is None

    # 场景 2：冷场仍在但补交收到非明确失败（如 HTTP 429）时，真实调用 writer 且必须保留原凭证与冷却。
    status = "UNCONFIRMED"
    post2 = post.model_copy(update={"post_id": 882})
    context_box["snapshot"] = PostContextSnapshot(
        post=post2,
        humanReplyCount=0,
        botReplyCount=0,
        hasMentionComment=False,
        botEverReplied=False,
    )
    cooldown_token_2 = uuid4().hex
    saved_key = str(uuid4())
    assert await idempotency.acquire_post_lease(kv, 882, "seed")
    saved = await idempotency.save_pending_submission(
        kv,
        882,
        {
            "idempotency_key": saved_key,
            "scene": "comment-send",
            "payload": {"contentId": 882, "content": "[框框·AI 学长] 建议看看南门打印店"},
            "cooldown_token": cooldown_token_2,
            "cooldown_acquired": True,
            "author_user_id": 88,
            "content_type": 1,
            "post_title": post2.title,
            "post_content": post2.content,
            "mode": "专业答疑",
            "campus_fact": False,
            "needs_evidence": False,
            "cited_candidates": [],
            "fed_candidates": [],
        },
        lease_owner="seed",
    )
    assert saved == "saved"
    assert await idempotency.release_post_lease(kv, 882, "seed")

    writer_calls = 0

    class RateLimitedWriter:
        async def write_reply(self, reply) -> None:
            nonlocal writer_calls
            writer_calls += 1
            err = ReplyWriteError("HTTP 429")
            err.definite_not_committed = False  # type: ignore[attr-defined]
            raise err

    deps.reply_writer = RateLimitedWriter()
    event2 = PostTriggerEvent(
        eventId="ev-recover-2",
        postId=882,
        authorUserId=88,
        contentType=1,
        title=post2.title,
        content=post2.content,
    )
    with pytest.raises(PostRetryError):
        await run_post(event2, deps)
    assert writer_calls == 1
    assert await idempotency.is_life_user_in_cooldown(kv, 88) is True
    loaded = await idempotency.load_pending_submission(kv, 882)
    assert loaded is not None and loaded["idempotency_key"] == saved_key


async def test_paused_consumer_cannot_overwrite_pending_from_new_lease(
    tmp_path, monkeypatch
) -> None:
    event = _event()
    deps = _deps(tmp_path, event)
    new_pending = {
        "idempotency_key": str(uuid4()),
        "scene": "answer-publish",
        "payload": {"questionId": event.post_id, "content": "新消费者已提交的回复"},
    }
    confirm = pipeline._confirm_post_lease

    async def expire_after_confirmation(event, deps, owner, loss):
        await confirm(event, deps, owner, loss)
        assert await idempotency.release_post_lease(deps.kv, event.post_id, owner)
        assert await idempotency.acquire_post_lease(deps.kv, event.post_id, "new-owner")
        await deps.kv.set(
            f"{idempotency.POST_PENDING_SUBMIT_PREFIX}{event.post_id}",
            json.dumps(new_pending),
            86_400,
        )

    monkeypatch.setattr(pipeline, "_confirm_post_lease", expire_after_confirmation)

    with pytest.raises(PostLeaseConflict):
        await run_post(event, deps)
    assert deps.reply_writer.written == []
    assert await idempotency.load_pending_submission(deps.kv, event.post_id) == new_pending


async def test_latest_visible_post_overrides_image_heavy_publication_snapshot(tmp_path) -> None:
    current = _event()
    stale = current.model_copy(update={"content": "晒图", "images": ("stale-image",)})
    deps = _deps(tmp_path, current)

    assert await run_post(stale, deps) == "replied"
    assert len(deps.reply_writer.written) == 1


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("这个岗位明确不收押金，也不用交报名费。大家快来站队。", "skipped_decision"),
        ("这个岗位虽然不收押金，但要求我们先交200元培训费。大家快来站队。", "replied"),
    ],
)
async def test_post_scam_exception_requires_actual_payment_signal(tmp_path, content, expected):
    event = _event(1, title="宿舍为实习招聘吵架了", content=content)
    deps = _deps(tmp_path, event)

    assert await run_post(event, deps) == expected
    assert len(deps.reply_writer.written) == (expected == "replied")
