"""FastAPI 服务：ingest 与 query 两个接口。

对应文档第 7 步「FastAPI 封装 ingest 与 query 两个接口」。

    POST /query    问一个问题，返回答案 + 引用片段
    POST /ingest   增量入库一段新文档
    GET  /health   健康检查

启动：uvicorn api.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from a1rag.generation.llm import Usage
from a1rag.generation.rag import MODES, answer
from a1rag.ingest.chunk import chunk_all
from config.settings import DATA_MD

app = FastAPI(title="AIRAG", version="1.0", description="求职知识库问答（A1）")
logger = logging.getLogger("airag.api")
# /ingest 会重建全局 BM25 索引，串行化避免并发写入互相覆盖
_INGEST_LOCK = threading.Lock()

# doc_type -> data/md 下的子目录，必须与批处理产物的目录布局一致
DOC_TYPE_DIRS = {
    "jd": "jd",
    "面经": "interview",
    "求职经验": "interview",
    "笔试": "interview",
    "note": "note",
    "qbank": "qbank",
}
# 允许中文、字母、数字、下划线和短横线；禁止路径分隔符、点号和空白
DOC_ID_RE = re.compile(r"^\w[\w-]{0,63}$")
API_TOKEN = os.getenv("AIRAG_API_TOKEN", "").strip()


def require_token(
    x_api_token: str | None = Header(default=None, alias="X-API-Token"),
) -> None:
    """配置了 AIRAG_API_TOKEN 时校验请求头；留空则仅依赖本机/内网访问控制。"""
    if API_TOKEN and not (
        x_api_token and secrets.compare_digest(x_api_token, API_TOKEN)
    ):
        raise HTTPException(status_code=401, detail="无效或缺失 X-API-Token")


def _safe_md_path(doc_type: str, doc_id: str) -> Path:
    """把 doc_type/doc_id 映射到 data/md 下的合法路径，阻断路径穿越。"""
    if doc_type not in DOC_TYPE_DIRS:
        raise HTTPException(400, f"doc_type 必须是 {sorted(DOC_TYPE_DIRS)} 之一")
    if not DOC_ID_RE.fullmatch(doc_id):
        raise HTTPException(
            400, "doc_id 只能包含中文/字母/数字/下划线/短横线，长度 1-64")
    md_root = DATA_MD.resolve()
    md_path = (md_root / DOC_TYPE_DIRS[doc_type] / f"{doc_id}.md").resolve()
    if not md_path.is_relative_to(md_root):
        raise HTTPException(400, "非法路径")
    return md_path


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000, description="用户问题")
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
    doc_id: str = Field(..., min_length=1, max_length=64,
                        description="文档唯一 id（中文/字母/数字/下划线/短横线），重复则覆盖")
    doc_type: str = Field("note", description=f"可选 {sorted(DOC_TYPE_DIRS)}")
    title: str = Field("", max_length=200)
    content: str = Field(..., min_length=1, max_length=50000, description="Markdown 正文")


class IngestResponse(BaseModel):
    doc_id: str
    chunks_added: int
    elapsed_ms: int


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok"}


@app.post("/query", response_model=QueryResponse,
          dependencies=[Depends(require_token)])
def query(req: QueryRequest) -> QueryResponse:
    if req.mode not in MODES:
        raise HTTPException(400, f"mode 必须是 {MODES} 之一")
    t0 = time.time()
    usage = Usage()
    try:
        r = answer(req.question, mode=req.mode, top_k=req.top_k, usage=usage)
    except Exception as exc:  # noqa: BLE001
        logger.warning("query failed: %s", type(exc).__name__)
        raise HTTPException(502, "LLM 服务暂不可用，请检查 DEEPSEEK_API_KEY 或稍后重试") from exc
    return QueryResponse(
        question=r.question,
        mode=r.mode,
        answer=r.answer,
        refused=r.refused,
        citations=r.citations,
        contexts=[Citation(**c) for c in r.to_dict()["contexts"]],
        elapsed_ms=int((time.time() - t0) * 1000),
    )


@app.post("/ingest", response_model=IngestResponse,
          dependencies=[Depends(require_token)])
def ingest(req: IngestRequest) -> IngestResponse:
    """把一篇新文档落盘、切块并增量写入两个索引。

    增量语义：同一 doc_id 再次提交会覆盖旧向量，不会产生重复召回。

    做法是先把文档写成 data/md/ 下的标准 md（带 frontmatter），再走和批处理
    完全相同的切分与建索引流程。这样增量入库的文档和全量构建的文档格式一致，
    之后重跑全量构建不会丢也不会重。
    """
    from a1rag.ingest.chunk import chunk_document
    from a1rag.retrieval.index import build_bm25, encode_batch
    from a1rag.retrieval.models import get_embedder
    from a1rag.retrieval.search import _bm25, _chunk_store, _collection

    t0 = time.time()
    md_path = _safe_md_path(req.doc_type, req.doc_id)
    md_dir = md_path.parent
    md_dir.mkdir(parents=True, exist_ok=True)

    meta = {"doc_id": req.doc_id, "doc_type": req.doc_type, "title": req.title}
    front = "\n".join(["---"] + [f"{k}: {json.dumps(str(v), ensure_ascii=False)}"
                                 for k, v in meta.items()] + ["---"])
    # 先写临时文件并完成切分校验，确认有效后再替换正式文件，避免留下空文档
    tmp_path = md_dir / f".{req.doc_id}.{time.time_ns()}.tmp"
    tmp_path.write_text(f"{front}\n\n{req.content.strip()}\n", encoding="utf-8")
    try:
        chunks = chunk_document(tmp_path)
        if not chunks:
            raise HTTPException(400, "内容为空，切分不出任何块")
        # 同一个 doc_id 可能从旧 doc_type 目录迁移过来，清掉各白名单目录里的旧文件
        for sub in set(DOC_TYPE_DIRS.values()):
            old_path = (DATA_MD.resolve() / sub / f"{req.doc_id}.md").resolve()
            if old_path != md_path and old_path.exists():
                old_path.unlink()
        os.replace(tmp_path, md_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    try:
        with _INGEST_LOCK:
            vectors = encode_batch(get_embedder(), [c.text for c in chunks])
            col = _collection()
            # 先删掉旧版本，避免旧块残留造成重复召回
            old = col.get(where={"doc_id": req.doc_id}, include=[])
            if old["ids"]:
                col.delete(ids=old["ids"])
            col.upsert(
                ids=[c.chunk_id for c in chunks],
                embeddings=vectors.tolist(),
                documents=[c.text for c in chunks],
                metadatas=[{k: str(v) for k, v in c.to_record().items()} for c in chunks],
            )

            # BM25 是全量索引，增量后必须重建；约 1.3 万条重建只需几秒
            _bm25.cache_clear()
            _chunk_store.cache_clear()
            build_bm25(chunk_all())
    except Exception as exc:  # noqa: BLE001
        logger.warning("ingest failed: %s", type(exc).__name__)
        raise HTTPException(500, "入库失败，请稍后重试") from exc

    return IngestResponse(doc_id=req.doc_id, chunks_added=len(chunks),
                          elapsed_ms=int((time.time() - t0) * 1000))
