# -*- coding: utf-8 -*-
"""
站点 3 / 重庆市普通高校毕业生智慧就业平台（官方）
数据：JD（重庆本地岗位，含职能/人数/经验/学历/职责/地址/企业）
枚举：/job 列表页 → /job/view/id/{id}
robots：站点无 robots.txt（返回 404），公开页面可访问；限速 1.5s
"""
import argparse
import re
import sys
from datetime import datetime

from _common import Fetcher, clean, out_path, print_report, self_check, strip_html, write_jsonl

SOURCE = "cqbys"
LIST_URL = "https://www.cqbys.com/job"
BASE = "https://www.cqbys.com"


def list_ids(fetcher):
    html = fetcher.get(LIST_URL)
    ids = re.findall(r"job/view/id/(\d+)", html)
    seen, uniq = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            uniq.append(i)
    return uniq


def parse_detail(html, url, job_id):
    title = ""
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    if m:
        title = clean(strip_html(m.group(1)))
    if not title:
        m = re.search(r"<title>([^<|]*)", html)
        title = clean(m.group(1)) if m else ""
    if not title:
        return None

    # 基本信息：<li>标签：<span>值</span></li>
    info = {}
    for label, value in re.findall(r"<li>\s*([^<：:]{2,10})[：:]\s*<span>([^<]*)</span>", html):
        info[clean(label)] = clean(strip_html(value))

    # 岗位性质行：全职 | 本科及以上
    nature = ""
    m = re.search(r'class="separator">\|</span>\s*([^<]+)\s*<span class="separator">\|</span>\s*([^<]+)', html)
    if m:
        nature = f"{clean(m.group(1))} | {clean(m.group(2))}"

    salary = ""
    m = re.search(r'class="[^"]*text-orange salary[^"]*">\s*([^<]{1,20}?)\s*<', html)
    if m:
        salary = clean(m.group(1))

    company = ""
    m = re.search(r'companydetail/view/id/\d+"[^>]*>([^<]+)<', html)
    if m:
        company = clean(m.group(1))

    city = ""
    m = re.search(r"\|</span>\s*([^<]*?(?:市|区|县)[^<]*?)\s*<span", html)
    if m:
        city = clean(m.group(1))

    duties = ""
    m = re.search(r'<h5 class="mge-title">职位详情</h5>.*?<div class="aContent">(.*?)</div>\s*</div>', html, re.S)
    if m:
        duties = strip_html(m.group(1))

    address = ""
    m = re.search(r'<div class="address-container">\s*<p>(.*?)</p>', html, re.S)
    if m:
        address = clean(strip_html(m.group(1)))

    company_info = ""
    m = re.search(r'<h5 class="mge-title">公司信息</h5>.*?<div class="aContent">(.*?)</div>', html, re.S)
    if m:
        company_info = strip_html(m.group(1))[:800]

    updated = ""
    m = re.search(r"(\d{4}-\d{2}-\d{2})\s*更新", html)
    if m:
        updated = m.group(1)

    return {
        "source": SOURCE,
        "source_url": url,
        "job_id": job_id,
        "job_name": title,
        "company": company,
        "city": city,
        "salary": salary,
        "nature": nature,
        "category": info.get("职能类别", ""),
        "headcount": info.get("招聘人数", ""),
        "work_year": info.get("工作经验", ""),
        "major": info.get("需求专业", ""),
        "duties": duties,
        "body_available": bool(duties),
        "address": address,
        "company_info": company_info,
        "update_date": updated,
        "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args()

    fetcher = Fetcher(referer=LIST_URL, delay=args.delay)
    print("[1/2] 枚举列表页岗位 ID ...")
    ids = list_ids(fetcher)[: args.limit]
    print(f"      可用 ID: {len(ids)}")

    records, failed = [], []
    for n, jid in enumerate(ids, 1):
        url = f"{BASE}/job/view/id/{jid}"
        try:
            rec = parse_detail(fetcher.get(url), url, jid)
            if rec and rec["job_name"]:
                records.append(rec)
            else:
                failed.append((jid, "解析为空"))
        except Exception as exc:  # noqa: BLE001
            failed.append((jid, str(exc)[:60]))
        if n % 10 == 0:
            print(f"      进度 {n}/{len(ids)}，成功 {len(records)}")

    path = out_path(SOURCE, "jd")
    write_jsonl(path, records)
    print(f"[2/2] 已落盘: {path}（失败 {len(failed)} 条）")

    ok = print_report(
        "重庆高校毕业生就业平台",
        self_check(path, ["job_name", "company", "city", "salary"], min_records=5),
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
