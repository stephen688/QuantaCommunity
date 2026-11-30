"""Select current evidence and render traceable citations for the reply."""

import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from quanta_bot.crosscutting.ports import TruncationRecord
from quanta_bot.pipeline.context import RESERVED_BUDGET
from quanta_bot.pipeline.ports import KnowledgeCandidate, KnowledgeDocument

_COHORT = re.compile(r"(?<!\d)(20\d{2})\s*级")
_CITATION = re.compile(r"\[资料\s*([1-9]\d{0,2})\]|资料\s*([1-9]\d{0,2})(?!\d)")
_FALLBACK = (
    "我没查到能确认这个问题的本校资料。可以查看学校相关部门的最新通知，或向负责这项事务的老师核实。"
)
_CLAUSE = re.compile(r"[^\r\n。！？；]+[。！？；]*")
_DEADLINE = re.compile(r"截止|截至|最晚|最迟")
_DATE = re.compile(
    r"(?:\d{4}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*[日号]?|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}:\d{2}"
    r"|[一二三四五六七八九十\d]+\s*(?:个)?(?:工作日|天)内"
)
_CONDITION = re.compile(
    r"除外|例外|另有规定|不适用|不受.{0,20}限制|仅限|仅适用|适用(?:对象|范围|于)"
    r"|面向|限于|特殊情况|不在.{0,8}(?:之列|范围)|不含|不包括|不得|须满足|须符合|前提|以.{0,20}为准"
)
_EXTERNAL_CONDITION = re.compile(
    r"另行(?:通知|公布|规定)|另有规定|(?:以|按).{0,20}(?:通知|细则|规定)为准"
    r"|(?:详见|参见|见).{0,10}(?:附件|细则|另文|第.{1,5}条)"
)
_FACETS = (
    (
        re.compile(r"什么[时日]候|何时|几[日号]|哪天|时间|日期"),
        re.compile(r"时间|日期|开放|开始|启动|发布|办理|\d{1,2}\s*月|\d{4}\s*年"),
    ),
    (
        re.compile(r"谁|能否|可以|资格|对象|条件|范围"),
        re.compile(r"允许|可以|须|对象|条件|范围|不得|限于"),
    ),
    (
        re.compile(r"怎么|如何|流程|步骤|材料|方式"),
        re.compile(r"提交|填写|上传|登录|办理|步骤|材料|申请表"),
    ),
    (
        re.compile(r"规定|具体要求|有哪些要求"),
        re.compile(r"应当|须|必须|不得|禁止|限于|需要|适用|除外|允许|可以|截止"),
    ),
)
_TOPIC_WORDS = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]{3,}")
_QUERY_FILLER = re.compile(
    r"框框|总结整帖|查一下|核实|查证|什么时候|怎么|如何|本校|请问|能不能|是否|能否|截止|时间|日期"
)
_ACCESS_QUERY = re.compile(r"能否|能不能|可不可以|是否可以|资格|允许吗")
_ACCESS_RULE = re.compile(r"不允许|不可以|不能|不得|禁止|允许|可以")
_DISALLOWED = {"不允许", "不可以", "不能", "不得", "禁止"}
_BODY_BUDGET = 800


def _validated_terms(query: str, evidence_terms: Sequence[str]) -> tuple[str, ...]:
    normalized_query = query.casefold()
    return tuple(
        term
        for raw in evidence_terms[:3]
        if 2 <= len(term := raw.strip().casefold()) <= 32 and term in normalized_query
    )


def _topic_terms(query: str, evidence_terms: Sequence[str]) -> set[str]:
    terms = set(_validated_terms(query, evidence_terms))
    # 年级（如 2025级）已由 _COHORT 单独过滤，不作为主题词，避免同年级无关事项被误当同主题。
    cleaned = _QUERY_FILLER.sub(" ", _COHORT.sub(" ", query.lower()))
    for word in _TOPIC_WORDS.findall(cleaned):
        width = min(4, len(word))
        terms.update(word[index : index + width] for index in range(len(word) - width + 1))
        if width > 3:
            terms.update(word[index : index + 3] for index in range(len(word) - 2))
    return {term for term in terms if len(term) >= 2}


def _deadline_clauses(
    content: str, clauses: Sequence[re.Match[str]], relevant: Sequence[re.Match[str]]
) -> list[tuple[re.Match[str], re.Match[str], tuple[str, ...]]]:
    deadlines = []
    relevant_starts = {item.start() for item in relevant}
    for index, heading in enumerate(clauses):
        if heading.start() not in relevant_starts or not _DEADLINE.search(heading.group()):
            continue
        dates = tuple(_DATE.findall(heading.group()))
        if dates:
            deadlines.append((heading, heading, dates))
        elif index + 1 < len(clauses):
            following = clauses[index + 1]
            dates = tuple(_DATE.findall(following.group()))
            if (
                dates
                and following.start() in relevant_starts
                and content[heading.end() : following.start()].count("\n") == 1
                and not _CONDITION.search(following.group())
                and not _DEADLINE.search(following.group())
            ):
                deadlines.append((heading, following, dates))
    return deadlines


def _access_rules(clauses: Sequence[re.Match[str]]) -> set[tuple[str, str, bool]]:
    rules = set()
    for item in clauses:
        text = item.group().strip().strip("…。！？；")
        if match := _ACCESS_RULE.search(text):
            rules.add(
                (
                    text[: match.start()].strip(),
                    text[match.end() :].strip(),
                    match.group() in _DISALLOWED,
                )
            )
    return rules


def _conflicting_access(clauses: Sequence[re.Match[str]]) -> bool:
    rules = _access_rules(clauses)
    return any((subject, action, not denied) in rules for subject, action, denied in rules)


def _conflicting_sources(
    excerpts: Sequence[tuple[KnowledgeDocument, str, str]], query: str, terms: set[str]
) -> set[tuple[str, str]]:
    """同类同范围资料明确冲突时，两份都不能作为依据。"""
    by_rule: dict[tuple[str, ...], dict[str, set[tuple[str, str]]]] = defaultdict(
        lambda: defaultdict(set)
    )
    check_access = bool(_ACCESS_QUERY.search(query))
    check_deadline = bool(_DEADLINE.search(query))
    if not (check_access or check_deadline):
        return set()
    cohorts = set(_COHORT.findall(query))
    for doc, body, _ in excerpts:
        clauses = list(_CLAUSE.finditer(body))
        relevant = [
            item
            for item in clauses
            if not cohorts
            or not (named := set(_COHORT.findall(item.group())))
            or not cohorts.isdisjoint(named)
        ]
        scope = (doc.scope or "").strip()
        topic_in_title = any(
            term in f"{doc.title}\n{doc.question_content or ''}".lower() for term in terms
        )
        topic_clause_starts = {
            item.start() for item in relevant if any(term in item.group().lower() for term in terms)
        }
        if check_access:
            for subject, action, denied in _access_rules(relevant):
                if any(term in (subject + action).lower() for term in terms):
                    by_rule[("资格", doc.doc_kind, scope, subject, action)][str(denied)].add(
                        doc.key
                    )
        if check_deadline:
            all_deadlines = _deadline_clauses(body, clauses, relevant)
            if terms:
                topic_deadlines = [
                    item for item in all_deadlines if item[0].start() in topic_clause_starts
                ]
                matched_deadlines = (
                    topic_deadlines
                    if topic_deadlines
                    else (all_deadlines if topic_in_title else [])
                )
            else:
                matched_deadlines = all_deadlines
            dates = {dates for _, _, dates in matched_deadlines}
            if len(dates) == 1:
                by_rule[("截止", doc.doc_kind, scope, doc.title.strip())][
                    " ".join(dates.pop())
                ].add(doc.key)
    return {
        source
        for statements in by_rule.values()
        if len(statements) > 1
        for sources in statements.values()
        for source in sources
    }


def _evidence_excerpt(
    doc: KnowledgeDocument, body_limit: int, query: str, terms: set[str]
) -> tuple[str, str]:
    """返回连续原文与失败原因。跨段限定必须能与相应条款一起阅读。"""
    content = doc.content
    if not content.strip():
        return "", "缺少可引用正文"
    clauses = list(_CLAUSE.finditer(content))
    cohorts = set(_COHORT.findall(query))
    relevant = [
        item
        for item in clauses
        if not cohorts
        or not (named := set(_COHORT.findall(item.group())))
        or not cohorts.isdisjoint(named)
    ]
    topic_in_title = any(
        term in f"{doc.title}\n{doc.question_content or ''}".lower() for term in terms
    )
    topic_clauses = [
        item for item in relevant if any(term in item.group().lower() for term in terms)
    ]
    deadline = bool(_DEADLINE.search(query))
    patterns = [pattern for question, pattern in _FACETS if question.search(query)]
    conditions = [
        item
        for item in relevant
        if _CONDITION.search(item.group()) or _EXTERNAL_CONDITION.search(item.group())
    ]
    if any(_EXTERNAL_CONDITION.search(item.group()) for item in conditions):
        return "", "适用条件在其他资料中，无法完整摘录"

    # 同一问题命中不同截止时间时，无法单靠其中一条确认结论。
    if deadline:
        all_deadlines = _deadline_clauses(content, clauses, relevant)
        topic_deadlines = [item for item in all_deadlines if item[0] in topic_clauses]
        deadlines = (
            topic_deadlines if topic_deadlines else (all_deadlines if topic_in_title else [])
        )
        times = {dates for _, _, dates in deadlines}
        if len(times) > 1:
            return "", "同一问题存在多个截止时间，无法确认适用条款"
        if not deadlines:
            return "", "缺少与问题匹配的完整截止条款"
        selected = [part for heading, end, _ in deadlines for part in (heading, end)]
    elif patterns:
        # 标题可以补足条款省略的主题。其余资料要求条款本身匹配主题。
        candidates = relevant if topic_in_title else topic_clauses
        selected = [
            item for item in candidates if any(pattern.search(item.group()) for pattern in patterns)
        ]
    else:
        selected = topic_clauses
    if _ACCESS_QUERY.search(query) and _conflicting_access(selected):
        return "", "同一对象和操作存在冲突的资格条款"

    if query and not selected and (patterns or not topic_in_title):
        return "", "缺少与问题匹配的条款"
    if len(content) <= body_limit:
        return content, ""
    if not selected:
        return "", "预算内找不到相关完整条款"
    required = [*selected, *conditions]
    start = min(item.start() for item in required)
    end = max(item.end() for item in required)
    excerpt = f"{'…' if start else ''}{content[start:end]}{'…' if end < len(content) else ''}"
    if len(excerpt) > body_limit:
        return "", "预算内放不下条款及其限定条件"
    return excerpt, ""


def campus_date() -> date:
    return (datetime.now(UTC) + timedelta(hours=8)).date()


def eligible_evidence(
    candidates: Sequence[KnowledgeCandidate],
    resolved: Sequence[KnowledgeDocument],
    post_id: int,
    on_date: date,
    *,
    prefer_policy: bool = False,
    query: str = "",
    evidence_terms: Sequence[str] = (),
) -> list[KnowledgeDocument]:
    versions = {doc.key: doc for doc in resolved}
    found = []
    seen = set()
    normalized_query = query.casefold()
    terms = _validated_terms(query, evidence_terms)
    cohorts = set(_COHORT.findall(normalized_query))
    for candidate in candidates:
        doc = versions.get(candidate.key)
        if (
            doc is None
            or doc.key in seen
            or doc.source_version != candidate.source_version
            or doc.content_id == post_id
            or not doc.content.strip()
            or (doc.valid_from is not None and doc.valid_from > on_date)
            or (doc.valid_until is not None and doc.valid_until < on_date)
        ):
            continue
        scope_cohorts = set(_COHORT.findall(doc.scope or ""))
        if scope_cohorts and cohorts and scope_cohorts.isdisjoint(cohorts):
            continue
        document_text = f"{doc.title}\n{doc.question_content or ''}\n{doc.content}".casefold()
        if terms and not any(term in document_text for term in terms):
            continue
        found.append(doc)
        seen.add(doc.key)
    if prefer_policy:
        found.sort(
            key=lambda doc: (doc.doc_kind != "POLICY", not (doc.valid_from or doc.valid_until))
        )
    return found


def render_evidence(
    documents: Sequence[KnowledgeDocument],
    limit: int,
    *,
    query: str = "",
    evidence_terms: Sequence[str] = (),
    budget: int = RESERVED_BUDGET,
) -> tuple[list[KnowledgeDocument], list[str], tuple[TruncationRecord, ...]]:
    if budget <= 0:
        return (
            [],
            [],
            tuple(
                TruncationRecord(
                    channel="B",
                    what=f"来源 {doc.doc_id}",
                    reason="没有可用资料预算",
                    chars_dropped=len(doc.content),
                )
                for doc in documents
            ),
        )
    used = []
    lines = []
    truncations = []
    remaining = budget
    terms = _topic_terms(query, evidence_terms)
    initial_body_limit = _BODY_BUDGET if budget <= RESERVED_BUDGET else budget
    excerpts = [
        (doc, *_evidence_excerpt(doc, initial_body_limit, query, terms)) for doc in documents
    ]
    # 冲突检测独立于展示预算，但仍跳过因外部引用等本身不完整的文档（避免不完整文档误否决完整政策）。
    conflict_excerpts = [
        (
            doc,
            _evidence_excerpt(doc, max(initial_body_limit, len(doc.content) + 2), query, terms)[0],
            reason,
        )
        for doc, _, reason in excerpts
    ]
    conflicts = _conflicting_sources(conflict_excerpts, query, terms)
    for doc, body, reason in excerpts:
        if len(used) >= min(limit, 3):
            break
        label = "运营登记资料" if doc.doc_kind == "POLICY" else "社区经验（已采纳的人类回答）"
        period = (
            f"生效 {doc.valid_from or '未注明'}，有效期至 {doc.valid_until or '未注明'}"
            if doc.valid_from or doc.valid_until
            else "有效期未注明"
        )
        header = (
            f"[资料{len(used) + 1}] {label}｜{doc.title}｜来源 {doc.doc_id}｜{period}"
            f"｜适用范围：{doc.scope or '未注明'}"
        )
        if doc.doc_kind == "ANSWER" and doc.create_time:
            header += f"｜回答发表于 {doc.create_time}"
        separator = int(bool(lines))
        body_limit = min(initial_body_limit, remaining - len(header) - 1 - separator)
        if doc.key in conflicts:
            body, reason = "", "同类同范围的来源条款冲突"
        elif body_limit <= 0:
            body, reason = "", "预算内放不下完整资料"
        elif body and len(body) > body_limit:
            body, reason = _evidence_excerpt(doc, body_limit, query, terms)
        if not body:
            truncations.append(
                TruncationRecord(
                    channel="B",
                    what=f"来源 {doc.doc_id}",
                    reason=reason,
                    chars_dropped=len(header) + 1 + len(doc.content),
                )
            )
            continue
        if len(body) < len(doc.content):
            truncations.append(
                TruncationRecord(
                    channel="B",
                    what=f"来源 {doc.doc_id}",
                    reason="预算内摘录相关条款及限定条件",
                    chars_dropped=len(doc.content) - len(body),
                )
            )
        line = f"{header}\n{body}"
        lines.append(line)
        used.append(doc)
        remaining -= len(line) + separator
    return used, lines, tuple(truncations)


def used_evidence(
    indices: Sequence[int], documents: Sequence[KnowledgeDocument]
) -> list[KnowledgeDocument]:
    return [
        documents[index - 1] for index in dict.fromkeys(indices) if 1 <= index <= len(documents)
    ]


def format_citations(
    text: str,
    documents: Sequence[KnowledgeDocument],
    *,
    notice: str = "",
    max_units: int = 500,
    remove_labels: bool = True,
) -> str:
    if remove_labels:
        text = _CITATION.sub(lambda match: "" if match.group(1) else "这份资料", text).strip()
    if not documents and not notice:
        return text
    # 保留出处和覆盖提示，过长链接仍可按文档键回查。
    references = []
    for doc in documents:
        title = " ".join(doc.title.split())[:32] or doc.doc_id
        if doc.doc_kind == "ANSWER":
            reference = f"社区经验：{title}（问题 #{doc.content_id}、采纳回答 #{doc.answer_id}）"
        else:
            reference = f"资料：{title}（{doc.doc_id}）"
        references.append(reference)
    note = "\n".join(references)
    for index, doc in enumerate(documents):
        if doc.source_url and _units(note) + _units(doc.source_url) + 1 <= 270:
            references[index] += f" {doc.source_url}"
            note = "\n".join(references)
    return fit_reply(text, "\n".join(part for part in (note, notice) if part), max_units)


def fit_reply(text: str, note: str, max_units: int) -> str:
    """主站用 Java String.length，先给程序追加的说明留出 UTF-16 单元。"""
    budget = max_units - _units(note) - 2
    if _units(text) > budget:
        text = text.encode("utf-16-le")[: max(0, budget - 1) * 2].decode(
            "utf-16-le", errors="ignore"
        )
        text = text.rstrip() + "…"
    return f"{text}\n\n{note}"


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def unavailable_message(campus_fact: bool, query: str) -> str:
    if campus_fact:
        subject = " ".join(query.split())[:80].rstrip("？?")
        return f"关于「{subject}」，{_FALLBACK}" if subject else _FALLBACK
    return "这次没查到可引用的社区资料。"
