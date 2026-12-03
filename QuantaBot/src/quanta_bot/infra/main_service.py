"""infra/main_service —— 主服务契约客户端（M1：写库 fake；M2：httpx 真客户端；M3：C-2② tree 分页 + fake 参数化）。

职责：fake_mode 下提供 ReplyWriter 的内存假实现（记录调用供集成测试断言）、
      CommentTreeFetcher 的内存 fake 评论树（可注入数据——eval runner 消费；缺省占位线程）。
边界：M2 起本文件承载写库/检索/评论树/审核四个真客户端（httpx+Pydantic 契约校验）；
      禁止直连数据库（红线 §0.5——真实现走主服务 HTTP 入口）。
"""

import asyncio
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, TypeAdapter

from quanta_bot.crosscutting.trace_context import current_trace_id
from quanta_bot.pipeline.generation import GeneratedReply, validate_submission_key
from quanta_bot.pipeline.ports import (
    AnswerSummary,
    CommentFetchError,
    CommentNode,
    KnowledgeDocument,
    PostContextSnapshot,
    PostSummary,
    PostThread,
    ReplyWriteError,
    SubmissionStatus,
)
from quanta_bot.pipeline.trigger import TriggerEvent


class MainServiceError(Exception):
    """主服务调用失败（Result 业务码非成功；HTTP 层错误由 httpx 异常表达）。"""

    def __init__(self, message: str, code: object = None) -> None:
        super().__init__(message)
        self.code = code


class MainServiceClient:
    """demo0 同步接口基座（C-5 service token 鉴权；httpx 直调）。"""

    def __init__(
        self,
        base_url: str,
        token: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout_seconds,
            headers={"Authorization": f"Bearer {token}"},
            transport=transport,
        )

    async def get_json(
        self,
        path: str,
        params: dict[str, object] | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> object:
        """GET 并剥 demo0 Result 外壳（成功返回 data）。

        [联调校准点] 外壳与成功码形状按 demo0 现有接口惯例（code/msg/data）；
        D1-D7 落地联调时如实际不同，改此处一处即可（所有 /bot/* 接口共用本基座）。
        """
        resp = await self._http.get(path, params=params, headers=_trace_headers(idempotency_key))
        resp.raise_for_status()
        return _unwrap_result(resp.json())

    async def post_json(
        self, path: str, payload: dict[str, object], *, idempotency_key: str | None = None
    ) -> object:
        """POST 并剥壳（写库用，Task 16）。"""
        resp = await self._http.post(path, json=payload, headers=_trace_headers(idempotency_key))
        resp.raise_for_status()
        return _unwrap_result(resp.json())

    async def aclose(self) -> None:
        await self._http.aclose()


def _trace_headers(idempotency_key: str | None = None) -> dict[str, str]:
    """为本次请求创建局部关联 header，不修改共享 AsyncClient 默认 headers。"""
    trace_id = current_trace_id()
    headers = {"X-Request-Id": trace_id} if trace_id else {}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _unwrap_result(body: object) -> object:
    """剥 Result 外壳：code 非成功 → MainServiceError；无外壳结构 → 原样返回（宽容校准期）。"""
    if isinstance(body, dict) and "code" in body:
        if body.get("code") not in (200, 0, "200", "0"):
            raise MainServiceError(f"主服务业务失败：{body.get('msg')}", body.get("code"))

        return body.get("data")
    return body


class HTTPCommentTreeFetcher:
    """读取可见回复链，按需请求全帖楼层。"""

    def __init__(self, client: MainServiceClient, bot_user_id: int) -> None:
        self._client = client
        self._bot_user_id = bot_user_id

    async def fetch_post_context(self, post_id: int) -> PostContextSnapshot | None:
        try:
            data = await self._client.get_json(
                "/bot/comment/post-context", params={"postId": post_id}
            )
            if data is None:
                return None
            snapshot = PostContextSnapshot.model_validate(data)
        except MainServiceError as exc:
            # 该端点对不可见帖子返回 Result 400，并使用固定业务消息。
            if str(exc.code) == "404" or (
                str(exc.code) == "400" and str(exc) == "主服务业务失败：帖子不存在或不可见"
            ):
                return None
            raise CommentFetchError(f"新帖现场读取失败：{exc}") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise CommentFetchError(f"新帖现场读取失败：{exc}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise CommentFetchError(f"新帖现场读取失败：{exc}") from exc
        if snapshot.post.post_id != post_id:
            raise CommentFetchError("新帖现场与请求帖子不匹配")
        return snapshot

    async def fetch_context(self, event: TriggerEvent) -> PostThread:
        try:
            # C-2① 评论+父级链+主楼摘要
            chain_data = await self._client.get_json(
                "/bot/comment/chain", params={"commentId": event.comment_id}
            )
            parsed = CommentChainResponse.model_validate(chain_data)
        except (httpx.HTTPError, MainServiceError, ValueError) as exc:
            raise CommentFetchError(f"评论链拉取失败：{exc}") from exc
        if (
            parsed.post.post_id != event.post_id
            or not parsed.chain
            or parsed.chain[-1].comment_id != event.comment_id
            or parsed.chain[-1].user_id != event.commenter_user_id
        ):
            raise CommentFetchError("评论链与触发事件不匹配")
        answer = parsed.answer
        if (answer.answer_id if answer else None) != event.answer_id or (
            answer and answer.question_id != event.post_id
        ):
            raise CommentFetchError("当前回答不可用或与触发事件不匹配")
        return PostThread(
            post=parsed.post,
            answer=answer,
            chain=tuple(self._mark_ai(node) for node in parsed.chain),
        )

    async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
        """C-2② 全量楼层（分页循环拉满 total——近远区分区与远区摘要的数据源）。"""
        collected: list[CommentNode] = []
        page_num, page_size = 1, 50
        while True:
            try:
                # ① 逐页拉取（sortType=asc：楼层按时间正序，拼接后即天然有序）
                data = await self._client.get_json(
                    "/bot/comment/tree",
                    params={
                        "postId": post_id,
                        "pageNum": page_num,
                        "pageSize": page_size,
                        "sortType": "asc",
                    },
                )
                # ② get_json 已剥 Result 外壳，此处直接做 DTO 校验（与 fetch_context 同口径）
                parsed = CommentTreePage.model_validate(data)
            except (httpx.HTTPError, MainServiceError, ValueError) as exc:
                raise CommentFetchError(f"楼层拉取失败（tree 第{page_num}页）：{exc}") from exc
            collected.extend(parsed.list)
            # ③ 取满 total 即止；空页防御——total 虚高时不死循环
            if len(collected) >= parsed.total or not parsed.list:
                return tuple(self._mark_ai(node) for node in collected)
            page_num += 1

    def _mark_ai(self, node: CommentNode) -> CommentNode:
        """按 user_id==bot 标记 AI 发言（客户端本地判定，不依赖服务端字段）。"""
        if node.user_id == self._bot_user_id and not node.is_ai:
            return node.model_copy(update={"is_ai": True})
        return node


_EXPERIENCE_DOCUMENTS = TypeAdapter(tuple[KnowledgeDocument, ...])


class MainServiceExperienceRetriever:
    """使用共享 HTTP 连接池调用主站的已采纳回答检索。"""

    def __init__(self, client: MainServiceClient, timeout_seconds: float = 5.0) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def search_experiences(
        self, query: str, *, limit: int = 3, exclude_post_id: int | None = None
    ) -> tuple[KnowledgeDocument, ...]:
        async with asyncio.timeout(self._timeout_seconds):
            data = await self._client.post_json(
                "/bot/rag/experience/search",
                {"query": query, "limit": limit, "excludeContentId": exclude_post_id},
            )
            return _EXPERIENCE_DOCUMENTS.validate_python(data)


class _HTTPReplyWriteError(ReplyWriteError):
    def __init__(self, message: str, *, definite_not_committed: bool) -> None:
        super().__init__(message)
        self.definite_not_committed = definite_not_committed


class HTTPReplyWriter:
    """通过主站评论或回答写入口提交，并查询同一幂等凭证的状态。

    机审语义（C-6）：提交成功≠最终可见——demo0 异步 AI 机审驳回则回复不可见（由 demo0 链路
    自动处理，bot 侧无同步感知；决策日志 replied 口径=「已提交写库」）。
    """

    _PATHS = {"comment-send": "/comment/send", "answer-publish": "/answer/publish"}

    def __init__(self, client: MainServiceClient) -> None:
        self._client = client

    async def write_reply(self, reply: GeneratedReply) -> None:
        scene, payload = reply.submission()
        key = reply.idempotency_key if reply.idempotency_key is not None else str(uuid4())
        try:
            validate_submission_key(key)
        except ValueError as exc:
            raise _HTTPReplyWriteError(str(exc), definite_not_committed=True) from exc
        await self._post_with_retry(self._PATHS[scene], payload, key)

    async def _post_with_retry(self, path: str, payload: dict[str, object], key: str) -> None:
        try:
            try:
                await self._client.post_json(path, payload, idempotency_key=key)
            except httpx.ConnectError:
                # 建立连接失败可以立即重试一次。已发出后的未知结果交管线查凭证。
                await self._client.post_json(path, payload, idempotency_key=key)
        except (httpx.HTTPError, MainServiceError, ValueError) as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                code = exc.response.status_code
                definite = 400 <= code < 500 and code not in (409, 429)
            elif isinstance(exc, MainServiceError):
                code = str(exc.code)
                definite = code not in ("409", "429") and not code.startswith("5")
            else:
                definite = False
            raise _HTTPReplyWriteError(
                f"主服务写库失败：{exc}", definite_not_committed=definite
            ) from exc

    async def query_submission_status(
        self, scene: str, idempotency_key: str
    ) -> SubmissionStatus | None:
        validate_submission_key(idempotency_key)
        data = await self._client.get_json(
            "/submission/status", params={"scene": scene}, idempotency_key=idempotency_key
        )
        if data is None:
            return None
        status = SubmissionStatus.model_validate(data)
        if status.scene not in (None, scene) or status.token not in (None, idempotency_key):
            raise MainServiceError("主服务返回的提交凭证与请求不匹配")
        return status


class CommentChainResponse(BaseModel):
    """[C-2① 联调校准点] chain 接口响应（demo0 D5 实施时对齐字段名）。"""

    model_config = ConfigDict(populate_by_name=True)

    post: PostSummary
    answer: AnswerSummary | None = None
    chain: tuple[CommentNode, ...] = ()


class CommentTreePage(BaseModel):
    """[C-2② 联调校准点] tree 分页响应（demo0 D5 强类型 DTO 对齐字段名）。"""

    model_config = ConfigDict(populate_by_name=True)

    total: int = 0
    list: tuple[CommentNode, ...] = ()


class FakeReplyWriter:
    """内存 fake（集成测试断言 written 列表 = 写库调用记录）。"""

    def __init__(self) -> None:
        self.written: list[GeneratedReply] = []

    async def write_reply(self, reply: GeneratedReply) -> None:
        self.written.append(reply)


class UnimplementedReplyWriter:
    """真模式写库占位（main_service 未配置时；C-5 契约已对齐，真客户端=Task 16 HTTPReplyWriter）：
    调用即抛 ReplyWriteError，由管线记 failed。

    诚实口径：绝不静默假装写库成功（红线 §0.5 精神）。
    """

    async def write_reply(self, reply: GeneratedReply) -> None:
        raise ReplyWriteError("写库真客户端未接入（[Phase 0 对齐点 P0-5]，Tranche B 落地）")


class FakeCommentTreeFetcher:
    """内存 fake（可注入数据——集成测试/eval runner 用；缺省沿用 M2 固定形态）。"""

    def __init__(
        self,
        post: PostSummary | None = None,
        chain: tuple[CommentNode, ...] = (),
        floors: tuple[CommentNode, ...] = (),
        bot_history: tuple[CommentNode, ...] = (),
        answer: AnswerSummary | None = None,
        post_context: PostContextSnapshot | None = None,
    ) -> None:
        self._post = post
        self._chain = chain
        self._floors = floors
        self._bot_history = bot_history
        self._answer = answer
        self._post_context = post_context

    async def fetch_post_context(self, post_id: int) -> PostContextSnapshot | None:
        if self._post_context is not None and self._post_context.post.post_id == post_id:
            return self._post_context
        if self._post is not None and self._post.post_id == post_id:
            return PostContextSnapshot(post=self._post)
        return None

    async def fetch_context(self, event: TriggerEvent) -> PostThread:
        # 注入形态：post 非空即按注入数据原样返回（eval runner 消费）
        if self._post is not None:
            return PostThread(
                post=self._post,
                answer=self._answer,
                chain=self._chain,
                bot_history=self._bot_history,
            )
        # 缺省沿用 M2 固定形态（既有测试与 composition fake 装配不破）
        post = PostSummary(
            post_id=event.post_id,
            author_user_id=1,
            title="占位主楼",
            content="（M2 fake 评论树：主楼内容占位）",
        )
        chain = (
            CommentNode(
                comment_id=event.comment_id,
                parent_id=event.parent_id,
                reply_comment_id=event.reply_comment_id,
                user_id=event.commenter_user_id,
                content=event.content,
            ),
        )
        return PostThread(post=post, answer=self._answer, chain=chain)

    async def fetch_floors(self, post_id: int) -> tuple[CommentNode, ...]:
        # 注入楼层原样返回（分区/摘要数据源；post_id 仅为对齐端口签名——fake 单帖数据不筛帖）
        return self._floors
