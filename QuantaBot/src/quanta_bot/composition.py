"""composition —— 装配根（全仓库唯一可 import 一切的模块，AGENTS.md §4.1 例外）。

职责：读 Settings → 按依赖逐项构建实现（fake_mode 总开关 + 缺配置即降级）→ 组装 Runtime。
边界：不含业务逻辑；真模式降级路径全部 WARNING 留痕；写库无降级——main_service 未配置用诚实占位
      （UnimplementedReplyWriter，调用即 failed），绝不静默假装。
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from qdrant_client import AsyncQdrantClient

from quanta_bot.consumer import CommentEventConsumer, PostEventConsumer
from quanta_bot.crosscutting.breaker import BreakerSet, CircuitBreaker
from quanta_bot.crosscutting.killswitch import ControlPlane
from quanta_bot.infra.audit_db import SQLiteAudit
from quanta_bot.infra.content_sync import ContentSyncClient, KnowledgeSyncWorker
from quanta_bot.infra.deepseek import DeepSeekClient, FakeLLM
from quanta_bot.infra.embedding import QwenEmbeddingClient
from quanta_bot.infra.kv import InMemoryKV, RedisKV
from quanta_bot.infra.main_service import (
    FakeCommentTreeFetcher,
    FakeReplyWriter,
    HTTPCommentTreeFetcher,
    HTTPReplyWriter,
    MainServiceClient,
    MainServiceExperienceRetriever,
    UnimplementedReplyWriter,
)
from quanta_bot.infra.policy_markdown import PolicyMarkdownStore, PolicyMarkdownSyncWorker
from quanta_bot.infra.qdrant_content import QdrantContentIndex
from quanta_bot.infra.settings import Settings, resolve_data_path
from quanta_bot.infra.tracing import LangfuseTracer, NullTracer
from quanta_bot.pipeline.context import LLMSummarizer
from quanta_bot.pipeline.persona import PersonaLibrary
from quanta_bot.pipeline.pipeline import PipelineDeps
from quanta_bot.pipeline.policy_nav import PolicyMarkdownNavigator
from quanta_bot.pipeline.ports import RunTracer

logger = logging.getLogger(__name__)


@dataclass
class Runtime:
    """运行时包（deps + 资源回收 + 控制面轮询 + 消费者托管；server lifespan 托管）。"""

    deps: PipelineDeps
    settings: Settings
    control_plane: ControlPlane
    rag: KnowledgeSyncWorker | None = None  # /admin/ingest 摄取栈（None=摄取未配置，端点 503）
    policy_sync: PolicyMarkdownSyncWorker | None = None  # 政策路 Markdown 双轨同步工作器
    consumer: CommentEventConsumer | None = None
    post_consumer: PostEventConsumer | None = None
    _closers: list[Callable[[], Awaitable[None]]] = field(default_factory=list)
    _consumer_task: asyncio.Task[None] | None = field(default=None, repr=False)
    _post_consumer_task: asyncio.Task[None] | None = field(default=None, repr=False)
    _knowledge_sync_task: asyncio.Task[None] | None = field(default=None, repr=False)
    _policy_sync_task: asyncio.Task[None] | None = field(default=None, repr=False)

    def start(self) -> None:
        """启动后台任务（真模式：控制面轮询 + 评论/新帖 MQ 消费者 + 政策/知识同步）。"""
        if not self.settings.fake_mode:
            self.control_plane.start_polling()
            if self.consumer is not None:
                self._consumer_task = asyncio.create_task(self.consumer.run_forever())
            if self.post_consumer is not None:
                self._post_consumer_task = asyncio.create_task(self.post_consumer.run_forever())
            if self.policy_sync is not None and self.settings.knowledge_sync_enabled:
                self._policy_sync_task = asyncio.create_task(self.policy_sync.run_forever())
            if self.rag is not None and self.settings.knowledge_sync_enabled:
                self._knowledge_sync_task = asyncio.create_task(self.rag.run_forever())

    async def aclose(self) -> None:
        """收尾：停消费者/轮询 + 逐项释放客户端（幂等）。"""
        if self._consumer_task is not None:
            self._consumer_task.cancel()
            self._consumer_task = None
        if self.post_consumer is not None:
            await self.post_consumer.aclose()
        if self._post_consumer_task is not None:
            post_task = self._post_consumer_task
            self._post_consumer_task = None
            post_task.cancel()
            try:
                await post_task
            except asyncio.CancelledError:
                pass
        if self._policy_sync_task is not None:
            policy_task = self._policy_sync_task
            self._policy_sync_task = None
            policy_task.cancel()
            try:
                await policy_task
            except asyncio.CancelledError:
                pass
        if self._knowledge_sync_task is not None:
            knowledge_task = self._knowledge_sync_task
            self._knowledge_sync_task = None
            knowledge_task.cancel()
            try:
                await knowledge_task
            except asyncio.CancelledError:
                pass
        self.control_plane.stop_polling()
        for closer in self._closers:
            try:
                await closer()
            except Exception as exc:  # 收尾边界：单项清理失败不阻断其余项
                logger.warning("运行时收尾单项失败（继续清理其余项）：%s", exc)


def build_runtime(
    settings: Settings,
    *,
    tracer_factory: Callable[[Settings, RunTracer], RunTracer] | None = None,
) -> Runtime:
    """装配运行时：audit 恒为真 SQLite；其余按 fake_mode/配置逐项组装。"""
    audit = SQLiteAudit(str(resolve_data_path(settings.audit_db_path)))
    closers: list[Callable[[], Awaitable[None]]] = []
    main_service: MainServiceClient | None = None

    if settings.fake_mode:
        kv: InMemoryKV | RedisKV = InMemoryKV()
        llm = FakeLLM()
        light_llm = None  # M5：fake 模式无轻模型（eval 由 runner 按用例注入 fake）
        tracer = NullTracer()
        writer = FakeReplyWriter()
        tree = FakeCommentTreeFetcher()
    else:
        # ---- 真模式：逐项真接，缺配置即降级（技术选型「空值即关闭/降级」）----
        if settings.redis_url:
            kv = RedisKV(settings.redis_url, settings.redis_timeout_seconds)
            closers.append(kv.aclose)
        else:
            logger.warning("redis_url 未配置——kv 降级为内存版（幂等仅进程内，重启即失）")
            kv = InMemoryKV()
        if settings.deepseek_api_key:
            llm = DeepSeekClient(
                settings.deepseek_base_url,
                settings.deepseek_api_key,
                settings.deepseek_model,
                settings.llm_timeout_seconds,
                enable_thinking=settings.deepseek_enable_thinking,
            )
            closers.append(llm.aclose)
        else:
            logger.warning("deepseek_api_key 未配置——LLM 降级为 FakeLLM（固定文本）")
            llm = FakeLLM()
        # M5 轻模型（吃紧档生成专用；三项配置齐才建，缺任一 = None 回落主模型）
        light_llm: DeepSeekClient | None = None
        if settings.light_llm_base_url and settings.light_llm_api_key and settings.light_llm_model:
            light_llm = DeepSeekClient(
                settings.light_llm_base_url,
                settings.light_llm_api_key,
                settings.light_llm_model,
                settings.llm_timeout_seconds,
                enable_thinking=False,  # Qwen 吃紧档使用非思考模式，避免默认长推理耗时。
            )
            closers.append(light_llm.aclose)
        else:
            logger.warning("轻模型配置不全——成本吃紧档将回落主模型")
        if settings.langfuse_public_key and settings.langfuse_secret_key:
            tracer = LangfuseTracer(
                settings.langfuse_public_key,
                settings.langfuse_secret_key,
                settings.langfuse_host,
                environment=settings.app_env,
                cny_per_usd=settings.langfuse_cny_per_usd,
            )
            closers.append(tracer.aclose)
        else:
            logger.warning("langfuse 密钥未配置——tracing 降级为 NullTracer（不上报）")
            tracer = NullTracer()
        # 评论树（C-2）：main_service 配置齐 → 真客户端（main_service 暂存供写库复用同一 client）；
        # 缺配置 → fake 降级 WARNING 留痕
        if settings.main_service_base_url and settings.main_service_token:
            main_service = MainServiceClient(
                settings.main_service_base_url,
                settings.main_service_token,
                settings.main_service_timeout_seconds,
            )
            closers.append(main_service.aclose)
            tree = HTTPCommentTreeFetcher(main_service, settings.main_service_bot_user_id)
        else:
            logger.warning(
                "main_service 未配置——评论树降级为 fake（[C-2] 真接口随 demo0 D5 落地联调）"
            )
            tree = FakeCommentTreeFetcher()
        # 写库（C-5）：与评论树共享 MainServiceClient；缺配置 → 诚实占位（调用即 failed）
        if settings.main_service_base_url and settings.main_service_token:
            writer = HTTPReplyWriter(main_service)  # 与 Task 15 同一 client 实例
        else:
            logger.warning("main_service 未配置——写库为诚实占位（调用即 failed，绝不假装成功）")
            writer = UnimplementedReplyWriter()

    if tracer_factory is not None:
        tracer = tracer_factory(settings, tracer)
        closer = getattr(tracer, "aclose", None)
        if closer is not None and closer not in closers:
            closers.append(closer)

    # 人格库启动即读 prompts/（缺失=启动失败，人格不完整不上线）
    persona = PersonaLibrary()
    summarizer = LLMSummarizer(llm)
    knowledge_source = None
    policy_sync: PolicyMarkdownSyncWorker | None = None
    policy_navigator: PolicyMarkdownNavigator | None = None
    experience_retriever: MainServiceExperienceRetriever | None = None
    rag_stack = None
    if not settings.fake_mode and main_service is not None:
        knowledge_source = ContentSyncClient(main_service)
        policy_store = PolicyMarkdownStore(resolve_data_path(settings.policy_markdown_dir))
        policy_sync = PolicyMarkdownSyncWorker(
            knowledge_source,
            policy_store,
            interval_seconds=settings.policy_sync_interval_seconds,
            reconcile_interval_seconds=settings.policy_reconcile_interval_seconds,
        )
        policy_navigator = PolicyMarkdownNavigator(
            policy_store,
            light_llm or llm,
            max_topics=settings.policy_nav_max_topics,
            max_docs_per_topic=settings.policy_nav_max_docs_per_topic,
            max_doc_chars=settings.policy_nav_max_doc_chars,
            max_prompt_chars=settings.policy_nav_max_prompt_chars,
        )
        experience_retriever = MainServiceExperienceRetriever(
            main_service,
            timeout_seconds=settings.experience_search_timeout_seconds,
        )
    if (
        not settings.fake_mode
        and settings.qdrant_url
        and settings.embedding_base_url
        and settings.embedding_api_key
        and settings.embedding_model
        and main_service is not None
        and knowledge_source is not None
        and settings.qdrant_content_collection != "qb_content"
    ):
        embedding = QwenEmbeddingClient(
            settings.embedding_base_url,
            settings.embedding_api_key,
            settings.embedding_model,
            settings.embedding_timeout_seconds,
        )
        qdrant_client = AsyncQdrantClient(
            url=settings.qdrant_url, timeout=settings.qdrant_timeout_seconds
        )
        closers.extend((embedding.aclose, qdrant_client.close))
        content_index = QdrantContentIndex(
            qdrant_client, settings.qdrant_content_collection, embedding
        )
        rag_stack = KnowledgeSyncWorker(knowledge_source, content_index, settings.embedding_dim)
    elif not settings.fake_mode and knowledge_source is None:
        logger.warning("双路查证未配置，需主服务地址与 service token")

    leak_extra_patterns: tuple[tuple[str, str], ...] = ()
    if settings.main_service_base_url:
        leak_extra_patterns = (
            ("main_service_base_url", re.escape(settings.main_service_base_url)),
        )

    # M5 熔断三件（fake/真模式同构——纯内存态，无外部依赖）
    breakers = BreakerSet(
        llm=CircuitBreaker(
            "llm", settings.breaker_failure_threshold, settings.breaker_llm_open_seconds
        ),
        memory=CircuitBreaker(
            "memory", settings.breaker_failure_threshold, settings.breaker_memory_open_seconds
        ),
        main_service=CircuitBreaker(
            "main_service",
            settings.breaker_failure_threshold,
            settings.breaker_main_service_open_seconds,
        ),
    )

    control_plane = ControlPlane(kv, poll_seconds=settings.control_plane_poll_seconds)
    deps = PipelineDeps(
        kv=kv,
        audit=audit,
        reply_writer=writer,
        llm=llm,
        tracer=tracer,
        control_plane=control_plane,
        comment_tree=tree,
        persona=persona,
        summarizer=summarizer,
        bot_user_id=settings.main_service_bot_user_id or None,
        retriever=rag_stack,
        knowledge_source=knowledge_source,
        policy_navigator=policy_navigator,
        experience_retriever=experience_retriever,
        post_context_fetcher=tree,
        submission_status_checker=writer if isinstance(writer, HTTPReplyWriter) else None,
        policy_lookup_max_rounds=settings.policy_lookup_max_rounds,
        policy_lookup_timeout_seconds=settings.policy_lookup_timeout_seconds,
        experience_search_timeout_seconds=settings.experience_search_timeout_seconds,
        human_priority_window_seconds=settings.human_priority_window_seconds,
        post_lease_ttl_seconds=settings.post_lease_ttl_seconds,
        post_lease_renew_seconds=settings.post_lease_renew_seconds,
        post_life_user_cooldown_hours=settings.post_life_user_cooldown_hours,
        post_idempotency_ttl_days=settings.post_idempotency_ttl_days,
        post_min_text_chars=settings.post_min_text_chars,
        post_image_heavy_min_text_chars=settings.post_image_heavy_min_text_chars,
        llm_input_price_per_mtok=settings.llm_input_price_per_mtok,
        llm_output_price_per_mtok=settings.llm_output_price_per_mtok,
        cost_key_ttl_hours=settings.cost_key_ttl_hours,
        rag_fragment_limit=settings.rag_fragment_limit,
        summary_cache_ttl_hours=settings.summary_cache_ttl_hours,
        chain_summary_timeout_seconds=settings.chain_summary_timeout_seconds,
        leak_extra_patterns=leak_extra_patterns,
        breakers=breakers,  # M5：三份熔断器（Settings 档装配注入）
        llm_light=light_llm,  # M5：轻模型（fake 模式 None；真模式三项配置齐才建）
        light_llm_input_price_per_mtok=settings.light_llm_input_price_per_mtok,
        light_llm_output_price_per_mtok=settings.light_llm_output_price_per_mtok,
        cost_tight_threshold_li=settings.cost_tight_threshold_li,
        cost_exhausted_threshold_li=settings.cost_exhausted_threshold_li,
        post_reply_limit=settings.post_reply_limit,
        post_rate_window_hours=settings.post_rate_window_hours,
        user_daily_limit=settings.user_daily_limit,
    )
    consumer: CommentEventConsumer | None = None
    post_consumer: PostEventConsumer | None = None
    if not settings.fake_mode and settings.mq_url:
        consumer = CommentEventConsumer(settings.mq_url, deps, control_plane)  # 用来启动消费者任务
        post_consumer = PostEventConsumer(
            settings.mq_url,
            deps,
            control_plane,
            concurrency=settings.post_consumer_concurrency,
            max_retries=settings.post_consumer_max_retries,
            lease_max_defers=settings.post_lease_max_defers,
        )
    elif not settings.fake_mode:
        logger.warning("mq_url 未配置——MQ 消费者未启动（[C-1] 真事件随 demo0 D4 落地）")
    return Runtime(
        deps=deps,
        settings=settings,
        control_plane=control_plane,
        rag=rag_stack,
        policy_sync=policy_sync,
        consumer=consumer,
        post_consumer=post_consumer,
        _closers=closers,
    )
