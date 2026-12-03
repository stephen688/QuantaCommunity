"""MockTransport 校验主站请求与三种提交形态。"""

import json
import sqlite3
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import ValidationError

from quanta_bot.crosscutting.ports import DecisionLogEntry
from quanta_bot.infra.audit_db import SQLiteAudit
from quanta_bot.infra.content_sync import ContentSyncClient
from quanta_bot.infra.main_service import (
    HTTPCommentTreeFetcher,
    HTTPReplyWriter,
    MainServiceClient,
    MainServiceExperienceRetriever,
)
from quanta_bot.pipeline.generation import GeneratedReply
from quanta_bot.pipeline.ports import ReplyWriteError


async def test_read_contracts_forward_cursor_exclusion_and_map_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/bot/content/policies/changes":
            assert dict(request.url.params) == {
                "afterUpdateTime": "2026-11-30 08:00:00",
                "afterId": "9",
                "limit": "200",
            }
            data = dict(
                items=[
                    dict(
                        sourceId=10,
                        docId="policy:10",
                        deleted=True,
                        updateTime="2026-11-30 08:00:00",
                        doc=None,
                    )
                ],
                hasMore=False,
                nextUpdateTime="2026-11-30 08:00:00",
                nextId=10,
            )
        elif request.url.path == "/bot/rag/experience/search":
            assert request.method == "POST"
            assert json.loads(request.content) == {
                "query": "选课",
                "limit": 3,
                "excludeContentId": 7,
            }
            data = [
                dict(
                    docKind="ANSWER",
                    docId="answer:3",
                    title="选课",
                    content="历史经验",
                    sourceVersion="sv2",
                    sourceId=3,
                    answerId=3,
                    fusionScore=0.031,
                )
            ]
        else:
            assert request.url.path == "/bot/comment/post-context"
            assert request.url.params["postId"] == "7"
            data = dict(
                post=dict(postId=7, userId=8, content="选课", contentType=2),
                humanReplyCount=1,
                hasMentionComment=True,
                botEverReplied=True,
            )
        return httpx.Response(200, json={"code": 200, "data": data})

    client = MainServiceClient("http://main.test", "t", 1, httpx.MockTransport(handler))
    try:
        page = await ContentSyncClient(client).fetch_policy_changes("2026-11-30T08:00:00.123", 9)
        assert page.next_id == 10 and page.items[0].deleted and page.items[0].doc is None
        (answer,) = await MainServiceExperienceRetriever(client).search_experiences(
            "选课", exclude_post_id=7
        )
        assert (answer.score, answer.source_version) == (0.031, "sv2")
        snapshot = await HTTPCommentTreeFetcher(client, 99).fetch_post_context(7)
        assert (snapshot.post.content_type, snapshot.human_reply_count) == (2, 1)
        assert snapshot.bot_ever_replied and snapshot.has_mention_comment
    finally:
        await client.aclose()


@pytest.mark.parametrize(
    ("fields", "path", "expected"),
    [
        (dict(entry_kind="post"), "/comment/send", {"contentId": 7, "content": "答复"}),
        (
            dict(entry_kind="post", is_post_answer=True),
            "/answer/publish",
            {"questionId": 7, "content": "答复"},
        ),
        (
            dict(reply_to_comment_id=15, reply_to_user_id=22, parent_floor_comment_id=14),
            "/comment/send",
            {
                "contentId": 7,
                "content": "答复",
                "answerId": None,
                "parentId": 14,
                "replyUserId": 22,
                "replyCommentId": 15,
                "imageUrls": [],
            },
        ),
    ],
)
async def test_writer_serializes_three_states_and_retries_same_key(fields, path, expected) -> None:
    requests = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            raise httpx.ConnectError("first connection failed", request=request)
        return httpx.Response(200, json={"code": 200, "data": None})

    client = MainServiceClient("http://main.test", "t", 1, httpx.MockTransport(handler))
    try:
        await HTTPReplyWriter(client).write_reply(
            GeneratedReply(post_id=7, content="答复", **fields)
        )
    finally:
        await client.aclose()
    assert len(requests) == 2
    assert {request.url.path for request in requests} == {path}
    assert requests[0].content == requests[1].content
    assert json.loads(requests[0].content) == expected
    key = requests[0].headers["Idempotency-Key"]
    assert UUID(key).version == 4
    assert requests[1].headers["Idempotency-Key"] == key


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"entry_kind": "post", "reply_to_comment_id": 6},
        {
            "is_post_answer": True,
            "reply_to_comment_id": 5,
            "reply_to_user_id": 6,
            "parent_floor_comment_id": 4,
        },
    ],
)
def test_reply_rejects_invalid_anchor_combinations(fields) -> None:
    with pytest.raises(ValidationError):
        GeneratedReply(post_id=7, content="答复", **fields)


@pytest.mark.parametrize(("code", "definite"), [(409, False), (503, False), (422, True)])
async def test_unknown_write_and_status_query_keep_original_uuid(code, definite) -> None:
    key = str(uuid4())

    def handler(request):
        assert request.headers["Idempotency-Key"] == key
        if request.method == "GET":
            assert request.url.path == "/submission/status"
            assert request.url.params["scene"] == "answer-publish"
            return httpx.Response(200, json={"status": "UNCONFIRMED", "scene": "answer-publish"})
        return httpx.Response(code)

    client = MainServiceClient("http://main.test", "t", 1, httpx.MockTransport(handler))
    writer = HTTPReplyWriter(client)
    try:
        with pytest.raises(ReplyWriteError) as caught:
            await writer.write_reply(
                GeneratedReply(
                    post_id=7,
                    content="答复",
                    entry_kind="post",
                    is_post_answer=True,
                    idempotency_key=key,
                )
            )
        assert caught.value.definite_not_committed is definite
        status = await writer.query_submission_status("answer-publish", key)
        assert status.status == "UNCONFIRMED" and not status.committed
    finally:
        await client.aclose()


async def test_audit_migrates_old_rows_and_uses_post_success_only(tmp_path) -> None:
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE decisions (
                id INTEGER PRIMARY KEY, comment_id INTEGER NOT NULL, decision TEXT NOT NULL,
                mode TEXT, reason TEXT NOT NULL, created_at TEXT NOT NULL
            );
            INSERT INTO decisions VALUES (1, 23, 'replied', NULL, 'old', '2026-11-29');
        """)
    audit = SQLiteAudit(str(path))
    await audit.record(DecisionLogEntry(post_id=7, decision="replied", reason="comment"))
    await audit.record(
        DecisionLogEntry(post_id=7, entry_kind="post", decision="failed", reason="failed")
    )
    assert not await audit.has_post_replied(7)
    await audit.record(
        DecisionLogEntry(
            post_id=7,
            entry_kind="post",
            decision="replied",
            reason="ok",
            tokens_in=19,
            tokens_out=8,
        )
    )
    assert await audit.has_post_replied(7)
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT reason, tokens_in, tokens_out FROM decisions ORDER BY id"
        ).fetchall() == [
            ("old", None, None),
            ("comment", None, None),
            ("failed", None, None),
            ("ok", 19, 8),
        ]


async def test_nullable_post_summary_jackson_occurred_at_and_http_429_non_definite() -> None:
    from quanta_bot.pipeline.ports import PostSummary
    from quanta_bot.pipeline.trigger import PostTriggerEvent

    post = PostSummary.model_validate(
        {
            "postId": 1,
            "userId": 2,
            "title": None,
            "content": "正文",
            "images": None,
            "createTime": None,
        }
    )
    assert post.create_time == ""
    assert post.title == ""
    assert post.images == ()

    event = PostTriggerEvent.model_validate(
        {
            "eventId": "ev-array",
            "postId": 10,
            "authorUserId": 20,
            "contentType": 2,
            "title": "标题",
            "content": "正文内容不少于十个字",
            "occurredAt": [2026, 11, 30, 14, 30],
        }
    )
    assert event.occurred_at == "2026-11-30T14:30:00+08:00"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"code": "429", "msg": "rate limited"})

    client = MainServiceClient(
        "http://main.test", "token", 5.0, transport=httpx.MockTransport(handler)
    )
    writer = HTTPReplyWriter(client)
    reply = GeneratedReply(
        post_id=10,
        content="[框框·AI 学长] 回答内容",
        entry_kind="post",
        is_post_answer=True,
        idempotency_key=str(uuid4()),
    )
    with pytest.raises(ReplyWriteError) as exc_info:
        await writer.write_reply(reply)
    assert getattr(exc_info.value, "definite_not_committed", None) is False
    await client.aclose()
