from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _script():
    path = REPO_ROOT / "scripts" / "ingest_lecturenote.py"
    spec = importlib.util.spec_from_file_location("ingest_lecturenote_under_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _source(tmp_path: Path, *, license_text: str = "CC-BY-4.0") -> Path:
    source = tmp_path / "source"
    source.mkdir()
    (source / "README.md").write_text(f"License: {license_text}\n", encoding="utf-8")
    sections = []
    for chapter in range(1, 8):
        sections.append(
            f"\\section{{第{chapter}章笔记}}\n"
            f"第{chapter}章定义：条件概率与独立事件。\n\n"
            "\\begin{theorem}[乘法公式]\nP(AB)=P(A)P(B|A).\n\\end{theorem}\n"
            "\\begin{proof}\n由条件概率定义直接得到。\n\\end{proof}\n"
        )
        sections.append(
            f"\\section{{第{chapter}章习题}}\n"
            f"\\begin{{exercise}}{chapter}.1 求条件概率。\\end{{exercise}}\n"
            "\\begin{solution}由定义计算。\\end{solution}\n"
        )
    (source / "lecturenote.tex").write_text("\n".join(sections), encoding="utf-8")
    return source


def test_ingest_note_and_exercise_sections_and_writes_citations(tmp_path: Path) -> None:
    script = _script()
    out = tmp_path / "corpus"
    manifest = script.ingest(_source(tmp_path), out, revision="abc123")
    assert manifest["chapters"] == 7
    assert manifest["sections"] == 14
    assert manifest["chunks"] == 14
    assert manifest["license"] == "CC-BY-4.0"
    docs = sorted(out.rglob("*.md"))
    assert len(docs) == 14
    note = next(path for path in docs if path.name.startswith("note-"))
    text = note.read_text(encoding="utf-8")
    assert "cite_id: probnote-c01-n001" in text
    assert "source_rev: abc123" in text
    assert "【定理（乘法公式）】" in text
    exercise = next(path for path in docs if path.name.startswith("exercise-"))
    assert "【习题】" in exercise.read_text(encoding="utf-8")
    assert "【解答】" in exercise.read_text(encoding="utf-8")
    assert "source_kind: exercise" in exercise.read_text(encoding="utf-8")
    saved = json.loads((out / ".ingest.json").read_text(encoding="utf-8"))
    assert saved["excluded"] == ["simulation"]


def test_ingest_rejects_unknown_license(tmp_path: Path) -> None:
    script = _script()
    source = _source(tmp_path, license_text="All rights reserved")
    try:
        script.ingest(source, tmp_path / "corpus", revision="abc123")
    except ValueError as exc:
        assert "CC-BY-4.0" in str(exc)
    else:
        raise AssertionError("未知许可必须拒绝汇入")


def test_exercise_question_and_solution_stay_in_the_same_unit() -> None:
    script = _script()
    text = script.tex_to_text(
        "\\begin{exercise}求条件概率。\\end{exercise}\n"
        "\\begin{solution}由定义计算。\\end{solution}\n"
        "\\begin{exercise}求独立事件的概率。\\end{exercise}\n"
        "\\begin{solution}由乘法公式计算。\\end{solution}"
    )

    units = script.split_exercise_units(text)

    assert len(units) == 2
    assert "求条件概率" in units[0] and "由定义计算" in units[0]
    assert "求独立事件的概率" in units[1] and "由乘法公式计算" in units[1]
