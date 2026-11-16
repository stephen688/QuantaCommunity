#!/usr/bin/env python3
"""Compare genuine /rag/search requests on the local baseline and Qdrant A."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


ARMS = ("baseline", "A")
FIXTURE = Path(__file__).with_name("rag-retrieval-fixture.json")
TRACE_LINE = re.compile(r"^(\S+) +(\S+).* traceId=(ragab-[a-z0-9]+) ")
AI_QUESTIONS = ("conversational", "cache-penetration", "answer-upload", "answer-driver")


def post(base, path, body, token=None, trace=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = token
    if trace:
        headers["X-Request-Id"] = trace
    with urlopen(Request(base.rstrip("/") + path, data=data, headers=headers), timeout=90) as response:
        return json.load(response)


def scale_fixture(source, post_count, answer_count):
    posts = list(source["posts"])
    answers = list(source["answers"])
    if post_count < len(posts) or answer_count < len(answers):
        raise ValueError("Requested scale must include all labelled fixtures")
    topics = (
        (1, "失物招领", "在教学楼值班室登记名称和地点", "可在工作日查询"),
        (2, "线性代数矩阵分解", "先把矩阵化到阶梯形再求秩", "用结果反代检查"),
        (1, "二手书交换", "线上核对版次后在大厅交接", "保留同班预约记录"),
        (2, "机器学习交叉验证", "将训练样本分层划分成多个折", "调参只使用训练集"),
        (1, "支教志愿活动", "按签到表分组对接班级", "提前确认雨天路线"),
        (2, "单片机传感器校准", "分组记录电压和温度采集结果", "用参考数据核对"),
        (1, "摄影社外拍报名", "选择外拍时段并填写设备清单", "集合前检查天气"),
        (2, "计算机网络抓包", "用 Wireshark 分析传输层重传", "记录序号和超时时间"),
        (1, "食堂窗口排队", "避开中午集中下课的时段", "分散到附近两处餐厅"),
        (2, "软件工程验收用例", "从业务流程列出输入和预期输出", "先记录最小可复现步骤"),
        (1, "社团活动室预约", "提交人数及房间用途", "离场归还门禁卡"),
        (2, "概率论分布练习", "先判断条件独立和观测范围", "用期望与方差检查计算"),
        (1, "迎新物资搬运", "按宿舍区分配物料和交接顺序", "临时改动通知值班同学"),
        (2, "图像处理直方图", "比较灰度均衡前后的像素分布", "保留原图和输出参数"),
        (1, "运动会检录", "在赛前半小时确认姓名和道次", "赛程变更以现场公告为准"),
        (2, "数据可视化作业", "按变量含义选择坐标和图例", "标出单位与采样间隔"),
    )
    locations = ("西区", "南区", "北区", "东区", "大学城")
    rounds = ("春季试行", "首次记录", "小组复盘", "秋季安排", "期中更新", "结课归档")
    rng = random.Random(20261116)
    professional = []
    for index in range(post_count - len(posts)):
        category, topic, action, note = topics[index % len(topics)]
        location = rng.choice(locations)
        period = rounds[(index // len(topics)) % len(rounds)]
        number = 1000 + index
        title = f"{location}{topic} · {period} {number}"
        text = f"{period}期间在{location}办理。建议{action}，{note}。负责小组会在第{index % 16 + 1}周整理记录。"
        if index % 7 == 0:
            text += "\n".join(("",) + tuple(
                f"第{step}次在{rng.choice(locations)}登记项目 {number}。{action}，资料经小组成员复核后归档。"
                for step in range(1, 10)))
        posts.append([number, category, title, text])
        if category == 2:
            professional.append((number, action, note))
    if answer_count > len(answers) and not professional:
        raise ValueError("Additional answers require additional professional posts")
    for index in range(answer_count - len(answers)):
        parent, action, note = professional[index % len(professional)]
        answers.append([2000 + index, parent, f"补充做法是{action}。{note}。第{index + 1}组已在记录中确认。"])
    return dict(source, posts=posts, answers=answers)


def fixture_time(row_id):
    return datetime(2026, 11, 16) + timedelta(seconds=row_id)


def seed_sql(fixture):
    def literal(text):
        return "'" + text.replace("'", "''") + "'"

    print("SET NAMES utf8mb4;\nSET SESSION sql_mode = 'NO_BACKSLASH_ESCAPES';\nUSE demo;\nSTART TRANSACTION;")
    print("INSERT INTO tb_user (id,openid,nick_name,account_status) "
          "VALUES (700,'rag-ab-author','合成作者',0);")
    posts = [f"({cid},{category},{literal(title)},{literal(text)},700,1,0,'{fixture_time(cid)}')"
             for cid, category, title, text in fixture["posts"]]
    answers = [f"({aid},{cid},700,{literal(text)},1,0,'{fixture_time(aid)}')"
               for aid, cid, text in fixture["answers"]]
    print("INSERT INTO tb_content(content_id,content_type,title,content,publish_user_id,"
          "audit_status,is_deleted,create_time) VALUES")
    print(",\n".join(posts) + ";")
    print("INSERT INTO tb_question_answer(answer_id,question_id,user_id,content,"
          "audit_status,is_deleted,create_time) VALUES")
    print(",\n".join(answers) + ";\nCOMMIT;")


def seed_es(base, fixture):
    # Use the same fixtures as MySQL and the app's pre-created IK mappings.
    for index in ("content", "answer"):
        with urlopen(base.rstrip("/") + f"/{index}/_mapping", timeout=20) as response:
            mapping = json.load(response)[index]["mappings"]["properties"]
        name = "title" if index == "content" else "answerContent"
        if mapping[name].get("search_analyzer") != "ik_smart":
            raise SystemExit(f"{index} does not have the app's IK schema")

    docs = []
    titles = {cid: title for cid, _, title, _ in fixture["posts"]}
    default = {"auditStatus": 1, "isDeleted": 0}
    for cid, category, title, text in fixture["posts"]:
        docs.extend((
            {"create": {"_index": "content", "_id": str(cid)}},
            dict(default, contentId=cid, contentType=category, title=title,
                 content=text, publishUserId=700, liked=0, collectCount=0, commentCount=0,
                 createTime=fixture_time(cid).isoformat()),
        ))
    for aid, cid, text in fixture["answers"]:
        docs.extend((
            {"create": {"_index": "answer", "_id": str(aid)}},
            dict(default, answerId=aid, questionId=cid, questionTitle=titles[cid],
                 answerContent=text, userId=700, likeCount=0, commentCount=0, isAccepted=0,
                 createTime=fixture_time(aid).isoformat()),
        ))
    data = ("\n".join(json.dumps(doc, ensure_ascii=False) for doc in docs) + "\n").encode("utf-8")
    req = Request(base.rstrip("/") + "/_bulk?refresh=wait_for", data=data,
                  headers={"Content-Type": "application/x-ndjson"})
    with urlopen(req, timeout=30) as response:
        result = json.load(response)
    if result["errors"]:
        failures = [item["create"]["status"] for item in result["items"] if item["create"]["status"] >= 400]
        raise SystemExit(f"Elasticsearch fixture bulk failed with statuses {failures}")
    print(f"Seeded {len(result['items'])} documents into Elasticsearch")


def request_sample(arm, base, token, question, ai, phase, iteration):
    key = "ragab-" + uuid4().hex
    body = {"query": question["query"], "contentType": question["contentType"], "enableAi": ai}
    sample = {"arm": arm, "question": question["id"], "trace": key,
              "phase": phase, "round": iteration, "errors": []}
    start = time.perf_counter()
    try:
        response = post(base, "/rag/search", body, token=token, trace=key)
        sample["http_ms"] = (time.perf_counter() - start) * 1000
        if response.get("code") != 200 or not isinstance(response.get("data"), dict):
            sample["errors"].append(f"business code {response.get('code')}")
            return sample
        result = response["data"]
        results = result.get("list") or []
        sample["ids"] = [row["contentId"] for row in results]
        if not sample["ids"]:
            sample["errors"].append("empty results on labelled question")
        if len(sample["ids"]) != len(set(sample["ids"])) or len(sample["ids"]) > 10:
            sample["errors"].append("invalid count of unique parents")
        category = question["contentType"]
        if category is not None and any(row.get("contentType") != category for row in results):
            sample["errors"].append("wrong result category")
        if ai:
            generated = result.get("aiAnswer") or {}
            if generated.get("enabled") is not True or not generated.get("content"):
                sample["errors"].append("AI generation unavailable")
        elif result.get("aiAnswer") is not None:
            sample["errors"].append("unexpected AI answer")
    except HTTPError as exc:
        sample["errors"].append(f"HTTP {exc.code}")
    except (URLError, TimeoutError, ValueError, KeyError) as exc:
        sample["errors"].append(type(exc).__name__)
    sample.setdefault("http_ms", (time.perf_counter() - start) * 1000)
    return sample


def read_traces(logs, trace_ids):
    traces = {}
    for arm in ARMS:
        with logs[arm].open(encoding="utf-8", errors="replace") as log:
            for line in log:
                match = TRACE_LINE.match(line)
                if match and match[3] in trace_ids:
                    traces.setdefault(match[3], []).append(
                        (datetime.fromisoformat(match[1]), match[2], line.rstrip()))
    return traces


def add_stage_times(sample, lines):
    def find(fragment):
        return next((line for line in lines if fragment in line[2]), None)

    errors = sample["errors"]
    arm = sample["arm"]
    start = find("[RAG-FACADE] 开始检索") or find("[RAG-FACADE] 开始并行检索")
    end = find("[RAG-FACADE] 检索融合完成")
    if start and end:
        sample["retrieval_ms"] = (end[0] - start[0]).total_seconds() * 1000
    else:
        errors.append("missing retrieval span")

    es = find("ES 召回成功")
    dense = find("Qdrant 稠密召回完成") if arm == "A" else find("[VECTOR-RECALL] chunk 聚合")
    if not es or not dense or not find("[RAG-FUSION]"):
        errors.append("ES and dense Java fusion path not verified")
    degraded = any(level == "ERROR" or "召回失败" in text or "搜索失败" in text
                   for _, level, text in lines)
    if degraded:
        errors.append("degraded/error in application trace")

    prompt = find("[RAG-PROMPT] Prompt 构造完成")
    generated = find("[RAG-GENERATION] DeepSeek 生成成功")
    if sample["phase"] == "ai":
        if prompt and generated:
            sample["generation_ms"] = (generated[0] - prompt[0]).total_seconds() * 1000
            sample["references"] = int(prompt[2].rsplit("=", 1)[1])
        else:
            errors.append("missing model generation span")
        if find("总结缓存命中"):
            errors.append("summary cache hit")
    elif prompt or generated:
        errors.append("generation ran on retrieval request")


def percentiles(rows, field):
    values = sorted(row[field] for row in rows if not row["errors"] and field in row)
    if not values:
        return {"n": 0}
    return {"n": len(values), "p50": statistics.median(values),
            "p95": values[math.ceil(len(values) * 0.95) - 1]}


def report(samples, questions):
    comparison = {}
    for arm in ARMS:
        timings = [s for s in samples if s["arm"] == arm and s["phase"] == "retrieval"]
        ai = [s for s in samples if s["arm"] == arm and s["phase"] == "ai"]
        quality = []
        for row in timings:
            if row["round"] != 0:
                continue
            expected = set(questions[row["question"]]["relevant"])
            ids = row.get("ids", [])
            ranks = [i for i, cid in enumerate(ids[:10], 1) if cid in expected]
            quality.append({"question": row["question"], "ranks": ranks, "ids": ids, "errors": row["errors"]})
        eligible = [row for row in ai if not row["errors"]]
        comparison[arm] = {
            "quality": quality,
            "hit_at_1": sum(q["ranks"][:1] == [1] and not q["errors"] for q in quality) / len(quality),
            "recall_at_10": sum(len(q["ranks"]) / len(questions[q["question"]]["relevant"])
                                for q in quality if not q["errors"]) / len(quality),
            "hit_at_10": sum(bool(q["ranks"]) and not q["errors"] for q in quality) / len(quality),
            "mrr_at_10": sum(1 / q["ranks"][0] for q in quality if q["ranks"] and not q["errors"]) / len(quality),
            "retrieval": percentiles(timings, "retrieval_ms"),
            "http_no_ai": percentiles(timings, "http_ms"),
            "retrieval_attempts": len(timings),
            "retrieval_errors": sum(bool(row["errors"]) for row in timings),
            "ai_success": sum(not row["errors"] for row in ai),
            "ai_attempts": len(ai),
            "ai_median_ms": {field: statistics.median(row[field] for row in eligible)
                             for field in ("http_ms", "retrieval_ms", "generation_ms")} if eligible else {},
        }
    return comparison


def compare(args, fixture):
    bases = dict(zip(ARMS, args.urls, strict=True))
    logs = dict(zip(ARMS, map(Path, args.logs), strict=True))
    tokens = {}
    for arm in ARMS:
        if not logs[arm].is_file():
            raise SystemExit(f"Missing application log for {arm}")
        token = os.environ.get("RAG_AB_TOKEN")
        if not token:
            login = post(bases[arm], "/user/login", {"code": "test"})
            token = (login.get("data") or {}).get("token")
        if not token:
            raise SystemExit(f"{arm} login failed. Enable dev login on the isolated app or set RAG_AB_TOKEN.")
        tokens[arm] = token

    questions = {q["id"]: q for q in fixture["questions"]}
    samples = []
    rng = random.Random(20261116)

    with ThreadPoolExecutor(max_workers=args.workers) as workers:
        def run(arm, batch, phase, iteration):
            jobs = [workers.submit(request_sample, arm, bases[arm], tokens[arm], q,
                                   phase == "ai", phase, iteration) for q in batch]
            samples.extend(job.result() for job in jobs)

        for cycle in range(args.warmup + args.rounds):
            batch = list(questions.values())
            rng.shuffle(batch)
            phase = "warmup" if cycle < args.warmup else "retrieval"
            offset = cycle % len(ARMS)
            for arm in ARMS[offset:] + ARMS[:offset]:
                run(arm, batch, phase, cycle - args.warmup)
            print(f"{phase} cycle {cycle + 1} complete", flush=True)

        if not args.no_ai:
            for i, key in enumerate(AI_QUESTIONS):
                offset = i % len(ARMS)
                for arm in ARMS[offset:] + ARMS[:offset]:
                    run(arm, [questions[key]], "ai", i)
                print(f"AI case {key} complete", flush=True)

    traces = read_traces(logs, {s["trace"] for s in samples})
    for sample in samples:
        add_stage_times(sample, traces.get(sample["trace"], []))

    summary = report(samples, questions)
    payload = {"settings": {"rounds": args.rounds, "warmup": args.warmup, "workers": args.workers},
               "summary": summary, "samples": samples}
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for arm, stats in summary.items():
        print(arm, json.dumps({k: v for k, v in stats.items() if k != "quality"}, ensure_ascii=False))
    return int(any(s["errors"] for s in samples if s["phase"] != "warmup"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-sql", help="Emit the synthetic fixture SQL for a fresh isolated MySQL database")
    scale = commands.add_parser("scale-fixture", help="Extend labelled fixtures with synthetic distractors")
    scale.add_argument("--posts", type=int, required=True)
    scale.add_argument("--answers", type=int, required=True)
    scale.add_argument("--output", type=Path, required=True)
    es = commands.add_parser("seed-es", help="Load fixture documents into pre-created isolated IK indexes")
    es.add_argument("url")
    run = commands.add_parser("compare")
    run.add_argument("--urls", nargs=2, required=True, metavar=("BASELINE", "A"))
    run.add_argument("--logs", nargs=2, required=True, metavar=("BASELINE", "A"))
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--rounds", type=int, default=3)
    run.add_argument("--warmup", type=int, default=1)
    run.add_argument("--workers", type=int, default=2)
    run.add_argument("--no-ai", action="store_true")
    args = parser.parse_args()
    fixture = json.loads(args.fixture.read_text(encoding="utf-8"))
    if args.command == "seed-sql":
        seed_sql(fixture)
    elif args.command == "scale-fixture":
        scaled = scale_fixture(fixture, args.posts, args.answers)
        args.output.write_text(json.dumps(scaled, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif args.command == "seed-es":
        seed_es(args.url, fixture)
    else:
        if args.rounds < 1 or args.warmup < 0 or args.workers < 1:
            parser.error("rounds and workers must be positive, warmup must be nonnegative")
        return compare(args, fixture)
    return 0


if __name__ == "__main__":
    sys.exit(main())
