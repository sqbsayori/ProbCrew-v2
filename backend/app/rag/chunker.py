"""将解析块组合为稳定、可引用的 RAG chunk。"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Iterable

from app.rag.parsers import ParsedBlock
from app.rag.text import tokenize

TARGET_CHARS = 700
MAX_CHARS = 1200
OVERLAP_CHARS = 100
ATOMIC_KINDS = ("table", "code", "formula")
_SENTENCE = re.compile(r"(?<=[。！？；.!?;])\s*")


@dataclass(frozen=True)
class RagChunkDraft:
    cite_id: str
    chunk_index: int
    body: str
    embedding_text: str
    heading_path: "tuple[str, ...]"
    page_start: "int | None"
    page_end: "int | None"
    pdf_page_start: "int | None"
    pdf_page_end: "int | None"
    paragraph_start: "int | None"
    paragraph_end: "int | None"
    token_count: int


def _split_long(text: str) -> "list[str]":
    if len(text) <= MAX_CHARS:
        return [text]
    sentences = [part.strip() for part in _SENTENCE.split(text) if part.strip()]
    if len(sentences) <= 1:
        step = MAX_CHARS - OVERLAP_CHARS
        return [text[i : i + MAX_CHARS] for i in range(0, len(text), step) if text[i : i + MAX_CHARS]]
    pieces: "list[str]" = []
    current = ""
    for sentence in sentences:
        candidate = f"{current}{sentence}" if current else sentence
        if current and len(candidate) > MAX_CHARS:
            pieces.append(current)
            overlap = current[-OVERLAP_CHARS:] if OVERLAP_CHARS else ""
            current = f"{overlap}{sentence}"
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def chunk_blocks(
    blocks: Iterable[ParsedBlock], *, content_hash: str, pipeline_tag: str
) -> "list[RagChunkDraft]":
    chunks: "list[RagChunkDraft]" = []
    current_text = ""
    current_heading: "tuple[str, ...]" = ()
    page_start = page_end = pdf_page_start = pdf_page_end = paragraph_start = paragraph_end = None

    def flush() -> None:
        nonlocal current_text, current_heading, page_start, page_end, pdf_page_start, pdf_page_end, paragraph_start, paragraph_end
        body = current_text.strip()
        if not body:
            return
        index = len(chunks) + 1
        heading = current_heading
        embedding = "\n".join([*heading, body]).strip()
        chunks.append(RagChunkDraft(
            cite_id=f"local-{content_hash[:12]}-{pipeline_tag[:4]}-c{index:04d}",
            chunk_index=index,
            body=body,
            embedding_text=embedding,
            heading_path=heading,
            page_start=page_start,
            page_end=page_end,
            pdf_page_start=pdf_page_start,
            pdf_page_end=pdf_page_end,
            paragraph_start=paragraph_start,
            paragraph_end=paragraph_end,
            token_count=len(tokenize(embedding)),
        ))
        current_text = ""
        current_heading = ()
        page_start = page_end = pdf_page_start = pdf_page_end = paragraph_start = paragraph_end = None

    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        atomic = any(block.kind.startswith(kind) for kind in ATOMIC_KINDS)
        bounded = [text] if atomic else _split_long(text)
        for piece in bounded:
            rendered = f"$$\n{piece}\n$$" if block.kind.startswith("formula") else piece
            same_heading = block.heading_path == current_heading
            candidate = f"{current_text}\n\n{rendered}".strip() if current_text else rendered
            if current_text and (not same_heading or len(candidate) > TARGET_CHARS):
                flush()
                candidate = rendered
            if not current_text:
                current_heading = block.heading_path
                page_start = block.page_start
                pdf_page_start = block.pdf_page_start
                paragraph_start = block.paragraph_start
            current_text = candidate
            page_end = block.page_end if block.page_end is not None else page_end
            pdf_page_end = block.pdf_page_end if block.pdf_page_end is not None else pdf_page_end
            paragraph_end = block.paragraph_end if block.paragraph_end is not None else paragraph_end
    flush()
    return chunks


def pipeline_tag(pipeline_version: str) -> str:
    return hashlib.sha256(pipeline_version.encode("utf-8")).hexdigest()[:8]


__all__ = [
    "MAX_CHARS", "OVERLAP_CHARS", "RagChunkDraft", "TARGET_CHARS",
    "chunk_blocks", "pipeline_tag",
]
