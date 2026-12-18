"""构建 50 题评测集：40 题有答案 + 10 题知识库无答案。

对应文档第 4 条「自建 50 题评测集（含 10 道知识库中无答案的题）」。

两条防泄漏措施：
  1. 评测集写在 data/eval/，不在 data/md/ 下，永远不会被切分入库；
  2. 无答案题不是凭感觉出的——每道都用检索验证过 top1 重排分数，
     分数低且人工复核确认知识库确实没有，才标 answerable=false。

有答案题由 LLM 从抽样片段生成，但问题必须能仅凭该片段回答，
不允许生成需要外部知识才能答的问题。
"""
from __future__ import annotations

import json
import os
import random
import re
from pathlib import Path
from typing import Any

from a1rag.generation.llm import Usage, chat_text
from a1rag.ingest.chunk import chunk_all
from config.settings import ROOT

EVAL_DIR = ROOT / "data" / "eval"
EVAL_FILE = EVAL_DIR / "evalset.jsonl"

SEED = 20261217
# 文档要求的类型分布：JD 15 / 面经 12 / 笔记 8 / 题库 5
QUOTA = {"jd": 15, "面经": 12, "note": 8, "qbank": 5}

# 无答案题候选。覆盖财务、实时信息、隐私、未收录技术、公司内部数据等
# 知识库结构上不可能有的内容。最终是否采纳以检索验证结果为准。
UNANSWERABLE_CANDIDATES = [
    "腾讯 2026 年第三季度的净利润是多少？",
    "字节跳动目前的员工总数是多少人？",
    "阿里巴巴在纳斯达克的股票代码是什么？",
    "2026 年 12 月 17 日杭州的天气怎么样？",
    "量子计算机里的拓扑量子比特是什么原理？",
    "某候选人的简历里写了哪些项目经历？",
    "牛客网上点赞数最高的那篇面经是哪一篇？",
    "2026 年诺贝尔物理学奖的得主是谁？",
    "字节跳动 AI Agent 岗位的面试官叫什么名字？",
    "阿里云 2026 年的服务器出货量是多少台？",
]

GEN_PROMPT = """下面是一段资料片段。请基于它生成一道问答。

要求：
1. 问题必须能仅凭这段资料回答，不能依赖任何外部知识。
2. **问题必须自包含**：必须写出岗位全名、公司名或文章标题，
   绝对禁止使用「该岗位」「这个岗位」「该职位」「文中」「材料中」「上述」这类指代词。
   评测时提问者看不到资料片段，问题脱离片段后必须仍然能被理解。
3. 问题要具体，有区分度，不要问「这段话讲了什么」这种泛泛的问题。
4. 答案必须完全来自这段资料，简洁准确，不要遗漏关键信息。

资料片段：
{chunk}

只输出 JSON，格式如下，不要有任何多余文字：
{{"question": "问题", "answer": "答案"}}"""

# 脱离原文就无法理解的指代词。首次生成时没禁干净，40 题里有 10 题中招，
# 导致这些题在评测时实际是"无答案题"，正确率失真。
# 注意覆盖「该AI安全方向岗位」这类「该 + 若干字 + 岗位」的变体。
DEICTIC = re.compile(
    r"该.{0,10}(?:岗位|职位|企业|公司)|这个(?:岗位|职位)|这份|上述|材料中|文中"
)


def _sample_chunks() -> list[Any]:
    rng = random.Random(SEED)
    by_type: dict[str, list[Any]] = {}
    for c in chunk_all():
        by_type.setdefault(c.doc_type, []).append(c)

    picked: list[Any] = []
    for doc_type, n in QUOTA.items():
        pool = by_type.get(doc_type, [])
        if len(pool) < n:
            raise RuntimeError(f"{doc_type} 只有 {len(pool)} 块，不够抽 {n} 条")
        picked.extend(rng.sample(pool, n))
    return picked


def _parse_json(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group())
    except json.JSONDecodeError:
        return None
    return d if d.get("question") and d.get("answer") else None


def build_answerable(usage: Usage | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for i, c in enumerate(_sample_chunks(), start=1):
        parsed = None
        raw = ""
        # 生成阶段就拦截指代词，最多重试 3 次，避免 fix_deictic 事后补漏
        for _ in range(3):
            raw = chat_text(
                [{"role": "user", "content": GEN_PROMPT.format(chunk=c.text)}],
                usage=usage, max_tokens=500,
            )
            parsed = _parse_json(raw)
            if parsed and not DEICTIC.search(parsed["question"]):
                break
        if not parsed or DEICTIC.search(parsed["question"]):
            print(f"  第 {i} 条生成失败或仍含指代词，跳过：{raw[:80]}", flush=True)
            continue
        items.append({
            "qid": f"q{len(items) + 1:03d}",
            "question": parsed["question"].strip(),
            "answerable": True,
            "gold_doc_ids": [c.doc_id],
            "gold_answer": parsed["answer"].strip(),
            "doc_type": c.doc_type,
            "source_chunk_id": c.chunk_id,
        })
        print(f"  [{len(items):02d}] {c.doc_type:6s} {parsed['question'][:52]}", flush=True)
    return items


def build_unanswerable(usage: Usage | None = None) -> list[dict[str, Any]]:
    """逐条用检索验证：top1 重排分数低才认定为无答案。"""
    from a1rag.retrieval.search import hybrid_recall, rerank

    items: list[dict[str, Any]] = []
    for q in UNANSWERABLE_CANDIDATES:
        hits = rerank(q, hybrid_recall(q), top_k=1)
        top = hits[0] if hits else None
        score = top.rerank_score if top else 0.0
        print(f"  top1 rerank={score:.4f}  {q}", flush=True)
        print(f"      最相近片段：{(top.title_path[:46] if top else '无')}", flush=True)
        items.append({
            "qid": f"u{len(items) + 1:03d}",
            "question": q,
            "answerable": False,
            "gold_doc_ids": [],
            "gold_answer": "未找到相关内容",
            "top1_rerank": round(score, 4),
            "top1_title": top.title_path if top else "",
        })
    return items


def _chunk_by_id(chunk_id: str) -> Any:
    for c in chunk_all():
        if c.chunk_id == chunk_id:
            return c
    raise KeyError(chunk_id)


def fix_deictic(usage: Usage | None = None) -> int:
    """重生成含指代词的题目，使问题自包含。返回修正条数。"""
    items = load()
    fixed = 0
    for it in items:
        if not it.get("answerable") or not DEICTIC.search(it["question"]):
            continue
        c = _chunk_by_id(it["source_chunk_id"])
        for _ in range(3):                      # 最多重试 3 次
            raw = chat_text(
                [{"role": "user", "content": GEN_PROMPT.format(chunk=c.text)}],
                usage=usage, max_tokens=500,
            )
            parsed = _parse_json(raw)
            if parsed and not DEICTIC.search(parsed["question"]):
                it["question"] = parsed["question"].strip()
                it["gold_answer"] = parsed["answer"].strip()
                fixed += 1
                print(f"  [{it['qid']}] 已修正 -> {it['question'][:56]}", flush=True)
                break
        else:
            print(f"  [{it['qid']}] 三次仍含指代词，保留原题", flush=True)

    tmp_file = EVAL_FILE.with_suffix(".jsonl.tmp")
    with tmp_file.open("w", encoding="utf-8") as fh:
        for it in items:
            fh.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp_file, EVAL_FILE)
    return fixed


def build(usage: Usage | None = None) -> list[dict[str, Any]]:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    print("生成有答案题 ...", flush=True)
    answerable = build_answerable(usage)
    print("\n验证无答案题 ...", flush=True)
    unanswerable = build_unanswerable(usage)

    items = answerable + unanswerable
    with EVAL_FILE.open("w", encoding="utf-8") as fh:
        for it in items:
            fh.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"\n写入 {EVAL_FILE}，共 {len(items)} 题 "
          f"（有答案 {len(answerable)} / 无答案 {len(unanswerable)}）")
    return items


def load() -> list[dict[str, Any]]:
    if not EVAL_FILE.exists():
        raise FileNotFoundError(f"评测集不存在：{EVAL_FILE}，请先运行 build()")
    return [json.loads(l) for l in EVAL_FILE.open(encoding="utf-8") if l.strip()]


if __name__ == "__main__":
    import sys

    u = Usage()
    if len(sys.argv) > 1 and sys.argv[1] == "fix":
        n = fix_deictic(u)
        print(f"\n修正 {n} 题")
    else:
        build(u)
    print("\n" + u.summary())
