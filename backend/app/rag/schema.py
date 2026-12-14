"""RAG SQLite schema 与连接入口（唯一建表入口）。"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any, Mapping

SCHEMA_VERSION = "rag-v2"
PIPELINE_VERSION = "rag-parser-v4-chunker-v3"
MODEL_ID = "BAAI/bge-small-zh-v1.5"
MODEL_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
VECTOR_DIMENSION = 512
BUSY_TIMEOUT_MS = 5000
_initialized: "set[str]" = set()

TABLE_NAMES = (
    "rag_document",
    "rag_document_version",
    "rag_chunk",
    "rag_posting",
    "rag_vector",
    "rag_job",
    "rag_index_meta",
)

SCHEMA_SQL = (
    """
    CREATE TABLE IF NOT EXISTS rag_document (
      document_id           TEXT PRIMARY KEY,
      source_scope          TEXT NOT NULL CHECK (source_scope IN ('legacy','local')),
      origin                TEXT NOT NULL CHECK (origin IN ('legacy','upload','scan')),
      source_root           TEXT NOT NULL DEFAULT '',
      relative_path         TEXT NOT NULL,
      display_name          TEXT NOT NULL,
      file_type             TEXT NOT NULL,
      rights_confirmed_by   TEXT NOT NULL,
      rights_confirmed_at   REAL NOT NULL,
      current_version_id    TEXT,
      published_version_id  TEXT,
      status                TEXT NOT NULL CHECK (status IN ('processing','ready','failed','deleted')),
      error_code            TEXT,
      created_at            REAL NOT NULL,
      updated_at            REAL NOT NULL,
      UNIQUE(source_scope, source_root, relative_path)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_rag_document_status ON rag_document(source_scope, status, updated_at)",
    """
    CREATE TABLE IF NOT EXISTS rag_document_version (
      version_id       TEXT PRIMARY KEY,
      content_hash     TEXT NOT NULL,
      pipeline_version TEXT NOT NULL,
      blob_rel_path    TEXT,
      file_size        INTEGER NOT NULL,
      mime_type        TEXT NOT NULL,
      parser_version   TEXT NOT NULL,
      encoding         TEXT,
      page_count       INTEGER,
      metadata_json    TEXT NOT NULL DEFAULT '{}',
      status           TEXT NOT NULL CHECK (status IN ('indexing','ready','failed')),
      error_code       TEXT,
      error_message    TEXT,
      created_at       REAL NOT NULL,
      UNIQUE(content_hash, pipeline_version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rag_chunk (
      chunk_id        TEXT PRIMARY KEY,
      version_id      TEXT NOT NULL REFERENCES rag_document_version(version_id) ON DELETE CASCADE,
      cite_id         TEXT NOT NULL,
      chunk_index     INTEGER NOT NULL,
      body            TEXT NOT NULL,
      embedding_text  TEXT NOT NULL,
      heading_path    TEXT NOT NULL DEFAULT '[]',
      page_start      INTEGER,
      page_end        INTEGER,
      pdf_page_start  INTEGER,
      pdf_page_end    INTEGER,
      paragraph_start INTEGER,
      paragraph_end   INTEGER,
      token_count     INTEGER NOT NULL,
      UNIQUE(version_id, chunk_index)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_rag_chunk_cite ON rag_chunk(cite_id)",
    """
    CREATE TABLE IF NOT EXISTS rag_posting (
      term     TEXT NOT NULL,
      chunk_id TEXT NOT NULL REFERENCES rag_chunk(chunk_id) ON DELETE CASCADE,
      tf       INTEGER NOT NULL,
      PRIMARY KEY(term, chunk_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_rag_posting_chunk ON rag_posting(chunk_id)",
    """
    CREATE TABLE IF NOT EXISTS rag_vector (
      chunk_id  TEXT PRIMARY KEY REFERENCES rag_chunk(chunk_id) ON DELETE CASCADE,
      provider  TEXT NOT NULL,
      model_id  TEXT NOT NULL,
      revision  TEXT NOT NULL,
      dimension INTEGER NOT NULL,
      vector    BLOB NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rag_job (
      job_id        TEXT PRIMARY KEY,
      document_id   TEXT NOT NULL REFERENCES rag_document(document_id) ON DELETE CASCADE,
      version_id    TEXT,
      job_type      TEXT NOT NULL CHECK (job_type IN ('upload','scan','reindex','legacy')),
      status        TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed')),
      stage         TEXT NOT NULL,
      progress      INTEGER NOT NULL DEFAULT 0,
      attempts      INTEGER NOT NULL DEFAULT 0,
      error_code    TEXT,
      error_message TEXT,
      actor_id      TEXT,
      created_at    REAL NOT NULL,
      started_at    REAL,
      finished_at   REAL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_rag_job_queue ON rag_job(status, created_at)",
    """
    CREATE TABLE IF NOT EXISTS rag_index_meta (
      key   TEXT PRIMARY KEY,
      value TEXT NOT NULL
    )
    """,
)

DEFAULT_META = {
    "schema_version": SCHEMA_VERSION,
    "pipeline_version": PIPELINE_VERSION,
    "provider": "bge-small-zh-v1.5",
    "model_id": MODEL_ID,
    "model_revision": MODEL_REVISION,
    "vector_dimension": str(VECTOR_DIMENSION),
    "primary_source": "legacy",
    "index_revision": "0",
}


def now() -> float:
    return time.time()


def connect(path: "str | Path") -> sqlite3.Connection:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=BUSY_TIMEOUT_MS / 1000, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    with conn:
        for statement in SCHEMA_SQL:
            conn.execute(statement)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(rag_document_version)")}
        if "metadata_json" not in columns:
            conn.execute(
                "ALTER TABLE rag_document_version ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'"
            )
        chunk_columns = {row["name"] for row in conn.execute("PRAGMA table_info(rag_chunk)")}
        if "pdf_page_start" not in chunk_columns:
            conn.execute("ALTER TABLE rag_chunk ADD COLUMN pdf_page_start INTEGER")
        if "pdf_page_end" not in chunk_columns:
            conn.execute("ALTER TABLE rag_chunk ADD COLUMN pdf_page_end INTEGER")
        for key, value in DEFAULT_META.items():
            if key in {"schema_version", "pipeline_version"}:
                conn.execute(
                    "INSERT INTO rag_index_meta(key,value) VALUES(?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, value),
                )
            else:
                conn.execute(
                    "INSERT INTO rag_index_meta(key,value) VALUES(?,?) ON CONFLICT(key) DO NOTHING",
                    (key, value),
                )
    conn.commit()


def initialize(path: "str | Path") -> sqlite3.Connection:
    target = Path(path)
    key = str(target.resolve())
    conn = connect(target)
    if key not in _initialized:
        ensure_schema(conn)
        _initialized.add(key)
    return conn


def meta(conn: sqlite3.Connection) -> "dict[str, str]":
    return {row["key"]: row["value"] for row in conn.execute("SELECT key,value FROM rag_index_meta")}


def set_meta(conn: sqlite3.Connection, values: Mapping[str, Any]) -> None:
    with conn:
        for key, value in values.items():
            conn.execute(
                "INSERT INTO rag_index_meta(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )


def bump_index_revision(conn: sqlite3.Connection) -> str:
    current = int(meta(conn).get("index_revision", "0")) + 1
    set_meta(conn, {"index_revision": current})
    return str(current)


__all__ = [
    "BUSY_TIMEOUT_MS", "DEFAULT_META", "MODEL_ID", "MODEL_REVISION",
    "PIPELINE_VERSION", "SCHEMA_SQL", "SCHEMA_VERSION", "TABLE_NAMES",
    "VECTOR_DIMENSION", "bump_index_revision", "connect", "ensure_schema",
    "initialize", "meta", "now", "set_meta",
]
