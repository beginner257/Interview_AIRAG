"""检索链路：混合召回 → 配额过滤 → 重排序。

对应文档第 4 步：查询改写（可选）→ 混合召回 top20 → 重排序取 top5 → 拼装提示词。
本模块只负责到「拿到 top5 片段」为止，拼提示词和调大模型在 generation/ 里，
这样检索质量可以脱离 API Key 单独评测。

为什么不直接用向量检索：
  - 向量负责语义相近但用词不同（「职责」vs「要做什么」）
  - BM25 负责专有名词精确命中（公司名、岗位名、技术名词），这类词向量容易漏
  两路结果用 RRF 融合，不需要调融合权重。
"""
from __future__ import annotations

import pickle
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from config.settings import (
    BM25_PATH, CHROMA_DIR, RECALL_QUOTA, RECALL_TOP_K, RERANK_TOP_K,
)

COLLECTION = "airag"
RRF_K = 60                 # RRF 平滑常数，业界常用 60
CANDIDATE_PER_CHANNEL = 50  # 每路召回的候选数，之后再按配额筛


@dataclass
class Hit:
    chunk_id: str
    text: str
    doc_type: str
    title_path: str
    meta: dict[str, Any]
    vector_rank: int | None = None
    bm25_rank: int | None = None
    rrf_score: float = 0.0
    rerank_score: float | None = None

    @property
    def doc_id(self) -> str:
        """所属文档 id。评测算 Recall 时要按文档比对，不能按 chunk 比。"""
        return self.meta.get("doc_id", self.chunk_id.split("#")[0])

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_type": self.doc_type,
            "title_path": self.title_path,
            "text": self.text,
            "vector_rank": self.vector_rank,
            "bm25_rank": self.bm25_rank,
            "rrf_score": round(self.rrf_score, 5),
            "rerank_score": None if self.rerank_score is None else round(self.rerank_score, 5),
            "meta": self.meta,
        }


@lru_cache(maxsize=1)
def _collection():
    import chromadb

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return client.get_or_create_collection(
        name=COLLECTION, metadata={"hnsw:space": "cosine"})


@lru_cache(maxsize=1)
def _bm25():
    from rank_bm25 import BM25Okapi

    with Path(BM25_PATH).open("rb") as fh:
        payload = pickle.load(fh)
    return BM25Okapi(payload["corpus"]), payload["ids"]


@lru_cache(maxsize=1)
def _chunk_store() -> dict[str, dict[str, Any]]:
    """chunk_id -> 完整记录。BM25 只存了 id 和分词，正文要从向量库取。"""
    col = _collection()
    total = col.count()
    store: dict[str, dict[str, Any]] = {}
    step = 2000
    for start in range(0, total, step):
        res = col.get(limit=step, offset=start, include=["documents", "metadatas"])
        for cid, doc, meta in zip(res["ids"], res["documents"], res["metadatas"]):
            store[cid] = {"text": doc, "meta": meta}
    return store


def _make_hit(chunk_id: str) -> Hit | None:
    rec = _chunk_store().get(chunk_id)
    if not rec:
        return None
    meta = rec["meta"]
    return Hit(
        chunk_id=chunk_id,
        text=rec["text"],
        doc_type=meta.get("doc_type", ""),
        title_path=meta.get("title_path", ""),
        meta=meta,
    )


def vector_search(query: str, top_k: int = CANDIDATE_PER_CHANNEL) -> list[Hit]:
    from a1rag.retrieval.models import get_embedder

    vec = get_embedder().encode([query], normalize_embeddings=True)
    res = _collection().query(
        query_embeddings=vec.tolist(),
        n_results=top_k,
        include=["documents", "metadatas"],
    )
    hits: list[Hit] = []
    for rank, cid in enumerate(res["ids"][0], start=1):
        h = _make_hit(cid)
        if h:
            h.vector_rank = rank
            hits.append(h)
    return hits


def bm25_search(query: str, top_k: int = CANDIDATE_PER_CHANNEL) -> list[Hit]:
    from a1rag.retrieval.index import tokenize

    bm25, ids = _bm25()
    scores = bm25.get_scores(tokenize(query))
    order = sorted(range(len(scores)), key=lambda i: -scores[i])[:top_k]

    hits: list[Hit] = []
    for rank, i in enumerate(order, start=1):
        if scores[i] <= 0:
            break
        h = _make_hit(ids[i])
        if h:
            h.bm25_rank = rank
            hits.append(h)
    return hits


def hybrid_recall(query: str, top_k: int = RECALL_TOP_K,
                  quota: dict[str, int] | None = None,
                  allow_types: set[str] | None = None) -> list[Hit]:
    """向量 + BM25 用 RRF 融合，再按 doc_type 配额筛选。"""
    quota = RECALL_QUOTA if quota is None else quota
    merged: dict[str, Hit] = {}

    for h in vector_search(query):
        merged[h.chunk_id] = h
    for h in bm25_search(query):
        if h.chunk_id in merged:
            merged[h.chunk_id].bm25_rank = h.bm25_rank
        else:
            merged[h.chunk_id] = h

    for h in merged.values():
        s = 0.0
        if h.vector_rank:
            s += 1.0 / (RRF_K + h.vector_rank)
        if h.bm25_rank:
            s += 1.0 / (RRF_K + h.bm25_rank)
        h.rrf_score = s

    ranked = sorted(merged.values(), key=lambda x: -x.rrf_score)

    allowed = set(quota) if allow_types is None else set(quota) | set(allow_types)
    counts: dict[str, int] = {}
    picked: list[Hit] = []
    for h in ranked:
        if len(picked) >= top_k:
            break
        if h.doc_type not in allowed:
            continue
        cap = quota.get(h.doc_type, top_k)     # allow_types 里的类型不设上限
        if counts.get(h.doc_type, 0) >= cap:
            continue
        counts[h.doc_type] = counts.get(h.doc_type, 0) + 1
        picked.append(h)
    return picked


def rerank(query: str, hits: list[Hit], top_k: int = RERANK_TOP_K) -> list[Hit]:
    from a1rag.retrieval.models import get_reranker

    if not hits:
        return []
    scores = get_reranker().predict([(query, h.text) for h in hits])
    for h, s in zip(hits, scores):
        h.rerank_score = float(s)

    # 显存只有 6GB 且与桌面程序共享，连续查询之间必须归还缓存，
    # 否则跑几十次后显存碎片化，进程会静默卡死而不是报错。
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass

    return sorted(hits, key=lambda x: -(x.rerank_score or 0.0))[:top_k]


def search(query: str, recall_k: int = RECALL_TOP_K, rerank_k: int = RERANK_TOP_K,
           use_rerank: bool = True, allow_types: set[str] | None = None) -> list[Hit]:
    """完整检索链路：混合召回 → 配额 → 重排。"""
    hits = hybrid_recall(query, top_k=recall_k, allow_types=allow_types)
    if use_rerank:
        return rerank(query, hits, top_k=rerank_k)
    return hits[:rerank_k]


if __name__ == "__main__":
    import sys

    queries = sys.argv[1:] or [
        "字节跳动 AI Agent 开发工程师一面问了什么？",
        "RAG 切分策略有哪些？",
        "RAG 召回率怎么评估",
        "腾讯有哪些 Agent 相关岗位",
        "HashMap 扩容机制",
        "ChargeOps 数仓分层与指标口径",
    ]

    for q in queries:
        print("=" * 78)
        print(f"查询：{q}")
        recalled = hybrid_recall(q)
        print(f"召回 {len(recalled)} 条，配额分布：", end="")
        dist: dict[str, int] = {}
        for h in recalled:
            dist[h.doc_type] = dist.get(h.doc_type, 0) + 1
        print(dist)

        for i, h in enumerate(rerank(q, recalled), start=1):
            print(f"\n  [{i}] rerank={h.rerank_score:.4f} rrf={h.rrf_score:.5f} "
                  f"vec={h.vector_rank} bm25={h.bm25_rank}  {h.doc_type}")
            print(f"      {h.title_path[:70]}")
            print(f"      {h.text[:110].replace(chr(10), ' ')}")
