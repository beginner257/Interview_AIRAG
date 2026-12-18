# -*- coding: utf-8 -*-
"""
腾讯社招 · 详情补全（断点续跑）
读取 tencent_jd_*.jsonl，对 requirement 为空的记录调用 ByPostId 补全，
支持并发与中断后继续。
"""
import argparse
import glob
import json
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from _common import DATA_DIR, clean, print_report, self_check

BASE = "https://careers.tencent.com/tencentcareer/api/post/ByPostId"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": "https://careers.tencent.com/",
}
lock = threading.Lock()


def fetch_detail(post_id, retries=3):
    url = f"{BASE}?postId={post_id}&language=zh-cn"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8")).get("Data") or {}
            return data
        except Exception:  # noqa: BLE001
            time.sleep(1.5 * (attempt + 1))
    return None


def save(path, records):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--delay", type=float, default=0.35)
    ap.add_argument("--limit", type=int, default=0, help="0 表示补全全部缺失")
    args = ap.parse_args()

    pattern = os.path.join(DATA_DIR, "tencent_jd_*.jsonl")
    files = sorted(glob.glob(pattern))
    if not files:
        raise SystemExit(f"未找到 {pattern}")
    path = files[-1]
    records = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    todo = [r for r in records if not r.get("requirement") and r.get("post_id")]
    if args.limit:
        todo = todo[: args.limit]
    print(f"文件: {os.path.basename(path)}")
    print(f"总记录 {len(records)}，已有要求 {sum(1 for r in records if r.get('requirement'))}，待补 {len(todo)}")

    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {}
        for r in todo:
            futs[pool.submit(fetch_detail, r["post_id"])] = r
            time.sleep(args.delay / args.workers)
        for fut in as_completed(futs):
            r = futs[fut]
            try:
                d = fut.result() or {}
            except Exception:  # noqa: BLE001
                d = {}
            if d.get("Requirement"):
                r["requirement"] = clean(d["Requirement"])
                r["department_intro"] = clean(d.get("DepartmentIntroduction") or d.get("Introduction") or "")[:800]
                r["detail_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            done += 1
            if done % 200 == 0:
                save(path, records)
                print(f"  进度 {done}/{len(todo)}，已补 {sum(1 for x in records if x.get('requirement'))}")

    save(path, records)
    ok = print_report("腾讯·详情补全", self_check(path, ["job_name", "city", "responsibility"], min_records=100))
    covered = sum(1 for r in records if r.get("requirement"))
    print(f"requirement 覆盖: {covered}/{len(records)} ({covered/len(records)*100:.1f}%)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
