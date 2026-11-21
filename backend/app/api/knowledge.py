"""知识图谱、公式与课程证据检索 —— 只读端点。

| 端点 | 认证 | 成功 | 失败 |
|---|---|---|---|
| `GET /api/knowledge/tree` | 是 | DAG 节点 + 规模统计 | 401 · 403 · 503（资产与 MANIFEST 不一致） |
| `GET /api/knowledge/formula` | 是 | 唯一 `formulaEntry` | 400 · 401 · 403 · 404 |
| `GET /api/knowledge/search` | 是 | 课程证据命中列表；**不需要模型凭据** | 400 · 401 · 403 |

★ 本层只做查询参数与 HTTP 映射；文件读取和内容校验在 `learning/catalog.py`。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.deps import password_gate
from app.core.errors import AppError
from app.identity.auth import AuthContext
from app.learning import catalog
from app.tools import PARSE_ERROR, retrieval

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


@router.get("/api/knowledge/search")
def search_knowledge(
    query: str = Query(min_length=1, max_length=2000),
    limit: int = Query(default=5, ge=1, le=10),
    context: AuthContext = Depends(password_gate("knowledge")),
) -> "dict[str, Any]":
    """检索课程证据；本端点不调用模型，也不读取模型凭据。"""
    result, status = retrieval.search_with_status(
        query,
        limit=limit,
        mode="adaptive",
        profile="knowledge",
    )
    if not result.ok and result.reason == PARSE_ERROR:
        raise AppError("invalid_argument", "检索问题不合法")
    field_names = (
        "cite_id",
        "title",
        "chapter",
        "section",
        "source_kind",
        "license",
        "source_url",
        "source_rev",
        "score",
        "snippet",
        "excerpt",
    )
    hits = [
        {name: hit.get(name) for name in field_names}
        for hit in ((result.value or {}).get("hits", []) if isinstance(result.value, dict) else [])
    ]
    public_status = "ok" if hits else ("unavailable" if status.startswith("corpus_") else "empty")
    return {
        "query": query,
        "status": public_status,
        "retrieval_mode": "adaptive",
        "retrieval_profile": "knowledge",
        "embedding_provider": "hash",
        "embedding_model": "hash-char-v1",
        "hits": hits,
    }
