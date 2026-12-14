"""离线解析、切块、向量化与 SQLite 提交。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import struct
from pathlib import Path
from typing import Any, Sequence

from app.core.config import Settings, load_settings
from app.rag import repository, schema
from app.rag.blobstore import hardlink_or_copy, resolve_blob
from app.rag.chunker import RagChunkDraft, chunk_blocks, pipeline_tag
from app.rag.parsers import ParseFailure, ParseResult, parse_file
from app.rag.text import tokenize
from app.tools import embedding

_CHAPTER = re.compile(r"第\s*(\d+)\s*章|chapter\s*(\d+)", re.IGNORECASE)


def _metadata(parse: ParseResult, *, display_name: str, relative_path: str, content_hash: str) -> "dict[str, Any]":
    heading = parse.blocks[0].heading_path if parse.blocks else ()
    section = heading[-1] if heading else display_name
    match = _CHAPTER.search("\n".join((*heading, display_name)))
    chapter = int(next((value for value in match.groups() if value), "0")) if match else 0
    return {
        "title": display_name,
        "chapter": chapter,
        "section": section,
        "license": "local-authorized",
        "source_kind": "document",
        "source_url": None,
        "source_path": relative_path,
        "source_rev": content_hash[:12],
        "heading_path": list(heading),
    }


def _pack_vector(values: Sequence[float]) -> bytes:
    if not values:
        raise ValueError("向量为空")
    return struct.pack(f"<{len(values)}f", *values)


def _write_manifest(settings: Settings, version_id: str, values: "dict[str, Any]") -> None:
    settings.rag_manifests_dir.mkdir(parents=True, exist_ok=True)
    path = settings.rag_manifests_dir / f"{version_id}.json"
    path.write_text(json.dumps(values, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _replace_chunks(
    conn: sqlite3.Connection,
    *,
    version_id: str,
    chunks: Sequence[RagChunkDraft],
    provider: str,
) -> None:
    vectors = embedding.embed_texts(
        tuple(chunk.embedding_text for chunk in chunks), provider=provider, query=False
    )
    model_id = embedding.NEURAL_MODEL_ID if provider == embedding.NEURAL_PROVIDER else embedding.MODEL_ID
    revision = embedding.NEURAL_REVISION if provider == embedding.NEURAL_PROVIDER else "local"
    dimension = len(vectors[0]) if vectors else 0
    conn.execute("DELETE FROM rag_chunk WHERE version_id=?", (version_id,))
    for chunk, vector in zip(chunks, vectors):
        conn.execute(
            "INSERT INTO rag_chunk(chunk_id,version_id,cite_id,chunk_index,body,embedding_text,heading_path,"
            "page_start,page_end,pdf_page_start,pdf_page_end,paragraph_start,paragraph_end,token_count) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"{version_id}:{chunk.chunk_index:04d}", version_id, chunk.cite_id, chunk.chunk_index,
             chunk.body, chunk.embedding_text, json.dumps(chunk.heading_path, ensure_ascii=False),
             chunk.page_start, chunk.page_end, chunk.pdf_page_start, chunk.pdf_page_end,
             chunk.paragraph_start, chunk.paragraph_end, chunk.token_count),
        )
        counts: "dict[str, int]" = {}
        for term in tokenize(chunk.embedding_text):
            counts[term] = counts.get(term, 0) + 1
        conn.executemany(
            "INSERT INTO rag_posting(term,chunk_id,tf) VALUES(?,?,?)",
            ((term, f"{version_id}:{chunk.chunk_index:04d}", tf) for term, tf in counts.items()),
        )
        conn.execute(
            "INSERT INTO rag_vector(chunk_id,provider,model_id,revision,dimension,vector) VALUES(?,?,?,?,?,?)",
            (f"{version_id}:{chunk.chunk_index:04d}", provider, model_id, revision,
             len(vector), _pack_vector(vector)),
        )
    for key, value in {
        "provider": provider,
        "model_id": model_id,
        "model_revision": revision,
        "vector_dimension": str(dimension),
    }.items():
        conn.execute(
            "INSERT INTO rag_index_meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def _fail(conn: sqlite3.Connection, job: "dict[str, Any]", code: str, message: str) -> None:
    version_id = job.get("version_id")
    if version_id:
        conn.execute(
            "UPDATE rag_document_version SET status='failed',error_code=?,error_message=? WHERE version_id=?",
            (code, message[:500], version_id),
        )
    document = repository.document(conn, job["document_id"])
    status = "ready" if document and document.get("published_version_id") else "failed"
    conn.execute(
        "UPDATE rag_document SET status=?,error_code=?,updated_at=? WHERE document_id=?",
        (status, code, schema.now(), job["document_id"]),
    )
    conn.commit()
    repository.update_job(
        conn, job["job_id"], status="failed", stage="failed", progress=0,
        error_code=code, error_message=message[:500],
    )


def process_job(settings: Settings, job: "dict[str, Any]") -> bool:
    conn = repository.initialize(settings)
    try:
        if not repository.claim_job(conn, job["job_id"]):
            return False
        current = conn.execute("SELECT * FROM rag_job WHERE job_id=?", (job["job_id"],)).fetchone()
        claimed = dict(current)
        item = repository.document(conn, claimed["document_id"])
        version = repository.version(conn, claimed["version_id"]) if claimed.get("version_id") else None
        if item is None or version is None or not version.get("blob_rel_path"):
            _fail(conn, claimed, "document_missing", "文档或原始文件不存在")
            return True
        repository.update_job(conn, claimed["job_id"], status="running", stage="parsing", progress=20)
        try:
            source = resolve_blob(settings.local_docs_dir, version["blob_rel_path"])
            parsed = parse_file(source)
            chunks = chunk_blocks(parsed.blocks, content_hash=version["content_hash"], pipeline_tag=pipeline_tag(schema.PIPELINE_VERSION))
            if not chunks:
                raise ParseFailure("empty_chunks", "解析成功但没有可索引正文")
            repository.update_job(conn, claimed["job_id"], status="running", stage="embedding", progress=55)
            provider = settings.rag_embedding_provider
            if provider not in embedding.PROVIDERS:
                raise ValueError(f"未知 embedding provider：{provider}")
            metadata = _metadata(parsed, display_name=item["display_name"], relative_path=item["relative_path"], content_hash=version["content_hash"])
            conn.execute("BEGIN IMMEDIATE")
            _replace_chunks(conn, version_id=version["version_id"], chunks=chunks, provider=provider)
            conn.execute(
                "UPDATE rag_document_version SET parser_version=?,encoding=?,page_count=?,metadata_json=?,"
                "status='ready',error_code=NULL,error_message=NULL WHERE version_id=?",
                (parsed.parser_version, parsed.encoding, parsed.page_count,
                 json.dumps(metadata, ensure_ascii=False), version["version_id"]),
            )
            conn.execute(
                "UPDATE rag_document SET status='ready',error_code=NULL,updated_at=? WHERE document_id=?",
                (schema.now(), item["document_id"]),
            )
            current_revision = int(schema.meta(conn).get("index_revision", "0")) + 1
            conn.execute(
                "INSERT INTO rag_index_meta(key,value) VALUES('index_revision',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(current_revision),),
            )
            conn.commit()
            _write_manifest(settings, version["version_id"], {
                "version_id": version["version_id"], "content_hash": version["content_hash"],
                "pipeline_version": schema.PIPELINE_VERSION, "provider": provider,
                "model_id": embedding.embedding_model_id(provider), "chunks": len(chunks),
            })
            repository.update_job(conn, claimed["job_id"], status="succeeded", stage="ready", progress=100)
        except ParseFailure as exc:
            _fail(conn, claimed, exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001 - 任务必须留下可诊断的失败原因
            conn.rollback()
            _fail(conn, claimed, "index_failed", str(exc) or exc.__class__.__name__)
        return True
    finally:
        conn.close()


def process_next(settings: Settings | None = None) -> bool:
    resolved = load_settings() if settings is None else settings
    conn = repository.initialize(resolved)
    try:
        job = repository.queued_job(conn)
    finally:
        conn.close()
    return False if job is None else process_job(resolved, job)


def _legacy_front_matter(text: str) -> "tuple[dict[str, str], str] | None":
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end < 0:
        return None
    fields: "dict[str, str]" = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields, text[end + 5:].strip()


def ensure_legacy_index(settings: Settings) -> int:
    """把旧 Markdown 语料一次性迁入 SQLite；运行期查询不再扫描文件。"""
    if not settings.corpus_dir.is_dir():
        return 0
    conn = repository.initialize(settings)
    imported = 0
    try:
        for path in sorted(settings.corpus_dir.rglob("*.md")):
            parsed = _legacy_front_matter(path.read_text(encoding="utf-8"))
            if parsed is None:
                continue
            fields, body = parsed
            required = ("cite_id", "title", "chapter", "license", "source_url")
            if not body or any(not fields.get(name) for name in required):
                continue
            content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            version_id = repository.version_id_for(content_hash, schema.PIPELINE_VERSION)
            existing = conn.execute("SELECT status FROM rag_document_version WHERE version_id=?", (version_id,)).fetchone()
            if existing and existing["status"] == "ready":
                continue
            relative = f"legacy/{path.relative_to(settings.corpus_dir).as_posix()}"
            blob = settings.local_docs_dir / "legacy" / content_hash[:2] / content_hash / path.name
            hardlink_or_copy(path, blob)
            blob_rel = blob.relative_to(settings.local_docs_dir).as_posix()
            document_id = f"doc_legacy_{content_hash[:12]}"
            timestamp = schema.now()
            metadata = {
                "title": fields["title"], "chapter": int(fields["chapter"]), "section": fields.get("section", fields["title"]),
                "license": fields["license"], "source_kind": fields.get("source_kind", "note"),
                "source_url": fields["source_url"], "source_path": relative, "source_rev": fields.get("source_rev", ""),
            }
            conn.execute(
                "INSERT INTO rag_document(document_id,source_scope,origin,source_root,relative_path,display_name,file_type,"
                "rights_confirmed_by,rights_confirmed_at,current_version_id,published_version_id,status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(document_id) DO UPDATE SET relative_path=excluded.relative_path,"
                "current_version_id=excluded.current_version_id,published_version_id=excluded.published_version_id,status='ready'",
                (document_id, "legacy", "legacy", "corpus", relative, fields["title"], "md", "legacy-license",
                 timestamp, version_id, version_id, "ready", timestamp, timestamp),
            )
            conn.execute(
                "INSERT OR REPLACE INTO rag_document_version(version_id,content_hash,pipeline_version,blob_rel_path,file_size,"
                "mime_type,parser_version,page_count,metadata_json,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (version_id, content_hash, schema.PIPELINE_VERSION, blob_rel, path.stat().st_size, "text/markdown",
                 "legacy-v1", None, json.dumps(metadata, ensure_ascii=False), "ready", timestamp),
            )
            draft = RagChunkDraft(
                cite_id=fields["cite_id"], chunk_index=1, body=body,
                embedding_text=f"{fields['title']}\n{body}", heading_path=(fields.get("section", fields["title"]),),
                page_start=None, page_end=None, pdf_page_start=None, pdf_page_end=None,
                paragraph_start=1, paragraph_end=1,
                token_count=len(tokenize(f"{fields['title']}\n{body}")),
            )
            _replace_chunks(conn, version_id=version_id, chunks=(draft,), provider=settings.rag_embedding_provider)
            conn.execute(
                "INSERT INTO rag_job(job_id,document_id,version_id,job_type,status,stage,progress,attempts,created_at,finished_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET "
                "document_id=excluded.document_id,version_id=excluded.version_id,job_type=excluded.job_type,"
                "status=excluded.status,stage=excluded.stage,progress=excluded.progress,"
                "attempts=rag_job.attempts+1,finished_at=excluded.finished_at",
                (f"job_legacy_{content_hash[:12]}", document_id, version_id, "legacy", "succeeded", "ready", 100, 1, timestamp, timestamp),
            )
            conn.commit()
            imported += 1
        if imported:
            schema.bump_index_revision(conn)
        return imported
    finally:
        conn.close()


__all__ = ["ensure_legacy_index", "process_job", "process_next"]
