"""技术笔记 / 规划文档 / 项目文档 -> 统一 Markdown。

这三类源本身已经是 Markdown，只需要补 frontmatter 元数据。
内容不改动，只在开头插入元数据块；正文里的标题层级保持原样，切分时按层级下刀。

注意：面试考点地图.md 本身是「考点目录」，只有条目名和范围描述、不含题目与答案，
入库后主要作用是提供考点索引，不要指望它能回答具体技术问题。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from config.settings import DATA_MD, SRC_CHARGEOPS_DOCS, SRC_NOTES, SRC_PLANNING

H1 = re.compile(r"^#\s+(.+)$", re.MULTILINE)

SOURCES = (
    ("note", SRC_NOTES, "技术笔记"),
    ("note", SRC_PLANNING, "求职规划"),
    ("note", SRC_CHARGEOPS_DOCS, "ChargeOps 项目文档"),
)


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return '""'
    return json.dumps(str(value), ensure_ascii=False)


def _frontmatter(meta: dict[str, Any]) -> str:
    return "\n".join(["---"] + [f"{k}: {_yaml_scalar(v)}" for k, v in meta.items()] + ["---"])


def _title_of(text: str, fallback: str) -> str:
    m = H1.search(text)
    return m.group(1).strip() if m else fallback


def convert(out_dir: Path | None = None) -> dict[str, Any]:
    out_dir = out_dir or (DATA_MD / "note")
    out_dir.mkdir(parents=True, exist_ok=True)

    stats: dict[str, Any] = {"written": 0, "per_group": {}, "skipped": []}

    for doc_type, src_dir, group in SOURCES:
        if not src_dir.exists():
            stats["skipped"].append(f"{group}：目录不存在 {src_dir}")
            continue

        n = 0
        for path in sorted(src_dir.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            if not text.strip():
                stats["skipped"].append(f"{path.name}：空文件")
                continue

            doc_id = f"note_{path.stem}"
            meta = {
                "doc_id": doc_id,
                "doc_type": doc_type,
                "source": group,
                "origin_file": str(path),
                "title": _title_of(text, path.stem),
            }
            body = text if text.startswith("---") else _frontmatter(meta) + "\n\n" + text
            (out_dir / f"{doc_id}.md").write_text(body, encoding="utf-8")
            n += 1

        stats["per_group"][group] = n
        stats["written"] += n

    return stats


if __name__ == "__main__":
    s = convert()
    for g, n in s["per_group"].items():
        print(f"{g:22s} {n:3d} 篇")
    for msg in s["skipped"]:
        print("跳过:", msg)
    print(f"\n合计写入 {s['written']} 篇")
