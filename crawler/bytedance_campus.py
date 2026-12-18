# -*- coding: utf-8 -*-
"""
站点 6 / 字节跳动 · 校园招聘（浏览器渲染）
数据：岗位名/城市/招聘类型/类别/批次/详情链接 + 详情页 JD 正文
枚举：jobs.bytedance.com/campus/position（636 页 × 10 条 ≈ 6360 岗位）
翻页：URL 参数无效（SPA 忽略 ?page=），必须点击分页器「下一页」
robots：jobs.bytedance.com 允许 /campus、/society、/experienced
依赖：pip install playwright，复用本机 Edge（channel="msedge"）
"""
import argparse
import sys
from datetime import datetime

from _common import clean, out_path, print_report, self_check, write_jsonl
from render_common import Renderer

SOURCE = "bytedance"
LIST_URL = "https://jobs.bytedance.com/campus/position"
CARD_SEL = "a[data-id]"
NEXT_SEL = "li.atsx-pagination-next:not(.atsx-pagination-disabled) a"

EXTRACT_JS = """
() => Array.from(document.querySelectorAll('a[data-id]')).map(a => {
  const q = (sel) => { const e = a.querySelector(sel); return e ? e.innerText.trim() : ''; };
  const subs = Array.from(a.querySelectorAll('[class*="subTitle"] span')).map(s => s.innerText.trim()).filter(Boolean);
  return {
    job_id: a.getAttribute('data-id') || '',
    href: a.href,
    title: q('.positionItem-title-text'),
    tags: subs
  };
})
"""

DETAIL_JS = """
() => {
  const t = document.body.innerText || '';
  const pick = (keys) => {
    for (const k of keys) {
      const i = t.indexOf(k);
      if (i >= 0) return t.slice(i, i + 2500).trim();
    }
    return '';
  };
  return { text: t, body: pick(['职位描述', '岗位职责', '职位要求']) };
}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=12, help="翻页数，每页 10 条")
    ap.add_argument("--detail-limit", type=int, default=12, help="抓取详情页正文的条数")
    args = ap.parse_args()

    records = []
    with Renderer() as r:
        page = r.page
        page.goto(LIST_URL, timeout=60000, wait_until="domcontentloaded")
        page.wait_for_selector(CARD_SEL, state="attached", timeout=40000)
        for _ in range(20):
            if page.evaluate("() => document.querySelectorAll('a[data-id]').length") > 0:
                break
            page.wait_for_timeout(1000)
        page.wait_for_timeout(2500)

        for pno in range(1, args.pages + 1):
            cards = page.evaluate(EXTRACT_JS)
            for c in cards:
                tags = c.get("tags") or []
                records.append({
                    "source": SOURCE,
                    "source_url": c["href"],
                    "job_id": c["job_id"],
                    "job_name": clean(c["title"]),
                    "city": tags[0] if len(tags) > 0 else "",
                    "recruit_type": tags[1] if len(tags) > 1 else "",
                    "category": tags[2] if len(tags) > 2 else "",
                    "batch": tags[3] if len(tags) > 3 else "",
                    "tags": "/".join(tags),
                    "job_desc": "",
                    "crawl_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
            print(f"  第 {pno} 页 +{len(cards)}，累计 {len(records)}")
            if pno >= args.pages:
                break
            first_id = cards[0]["job_id"] if cards else None
            # 移除右下角 AI 助手引导遮罩，否则会拦截点击
            page.evaluate("() => document.querySelectorAll('[class*=guide-cn-mask]').forEach(e => e.remove())")
            clicked = page.evaluate(
                """(sel) => { const el = document.querySelector(sel);
                     if (!el) return false; el.click(); return true; }""",
                NEXT_SEL,
            )
            if not clicked:
                print("  分页器已到末页")
                break
            changed = r.wait_first_id_change(CARD_SEL, first_id, timeout=8000)
            if not changed:
                print("  翻页后列表未刷新，停止")
                break

        if args.detail_limit:
            print(f"  抓取详情正文（上限 {args.detail_limit}）...")
            got = 0
            for rec in records[: args.detail_limit]:
                try:
                    page.goto(rec["source_url"], timeout=40000, wait_until="domcontentloaded")
                    page.wait_for_timeout(2500)
                    d = page.evaluate(DETAIL_JS)
                    body = clean(d.get("body") or "")
                    if len(body) > 80:
                        rec["job_desc"] = body
                        got += 1
                except Exception:  # noqa: BLE001
                    pass
            print(f"  详情正文覆盖 {got}/{args.detail_limit}")

    path = out_path(SOURCE, "jd")
    write_jsonl(path, records)
    print(f"已落盘: {path}")

    ok = print_report(
        "字节跳动·校园招聘",
        self_check(path, ["job_name", "city", "source_url"], min_records=10),
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
