"""FastAPI 服务：ingest 与 query 两个接口。

对应文档第 7 步「FastAPI 封装 ingest 与 query 两个接口」。

    POST /query    问一个问题，返回答案 + 引用片段
    POST /ingest   增量入库一段新文档
    GET  /health   健康检查

启动：uvicorn api.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import time
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from a1rag.generation.llm import Usage
from a1rag.generation.rag import MODES, answer
from a1rag.ingest.chunk import chunk_all
from config.settings import DATA_MD

app = FastAPI(title="AIRAG", version="1.0", description="求职知识库问答（A1）")


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, description="用户问题")
    mode: str = Field("hybrid_rerank", description=f"检索模式，可选 {MODES}")
    top_k: int = Field(5, ge=1, le=20, description="送入生成的片段数")


class Citation(BaseModel):
    idx: int
    chunk_id: str
    doc_type: str
    title_path: str
    source_url: str = ""
    text: str


class QueryResponse(BaseModel):
    question: str
    mode: str
    answer: str
    refused: bool
    citations: list[int]
    contexts: list[Citation]
    elapsed_ms: int


class IngestRequest(BaseModel):
    """增量入库：一段文本 + 元数据。"""
    doc_id: str = Field(..., min_length=1, description="文档唯一 id，重复则覆盖")
    doc_type: str = Field("note", description="jd / 面经 / note / qbank")
    title: str = ""
    content: str = Field(..., min_length=1, description="Markdown 正文")


class IngestResponse(BaseModel):
    doc_id: str
    chunks_added: int
    elapsed_ms: int


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok"}


@app.post("/query", response_model=QueryResponse)
def query(req: QueryRequest) -> QueryResponse:
    if req.mode not in MODES:
        raise HTTPException(400, f"mode 必须是 {MODES} 之一")
    t0 = time.time()
    usage = Usage()
    r = answer(req.question, mode=req.mode, top_k=req.top_k, usage=usage)
    return QueryResponse(
        question=r.question,
        mode=r.mode,
        answer=r.answer,
        refused=r.refused,
        citations=r.citations,
        contexts=[Citation(**c) for c in r.to_dict()["contexts"]],
        elapsed_ms=int((time.time() - t0) * 1000),
    )


@app.post("/ingest", response_model=IngestResponse)
def ingest(req: IngestRequest) -> IngestResponse:
    """把一篇新文档落盘、切块并增量写入两个索引。

    增量语义：同一 doc_id 再次提交会覆盖旧向量，不会产生重复召回。

    做法是先把文档写成 data/md/ 下的标准 md（带 frontmatter），再走和批处理
    完全相同的切分与建索引流程。这样增量入库的文档和全量构建的文档格式一致，
    之后重跑全量构建不会丢也不会重。
    """
    import json

    from a1rag.ingest.chunk import chunk_document
    from a1rag.retrieval.index import build_bm25, encode_batch
    from a1rag.retrieval.models import get_embedder
    from a1rag.retrieval.search import _bm25, _chunk_store, _collection

    t0 = time.time()

    md_dir = DATA_MD / req.doc_type
    md_dir.mkdir(parents=True, exist_ok=True)
    md_path = md_dir / f"{req.doc_id}.md"
    meta = {"doc_id": req.doc_id, "doc_type": req.doc_type, "title": req.title}
    front = "\n".join(["---"] + [f"{k}: {json.dumps(str(v), ensure_ascii=False)}"
                                 for k, v in meta.items()] + ["---"])
    md_path.write_text(f"{front}\n\n{req.content.strip()}\n", encoding="utf-8")

    chunks = chunk_document(md_path)
    if not chunks:
        raise HTTPException(400, "内容为空，切分不出任何块")

    col = _collection()
    # 先删掉旧版本，避免旧块残留造成重复召回
    old = col.get(where={"doc_id": req.doc_id}, include=[])
    if old["ids"]:
        col.delete(ids=old["ids"])

    vectors = encode_batch(get_embedder(), [c.text for c in chunks])
    col.upsert(
        ids=[c.chunk_id for c in chunks],
        embeddings=vectors.tolist(),
        documents=[c.text for c in chunks],
        metadatas=[{k: str(v) for k, v in c.to_record().items()} for c in chunks],
    )

    # BM25 是全量索引，增量后必须重建；13157 条重建只需几秒
    _bm25.cache_clear()
    _chunk_store.cache_clear()
    build_bm25(chunk_all())

    return IngestResponse(doc_id=req.doc_id, chunks_added=len(chunks),
                          elapsed_ms=int((time.time() - t0) * 1000))
