# -*- coding: utf-8 -*-
"""
公共模块：带重试的抓取、限速、JSONL 落盘、自检。
仅依赖 Python 标准库，无需 pip 安装。
"""
import gzip
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

DATA_DIR = os.getenv("AIRAG_DATA_DIR", "").strip() or str(
    Path(__file__).resolve().parent.parent / "data" / "raw"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "identity",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}


class Fetcher:
    """限速 + 重试的抓取器。默认 1.5s 间隔，符合礼貌抓取。"""

    def __init__(self, referer=None, delay=1.5, timeout=30, retries=3):
        self.referer = referer
        self.delay = delay
        self.timeout = timeout
        self.retries = retries
        self.count = 0
        self._last = 0.0

    def get(self, url):
        wait = self.delay - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        headers = dict(HEADERS)
        if self.referer:
            headers["Referer"] = self.referer

        last_err = None
        for attempt in range(self.retries):
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    text = raw.decode("utf-8", "ignore")
                self.count += 1
                self._last = time.time()
                return text
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(2 * (attempt + 1) + random.random())
        raise RuntimeError(f"抓取失败 {url}: {last_err}")


def clean(text):
    """压缩空白，去掉零宽字符。"""
    if not text:
        return ""
    text = text.replace("\u200b", "").replace("\xa0", " ")
    return re.sub(r"[ \t\r\f\v]+", " ", text).strip()


def strip_html(html):
    """极简 HTML 转文本，保留段落换行。"""
    if not html:
        return ""
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>", "\n", html)
    html = re.sub(r"(?i)</(p|div|li|h[1-6]|tr)>", "\n", html)
    html = re.sub(r"<[^>]+>", "", html)
    html = html.replace("&nbsp;", " ").replace("&amp;", "&")
    html = html.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
    lines = [clean(x) for x in html.split("\n")]
    return "\n".join(x for x in lines if x)


def today_tag():
    return datetime.now().strftime("%Y%m%d")


def out_path(site, kind, ext="jsonl"):
    os.makedirs(DATA_DIR, exist_ok=True)
    return os.path.join(DATA_DIR, f"{site}_{kind}_{today_tag()}.{ext}")


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def self_check(path, required_fields, min_records=1, sample_n=1):
    """落盘后自检：能读回、条数达标、必备字段非空率。"""
    report = {"file": path, "exists": os.path.exists(path)}
    if not report["exists"]:
        report["pass"] = False
        report["error"] = "文件不存在"
        return report

    records = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))

    report["records"] = len(records)
    report["bytes"] = os.path.getsize(path)
    report["fields"] = {}
    for field in required_fields:
        filled = sum(1 for r in records if str(r.get(field, "")).strip())
        rate = round(filled / len(records) * 100, 1) if records else 0.0
        report["fields"][field] = f"{filled}/{len(records)} ({rate}%)"
    report["sample"] = records[:sample_n]
    report["pass"] = (
        len(records) >= min_records
        and all(
            sum(1 for r in records if str(r.get(f, "")).strip()) / max(len(records), 1) >= 0.6
            for f in required_fields
        )
    )
    return report


def print_report(name, report):
    print("\n" + "=" * 66)
    print(f"[自检] {name}")
    print("=" * 66)
    print(f"  文件      : {report['file']}")
    print(f"  存在      : {report['exists']}   大小: {report.get('bytes', 0):,} B")
    print(f"  记录数    : {report.get('records', 0)}")
    for field, stat in report.get("fields", {}).items():
        print(f"  字段 {field:<12}: {stat}")
    verdict = "PASS" if report.get("pass") else "FAIL"
    print(f"  结论      : {verdict}")
    if report.get("sample"):
        s = report["sample"][0]
        preview = {k: (str(v)[:60] + "...") if len(str(v)) > 60 else v for k, v in s.items()}
        print(f"  样例      : {json.dumps(preview, ensure_ascii=False)}")
    if report.get("error"):
        print(f"  错误      : {report['error']}")
    print("=" * 66 + "\n")
    return report.get("pass", False)
