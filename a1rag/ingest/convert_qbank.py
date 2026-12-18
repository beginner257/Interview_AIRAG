"""题库 HTML -> 统一 Markdown（每题一篇）。

题目数据内嵌在页面 <script> 的 JS 数组里，由 extract_qbank.js 用 Node 抽取，
本模块只负责调用它并落盘。两份题库结构不同：

    技术面试题库.html   DATA = [{id, d, l, q, a[]}]              434 题
    大厂面试题库.html   QB   = [{d, l, qs:[{q, t, c[], a[]}]}]   641 题

领域名与难度名从页面变量读取（extract_qbank.js 已抽出），不在这里硬编码。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from config.settings import DATA_MD, SRC_QBANK

EXTRACTOR = Path(__file__).resolve().parent / "extract_qbank.js"

BANK_TECH = SRC_QBANK / "技术面试题库.html"
BANK_BIG = SRC_QBANK / "大厂面试题库.html"


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return '""'
    return json.dumps(str(value), ensure_ascii=False)


def _frontmatter(meta: dict[str, Any]) -> str:
    return "\n".join(["---"] + [f"{k}: {_yaml_scalar(v)}" for k, v in meta.items()] + ["---"])


def extract(html_path: Path) -> dict[str, Any]:
    """调用 Node 脚本抽取数据。"""
    proc = subprocess.run(
        ["node", str(EXTRACTOR), str(html_path)],
        capture_output=True, text=True, encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"抽取 {html_path.name} 失败：{proc.stderr.strip()}")
    return json.loads(proc.stdout)


def _render(meta: dict[str, Any], question: str, answers: list[str]) -> str:
    parts = [_frontmatter(meta), "", f"# {question}", "", "## 参考答案", ""]
    parts += [f"- {a}" for a in answers if str(a).strip()]
    return "\n".join(parts).rstrip() + "\n"


def convert_tech(out_dir: Path) -> dict[str, Any]:
    data = extract(BANK_TECH)
    domains = data.get("domains") or {}
    levels = data.get("levels") or {}
    written = 0
    for item in data.get("DATA", []):
        qid = str(item.get("id") or "").strip()
        question = (item.get("q") or "").strip()
        answers = item.get("a") or []
        if not qid or not question:
            continue
        d, l = item.get("d", ""), item.get("l", "")
        meta = {
            "doc_id": f"qb_tech_{qid}",
            "doc_type": "qbank",
            "source": "技术面试题库",
            "question_id": qid,
            "domain": d,
            "domain_name": domains.get(d, d),
            "level": l,
            "level_name": levels.get(l, l),
        }
        (out_dir / f"{meta['doc_id']}.md").write_text(
            _render(meta, question, answers), encoding="utf-8")
        written += 1
    return {"written": written}


def convert_big(out_dir: Path) -> dict[str, Any]:
    data = extract(BANK_BIG)
    domains = data.get("domains") or {}
    levels = data.get("levels") or {}
    written = 0
    per_domain: dict[str, int] = {}
    for block in data.get("QB", []):
        d, l = block.get("d", ""), block.get("l", "")
        for i, item in enumerate(block.get("qs", [])):
            question = (item.get("q") or "").strip()
            answers = item.get("a") or []
            if not question:
                continue
            meta = {
                "doc_id": f"qb_big_{d}_{l}_{i:03d}",
                "doc_type": "qbank",
                "source": "大厂面试题库",
                "domain": d,
                "domain_name": domains.get(d, d),
                "level": l,
                "level_name": levels.get(l, l),
                "topic": item.get("t", ""),
                "companies": ",".join(item.get("c") or []),
            }
            (out_dir / f"{meta['doc_id']}.md").write_text(
                _render(meta, question, answers), encoding="utf-8")
            written += 1
            per_domain[domains.get(d, d)] = per_domain.get(domains.get(d, d), 0) + 1
    return {"written": written, "per_domain": per_domain}


def convert(out_dir: Path | None = None) -> dict[str, Any]:
    out_dir = out_dir or (DATA_MD / "qbank")
    out_dir.mkdir(parents=True, exist_ok=True)
    tech = convert_tech(out_dir)
    big = convert_big(out_dir)
    return {"tech": tech, "big": big, "total": tech["written"] + big["written"]}


if __name__ == "__main__":
    s = convert()
    print(f"技术面试题库  {s['tech']['written']} 题")
    print(f"大厂面试题库  {s['big']['written']} 题")
    for name, n in sorted(s["big"]["per_domain"].items(), key=lambda x: -x[1]):
        print(f"    {name:16s} {n:4d}")
    print(f"\n合计写入 {s['total']} 题")
