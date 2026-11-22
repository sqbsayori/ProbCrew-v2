#!/usr/bin/env python3
"""从结构化 OCR 生成公式质量复核队列。"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def flags_for(latex: str, confidence: float) -> "list[str]":
    flags: "list[str]" = []
    if confidence < 0.8:
        flags.append("low_confidence")
    if confidence < 0.6:
        flags.append("very_low_confidence")
    if r"\_\{" in latex:
        flags.append("escaped_underscore")
    if re.search(r"\\sum_\{j=1\}\^\{\*\}", latex):
        flags.append("known_sum_star")
    if "\ufffd" in latex:
        flags.append("replacement_character")
    if not latex.strip():
        flags.append("empty_latex")
    return flags


def build_report(source: Path) -> "dict[str, object]":
    pages = json.loads(source.read_text(encoding="utf-8"))
    items = []
    total = 0
    for page in pages:
        for index, block in enumerate(page.get("blocks") or [], 1):
            if block.get("type") != "formula":
                continue
            total += 1
            latex = str(block.get("latex") or block.get("text") or "")
            confidence = float(block.get("confidence") or 0)
            flags = flags_for(latex, confidence)
            if flags:
                items.append({
                    "formula_id": f"p{int(page['pdf_page']):03d}-f{index:03d}",
                    "pdf_page": page.get("pdf_page"),
                    "printed_page": page.get("printed_page"),
                    "confidence": round(confidence, 4),
                    "flags": flags,
                    "latex": latex[:1200],
                })
    items.sort(key=lambda item: (item["confidence"], item["pdf_page"], item["formula_id"]))
    return {
        "source": str(source),
        "pages": len(pages),
        "formula_blocks": total,
        "review_items": len(items),
        "summary": {
            "low_confidence": sum("low_confidence" in item["flags"] for item in items),
            "very_low_confidence": sum("very_low_confidence" in item["flags"] for item in items),
            "escaped_underscore": sum("escaped_underscore" in item["flags"] for item in items),
            "known_sum_star": sum("known_sum_star" in item["flags"] for item in items),
            "replacement_character": sum("replacement_character" in item["flags"] for item in items),
        },
        "items": items,
    }


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description="生成 OCR 公式质量复核队列")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = build_report(args.source)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[失败] {exc}")
        return 2
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "items"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
