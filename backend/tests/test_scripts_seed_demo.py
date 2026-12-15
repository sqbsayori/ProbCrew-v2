"""`scripts/seed_demo.py` 的用例 —— 演示数据必须**真写进库并能读回**。

为什么用子进程
--------------
脚本自己会 `db.initialize()` 并按 `PROBCREW_DB_PATH` 选库；用子进程跑才是真实调用路径，
也能顺便验证 `--reset` 的幂等语义（重复执行不叠加数据）。

★ Windows 注意：子进程显式 `PYTHONIOENCODING=utf-8` + 父进程 `encoding="utf-8"`，
否则 GBK/UTF-8 解码错位会把正常输出读成乱码。
"""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "seed_demo.py"
TABLES = ("student_attempt", "student_hint_log", "student_qa_log", "student_mastery")


def _run(db: Path, *args: str) -> "subprocess.CompletedProcess[str]":
    env = dict(os.environ)
    env["PROBCREW_DB_PATH"] = str(db)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def _counts(db: Path) -> "dict[str, int]":
    conn = sqlite3.connect(db)
    try:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }
    finally:
        conn.close()


def test_seed_demo_writes_attempts_hints_qa_and_mastery(tmp_path: Path) -> None:
    db = tmp_path / "demo.sqlite"
    result = _run(db, "--password", "demo-123456", "--count", "8")
    assert result.returncode == 0, result.stderr

    counts = _counts(db)
    assert counts["student_attempt"] == 8
    assert counts["student_hint_log"] >= 1
    assert counts["student_qa_log"] == 3
    assert counts["student_mastery"] > 0

    conn = sqlite3.connect(db)
    try:
        wrong = conn.execute(
            "SELECT COUNT(*) FROM student_attempt WHERE correct = 0"
        ).fetchone()[0]
        hinted = conn.execute(
            "SELECT COUNT(*) FROM student_attempt WHERE hint_used > 0"
        ).fetchone()[0]
    finally:
        conn.close()
    assert wrong >= 1, "演示数据必须包含错题，否则错题本没有内容"
    assert hinted >= 1, "演示数据必须包含用过提示的作答（F6/F14 的可视证据）"


def test_seed_demo_is_idempotent_only_with_reset(tmp_path: Path) -> None:
    db = tmp_path / "demo.sqlite"
    assert _run(db, "--password", "demo-123456", "--count", "8").returncode == 0

    refused = _run(db, "--password", "demo-123456", "--count", "8")
    assert refused.returncode == 2, "账号已存在且未加 --reset 时必须拒绝，避免数据叠加"
    assert _counts(db)["student_attempt"] == 8

    assert _run(db, "--password", "demo-123456", "--count", "8", "--reset").returncode == 0
    assert _counts(db)["student_attempt"] == 8, "--reset 后应重建而不是追加"
