"""API 输入校验与鉴权测试（不加载模型、不访问 LLM）。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api.main as main
from config.settings import DATA_MD


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(main.app)


def test_safe_md_path_maps_doc_types():
    root = DATA_MD.resolve()
    assert main._safe_md_path("note", "my_note-1").relative_to(root) == Path("note") / "my_note-1.md"
    assert main._safe_md_path("面经", "iv_123").relative_to(root) == Path("interview") / "iv_123.md"


@pytest.mark.parametrize("doc_type,doc_id", [
    ("../evil", "ok_1"),
    ("note", "../../evil"),
    ("note", "..\\evil"),
    ("note", "C:\\evil"),
    ("note", "a.b"),
    ("note", ""),
    ("note", "x" * 65),
])
def test_safe_md_path_rejects_invalid(doc_type, doc_id):
    with pytest.raises(HTTPException) as exc:
        main._safe_md_path(doc_type, doc_id)
    assert exc.value.status_code == 400


def test_query_rejects_too_long_question(client):
    r = client.post("/query", json={"question": "a" * 2001})
    assert r.status_code == 422


def test_ingest_rejects_bad_doc_type(client):
    r = client.post("/ingest", json={"doc_id": "ok_1", "doc_type": "../evil", "content": "x"})
    assert r.status_code == 400


def test_ingest_rejects_traversal_doc_id(client):
    r = client.post("/ingest", json={"doc_id": "../../evil", "doc_type": "note", "content": "x"})
    assert r.status_code == 400


def test_token_required_when_configured(client, monkeypatch):
    monkeypatch.setattr(main, "API_TOKEN", "secret-token")
    r = client.post("/query", json={"question": "hi"})
    assert r.status_code == 401
    r = client.post("/ingest", json={"doc_id": "ok_1", "doc_type": "../evil", "content": "x"},
                    headers={"X-API-Token": "wrong"})
    assert r.status_code == 401
    r = client.post("/ingest", json={"doc_id": "ok_1", "doc_type": "../evil", "content": "x"},
                    headers={"X-API-Token": "secret-token"})
    assert r.status_code == 400
    assert client.get("/health").status_code == 200
