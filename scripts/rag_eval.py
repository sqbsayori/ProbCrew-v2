#!/usr/bin/env python3
"""D1 检索评测：Recall@5 / MRR@10 / nDCG@5 / 无答案拒答率 / 延迟。"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.tools.retrieval import load_corpus, search  # noqa: E402

DEFAULT_CASES = REPO_ROOT / "content" / "eval" / "rag" / "cases.json"
DEFAULT_HOLDOUT_CASES = REPO_ROOT / "content" / "eval" / "rag" / "cases-heldout.json"
DEFAULT_CHALLENGE_CASES = REPO_ROOT / "content" / "eval" / "rag" / "cases-challenge.json"
PROFILES = {
    "all": None,
    "knowledge": {
        "direct_definition",
        "formula_or_theorem",
        "paraphrase_alias",
        "multi_concept",
        "unanswerable",
    },
}
DEFAULT_CORPUS = BACKEND / "data" / "corpus" / "lecturenote"


def _load_cases(path: Path) -> "list[dict[str, Any]]":
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    if len(cases) not in {24, 60, 120}:
        raise ValueError(f"RAG 评测集应为 24、60 或 120 题，实际 {len(cases)}")
    ids = [case["case_id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("RAG case_id 有重复")
    return cases


def _dcg(rank: int) -> float:
    return 1.0 / math.log2(rank + 1) if rank <= 5 else 0.0


def evaluate(
    cases: "list[dict[str, Any]]",
    corpus_dir: Path,
    *,
    limit: int = 10,
    mode: str = "bm25",
    suite_name: str = "rag-d2-s1",
    embedding_provider: str = "hash",
    rrf_dense_weight: float = 0.20,
    profile: str = "all",
) -> "dict[str, Any]":
    documents = load_corpus(corpus_dir)
    known = {document.cite_id for document in documents}
    missing = sorted({cite for case in cases for cite in case.get("gold_cite_ids", []) if cite not in known})
    if missing:
        raise ValueError(f"gold_cite_ids 不在语料中：{missing}")

    rows: "list[dict[str, Any]]" = []
    latencies: "list[float]" = []
    for case in cases:
        started = time.perf_counter()
        result = search(
            case["query"],
            corpus_dir=corpus_dir,
            limit=limit,
            mode=mode,
            embedding_provider=embedding_provider,
            rrf_dense_weight=rrf_dense_weight,
        )
        elapsed = (time.perf_counter() - started) * 1000
        latencies.append(elapsed)
        hits = (result.value or {}).get("hits", []) if result.ok else []
        ranked = [str(hit.get("cite_id")) for hit in hits]
        gold = set(case.get("gold_cite_ids", []))
        rank = next((index for index, cite in enumerate(ranked, 1) if cite in gold), None)
        answerable = bool(case.get("answerable"))
        passed = bool(rank) if answerable else not result.ok
        rows.append(
            {
                "case_id": case["case_id"],
                "category": case["category"],
                "answerable": answerable,
                "rank": rank,
                "ranked_cite_ids": ranked,
                "status": "pass" if passed else "fail",
                "latency_ms": round(elapsed, 3),
            }
        )

    answerable_rows = [row for row in rows if row["answerable"]]
    no_answer_rows = [row for row in rows if not row["answerable"]]
    recalls = [1.0 if row["rank"] and row["rank"] <= 5 else 0.0 for row in answerable_rows]
    mrrs = [1.0 / row["rank"] if row["rank"] else 0.0 for row in answerable_rows]
    ndcgs = [_dcg(row["rank"]) for row in answerable_rows if row["rank"]]
    ndcg = sum(ndcgs) / len(answerable_rows) if answerable_rows else 0.0
    profile_categories = PROFILES[profile]
    profile_rows = rows if profile_categories is None else [row for row in rows if row["category"] in profile_categories]
    profile_answerable = [row for row in profile_rows if row["answerable"]]
    profile_no_answer = [row for row in profile_rows if not row["answerable"]]
    profile_recalls = [1.0 if row["rank"] and row["rank"] <= 5 else 0.0 for row in profile_answerable]
    profile_mrrs = [1.0 / row["rank"] if row["rank"] else 0.0 for row in profile_answerable]
    profile_ndcgs = [_dcg(row["rank"]) for row in profile_answerable if row["rank"]]
    ordered = sorted(latencies)
    p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)] if ordered else 0.0
    return {
        "suite": f"{suite_name}-{mode}",
        "retrieval_mode": mode,
        "embedding_provider": embedding_provider,
        "summary": {
            "total": len(rows),
            "answerable": len(answerable_rows),
            "unanswerable": len(no_answer_rows),
            "recall_at_5": round(sum(recalls) / len(recalls), 4) if recalls else 0.0,
            "mrr_at_10": round(sum(mrrs) / len(mrrs), 4) if mrrs else 0.0,
            "ndcg_at_5": round(ndcg, 4),
            "unanswerable_correct": sum(row["status"] == "pass" for row in no_answer_rows),
            "unanswerable_accuracy": round(
                sum(row["status"] == "pass" for row in no_answer_rows) / len(no_answer_rows), 4
            ) if no_answer_rows else 0.0,
            "false_answer_rate": round(
                sum(row["ranked_cite_ids"] != [] for row in no_answer_rows) / len(no_answer_rows), 4
            ) if no_answer_rows else 0.0,
            "latency_p50_ms": round(statistics.median(latencies), 3),
            "latency_p95_ms": round(p95, 3),
        },
        "profile": {
            "name": profile,
            "total": len(profile_rows),
            "answerable": len(profile_answerable),
            "unanswerable": len(profile_no_answer),
            "recall_at_5": round(sum(profile_recalls) / len(profile_recalls), 4) if profile_recalls else 0.0,
            "mrr_at_10": round(sum(profile_mrrs) / len(profile_mrrs), 4) if profile_mrrs else 0.0,
            "ndcg_at_5": round(sum(profile_ndcgs) / len(profile_answerable), 4) if profile_answerable else 0.0,
            "unanswerable_accuracy": round(
                sum(row["status"] == "pass" for row in profile_no_answer) / len(profile_no_answer), 4
            ) if profile_no_answer else 0.0,
            "false_answer_rate": round(
                sum(row["ranked_cite_ids"] != [] for row in profile_no_answer) / len(profile_no_answer), 4
            ) if profile_no_answer else 0.0,
        },
        "cases": rows,
    }


def main(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/rag_eval.py")
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--split", choices=("regression", "heldout", "challenge", "all"), default="regression")
    parser.add_argument("--corpus-dir", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--mode", choices=("bm25", "dense", "hybrid", "adaptive"), default="adaptive")
    parser.add_argument("--embedding-provider", choices=("hash", "bge-small-zh-v1.5"), default="hash")
    parser.add_argument("--dense-weight", type=float, default=0.20)
    parser.add_argument("--profile", choices=tuple(PROFILES), default="knowledge")
    parser.add_argument("--ablation", action="store_true")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--no-gate", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.cases:
            cases = _load_cases(args.cases)
            suite_name = args.cases.stem
        elif args.split == "heldout":
            cases = _load_cases(DEFAULT_HOLDOUT_CASES)
            suite_name = "rag-d2-s1-heldout"
        elif args.split == "challenge":
            cases = _load_cases(DEFAULT_CHALLENGE_CASES)
            suite_name = "rag-d2-s1-challenge"
        elif args.split == "all":
            cases = _load_cases(DEFAULT_CASES) + _load_cases(DEFAULT_HOLDOUT_CASES)
            suite_name = "rag-d2-s1-all"
        else:
            cases = _load_cases(DEFAULT_CASES)
            suite_name = "rag-d2-s1-regression"
        if args.ablation:
            evaluated = {
                mode: evaluate(
                    cases,
                    args.corpus_dir,
                    limit=args.limit,
                    mode=mode,
                    suite_name=suite_name,
                    embedding_provider=args.embedding_provider,
                    rrf_dense_weight=args.dense_weight,
                    profile=args.profile,
                )
                for mode in ("bm25", "dense", "hybrid", "adaptive")
            }
            report = {
                "suite": f"{suite_name}-ablation",
                "modes": {mode: value["summary"] for mode, value in evaluated.items()},
                "profiles": {mode: value["profile"] for mode, value in evaluated.items()},
            }
        else:
            report = evaluate(
                cases,
                args.corpus_dir,
                limit=args.limit,
                mode=args.mode,
                suite_name=suite_name,
                embedding_provider=args.embedding_provider,
                rrf_dense_weight=args.dense_weight,
                profile=args.profile,
            )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"[失败] {exc}")
        return 2
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    print(text)
    if args.ablation:
        summary = report["profiles"]["adaptive"]
    else:
        summary = report["profile"]
    if args.no_gate:
        return 0
    if args.profile == "knowledge":
        recall_floor = 0.90 if args.split == "challenge" else 0.95
        passed = (
            summary["recall_at_5"] >= recall_floor
            and summary["mrr_at_10"] >= 0.82
            and summary["ndcg_at_5"] >= 0.85
            and summary["unanswerable_accuracy"] >= 1.0
            and summary["false_answer_rate"] <= 0.0
        )
    else:
        passed = (
            summary["recall_at_5"] >= 0.80
            and summary["mrr_at_10"] >= 0.65
            and summary["ndcg_at_5"] >= 0.75
            and summary["unanswerable_accuracy"] >= 0.90
            and summary["false_answer_rate"] <= 0.10
        )
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
