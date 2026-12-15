#!/usr/bin/env python3
"""`scripts/content_report.py` —— 内容覆盖报告（S1-3）。

回答一个问题：**5 类内容资产现在到底覆盖到哪、缺在哪？**
只读 `content/`；不写库、不联网、不调用模型。

报告口径（全部从资产本身推导，不读 `docs/` 的叙述）
--------------------------------------------------
- **章节**：题目没有顶层 `chapter`，用 `kc_ids → dag.chapter` 推导（多知识点取最小章）；
- **难度**：`difficulty` 1–4；
- **知识点覆盖**：DAG 节点中有多少被至少 1 道题引用；
- **引用率**：`solution.cite_id` 非空的比例（F10）；
- **步骤**：`solution.steps` 的长度；统计 <3 步的题数；
- **DAG 孤点**：既无前置、也无后继的节点；另列"无题覆盖"的知识点；
- **案例**：`content/cases/index.json` 的条目数（并检查 `file` 是否存在）。

用法
----
    python scripts/content_report.py                  # 人读报告
    python scripts/content_report.py --json           # 机器读
    python scripts/content_report.py --check           # 资产完整性（引用闭包/重复 ID/案例文件）
    python scripts/content_report.py --floor chapters=9 --floor cite_rate=0.8
    python scripts/content_report.py --content-dir tests/fixtures/content

★ `--check` 只查**自洽性**（不发明内容地板）；`--floor` 才按显式阈值判红。
  "ch08/09 没有题、cite 为 0、案例只有 1 个"这类事实由报告如实打印，不由本脚本替内容拍板。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTENT = ROOT / "content"
EXPECTED_CHAPTERS = tuple(range(1, 10))


def _utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        return list(payload.get("items") or [])
    return list(payload or [])


def _solution(item: dict[str, Any]) -> dict[str, Any]:
    value = item.get("solution")
    return value if isinstance(value, dict) else {}


def _steps(item: dict[str, Any]) -> list[Any]:
    value = _solution(item).get("steps")
    return value if isinstance(value, list) else []


def _cite_id(item: dict[str, Any]) -> "str | None":
    value = _solution(item).get("cite_id") or item.get("cite_id")
    return str(value) if value else None


def _chapter_of(problem: dict[str, Any], chapter_by_kc: "dict[str, int]") -> "int | None":
    chapters = sorted({
        chapter_by_kc[kc]
        for kc in (problem.get("kc_ids") or [])
        if kc in chapter_by_kc and chapter_by_kc[kc] in EXPECTED_CHAPTERS
    })
    return chapters[0] if chapters else None

def build_report(content_dir: Path) -> dict[str, Any]:
    problems = _items(_load(content_dir / "problems.json"))
    dag = _items(_load(content_dir / "dag.json"))
    types = _items(_load(content_dir / "types.json")) if (content_dir / "types.json").exists() else []
    cases_index = _load(content_dir / "cases" / "index.json") if (content_dir / "cases" / "index.json").exists() else {}
    cases = _items(cases_index)

    chapter_by_kc = {str(node["kc_id"]): int(node.get("chapter") or 0) for node in dag}
    dependents: Counter[str] = Counter()
    for node in dag:
        dependents.update(str(dep) for dep in (node.get("depends_on") or []))

    chapters: dict[int, dict[str, Any]] = {
        chapter: {"chapter": chapter, "dag_nodes": 0, "problems": 0, "difficulty": Counter()}
        for chapter in EXPECTED_CHAPTERS
    }
    for node in dag:
        chapter = int(node.get("chapter") or 0)
        if chapter in chapters:
            chapters[chapter]["dag_nodes"] += 1

    difficulty: Counter[int] = Counter()
    kc_hits: Counter[str] = Counter()
    steps: list[int] = []
    multi_chapter = 0
    no_chapter = 0
    with_cite = 0
    for problem in problems:
        difficulty[int(problem.get("difficulty") or 0)] += 1
        kc_ids = [str(kc) for kc in (problem.get("kc_ids") or [])]
        kc_hits.update(set(kc_ids))
        own_chapters = sorted({
            chapter_by_kc[kc] for kc in kc_ids
            if kc in chapter_by_kc and chapter_by_kc[kc] in EXPECTED_CHAPTERS
        })
        if len(own_chapters) > 1:
            multi_chapter += 1
        if own_chapters:
            chapters[own_chapters[0]]["problems"] += 1
            chapters[own_chapters[0]]["difficulty"][int(problem.get("difficulty") or 0)] += 1
        else:
            no_chapter += 1
        steps.append(len(_steps(problem)))
        if _cite_id(problem):
            with_cite += 1

    covered_kcs = [str(node["kc_id"]) for node in dag if kc_hits[str(node["kc_id"])] > 0]
    uncovered_kcs = [str(node["kc_id"]) for node in dag if kc_hits[str(node["kc_id"])] == 0]
    isolated_kcs = [
        str(node["kc_id"]) for node in dag
        if not (node.get("depends_on") or []) and dependents[str(node["kc_id"])] == 0
    ]
    top = sorted(kc_hits.items(), key=lambda pair: (-pair[1], pair[0]))[:10]

    duplicate_probs = sorted(k for k, n in Counter(p.get("prob_id") for p in problems).items() if n > 1)
    duplicate_kcs = sorted(k for k, n in Counter(n.get("kc_id") for n in dag).items() if n > 1)
    unknown_kcs = sorted({kc for p in problems for kc in (p.get("kc_ids") or []) if kc not in chapter_by_kc})
    missing_case_files = [
        str(case.get("file")) for case in cases
        if case.get("file") and not (content_dir / "cases" / str(case["file"])).exists()
    ]

    total = len(problems)
    return {
        "content_dir": str(content_dir),
        "problems": total,
        "dag_nodes": len(dag),
        "types": len(types),
        "cases": {"count": len(cases), "ids": [str(c.get("case_id")) for c in cases], "missing_files": missing_case_files},
        "chapters": {str(ch): {
            "dag_nodes": data["dag_nodes"],
            "problems": data["problems"],
            "difficulty": {str(k): v for k, v in sorted(data["difficulty"].items())},
        } for ch, data in chapters.items()},
        "difficulty": {str(k): v for k, v in sorted(difficulty.items())},
        "citations": {
            "with_cite": with_cite,
            "total": total,
            "rate": round(with_cite / total, 4) if total else 0.0,
        },
        "steps": {
            "distribution": {str(k): v for k, v in sorted(Counter(steps).items())},
            "lt3": sum(1 for length in steps if length < 3),
            "min": min(steps) if steps else 0,
            "median": median(steps) if steps else 0,
        },
        "knowledge": {
            "total": len(dag),
            "covered": len(covered_kcs),
            "coverage": round(len(covered_kcs) / len(dag), 4) if dag else 0.0,
            "uncovered": uncovered_kcs,
            "top": [{"kc_id": kc, "problems": n} for kc, n in top],
            "max_share": round(top[0][1] / total, 4) if top and total else 0.0,
        },
        "dag": {"isolated": isolated_kcs, "uncovered": uncovered_kcs},
        "integrity": {
            "unknown_kcs": unknown_kcs,
            "duplicate_problem_ids": duplicate_probs,
            "duplicate_kc_ids": duplicate_kcs,
            "missing_case_files": missing_case_files,
            "problems_without_chapter": no_chapter,
            "multi_chapter_problems": multi_chapter,
        },
    }



def render_text(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("== 内容覆盖报告 ==")
    lines.append(
        f"题库 {report['problems']} · DAG {report['dag_nodes']} · 题型 {report['types']} · 案例 {report['cases']['count']}"
    )
    lines.append("")
    lines.append("-- 章节覆盖（题数 / DAG 节点） --")
    for chapter in EXPECTED_CHAPTERS:
        data = report["chapters"][str(chapter)]
        lines.append(f"  ch{chapter:02d}  题 {data['problems']:>3}  ·  DAG {data['dag_nodes']:>2}")
    lines.append("")
    lines.append("-- 难度分布 --")
    for level in range(1, 5):
        lines.append(f"  {level}  {report['difficulty'].get(str(level), 0)}")
    lines.append("")
    lines.append("-- 引用（F10） --")
    cite = report["citations"]
    lines.append(f"  cite_id {cite['with_cite']}/{cite['total']}（{cite['rate']:.1%}）")
    lines.append("")
    lines.append("-- 解题步骤 --")
    steps = report["steps"]
    distribution = " · ".join(f"{k} 步 {v}" for k, v in steps["distribution"].items())
    lines.append(f"  {distribution or '无步骤'}  ⇒ <3 步 {steps['lt3']} 题（{steps['lt3'] / report['problems']:.1%}）"
                 if report["problems"] else "  无题")
    lines.append(f"  最少 {steps['min']} · 中位 {steps['median']}")
    lines.append("")
    lines.append("-- 知识点 --")
    knowledge = report["knowledge"]
    lines.append(f"  覆盖 {knowledge['covered']}/{knowledge['total']}（{knowledge['coverage']:.1%}）"
                 f" · 单点最大占比 {knowledge['max_share']:.1%}")
    if knowledge["top"]:
        lines.append("  题量 Top: " + " · ".join(f"{item['kc_id']}={item['problems']}" for item in knowledge["top"][:5]))
    lines.append("")
    lines.append("-- DAG 孤点 --")
    lines.append(f"  既无前置也无后继: {len(report['dag']['isolated'])} 个")
    if report["dag"]["isolated"]:
        lines.append("    " + ", ".join(report["dag"]["isolated"][:12]))
    lines.append(f"  无题覆盖: {len(report['dag']['uncovered'])} 个")
    lines.append("")
    lines.append("-- 案例 --")
    lines.append(f"  {report['cases']['count']} 个: " + ", ".join(report["cases"]["ids"]))
    lines.append("")
    lines.append("-- 资产完整性 --")
    integrity = report["integrity"]
    problems: list[str] = []
    if integrity["unknown_kcs"]:
        problems.append(f"未知知识点 {integrity['unknown_kcs']}")
    if integrity["duplicate_problem_ids"]:
        problems.append(f"重复题目 ID {integrity['duplicate_problem_ids']}")
    if integrity["duplicate_kc_ids"]:
        problems.append(f"重复知识点 ID {integrity['duplicate_kc_ids']}")
    if integrity["missing_case_files"]:
        problems.append(f"案例文件缺失 {integrity['missing_case_files']}")
    if integrity["problems_without_chapter"]:
        problems.append(f"无法归章题目 {integrity['problems_without_chapter']}")
    lines.append("  " + ("；".join(problems) if problems else "OK（引用闭包 / ID 唯一 / 案例文件存在）"))
    if integrity["multi_chapter_problems"]:
        lines.append(f"  （跨章题目 {integrity['multi_chapter_problems']} 道，按最小章计入）")
    return "\n".join(lines)


FLOOR_KEYS: "dict[str, tuple[str, Callable[[dict[str, Any]], float], str]]" = {
    "chapters": (
        "有题的章节数",
        lambda report: sum(1 for data in report["chapters"].values() if data["problems"] > 0),
        ">=",
    ),
    "cite_rate": ("cite_id 覆盖率", lambda report: report["citations"]["rate"], ">="),
    "cases": ("案例数", lambda report: report["cases"]["count"], ">="),
    "steps_lt3_max": ("<3 步的题数", lambda report: report["steps"]["lt3"], "<="),
    "kc_coverage": ("知识点覆盖率", lambda report: report["knowledge"]["coverage"], ">="),
    "problems": ("题库规模", lambda report: report["problems"], ">="),
    "dag_nodes": ("DAG 节点数", lambda report: report["dag_nodes"], ">="),
}



def parse_floors(raw: "list[str]") -> "list[tuple[str, str, float, str]]":
    parsed: "list[tuple[str, str, float, str]]" = []
    for text in raw:
        if "=" not in text:
            raise ValueError(f"--floor 需要 KEY=VALUE，收到 {text!r}")
        key, value = text.split("=", 1)
        key = key.strip()
        if key not in FLOOR_KEYS:
            raise ValueError(f"未知 --floor 键 {key!r}；可用：{', '.join(FLOOR_KEYS)}")
        label, getter, op = FLOOR_KEYS[key]
        parsed.append((key, label, float(value), op))
    return parsed


def floor_failures(report: dict[str, Any], floors: "list[tuple[str, str, float, str]]") -> "list[str]":
    failures: list[str] = []
    for key, label, threshold, op in floors:
        actual = FLOOR_KEYS[key][1](report)
        ok = actual >= threshold if op == ">=" else actual <= threshold
        if not ok:
            failures.append(f"{label} {actual:g} 不满足 {op} {threshold:g}")
    return failures


def integrity_failures(report: dict[str, Any]) -> "list[str]":
    integrity = report["integrity"]
    failures: list[str] = []
    if integrity["unknown_kcs"]:
        failures.append(f"题目引用了 DAG 里不存在的知识点：{integrity['unknown_kcs'][:5]}")
    if integrity["duplicate_problem_ids"]:
        failures.append(f"题目 ID 重复：{integrity['duplicate_problem_ids'][:5]}")
    if integrity["duplicate_kc_ids"]:
        failures.append(f"知识点 ID 重复：{integrity['duplicate_kc_ids'][:5]}")
    if integrity["missing_case_files"]:
        failures.append(f"案例索引引用了不存在的文件：{integrity['missing_case_files'][:5]}")
    if integrity["problems_without_chapter"]:
        failures.append(f"{integrity['problems_without_chapter']} 道题无法归到第 1–9 章")
    return failures


def main(argv: "list[str] | None" = None) -> int:
    _utf8_stdout()
    parser = argparse.ArgumentParser(prog="scripts/content_report.py", description="内容覆盖报告（只读 content/）")
    parser.add_argument("--content-dir", type=Path, default=DEFAULT_CONTENT, help="内容资产目录（默认 content/）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--check", action="store_true", help="检查资产自洽性（引用闭包 / ID 唯一 / 案例文件）")
    parser.add_argument(
        "--floor",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="覆盖地板，可重复；键：" + " / ".join(FLOOR_KEYS),
    )
    args = parser.parse_args(argv)

    content_dir = args.content_dir.resolve()
    if not (content_dir / "problems.json").exists() or not (content_dir / "dag.json").exists():
        print(f"[FAIL] {content_dir} 缺少 problems.json 或 dag.json", file=sys.stderr)
        return 2
    try:
        floors = parse_floors(args.floor)
    except ValueError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2

    report = build_report(content_dir)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))

    failures: list[str] = []
    if args.check:
        failures.extend(integrity_failures(report))
    if floors:
        failures.extend(floor_failures(report, floors))

    if failures:
        print("", file=sys.stderr)
        print("[FAIL] 检查未通过：", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    if args.check or floors:
        print("", file=sys.stderr)
        print("[PASS] 检查通过（--check 只查自洽；地板按 --floor 显式值）", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

