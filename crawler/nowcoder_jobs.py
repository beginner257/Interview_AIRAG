# -*- coding: utf-8 -*-
"""
站点 1 / 牛客网 · 职位库
数据：JD（岗位名/公司/城市/薪资/学历/职责/要求/届别/招聘类型）
枚举：https://www.nowcoder.com/nowpick/sitemap1.xml（约 285 条职位 URL）
robots：仅禁止 /search、/nccommon、/ab/ab-test-flow，职位页可抓
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

from _common import Fetcher, clean, out_path, print_report, self_check, write_jsonl

SITEMAP = "https://www.nowcoder.com/nowpick/sitemap1.xml"
BASE = "https://www.nowcoder.com"
SOURCE = "nowcoder_jobs"

EDU_MAP = {5000: "本科", 4000: "硕士", 3000: "博士", 2000: "大专", 1000: "中专", 0: "不限"}


def list_job_urls(fetcher, limit):
    xml = fetcher.get(SITEMAP)
    urls = re.findall(r"<loc>([^<]+)</loc>", xml)
    jobs = [u for u in urls if "/jobs/detail/" in u]
    seen, uniq = set(), []
    for u in jobs:
        jid = re.search(r"/jobs/detail/(\d+)", u).group(1)
        if jid not in seen:
            seen.add(jid)
            uniq.append(f"{BASE}/jobs/detail/{jid}")
    return uniq[:limit]


def parse_job(html, url):
    idx = html.find("window.__INITIAL_STATE__=")
    if idx < 0:
        return None
    idx += len("window.__INITIAL_STATE__=")
    obj, _ = json.JSONDecoder().raw_decode(html[idx:])
    store = obj.get("store", {}).get("jobDetail", {})
    detail = store.get("detail") or {}
    company = store.get("jobCompany") or {}
    if not detail.get("jobName"):
        return None

    ext = {}
    if detail.get("ext"):
        try:
            ext = json.loads(detail["ext"])
        except Exception:  # noqa: BLE001
            ext = {}

    def ts(ms):
        if not ms:
            return ""
        try:
            return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d")
        except Exception:  # noqa: BLE001
            return ""

    # salaryType: 1=元/天, 2=K/月；0-9999999 表示面议
    salary = ""
    smin, smax = detail.get("salaryMin"), detail.get("salaryMax")
    if smin == 0 and (smax or 0) >= 9999999:
        salary = "面议"
    elif smin and smax:
        if detail.get("salaryType") == 1:
            salary = f"{smin}-{smax}元/天"
        elif detail.get("salaryType") == 2:
            month = detail.get("salaryMonth") or 0
            salary = f"{smin}-{smax}K/月" + (f"×{month}薪" if month not in (0, 12) else "")

    return {
        "source": SOURCE,
        "source_url": url,
        "job_id": str(detail.get("id", "")),
        "job_name": clean(detail.get("jobName")),
        "company": clean(company.get("companyName")),
        "company_industry": clean(company.get("category")),
        "company_scale": clean(company.get("scale") or company.get("personScales")),
        "city": "/".join(detail.get("jobCityList") or []) or clean(detail.get("jobCity")),
        "address": clean(detail.get("jobAddress")),
        "salary": salary,
        "edu_level_code": detail.get("eduLevel"),
        "edu_level": EDU_MAP.get(detail.get("eduLevel"), ""),
        "work_year": clean(str(detail.get("workYearType") or "")),
        "graduation_year": clean(str(detail.get("graduationYear") or "")),
        "recruit_type": clean(str(detail.get("recruitType") or "")),
        "job_keys": clean(detail.get("jobKeys")),
        "duties": clean(ext.get("infos", "")),
        "requirements": clean(ext.get("requirements", "")),
        "publish_time": ts(detail.get("createTime")),
        "update_time": ts(detail.get("updateTime")),
        "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args()

    fetcher = Fetcher(referer="https://www.nowcoder.com/", delay=args.delay)
    print(f"[1/2] 读取 sitemap 枚举职位 URL（上限 {args.limit}）...")
    urls = list_job_urls(fetcher, args.limit)
    print(f"      可用 URL: {len(urls)}")

    path = out_path(SOURCE, "jd")
    records, have = [], set()
    if os.path.exists(path):  # 断点续跑：保留已抓到的，只补缺失
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    records.append(r)
                    have.add(r["job_id"])
        print(f"      已存在 {len(records)} 条，本次只补缺失")

    failed = []
    todo = [(u, u.rsplit("/", 1)[-1]) for u in urls if u.rsplit("/", 1)[-1] not in have]
    for n, (url, jid) in enumerate(todo, 1):
        try:
            rec = parse_job(fetcher.get(url), url)
            if rec:
                records.append(rec)
                have.add(rec["job_id"])
            else:
                failed.append((url, "解析为空"))
        except Exception as exc:  # noqa: BLE001
            failed.append((url, str(exc)[:80]))
        if n % 20 == 0:
            print(f"      进度 {n}/{len(todo)}，累计 {len(records)}")

    write_jsonl(path, records)
    print(f"[2/2] 已落盘: {path}（失败 {len(failed)} 条）")

    ok = print_report(
        "牛客网·职位库",
        self_check(path, ["job_name", "company", "city", "duties", "requirements"], min_records=5),
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
