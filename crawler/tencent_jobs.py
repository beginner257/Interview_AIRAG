# -*- coding: utf-8 -*-
"""
站点 5 / 腾讯 · 社会招聘（官方公开查询接口）
数据：JD 全字段（岗位名/城市/BG/类别/职责/要求/工作年限/更新时间）
枚举：tencentcareer/api/post/Query 分页（pageSize=100，共 2013 条）
详情：tencentcareer/api/post/ByPostId 补全 Requirement/Introduction
说明：接口由前端页面直接调用，无需登录、无需浏览器渲染
"""
import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime

from _common import Fetcher, clean, out_path, print_report, self_check, write_jsonl

SOURCE = "tencent"
BASE = "https://careers.tencent.com/tencentcareer/api/post"
class ApiFetcher(Fetcher):
    """复用限速器，但返回 JSON。"""

    def json(self, url):
        text = self.get(url)
        return json.loads(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--page-size", type=int, default=100)
    ap.add_argument("--detail-limit", type=int, default=200)
    ap.add_argument("--delay", type=float, default=0.6)
    args = ap.parse_args()

    fetcher = ApiFetcher(referer="https://careers.tencent.com/", delay=args.delay)

    ts = int(time.time() * 1000)
    first = fetcher.json(f"{BASE}/Query?timestamp={ts}&pageIndex=1&pageSize={args.page_size}&language=zh-cn&area=cn")
    total = first["Data"]["Count"]
    pages = (total + args.page_size - 1) // args.page_size
    print(f"[1/3] 接口可用：共 {total} 条，{pages} 页")

    raw = list(first["Data"]["Posts"])
    for page in range(2, pages + 1):
        try:
            d = fetcher.json(f"{BASE}/Query?timestamp={ts}&pageIndex={page}&pageSize={args.page_size}&language=zh-cn&area=cn")
            posts = d["Data"]["Posts"]
            raw.extend(posts)
            print(f"      第 {page}/{pages} 页 +{len(posts)}，累计 {len(raw)}")
        except Exception as exc:  # noqa: BLE001
            print(f"      第 {page} 页失败：{str(exc)[:60]}")

    records = []
    for p in raw:
        records.append({
            "source": SOURCE,
            "source_url": p.get("PostURL", ""),
            "post_id": p.get("PostId", ""),
            "job_name": clean(p.get("RecruitPostName")),
            "company": clean(p.get("ComName")) or "腾讯",
            "company_full": "腾讯" + ("·" + clean(p.get("BGName")) if p.get("BGName") else ""),
            "bg": clean(p.get("BGName")),
            "category": clean(p.get("CategoryName")),
            "product": clean(p.get("ProductName")),
            "city": clean(p.get("LocationName")),
            "work_years": clean(p.get("RequireWorkYearsName")),
            "responsibility": clean(p.get("Responsibility")),
            "requirement": "",
            "department_intro": "",
            "update_time": clean(p.get("LastUpdateTime")),
            "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })

    print(f"[2/3] 补全详情（上限 {args.detail_limit}）...")
    got = 0
    for i, rec in enumerate(records[: args.detail_limit], 1):
        if not rec["post_id"]:
            continue
        try:
            d = fetcher.json(f"{BASE}/ByPostId?postId={rec['post_id']}&language=zh-cn").get("Data") or {}
            if d.get("Requirement"):
                rec["requirement"] = clean(d["Requirement"])
                rec["department_intro"] = clean(d.get("DepartmentIntroduction") or d.get("Introduction") or "")[:800]
                got += 1
        except Exception:  # noqa: BLE001
            pass
        if i % 50 == 0:
            print(f"      进度 {i}，已补全 {got}")

    path = out_path(SOURCE, "jd")
    write_jsonl(path, records)
    print(f"[3/3] 已落盘: {path}（详情覆盖 {got}/{len(records)}）")

    ok = print_report(
        "腾讯·社会招聘",
        self_check(path, ["job_name", "company", "city", "responsibility"], min_records=100),
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
