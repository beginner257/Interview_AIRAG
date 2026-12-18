"""Markdown 切分。

对应文档第 2 步：按标题层级切块，每块 400–800 字，相邻块重叠 10%–15%，表格单独成块不拆散。

切分策略（与 06-RAG文档切分策略.md 的结论一致）：
  1. 先按 Markdown 标题层级切，标题本身就是天然的语义边界；
  2. 一节超过上限再按段落切，段落再超就按句号切；
  3. 表格整块保留，拆散后行列关系丢失，模型会读错；
  4. 每块把标题路径拼回文本最前面，检索时能显著提升召回。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from config.settings import CHUNK_MAX, CHUNK_MIN, CHUNK_OVERLAP, DATA_MD

FM = re.compile(r"^---\n(.*?)\n---\n?", re.S)
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
TABLE_LINE = re.compile(r"^\s*\|")
# 中文句末标点直接切；英文句号要求后面跟空白，避免把 3.5 这类小数切开
SENTENCE = re.compile(r"(?<=[。！？；!?;])|(?<=\.)\s+")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    doc_type: str
    title_path: str
    text: str                      # 标题路径 + 正文，用于向量化
    meta: dict[str, Any] = field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        """写入向量库时的扁平记录。"""
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "doc_type": self.doc_type,
            "title_path": self.title_path,
            "text": self.text,
            **{k: v for k, v in self.meta.items() if k not in ("doc_id", "doc_type")},
        }


def parse_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    """解析本项目自己写的 frontmatter（值是 JSON 字符串），返回 (元数据, 正文)。"""
    m = FM.match(raw)
    if not m:
        return {}, raw
    meta: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if not key:
            continue
        try:
            meta[key] = json.loads(value) if value else ""
        except json.JSONDecodeError:
            meta[key] = value
    return meta, raw[m.end():]


def split_sections(body: str) -> list[tuple[list[str], str]]:
    """按标题层级切成 (标题路径, 正文) 列表。"""
    stack: list[tuple[int, str]] = []
    sections: list[tuple[list[str], str]] = []
    buf: list[str] = []

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            sections.append(([t for _, t in stack], text))
        buf.clear()

    for line in body.splitlines():
        m = HEADING.match(line)
        if not m:
            buf.append(line)
            continue
        flush()
        level, title = len(m.group(1)), m.group(2)
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
    flush()
    return sections


def _split_paragraphs(text: str) -> list[str]:
    """按空行切段落；表格连续行合并为一块，不拆散。"""
    out: list[str] = []
    buf: list[str] = []
    in_table = False

    def push() -> None:
        if buf:
            out.append("\n".join(buf))
            buf.clear()

    for line in text.splitlines():
        is_table = bool(TABLE_LINE.match(line))
        if is_table:
            if not in_table:
                push()
                in_table = True
            buf.append(line)
            continue
        if in_table:
            push()
            in_table = False
        if not line.strip():
            push()
        else:
            buf.append(line)
    push()
    return [p for p in out if p.strip()]


def _is_table(unit: str) -> bool:
    lines = [l for l in unit.splitlines() if l.strip()]
    return bool(lines) and all(TABLE_LINE.match(l) for l in lines)


def _split_long_paragraph(text: str, max_len: int) -> list[str]:
    """单段超长时按句末标点切；没有标点就按固定长度硬切。

    表格不在这里切——表格拆散后行列关系丢失，模型会读错。
    """
    if len(text) <= max_len or _is_table(text):
        return [text]

    parts = [p for p in SENTENCE.split(text) if p and p.strip()]
    if len(parts) <= 1:
        return [text[i:i + max_len] for i in range(0, len(text), max_len)]

    out: list[str] = []
    cur, cur_len = "", 0
    for p in parts:
        if len(p) > max_len:
            if cur:
                out.append(cur)
                cur, cur_len = "", 0
            out.extend(p[i:i + max_len] for i in range(0, len(p), max_len))
            continue
        if cur and cur_len + len(p) > max_len:
            out.append(cur)
            cur, cur_len = "", 0
        cur += p
        cur_len += len(p)
    if cur:
        out.append(cur)
    return out


def split_text(text: str, max_len: int = CHUNK_MAX,
               overlap: float = CHUNK_OVERLAP) -> list[str]:
    """把一节正文切成若干块，块间保留 overlap 比例的重叠。"""
    if len(text) <= max_len:
        return [text]

    units: list[str] = []
    for para in _split_paragraphs(text):
        units.extend(_split_long_paragraph(para, max_len))

    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    target_overlap = int(max_len * overlap)
    SEP = 2                      # 段落之间的 "\n\n" 也要计入长度，否则拼完会超上限

    for u in units:
        if cur and cur_len + len(u) + SEP > max_len:
            chunks.append("\n\n".join(cur))
            # 回取尾部若干段作为下一块的开头，制造重叠
            keep: list[str] = []
            acc = 0
            for q in reversed(cur):
                if acc + len(q) + SEP > target_overlap:
                    break
                keep.insert(0, q)
                acc += len(q) + SEP
            # 重叠段加上新单元若仍超上限，就放弃重叠，否则会越切越长
            if acc + len(u) + SEP > max_len:
                keep, acc = [], 0
            cur, cur_len = keep, acc
        cur.append(u)
        cur_len += len(u) + SEP

    if cur:
        chunks.append("\n\n".join(cur))
    return chunks


def merge_sections(sections: list[tuple[list[str], str]],
                   max_len: int = CHUNK_MAX) -> list[tuple[str, str]]:
    """把相邻小节合并到接近上限，避免产生大量碎片块。

    JD 的结构天然是「标题 + 元数据列表 + 岗位职责 + 任职要求」，按标题切会得到
    三个都远小于 400 字的块。职责和要求本来就是一个岗位的两面，合并后语义更完整，
    检索时也能一次拿到全貌。

    返回 (标题路径, 正文)；标题路径取各节标题栈的公共前缀 + 各自叶子标题。
    """
    merged: list[tuple[str, str]] = []
    stacks: list[list[str]] = []
    texts: list[str] = []
    cur_len = 0

    def flush() -> None:
        if not texts:
            return
        common: list[str] = []
        for level in zip(*stacks):
            if len(set(level)) != 1:
                break
            common.append(level[0])
        leaves = [s[len(common)] for s in stacks if len(s) > len(common)]
        path = " > ".join(common + ([" / ".join(leaves)] if leaves else []))
        merged.append((path, "\n\n".join(texts)))
        stacks.clear()
        texts.clear()

    for titles, text in sections:
        tlen = len(text) + 2
        if texts and cur_len + tlen > max_len:
            flush()
            cur_len = 0
        stacks.append(titles)
        texts.append(text)
        cur_len += tlen
    flush()
    return merged


def chunk_document(path: Path) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(raw)
    doc_id = meta.get("doc_id") or path.stem
    doc_type = meta.get("doc_type", "unknown")

    chunks: list[Chunk] = []
    idx = 0
    for title_path, text in merge_sections(split_sections(body)):
        # 标题路径拼回文本最前面：检索时能显著提升召回。
        # 它占的长度要从预算里扣掉，否则加上前缀就超上限。
        head = f"{title_path}\n" if title_path else ""
        budget = max(CHUNK_MAX - len(head), 200)
        for piece in split_text(text, max_len=budget):
            chunks.append(Chunk(
                chunk_id=f"{doc_id}#{idx:03d}",
                doc_id=doc_id,
                doc_type=doc_type,
                title_path=title_path,
                text=(head + piece).strip(),
                meta=meta,
            ))
            idx += 1
    return chunks


def chunk_all(md_root: Path | None = None) -> list[Chunk]:
    md_root = md_root or DATA_MD
    chunks: list[Chunk] = []
    for path in sorted(md_root.rglob("*.md")):
        chunks.extend(chunk_document(path))
    return chunks


if __name__ == "__main__":
    import collections

    all_chunks = chunk_all()
    print(f"总块数 {len(all_chunks)}")

    by_type = collections.Counter(c.doc_type for c in all_chunks)
    for k, v in by_type.most_common():
        print(f"  {k:10s} {v:6d} 块")

    lens = [len(c.text) for c in all_chunks]
    lens.sort()
    n = len(lens)
    print(f"\n块长度（字）：min {lens[0]}  P25 {lens[n // 4]}  中位 {lens[n // 2]}  "
          f"P75 {lens[n * 3 // 4]}  max {lens[-1]}")
    in_range = sum(1 for x in lens if CHUNK_MIN <= x <= CHUNK_MAX)
    under = sum(1 for x in lens if x < CHUNK_MIN)
    over = sum(1 for x in lens if x > CHUNK_MAX)
    print(f"  {CHUNK_MIN}–{CHUNK_MAX} 字区间内 {in_range} 块 ({in_range / n * 100:.1f}%)")
    print(f"  小于 {CHUNK_MIN} 字 {under} 块  大于 {CHUNK_MAX} 字 {over} 块")
