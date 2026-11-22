"""本地文档 RAG：解析、切块、索引、检索与管理 API。"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import db
from app.core.config import load_settings
from app.identity import users
from app.main import app
from app.rag import concept_map, indexer, repository, schema
from app.rag.chunker import MAX_CHARS, chunk_blocks
from app.rag.parsers import ParseFailure, parse_file

PASSWORD = "pw-123456"


def _settings(tmp_path: Path):
    return replace(
        load_settings(),
        local_docs_dir=tmp_path / "docs",
        rag_index_path=tmp_path / "rag.sqlite",
        rag_manifests_dir=tmp_path / "manifests",
        rag_embedding_provider="hash",
        rag_worker_enabled=False,
    )


def _minimal_text_pdf(path: Path) -> None:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length 70 >>\nstream\nBT /F1 18 Tf 72 720 Td (Bayes theorem and conditional probability) Tj ET\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(body))
        body.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(body)
    body.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    body.extend(b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:]))
    body.extend(f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(bytes(body))


def test_schema_and_four_parsers(tmp_path: Path) -> None:
    conn = schema.initialize(tmp_path / "schema.sqlite")
    tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert set(schema.TABLE_NAMES) <= tables
    conn.close()

    pdf = tmp_path / "course.pdf"
    _minimal_text_pdf(pdf)
    assert "Bayes" in parse_file(pdf).blocks[0].text

    md = tmp_path / "notes.md"
    md.write_text("# 第3章 条件概率\n\n贝叶斯公式。\n", encoding="utf-8")
    assert parse_file(md).blocks[0].heading_path == ("第3章 条件概率",)

    txt = tmp_path / "old.txt"
    txt.write_bytes("全概率公式\n\n贝叶斯公式".encode("gb18030"))
    assert parse_file(txt).encoding == "gb18030"

    from docx import Document

    docx = tmp_path / "chapter.docx"
    document = Document()
    document.add_heading("第3章 条件概率", level=1)
    document.add_paragraph("贝叶斯公式描述后验概率。")
    document.save(docx)
    assert parse_file(docx).blocks[0].heading_path == ("第3章 条件概率",)


def test_legacy_index_rebuild_reuses_existing_job_without_collision(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "lesson.md").write_text(
        "---\n"
        "cite_id: course-legacy-001\n"
        "title: 贝叶斯公式\n"
        "chapter: 1\n"
        "license: TEST-ONLY\n"
        "source_url: https://example.com/lesson\n"
        "---\n\n"
        "贝叶斯公式描述后验概率。\n",
        encoding="utf-8",
    )
    settings = replace(_settings(tmp_path), corpus_dir=corpus)

    assert indexer.ensure_legacy_index(settings) == 1
    conn = repository.initialize(settings)
    version_id = conn.execute("SELECT version_id FROM rag_document_version").fetchone()["version_id"]
    conn.execute("DELETE FROM rag_document_version WHERE version_id=?", (version_id,))
    conn.commit()
    conn.close()

    assert indexer.ensure_legacy_index(settings) == 1
    conn = repository.initialize(settings)
    jobs = conn.execute("SELECT status, attempts FROM rag_job WHERE job_id LIKE 'job_legacy_%'").fetchall()
    conn.close()
    assert len(jobs) == 1
    assert jobs[0]["status"] == "succeeded"
    assert jobs[0]["attempts"] == 2


def test_structured_ocr_text_preserves_pages_and_heading_path(tmp_path: Path) -> None:
    markdown = tmp_path / "ocr.md"
    markdown.write_text(
        "# 第3章 条件概率\n\n<!-- page: 12 -->\n\n贝叶斯公式描述后验概率。\n",
        encoding="utf-8",
    )
    parsed_markdown = parse_file(markdown)
    assert parsed_markdown.blocks[0].heading_path == ("第3章 条件概率",)
    assert parsed_markdown.blocks[0].page_start == 12
    assert parsed_markdown.blocks[0].pdf_page_start == 12

    physical_markdown = tmp_path / "ocr-physical.md"
    physical_markdown.write_text(
        "# 第3章 条件概率\n\n<!-- pdf_page=43 printed=28 -->\n\n贝叶斯公式描述后验概率。\n",
        encoding="utf-8",
    )
    physical = parse_file(physical_markdown).blocks[0]
    assert physical.page_start == 28 and physical.pdf_page_start == 43

    structured = tmp_path / "ocr.json"
    structured.write_text(
        json.dumps({
            "title": "概率论与数理统计",
            "pages": [
                {"page": 12, "blocks": [{"kind": "heading", "level": 1, "text": "第3章 条件概率"}]},
                {"page": 13, "blocks": [
                    {"kind": "paragraph", "text": "贝叶斯公式描述后验概率。"},
                    {"kind": "formula", "text": "P(A|B)=P(B|A)P(A)/P(B)"},
                ]},
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    parsed_json = parse_file(structured)
    assert parsed_json.page_count == 13
    assert [block.page_start for block in parsed_json.blocks] == [13, 13]
    assert all(block.heading_path == ("第3章 条件概率",) for block in parsed_json.blocks)

    ocr_json = tmp_path / "pages.json"
    ocr_json.write_text(
        json.dumps([
            {"pdf_page": 10, "printed_page": None, "is_toc": True, "blocks": [{"type": "toc_line", "text": "目录噪声"}]},
            {"pdf_page": 43, "printed_page": 28, "is_toc": False, "blocks": [
                {"type": "heading", "level": 1, "text": "第3章 条件概率"},
                {"type": "paragraph", "text": "贝叶斯公式描述后验概率。"},
                {"type": "formula", "latex": "P(A|B)=P(B|A)P(A)/P(B)"},
                {"type": "table", "markdown": "| X | 0 | 1 |\n|---|---|---|\n| P | 1-p | p |"},
            ]},
            {"pdf_page": 45, "printed_page": None, "is_toc": False, "blocks": [{"type": "paragraph", "text": "章首页正文。"}]},
        ], ensure_ascii=False),
        encoding="utf-8",
    )
    ocr = parse_file(ocr_json)
    assert ocr.page_count == 45
    assert [block.page_start for block in ocr.blocks] == [28, 28, 28, 30]
    assert [block.pdf_page_start for block in ocr.blocks] == [43, 43, 43, 45]
    assert [block.kind for block in ocr.blocks] == ["paragraph", "formula", "table", "paragraph"]


def test_scanned_pdf_fails_explicitly(tmp_path: Path) -> None:
    from pypdf import PdfWriter

    pdf = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with pdf.open("wb") as handle:
        writer.write(handle)
    with pytest.raises(ParseFailure) as captured:
        parse_file(pdf)
    assert captured.value.code == "pdf_no_text"


def test_chunker_targets_bounded_context_and_keeps_tables() -> None:
    from app.rag.parsers import ParsedBlock

    blocks = [ParsedBlock("甲" * 650), ParsedBlock("乙" * 500)]
    chunks = chunk_blocks(blocks, content_hash="a" * 64, pipeline_tag="test")
    assert len(chunks) == 2
    assert all(len(chunk.body) <= MAX_CHARS for chunk in chunks)
    table = ParsedBlock("| 列 | 值 |\n|---|---|\n| 1 | 2 |", kind="table")
    assert len(chunk_blocks([table], content_hash="b" * 64, pipeline_tag="test")) == 1
    formula = ParsedBlock(r"P(B_i \mid A)=\frac{P(A\mid B_i)P(B_i)}{P(A)}", kind="formula")
    formula_chunk = chunk_blocks([formula], content_hash="c" * 64, pipeline_tag="test")[0]
    assert formula_chunk.body.startswith("$$") and formula_chunk.body.endswith("$$")


def test_scan_index_search_tracks_page_and_heading(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    markdown = tmp_path / "source" / "chapter.md"
    markdown.parent.mkdir()
    markdown.write_text("# 第3章 条件概率\n\n贝叶斯公式描述后验概率。\n", encoding="utf-8")
    conn = repository.initialize(settings)
    try:
        registered = repository.register_scan(
            conn, path=markdown, source_root="scan-test", content_hash="c" * 64,
            blob_rel_path="manual/chapter.md", mime_type="text/markdown", actor_id="tester",
            relative_path="chapter.md",
        )
    finally:
        conn.close()
    blob = settings.local_docs_dir / "manual" / "chapter.md"
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_text(markdown.read_text(encoding="utf-8"), encoding="utf-8")
    assert indexer.process_next(settings)
    conn = repository.initialize(settings)
    try:
        repository.publish(conn, registered["document_id"], registered["version_id"])
        repository.set_primary_source(conn, "local")
    finally:
        conn.close()
    from app.rag.search import search

    manifest = concept_map.build_concept_map(settings)
    bayes = manifest["concepts"]["kc_bayes_formula"]
    assert bayes["cite_ids"]
    assert "kc_bayes_formula" in concept_map.detect_concepts("贝叶斯公式", manifest)[0]

    result = search("贝叶斯公式", settings=settings)
    assert result["status"] == "ok"
    assert result["hits"][0]["heading_path"] == ["第3章 条件概率"]
    assert result["concepts"]["detected"] == ["kc_bayes_formula"]
    assert result["concepts"]["route_cite_ids"]


def test_admin_upload_publish_switch_and_download(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PROBCREW_DB_PATH", str(tmp_path / "api.sqlite"))
    monkeypatch.setenv("PROBCREW_RAG_INDEX_PATH", str(tmp_path / "rag.sqlite"))
    monkeypatch.setenv("PROBCREW_LOCAL_DOCS_DIR", str(tmp_path / "docs"))
    monkeypatch.setenv("PROBCREW_RAG_MANIFESTS_DIR", str(tmp_path / "manifests"))
    monkeypatch.setenv("PROBCREW_RAG_WORKER_ENABLED", "0")
    monkeypatch.setenv("PROBCREW_RAG_EMBEDDING_PROVIDER", "hash")
    conn = db.initialize()
    try:
        users.create_user(conn, username="adminrag", password=PASSWORD, display_name="教师", role="admin", created_by="cli")
    finally:
        conn.close()
    with TestClient(app) as client:
        token = client.post("/api/auth/login", json={"username": "adminrag", "password": PASSWORD}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        upload = client.post(
            "/api/admin/rag/documents",
            data={"rights_confirmed": "true"},
            files={"files": ("chapter.md", "# 第3章 条件概率\n\n贝叶斯公式描述后验概率。".encode(), "text/markdown")},
            headers=headers,
        )
        assert upload.status_code == 200, upload.text
        item = upload.json()["items"][0]
        settings = load_settings()
        assert indexer.process_next(settings)
        published = client.patch(
            f"/api/admin/rag/documents/{item['document_id']}",
            json={"version_id": item["version_id"], "published": True}, headers=headers,
        )
        assert published.status_code == 200, published.text
        switched = client.post("/api/admin/rag/primary-source", json={"source": "local"}, headers=headers)
        assert switched.status_code == 200, switched.text
        found = client.get("/api/knowledge/search", params={"query": "贝叶斯公式"}, headers=headers)
        assert found.status_code == 200 and found.json()["status"] == "ok"
        hit = found.json()["hits"][0]
        download = client.get(hit["open_url"], headers=headers)
        assert download.status_code == 200 and "贝叶斯" in download.content.decode()


def test_same_hash_skips_reindex_and_failed_pdf_is_visible(tmp_path: Path) -> None:
    from app.rag import blobstore
    from pypdf import PdfWriter

    settings = _settings(tmp_path)
    source = tmp_path / "same.md"
    source.write_text("# 第1章 样本空间\n\n事件与概率。", encoding="utf-8")
    digest = blobstore.file_sha256(source)
    relative = blobstore.blob_relative_path(digest, source.name)
    blobstore.hardlink_or_copy(source, settings.local_docs_dir / relative)
    conn = repository.initialize(settings)
    try:
        first = repository.register_scan(
            conn, path=source, source_root="scan-test", content_hash=digest,
            blob_rel_path=relative, mime_type="text/markdown", actor_id="tester",
            relative_path="same.md",
        )
        assert indexer.process_next(settings)
        second = repository.register_scan(
            conn, path=source, source_root="scan-test", content_hash=digest,
            blob_rel_path=relative, mime_type="text/markdown", actor_id="tester",
            relative_path="same.md",
        )
    finally:
        conn.close()
    assert second["duplicate"] is True and second["job_id"] is None
    assert second["version_id"] == first["version_id"]

    pdf = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with pdf.open("wb") as handle:
        writer.write(handle)
    pdf_hash = blobstore.file_sha256(pdf)
    pdf_relative = blobstore.blob_relative_path(pdf_hash, pdf.name)
    blobstore.hardlink_or_copy(pdf, settings.local_docs_dir / pdf_relative)
    conn = repository.initialize(settings)
    try:
        failed = repository.register_scan(
            conn, path=pdf, source_root="scan-test", content_hash=pdf_hash,
            blob_rel_path=pdf_relative, mime_type="application/pdf", actor_id="tester",
            relative_path="scan.pdf",
        )
    finally:
        conn.close()
    assert indexer.process_next(settings)
    conn = repository.initialize(settings)
    try:
        row = repository.document(conn, failed["document_id"])
        version = repository.version(conn, failed["version_id"])
    finally:
        conn.close()
    assert row["status"] == "failed" and row["error_code"] == "pdf_no_text"
    assert version["status"] == "failed"


def test_failed_new_version_keeps_published_version_searchable(tmp_path: Path) -> None:
    from app.rag import blobstore
    from app.rag.search import search

    settings = _settings(tmp_path)
    source = tmp_path / "course.md"
    source.write_text("# 第3章 条件概率\n\n<!-- page: 25 -->\n\n贝叶斯公式描述后验概率。", encoding="utf-8")
    digest = blobstore.file_sha256(source)
    relative = blobstore.blob_relative_path(digest, source.name)
    blobstore.hardlink_or_copy(source, settings.local_docs_dir / relative)
    conn = repository.initialize(settings)
    try:
        old = repository.register_scan(
            conn, path=source, source_root="scan-test", content_hash=digest,
            blob_rel_path=relative, mime_type="text/markdown", actor_id="tester",
            relative_path="course.md",
        )
    finally:
        conn.close()
    assert indexer.process_next(settings)
    conn = repository.initialize(settings)
    try:
        repository.publish(conn, old["document_id"], old["version_id"])
        repository.set_primary_source(conn, "local")
    finally:
        conn.close()

    failed_source = tmp_path / "failed.md"
    failed_source.write_text("   ", encoding="utf-8")
    failed_hash = blobstore.file_sha256(failed_source)
    failed_relative = blobstore.blob_relative_path(failed_hash, "course.md")
    blobstore.hardlink_or_copy(failed_source, settings.local_docs_dir / failed_relative)
    conn = repository.initialize(settings)
    try:
        repository.register_upload(
            conn, filename="course.md", content_hash=failed_hash, blob_rel_path=failed_relative,
            file_size=3, mime_type="text/markdown", actor_id="tester", source_root="scan-test",
            relative_path="course.md",
        )
    finally:
        conn.close()
    assert indexer.process_next(settings)
    result = search("贝叶斯公式", settings=settings)
    assert result["status"] == "ok" and result["hits"][0]["version_id"] == old["version_id"]


def test_local_eval_inventory_and_metrics(tmp_path: Path, monkeypatch) -> None:
    from app.rag import blobstore
    from app.rag.search import inventory, search

    settings = _settings(tmp_path)
    source = tmp_path / "course.md"
    source.write_text("# 第3章 条件概率\n\n<!-- page: 25 -->\n\n贝叶斯公式描述后验概率。", encoding="utf-8")
    digest = blobstore.file_sha256(source)
    relative = blobstore.blob_relative_path(digest, source.name)
    blobstore.hardlink_or_copy(source, settings.local_docs_dir / relative)
    conn = repository.initialize(settings)
    try:
        item = repository.register_scan(
            conn, path=source, source_root="test", content_hash=digest,
            blob_rel_path=relative, mime_type="text/markdown", actor_id="tester",
            relative_path="course.md",
        )
    finally:
        conn.close()
    assert indexer.process_next(settings)
    conn = repository.initialize(settings)
    try:
        repository.publish(conn, item["document_id"], item["version_id"])
    finally:
        conn.close()
    items = inventory(source="local", settings=settings)
    gold = items[0]["cite_id"]
    assert search("贝叶斯公式", source="local", settings=settings)["hits"][0]["cite_id"] == gold
    assert search("傅里叶变换", source="local", settings=settings)["status"] == "empty"
    assert search("随机变量的方差计算公式", source="local", settings=settings)["status"] == "empty"
    assert search("假设检验中p值的定义", source="local", settings=settings)["status"] == "empty"
    monkeypatch.setattr("app.rag.search._dense", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("adaptive 不应在 BM25 无证据时调用神经检索")))
    assert search("傅里叶变换", source="local", settings=settings, mode="adaptive")["status"] == "empty"

    from scripts.eval_local_rag import _gate, _resolve_gold, evaluate

    monkeypatch.setenv("PROBCREW_RAG_INDEX_PATH", str(settings.rag_index_path))
    monkeypatch.setenv("PROBCREW_LOCAL_DOCS_DIR", str(settings.local_docs_dir))
    monkeypatch.setenv("PROBCREW_RAG_MANIFESTS_DIR", str(settings.rag_manifests_dir))
    monkeypatch.setenv("PROBCREW_RAG_EMBEDDING_PROVIDER", "hash")
    report = evaluate(
        [
            {"case_id": "a1", "query": "贝叶斯公式", "answerable": True, "gold_cite_ids": [gold]},
            {"case_id": "u1", "query": "傅里叶变换", "answerable": False, "gold_cite_ids": []},
        ],
        suite="test", source="local", mode="adaptive", limit=10,
    )
    assert report["summary"]["recall_at_5"] == 1.0
    assert report["summary"]["unanswerable_accuracy"] == 1.0
    assert _gate(report["summary"], min_cases=2)
    page = items[0]["page_start"]
    resolved = _resolve_gold(
        {"gold_cite_ids": [], "gold_page_ranges": [[page, page]], "gold_heading_contains": []},
        items,
    )
    assert gold in resolved


def test_coverage_report_chapter_helpers() -> None:
    from scripts.rag_coverage_report import _chunk_chapter, _toc_report

    assert _chunk_chapter({"heading_path": ["第二章 随机变量及其分布", "§1 随机变量"]}) == 2
    chunks = [{"searchable": "第二章随机变量及其分布§1随机变量正文"}]
    report = _toc_report([{"title": "§1 随机变量", "page": 30, "level": "section"}], chunks)
    assert report["covered"] == 1 and report["coverage"] == 1.0
