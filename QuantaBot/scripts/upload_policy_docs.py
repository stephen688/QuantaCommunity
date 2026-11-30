"""批量录入政策文档到 demo0(POST /bot/knowledge/policy-docs,OPERATIONS_ADMIN 权限)。

用法:
  1. 取得一个具备运营管理员角色的管理员 JWT(登录接口或 dev 工具),
     写入环境变量 DEMO0_ADMIN_TOKEN(不要写进任何会入库/入 Git 的文件);
  2. uv run python scripts/upload_policy_docs.py           # 干跑,只校验不发送
     uv run python scripts/upload_policy_docs.py --apply   # 真实录入
  3. 录入后 bot 侧用 since=<录入起始时间> 做增量摄取;
     若想全量重摄,直接用 since=0。

安全:token 只从环境变量读取;URL/计数可打印,token 永不打印。
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = os.environ.get("DEMO0_BASE_URL", "http://localhost:9191")
DOCS_PATH = Path(__file__).with_name("policy-docs-output.json")
RATE_LIMIT_PER_MIN = 15  # bot-policy-write 限流 20/min,留安全余量


def load_docs() -> list[dict]:
    docs = json.loads(DOCS_PATH.read_text(encoding="utf-8"))
    seen = set()
    for d in docs:
        assert set(d) == {"docId", "title", "content"}, f"字段异常: {d.get('docId')}"
        assert d["docId"] not in seen, f"docId 重复: {d['docId']}"
        seen.add(d["docId"])
        assert len(d["docId"]) <= 64 and len(d["title"]) <= 200 and d["content"].strip()
    return docs


def upsert(doc: dict, token: str) -> int:
    body = json.dumps(doc, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}/bot/knowledge/policy-docs",
        data=body,
        method="POST",
        headers={"authorization": token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        print(f"    HTTP {e.status}: {e.read().decode('utf-8', 'replace')[:200]}")
        return e.status


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="真实发送(默认干跑)")
    args = parser.parse_args()

    docs = load_docs()
    print(f"共 {len(docs)} 篇,目标 {BASE_URL},模式: {'真实录入' if args.apply else '干跑'}")

    token = os.environ.get("DEMO0_ADMIN_TOKEN", "").strip()
    if args.apply and not token:
        sys.exit("缺少 DEMO0_ADMIN_TOKEN 环境变量(管理员 JWT),拒绝发送")

    ok = fail = 0
    for i, d in enumerate(docs, 1):
        print(f"[{i}/{len(docs)}] {d['docId']:<28} {d['title']}")
        if not args.apply:
            continue
        status = upsert(d, token)
        if status == 200:
            ok += 1
        else:
            fail += 1
        if i < len(docs):  # 尊重限流:每条间隔 4.5s → ~13/min
            time.sleep(4.5)

    print(f"\n完成: 成功 {ok},失败 {fail}" + ("(干跑未发送)" if not args.apply else ""))
    if args.apply and ok:
        print("下一步: bot 侧 since=<本轮开始时间> 增量摄取;或 since=0 全量重摄。")


if __name__ == "__main__":
    main()
