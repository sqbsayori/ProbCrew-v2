from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from app.tools import retrieval

REPO_ROOT = Path(__file__).resolve().parents[2]


def _script():
    path = REPO_ROOT / "scripts" / "rag_eval.py"
    spec = importlib.util.spec_from_file_location("rag_eval_under_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, cite_id: str, body: str) -> None:
    path = root / "ch01" / f"{cite_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        f"cite_id: {cite_id}\n"
        "title: 测试\nchapter: 1\nlicense: CC-BY-4.0\n"
        "source_url: https://example.invalid\nfetched_at: 2026-11-21\n"
        "---\n\n" + body + "\n",
        encoding="utf-8",
    )


def test_rag_eval_computes_retrieval_and_abstention(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    _write(corpus, "doc-bayes", "贝叶斯公式与后验概率。")
    _write(corpus, "doc-other", "随机变量与分布函数。")
    cases = [
        {"case_id": "a", "category": "hit", "query": "贝叶斯公式", "answerable": True, "gold_cite_ids": ["doc-bayes"]},
        {"case_id": "b", "category": "miss", "query": "傅里叶变换", "answerable": False, "gold_cite_ids": []},
    ]
    report = _script().evaluate(cases, corpus, limit=5, mode="hybrid")
    assert report["summary"]["recall_at_5"] == 1.0
    assert report["summary"]["unanswerable_correct"] == 1
    assert report["cases"][0]["status"] == "pass"


def test_knowledge_profile_excludes_exercise_application(tmp_path: Path) -> None:
    corpus = tmp_path / "corpus"
    _write(corpus, "doc-bayes", "贝叶斯公式与后验概率。")
    cases = [
        {"case_id": "k", "category": "direct_definition", "query": "贝叶斯公式", "answerable": True, "gold_cite_ids": ["doc-bayes"]},
        {"case_id": "e", "category": "exercise_application", "query": "贝叶斯公式", "answerable": True, "gold_cite_ids": ["doc-bayes"]},
        {"case_id": "n", "category": "unanswerable", "query": "傅里叶变换", "answerable": False, "gold_cite_ids": []},
    ]
    report = _script().evaluate(cases, corpus, limit=5, mode="adaptive", profile="knowledge")
    assert report["profile"]["total"] == 2
    assert report["profile"]["answerable"] == 1
    assert report["profile"]["unanswerable"] == 1


def test_repository_rag_assets_are_complete() -> None:
    cases = json.loads((REPO_ROOT / "content" / "eval" / "rag" / "cases.json").read_text(encoding="utf-8"))
    rows = cases["cases"]
    assert len(rows) == 60
    expected_categories = {
        "direct_definition",
        "formula_or_theorem",
        "paraphrase_alias",
        "exercise_application",
        "multi_concept",
        "unanswerable",
    }
    assert {row["category"] for row in rows} == expected_categories
    assert sum(not row["answerable"] for row in rows) == 10
    heldout = json.loads(
        (REPO_ROOT / "content" / "eval" / "rag" / "cases-heldout.json").read_text(encoding="utf-8")
    )["cases"]
    assert len(heldout) == 60
    assert {row["category"] for row in heldout} == expected_categories
    assert sum(not row["answerable"] for row in heldout) == 10
    combined_ids = [row["case_id"] for row in rows + heldout]
    assert len(combined_ids) == 120
    assert len(combined_ids) == len(set(combined_ids))
    challenge = json.loads(
        (REPO_ROOT / "content" / "eval" / "rag" / "cases-challenge.json").read_text(encoding="utf-8")
    )["cases"]
    assert len(challenge) == 24
    assert {row["category"] for row in challenge} == expected_categories
    assert sum(not row["answerable"] for row in challenge) == 4
    source = json.loads(
        (REPO_ROOT / "content" / "rag" / "lecturenote-source.json").read_text(encoding="utf-8")
    )
    assert source["license"] == "CC-BY-4.0"
    assert source["pinned_revision"] == "e5b7e1047970c290256fdea2957a278aad89ef7f"
    assert source["excluded"] == ["simulation"]
    assert source["chunking"] == "semantic_exercise_units"
    assert source["chunk_count"] == 111
    gaps = json.loads((REPO_ROOT / "content" / "rag" / "d2-gaps.json").read_text(encoding="utf-8"))
    assert gaps["status"] == "deferred"
    assert len(gaps["gaps"]) >= 3
