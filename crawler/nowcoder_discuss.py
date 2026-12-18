# -*- coding: utf-8 -*-
"""
站点 4 / 牛客网 · 讨论区（面经 / 求职笔记 / 校招动态）
数据：帖子标题、正文、发布时间、话题标签
枚举：/sitemap/circle/sitemap1.xml + sitemap2.xml（约 1.08 万条 URL，其中 discuss 帖约 3.8 千）
robots：仅禁止 /search、/nccommon、/ab/ab-test-flow；本脚本只走 sitemap 与帖子页
注意：部分帖子（如纯外链/活动页）为 JS 外壳、无正文，脚本自动跳过并计数
"""
import argparse
import re
import sys
from datetime import datetime
from html.parser import HTMLParser

from _common import Fetcher, clean, out_path, print_report, self_check, write_jsonl

SOURCE = "nowcoder_discuss"
SITEMAPS = [
    "https://www.nowcoder.com/sitemap1.xml",
    "https://www.nowcoder.com/sitemap2.xml",
]


class PostBodyParser(HTMLParser):
    """抽取 <div class="nc-post-content"> 内的纯文本，按 div 深度配平。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.active = False
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "div" and not self.active:
            cls = attr.get("class", "")
            if "nc-post-content" in cls:
                self.active = True
                self.depth = 1
                return
        if self.active:
            if tag in ("script", "style"):
                self._skip += 1
            elif tag == "div":
                self.depth += 1
            elif tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr"):
                self.parts.append("\n")

    def handle_endtag(self, tag):
        if not self.active:
            return
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self.active = False

    def handle_data(self, data):
        if self.active and not self._skip:
            self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = [clean(x) for x in raw.split("\n")]
        return "\n".join(x for x in lines if x)


def extract_body(html):
    p = PostBodyParser()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001
        pass
    return p.text()


def list_post_urls(fetcher, limit):
    seen, urls = set(), []
    for sm in SITEMAPS:
        try:
            xml = fetcher.get(sm)
        except Exception:  # noqa: BLE001
            continue
        for u in re.findall(r"<loc>([^<]+)</loc>", xml):
            if "/discuss/" not in u:
                continue
            pid = re.search(r"/discuss/(\d+)", u).group(1)
            if pid in seen:
                continue
            seen.add(pid)
            urls.append((pid, f"https://www.nowcoder.com/discuss/{pid}"))
            if len(urls) >= limit * 3:  # 多备一些，跳过无正文的
                break
        if len(urls) >= limit * 3:
            break
    return urls


def parse_post(html, pid, url):
    m = re.search(r"<title>([^<]*)</title>", html)
    title = clean(m.group(1)).replace("_牛客网", "").strip() if m else ""
    body = extract_body(html)
    if not title or len(body) < 200:
        return None

    date = ""
    m = re.search(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", html)
    if m:
        date = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    if not date:
        m = re.search(r"(20\d{2}-\d{2}-\d{2})", html)
        if m:
            date = m.group(1)

    tags = []
    m = re.search(r'name="keywords"\s+content="([^"]*)"', html)
    if m:
        tags = [clean(x) for x in m.group(1).split(",") if clean(x)][:8]

    return {
        "source": SOURCE,
        "source_url": url,
        "post_id": pid,
        "title": title,
        "content": body,
        "content_len": len(body),
        "publish_date": date,
        "tags": "/".join(tags),
        "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--max-try", type=int, default=200)
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args()

    fetcher = Fetcher(referer="https://www.nowcoder.com/", delay=args.delay)
    print("[1/2] 从 sitemap 枚举帖子 URL ...")
    pool = list_post_urls(fetcher, args.max_try)
    print(f"      候选 URL: {len(pool)}")

    records, empty = [], 0
    for n, (pid, url) in enumerate(pool, 1):
        if len(records) >= args.limit:
            break
        try:
            rec = parse_post(fetcher.get(url), pid, url)
            if rec:
                records.append(rec)
            else:
                empty += 1
        except Exception:  # noqa: BLE001
            empty += 1
        if n % 10 == 0:
            print(f"      已试 {n}，成功 {len(records)}，无正文 {empty}")

    path = out_path(SOURCE, "posts")
    write_jsonl(path, records)
    print(f"[2/2] 已落盘: {path}（无正文跳过 {empty} 条）")

    ok = print_report(
        "牛客网·讨论区",
        self_check(path, ["title", "content"], min_records=5),
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
