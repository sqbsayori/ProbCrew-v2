#!/usr/bin/env python3
"""对照课程 ToC、教材章节与项目 DAG，生成本地 RAG 覆盖报告。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import load_settings  # noqa: E402
from app.rag import concept_map, repository, schema  # noqa: E402

TEXTBOOK_CHAPTERS = {
    1: "概率论的基本概念", 2: "随机变量及其分布", 3: "多维随机变量及其分布",
    4: "随机变量的数字特征", 5: "大数定律及中心极限定理", 6: "样本及抽样分布",
    7: "参数估计", 8: "假设检验", 9: "方差分析及回归分析", 10: "自助法",
    11: "在数理统计中应用 R 软件", 12: "随机过程", 13: "马尔可夫链",
    14: "平稳随机过程", 15: "时间序列分析",
}

DAG_ALIASES = {
    "事件运算": ("样本空间、随机事件",), "古典概率": ("等可能概型", "古典概型"),
    "条件概率": ("条件概率",), "全概率公式": ("全概率公式",), "贝叶斯公式": ("贝叶斯公式",),
    "事件独立性": ("独立性",), "随机变量": ("随机变量",),
    "离散概率质量函数": ("离散型随机变量及其分布律",),
    "连续概率密度": ("连续型随机变量及其概率密度",), "分布函数": ("分布函数",),
    "联合分布": ("二维随机变量", "联合分布"), "边缘分布": ("边缘分布",),
    "条件分布": ("条件分布",), "随机变量独立性": ("相互独立的随机变量",),
    "随机变量函数分布": ("两个随机变量的函数的分布",), "正态变量之和": ("正态分布",),
}
CHINESE_NUMBERS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8,
    "九": 9, "十": 10, "十一": 11, "十二": 12, "十三": 13, "十四": 14, "十五": 15,
}


def _normalize(text: str) -> str:
    return re.sub(r"[\s\-—_（）()]", "", text).lower()


def _published_chunks() -> "list[dict[str, Any]]":
    settings = load_settings()
    conn = repository.initialize(settings)
    try:
        rows = conn.execute(
            "SELECT c.cite_id,c.body,c.heading_path,c.page_start,c.pdf_page_start "
            "FROM rag_chunk c JOIN rag_document d ON d.published_version_id=c.version_id "
            "WHERE d.source_scope='local' AND d.status!='deleted' ORDER BY c.chunk_index"
        ).fetchall()
    finally:
        conn.close()
    result = []
    for row in rows:
        item = dict(row)
        item["heading_path"] = json.loads(item.get("heading_path") or "[]")
        item["heading_text"] = " / ".join(item["heading_path"])
        item["searchable"] = _normalize(item["heading_text"] + item["body"])
        result.append(item)
    return result


def _parse_toc(path: Path) -> "list[dict[str, Any]]":
    entries: "list[dict[str, Any]]" = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^(\s*)-\s+(.+?)\s+\.+\s+p\.(\d+)\s*$", line)
        if not match:
            continue
        title = match.group(2).strip()
        entries.append({
            "title": title, "page": int(match.group(3)),
            "level": "section" if title.startswith("§") else "chapter",
        })
    return entries


def _toc_report(entries: "list[dict[str, Any]]", chunks: "list[dict[str, Any]]") -> "dict[str, Any]":
    covered = []
    missing = []
    for entry in entries:
        target = _normalize(entry["title"])
        matches = [chunk for chunk in chunks if target in chunk["searchable"]]
        item = {**entry, "chunk_count": len(matches), "covered": bool(matches)}
        (covered if matches else missing).append(item)
    return {
        "entries": len(entries), "covered": len(covered),
        "coverage": round(len(covered) / len(entries), 4) if entries else 0.0,
        "missing": missing, "items": covered,
    }


def _dag_report() -> "dict[str, Any]":
    dag = json.loads((REPO_ROOT / "content" / "dag.json").read_text(encoding="utf-8"))["items"]
    settings = load_settings()
    conn = repository.initialize(settings)
    try:
        revision = schema.meta(conn).get("index_revision", "0")
    finally:
        conn.close()
    manifest = concept_map.load_concept_map(settings, revision) or concept_map.build_concept_map(settings)
    by_chapter: "dict[int, list[dict[str, Any]]]" = {}
    for item in dag:
        chapter = int(item["chapter"])
        mapped = manifest["concepts"].get(item["kc_id"], {})
        found = bool(mapped.get("cite_ids"))
        by_chapter.setdefault(chapter, []).append({
            "kc_id": item["kc_id"],
            "name": item["name"],
            "covered": found,
            "cite_count": len(mapped.get("cite_ids") or []),
            "aliases": mapped.get("aliases") or [],
        })
    return {
        str(chapter): {
            "total": len(items),
            "covered": sum(item["covered"] for item in items),
            "items": items,
        }
        for chapter, items in sorted(by_chapter.items())
    }


def _textbook_report(chunks: "list[dict[str, Any]]") -> "list[dict[str, Any]]":
    result = []
    for chapter, name in TEXTBOOK_CHAPTERS.items():
        chapter_chunks = [chunk for chunk in chunks if _chunk_chapter(chunk) == chapter]
        result.append({
            "chapter": chapter, "name": name,
            "covered": bool(chapter_chunks), "chunk_count": len(chapter_chunks),
        })
    return result


def _chunk_chapter(chunk: "dict[str, Any]") -> "int | None":
    if not chunk["heading_path"]:
        return None
    match = re.match(r"^第([一二三四五六七八九十]+)章", chunk["heading_path"][0])
    return CHINESE_NUMBERS.get(match.group(1)) if match else None


def build_report(toc_path: Path) -> "dict[str, Any]":
    chunks = _published_chunks()
    pages = [c["page_start"] for c in chunks if c["page_start"]]
    return {
        "chunks": len(chunks), "page_range": [min(pages), max(pages)] if pages else [None, None],
        "toc": _toc_report(_parse_toc(toc_path), chunks),
        "textbook_chapters": _textbook_report(chunks), "dag": _dag_report(),
    }


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rag_coverage_report.py")
    parser.add_argument("--toc", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    try:
        report = build_report(args.toc)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[失败] {exc}")
        return 2
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
