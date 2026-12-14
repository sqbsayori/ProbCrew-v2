"""RAG 文档、版本与持久任务的 SQLite 仓储。"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.rag import schema

PRIMARY_SOURCES = frozenset({"legacy", "local", "hybrid"})


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def version_id_for(content_hash: str, pipeline_version: str) -> str:
    digest = hashlib.sha256(f"{content_hash}:{pipeline_version}".encode("ascii")).hexdigest()
    return f"ver_{digest[:12]}"


def initialize(settings: Settings) -> sqlite3.Connection:
    return schema.initialize(settings.rag_index_path)


def primary_source(conn: sqlite3.Connection, fallback: str = "legacy") -> str:
    value = schema.meta(conn).get("primary_source", fallback)
    return value if value in PRIMARY_SOURCES else fallback


def set_primary_source(conn: sqlite3.Connection, value: str) -> None:
    if value not in PRIMARY_SOURCES:
        raise ValueError("主来源必须是 legacy、local 或 hybrid")
    schema.set_meta(conn, {"primary_source": value})


def _enqueue(
    conn: sqlite3.Connection,
    *,
    document_id: str,
    version_id: "str | None",
    job_type: str,
    actor_id: "str | None",
) -> str:
    job_id = _id("job")
    conn.execute(
        "INSERT INTO rag_job(job_id,document_id,version_id,job_type,status,stage,progress,"
        "attempts,actor_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (job_id, document_id, version_id, job_type, "queued", "queued", 0, 0, actor_id, schema.now()),
    )
    return job_id


def register_upload(
    conn: sqlite3.Connection,
    *,
    filename: str,
    content_hash: str,
    blob_rel_path: str,
    file_size: int,
    mime_type: str,
    actor_id: str,
    source_root: str = "uploads",
    relative_path: "str | None" = None,
    display_name: "str | None" = None,
) -> "dict[str, Any]":
    """登记一次上传；同路径同内容不重复排队。"""
    timestamp = schema.now()
    stored_path = relative_path or filename
    shown_name = display_name or Path(filename).name
    document = conn.execute(
        "SELECT * FROM rag_document WHERE source_scope='local' AND source_root=? AND relative_path=?",
        (source_root, stored_path),
    ).fetchone()
    document_id = document["document_id"] if document else _id("doc")
    version_id = version_id_for(content_hash, schema.PIPELINE_VERSION)
    existing_version = conn.execute(
        "SELECT * FROM rag_document_version WHERE version_id=?", (version_id,)
    ).fetchone()
    duplicate = existing_version is not None and existing_version["status"] == "ready"
    document_status = "ready" if duplicate else "processing"
    if document is None:
        conn.execute(
            "INSERT INTO rag_document(document_id,source_scope,origin,source_root,relative_path,display_name,"
            "file_type,rights_confirmed_by,rights_confirmed_at,current_version_id,published_version_id,status,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (document_id, "local", "upload", source_root, stored_path, shown_name, Path(filename).suffix.lower().lstrip("."),
             actor_id, timestamp, version_id, None, document_status, timestamp, timestamp),
        )
    else:
        conn.execute(
            "UPDATE rag_document SET current_version_id=?,display_name=?,status=?,error_code=NULL,updated_at=?"
            " WHERE document_id=?",
            (version_id, shown_name, document_status, timestamp, document_id),
        )
    if duplicate:
        conn.commit()
        return {"document_id": document_id, "version_id": version_id, "job_id": None, "duplicate": True}
    if existing_version is None:
        conn.execute(
            "INSERT INTO rag_document_version(version_id,content_hash,pipeline_version,blob_rel_path,file_size,"
            "mime_type,parser_version,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (version_id, content_hash, schema.PIPELINE_VERSION, blob_rel_path, file_size, mime_type,
             "parser-v1", "indexing", timestamp),
        )
    else:
        conn.execute(
            "UPDATE rag_document_version SET blob_rel_path=?,file_size=?,mime_type=?,status='indexing',"
            "error_code=NULL,error_message=NULL WHERE version_id=?",
            (blob_rel_path, file_size, mime_type, version_id),
        )
    job_id = _enqueue(conn, document_id=document_id, version_id=version_id, job_type="upload", actor_id=actor_id)
    conn.commit()
    return {"document_id": document_id, "version_id": version_id, "job_id": job_id, "duplicate": False}


def register_scan(
    conn: sqlite3.Connection,
    *,
    path: Path,
    source_root: str,
    content_hash: str,
    blob_rel_path: str,
    mime_type: str,
    actor_id: str,
    relative_path: str,
    display_name: "str | None" = None,
) -> "dict[str, Any]":
    return register_upload(
        conn,
        filename=path.name,
        content_hash=content_hash,
        blob_rel_path=blob_rel_path,
        file_size=path.stat().st_size,
        mime_type=mime_type,
        actor_id=actor_id,
        source_root=source_root,
        relative_path=relative_path,
        display_name=display_name,
    )


def document(conn: sqlite3.Connection, document_id: str) -> "dict[str, Any] | None":
    row = conn.execute("SELECT * FROM rag_document WHERE document_id=?", (document_id,)).fetchone()
    return dict(row) if row else None


def version(conn: sqlite3.Connection, version_id: str) -> "dict[str, Any] | None":
    row = conn.execute("SELECT * FROM rag_document_version WHERE version_id=?", (version_id,)).fetchone()
    return dict(row) if row else None


def list_documents(conn: sqlite3.Connection, *, scope: "str | None" = None) -> "list[dict[str, Any]]":
    sql = (
        "SELECT d.*,v.content_hash,v.page_count,v.parser_version,v.error_message AS version_error,"
        "(SELECT job_id FROM rag_job j WHERE j.document_id=d.document_id ORDER BY created_at DESC LIMIT 1) AS job_id,"
        "(SELECT status FROM rag_job j WHERE j.document_id=d.document_id ORDER BY created_at DESC LIMIT 1) AS job_status,"
        "(SELECT stage FROM rag_job j WHERE j.document_id=d.document_id ORDER BY created_at DESC LIMIT 1) AS job_stage,"
        "(SELECT progress FROM rag_job j WHERE j.document_id=d.document_id ORDER BY created_at DESC LIMIT 1) AS job_progress"
        " FROM rag_document d LEFT JOIN rag_document_version v ON v.version_id=d.current_version_id"
    )
    params: "tuple[Any, ...]" = ()
    if scope:
        sql += " WHERE d.source_scope=?"
        params = (scope,)
    sql += " ORDER BY d.updated_at DESC,d.document_id"
    return [dict(row) for row in conn.execute(sql, params)]


def detail(conn: sqlite3.Connection, document_id: str) -> "dict[str, Any] | None":
    item = document(conn, document_id)
    if item is None:
        return None
    version_ids = tuple(dict.fromkeys(
        value for value in (item.get("current_version_id"), item.get("published_version_id")) if value
    ))
    item["versions"] = []
    if version_ids:
        marks = ",".join("?" for _ in version_ids)
        item["versions"] = [dict(row) for row in conn.execute(
            f"SELECT * FROM rag_document_version WHERE version_id IN ({marks}) ORDER BY created_at DESC",
            version_ids,
        )]
    jobs = [dict(row) for row in conn.execute(
        "SELECT * FROM rag_job WHERE document_id=? ORDER BY created_at DESC LIMIT 20", (document_id,)
    )]
    item["jobs"] = jobs
    return item


def publish(conn: sqlite3.Connection, document_id: str, version_id: str) -> None:
    row = conn.execute(
        "SELECT v.status FROM rag_document_version v JOIN rag_document d ON d.document_id=? WHERE v.version_id=?",
        (document_id, version_id),
    ).fetchone()
    if row is None:
        raise LookupError("版本不存在")
    if row["status"] != "ready":
        raise ValueError("只有索引成功的版本可以发布")
    conn.execute(
        "UPDATE rag_document SET published_version_id=?,status='ready',updated_at=? WHERE document_id=?",
        (version_id, schema.now(), document_id),
    )
    schema.bump_index_revision(conn)
    conn.commit()


def unpublish(conn: sqlite3.Connection, document_id: str) -> None:
    conn.execute(
        "UPDATE rag_document SET published_version_id=NULL,updated_at=? WHERE document_id=?",
        (schema.now(), document_id),
    )
    schema.bump_index_revision(conn)
    conn.commit()


def soft_delete(conn: sqlite3.Connection, document_id: str) -> None:
    conn.execute(
        "UPDATE rag_document SET status='deleted',published_version_id=NULL,updated_at=? WHERE document_id=?",
        (schema.now(), document_id),
    )
    schema.bump_index_revision(conn)
    conn.commit()


def reindex(conn: sqlite3.Connection, document_id: str, actor_id: str) -> str:
    row = document(conn, document_id)
    if row is None or not row.get("current_version_id"):
        raise LookupError("文档或当前版本不存在")
    conn.execute(
        "UPDATE rag_document_version SET status='indexing',error_code=NULL,error_message=NULL WHERE version_id=?",
        (row["current_version_id"],),
    )
    job_id = _enqueue(conn, document_id=document_id, version_id=row["current_version_id"], job_type="reindex", actor_id=actor_id)
    conn.commit()
    return job_id


def queued_job(conn: sqlite3.Connection) -> "dict[str, Any] | None":
    row = conn.execute(
        "SELECT * FROM rag_job WHERE status='queued' ORDER BY created_at,job_id LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


def claim_job(conn: sqlite3.Connection, job_id: str) -> bool:
    cursor = conn.execute(
        "UPDATE rag_job SET status='running',started_at=?,attempts=attempts+1,stage='loading'"
        " WHERE job_id=? AND status='queued'",
        (schema.now(), job_id),
    )
    conn.commit()
    return cursor.rowcount == 1


def update_job(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    status: str,
    stage: str,
    progress: int,
    error_code: "str | None" = None,
    error_message: "str | None" = None,
) -> None:
    conn.execute(
        "UPDATE rag_job SET status=?,stage=?,progress=?,error_code=?,error_message=?,finished_at=? WHERE job_id=?",
        (status, stage, progress, error_code, error_message,
         schema.now() if status in {"succeeded", "failed"} else None, job_id),
    )
    conn.commit()


def reset_running_jobs(conn: sqlite3.Connection) -> int:
    cursor = conn.execute(
        "UPDATE rag_job SET status='queued',stage='recovered',progress=0,started_at=NULL WHERE status='running'"
    )
    conn.commit()
    return cursor.rowcount


def stored_versions(conn: sqlite3.Connection, scope: str) -> "list[dict[str, Any]]":
    return [dict(row) for row in conn.execute(
        "SELECT v.*,d.document_id,d.display_name,d.relative_path,d.source_scope,d.origin "
        "FROM rag_document d JOIN rag_document_version v ON v.version_id=d.published_version_id "
        "WHERE d.status!='deleted' AND d.source_scope=? AND v.status='ready' ORDER BY d.document_id",
        (scope,),
    )]


def has_scope(conn: sqlite3.Connection, scope: str, *, published_only: bool = True) -> bool:
    column = "published_version_id IS NOT NULL" if published_only else "1=1"
    row = conn.execute(
        f"SELECT 1 FROM rag_document WHERE source_scope=? AND status!='deleted' AND {column} LIMIT 1", (scope,)
    ).fetchone()
    return row is not None


def downloadable_file(
    conn: sqlite3.Connection,
    *,
    document_id: str,
    version_id: str,
) -> "tuple[str, str] | None":
    """返回已登记文档版本的安全相对路径与下载文件名。"""
    row = conn.execute(
        "SELECT d.display_name,v.blob_rel_path,d.published_version_id,d.current_version_id,d.status "
        "FROM rag_document d JOIN rag_document_version v ON v.version_id=? WHERE d.document_id=?",
        (version_id, document_id),
    ).fetchone()
    if row is None or row["status"] == "deleted" or not row["blob_rel_path"]:
        return None
    if version_id not in {row["published_version_id"], row["current_version_id"]}:
        return None
    return row["blob_rel_path"], row["display_name"]


__all__ = [
    "PRIMARY_SOURCES", "claim_job", "detail", "document", "downloadable_file", "has_scope", "initialize",
    "list_documents", "primary_source", "publish", "queued_job", "register_scan",
    "register_upload", "reindex", "reset_running_jobs", "set_primary_source", "soft_delete",
    "stored_versions", "unpublish", "update_job", "version", "version_id_for",
]
