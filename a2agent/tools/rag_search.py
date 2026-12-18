"""rag_search：把 A1 的检索能力封装成 A2 的工具。

对应文档 A2 第 4 步「接入 A1：面经与知识点查询走 rag_search 工具，
体现两个模块的组合价值」。

只做检索不做生成：面试题生成需要的是原始片段（面经里真实问过什么），
而不是模型转述后的答案——转述会丢细节，也没法追溯来源。
"""
from __future__ import annotations

from typing import Any

from a1rag.retrieval.search import Hit, search


def rag_search(query: str, top_k: int = 5,
               allow_types: set[str] | None = None) -> list[dict[str, Any]]:
    """检索知识库，返回片段列表。

    allow_types 用于临时放开默认不召回的类型，比如问笔试题时放开「笔试」。
    """
    hits: list[Hit] = search(query, rerank_k=top_k, allow_types=allow_types)
    return [
        {
            "idx": i,
            "chunk_id": h.chunk_id,
            "doc_type": h.doc_type,
            "title_path": h.title_path,
            "text": h.text,
            "source_url": h.meta.get("source_url", ""),
            "rerank_score": None if h.rerank_score is None else round(h.rerank_score, 4),
        }
        for i, h in enumerate(hits, start=1)
    ]


if __name__ == "__main__":
    for q in ["字节 AI Agent 一面问了什么", "RAG 幻觉怎么治理"]:
        print("=" * 70)
        print("查询：", q)
        for r in rag_search(q, top_k=3):
            print(f"  [{r['idx']}] {r['rerank_score']:.4f} {r['doc_type']:6s} "
                  f"{r['title_path'][:44]}")
            print(f"      {r['text'][:100]}")
