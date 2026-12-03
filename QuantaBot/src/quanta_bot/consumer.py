"""评论串行消费与新帖有界消费。主站声明交换机和队列，本模块只消费及转发重试。"""

import asyncio
import json
import logging

import aio_pika
from pamqp.commands import Basic
from pydantic import ValidationError

from quanta_bot.crosscutting.killswitch import ControlPlane
from quanta_bot.crosscutting.ports import DecisionLogEntry
from quanta_bot.crosscutting.trace_context import (
    is_valid_event_id,
    resolve_trace_id,
    trace_scope,
)
from quanta_bot.pipeline.pipeline import (
    PipelineDeps,
    PostLeaseConflict,
    PostRetryError,
    run,
    run_post,
)
from quanta_bot.pipeline.trigger import PostTriggerEvent, TriggerEvent

logger = logging.getLogger(__name__)

# C-1 契约拓扑（demo0 声明；bot 侧被动消费，不声明）
QUANTABOT_QUEUE = "quantabot.comment.queue"

# 断线/拓扑未就绪重连间隔（demo0 D4 未落地期间为常态——优雅等待）
_RECONNECT_SECONDS = 5.0


class CommentEventConsumer:
    """C-1 评论事件消费者（composition 注入 deps；run_forever 由 lifespan 托管）。"""

    def __init__(
        self,
        mq_url: str,
        deps: PipelineDeps,
        control_plane: ControlPlane,
        poll_seconds: float = 5.0,
    ) -> None:
        self._mq_url = mq_url
        self._deps = deps
        self._control_plane = control_plane
        self._poll_seconds = poll_seconds

    async def run_forever(self) -> None:
        """连接-消费主循环（断线重连；lifespan cancel 退出）。"""
        while True:
            try:
                connection = await aio_pika.connect(self._mq_url)  # 连接MQ服务器
                async with connection:
                    channel = await connection.channel()
                    await channel.set_qos(prefetch_count=1)
                    queue = await channel.get_queue(QUANTABOT_QUEUE, ensure=False)
                    async with queue.iterator() as queue_iter:
                        async for message in queue_iter:
                            await self._handle(message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # 连接/拓扑未就绪：优雅等待重试
                logger.warning("MQ 消费中断（%.0fs 后重连）：%s", _RECONNECT_SECONDS, exc)
                await asyncio.sleep(_RECONNECT_SECONDS)

    async def _handle(self, message: aio_pika.IncomingMessage) -> None:
        """单条消息处理：kill 暂停 → 契约校验 → pipeline → ack。"""
        headers = getattr(message, "headers", None) or {}
        header_trace_id = _header_value(headers, "x-request-id")
        header_event_id = _header_value(headers, "x-event-id")
        body_event_id = _body_event_id(message.body)
        event_id = (
            header_event_id
            if is_valid_event_id(header_event_id)
            else body_event_id
            if is_valid_event_id(body_event_id)
            else None
        )
        trace_id = resolve_trace_id(header_trace_id, event_id)

        with trace_scope(trace_id, event_id):
            logger.info("mq_message_started")
            # kill 暂停（G5）：不 ack 持有消息等待恢复（prefetch=1 backpressure）
            while self._control_plane.snapshot.kill:
                await asyncio.sleep(self._poll_seconds)
            try:
                event = TriggerEvent.model_validate(json.loads(message.body))
            except (json.JSONDecodeError, UnicodeDecodeError, ValidationError) as exc:
                # 毒丸：契约不符丢弃 + 决策日志留痕（comment_id 未知用 0 哨兵）
                logger.warning("消息契约不符（丢弃）：%s", type(exc).__name__)
                await self._deps.audit.record(
                    DecisionLogEntry(
                        comment_id=0,
                        decision="failed",
                        mode=None,
                        reason=f"消息契约不符丢弃：{type(exc).__name__}",
                    )
                )
                await message.ack()
                return
            try:
                # Pydantic 校验后的 eventId 优先，保证旧消息无 header 时仍稳定关联。
                if event_id is None and is_valid_event_id(event.event_id):
                    with trace_scope(trace_id, event.event_id):
                        decision = await run(event, self._deps)
                else:
                    decision = await run(event, self._deps)
                logger.info(
                    "bot_pipeline_completed commentId=%s decision=%s",
                    event.comment_id,
                    decision,
                )
            except Exception as exc:  # 消费兜底：管线未覆盖异常记 failed（静默不回）
                logger.warning("管线异常兜底（记 failed）：%s", type(exc).__name__, exc_info=True)
                await self._deps.audit.record(
                    DecisionLogEntry(
                        comment_id=event.comment_id,
                        decision="failed",
                        mode=None,
                        reason=f"消费者兜底：{type(exc).__name__}",
                    )
                )
            await message.ack()  # 成功 ack 消息，确认处理完成
            logger.info("mq_message_acked commentId=%s", event.comment_id)


def _header_value(headers: object, name: str) -> object | None:
    """大小写不敏感读取单值 MQ header；重复/容器值视为不可信。"""
    if not hasattr(headers, "items"):
        return None
    matches: list[object] = []
    for key, value in headers.items():
        if isinstance(key, bytes):
            try:
                key = key.decode("ascii")
            except UnicodeDecodeError:
                continue
        if isinstance(key, str) and key.lower() == name:
            matches.append(value)
    if len(matches) != 1 or isinstance(matches[0], (list, tuple, set, dict)):
        return None
    return matches[0]


def _body_event_id(body: bytes) -> str | None:
    """仅读取 JSON 根 eventId，毒丸/其他字段不进入日志上下文。"""
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    value = payload.get("eventId")
    return value if isinstance(value, str) else None


POST_QUEUE = "quantabot.post.queue"
POST_RETRY_EXCHANGE = "quantabot.post.retry.exchange"
POST_RETRY_ROUTING_KEY = "quantabot.post.retry"


class PostEventConsumer:
    """独立通道上的新帖消费。冷场窗口占自己的并发额度。"""

    def __init__(
        self,
        mq_url: str,
        deps: PipelineDeps,
        control_plane: ControlPlane | None = None,
        *,
        concurrency: int = 20,
        max_retries: int = 3,
        lease_max_defers: int = 15,
    ) -> None:
        if concurrency <= 0:
            raise ValueError("新帖消费者并发数必须大于 0")
        self._mq_url = mq_url
        self._deps = deps
        self._concurrency = concurrency
        self._max_retries = max_retries
        self._lease_max_defers = lease_max_defers
        self._slots = asyncio.Semaphore(concurrency)
        self._tasks: set[asyncio.Task[None]] = set()
        self._runner: asyncio.Task[None] | None = None
        self._closed = False

    async def run_forever(self) -> None:
        """启用 publisher confirms；应用关闭时先取消在途任务，再关闭连接。"""
        self._runner = asyncio.current_task()
        try:
            while not self._closed:
                try:
                    connection = await aio_pika.connect(self._mq_url)
                    async with connection:
                        channel = await connection.channel(
                            publisher_confirms=True, on_return_raises=True
                        )
                        await channel.set_qos(prefetch_count=self._concurrency)
                        queue = await channel.get_queue(POST_QUEUE, ensure=False)
                        retry_exchange = await channel.get_exchange(
                            POST_RETRY_EXCHANGE, ensure=False
                        )
                        async with queue.iterator() as messages:
                            try:
                                async for message in messages:
                                    await self._slots.acquire()
                                    task = asyncio.create_task(
                                        self._handle(message, retry_exchange)
                                    )
                                    self._tasks.add(task)
                                    task.add_done_callback(self._task_finished)
                            finally:
                                await self._cancel_tasks()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("新帖 MQ 消费中断，将重连")
                    await asyncio.sleep(_RECONNECT_SECONDS)
        finally:
            self._runner = None

    async def aclose(self) -> None:
        self._closed = True
        runner = self._runner
        if runner is not None and runner is not asyncio.current_task():
            runner.cancel()
            await asyncio.gather(runner, return_exceptions=True)
        await self._cancel_tasks()

    async def _cancel_tasks(self) -> None:
        active = tuple(self._tasks)
        for task in active:
            task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)

    def _task_finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        self._slots.release()
        if not task.cancelled() and (exc := task.exception()) is not None:
            logger.error("新帖 MQ 处理失败", exc_info=exc)

    async def _handle(
        self,
        message: aio_pika.IncomingMessage,
        retry_exchange: aio_pika.abc.AbstractExchange,
    ) -> None:
        headers = message.headers or {}
        try:
            event = PostTriggerEvent.model_validate_json(message.body)
            if event.event_type != "BOT_POST_PUBLISHED":
                raise ValueError("不是新帖过审事件")
        except ValueError as exc:
            logger.warning("新帖事件契约不符：%s", type(exc).__name__)
            try:
                await self._deps.audit.record(
                    DecisionLogEntry(
                        entry_kind="post", decision="failed", reason="新帖消息契约不符"
                    )
                )
            finally:
                await message.reject(requeue=False)
            return
        header_event_id = _header_value(headers, "x-event-id")
        event_id = header_event_id if is_valid_event_id(header_event_id) else event.event_id
        trace_id = resolve_trace_id(_header_value(headers, "x-request-id"), event_id)
        with trace_scope(trace_id, event_id):
            try:
                await run_post(event, self._deps)
            except PostLeaseConflict:
                await self._retry(
                    message,
                    retry_exchange,
                    headers,
                    "x-lease-defer-count",
                    self._lease_max_defers,
                )
            except PostRetryError:
                await self._retry(
                    message,
                    retry_exchange,
                    headers,
                    "x-retry-count",
                    self._max_retries,
                )
            except Exception:
                logger.exception("新帖管线异常 postId=%s", event.post_id)
                await self._retry(
                    message,
                    retry_exchange,
                    headers,
                    "x-retry-count",
                    self._max_retries,
                )
            else:
                await message.ack()

    async def _retry(
        self,
        message: aio_pika.IncomingMessage,
        exchange: aio_pika.abc.AbstractExchange,
        headers: dict,
        counter: str,
        limit: int,
    ) -> None:
        value = _header_value(headers, counter)
        try:
            count = max(0, int(value)) if isinstance(value, (int, str, bytes)) else 0
        except ValueError:
            count = 0
        if count >= limit:
            await message.reject(requeue=False)
            return
        forwarded = {
            key: value
            for key, value in headers.items()
            if (key.decode("ascii", errors="replace") if isinstance(key, bytes) else key).lower()
            != counter
        }
        forwarded[counter] = count + 1
        try:
            confirmation = await exchange.publish(
                aio_pika.Message(
                    message.body,
                    headers=forwarded,
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                    content_type=getattr(message, "content_type", None) or "application/json",
                    message_id=getattr(message, "message_id", None),
                ),
                routing_key=POST_RETRY_ROUTING_KEY,
                mandatory=True,
            )
            if confirmation is not True and not isinstance(confirmation, Basic.Ack):
                raise RuntimeError("新帖重投没有获得 broker 确认")
        except Exception:
            logger.exception("新帖重投失败，重新排队原消息")
            await message.reject(requeue=True)
            return
        await message.ack()
