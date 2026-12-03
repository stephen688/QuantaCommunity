"""政策世代、增量水位和导航的零成本回归。"""

import asyncio
import json
import re

import pytest

from quanta_bot.infra.content_sync import KnowledgePage, PolicyChangePage, PolicyChangeRecord
from quanta_bot.infra.policy_markdown import PolicyMarkdownStore, PolicyMarkdownSyncWorker
from quanta_bot.pipeline.knowledge import detect_policy_conflict
from quanta_bot.pipeline.policy_nav import PolicyMarkdownNavigator
from quanta_bot.pipeline.ports import KnowledgeDocument, LLMResult


def _doc(source_id: int, **changes) -> KnowledgeDocument:
    fields = dict(
        doc_kind="POLICY",
        doc_id=f"../CON:{source_id}",
        source_id=source_id,
        title="NUL",
        content=f"政策原文 {source_id}",
        source_version="v1",
        topics=("CON", "con", "../CON"),
    )
    return KnowledgeDocument(**(fields | changes))


async def test_atomic_generation_pins_open_reader_and_loads_after_restart(tmp_path) -> None:
    store = PolicyMarkdownStore(tmp_path)
    await store.publish_full([_doc(1), _doc(2)], "2026-11-30 09:30:00", 2)
    async with store.read_snapshot() as original:
        assert len(original.topics_md) == 3
        assert len(original.docs_md) == 2
        assert all(re.fullmatch(r"doc_[0-9a-f]{16}", key) for key in original.docs_md)
        assert all(re.fullmatch(r"topic_[0-9a-f]{12}", key) for key in original.topics_md)
        with pytest.raises(TypeError):
            original.docs_md["escape"] = "mutated"
        old_dir = tmp_path / "generations" / f"gen-{original.generation}"
        assert (old_dir / "INDEX.md").is_file()
        await store.publish_full([_doc(3)], "2026-11-30 09:30:01", 3)
        await store.publish_full([_doc(4)], "2026-11-30 09:30:02", 4)
        assert old_dir.is_dir()
        assert {doc.source_id for doc in original.docs_meta.values()} == {1, 2}
    assert not old_dir.exists()
    async with PolicyMarkdownStore(tmp_path).read_snapshot() as reloaded:
        assert reloaded.watermark_id == 4
        assert reloaded.watermark_update_time == "2026-11-30 09:30:02"
        assert [doc.source_id for doc in reloaded.docs_meta.values()] == [4]


def _change(source_id: int, *, deleted: bool = False) -> PolicyChangeRecord:
    return PolicyChangeRecord(
        source_id=source_id,
        doc_id=f"policy:{source_id}",
        deleted=deleted,
        update_time="2026-11-30 09:30:02",
        doc=None if deleted else _doc(source_id),
    )


async def test_incremental_composite_cursor_and_same_second_tombstone(tmp_path) -> None:
    class Source:
        def __init__(self):
            self.calls = []
            self.pages = iter(
                [
                    PolicyChangePage(
                        items=[_change(1)],
                        has_more=True,
                        next_update_time="2026-11-30 09:30:02",
                        next_id=1,
                    ),
                    PolicyChangePage(
                        items=[_change(2)],
                        has_more=False,
                        next_update_time="2026-11-30 09:30:02",
                        next_id=2,
                    ),
                    PolicyChangePage(
                        items=[_change(1, deleted=True), _change(2)],
                        has_more=False,
                        next_update_time="2026-11-30 09:30:02",
                        next_id=2,
                    ),
                ]
            )

        async def fetch_policy_changes(self, after_update_time, after_id, limit):
            self.calls.append((after_update_time, after_id))
            return next(self.pages)

    store, source = PolicyMarkdownStore(tmp_path), Source()
    worker = PolicyMarkdownSyncWorker(source, store)
    await worker.run_incremental_once()
    await worker.run_incremental_once()
    assert source.calls == [
        (None, 0),
        ("2026-11-30 09:30:02", 1),
        ("2026-11-30 09:30:01", 0),
    ]
    async with store.read_snapshot() as snapshot:
        assert snapshot.watermark_id == 2
        assert [doc.source_id for doc in snapshot.docs_meta.values()] == [2]


async def test_failed_reconcile_leaves_generation_and_cursor_intact(tmp_path) -> None:
    class Source:
        async def fetch_knowledge(self, kind, after_id, page_size):
            assert kind == "POLICY"
            if after_id == 2:
                raise RuntimeError("page two failed")
            return KnowledgePage(items=[_doc(2)], nextAfterId=2, hasMore=True)

    store = PolicyMarkdownStore(tmp_path)
    await store.publish_full([_doc(1)], "2026-11-30 09:30:02", 1)
    pointer = (tmp_path / "current.json").read_bytes()
    with pytest.raises(RuntimeError, match="page two"):
        await PolicyMarkdownSyncWorker(Source(), store).run_reconcile_once()
    assert (tmp_path / "current.json").read_bytes() == pointer
    async with store.read_snapshot() as snapshot:
        assert [doc.source_id for doc in snapshot.docs_meta.values()] == [1]


async def test_navigation_caps_rounds_prompt_and_keeps_active_generation(tmp_path) -> None:
    store = PolicyMarkdownStore(tmp_path)
    await store.publish_full([_doc(1, content="长" * 400), _doc(2, validity_invalid=True)], None, 0)
    async with store.read_snapshot() as snapshot:
        topic = next(iter(snapshot.topics_md))
        chosen, invalid = tuple(snapshot.docs_md)
        original_dir = tmp_path / "generations" / f"gen-{snapshot.generation}"

    class Model:
        prompts = []

        async def complete(self, system, user, **kwargs):
            self.prompts.append(user)
            if len(self.prompts) == 1:
                await store.publish_full([_doc(3)], None, 0)
                await store.publish_full([_doc(4)], None, 0)
                assert original_dir.is_dir()
                data = {"topics": [topic, "../NUL"], "doc_ids": [chosen], "done": False}
            else:
                assert "长" * 51 not in user
                data = {"doc_ids": [chosen, invalid, "../NUL"], "done": False}
            return LLMResult(content=json.dumps(data), prompt_tokens=4, completion_tokens=2)

    model = Model()
    nav = PolicyMarkdownNavigator(
        store, model, max_topics=1, max_doc_chars=50, max_prompt_chars=500
    )
    result = await nav.lookup_policies("求证现行政策", max_rounds=99)
    assert [doc.source_id for doc in result.documents] == [1]
    assert result.rounds_used == 2 and result.exhausted
    assert (result.prompt_tokens, result.completion_tokens) == (8, 4)
    assert all(len(prompt) <= 500 for prompt in model.prompts)
    assert not original_dir.exists()


async def test_second_round_consumes_same_timeout(tmp_path) -> None:
    store = PolicyMarkdownStore(tmp_path)
    await store.publish_full([_doc(1)], None, 0)
    async with store.read_snapshot() as snapshot:
        topic = next(iter(snapshot.topics_md))

    class Model:
        calls = 0

        async def complete(self, system, user, **kwargs):
            self.calls += 1
            if self.calls == 2:
                await asyncio.Event().wait()
            return LLMResult(content=json.dumps({"topics": [topic], "doc_ids": [], "done": False}))

    result = await PolicyMarkdownNavigator(store, Model()).lookup_policies(
        "求证", timeout_seconds=0.1
    )
    assert result.rounds_used == 2 and result.timed_out
    assert not result.usage_complete and result.documents == ()


async def test_navigation_returns_all_candidates_before_conflict_detection(tmp_path) -> None:
    store = PolicyMarkdownStore(tmp_path)
    clauses = (
        "辅修可以跨院申请。",
        "辅修材料在教务系统提交。",
        "辅修申请表由教务处提供。",
        "辅修不允许跨院申请。",
    )
    await store.publish_full(
        [
            _doc(number, topics=("辅修",), title="辅修", scope="本科", content=clause)
            for number, clause in enumerate(clauses, start=1)
        ],
        None,
        0,
    )
    async with store.read_snapshot() as snapshot:
        (topic,) = snapshot.topic_entries
        candidates = snapshot.topic_entries[topic]

    class Model:
        calls = 0

        async def complete(self, system, user, **kwargs):
            self.calls += 1
            if self.calls == 1:
                assert all(candidate in user for candidate in candidates[:3])
                choice = {"topics": [topic], "doc_ids": candidates[:3], "done": False}
            else:
                assert candidates[3] in user
                choice = {"doc_ids": [candidates[3]], "done": True}
            return LLMResult(content=json.dumps(choice))

    result = await PolicyMarkdownNavigator(store, Model()).lookup_policies("辅修政策")

    assert result.rounds_used == 2
    assert {doc.source_id for doc in result.documents} == {1, 2, 3, 4}
    conflicting = detect_policy_conflict(result.documents, "辅修是否可以跨院申请？")
    assert conflicting == {("POLICY", "../CON:1"), ("POLICY", "../CON:4")}


async def test_tombstone_by_source_id_never_deletes_unrelated_active_policy(tmp_path) -> None:
    store = PolicyMarkdownStore(tmp_path / "kb_collision")
    active = KnowledgeDocument(
        doc_kind="POLICY",
        doc_id="policy:7",
        source_id=3,
        source_version="v-active",
        title="实际活跃政策",
        content="这是 sourceId=3 但业务键恰为 policy:7 的活跃政策。",
    )
    await store.publish_full([active], "2026-11-30 10:00:00", 3)
    unchanged = await store.publish_full([active], "2026-11-30 10:00:00", 3)
    assert (unchanged.added, unchanged.updated, unchanged.removed) == (0, 0, 0)

    tombstone = PolicyChangeRecord(
        sourceId=7,
        docId="policy:7",
        deleted=True,
        updateTime="2026-11-30 10:01:00",
        doc=None,
    )
    after = await store.apply_changes([tombstone], "2026-11-30 10:01:00", 7)
    assert [doc.source_id for doc in after.docs_meta.values()] == [3]
    assert [doc.doc_id for doc in after.docs_meta.values()] == ["policy:7"]
