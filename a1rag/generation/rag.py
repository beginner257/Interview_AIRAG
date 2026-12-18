"""RAG 生成：强制引用溯源 + 拒答约束。

对应文档第 5 步：提示词强制约束「只依据给定片段回答，逐条标注引用编号，
依据不足时回答不知道」。

三种检索模式供评测对比（文档第 6 步的三组实验）：
    vector        纯向量召回
    hybrid        向量 + BM25 混合召回（RRF 融合）
    hybrid_rerank 混合召回 + bge-reranker 重排
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from a1rag.generation.llm import Usage, chat_text
from a1rag.retrieval.search import Hit, hybrid_recall, rerank, vector_search

MODES = ("vector", "hybrid", "hybrid_rerank")

SYSTEM = """你是一个严格基于给定资料回答问题的助手。

必须遵守以下规则：
1. 只能依据下方「参考资料」中的内容回答，不得使用资料之外的任何知识，不得推测或补充。
2. 回答中的每一条结论，都必须在句末用方括号标注引用编号，例如 [1]、[2][3]。
3. 如果参考资料不足以回答问题，或者资料与问题无关，必须直接回答「未找到相关内容」，
   不要给出任何猜测性的答案。
4. 不要在回答里复述「根据参考资料」这类套话，直接给结论并标引用。"""

USER_TEMPLATE = """参考资料：
{context}

问题：{question}

请依据上述资料回答，并在每条结论后标注引用编号。
如果资料不足以回答，请只回复「未找到相关内容」。"""

CITE = re.compile(r"\[(\d+)\]")
REFUSAL_MARKERS = ("未找到相关内容", "未找到", "资料不足", "无法回答", "没有找到")


@dataclass
class RAGAnswer:
    question: str
    mode: str
    answer: str
    hits: list[Hit] = field(default_factory=list)
    citations: list[int] = field(default_factory=list)
    refused: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "mode": self.mode,
            "answer": self.answer,
            "refused": self.refused,
            "citations": self.citations,
            "contexts": [
                {"idx": i, "chunk_id": h.chunk_id, "doc_type": h.doc_type,
                 "title_path": h.title_path, "text": h.text,
                 "source_url": h.meta.get("source_url", "")}
                for i, h in enumerate(self.hits, start=1)
            ],
        }


def build_context(hits: list[Hit]) -> str:
    blocks = []
    for i, h in enumerate(hits, start=1):
        blocks.append(f"[{i}] 来源：{h.title_path or h.doc_id}（{h.doc_type}）\n{h.text}")
    return "\n\n".join(blocks)


def retrieve(question: str, mode: str = "hybrid_rerank",
             top_k: int = 5) -> list[Hit]:
    """按模式取 top_k 片段。"""
    if mode == "vector":
        return vector_search(question, top_k=top_k)
    if mode == "hybrid":
        return hybrid_recall(question)[:top_k]
    if mode == "hybrid_rerank":
        return rerank(question, hybrid_recall(question), top_k=top_k)
    raise ValueError(f"未知模式 {mode}，可选 {MODES}")


def answer(question: str, mode: str = "hybrid_rerank", top_k: int = 5,
           usage: Usage | None = None) -> RAGAnswer:
    hits = retrieve(question, mode=mode, top_k=top_k)
    if not hits:
        return RAGAnswer(question=question, mode=mode,
                         answer="未找到相关内容", hits=[], refused=True)

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": USER_TEMPLATE.format(
            context=build_context(hits), question=question)},
    ]
    text = chat_text(messages, usage=usage, max_tokens=1200)

    cited = sorted({int(n) for n in CITE.findall(text) if 1 <= int(n) <= len(hits)})
    refused = any(m in text for m in REFUSAL_MARKERS) and not cited
    return RAGAnswer(question=question, mode=mode, answer=text,
                     hits=hits, citations=cited, refused=refused)


if __name__ == "__main__":
    u = Usage()
    for q in ["RAG 切分策略有哪些？",
              "字节跳动 AI Agent 开发工程师一面问了什么？",
              "腾讯 2026 年第三季度的净利润是多少？",
              "ChargeOps 的数仓分几层？"]:
        r = answer(q, usage=u)
        print("=" * 78)
        print(f"问：{q}")
        print(f"答：{r.answer[:420]}")
        print(f"引用编号：{r.citations}  拒答：{r.refused}")
        print("片段来源：" + " | ".join(
            f"[{i}]{h.title_path[:26]}" for i, h in enumerate(r.hits, 1)))
    print("\n" + u.summary())
