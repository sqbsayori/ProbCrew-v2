"""知识图谱、公式与课程证据检索 —— 只读端点。

| 端点 | 认证 | 成功 | 失败 |
|---|---|---|---|
| `GET /api/knowledge/tree` | 是 | DAG 节点 + 规模统计 | 401 · 403 · 503（资产与 MANIFEST 不一致） |
| `GET /api/knowledge/formula` | 是 | 唯一 `formulaEntry` | 400 · 401 · 403 · 404 |
| `GET /api/knowledge/formulas` | 是 | 指定知识点的公式列表 | 400 · 401 · 403 · 404 |
| `GET /api/knowledge/search` | 是 | SQLite 课程证据命中列表；**不需要模型凭据** | 400 · 401 · 403 |
| `GET /api/knowledge/documents/{document_id}/versions/{version_id}/file` | 是 | 受控原文下载 | 401 · 403 · 404 |

★ 本层只做查询参数与 HTTP 映射；文件读取和内容校验在 `learning/catalog.py`。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import FileResponse

from app.api.deps import password_gate
from app.core.errors import AppError
from app.identity.auth import AuthContext
from app.core.config import load_settings
from app.learning import catalog
from app.rag import blobstore, repository
from app.rag import search as rag_search

__all__ = ["router"]

router = APIRouter(tags=["知识"])


@router.get("/api/knowledge/tree")
def read_tree(
    context: AuthContext = Depends(password_gate("knowledge")),
) -> "dict[str, Any]":
    """返回全部知识点节点与服务端统计。"""
    return catalog.knowledge_tree()


@router.get("/api/knowledge/formula")
def read_formula(
    name: str = Query(min_length=1, max_length=64),
    kc: "str | None" = Query(default=None, pattern=r"^kc_[a-z0-9_]+$", max_length=64),
    context: AuthContext = Depends(password_gate("formula")),
) -> "dict[str, Any]":
    """按名称精确检索公式，可选按知识点筛选。"""
    item = catalog.find_formula(name, kc)
    if item is None:
        raise AppError("not_found", "未找到匹配的公式或定理")
    return item


@router.get("/api/knowledge/formulas")
def read_formulas(
    kc: str = Query(pattern=r"^kc_[a-z0-9_]+$", max_length=64),
    context: AuthContext = Depends(password_gate("formula")),
) -> "dict[str, Any]":
    """按知识点读取全部关联公式，供知识图谱节点详情使用。"""
    nodes = catalog.knowledge_tree().get("nodes") or []
    if not any(node.get("kc_id") == kc for node in nodes):
        raise AppError("not_found", "知识点不存在")
    items = catalog.formulas_for_kc(kc, limit=None)
    return {"kc_id": kc, "count": len(items), "items": items}


@router.get("/api/knowledge/search")
def search_knowledge(
    query: str = Query(min_length=1, max_length=2000),
    limit: int = Query(default=5, ge=1, le=10),
    context: AuthContext = Depends(password_gate("knowledge")),
) -> "dict[str, Any]":
    """检索课程证据；本端点不调用模型，也不读取模型凭据。"""
    result = rag_search.search(query, limit=limit, mode="adaptive")
    field_names = (
        "cite_id",
        "title",
        "chapter",
        "section",
        "source_kind",
        "license",
        "source_url",
        "source_path",
        "source_rev",
        "document_id",
        "version_id",
        "content_hash",
        "page_start",
        "page_end",
        "pdf_page_start",
        "pdf_page_end",
        "heading_path",
        "open_url",
        "score",
        "snippet",
        "excerpt",
    )
    hits = [{name: hit.get(name) for name in field_names} for hit in result["hits"]]
    return {
        "query": query,
        "status": result["status"],
        "retrieval_mode": "adaptive",
        "retrieval_profile": "knowledge",
        "embedding_provider": result["provider"],
        "embedding_model": ("BAAI/bge-small-zh-v1.5" if result["provider"] == "bge-small-zh-v1.5" else "hash-char-v1"),
        "concepts": result.get("concepts") or {"detected": [], "dependencies": [], "route_cite_ids": [], "unmapped": []},
        "hits": hits,
    }


@router.get("/api/knowledge/documents/{document_id}/versions/{version_id}/file")
def open_document(
    document_id: str = Path(pattern=r"^doc_[a-z0-9_]+$", max_length=64),
    version_id: str = Path(pattern=r"^ver_[0-9a-f]{12}$", max_length=64),
    context: AuthContext = Depends(password_gate("knowledge")),
) -> FileResponse:
    """学生只能经此受控端点打开已登记原文，不能直接访问文件路径。"""
    settings = load_settings()
    conn = repository.initialize(settings)
    try:
        found = repository.downloadable_file(conn, document_id=document_id, version_id=version_id)
    finally:
        conn.close()
    if found is None:
        raise AppError("not_found", "课程文件不存在")
    relative, filename = found
    try:
        target = blobstore.resolve_blob(settings.local_docs_dir, relative)
    except blobstore.BlobFailure as exc:
        raise AppError("not_found", "课程文件不存在") from exc
    return FileResponse(target, filename=filename, content_disposition_type="inline")
