#!/usr/bin/env python3
"""SQLite 本地课程 RAG 评测；同时可导出已发布 chunk 供构建金标集。"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rag.search import inventory, search  # noqa: E402

DEFAULT_TEMPLATE = REPO_ROOT / "content" / "eval" / "rag" / "local-template.json"


def _load_cases(path: Path) -> "tuple[str, list[dict[str, Any]]]":
    document = json.loads(path.read_text(encoding="utf-8"))
    cases = document.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("评测集 cases 不能为空")
    ids = [case.get("case_id") for case in cases]
    if any(not isinstance(item, str) or not item for item in ids) or len(ids) != len(set(ids)):
        raise ValueError("每个 case 必须有唯一非空 case_id")
    for case in cases:
        if not isinstance(case.get("query"), str) or not case["query"].strip():
            raise ValueError(f"{case['case_id']}: query 不能为空")
        if not isinstance(case.get("answerable"), bool):
            raise ValueError(f"{case['case_id']}: answerable 必须是布尔值")
        gold = case.get("gold_cite_ids", [])
        if not isinstance(gold, list) or any(not isinstance(item, str) for item in gold):
            raise ValueError(f"{case['case_id']}: gold_cite_ids 必须是字符串数组")
        ranges = case.get("gold_page_ranges", [])
        if not isinstance(ranges, list) or any(
            not isinstance(item, list) or len(item) != 2 or not all(isinstance(value, int) for value in item)
            for item in ranges
        ):
            raise ValueError(f"{case['case_id']}: gold_page_ranges 必须是 [start,end] 数组")
        headings = case.get("gold_heading_contains", [])
        if not isinstance(headings, list) or any(not isinstance(item, str) for item in headings):
            raise ValueError(f"{case['case_id']}: gold_heading_contains 必须是字符串数组")
        if case["answerable"] and not (gold or ranges or headings):
            raise ValueError(f"{case['case_id']}: 可答题必须提供 gold_cite_ids、gold_page_ranges 或 gold_heading_contains")
    return str(document.get("suite") or path.stem), cases


def _dcg(rank: "int | None") -> float:
    return 1.0 / math.log2(rank + 1) if rank and rank <= 5 else 0.0


def _resolve_gold(case: "dict[str, Any]", published: "list[dict[str, Any]]") -> "set[str]":
    gold = set(case.get("gold_cite_ids", []))
    ranges = case.get("gold_page_ranges", [])
    headings = case.get("gold_heading_contains", [])
    for item in published:
        page = item.get("page_start")
        page_end = item.get("page_end") or page
        page_match = bool(ranges) and any(
            page is not None and page_end is not None and page <= end and page_end >= start
            for start, end in ranges
        )
        heading_text = " / ".join(item.get("heading_path", []))
        heading_match = bool(headings) and all(term in heading_text for term in headings)
        if page_match or heading_match:
            gold.add(item["cite_id"])
    return gold


def evaluate(
    cases: "list[dict[str, Any]]",
    *,
    suite: str,
    source: str,
    mode: str,
    limit: int,
) -> "dict[str, Any]":
    published = inventory(source=source)
    known = {item["cite_id"] for item in published}
    if not known:
        raise ValueError(f"来源 {source} 没有已发布 chunk")
    unknown = sorted({cite for case in cases for cite in case.get("gold_cite_ids", []) if cite not in known})
    if unknown:
        raise ValueError(f"gold_cite_ids 不在已发布索引中：{unknown[:10]}")

    rows: "list[dict[str, Any]]" = []
    latencies: "list[float]" = []
    for case in cases:
        gold = _resolve_gold(case, published)
        if case["answerable"] and not gold:
            raise ValueError(f"{case['case_id']}: 页码范围/标题条件没有解析出 gold chunk")
        started = time.perf_counter()
        result = search(case["query"], limit=limit, mode=mode, source=source)
        latencies.append((time.perf_counter() - started) * 1000)
        ranked = [hit["cite_id"] for hit in result["hits"]]
        rank = next((index for index, cite in enumerate(ranked, 1) if cite in gold), None)
        answerable = case["answerable"]
        passed = bool(rank) if answerable else not ranked
        rows.append({
            "case_id": case["case_id"], "query": case["query"], "answerable": answerable,
            "resolved_gold_cite_ids": sorted(gold),
            "rank": rank, "ranked_cite_ids": ranked, "retrieval_status": result["status"],
            "status": "pass" if passed else "fail", "latency_ms": round(latencies[-1], 3),
        })

    answerable_rows = [row for row in rows if row["answerable"]]
    no_answer_rows = [row for row in rows if not row["answerable"]]
    ordered = sorted(latencies)
    p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)] if ordered else 0.0
    summary = {
        "total": len(rows),
        "answerable": len(answerable_rows),
        "unanswerable": len(no_answer_rows),
        "inventory_chunks": len(published),
        "recall_at_5": round(sum(bool(row["rank"] and row["rank"] <= 5) for row in answerable_rows) / len(answerable_rows), 4) if answerable_rows else 0.0,
        "mrr_at_10": round(sum(1.0 / row["rank"] if row["rank"] else 0.0 for row in answerable_rows) / len(answerable_rows), 4) if answerable_rows else 0.0,
        "ndcg_at_5": round(sum(_dcg(row["rank"]) for row in answerable_rows) / len(answerable_rows), 4) if answerable_rows else 0.0,
        "unanswerable_accuracy": round(sum(row["status"] == "pass" for row in no_answer_rows) / len(no_answer_rows), 4) if no_answer_rows else 0.0,
        "false_answer_rate": round(sum(bool(row["ranked_cite_ids"]) for row in no_answer_rows) / len(no_answer_rows), 4) if no_answer_rows else 0.0,
        "latency_p95_ms": round(p95, 3),
    }
    return {"suite": suite, "source": source, "mode": mode, "summary": summary, "cases": rows}


def _gate(summary: "dict[str, Any]", *, min_cases: int) -> bool:
    return (
        summary["total"] >= min_cases
        and summary["answerable"] > 0
        and summary["unanswerable"] > 0
        and summary["recall_at_5"] >= 0.90
        and summary["mrr_at_10"] >= 0.80
        and summary["ndcg_at_5"] >= 0.80
        and summary["unanswerable_accuracy"] >= 1.0
        and summary["false_answer_rate"] <= 0.0
        and summary["latency_p95_ms"] <= 100.0
    )


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/eval_local_rag.py")
    parser.add_argument("--cases", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--source", choices=("local", "legacy", "hybrid"), default="local")
    parser.add_argument("--mode", choices=("bm25", "dense", "hybrid", "adaptive"), default="adaptive")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--min-cases", type=int, default=20)
    parser.add_argument("--inventory-out", type=Path)
    parser.add_argument("--inventory-only", action="store_true")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--no-gate", action="store_true")
    parser.add_argument("--ablation", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.inventory_only and args.inventory_out is None:
            raise ValueError("--inventory-only 需要同时提供 --inventory-out")
        if args.inventory_out:
            items = inventory(source=args.source)
            args.inventory_out.parent.mkdir(parents=True, exist_ok=True)
            args.inventory_out.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.inventory_only:
            return 0
        suite, cases = _load_cases(args.cases)
        if args.ablation:
            reports = {
                mode: evaluate(cases, suite=suite, source=args.source, mode=mode, limit=args.limit)
                for mode in ("bm25", "dense", "hybrid", "adaptive")
            }
            report = {
                "suite": f"{suite}-ablation",
                "source": args.source,
                "modes": reports,
                "summary": {mode: value["summary"] for mode, value in reports.items()},
            }
        else:
            report = evaluate(cases, suite=suite, source=args.source, mode=args.mode, limit=args.limit)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[失败] {exc}")
        return 2
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    print(text)
    summary = report["summary"]["adaptive"] if args.ablation else report["summary"]
    return 0 if args.no_gate or _gate(summary, min_cases=args.min_cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
