"""读取简历文件（.docx / .md / .txt）为纯文本。

docx 本质是 zip，正文在 word/document.xml 里，用标准库就能抽，
不必为了读一份简历引入 python-docx。
"""
from __future__ import annotations

import os
import re
import zipfile
from pathlib import Path

TEXT_TAG = re.compile(r"<w:t(?: [^>]*)?>(.*?)</w:t>", re.S)
PARA_END = re.compile(r"</w:p>")
ANY_TAG = re.compile(r"<[^>]+>")
ESCAPES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'"}


def read_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")

    # 段落结束处补换行，否则整篇会连成一行
    xml = PARA_END.sub("\n", xml)
    # 注意 <w:t/> 是自闭合标签，正则必须排除它，
    # 否则会从它一路捕获到下一个 </w:t>，把中间的属性标签全吞进正文
    parts = TEXT_TAG.findall(xml)
    text = "".join(parts)
    for k, v in ESCAPES.items():
        text = text.replace(k, v)
    text = ANY_TAG.sub("", text)          # 兜底：清掉任何残留标签
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def read_resume(path: str | Path) -> str:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(p)
    suffix = p.suffix.lower()
    if suffix == ".docx":
        return read_docx(p)
    if suffix in (".md", ".txt"):
        return p.read_text(encoding="utf-8")
    raise ValueError(f"不支持的格式 {suffix}，请用 .docx / .md / .txt")


if __name__ == "__main__":
    import sys

    raw = sys.argv[1] if len(sys.argv) > 1 else os.getenv("AIRAG_RESUME_DIR", "")
    if not raw:
        print("用法：python -m a2agent.tools.resume_loader <简历目录>"
              "（或设置环境变量 AIRAG_RESUME_DIR）")
        raise SystemExit(1)
    base = Path(raw)
    for f in sorted(base.glob("*.docx"))[:2]:
        t = read_docx(f)
        print("=" * 70)
        print(f"{f.name}  {len(t)} 字")
        print(t[:400])
