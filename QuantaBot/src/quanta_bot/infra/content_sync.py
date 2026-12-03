"""infra/content_sync —— RAG 内容源（C-3 改形契约：内容源同步消费归 bot）。

职责：ContentSyncClient（GET /bot/content/sync 增量拉社区内容——[C-3 契约形状，demo0 D6 落地后
      联调校准]）；FakeContentSource（合成样本——政策 3 条 + 社区帖 5 条，合成测试数据非真实政策；
      真实政策源=GDUFS_skill 仓库灌入，见 M3 计划 Task 13 注记）；ingest_content（拉全量 →
      index.upsert_docs 的摄取编排）。
边界：政策文档通道（POST /bot/knowledge/policy-docs）的推送方向属 demo0 侧运营录入，
      bot 侧 M3 只消费同步接口；定时摄取不在 M3（手动端点触发，自动化归 M5）。
"""

import asyncio
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from quanta_bot.infra.main_service import MainServiceClient
from quanta_bot.pipeline.ports import KnowledgeCandidate, KnowledgeDocument, KnowledgeKind

if TYPE_CHECKING:
    from quanta_bot.infra.qdrant_content import QdrantContentIndex

logger = logging.getLogger(__name__)


class KnowledgePage(BaseModel):
    items: list[KnowledgeDocument]
    next_after_id: int = Field(alias="nextAfterId", ge=0)
    has_more: bool = Field(alias="hasMore")


class PolicyChangeRecord(BaseModel):
    """增量行键与业务文档键各自保留，墓碑可能只有行键。"""

    model_config = ConfigDict(populate_by_name=True)

    source_id: int = Field(alias="sourceId", gt=0)
    doc_id: str = Field(alias="docId", min_length=1)
    deleted: bool
    update_time: str = Field(alias="updateTime")
    doc: KnowledgeDocument | None = None

    @model_validator(mode="after")
    def _validate_snapshot(self) -> "PolicyChangeRecord":
        if self.deleted and self.doc is not None:
            raise ValueError("政策墓碑不能携带活跃快照")
        if not self.deleted and (
            self.doc is None
            or self.doc.doc_kind != "POLICY"
            or self.doc.source_id != self.source_id
        ):
            raise ValueError("政策增量缺少与行键一致的规范快照")
        return self


class PolicyChangePage(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: list[PolicyChangeRecord]
    has_more: bool = Field(alias="hasMore")
    next_update_time: str | None = Field(alias="nextUpdateTime")
    next_id: int = Field(alias="nextId", ge=0)


_KNOWLEDGE_DOCUMENTS = TypeAdapter(tuple[KnowledgeDocument, ...])


class SyncDoc(BaseModel):
    """同步文档；软删以 status=deleted 且 docId 不变进入同步流。"""

    model_config = ConfigDict(populate_by_name=True)

    doc_id: str = Field(default="", alias="docId")
    doc_kind: Literal["POLICY", "POST", "ANSWER"] = Field(alias="docKind")
    content_id: int | str | None = Field(default=None, alias="contentId")
    answer_id: int | str | None = Field(default=None, alias="answerId")
    title: str = ""
    content: str = ""
    create_time: str = Field(default="", alias="createTime")
    update_time: str = Field(default="", alias="updateTime")
    updated_at: str = Field(default="", alias="updatedAt")
    status: Literal["active", "deleted"] = "active"

    @model_validator(mode="before")
    @classmethod
    def _derive_compatibility_fields(cls, value: object) -> object:
        """用 C-3 权威 id/time 字段补齐旧 SyncDoc 形状，保持 Qdrant 点 id 稳定。"""
        if not isinstance(value, dict):
            return value
        normalized = dict(value)
        if not normalized.get("docId") and not normalized.get("doc_id"):
            answer_id = normalized.get("answerId", normalized.get("answer_id"))
            content_id = normalized.get("contentId", normalized.get("content_id"))
            if answer_id is not None and answer_id != "":
                normalized["docId"] = f"answer:{answer_id}"
            elif content_id is not None and content_id != "":
                normalized["docId"] = f"content:{content_id}"
        if not normalized.get("updatedAt") and not normalized.get("updated_at"):
            normalized["updatedAt"] = normalized.get("updateTime") or normalized.get("update_time")
        return normalized

    @model_validator(mode="after")
    def _validate_id_and_update_time(self) -> "SyncDoc":
        """同步记录必须有可复现的点 id；旧字段缺失时沿用 C-3 update/create 时间。"""
        if not self.doc_id:
            raise ValueError("SyncDoc 缺少 docId、contentId 或 answerId")
        if not self.updated_at:
            self.updated_at = self.update_time or self.create_time
        return self


class ContentSource(Protocol):
    """内容源端口（真客户端 / 合成 fake 同形状——摄取编排不感知差异）。"""

    async def fetch_sync(
        self, since: str, page_size: int = 50, page_num: int = 1
    ) -> tuple[list[SyncDoc], bool]: ...


class ContentSyncClient:
    """demo0 内容同步真客户端（复用 MainServiceClient.get_json——鉴权/剥壳同源）。"""

    def __init__(self, main_service: MainServiceClient) -> None:
        self._main_service = main_service

    async def fetch_policy_changes(
        self, after_update_time: str | None = None, after_id: int = 0, limit: int = 200
    ) -> PolicyChangePage:
        params: dict[str, object] = {"afterId": after_id, "limit": limit}
        if after_update_time is not None:
            params["afterUpdateTime"] = datetime.fromisoformat(after_update_time).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        data = await self._main_service.get_json("/bot/content/policies/changes", params=params)
        return PolicyChangePage.model_validate(data)

    async def fetch_sync(
        self, since: str, page_size: int = 50, page_num: int = 1
    ) -> tuple[list[SyncDoc], bool]:
        """单页拉取（分页循环由 ingest_content 编排；本方法保持单页语义便于测）。"""
        data = await self._main_service.get_json(
            "/bot/content/sync",
            params={"since": since, "pageNum": page_num, "pageSize": page_size},
        )
        items = data.get("items", data.get("list", [])) if isinstance(data, dict) else []
        has_more = bool(data.get("hasMore", False)) if isinstance(data, dict) else False
        return [SyncDoc.model_validate(item) for item in items], has_more

    async def fetch_knowledge(
        self, kind: KnowledgeKind, after_id: int, page_size: int = 200
    ) -> KnowledgePage:
        data = await self._main_service.get_json(
            "/bot/content/knowledge",
            params={"kind": kind, "afterId": after_id, "pageSize": page_size},
        )
        page = KnowledgePage.model_validate(data)
        last_id = after_id
        for doc in page.items:
            if doc.doc_kind != kind or doc.source_id <= last_id:
                raise ValueError(f"知识清单来源类型或游标非法：{kind} afterId={after_id}")
            last_id = doc.source_id
        if (
            page.next_after_id != last_id
            or page.has_more
            and not page.items
            or len(page.items) > page_size
        ):
            raise ValueError(f"知识清单分页响应非法：{kind} afterId={after_id}")
        return page

    async def resolve_knowledge(
        self, candidates: Sequence[KnowledgeCandidate]
    ) -> tuple[KnowledgeDocument, ...]:
        if not candidates:
            return ()
        data = await self._main_service.post_json(
            "/bot/content/knowledge/resolve",
            {"sources": [{"docKind": doc.doc_kind, "docId": doc.doc_id} for doc in candidates]},
        )
        return _KNOWLEDGE_DOCUMENTS.validate_python(data)


class FakeContentSource:
    """合成内容源（合成测试数据，非真实政策；真实政策随 demo0 D6 / GDUFS_skill 灌入替换）。"""

    _SAMPLES: tuple[SyncDoc, ...] = (
        SyncDoc(
            doc_id="policy-1",
            doc_kind="POLICY",
            title="奖助学金评审流程",
            content="奖学金每年 9 月启动评审，10 月公示；助学金按学期申请，需提交家庭经济情况说明。",
            updated_at="2026-09-01T00:00:00",
        ),
        SyncDoc(
            doc_id="policy-2",
            doc_kind="POLICY",
            title="学分修读与免修",
            content="每学期修读不超过 30 学分；满足课程大纲要求的可申请免修，免修不免考。",
            updated_at="2026-09-01T00:00:00",
        ),
        SyncDoc(
            doc_id="policy-3",
            doc_kind="POLICY",
            title="社区版规",
            content="禁止广告引流与人身攻击；技术提问请带上下文；违规帖将被下沉或删除。",
            updated_at="2026-09-01T00:00:00",
        ),
        SyncDoc(
            doc_id="post-1",
            doc_kind="POST",
            title="考研还是就业",
            content="大三了很纠结，考研怕考不上，就业怕起点低，想听学长建议。",
            updated_at="2026-09-02T00:00:00",
        ),
        SyncDoc(
            doc_id="post-2",
            doc_kind="POST",
            title="高数期末怎么复习",
            content="历年题为主，错题本第二轮，重点章是级数和多元微分。",
            updated_at="2026-09-03T00:00:00",
        ),
        SyncDoc(
            doc_id="post-3",
            doc_kind="POST",
            title="保研边缘人自述",
            content="排名卡在保研线边缘，一边准备夏令营一边不敢落下专业课。",
            updated_at="2026-09-04T00:00:00",
        ),
        SyncDoc(
            doc_id="post-4",
            doc_kind="POST",
            title="实验室招新FAQ",
            content="招新笔试考基础算法，面试聊项目经历，大二大三都可报名。",
            updated_at="2026-09-05T00:00:00",
        ),
        SyncDoc(
            doc_id="post-5",
            doc_kind="POST",
            title="选课求指点",
            content="选修课在深度学习导论和数据库系统之间纠结，听说前者给分一般但干货多。",
            updated_at="2026-09-06T00:00:00",
        ),
    )

    async def fetch_sync(
        self, since: str, page_size: int = 50, page_num: int = 1
    ) -> tuple[list[SyncDoc], bool]:
        return list(self._SAMPLES), False


class ContentIndex(Protocol):
    """内容索引端口（active upsert + 墓碑删除）。"""

    async def upsert_docs(self, docs: Sequence[SyncDoc]) -> int: ...

    async def delete_docs(self, docs: Sequence[SyncDoc]) -> int: ...


async def ingest_content(source: ContentSource, index: ContentIndex) -> tuple[int, int]:
    """摄取全量分页并分流 active 与墓碑，返回 (upserted, deleted)。"""
    active_documents: list[SyncDoc] = []
    tombstones_by_key: dict[tuple[str, str], SyncDoc] = {}
    since = "1970-01-01"  # 全量起点（增量水位线随 M5 定时摄取再引入）
    page_num = 1
    while True:
        docs, has_more = await source.fetch_sync(since, page_size=50, page_num=page_num)
        for document in docs:
            document_key = (document.doc_kind, document.doc_id)
            if document.status == "deleted":
                tombstones_by_key[document_key] = document
            else:
                active_documents.append(document)
        if not has_more or not docs:
            break
        page_num += 1
    active_keys = {(document.doc_kind, document.doc_id) for document in active_documents}
    documents_to_delete = [
        document
        for document_key, document in tombstones_by_key.items()
        if document_key not in active_keys
    ]
    deleted = await index.delete_docs(documents_to_delete) if documents_to_delete else 0
    upserted = await index.upsert_docs(active_documents) if active_documents else 0
    return upserted, deleted


@dataclass(frozen=True, slots=True)
class KnowledgeSyncResult:
    added: int
    updated: int
    removed: int


class KnowledgeSyncBusy(RuntimeError):
    pass


class KnowledgeSyncWorker:
    """以当前清单对账，全部页面成功后才清理缺失点。"""

    def __init__(
        self, source: ContentSyncClient, index: "QdrantContentIndex", dimension: int
    ) -> None:
        self._source = source
        self._index = index
        self._dimension = dimension
        self._lock = asyncio.Lock()
        self.last_success: datetime | None = None

    async def run_once(self) -> KnowledgeSyncResult:
        if self._lock.locked():
            raise KnowledgeSyncBusy("知识同步正在进行")
        async with self._lock:
            started = time.monotonic()
            await self._index.ensure_collection(self._dimension)
            previous = await self._index.knowledge_versions()
            seen: set[tuple[KnowledgeKind, str]] = set()
            added = updated = 0
            for kind in ("ANSWER", "POLICY"):
                after_id = 0
                while True:
                    page = await self._source.fetch_knowledge(kind, after_id)
                    changed = []
                    for doc in page.items:
                        if doc.key in seen:
                            raise ValueError(f"知识清单出现重复来源：{doc.key}")
                        seen.add(doc.key)
                        if previous.get(doc.key) == doc.source_version:
                            continue
                        changed.append(doc)
                        if doc.key in previous:
                            updated += 1
                        else:
                            added += 1
                    if changed:
                        await self._index.upsert_knowledge(changed)
                    if not page.has_more:
                        break
                    after_id = page.next_after_id
            missing = previous.keys() - seen
            if missing:
                await self._index.delete_knowledge(missing)
            self.last_success = datetime.now(UTC)
            logger.info(
                "knowledge_sync_succeeded added=%s updated=%s removed=%s durationMs=%s lastSuccess=%s",
                added,
                updated,
                len(missing),
                round((time.monotonic() - started) * 1000),
                self.last_success.isoformat(),
            )
            return KnowledgeSyncResult(added, updated, len(missing))

    async def retrieve_candidates(self, query: str, limit: int) -> tuple[KnowledgeCandidate, ...]:
        if self.last_success is None:
            return ()
        return await self._index.retrieve_candidates(query, limit)

    async def run_forever(self) -> None:
        while True:
            try:
                await self.run_once()
            except KnowledgeSyncBusy:
                pass
            except Exception as exc:
                logger.warning(
                    "knowledge_sync_failed lastSuccess=%s exceptionType=%s error=%s",
                    self.last_success,
                    type(exc).__name__,
                    exc,
                )
            await asyncio.sleep(300)
