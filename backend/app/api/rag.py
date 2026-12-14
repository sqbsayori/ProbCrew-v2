"""RAG 资料管理与主来源切换（管理员）。"""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile

from app.api.deps import get_conn, get_rag_conn, require_admin
from app.api.schemas import PrimarySourceRequest, RagDocumentPatch
from app.core.config import load_settings
from app.core.errors import AppError
from app.identity import audit
from app.identity.auth import AuthContext
from app.rag import blobstore, repository, worker
from app.rag.upload import store_upload

__all__ = ["router"]

router = APIRouter(prefix="/api/admin/rag", tags=["管理 · RAG"])
_DOCUMENT_ID = r"^doc_[a-z0-9_]+$"


def _record(conn: sqlite3.Connection, context: AuthContext, action: str, target_id: "str | None", detail: "dict[str, Any] | None" = None) -> None:
    audit.write_audit(conn, actor_id=context.user_id, actor_role=context.role, action=action, target_id=target_id, detail=detail)


@router.post("/documents")
async def upload_documents(
    files: "list[UploadFile]" = File(...),
    rights_confirmed: bool = Form(default=False),
    context: AuthContext = Depends(require_admin),
    audit_conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    settings = load_settings()
    if not rights_confirmed:
        raise AppError("invalid_argument", "上传前必须确认拥有资料使用权", {"field": "rights_confirmed"})
    if not 1 <= len(files) <= settings.rag_upload_max_files:
        raise AppError("invalid_argument", "单批文件数量超出限制")
    items = []
    total = 0
    try:
        for upload in files:
            item = await store_upload(upload, settings=settings, actor_id=context.user_id)
            total += item["file_size"]
            if total > settings.rag_upload_total_bytes:
                raise AppError("invalid_argument", "单批文件总量超出限制")
            items.append(item)
    except blobstore.BlobFailure as exc:
        raise AppError("invalid_argument", exc.message) from exc
    except ValueError as exc:
        raise AppError("invalid_argument", str(exc)) from exc
    _record(audit_conn, context, "upload_rag_document", None, {"count": len(items), "total_bytes": total})
    return {"items": items, "count": len(items), "total_bytes": total, "rights_confirmed": True}


@router.get("/documents")
def list_documents(
    scope: "str | None" = Query(default=None, pattern=r"^(legacy|local)$"),
    context: AuthContext = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_rag_conn),
    audit_conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    items = repository.list_documents(conn, scope=scope)
    _record(audit_conn, context, "view_rag_documents", None, {"scope": scope, "count": len(items)})
    return {"items": items, "primary_source": repository.primary_source(conn, load_settings().rag_source), "worker": worker.status()}


@router.get("/documents/{document_id}")
def read_document(
    document_id: str = Path(pattern=_DOCUMENT_ID, max_length=64),
    context: AuthContext = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_rag_conn),
    audit_conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    item = repository.detail(conn, document_id)
    if item is None:
        raise AppError("not_found", "RAG 资料不存在")
    _record(audit_conn, context, "view_rag_documents", document_id)
    return item


@router.patch("/documents/{document_id}")
def patch_document(
    payload: RagDocumentPatch,
    document_id: str = Path(pattern=_DOCUMENT_ID, max_length=64),
    context: AuthContext = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_rag_conn),
    audit_conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    item = repository.document(conn, document_id)
    if item is None or item["status"] == "deleted":
        raise AppError("not_found", "RAG 资料不存在")
    if not payload.published:
        repository.unpublish(conn, document_id)
        _record(audit_conn, context, "publish_rag_document", document_id, {"published": False})
        return {"document_id": document_id, "published_version_id": None}
    version_id = payload.version_id or item.get("current_version_id")
    try:
        repository.publish(conn, document_id, version_id)
    except (LookupError, ValueError) as exc:
        raise AppError("invalid_argument", str(exc)) from exc
    _record(audit_conn, context, "publish_rag_document", document_id, {"version_id": version_id, "published": True})
    return {"document_id": document_id, "published_version_id": version_id}


@router.post("/documents/{document_id}/reindex")
def reindex_document(
    document_id: str = Path(pattern=_DOCUMENT_ID, max_length=64),
    context: AuthContext = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_rag_conn),
    audit_conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    try:
        job_id = repository.reindex(conn, document_id, context.user_id)
    except LookupError as exc:
        raise AppError("not_found", "RAG 资料不存在") from exc
    worker.wake()
    _record(audit_conn, context, "reindex_rag_document", document_id, {"job_id": job_id})
    return {"document_id": document_id, "job_id": job_id, "status": "queued"}


@router.delete("/documents/{document_id}")
def delete_document(
    document_id: str = Path(pattern=_DOCUMENT_ID, max_length=64),
    context: AuthContext = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_rag_conn),
    audit_conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    item = repository.document(conn, document_id)
    if item is None or item["status"] == "deleted":
        raise AppError("not_found", "RAG 资料不存在")
    repository.soft_delete(conn, document_id)
    _record(audit_conn, context, "delete_rag_document", document_id)
    return {"document_id": document_id, "status": "deleted", "historical_file_retained": True}


@router.post("/primary-source")
def switch_primary_source(
    payload: PrimarySourceRequest,
    context: AuthContext = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_rag_conn),
    audit_conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    if payload.source != "legacy" and not repository.has_scope(conn, "local"):
        raise AppError("invalid_argument", "尚无已发布的本地资料，不能切换到 local/hybrid")
    repository.set_primary_source(conn, payload.source)
    _record(audit_conn, context, "switch_rag_source", None, {"source": payload.source})
    return {"primary_source": payload.source}
