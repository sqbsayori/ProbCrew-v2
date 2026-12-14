#!/usr/bin/env python3
"""把 CC-BY-4.0 概率论讲义转换成 D1 使用的本地 RAG 语料。

读取仓库声明的 CC-BY-4.0 范围：``第 N 章笔记`` 与 ``第 N 章习题/答案``；**排除仿真代码**。
输出写入运行期目录 ``backend/data/corpus/``，不进入 Git；仓库内只保存来源清单和本转换脚本，
保证可复现。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT / "backend" / "data" / "corpus" / "lecturenote"
SOURCE_REPO = "https://github.com/ayhe123/probabilityTheory-lecturenote"
SOURCE_FILE = "lecturenote.tex"
SOURCE_LICENSE = "CC-BY-4.0"
PINNED_REVISION = "e5b7e1047970c290256fdea2957a278aad89ef7f"
MAX_CHUNK_CHARS = 1800
MAX_EXERCISE_UNIT_CHARS = 5000

SECTION = re.compile(r"\\section\*?\{([^}]*)\}")
NOTE_TITLE = re.compile(r"^第(?P<chapter>\d+)章笔记$")
EXERCISE_TITLE = re.compile(r"^第(?P<chapter>\d+)章习题$")
EXERCISE_MARKER = re.compile(r"(?m)^【习题(?:（[^】]*）)?】\s*$")


@dataclass(frozen=True)
class SourceSection:
    chapter: int
    kind: str
    title: str
    start_line: int
    end_line: int
    body: str


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _revision(source: Path, explicit: "str | None") -> str:
    if explicit:
        return explicit
    try:
        result = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            capture_output=True,
            check=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def validate_source(source: Path) -> str:
    """校验许可声明并返回许可；任何不确定情况都拒绝转换。"""
    tex = source / SOURCE_FILE
    readme = source / "README.md"
    if not tex.is_file():
        raise ValueError(f"缺少 {SOURCE_FILE}: {source}")
    if not readme.is_file():
        raise ValueError("缺少 README.md，无法核对数据来源和许可")
    combined = _read(tex)[:2000] + "\n" + _read(readme)
    if SOURCE_LICENSE not in combined:
        raise ValueError("未找到 CC-BY-4.0 许可声明；拒绝汇入")
    return SOURCE_LICENSE


def _line_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def extract_sections(tex_text: str) -> "list[SourceSection]":
    """按顶层 section 提取第 N 章笔记和习题；其它 section 跳过。"""
    matches = list(SECTION.finditer(tex_text))
    sections: "list[SourceSection]" = []
    for index, match in enumerate(matches):
        title = match.group(1).strip()
        note = NOTE_TITLE.match(title)
        exercise = EXERCISE_TITLE.match(title)
        if note is None and exercise is None:
            continue
        parsed = note or exercise
        assert parsed is not None
        end = matches[index + 1].start() if index + 1 < len(matches) else len(tex_text)
        sections.append(
            SourceSection(
                chapter=int(parsed.group("chapter")),
                kind="note" if note is not None else "exercise",
                title=title,
                start_line=_line_at(tex_text, match.start()),
                end_line=_line_at(tex_text, end),
                body=tex_text[match.end() : end],
            )
        )
    coverage = {(section.chapter, section.kind) for section in sections}
    expected = {(chapter, kind) for chapter in range(1, 8) for kind in ("note", "exercise")}
    if coverage != expected:
        missing = sorted(expected - coverage)
        raise ValueError(f"讲义章节不完整，缺少 {missing}")
    return sections


def _strip_tex_comments(text: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", line) for line in text.splitlines())


def _strip_figures(text: str) -> str:
    text = re.sub(r"\\begin\{figure\}.*?\\end\{figure\}", "", text, flags=re.DOTALL)
    text = re.sub(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", "", text, flags=re.DOTALL)
    return text


def tex_to_text(text: str) -> str:
    """做保守转换：保留公式和定理正文，只去掉无法进入 RAG 的结构标记。"""
    text = _strip_tex_comments(text)
    text = _strip_figures(text)
    replacements = {
        r"\\begin\{theorem\}(?:\[([^\]]*)\])?" : r"\n【定理（\1）】\n",
        r"\\begin\{definition\}(?:\[([^\]]*)\])?" : r"\n【定义（\1）】\n",
        r"\\begin\{lemma\}(?:\[([^\]]*)\])?" : r"\n【引理（\1）】\n",
        r"\\begin\{proposition\}(?:\[([^\]]*)\])?" : r"\n【命题（\1）】\n",
        r"\\begin\{corollary\}(?:\[([^\]]*)\])?" : r"\n【推论（\1）】\n",
        r"\\begin\{example\}(?:\[([^\]]*)\])?" : r"\n【例（\1）】\n",
        r"\\begin\{proof\}" : "\n【证明】\n",
        r"\\begin\{exercise\}(?:\[([^\]]*)\])?" : r"\n【习题（\1）】\n",
        r"\\begin\{solution\}" : "\n【解答】\n",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text)
    for label in ("定理", "定义", "引理", "命题", "推论", "例", "习题"):
        text = text.replace(f"【{label}（）】", f"【{label}】")
    text = re.sub(r"\\end\{(?:theorem|definition|lemma|proposition|corollary|example|proof|exercise|solution)\}", "", text)
    text = re.sub(r"\\(?:textbf|textit|emph)\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\url\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\label\{[^{}]*\}", "", text)
    text = re.sub(r"\\ref\{([^{}]*)\}", r"（见 \1）", text)
    text = re.sub(r"\\item", "- ", text)
    text = re.sub(r"\\(?:centering|small|footnotesize|noindent|qedhere)\b", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _paragraphs(text: str) -> "list[str]":
    raw = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    merged: "list[str]" = []
    for part in raw:
        if merged and len(part) < 80:
            merged[-1] = f"{merged[-1]}\n\n{part}"
        else:
            merged.append(part)
    return merged


def chunk_text(text: str, *, max_chars: int = MAX_CHUNK_CHARS) -> "list[str]":
    chunks: "list[str]" = []
    current = ""
    for paragraph in _paragraphs(text):
        pieces = [paragraph]
        if len(paragraph) > max_chars:
            pieces = [piece.strip() for piece in re.split(r"(?<=[。！？；.!?;])\s*", paragraph) if piece.strip()]
        for piece in pieces:
            candidate = f"{current}\n\n{piece}".strip() if current else piece
            if current and len(candidate) > max_chars:
                chunks.append(current)
                current = piece
            else:
                current = candidate
    if current:
        chunks.append(current)
    return chunks


def split_exercise_units(text: str) -> "list[str]":
    """把习题 section 按“题目开始”切成语义单元，每题连同其解答留在同一单元。

    第一个题目前若只有 LaTeX 计数器等短前缀，归入第一题；没有题目标记时退回普通段落切块。
    """
    markers = list(EXERCISE_MARKER.finditer(text))
    if not markers:
        return chunk_text(text)
    units: "list[str]" = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        unit = text[marker.start() : end].strip()
        if index == 0:
            prefix = text[: marker.start()].strip()
            if prefix:
                unit = f"{prefix}\n\n{unit}"
        if len(unit) > MAX_EXERCISE_UNIT_CHARS:
            raise ValueError(f"单道习题超过 {MAX_EXERCISE_UNIT_CHARS} 字符，拒绝静默拆分：{unit[:80]}")
        units.append(unit)
    return units


def _write_document(
    out_dir: Path,
    *,
    section: SourceSection,
    index: int,
    body: str,
    revision: str,
    label: str,
) -> Path:
    prefix = "n" if section.kind == "note" else "e"
    cite_id = f"probnote-c{section.chapter:02d}-{prefix}{index:03d}"
    title = f"{section.title} · {label}"
    source_url = f"{SOURCE_REPO}/blob/{revision}/{SOURCE_FILE}#L{section.start_line}-L{section.end_line}"
    path = out_dir / f"ch{section.chapter:02d}" / f"{section.kind}-{index:03d}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join([
            "---",
            f"cite_id: {cite_id}",
            f"title: {title}",
            f"chapter: {section.chapter}",
            f"license: {SOURCE_LICENSE}",
            f"source_url: {source_url}",
            f"fetched_at: {date.today().isoformat()}",
            f"section: {section.title}",
            f"source_kind: {section.kind}",
            f"source_rev: {revision}",
            "---",
            "",
            body,
            "",
        ]),
        encoding="utf-8",
    )
    return path


def ingest(source: Path, out_dir: Path, *, revision: "str | None" = None) -> "dict[str, object]":
    validate_source(source)
    actual_revision = _revision(source, revision)
    sections = extract_sections(_read(source / SOURCE_FILE))
    if out_dir.exists():
        marker = out_dir / ".ingest.json"
        if any(out_dir.iterdir()) and not marker.exists():
            raise ValueError(f"拒绝覆盖非本脚本生成的目录：{out_dir}")
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    files: "list[str]" = []
    counters: "dict[tuple[int, str], int]" = {}
    for section in sections:
        key = (section.chapter, section.kind)
        index = counters.get(key, 0) + 1
        counters[key] = index
        clean = tex_to_text(section.body)
        chunks = split_exercise_units(clean) if section.kind == "exercise" else chunk_text(clean)
        for chunk in chunks:
            label = f"第 {index} 题" if section.kind == "exercise" else f"片段 {index}"
            path = _write_document(
                out_dir,
                section=section,
                index=index,
                body=chunk,
                revision=actual_revision,
                label=label,
            )
            files.append(str(path.relative_to(out_dir)))
            index += 1
            counters[key] = index

    manifest = {
        "source_id": "probnote",
        "repo_url": SOURCE_REPO,
        "source_file": SOURCE_FILE,
        "revision": actual_revision,
        "license": SOURCE_LICENSE,
        "included": "第 1–7 章笔记与习题/答案",
        "excluded": ["simulation"],
        "chapters": len({section.chapter for section in sections}),
        "sections": len(sections),
        "chunking": "semantic_exercise_units",
        "chunks": len(files),
        "files": files,
    }
    (out_dir / ".ingest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/ingest_lecturenote.py")
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--revision")
    args = parser.parse_args(argv)
    try:
        manifest = ingest(args.source, args.out_dir, revision=args.revision)
    except (OSError, ValueError) as exc:
        print(f"[失败] {exc}")
        return 1
    print(json.dumps({key: manifest[key] for key in ("chapters", "chunks", "license", "revision")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
