"""向量索引（Chroma）+ 关键词索引（BM25）构建。

对应文档第 3 步：bge-m3 生成嵌入存入 Chroma 并持久化；同时用 rank_bm25 建关键词索引。

两个索引的分工：
  - 向量负责语义相近但用词不同（「职责」vs「要做什么」）
  - BM25 负责专有名词精确命中（公司名、岗位名、技术名词），这类词向量容易漏
"""
from __future__ import annotations

import os
import pickle
import time
from pathlib import Path
from typing import Any

from config.settings import BM25_PATH, CHROMA_DIR, DATA_MD

COLLECTION = "airag"
BATCH = 512

# 停用词：中文里高频但无区分度的词，BM25 里会稀释权重
STOPWORDS = {
    "的", "了", "和", "是", "在", "有", "与", "及", "或", "等", "对", "为", "以",
    "中", "上", "下", "到", "从", "被", "把", "并", "而", "但", "如果", "因为",
    "我们", "你们", "他们", "这个", "那个", "什么", "怎么", "如何", "可以", "需要",
    "进行", "通过", "使用", "相关", "以及", "能够", "具有", "具备", "优先", "以上",
}


def tokenize(text: str) -> list[str]:
    """jieba 分词 + 停用词过滤。中文 BM25 必须先分词，否则按字切效果很差。"""
    import jieba

    return [
        t.strip() for t in jieba.lcut(text)
        if len(t.strip()) > 1 and t.strip() not in STOPWORDS
    ]


def encode_batch(embedder: Any, texts: list[str], batch_size: int = 32) -> Any:
    """编码一批文本，显存不足时自动把批大小减半重试。

    实测教训：bge-m3 按批内最长序列补齐，而最长的块（面试考点地图的表格块，
    1462 token）落在第 24 批。固定 batch_size=64 时这一批的激活值直接把 6GB
    显存吃满，进程卡死且不报错——前 23 批一切正常，所以很容易误判成别的问题。
    """
    import numpy as np
    import torch

    parts: list[Any] = []
    i = 0
    bs = batch_size
    while i < len(texts):
        chunk = texts[i:i + bs]
        try:
            vec = embedder.encode(
                chunk, batch_size=bs,
                normalize_embeddings=True, show_progress_bar=False,
            )
            parts.append(vec)
            i += len(chunk)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            if bs <= 4:
                raise
            bs = max(4, bs // 2)
            print(f"    显存不足，批大小降到 {bs}", flush=True)
        finally:
            torch.cuda.empty_cache()
    return np.vstack(parts)


def build_chroma(chunks: list[Any], embedder: Any) -> int:
    """把切块写入 Chroma 并持久化。返回写入条数。"""
    import chromadb

    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_or_create_collection(
        name=COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )

    written = 0
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start:start + BATCH]
        texts = [c.text for c in batch]
        vectors = encode_batch(embedder, texts)
        collection.upsert(
            ids=[c.chunk_id for c in batch],
            embeddings=vectors.tolist(),
            documents=texts,
            metadatas=[_clean_meta(c.to_record()) for c in batch],
        )
        written += len(batch)
        print(f"  向量入库 {written}/{len(chunks)}", flush=True)
    return written


def _clean_meta(record: dict[str, Any]) -> dict[str, str]:
    """Chroma 的 metadata 只接受标量，统一转成字符串。"""
    return {k: ("" if v is None else str(v)) for k, v in record.items()}


def build_bm25(chunks: list[Any], path: Path | None = None) -> int:
    """构建 BM25 索引并落盘。返回索引文档数。"""
    path = path or BM25_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    corpus = [tokenize(c.text) for c in chunks]
    payload = {
        "ids": [c.chunk_id for c in chunks],
        "corpus": corpus,
    }
    # 先写临时文件再原子替换，避免并发查询读到写了一半的 pickle
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        with tmp.open("wb") as fh:
            pickle.dump(payload, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return len(corpus)


def build_all(md_root: Path | None = None) -> dict[str, Any]:
    from a1rag.ingest.chunk import chunk_all
    from a1rag.retrieval.models import get_embedder

    chunks = chunk_all(md_root or DATA_MD)
    print(f"切块 {len(chunks)} 条，开始向量化 ...", flush=True)

    embedder = get_embedder()
    n_vec = build_chroma(chunks, embedder)

    print("构建 BM25 索引 ...", flush=True)
    n_bm25 = build_bm25(chunks)

    return {"chunks": len(chunks), "chroma": n_vec, "bm25": n_bm25}


if __name__ == "__main__":
    import time

    t0 = time.time()
    stats = build_all()
    print(f"\n完成：切块 {stats['chunks']}，Chroma {stats['chroma']}，BM25 {stats['bm25']}")
    print(f"耗时 {time.time() - t0:.1f}s")
