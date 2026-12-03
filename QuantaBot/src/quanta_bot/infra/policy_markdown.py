"""政策 Markdown 世代及同步。主站负责资料真源，本文只维护本地可导航副本。"""

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
from collections import Counter
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4

from pydantic import ConfigDict

from quanta_bot.infra.content_sync import ContentSyncClient, PolicyChangeRecord
from quanta_bot.pipeline.ports import KnowledgeDocument

logger = logging.getLogger(__name__)
_GENERATION = re.compile(r"gen-([1-9][0-9]*)")


class _FrozenKnowledgeDocument(KnowledgeDocument):
    model_config = ConfigDict(populate_by_name=True, frozen=True)


@dataclass(frozen=True)
class PolicyGenerationSnapshot:
    generation: int
    index_md: str
    topics_md: Mapping[str, str]
    docs_md: Mapping[str, str]
    docs_meta: Mapping[str, KnowledgeDocument]
    topic_entries: Mapping[str, tuple[str, ...]]
    doc_entries: Mapping[str, str]
    watermark_update_time: str | None
    watermark_id: int
    added: int = 0
    updated: int = 0
    removed: int = 0


def _safe_id(prefix: str, value: str, length: int) -> str:
    return f"{prefix}_{hashlib.sha256(value.encode('utf-8')).hexdigest()[:length]}"


def _line(value: str) -> str:
    return " ".join(value.split())


def _build_snapshot(
    generation: int,
    docs: Sequence[KnowledgeDocument],
    watermark_update_time: str | None,
    watermark_id: int,
) -> PolicyGenerationSnapshot:
    index = ["# 政策目录"]
    topics_md: dict[str, str] = {}
    docs_md: dict[str, str] = {}
    docs_meta: dict[str, KnowledgeDocument] = {}
    topic_labels: dict[str, str] = {}
    members: dict[str, list[str]] = {}
    doc_entries: dict[str, str] = {}
    for doc in sorted(docs, key=lambda doc: (doc.source_id, doc.doc_id)):
        if doc.doc_kind != "POLICY":
            raise ValueError("政策世代只接受 POLICY")
        doc_id = _safe_id("doc", doc.doc_id, 16)
        if doc_id in docs_meta:
            raise ValueError("政策文档键重复")
        docs_meta[doc_id] = _FrozenKnowledgeDocument.model_validate(doc.model_dump())
        title = _line(doc.title)
        aliases = " / ".join(map(_line, doc.aliases))
        doc_entries[doc_id] = f"{title}（{aliases}）" if aliases else title
        body = doc.content.replace("\r\n", "\n").replace("\r", "\n")
        docs_md[doc_id] = f"# {title}\n\n{body}"
        for label in dict.fromkeys(doc.topics or ("未分类",)):
            topic_id = _safe_id("topic", label, 12)
            if topic_labels.setdefault(topic_id, label) != label:
                raise ValueError("政策主题哈希冲突")
            members.setdefault(topic_id, []).append(doc_id)
    for topic_id, label in topic_labels.items():
        index.append(f"- {topic_id} | {_line(label)} | {len(members[topic_id])} 份")
        topics_md[topic_id] = "\n".join(
            [
                f"# {_line(label)}",
                *(f"- {doc_id} | {doc_entries[doc_id]}" for doc_id in members[topic_id]),
            ]
        )
    return PolicyGenerationSnapshot(
        generation,
        "\n".join(index),
        MappingProxyType(topics_md),
        MappingProxyType(docs_md),
        MappingProxyType(docs_meta),
        MappingProxyType({key: tuple(ids) for key, ids in members.items()}),
        MappingProxyType(doc_entries),
        watermark_update_time,
        watermark_id,
    )


def _read_local(path: Path, root: Path) -> str:
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("政策世代文件位于目录之外")
    return path.read_text(encoding="utf-8")


def _cursor(update_time: str | None, source_id: int) -> tuple[datetime, int]:
    parsed = datetime.fromisoformat(update_time) if update_time else datetime.min
    return parsed, source_id


class PolicyMarkdownStore:
    """单进程世代发布与读引用管理。目录由本服务独占写入。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self._generations = self.root / "generations"
        self._lock = asyncio.Lock()
        self.sync_lock = asyncio.Lock()
        self._snapshot: PolicyGenerationSnapshot | None = None
        self._readers: Counter[int] = Counter()

    def _load(self) -> PolicyGenerationSnapshot:
        pointer_path = self.root / "current.json"
        if not pointer_path.exists():
            return _build_snapshot(0, (), None, 0)
        pointer = json.loads(_read_local(pointer_path, self.root))
        generation = pointer["generation"]
        if type(generation) is not int or generation < 1:
            raise ValueError("政策世代号非法")
        directory = self._generations / f"gen-{generation}"
        if not directory.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("政策世代目录越界")
        manifest = json.loads(_read_local(directory / "manifest.json", directory))
        snapshot = _build_snapshot(
            generation,
            [KnowledgeDocument.model_validate(data) for data in manifest["docs"].values()],
            pointer["watermark_update_time"],
            pointer["watermark_id"],
        )
        # 仅使用重新计算的哈希路径加载本代 Markdown，清单中的键不能指定路径。
        for name, expected in (("topics", snapshot.topics_md), ("docs", snapshot.docs_md)):
            for identifier, content in expected.items():
                if _read_local(directory / name / f"{identifier}.md", directory) != content:
                    raise ValueError(f"政策世代内容与清单不一致：{identifier}")
        if _read_local(directory / "INDEX.md", directory) != snapshot.index_md:
            raise ValueError("政策索引与清单不一致")
        return snapshot

    async def _current(self) -> PolicyGenerationSnapshot:
        if self._snapshot is None:
            self._snapshot = await asyncio.to_thread(self._load)
        return self._snapshot

    async def acquire_snapshot(self) -> PolicyGenerationSnapshot:
        async with self._lock:
            snapshot = await self._current()
            self._readers[snapshot.generation] += 1
            return snapshot

    async def release_snapshot(self, snapshot: PolicyGenerationSnapshot) -> None:
        async with self._lock:
            generation = snapshot.generation
            if not self._readers[generation]:
                raise ValueError("政策世代没有对应的读取引用")
            self._readers[generation] -= 1
            if not self._readers[generation]:
                del self._readers[generation]
                current = await self._current()
                if generation != current.generation:
                    await self._collect(current.generation)

    @asynccontextmanager
    async def read_snapshot(self) -> AsyncIterator[PolicyGenerationSnapshot]:
        snapshot = await self.acquire_snapshot()
        try:
            yield snapshot
        finally:
            await self.release_snapshot(snapshot)

    async def publish_full(
        self,
        docs: Sequence[KnowledgeDocument],
        watermark_update_time: str | None,
        watermark_id: int,
        *,
        expected_generation: int | None = None,
    ) -> PolicyGenerationSnapshot:
        async with self._lock:
            current = await self._current()
            return await self._publish(
                current,
                docs,
                watermark_update_time,
                watermark_id,
                expected_generation,
            )

    async def apply_changes(
        self,
        changes: Sequence[PolicyChangeRecord],
        watermark_update_time: str | None,
        watermark_id: int,
        *,
        expected_generation: int | None = None,
    ) -> PolicyGenerationSnapshot:
        async with self._lock:
            current = await self._current()
            docs = {doc.doc_id: doc for doc in current.docs_meta.values()}
            by_source = {doc.source_id: doc.doc_id for doc in docs.values() if doc.source_id}
            for change in changes:
                if change.source_id > 0:
                    previous = by_source.pop(change.source_id, None)
                    if previous is not None:
                        docs.pop(previous, None)
                if change.deleted:
                    if change.source_id <= 0:
                        old = docs.pop(change.doc_id, None)
                        if old is not None and old.source_id:
                            by_source.pop(old.source_id, None)
                elif change.doc is not None:
                    docs[change.doc.doc_id] = change.doc
                    if change.source_id > 0:
                        by_source[change.source_id] = change.doc.doc_id
            return await self._publish(
                current,
                tuple(docs.values()),
                watermark_update_time,
                watermark_id,
                expected_generation,
            )

    async def _publish(
        self,
        current: PolicyGenerationSnapshot,
        docs: Sequence[KnowledgeDocument],
        watermark_update_time: str | None,
        watermark_id: int,
        expected_generation: int | None,
    ) -> PolicyGenerationSnapshot:
        if expected_generation is not None and expected_generation != current.generation:
            raise ValueError("政策同步基于已过期的世代")
        if _cursor(watermark_update_time, watermark_id) < _cursor(
            current.watermark_update_time,
            current.watermark_id,
        ):
            raise ValueError("拒绝回退政策游标")
        old_map = {doc.doc_id: doc.model_dump() for doc in current.docs_meta.values()}
        new_map = {doc.doc_id: doc.model_dump() for doc in docs}
        added = sum(1 for key in new_map if key not in old_map)
        updated = sum(1 for key, val in new_map.items() if key in old_map and old_map[key] != val)
        removed = sum(1 for key in old_map if key not in new_map)
        if (
            current.generation
            and (
                watermark_update_time,
                watermark_id,
            )
            == (current.watermark_update_time, current.watermark_id)
            and new_map == old_map
        ):
            return PolicyGenerationSnapshot(
                generation=current.generation,
                index_md=current.index_md,
                topics_md=current.topics_md,
                docs_md=current.docs_md,
                docs_meta=current.docs_meta,
                topic_entries=current.topic_entries,
                doc_entries=current.doc_entries,
                watermark_update_time=current.watermark_update_time,
                watermark_id=current.watermark_id,
                added=0,
                updated=0,
                removed=0,
            )
        task = asyncio.create_task(
            asyncio.to_thread(
                self._write_generation,
                current.generation,
                tuple(docs),
                watermark_update_time,
                watermark_id,
                added,
                updated,
                removed,
            )
        )
        try:
            self._snapshot = await asyncio.shield(task)
        except asyncio.CancelledError:
            # 线程不能取消。务必让磁盘切换和内存指针在释放写锁前达成一致。
            self._snapshot = await task
            raise
        await self._collect(self._snapshot.generation)
        return self._snapshot

    def _write_generation(
        self,
        current: int,
        docs: tuple[KnowledgeDocument, ...],
        watermark_update_time: str | None,
        watermark_id: int,
        added: int = 0,
        updated: int = 0,
        removed: int = 0,
    ) -> PolicyGenerationSnapshot:
        self._generations.mkdir(parents=True, exist_ok=True)
        if not self._generations.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("政策世代目录越界")
        existing = [
            int(match.group(1))
            for path in self._generations.iterdir()
            if (match := _GENERATION.fullmatch(path.name))
        ]
        generation = max([current, *existing]) + 1
        built = _build_snapshot(generation, docs, watermark_update_time, watermark_id)
        snapshot = PolicyGenerationSnapshot(
            generation=built.generation,
            index_md=built.index_md,
            topics_md=built.topics_md,
            docs_md=built.docs_md,
            docs_meta=built.docs_meta,
            topic_entries=built.topic_entries,
            doc_entries=built.doc_entries,
            watermark_update_time=built.watermark_update_time,
            watermark_id=built.watermark_id,
            added=added,
            updated=updated,
            removed=removed,
        )
        directory = self._generations / f"gen-{generation}"
        pointer = self.root / f".current-{uuid4().hex}.tmp"
        directory.mkdir()
        try:
            (directory / "INDEX.md").write_text(snapshot.index_md, encoding="utf-8", newline="\n")
            for name, pages in (("topics", snapshot.topics_md), ("docs", snapshot.docs_md)):
                (directory / name).mkdir()
                for identifier, markdown in pages.items():
                    (directory / name / f"{identifier}.md").write_text(
                        markdown, encoding="utf-8", newline="\n"
                    )
            manifest = {
                "topics": dict(snapshot.topic_entries),
                "docs": {
                    key: doc.model_dump(mode="json") for key, doc in snapshot.docs_meta.items()
                },
            }
            (directory / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
            )
            with pointer.open("x", encoding="utf-8") as stream:
                json.dump(
                    {
                        "generation": generation,
                        "watermark_update_time": watermark_update_time,
                        "watermark_id": watermark_id,
                    },
                    stream,
                )
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(pointer, self.root / "current.json")
        except (OSError, ValueError, TypeError):
            pointer.unlink(missing_ok=True)
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return snapshot

    async def _collect(self, current: int) -> None:
        pinned = frozenset(self._readers)
        task = asyncio.create_task(asyncio.to_thread(self._collect_old, current, pinned))
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            await task
            raise

    def _collect_old(self, current: int, pinned: frozenset[int]) -> None:
        try:
            directories = tuple(self._generations.iterdir())
        except OSError:
            logger.warning("无法列出旧政策世代", exc_info=True)
            return
        for path in directories:
            match = _GENERATION.fullmatch(path.name)
            if not match or path.is_symlink() or path.is_junction():
                continue
            generation = int(match.group(1))
            if generation < current and generation not in pinned:
                try:
                    shutil.rmtree(path)
                except OSError:
                    logger.warning("旧政策世代回收失败 generation=%s", generation, exc_info=True)


class PolicyMarkdownSyncWorker:
    """增量与全量对账串行取数，所有页面校验完成后才发布。"""

    def __init__(
        self,
        source: ContentSyncClient,
        store: PolicyMarkdownStore,
        interval_seconds: float = 300,
        reconcile_interval_seconds: float = 3600,
        page_size: int = 200,
    ) -> None:
        self._source = source
        self._store = store
        self._interval_seconds = interval_seconds
        self._reconcile_interval_seconds = reconcile_interval_seconds
        self._page_size = page_size

    async def run_incremental_once(self) -> PolicyGenerationSnapshot:
        async with self._store.sync_lock:
            async with self._store.read_snapshot() as base:
                update_time, after_id = base.watermark_update_time, base.watermark_id
                watermark = _cursor(update_time, after_id)
                if update_time is not None:
                    update_time = (
                        datetime.fromisoformat(update_time) - timedelta(seconds=1)
                    ).isoformat(sep=" ", timespec="seconds")
                    after_id = 0
                changes: list[PolicyChangeRecord] = []
                while True:
                    page = await self._source.fetch_policy_changes(
                        update_time, after_id, self._page_size
                    )
                    last = _cursor(update_time, after_id)
                    for item in page.items:
                        row_key = _cursor(item.update_time, item.source_id)
                        if row_key <= last:
                            raise ValueError("政策增量行不满足严格复合游标")
                        last = row_key
                    if (
                        len(page.items) > self._page_size
                        or (page.has_more and not page.items)
                        or _cursor(page.next_update_time, page.next_id) != last
                    ):
                        raise ValueError("政策增量分页游标非法")
                    changes.extend(page.items)
                    update_time, after_id = page.next_update_time, page.next_id
                    if not page.has_more:
                        break
                if last < watermark:
                    update_time, after_id = base.watermark_update_time, base.watermark_id
                return await self._store.apply_changes(
                    changes,
                    update_time,
                    after_id,
                    expected_generation=base.generation,
                )

    async def run_reconcile_once(self) -> PolicyGenerationSnapshot:
        async with self._store.sync_lock:
            async with self._store.read_snapshot() as base:
                docs: list[KnowledgeDocument] = []
                after_id = 0
                while True:
                    page = await self._source.fetch_knowledge("POLICY", after_id, self._page_size)
                    if page.has_more and (not page.items or page.next_after_id <= after_id):
                        raise ValueError("政策全量分页没有推进")
                    docs.extend(page.items)
                    after_id = page.next_after_id
                    if not page.has_more:
                        break
                # 全量按 ID 分页，不能据其最大更新时间越过并发增量或墓碑。
                return await self._store.publish_full(
                    docs,
                    base.watermark_update_time,
                    base.watermark_id,
                    expected_generation=base.generation,
                )

    async def run_once(self) -> PolicyGenerationSnapshot:
        """手动触发全量对账。"""
        return await self.run_reconcile_once()

    async def run_forever(self) -> None:
        loop = asyncio.get_running_loop()
        next_reconcile = loop.time()
        while True:
            if loop.time() >= next_reconcile:
                try:
                    await self.run_reconcile_once()
                except Exception:
                    logger.exception("政策 Markdown 全量对账失败")
                next_reconcile = loop.time() + self._reconcile_interval_seconds
            try:
                await self.run_incremental_once()
            except Exception:
                logger.exception("政策 Markdown 增量同步失败")
            await asyncio.sleep(min(self._interval_seconds, max(0, next_reconcile - loop.time())))
