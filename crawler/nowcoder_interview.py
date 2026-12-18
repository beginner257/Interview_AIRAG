# -*- coding: utf-8 -*-
"""
站点 8 / 牛客网 · 面经（合规采集 + 去标识化）
- robots：www.nowcoder.com 仅禁止 /search、/nccommon、/ab/ab-test-flow，讨论区帖子页允许
- 正文：桌面版为 JS 外壳，改走 m.nowcoder.com/discuss/{id}（服务端渲染）
- 注意：移动端页面在「完整版 170KB」与「外壳 5.7KB」间随机切换，脚本自动重试
- 去标识化：丢弃作者昵称/学校/IP/authorId，正文清洗联系方式与学校名，时间只保留到月
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from _common import Fetcher, clean, out_path, print_report, self_check, strip_html, write_jsonl
from _deid import deid_audit, deidentify_text, month_of

SOURCE = "nowcoder_interview"
SITEMAPS = ["https://www.nowcoder.com/sitemap1.xml", "https://www.nowcoder.com/sitemap2.xml"]
TITLE_KW = ("面经", "一面", "二面", "三面", "四面", "HR面", "hr面", "笔试", "面试")
BODY_KW = ("面试官", "一面", "二面", "自我介绍", "手撕", "八股")


def list_discuss_ids(fetcher, limit):
    seen, ids = set(), []
    for sm in SITEMAPS:
        try:
            xml = fetcher.get(sm)
        except Exception:  # noqa: BLE001
            continue
        for u in re.findall(r"<loc>([^<]+)</loc>", xml):
            if "/discuss/" not in u:
                continue
            pid = re.search(r"/discuss/(\d+)", u).group(1)
            if pid not in seen:
                seen.add(pid)
                ids.append(pid)
                if len(ids) >= limit:
                    return ids
    return ids


def fetch_post(fetcher, pid, tries=6):
    """移动端页面随机返回外壳，重试直到拿到完整版。"""
    url = f"https://m.nowcoder.com/discuss/{pid}"
    for _ in range(tries):
        try:
            html = fetcher.get(url)
        except Exception:  # noqa: BLE001
            continue
        if len(html) > 20000 and "__INITIAL_STATE__" in html:
            return html
        time.sleep(1.2)
    return ""


def parse_post(html, pid):
    m = re.search(r"window\.__INITIAL_STATE__\s*=\s*", html)
    if not m:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(html[m.end():])
    except Exception:  # noqa: BLE001
        return None
    prefetch = obj.get("prefetchData") or {}
    cd = None
    for v in prefetch.values():
        if isinstance(v, dict) and "ssrCommonData" in v:
            cd = (v.get("ssrCommonData") or {}).get("contentData")
            if cd:
                break
    if not cd:
        return None

    title_raw = clean(cd.get("title"))
    body_html = cd.get("richText") or cd.get("content") or ""
    body_raw = strip_html(body_html)
    if len(body_raw) < 80:
        return None

    title, hits1 = deidentify_text(title_raw)
    body, hits2 = deidentify_text(body_raw)
    hits = {k: hits1.get(k, 0) + hits2.get(k, 0) for k in set(hits1) | set(hits2)}

    is_iv = any(k in title_raw for k in TITLE_KW) or any(k in body_raw for k in BODY_KW)

    return {
        "source": SOURCE,
        "source_url": f"https://www.nowcoder.com/discuss/{pid}",
        "post_id": pid,
        "title": title,
        "content": body,
        "word_count": len(body),
        "publish_month": month_of(cd.get("createTime")),
        "is_interview": is_iv,
        "doc_type": "面经" if is_iv else "其他",
        "deid_hits": hits,
        "deidentified": True,
        "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60, help="目标抓取条数（面经相关）")
    ap.add_argument("--max-try", type=int, default=400, help="最多尝试的帖子数")
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    fetcher = Fetcher(referer="https://m.nowcoder.com/", delay=args.delay)
    print("[1/2] 从 sitemap 枚举帖子 ID ...")
    ids = list_discuss_ids(fetcher, args.max_try)
    print(f"      候选 {len(ids)} 条")

    path = out_path(SOURCE, "posts")
    records, seen = [], set()
    if os.path.exists(path):  # 断点续跑
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    records.append(r)
                    seen.add(r["post_id"])
        print(f"      已有 {len(records)} 条，本次只补新帖")

    todo = [i for i in ids if i not in seen]
    print(f"      待尝试 {len(todo)} 条（并发 {args.workers}）")
    shell = skipped = 0
    lock = threading.Lock()
    tls = threading.local()

    def work(pid):
        if not hasattr(tls, "f"):
            tls.f = Fetcher(referer="https://m.nowcoder.com/", delay=args.delay)
        html = fetch_post(tls.f, pid)
        if not html:
            return ("shell", pid)
        rec = parse_post(html, pid)
        if not rec or not rec["is_interview"]:
            return ("skip", pid)
        return ("ok", rec)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for kind, val in pool.map(work, todo):
            with lock:
                if kind == "ok":
                    if val["post_id"] not in seen:
                        seen.add(val["post_id"])
                        records.append(val)
                        if len(records) % 10 == 0:
                            print(f"      累计 {len(records)} 条面经")
                    if len(records) >= args.limit:
                        break
                elif kind == "shell":
                    shell += 1
                else:
                    skipped += 1

    write_jsonl(path, records)
    print(f"[2/2] 已落盘: {path}（外壳 {shell}，非面经/解析空 {skipped}）")

    ok = print_report(
        "牛客网·面经（去标识化）",
        self_check(path, ["title", "content", "publish_month"], min_records=5),
    )

    # 去标识化复检
    bad = 0
    for r in records:
        if deid_audit(r["title"] + "\n" + r["content"]):
            bad += 1
        for f in ("author", "nickname", "school", "ip4", "authorId", "uuid"):
            if f in r:
                bad += 1
    print(f"[去标识化复检] 残留敏感模式/敏感字段的记录: {bad} 条 -> {'PASS' if bad == 0 else 'FAIL'}")
    if bad:
        sys.exit(1)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
