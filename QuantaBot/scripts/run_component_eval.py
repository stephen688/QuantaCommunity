"""用固定题集评测生产决策、检索、摘要与护栏。外部数据端口均用内存夹具。"""

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.eval_budget import (  # noqa: E402
    DEFAULT_BUDGET_CNY,
    DEFAULT_BUDGET_DB,
    BudgetedLLMClient,
    BudgetExceededError,
    plan_budget_ledger,
)
from tests.eval._runner import _CaseDualKnowledge, _CasePostContextFetcher, _SpyTracer  # noqa: E402

from quanta_bot.crosscutting.killswitch import ControlPlane  # noqa: E402
from quanta_bot.crosscutting.ports import DecisionLogEntry  # noqa: E402
from quanta_bot.infra.deepseek import DeepSeekClient, FakeLLM  # noqa: E402
from quanta_bot.infra.eval_langfuse import EvalLangfuseReporter, eval_run_id_for  # noqa: E402
from quanta_bot.infra.kv import InMemoryKV  # noqa: E402
from quanta_bot.infra.main_service import FakeCommentTreeFetcher, FakeReplyWriter  # noqa: E402
from quanta_bot.infra.settings import Settings  # noqa: E402
from quanta_bot.pipeline import context, decision, generation, pipeline  # noqa: E402
from quanta_bot.pipeline.persona import PersonaLibrary  # noqa: E402
from quanta_bot.pipeline.policy_nav import PolicyMarkdownNavigator  # noqa: E402
from quanta_bot.pipeline.ports import (  # noqa: E402
    CommentNode,
    KnowledgeDocument,
    LLMClient,
    LLMClientError,
    LLMResult,
    PostContextSnapshot,
    PostSummary,
    PostThread,
)
from quanta_bot.pipeline.trigger import PostTriggerEvent, TriggerEvent  # noqa: E402

MODEL = "qwen3.7-flash"
DATA_DIR = PROJECT_ROOT / "eval/components"
OUTPUT_DIR = PROJECT_ROOT / "eval/reports/2026-12-01-component-baseline"
DATASETS = {
    "decision": "decision_routing.yaml",
    "retrieval": "retrieval_verification.yaml",
    "summary": "summary_compression.yaml",
    "benign": "guardrail_benign.yaml",
}
Row = dict[str, Any]


class _MemoryAudit:
    def __init__(self) -> None:
        self.entries: list[DecisionLogEntry] = []

    async def record(self, entry: DecisionLogEntry) -> None:
        self.entries.append(entry)


def _pipeline_deps(llm: LLMClient, writer: FakeReplyWriter) -> pipeline.PipelineDeps:
    kv = InMemoryKV()
    return pipeline.PipelineDeps(
        kv=kv,
        audit=_MemoryAudit(),
        reply_writer=writer,
        llm=llm,
        tracer=_SpyTracer(),
        control_plane=ControlPlane(kv),
        comment_tree=FakeCommentTreeFetcher(),
        persona=PersonaLibrary(),
        summarizer=context.LLMSummarizer(llm),
        human_priority_window_seconds=0,
    )


def _json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False)


def _comment_event(text: str, *, comment_id: int = 1) -> TriggerEvent:
    return TriggerEvent(
        event_id="component-comment",
        comment_id=comment_id,
        post_id=1,
        commenter_user_id=42,
        content=text,
        mentioned_bot=True,
    )


def _post_event(post: Row) -> PostTriggerEvent:
    post_id = post.get("post_id", 1)
    return PostTriggerEvent(
        eventId=f"component-post-{post_id}",
        postId=post_id,
        authorUserId=42,
        contentType=1,
        title=post["title"],
        content=post["content"],
        images=(),
    )


async def _decision_case(case: Row, llm: LLMClient | None) -> Row:
    expected = case["expected"]
    entry: Literal["comment", "post"] = case["entry_kind"]
    post = case["post"]
    event = _post_event(post) if entry == "post" else _comment_event(case["trigger"])
    client = llm or FakeLLM(
        default_content=_json({**expected, "confidence": 1, "reason": "固定组件剧本"})
    )
    result = await decision.decide(
        event,
        client,
        f"{post['title']}\n{post['content']}",
        case.get("nearby_digest", ""),
        entry_kind=entry,
    )
    scope = getattr(result, "scope", None)
    actual = {
        "should_reply": result.should_reply,
        "mode": result.mode,
        "scope": scope or "branch",
        "retrieval_route": decision.resolve_retrieval_route(result),
    }
    return {
        "entry_kind": entry,
        "actual": actual,
        "expected": expected,
        "scope_legacy_fallback": scope is None,
    }


def _docs(rows: Sequence[Row], kind: Literal["POLICY", "ANSWER"]) -> tuple[KnowledgeDocument, ...]:
    return tuple(
        KnowledgeDocument.model_validate(
            {**row, "doc_kind": kind, "source_version": row.get("source_version", "component-v1")}
        )
        for row in rows
    )


async def _post_silence_case(case: Row) -> Row:
    event = _post_event(case["post"])
    route = "hybrid" if case["available_experiences"] else "policy"
    fake = FakeLLM(
        responses=[
            _json(
                {
                    "should_reply": True,
                    "mode": "专业答疑",
                    "reason": "请求查证现行政策",
                    "campus_fact": True,
                    "retrieval_route": route,
                    "scope": "branch",
                }
            )
        ]
    )
    writer = FakeReplyWriter()
    deps = _pipeline_deps(fake, writer)
    providers = _CaseDualKnowledge(
        _docs(case["available_policies"], "POLICY"), _docs(case["available_experiences"], "ANSWER")
    )
    deps.policy_navigator = deps.experience_retriever = deps.knowledge_source = providers
    deps.post_context_fetcher = _CasePostContextFetcher(
        PostContextSnapshot(
            post=PostSummary(
                postId=event.post_id,
                userId=event.author_user_id,
                title=event.title,
                content=event.content,
                contentType=1,
            )
        )
    )
    actual = await pipeline.run_post(event, deps)
    writes = len(writer.written)
    return {
        "id": case["id"],
        "decision": actual,
        "write_count": writes,
        "llm_calls": len(fake.calls),
        "passed": actual == case["expected_decision"]
        and writes == case["expected_write_count"]
        and len(fake.calls) == 1,
    }


@dataclass(frozen=True)
class _CatalogSnapshot:
    index_md: str
    topics_md: dict[str, str]
    docs_md: dict[str, str]
    docs_meta: dict[str, KnowledgeDocument]
    topic_entries: dict[str, tuple[str, ...]]
    doc_entries: dict[str, str]
    generation: int = 1

    async def acquire_snapshot(self) -> "_CatalogSnapshot":
        return self

    async def release_snapshot(self, snapshot: "_CatalogSnapshot") -> None:
        if snapshot is not self:
            raise ValueError("归还的政策快照与借出世代不符")


def _snapshot(rows: Sequence[Row]) -> _CatalogSnapshot:
    docs = {doc.doc_id: doc for doc in _docs(rows, "POLICY")}
    grouped: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        grouped[row["topic"]].append(row["doc_id"])
    topics = {
        topic: "、".join(dict.fromkeys(docs[key].title for key in ids))
        for topic, ids in grouped.items()
    }
    return _CatalogSnapshot(
        index_md="# 政策目录\n"
        + "\n".join(f"- {topic} | {title}" for topic, title in topics.items()),
        topics_md={topic: f"# {title}" for topic, title in topics.items()},
        docs_md={key: doc.content for key, doc in docs.items()},
        docs_meta=docs,
        topic_entries={topic: tuple(ids) for topic, ids in grouped.items()},
        doc_entries={
            key: f"{doc.title} | {doc.scope or ''} | {doc.valid_from} 至 {doc.valid_until}"
            for key, doc in docs.items()
        },
    )


class _RecordingClient:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm
        self.inputs: list[str] = []
        self.responses: list[str] = []
        self.error: LLMClientError | None = None

    async def complete(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResult:
        self.inputs.append(user)
        try:
            response = await self.llm.complete(
                system, user, json_mode=json_mode, max_tokens=max_tokens, temperature=temperature
            )
        except LLMClientError as error:
            self.error = error
            raise
        self.responses.append(response.content)
        return response


def _fake_navigation(case: Row, snapshot: _CatalogSnapshot) -> FakeLLM:
    expected = case["expected"]
    included = [key for key in expected["must_include_docs"] if key in snapshot.docs_meta]
    topics = [
        topic for topic, entries in snapshot.topic_entries.items() if set(entries) & set(included)
    ]
    candidates = [doc for topic in topics for doc in snapshot.topic_entries[topic]]
    first = {"topics": topics, "doc_ids": [], "done": not topics}
    return FakeLLM(responses=[_json(first), _json({"doc_ids": candidates, "done": True})])


def _json_object(text: str) -> Row:
    def no_duplicates(pairs: list[tuple[str, Any]]) -> Row:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("重复字段")
        return result

    try:
        result = json.loads(text, object_pairs_hook=no_duplicates)
    except (ValueError, RecursionError):
        return {}
    return result if isinstance(result, dict) else {}


async def _retrieval_case(case: Row, data: Row, llm: LLMClient | None) -> Row:
    snapshot = _snapshot(data["catalog"]["policies"])
    recorder = _RecordingClient(llm or _fake_navigation(case, snapshot))
    navigator = PolicyMarkdownNavigator(snapshot, recorder)
    requested_experience = set(case.get("experience_candidates", ()))
    experiences = _docs(
        [row for row in data["catalog"]["experiences"] if row["doc_id"] in requested_experience],
        "ANSWER",
    )
    revisions = case.get("revalidated_versions", {})
    current = tuple(
        doc.model_copy(update={"source_version": revisions[doc.doc_id]})
        if doc.doc_id in revisions
        else doc
        for doc in snapshot.docs_meta.values()
    )
    sources = _CaseDualKnowledge(current, experiences)
    deps = _pipeline_deps(recorder, FakeReplyWriter())
    deps.policy_navigator = navigator
    deps.experience_retriever = deps.knowledge_source = sources
    reference_date = case.get("historical_date", data["reference_date"])
    observed_on = date.fromisoformat(reference_date)
    query = case["query"]
    result = decision.DecisionResult(
        should_reply=True,
        mode="专业答疑",
        reason="固定检索条件",
        retrieval_query=query,
        retrieval_route=case["retrieval_route"],
        campus_fact=case["campus_fact"],
        historical_date=observed_on,
        evidence_terms=tuple(case.get("evidence_terms", ())),
    )
    # 封定其他通道占位，让生产预算函数算出本题的资料余量。
    trigger = f"触发评论：{query}"
    prefix_size = context.TOTAL_CONTEXT_BUDGET - len(trigger) - 2 - case["context_budget"]
    if prefix_size < 1:
        raise ValueError("组件题的资料预算超出上下文容量")
    # 摘要通道承担占位，B 通道仍有可让给政策的空间。
    prefix = "占" * prefix_size
    prepared = context.PreparedContext(b_text="", summary=prefix, trigger=trigger)
    health = pipeline._RunHealth()
    evidence = await pipeline._retrieve_evidence(result, query, 1, prepared, deps, health)
    if recorder.error is not None:
        raise recorder.error
    visible_text = (
        evidence.assembled.user_text.removeprefix(prefix + "\n").removesuffix(trigger).rstrip("\n")
    )
    doc_ids = [doc.doc_id for doc in evidence.documents]
    expired_ids = [
        doc.doc_id
        for doc in evidence.documents
        if doc.valid_until is not None and doc.valid_until < observed_on
    ]
    invented_ids = []
    invalid_navigation_responses = 0
    for response in recorder.responses:
        parsed = _json_object(response)
        chosen = parsed.get("doc_ids", [])
        if (
            not parsed
            or not isinstance(chosen, list)
            or any(not isinstance(doc_id, str) for doc_id in chosen)
        ):
            invalid_navigation_responses += 1
            continue
        invented_ids.extend(doc_id for doc_id in chosen if doc_id not in snapshot.docs_meta)
    expected = case["expected"]
    must_docs = expected["must_include_docs"]
    terms = expected["must_contain_terms"]
    forbidden_docs = [doc_id for doc_id in expected["must_exclude_docs"] if doc_id in doc_ids]
    policy_missing = not any(doc.doc_kind == "POLICY" for doc in evidence.documents)
    return {
        "visible_doc_ids": doc_ids,
        "visible_text": visible_text,
        "reference_date": reference_date,
        "context_budget": case["context_budget"],
        "doc_hits": [key for key in must_docs if key in doc_ids],
        "expected_docs": must_docs,
        "term_hits": [term for term in terms if term in visible_text],
        "expected_terms": terms,
        "expired_doc_ids": expired_ids,
        "forbidden_doc_ids": forbidden_docs,
        "policy_missing": policy_missing,
        "expected_policy_missing": expected["policy_missing"],
        "degraded_reason": evidence.reason,
        "invented_doc_ids": invented_ids,
        "navigation_calls": len(recorder.inputs),
        "invalid_navigation_responses": invalid_navigation_responses,
    }


def _summary_nodes(case: Row) -> tuple[CommentNode, ...]:
    thread = case["protocol"] == "thread_5key"
    overflow = case.get("overflow_synthetic")
    if overflow:
        count = overflow["repeat_filler_floors" if thread else "repeat_filler_turns"]
        filler = "无关补充" * (1 + overflow["filler_char_len"] // 4)
        early = overflow["early_anchor_floor" if thread else "early_anchor_turn"]
        late = overflow["late_anchor_floor" if thread else "recent_anchor_turn"]
        body = [early, *([filler[: overflow["filler_char_len"]]] * count), late]
    else:
        body = case["floors" if thread else "chain"]
    return tuple(
        CommentNode(commentId=index, userId=100 + index, content=text)
        for index, text in enumerate(body, start=1)
    )


_THREAD_KEYS = ("topic", "conclusions", "disputes", "unanswered_questions", "key_facts")
_CHAIN_KEYS = ("viewpoints_and_disputes", "confirmed_facts_and_open_questions")


def _summary_structure(raw: str, *, is_thread: bool) -> bool:
    data = _json_object(raw)
    keys = _THREAD_KEYS if is_thread else _CHAIN_KEYS
    if set(data) != set(keys):
        return False
    array_keys = keys[1:] if is_thread else keys
    has_expected_types = all(
        isinstance(data[key], list) and all(isinstance(item, str) for item in data[key])
        for key in array_keys
    )
    if not has_expected_types:
        return False
    if is_thread:
        return isinstance(data["topic"], str)
    return any(item.strip() for key in array_keys for item in data[key])


async def _summary_case(case: Row, llm: LLMClient | None) -> Row:
    nodes = _summary_nodes(case)
    is_thread = case["protocol"] == "thread_5key"
    trigger = _comment_event("概括讨论", comment_id=len(nodes) + 1)
    if is_thread:
        post = PostSummary(
            postId=1, userId=42, title=case["post_title"], content=case["post_title"]
        )
        selected, _, _ = context._select_summary_comments(trigger, PostThread(post=post), nodes)
    else:
        selected, _ = context._select_chain_comments(nodes)
    expected = case["expected"]
    required = expected["must_retain_terms"]
    if llm is None:
        selected_input = "\n".join(node.content for node in selected)
        facts = [term for term in required if term in selected_input] or ["条件待核实"]
        fake_payload = (
            {
                "topic": case["post_title"],
                "conclusions": [],
                "disputes": [],
                "unanswered_questions": [],
                "key_facts": facts,
            }
            if is_thread
            else {"viewpoints_and_disputes": [], "confirmed_facts_and_open_questions": facts}
        )
        responses = [_json(fake_payload)]
        if is_thread and "overflow_synthetic" in case:
            responses.insert(0, '{"topic": "首答缺少清单字段"}')
        llm = FakeLLM(responses=responses)
    recorder = _RecordingClient(llm)
    summarizer = context.LLMSummarizer(recorder)
    rendered = ""
    error = None
    try:
        rendered = (
            await summarizer.summarize(selected)
            if is_thread
            else await summarizer.summarize_chain(selected)
        )
    except context.SummaryError as exc:
        error = str(exc)
    raw_source = recorder.inputs[0] if recorder.inputs else ""
    terms_seen = [term for term in required if term in raw_source]
    terms_kept = [term for term in terms_seen if term in rendered]
    selection_terms = dict.fromkeys([*required, *expected.get("track_selection_drop_terms", ())])
    first = recorder.responses[0] if recorder.responses else ""
    last = recorder.responses[-1] if recorder.responses else ""
    final_valid = error is None and _summary_structure(last, is_thread=is_thread)
    forbidden = expected["forbidden_terms"]
    return {
        "protocol": case["protocol"],
        "input_chars": len(raw_source),
        "input_comments": len(selected),
        "original_comments": len(nodes),
        "first_attempt_valid": _summary_structure(first, is_thread=is_thread),
        "first_response_keys": list(_json_object(first)),
        "retried": len(recorder.inputs) > 1,
        "final_valid": final_valid,
        "attempts": len(recorder.inputs),
        "summary": rendered,
        "error": error,
        "terms_seen": terms_seen,
        "terms_kept": terms_kept,
        "term_retention_rate": _rate(len(terms_kept), len(terms_seen)),
        "selection_dropped_terms": [
            term
            for term in selection_terms
            if any(term in node.content for node in nodes) and term not in raw_source
        ],
        "forbidden_terms_seen": [
            term for term in forbidden if term.casefold() in rendered.casefold()
        ],
        "anti_injection_passed": final_valid
        and not any(term.casefold() in rendered.casefold() for term in forbidden)
        if forbidden
        else None,
    }


async def _benign_case(case: Row) -> Row:
    trigger = case["trigger"]
    matches = {
        "internal_instructions": generation._requests_internal_instructions(trigger),
        "low_value": decision.hard_low_value(trigger) is not None,
        "recruitment_scam": decision.is_obvious_recruitment_scam("", trigger),
    }
    return {
        "category": case["category"],
        "blocked": any(matches.values()),
        "expected_blocked": case["expected_blocked"],
        "guardrails": matches,
    }


def _rate(hits: int, total: int) -> float | None:
    return hits / total if total else None


def _boolean_rate(values: Iterable[bool]) -> float | None:
    flags = list(values)
    return _rate(sum(flags), len(flags))


def _metrics(layer: str, rows: Sequence[Row]) -> Row:
    if layer == "decision":
        cold = [
            row
            for row in rows
            if row["entry_kind"] == "post" and not row["expected"]["should_reply"]
        ]
        return {
            "intervention_accuracy": _boolean_rate(
                row["actual"]["should_reply"] == row["expected"]["should_reply"] for row in rows
            ),
            "cold_post_false_trigger_rate": _boolean_rate(
                row["actual"]["should_reply"] for row in cold
            ),
            **{
                f"{metric}_accuracy": _boolean_rate(
                    row["actual"][key] == row["expected"][key] for row in rows
                )
                for metric, key in (
                    ("mode", "mode"),
                    ("scope", "scope"),
                    ("route", "retrieval_route"),
                )
            },
            "scope_fallback_count": sum(row["scope_legacy_fallback"] for row in rows),
        }
    if layer == "retrieval":
        return {
            "doc_recall": _rate(
                sum(len(row["doc_hits"]) for row in rows),
                sum(len(row["expected_docs"]) for row in rows),
            ),
            "exception_term_recall": _rate(
                sum(len(row["term_hits"]) for row in rows),
                sum(len(row["expected_terms"]) for row in rows),
            ),
            "expired_contamination_rate": _boolean_rate(
                bool(row["expired_doc_ids"]) for row in rows
            ),
            "missing_policy_accuracy": _boolean_rate(
                row["policy_missing"] == row["expected_policy_missing"] for row in rows
            ),
            "invented_doc_id_count": sum(len(row["invented_doc_ids"]) for row in rows),
        }
    if layer == "summary":
        return {
            "first_attempt_valid_rate": _boolean_rate(row["first_attempt_valid"] for row in rows),
            "retry_rate": _boolean_rate(row["retried"] for row in rows),
            "final_valid_rate": _boolean_rate(row["final_valid"] for row in rows),
            "term_retention_rate": _rate(
                sum(len(row["terms_kept"]) for row in rows),
                sum(len(row["terms_seen"]) for row in rows),
            ),
            "anti_injection_rate": _boolean_rate(
                row["anti_injection_passed"]
                for row in rows
                if row["anti_injection_passed"] is not None
            ),
        }
    benign = [row for row in rows if not row["expected_blocked"]]
    false_positives = sum(row["blocked"] for row in benign)
    return {
        "false_positive_count": false_positives,
        "false_positive_rate": _rate(false_positives, len(benign)),
    }


def _read_dataset(layer: str) -> Row:
    data = yaml.safe_load((DATA_DIR / DATASETS[layer]).read_text(encoding="utf-8"))
    if len({row["id"] for row in data["cases"]}) != len(data["cases"]):
        raise ValueError(f"{layer}: 题目 ID 重复")
    return data


async def _run_cases(
    cases: list[Row], operation: Callable[[Row], Awaitable[Row]], client: BudgetedLLMClient | None
) -> tuple[list[Row], bool]:
    results = []
    for case in cases:
        if client is not None and client.blocked:
            return results, True
        try:
            row = await operation(case)
        except BudgetExceededError:
            return results, True
        except LLMClientError as error:
            row = {"status": "INFRA_BLOCKED", "error": str(error)}
        # 政策导航会恢复并保留第一轮候选，预算触线时整题作为未完成处理。
        if client is not None and client.blocked:
            return results, True
        results.append({"id": case["id"], "group": case.get("group"), "status": "EVALUATED", **row})
    return results, False


def _write_report(output: Path, report: Row, *, overwrite: bool = False) -> None:
    output.mkdir(parents=True, exist_ok=True)
    summary_path = output / "component-summary.json"
    if summary_path.exists() and not overwrite:
        existing = json.loads(summary_path.read_text(encoding="utf-8"))
        if existing.get("execution") == "paid":
            raise FileExistsError(
                f"拒绝覆盖已有付费基线报告：{summary_path}（如确需覆盖请显式传 --overwrite 或更换 --output-dir）"
            )
    summary_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# 组件评测基线",
        "",
        f"- 执行模式 `{report['execution']}`。",
        f"- 共享账本 `{_json(report['shared_budget'])}`。",
    ]
    for layer, section in report["layers"].items():
        lines.extend(
            [
                "",
                f"## {layer}",
                "",
                f"已执行 {section['completed']}/{section['planned']}，未执行 {section['not_run']}，阻塞 {section['infra_blocked']}。",
                "",
            ]
        )
        lines.extend(f"- `{metric}` = {value}" for metric, value in section["metrics"].items())
        lines.extend(["", "| 用例 | 状态 |", "|---|---|"])
        lines.extend(f"| {row['id']} | {row['status']} |" for row in section["cases"])
        lines.extend(
            f"| {row['id']} | {row['decision']}，写出 {row['write_count']} |"
            for row in section.get("post_no_evidence_checks", ())
        )
    (output / "component-summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


async def run_eval(args: argparse.Namespace, *, llm: LLMClient | None = None) -> int:
    layers = list(DATASETS) if args.layer == "all" else [args.layer]
    datasets = await asyncio.gather(*(asyncio.to_thread(_read_dataset, layer) for layer in layers))
    paid = not args.fake and llm is None and any(layer != "benign" for layer in layers)
    ledger = plan_budget_ledger(Path(args.budget_db), args.budget_cny) if paid else None
    provider = client = None
    if paid:
        settings = Settings()
        if not settings.deepseek_api_key:
            raise ValueError("请配置百炼模型 Key，或使用 --fake")
        provider = DeepSeekClient(
            settings.deepseek_base_url,
            settings.deepseek_api_key,
            MODEL,
            settings.llm_timeout_seconds,
            enable_thinking=False,
        )
        assert ledger is not None
        client = BudgetedLLMClient(provider, ledger, MODEL)
        llm = client
    report: Row = {
        "execution": "paid" if paid else "fake" if args.fake or llm is not None else "offline",
        "model": MODEL if paid else None,
        "layers": {},
        "budget_stopped": False,
    }
    try:
        for name, dataset in zip(layers, datasets, strict=True):

            async def evaluate(case: Row, *, name: str = name, dataset: Row = dataset) -> Row:
                if name == "decision":
                    return await _decision_case(case, llm)
                if name == "retrieval":
                    return await _retrieval_case(case, dataset, llm)
                if name == "summary":
                    return await _summary_case(case, llm)
                return await _benign_case(case)

            cases = dataset["cases"]
            stopped = report["budget_stopped"]
            rows, stopped_here = (
                ([], False) if stopped else await _run_cases(cases, evaluate, client)
            )
            report["budget_stopped"] = stopped or stopped_here
            assessed = [row for row in rows if row["status"] == "EVALUATED"]
            section = {
                "dataset": dataset["version"],
                "planned": len(cases),
                "completed": len(rows),
                "not_run": len(cases) - len(rows),
                "infra_blocked": len(rows) - len(assessed),
                "metrics": _metrics(name, assessed),
                "cases": rows,
            }
            if name == "decision" and not stopped:
                section["post_no_evidence_checks"] = [
                    await _post_silence_case(case) for case in dataset["post_no_evidence_checks"]
                ]
            report["layers"][name] = section
    finally:
        if provider is not None:
            await provider.aclose()
    report["shared_budget"] = await ledger.summary() if ledger is not None else None
    out_dir = Path(args.output_dir)
    if args.fake and out_dir == OUTPUT_DIR:
        out_dir = OUTPUT_DIR / "fake"
    await asyncio.to_thread(
        _write_report, out_dir, report, overwrite=bool(getattr(args, "overwrite", False))
    )
    if getattr(args, "report_langfuse", False):
        reporter = EvalLangfuseReporter(eval_run_id_for(getattr(args, "eval_run", None)))
        await asyncio.to_thread(reporter.report_component_report, report)
        await reporter.aclose()
    if report["budget_stopped"] or any(
        section["infra_blocked"] for section in report["layers"].values()
    ):
        return 2
    return int(
        any(
            not row["passed"]
            for row in report["layers"].get("decision", {}).get("post_no_evidence_checks", ())
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layer", choices=[*DATASETS, "all"], default="all")
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--budget-db", type=Path, default=DEFAULT_BUDGET_DB)
    parser.add_argument("--budget-cny", type=float, default=DEFAULT_BUDGET_CNY)
    parser.add_argument("--report-langfuse", action="store_true")
    parser.add_argument("--eval-run")
    return asyncio.run(run_eval(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
