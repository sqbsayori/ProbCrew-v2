"""PDF / DOCX / Markdown / TXT / 结构化 JSON 统一解析。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

ALLOWED_EXTENSIONS = frozenset({".pdf", ".docx", ".md", ".markdown", ".txt", ".json"})
MAX_EXTRACTED_TEXT = 20 * 1024 * 1024
PARSER_VERSION = "parser-v2"
_BLANK = re.compile(r"\n\s*\n+")
_PAGE_MARKER = re.compile(r"^\s*(?:<!--\s*page\s*:\s*(\d+)\s*-->|\[\[PAGE\s*:\s*(\d+)\]\])$", re.IGNORECASE)
_PDF_PAGE_MARKER = re.compile(r"^\s*<!--\s*pdf_page=(\d+)\s+printed=(None|\d+)\s*-->\s*$", re.IGNORECASE)


class ParseFailure(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ParsedBlock:
    text: str
    heading_path: "tuple[str, ...]" = ()
    page_start: "int | None" = None
    page_end: "int | None" = None
    pdf_page_start: "int | None" = None
    pdf_page_end: "int | None" = None
    paragraph_start: "int | None" = None
    paragraph_end: "int | None" = None
    kind: str = "paragraph"


@dataclass(frozen=True)
class ParseResult:
    blocks: "tuple[ParsedBlock, ...]"
    parser_version: str = PARSER_VERSION
    encoding: "str | None" = None
    page_count: "int | None" = None
    mime_type: str = "application/octet-stream"
    warnings: "tuple[str, ...]" = field(default_factory=tuple)


def _clean(text: str) -> str:
    return "\n".join(" ".join(line.split()) for line in text.replace("\x00", " ").splitlines()).strip()


def _paragraph_blocks(text: str, *, page: "int | None" = None, pdf_page: "int | None" = None) -> "list[ParsedBlock]":
    parts = [_clean(part) for part in _BLANK.split(text) if _clean(part)]
    return [
        ParsedBlock(part, page_start=page, page_end=page, pdf_page_start=pdf_page, pdf_page_end=pdf_page)
        for part in parts
    ]


def parse_pdf(path: Path) -> ParseResult:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ParseFailure("parser_dependency_missing", "缺少 pypdf") from exc
    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ParseFailure("pdf_parse_failed", "PDF 无法读取") from exc
    blocks: "list[ParsedBlock]" = []
    total = 0
    for page_number, page in enumerate(reader.pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            text = ""
        text = _clean(text)
        if not text:
            continue
        total += len(text)
        if total > MAX_EXTRACTED_TEXT:
            raise ParseFailure("extracted_text_too_large", "PDF 提取文本超过 20MB")
        for block in _paragraph_blocks(text, page=page_number, pdf_page=page_number):
            blocks.append(block)
    if not blocks:
        raise ParseFailure("pdf_no_text", "PDF 无可提取文字层；首版不做 OCR")
    return ParseResult(tuple(blocks), page_count=len(reader.pages), mime_type="application/pdf")


def _heading_level(style_name: str) -> "int | None":
    match = re.search(r"(\d+)$", style_name or "")
    if not match:
        return None
    lowered = style_name.lower()
    if lowered.startswith("heading") or style_name.startswith("标题"):
        return max(1, min(9, int(match.group(1))))
    return None


def parse_docx(path: Path) -> ParseResult:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover
        raise ParseFailure("parser_dependency_missing", "缺少 python-docx") from exc
    try:
        document = Document(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ParseFailure("docx_parse_failed", "DOCX 无法读取") from exc
    stack: "list[tuple[int, str]]" = []
    blocks: "list[ParsedBlock]" = []
    paragraph_index = 0
    table_index = 0
    for item in document.iter_inner_content():
        if hasattr(item, "style") and hasattr(item, "text"):
            text = _clean(item.text)
            paragraph_index += 1
            if not text:
                continue
            level = _heading_level(getattr(item.style, "name", ""))
            if level is not None:
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, text))
                continue
            blocks.append(ParsedBlock(
                text,
                heading_path=tuple(value for _, value in stack),
                paragraph_start=paragraph_index,
                paragraph_end=paragraph_index,
                kind="paragraph",
            ))
        else:
            table_index += 1
            rows: "list[str]" = []
            for row in item.rows:
                cells = [_clean(cell.text) for cell in row.cells]
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                blocks.append(ParsedBlock(
                    "\n".join(rows),
                    heading_path=tuple(value for _, value in stack),
                    paragraph_start=paragraph_index,
                    paragraph_end=paragraph_index,
                    kind=f"table:{table_index}",
                ))
    if not blocks:
        raise ParseFailure("docx_no_text", "DOCX 无可提取正文")
    return ParseResult(tuple(blocks), mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def parse_markdown(path: Path) -> ParseResult:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ParseFailure("unsupported_encoding", "Markdown 不是 UTF-8") from exc
    lines = text.replace("\x00", " ").splitlines()
    stack: "list[tuple[int, str]]" = []
    blocks: "list[ParsedBlock]" = []
    paragraph: "list[str]" = []
    paragraph_index = 0
    current_page: "int | None" = None
    current_pdf_page: "int | None" = None

    def flush() -> None:
        nonlocal paragraph, paragraph_index
        joined = _clean("\n".join(paragraph))
        if joined:
            paragraph_index += 1
            blocks.append(ParsedBlock(
                joined, heading_path=tuple(v for _, v in stack),
                page_start=current_page, page_end=current_page,
                pdf_page_start=current_pdf_page, pdf_page_end=current_pdf_page,
                paragraph_start=paragraph_index, paragraph_end=paragraph_index,
            ))
        paragraph = []

    index = 0
    while index < len(lines):
        line = lines[index]
        page_marker = _PAGE_MARKER.match(line)
        if page_marker:
            flush()
            current_page = int(next(value for value in page_marker.groups() if value))
            current_pdf_page = current_page
            index += 1
            continue
        pdf_page_marker = _PDF_PAGE_MARKER.match(line)
        if pdf_page_marker:
            flush()
            current_pdf_page = int(pdf_page_marker.group(1))
            printed = pdf_page_marker.group(2)
            current_page = current_pdf_page if printed.lower() == "none" else int(printed)
            index += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
        if heading:
            flush()
            level = len(heading.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading.group(2).strip()))
            index += 1
            continue
        if line.strip().startswith("```"):
            flush()
            fence = line.strip()[:3]
            code = [line]
            index += 1
            while index < len(lines):
                code.append(lines[index])
                if lines[index].strip().startswith(fence):
                    break
                index += 1
            paragraph_index += 1
            blocks.append(ParsedBlock(
                _clean("\n".join(code)), heading_path=tuple(v for _, v in stack),
                page_start=current_page, page_end=current_page,
                pdf_page_start=current_pdf_page, pdf_page_end=current_pdf_page,
                paragraph_start=paragraph_index, paragraph_end=paragraph_index, kind="code",
            ))
            index += 1
            continue
        if line.strip().startswith("|") and index + 1 < len(lines) and re.match(r"^\s*\|?[\s:|-]+\|", lines[index + 1]):
            flush()
            table = [line, lines[index + 1]]
            index += 2
            while index < len(lines) and lines[index].strip().startswith("|"):
                table.append(lines[index])
                index += 1
            paragraph_index += 1
            blocks.append(ParsedBlock(
                _clean("\n".join(table)), heading_path=tuple(v for _, v in stack),
                page_start=current_page, page_end=current_page,
                pdf_page_start=current_pdf_page, pdf_page_end=current_pdf_page,
                paragraph_start=paragraph_index, paragraph_end=paragraph_index, kind="table",
            ))
            continue
        if not line.strip():
            flush()
        else:
            paragraph.append(line)
        index += 1
    flush()
    if not blocks:
        raise ParseFailure("markdown_no_text", "Markdown 无可提取正文")
    return ParseResult(tuple(blocks), encoding="utf-8", mime_type="text/markdown")


def parse_structured_json(path: Path) -> ParseResult:
    """解析 OCR 结构化文本：``pages[].blocks[]``，保留页码与标题层级。"""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        raise ParseFailure("unsupported_encoding", "结构化 JSON 不是 UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise ParseFailure("structured_json_invalid", "结构化 JSON 无法解析") from exc
    pages = document if isinstance(document, list) else document.get("pages") if isinstance(document, dict) else None
    if not isinstance(pages, list):
        raise ParseFailure("structured_json_invalid", "结构化 JSON 缺少 pages 数组")
    offsets = [
        page.get("pdf_page", page.get("page")) - page["printed_page"]
        for page in pages
        if isinstance(page, dict)
        and isinstance(page.get("pdf_page", page.get("page")), int)
        and isinstance(page.get("printed_page"), int)
        and not isinstance(page.get("printed_page"), bool)
    ]
    page_offset = max(set(offsets), key=offsets.count) if offsets else None
    stack: "list[tuple[int, str]]" = []
    blocks: "list[ParsedBlock]" = []
    paragraph_index = 0
    total = 0
    for page_item in pages:
        if not isinstance(page_item, dict):
            raise ParseFailure("structured_json_invalid", "pages 项必须是对象")
        physical_page = page_item.get("pdf_page", page_item.get("page"))
        if not isinstance(physical_page, int) or isinstance(physical_page, bool):
            raise ParseFailure("structured_json_invalid", "每页必须包含整数 pdf_page 或 page")
        if physical_page < 1:
            raise ParseFailure("structured_json_invalid", "页码范围从 1 开始")
        if page_item.get("is_toc"):
            continue
        printed_page = page_item.get("printed_page")
        if not isinstance(printed_page, int) or isinstance(printed_page, bool):
            inferred = physical_page - page_offset if page_offset is not None else None
            printed_page = inferred if inferred is not None and inferred >= 1 else None
            if printed_page is None and page_offset is not None:
                continue
        citation_page = printed_page if printed_page is not None else physical_page
        page_blocks = page_item.get("blocks")
        if not isinstance(page_blocks, list):
            raise ParseFailure("structured_json_invalid", "每页必须包含 blocks 数组")
        for raw in page_blocks:
            if not isinstance(raw, dict):
                raise ParseFailure("structured_json_invalid", "block 必须是对象")
            raw_kind = str(raw.get("kind") or raw.get("type") or "paragraph")
            source_text = raw.get("text")
            if not isinstance(source_text, str):
                source_text = raw.get("markdown") if raw_kind == "table" else raw.get("latex")
            if not isinstance(source_text, str):
                continue
            text = _clean(source_text)
            if not text:
                continue
            total += len(text)
            if total > MAX_EXTRACTED_TEXT:
                raise ParseFailure("extracted_text_too_large", "结构化 JSON 提取文本超过 20MB")
            if raw_kind in {"toc_line", "figure"}:
                raw_kind = "paragraph"
            kind = raw_kind
            if kind == "heading":
                level = raw.get("level", 1)
                if not isinstance(level, int) or not 1 <= level <= 9:
                    raise ParseFailure("structured_json_invalid", "heading.level 必须为 1–9")
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, text))
                continue
            if kind not in {"paragraph", "table", "formula", "code"}:
                raise ParseFailure("structured_json_invalid", f"未知 block kind：{kind}")
            paragraph_index += 1
            blocks.append(ParsedBlock(
                text, heading_path=tuple(value for _, value in stack), page_start=citation_page,
                page_end=citation_page, pdf_page_start=physical_page, pdf_page_end=physical_page,
                paragraph_start=paragraph_index, paragraph_end=paragraph_index, kind=kind,
            ))
    if not blocks:
        raise ParseFailure("structured_json_no_text", "结构化 JSON 无可索引正文")
    physical_pages = [
        page.get("pdf_page", page.get("page")) for page in pages
        if isinstance(page, dict) and isinstance(page.get("pdf_page", page.get("page")), int)
    ]
    return ParseResult(tuple(blocks), encoding="utf-8", page_count=max(physical_pages), mime_type="application/json")


def parse_text(path: Path) -> ParseResult:
    raw = path.read_bytes()
    encoding = "utf-8"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            encoding = "gb18030"
            text = raw.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise ParseFailure("unsupported_encoding", "TXT 既不是 UTF-8 也不是 GB18030") from exc
    blocks = tuple(_paragraph_blocks(text))
    if not blocks:
        raise ParseFailure("txt_no_text", "TXT 无可提取正文")
    return ParseResult(blocks, encoding=encoding, mime_type="text/plain")


def parse_file(path: Path) -> ParseResult:
    suffix = path.suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ParseFailure("unsupported_extension", f"不支持的文件类型：{suffix or '无扩展名'}")
    if suffix == ".pdf":
        return parse_pdf(path)
    if suffix == ".docx":
        return parse_docx(path)
    if suffix in {".md", ".markdown"}:
        return parse_markdown(path)
    if suffix == ".json":
        return parse_structured_json(path)
    return parse_text(path)


__all__ = [
    "ALLOWED_EXTENSIONS", "MAX_EXTRACTED_TEXT", "PARSER_VERSION", "ParseFailure",
    "ParseResult", "ParsedBlock", "parse_docx", "parse_file", "parse_markdown",
    "parse_pdf", "parse_structured_json", "parse_text",
]
