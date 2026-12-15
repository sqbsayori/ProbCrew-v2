"""`scripts/content_report.py` 的用例 —— 报告必须**从资产推导**，且 `--check` / `--floor` 要真的能红。

★ 为什么用 `--content-dir` 造小资产：真实 `content/` 会随 S5 补齐而变化，
  用例不该把"ch08 现在是 0"这种**阶段性事实**写死；派生逻辑与判红逻辑才是不变量。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "content_report.py"


def _run(*args: str) -> "subprocess.CompletedProcess[str]":
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def _fixture(tmp_path: Path, *, kc_id: str = "kc_a", chapter: int = 1, steps: int = 2, cite: "str | None" = None) -> Path:
    content = tmp_path / "content"
    (content / "cases").mkdir(parents=True)
    (content / "dag.json").write_text(
        json.dumps({"items": [{"kc_id": "kc_a", "name": "A", "chapter": chapter, "depends_on": []}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (content / "problems.json").write_text(
        json.dumps({
            "items": [{
                "prob_id": "p1",
                "kc_ids": [kc_id],
                "difficulty": 2,
                "solution": {"steps": [{"explanation": "x"}] * steps, "cite_id": cite},
            }]
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    (content / "cases" / "index.json").write_text(
        json.dumps({"items": [{"case_id": "c1", "file": "c1.json"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (content / "cases" / "c1.json").write_text("{}", encoding="utf-8")
    return content


def test_report_derives_chapter_from_kc_and_step_shortfall(tmp_path: Path) -> None:
    content = _fixture(tmp_path, chapter=8, steps=2)
    result = _run("--content-dir", str(content), "--json")
    assert result.returncode == 0, result.stderr

    report = json.loads(result.stdout)
    assert report["problems"] == 1
    assert report["chapters"]["8"]["problems"] == 1, "章节必须由 kc_ids → dag.chapter 推导"
    assert report["steps"]["lt3"] == 1
    assert report["steps"]["min"] == 2
    assert report["citations"]["with_cite"] == 0
    assert report["knowledge"]["coverage"] == 1.0


def test_check_is_integrity_only_and_floor_is_explicit(tmp_path: Path) -> None:
    content = _fixture(tmp_path)

    assert _run("--content-dir", str(content), "--check").returncode == 0

    below = _run("--content-dir", str(content), "--floor", "chapters=9")
    assert below.returncode == 1
    assert "有题的章节数" in below.stderr

    okay = _run(
        "--content-dir", str(content),
        "--floor", "chapters=1", "--floor", "cases=1", "--floor", "cite_rate=0",
    )
    assert okay.returncode == 0, okay.stderr


def test_check_catches_unknown_knowledge_point(tmp_path: Path) -> None:
    content = _fixture(tmp_path, kc_id="kc_missing")
    result = _run("--content-dir", str(content), "--check")
    assert result.returncode == 1
    assert "不存在的知识点" in result.stderr


def test_check_catches_missing_case_file(tmp_path: Path) -> None:
    content = _fixture(tmp_path)
    (content / "cases" / "c1.json").unlink()
    result = _run("--content-dir", str(content), "--check")
    assert result.returncode == 1
    assert "案例索引引用了不存在的文件" in result.stderr


def test_real_content_report_is_parseable_and_honest() -> None:
    result = _run("--json")
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)

    assert report["problems"] >= 30, "docs/01 F20 的题库下界"
    assert set(report["chapters"]) == {str(ch) for ch in range(1, 10)}
    assert report["cases"]["count"] >= 1
    assert 0.0 <= report["citations"]["rate"] <= 1.0
    assert report["steps"]["lt3"] <= report["problems"]
