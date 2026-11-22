"""在线 SQLite 检索：BM25 posting + Dense BLOB + RRF。"""
from __future__ import annotations

import json
import math
import sqlite3
import struct
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

from app.core.config import Settings, load_settings
from app.rag import concept_map, repository, schema
from app.rag.text import tokenize
from app.tools import embedding, retrieval

_BM25_K1 = 1.2
_BM25_B = 0.75
_RRF_K = 60
_DENSE_WEIGHT = 0.20
_NOTE_BOOST = 1.15
_CONTENT_DIR = Path(__file__).resolve().parents[3] / "content"


@lru_cache(maxsize=1)
def _curriculum_concepts() -> "tuple[str, ...]":
    names: "set[str]" = set()
    for filename in ("dag.json", "formula.json"):
        try:
            document = json.loads((_CONTENT_DIR / filename).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for item in document.get("items", []):
            name = str(item.get("name") or "").strip()
            if len(name) >= 2:
                names.add(name)
    return tuple(sorted(names, key=len, reverse=True))


def _missing_requested_concepts(query: str, chunks: Sequence["dict[str, Any]"]) -> "list[str]":
    flattened = "".join(retrieval.clean_query(query).split()).lower()
    requested = [
        concept for concept in _curriculum_concepts()
        if concept.lower() in flattened
        or (len(concept) >= 4 and concept.lower()[:4] in flattened)
    ]
    if not requested:
        return []
    missing: "list[str]" = []
    for concept in requested:
        lowered = concept.lower()
        stem = lowered[:4] if len(lowered) >= 4 else lowered
        found = any(
            lowered in (" ".join(chunk.get("heading_path") or []) + str(chunk.get("body") or "")).lower()
            or stem in (" ".join(chunk.get("heading_path") or []) + str(chunk.get("body") or "")).lower()
            for chunk in chunks
        )
        if not found:
            missing.append(concept)
    return missing


def _scopes(source: str) -> "tuple[str, ...]":
    if source == "hybrid":
        return ("legacy", "local")
    return (source,)


def _published_rows(conn: sqlite3.Connection, source: str) -> "list[dict[str, Any]]":
    scopes = _scopes(source)
    marks = ",".join("?" for _ in scopes)
    rows = conn.execute(
        "SELECT c.*,v.content_hash,v.metadata_json,d.document_id,d.source_scope,d.relative_path "
        "FROM rag_chunk c JOIN rag_document_version v ON v.version_id=c.version_id "
        "JOIN rag_document d ON d.published_version_id=c.version_id AND d.status!='deleted' "
        f"WHERE d.source_scope IN ({marks}) ORDER BY c.cite_id",
        scopes,
    )
    result: "list[dict[str, Any]]" = []
    for row in rows:
        item = dict(row)
        chunk_heading = item.get("heading_path")
        metadata = json.loads(item.pop("metadata_json") or "{}")
        item.update(metadata)
        item["heading_path"] = (
            json.loads(chunk_heading) if isinstance(chunk_heading, str) and chunk_heading
            else chunk_heading if isinstance(chunk_heading, list)
            else []
        )
        result.append(item)
    return result


@lru_cache(maxsize=12)
def _published_cached(index_path: str, revision: str, source: str) -> "tuple[dict[str, Any], ...]":
    del revision  # 只作为索引版本缓存键；变更发布或重建时自动换键。
    conn = schema.initialize(index_path)
    try:
        return tuple(_published_rows(conn, source))
    finally:
        conn.close()


def _published(conn: sqlite3.Connection, settings: Settings, source: str) -> "list[dict[str, Any]]":
    revision = schema.meta(conn).get("index_revision", "0")
    return list(_published_cached(str(settings.rag_index_path.resolve()), revision, source))


def _bm25(
    conn: sqlite3.Connection,
    chunks: Sequence["dict[str, Any]"],
    query: str,
    query_terms: Sequence[str],
) -> "list[tuple[float, dict[str, Any]]]":
    if not chunks or not query_terms:
        return []
    by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    average = sum(max(1, int(chunk["token_count"])) for chunk in chunks) / len(chunks)
    matched: "dict[str, set[str]]" = {}
    scores: "dict[str, float]" = {}
    wanted = tuple(dict.fromkeys(query_terms))
    phrase = "".join(retrieval.clean_query(query).replace("的", "").split()).lower()
    marks = ",".join("?" for _ in wanted)
    rows = conn.execute(
        f"SELECT term,chunk_id,tf FROM rag_posting WHERE term IN ({marks})", wanted
    )
    chunk_terms: "dict[str, dict[str, int]]" = {}
    for row in rows:
        if row["chunk_id"] in by_id:
            chunk_terms.setdefault(row["chunk_id"], {})[row["term"]] = int(row["tf"])
    for term in wanted:
        posting = [(chunk_id, counts[term]) for chunk_id, counts in chunk_terms.items() if term in counts]
        seen = len(posting)
        if not seen:
            continue
        inverse = math.log(1 + (len(chunks) - seen + 0.5) / (seen + 0.5))
        for chunk_id, frequency in posting:
            chunk = by_id[chunk_id]
            length = max(1, int(chunk["token_count"]))
            denominator = frequency + _BM25_K1 * (1 - _BM25_B + _BM25_B * length / average)
            scores[chunk_id] = scores.get(chunk_id, 0.0) + inverse * frequency * (_BM25_K1 + 1) / denominator
            matched.setdefault(chunk_id, set()).add(term)
    ranked: "list[tuple[float, dict[str, Any]]]" = []
    for chunk_id, score in scores.items():
        coverage = len(matched[chunk_id]) / len(wanted)
        if coverage < retrieval.MIN_QUERY_COVERAGE:
            continue
        chunk = by_id[chunk_id]
        if chunk.get("source_kind") == "note":
            score *= _NOTE_BOOST
        heading_text = " ".join(str(value) for value in chunk.get("heading_path", []))
        heading_flat = "".join(heading_text.split()).lower()
        section_flat = str((chunk.get("heading_path") or [""])[-1]).replace(" ", "").lower()
        heading_terms = set(tokenize(heading_text))
        heading_coverage = len(set(wanted) & heading_terms) / len(wanted)
        score *= 1.0 + 1.2 * heading_coverage
        if phrase and phrase in heading_flat:
            score += 2.0
        if phrase and phrase in section_flat:
            score += 8.0 * len(phrase) / max(1, len(section_flat))
        ranked.append((score, chunk))
    ranked.sort(key=lambda item: (-item[0], item[1]["cite_id"]))
    return ranked[:retrieval.CANDIDATE_LIMIT]


def _unpack(blob: bytes) -> "tuple[float, ...]":
    size = len(blob) // 4
    return struct.unpack(f"<{size}f", blob)


def _dense(
    conn: sqlite3.Connection,
    chunks: Sequence["dict[str, Any]"],
    query: str,
    query_terms: Sequence[str],
    provider: str,
) -> "list[tuple[float, dict[str, Any]]]":
    if not chunks:
        return []
    query_vector = embedding.embed_texts((retrieval.clean_query(query),), provider=provider, query=True)[0]
    vectors = {
        row["chunk_id"]: _unpack(row["vector"])
        for row in conn.execute("SELECT chunk_id,vector FROM rag_vector")
        if row["chunk_id"] in {chunk["chunk_id"] for chunk in chunks}
    }
    matched: "dict[str, set[str]]" = {}
    wanted = tuple(dict.fromkeys(query_terms))
    if provider != embedding.NEURAL_PROVIDER and wanted:
        marks = ",".join("?" for _ in wanted)
        for row in conn.execute(f"SELECT chunk_id,term FROM rag_posting WHERE term IN ({marks})", wanted):
            matched.setdefault(row["chunk_id"], set()).add(row["term"])
    ranked: "list[tuple[float, dict[str, Any]]]" = []
    for chunk in chunks:
        vector = vectors.get(chunk["chunk_id"])
        if vector is None or len(vector) != len(query_vector):
            continue
        score = sum(a * b for a, b in zip(query_vector, vector))
        if provider != embedding.NEURAL_PROVIDER and score <= 0:
            continue
        if provider != embedding.NEURAL_PROVIDER and len(matched.get(chunk["chunk_id"], set())) / len(wanted) < retrieval.MIN_QUERY_COVERAGE:
            continue
        if provider == embedding.NEURAL_PROVIDER and score < retrieval.NEURAL_MIN_SCORE:
            continue
        if chunk.get("source_kind") == "note":
            score *= _NOTE_BOOST
        ranked.append((score, chunk))
    ranked.sort(key=lambda item: (-item[0], item[1]["cite_id"]))
    return ranked[:retrieval.CANDIDATE_LIMIT]


def _rrf(
    bm25: Sequence["tuple[float, dict[str, Any]]"],
    dense: Sequence["tuple[float, dict[str, Any]]"],
    limit: int,
) -> "list[tuple[float, dict[str, Any]]]":
    scores: "dict[str, float]" = {}
    chunks: "dict[str, dict[str, Any]]" = {}
    for ranked, weight in ((bm25, 1 - _DENSE_WEIGHT), (dense, _DENSE_WEIGHT)):
        for position, (_, chunk) in enumerate(ranked, 1):
            chunks[chunk["cite_id"]] = chunk
            scores[chunk["cite_id"]] = scores.get(chunk["cite_id"], 0.0) + weight / (_RRF_K + position)
    fused = [(scores[cite_id], chunk) for cite_id, chunk in chunks.items()]
    fused.sort(key=lambda item: (-item[0], item[1]["cite_id"]))
    return fused[:limit]


def _snippet(body: str, terms: Sequence[str]) -> str:
    wanted = set(terms)
    fallback = ""
    for line in body.splitlines():
        text = " ".join(line.split())
        if not text or text in {"$", "$$"}:
            continue
        if not fallback:
            fallback = text
        if wanted & set(tokenize(text)):
            return text[:120]
    return fallback[:120]


def _hit(score: float, chunk: "dict[str, Any]", terms: Sequence[str]) -> "dict[str, Any]":
    document_id = chunk["document_id"]
    version_id = chunk["version_id"]
    return {
        "cite_id": chunk["cite_id"],
        "title": chunk.get("title") or Path(chunk["relative_path"]).name,
        "chapter": int(chunk.get("chapter") or 0),
        "section": chunk.get("section") or chunk["cite_id"],
        "source_kind": chunk.get("source_kind") or "document",
        "license": chunk.get("license") or "local-authorized",
        "source_url": chunk.get("source_url"),
        "source_path": chunk.get("source_path") or chunk["relative_path"],
        "source_rev": chunk.get("source_rev") or chunk["content_hash"][:12],
        "document_id": document_id,
        "version_id": version_id,
        "content_hash": chunk["content_hash"],
        "page_start": chunk.get("page_start"),
        "page_end": chunk.get("page_end"),
        "pdf_page_start": chunk.get("pdf_page_start"),
        "pdf_page_end": chunk.get("pdf_page_end"),
        "heading_path": chunk.get("heading_path") or [],
        "open_url": f"/api/knowledge/documents/{document_id}/versions/{version_id}/file",
        "score": round(score, 6),
        "snippet": _snippet(chunk["body"], terms),
        "excerpt": chunk["body"][:1200],
        "content": chunk["body"][:5000],
    }


def search(
    query: str,
    *,
    limit: int = 5,
    mode: str = "adaptive",
    source: "str | None" = None,
    settings: "Settings | None" = None,
) -> "dict[str, Any]":
    resolved = load_settings() if settings is None else settings
    terms = tokenize(retrieval.rewrite_query(query))
    if not terms:
        return {"status": "empty", "mode": mode, "provider": resolved.rag_embedding_provider, "hits": []}
    conn = repository.initialize(resolved)
    conn.commit()
    try:
        provider = schema.meta(conn).get("provider", resolved.rag_embedding_provider)
        revision = schema.meta(conn).get("index_revision", "0")
        if provider not in embedding.PROVIDERS:
            provider = resolved.rag_embedding_provider
        selected_source = source or repository.primary_source(conn, resolved.rag_source)
        if selected_source not in repository.PRIMARY_SOURCES:
            raise ValueError("未知检索来源")
        chunks = _published(conn, resolved, selected_source)
        if not chunks:
            return {"status": "unavailable", "mode": mode, "provider": resolved.rag_embedding_provider, "hits": []}
        if _missing_requested_concepts(query, chunks):
            return {"status": "empty", "mode": mode, "provider": resolved.rag_embedding_provider, "hits": []}
        bm25 = _bm25(conn, chunks, query, terms)
        if mode == "bm25":
            ranked = bm25
        elif mode == "dense":
            ranked = _dense(conn, chunks, query, terms, provider)
        elif mode == "adaptive":
            # 生产默认必须由词法证据先放行；纯神经相似度会把教材外数学问题映射到无关公式。
            ranked, concept_info = concept_map.route(
                bm25, query, chunks, concept_map.load_concept_map(resolved, revision)
            )
        elif mode == "hybrid":
            dense = _dense(conn, chunks, query, terms, provider)
            if not bm25:
                dense = []
            elif provider != embedding.NEURAL_PROVIDER:
                allowed = {chunk["cite_id"] for _, chunk in bm25}
                dense = [item for item in dense if item[1]["cite_id"] in allowed]
            ranked = _rrf(bm25, dense, limit)
        else:
            raise ValueError("未知检索模式")
        hits = [_hit(score, chunk, terms) for score, chunk in ranked[:limit]]
        return {
            "status": "ok" if hits else "empty",
            "mode": mode,
            "provider": provider,
            "hits": hits,
            "concepts": concept_info if mode == "adaptive" else {"detected": [], "dependencies": [], "route_cite_ids": [], "unmapped": []},
        }
    finally:
        conn.close()


def selected(cite_ids: Sequence[str], *, settings: "Settings | None" = None) -> "list[dict[str, Any]]":
    resolved = load_settings() if settings is None else settings
    conn = repository.initialize(resolved)
    conn.commit()
    try:
        source = repository.primary_source(conn, resolved.rag_source)
        chunks = {chunk["cite_id"]: chunk for chunk in _published(conn, resolved, source)}
    finally:
        conn.close()
    return [_hit(1.0, chunks[cite_id], ()) for cite_id in cite_ids if cite_id in chunks]


def inventory(*, source: str = "local", settings: "Settings | None" = None) -> "list[dict[str, Any]]":
    """列出某来源的已发布 chunk，供人工构建 local 金标集。"""
    if source not in repository.PRIMARY_SOURCES:
        raise ValueError("未知检索来源")
    resolved = load_settings() if settings is None else settings
    conn = repository.initialize(resolved)
    conn.commit()
    try:
        chunks = _published(conn, resolved, source)
    finally:
        conn.close()
    return [
        {
            "cite_id": chunk["cite_id"],
            "document_id": chunk["document_id"],
            "title": chunk.get("title") or Path(chunk["relative_path"]).name,
            "page_start": chunk.get("page_start"),
            "page_end": chunk.get("page_end"),
            "pdf_page_start": chunk.get("pdf_page_start"),
            "pdf_page_end": chunk.get("pdf_page_end"),
            "heading_path": chunk.get("heading_path") or [],
            "snippet": " ".join(chunk["body"].split())[:160],
        }
        for chunk in chunks
    ]


__all__ = ["inventory", "search", "selected"]
