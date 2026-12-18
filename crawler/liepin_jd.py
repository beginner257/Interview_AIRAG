# -*- coding: utf-8 -*-
"""
站点 2 / 猎聘 · 静态 SEO 落地页 + 职位详情页（两段式）
数据：JD 全字段（岗位名/公司/城市/薪资/学历/行业规模 + 职位描述/职位要求/截止日期）
枚举：/city-{城市缩写}/zp{关键词}/ 静态页 → /job/{id}.shtml 详情页
robots：Disallow /*?* 与 /api/com.liepin.campus*；本脚本只访问无参数的静态路径
"""
import argparse
import re
import sys
from datetime import datetime

from _common import Fetcher, clean, out_path, print_report, self_check, strip_html, write_jsonl

SOURCE = "liepin"

TARGETS = [
    ("深圳", "Java开发实习生", "https://www.liepin.com/city-sz/zpjavakaifashixisheng/"),
    ("深圳", "大模型应用开发", "https://www.liepin.com/city-sz/zpdmxyykfgcsz24g/"),
    ("成都", "Java开发岗", "https://www.liepin.com/city-cd/zpjavakfg/"),
    ("成都", "大数据实习生", "https://www.liepin.com/city-cd/zpdashujushixisheng/"),
    ("重庆", "Java", "https://www.liepin.com/city-cq/zpjava/"),
]


def parse_cards(html, page_url):
    # 卡片链接写在 job-detail-header-box 之前的 <a> 上，
    # 因此按 header 位置向前回溯最近的 /job/ 链接，避免错配到相邻卡片。
    records = []
    for m in re.finditer(r'<div class="job-detail-header-box">', html):
        start = m.start()
        block = html[start:start + 2500]
        head = html[max(0, start - 900):start]
        links = re.findall(r'href="(https://www\.liepin\.com/job/[^"]+)"', head)
        job_url = links[-1] if links else page_url

        m_title = re.search(r'<div title="([^"]*)"[^>]*class="ellipsis-1"', block)
        if not m_title:
            continue
        name = clean(m_title.group(1))
        if not name or "专场" in name:
            continue

        m_city = re.search(r'class="job-dq-box">.*?<span class="ellipsis-1">([^<]+)</span>', block, re.S)
        m_sal = re.search(r'class="job-salary">([^<]*)<', block)
        m_lab = re.findall(r'class="labels-tag"[^>]*>([^<]+)<', block)
        m_com = re.search(r'class="company-name[^"]*">([^<]+)<', block)
        m_ind = re.search(r'class="company-tags-box[^"]*">(.*?)</div>', block, re.S)

        tags = [clean(x) for x in re.findall(r"<span>([^<]+)</span>", m_ind.group(1))] if m_ind else []
        records.append({
            "source": SOURCE,
            "source_url": job_url,
            "page_url": page_url,
            "job_name": name,
            "company": clean(m_com.group(1)) if m_com else "",
            "city": clean(m_city.group(1)) if m_city else "",
            "salary": clean(m_sal.group(1)) if m_sal else "",
            "edu_level": clean(m_lab[0]) if m_lab else "",
            "labels": "/".join(tags),
            "industry": tags[0] if tags else "",
            "finance_stage": tags[1] if len(tags) > 1 else "",
            "company_scale": tags[2] if len(tags) > 2 else "",
            "job_desc": "",
            "company_intro": "",
            "deadline": "",
            "headcount": "",
            "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
    return records


def fetch_detail(fetcher, url):
    """详情页：职位介绍 + 公司简介。失败返回空串，不阻塞整体。"""
    try:
        html = fetcher.get(url)
    except Exception:  # noqa: BLE001
        return "", "", "", ""
    desc = ""
    m = re.search(r'data-selector="job-intro-content"[^>]*>(.*?)</dd>', html, re.S)
    if m:
        desc = strip_html(m.group(1))
    intro = ""
    m = re.search(r'<section class="company-intro-container".*?>(.*?)</section>', html, re.S)
    if m:
        intro = strip_html(m.group(1))[:1200]
    deadline = ""
    m = re.search(r"截止日期[：:]\s*([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)", desc)
    if m:
        deadline = m.group(1)
    headcount = ""
    m = re.search(r"招聘人数[：:]\s*(\d+)\s*人", desc)
    if m:
        headcount = m.group(1)
    return desc, intro, deadline, headcount


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=2.0)
    ap.add_argument("--detail-limit", type=int, default=60, help="抓取详情页的条数上限")
    args = ap.parse_args()

    fetcher = Fetcher(referer="https://www.liepin.com/", delay=args.delay)
    all_records = []

    print("[1/3] 抓取列表页 ...")
    for city, kw, url in TARGETS:
        try:
            rows = parse_cards(fetcher.get(url), url)
            for r in rows:
                r["query_city"] = city
                r["query_keyword"] = kw
            all_records.extend(rows)
            print(f"  {city}/{kw}: {len(rows)} 条")
        except Exception as exc:  # noqa: BLE001
            print(f"  {city}/{kw}: 失败 {str(exc)[:60]}")

    seen, uniq = set(), []
    for r in all_records:
        key = (r["job_name"], r["company"], r["city"], r["salary"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    print(f"  去重 {len(all_records)} → {len(uniq)}")

    print(f"[2/3] 抓取详情正文（上限 {args.detail_limit}）...")
    got = 0
    for n, r in enumerate(uniq[: args.detail_limit], 1):
        if not r["source_url"].startswith("https://www.liepin.com/job/"):
            continue
        desc, intro, deadline, headcount = fetch_detail(fetcher, r["source_url"])
        if desc:
            r.update(job_desc=desc, company_intro=intro, deadline=deadline, headcount=headcount)
            got += 1
        if n % 15 == 0:
            print(f"      进度 {n}，已获正文 {got}")

    path = out_path(SOURCE, "jd")
    write_jsonl(path, uniq)
    print(f"[3/3] 已落盘: {path}（正文覆盖 {got}/{len(uniq)}）")

    ok = print_report(
        "猎聘·列表+详情",
        self_check(path, ["job_name", "company", "city", "salary"], min_records=10),
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
