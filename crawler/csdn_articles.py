# -*- coding: utf-8 -*-
"""
站点 4 / CSDN · 求职笔记与技术面经文章
数据：文章标题、正文、发布时间、标签、作者
枚举：https://www.csdn.net/nav/{频道} 频道页（服务端渲染，每页 20-25 篇）
robots：未对文章页设限；限速 2s，仅抓公开文章页
"""
import argparse
import re
import sys
from datetime import datetime
from html.parser import HTMLParser

from _common import Fetcher, clean, out_path, print_report, self_check, strip_html, write_jsonl

SOURCE = "csdn"
CHANNELS = ["career", "java", "ai", "python", "bigdata"]


class ArticleParser(HTMLParser):
    """抽取 <div id="content_views"> 正文，按 div 深度配平。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.depth = 0
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "div" and not self.active and attr.get("id") == "content_views":
            self.active = True
            self.depth = 1
            return
        if self.active:
            if tag in ("script", "style"):
                self._skip += 1
            elif tag == "div":
                self.depth += 1
            elif tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr", "pre"):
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
    p = ArticleParser()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001
        pass
    txt = p.text()
    if len(txt) < 300:
        m = re.search(r'<article[^>]*>(.*?)</article>', html, re.S)
        if m:
            txt = strip_html(m.group(1))
    return txt


def list_articles(fetcher):
    seen, items = set(), []
    for ch in CHANNELS:
        try:
            html = fetcher.get(f"https://www.csdn.net/nav/{ch}")
        except Exception as exc:  # noqa: BLE001
            print(f"  频道 {ch} 失败: {str(exc)[:50]}")
            continue
        urls = re.findall(r"https://blog\.csdn\.net/[A-Za-z0-9_]+/article/details/\d+", html)
        added = 0
        for u in urls:
            if u in seen:
                continue
            seen.add(u)
            items.append((ch, u))
            added += 1
        print(f"  频道 {ch}: 新增 {added} 篇")
    return items


def parse_article(html, url, channel):
    m = re.search(r"<title>([^<]*)</title>", html)
    title = clean(m.group(1)).replace("_CSDN博客", "").strip() if m else ""
    body = extract_body(html)
    if not title or len(body) < 300:
        return None

    date = ""
    m = re.search(r'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})', html) or re.search(
        r"(20\d{2}-\d{2}-\d{2})\s*\d{2}:\d{2}:\d{2}", html
    )
    if m:
        date = m.group(1)

    author = ""
    m = re.search(r'"author"\s*:\s*\{[^}]*"name"\s*:\s*"([^"]*)"', html)
    if m:
        author = clean(m.group(1))

    tags = []
    m = re.search(r'name="keywords"\s+content="([^"]*)"', html)
    if m:
        tags = [clean(x) for x in m.group(1).split(",") if clean(x)][:8]

    return {
        "source": SOURCE,
        "source_url": url,
        "channel": channel,
        "title": title,
        "author": author,
        "content": body,
        "content_len": len(body),
        "publish_date": date,
        "tags": "/".join(tags),
        "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--delay", type=float, default=2.0)
    args = ap.parse_args()

    fetcher = Fetcher(referer="https://www.csdn.net/", delay=args.delay)
    print("[1/2] 枚举频道页文章 ...")
    items = list_articles(fetcher)
    print(f"      去重后候选: {len(items)}")

    records, empty = [], 0
    for n, (ch, url) in enumerate(items, 1):
        if len(records) >= args.limit:
            break
        try:
            rec = parse_article(fetcher.get(url), url, ch)
            if rec:
                records.append(rec)
            else:
                empty += 1
        except Exception:  # noqa: BLE001
            empty += 1
        if n % 10 == 0:
            print(f"      已试 {n}，成功 {len(records)}，无正文 {empty}")

    path = out_path(SOURCE, "articles")
    write_jsonl(path, records)
    print(f"[2/2] 已落盘: {path}（无正文跳过 {empty} 条）")

    ok = print_report(
        "CSDN·求职/技术笔记",
        self_check(path, ["title", "content", "publish_date"], min_records=5),
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
