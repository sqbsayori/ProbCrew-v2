#!/usr/bin/env python3
"""`scripts/seed_demo.py` —— 演示种子数据（只写 L2 运行库，不碰内容资产）。

为什么需要它
------------
交付/答辩时最常见的尴尬：**新库是空的** —— 学生登录后错题本、进度、问答全空白，
演示只能现场手搓数据。本脚本用**真实内容资产**（`content/problems.json` 的题、
`content/dag.json` 的章节归属、`content/mistakes.json` 的错因）造一批**可解释**的演示数据：

- 1 个演示学生（随机密码只打印一次，或 `--password` 指定）；
- N 道题的作答记录（默认 20）：约 3/4 正确、1/4 错误，其中 3 道用了提示；
- 错误作答挂上**同知识点的错因**（错题本/掌握度能读回）；
- 3 条问答流水（mock + loopback，不产生外传）。

用法
----
    python scripts/seed_demo.py                 # 建号并造数据
    python scripts/seed_demo.py --reset         # 清空该演示学生的数据后重建
    python scripts/seed_demo.py --password demo-123456 --count 20

★ 只写 `PROBCREW_DB_PATH` 指向的 L2 库；**不写** `content/`、**不建**管理员、
  **不发起任何模型调用**。
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core import db  # noqa: E402
from app.identity import users  # noqa: E402
from app.learning import store  # noqa: E402

CONTENT = ROOT / "content"
DEFAULT_USERNAME = "demo_student"


def _load(name: str) -> dict[str, Any]:
    return json.loads((CONTENT / name).read_text(encoding="utf-8"))


def _chapter_by_kc() -> dict[str, int]:
    dag = _load("dag.json")
    return {str(item["kc_id"]): int(item.get("chapter") or 0) for item in dag["items"]}


def _pick_problems(
    problems: list[dict[str, Any]], chapter_of: dict[str, int], limit: int
) -> list[dict[str, Any]]:
    """按章节轮转取题：保证演示数据覆盖多章，而不是全压在 ch05。"""
    buckets: dict[int, list[dict[str, Any]]] = {}
    for item in problems:
        if not item.get("gradable"):
            continue
        chapters = [chapter_of.get(str(kc), 0) for kc in (item.get("kc_ids") or [])]
        chapters = [c for c in chapters if 1 <= c <= 7]
        if not chapters:
            continue
        buckets.setdefault(min(chapters), []).append(item)

    picked: list[dict[str, Any]] = []
    while len(picked) < limit and any(buckets.values()):
        for chapter in sorted(buckets):
            if buckets[chapter] and len(picked) < limit:
                picked.append(buckets[chapter].pop(0))
    return picked


def _mistake_for(kc_ids: list[str], mistakes: list[dict[str, Any]]) -> dict[str, Any] | None:
    wanted = set(kc_ids)
    for mistake in mistakes:
        if wanted & set(mistake.get("kc_ids") or []):
            return mistake
    return None


def _wrong_answer(expected: str) -> str:
    text = str(expected).strip()
    return "1" if text in {"0", "0.0"} else "0"


def main() -> int:
    ap = argparse.ArgumentParser(description="生成演示学生与作答/问答数据（只写 L2 库）")
    ap.add_argument("--username", default=DEFAULT_USERNAME)
    ap.add_argument("--password", default="", help="留空则随机生成并打印一次")
    ap.add_argument("--count", type=int, default=20, help="作答条数（默认 20）")
    ap.add_argument("--reset", action="store_true", help="先清空该学生的数据再重建")
    args = ap.parse_args()

    problems_doc = _load("problems.json")
    problems = problems_doc["items"]
    mistakes = _load("mistakes.json")["items"]
    chapter_of = _chapter_by_kc()
    picked = _pick_problems(problems, chapter_of, max(1, args.count))
    if not picked:
        print("✘ 没有可用的可判定题目（content/problems.json 为空或全部不可判定）", file=sys.stderr)
        return 2

    conn = db.initialize()
    try:
        existing = users.find_by_username(conn, args.username)
        if existing is not None and not args.reset:
            print(
                f"✘ 账号 {args.username} 已存在。要重建演示数据请加 --reset"
                "（只清该学生数据，不删账号）",
                file=sys.stderr,
            )
            return 2

        if existing is not None:
            removed = store.delete_user_data(conn, existing["user_id"])
            user_id = existing["user_id"]
            password = None
            print(f"· 已清空 {args.username} 的旧数据：{removed}")
        else:
            password = args.password or secrets.token_urlsafe(9)
            created = users.create_user(
                conn,
                username=args.username,
                password=password,
                display_name="演示学生",
                role="student",
                created_by="seed_demo",
                must_change_pw=False,
            )
            user_id = created["user_id"]

        now = time.time()
        session_id = f"demo_{int(now)}"
        hinted = {2: 1, 5: 2, 7: 1}  # 第 2/7 题用 1 次提示，第 5 题用 2 次
        for index, item in enumerate(picked):
            correct = index % 4 != 0
            hint_used = hinted.get(index, 0)
            created = now - (len(picked) - index) * 3600
            for level in range(1, hint_used + 1):
                store.record_hint(
                    conn,
                    user_id=user_id,
                    item_id=str(item["prob_id"]),
                    session_id=session_id,
                    level=level,
                    now=created,
                )
            mistake = None if correct else _mistake_for(list(item.get("kc_ids") or []), mistakes)
            result = {
                "graded": True,
                "correct": correct,
                "score": 1.0 if correct else 0.0,
                "mistake_id": mistake["mp_id"] if mistake else None,
                "mistake_matched": bool(mistake),
            }
            store.record_attempt(
                conn,
                user_id=user_id,
                item=item,
                answer=str(item["expected"]) if correct else _wrong_answer(str(item["expected"])),
                session_id=session_id,
                duration_ms=30_000 + index * 1_500,
                result=result,
                hint_used=hint_used,
                attempt_no=1,
                asset_version=str(problems_doc.get("rev") or "problems-demo"),
                now=created,
            )

        qa_samples = [
            ("什么是条件概率？", "条件概率 P(A|B) 表示在 B 已发生的条件下 A 发生的概率。"),
            ("贝叶斯公式怎么用？", "先算全概率分母，再用先验乘似然除以分母得到后验。"),
            ("中心极限定理说明什么？", "样本量足够大时，样本均值近似服从正态分布。"),
        ]
        for index, (question, answer) in enumerate(qa_samples):
            qa_id = f"qa_demo_{int(now)}_{index}"
            store.record_qa_start(
                conn,
                qa_id=qa_id,
                user_id=user_id,
                query=question,
                provider="mock",
                model="mock",
                egress="loopback",
                created_at=now - (len(qa_samples) - index) * 600,
            )
            store.finish_qa(conn, qa_id, answer)

        counts = {
            table: conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            for table in (
                "student_attempt",
                "student_hint_log",
                "student_qa_log",
                "student_mastery",
            )
        }
    finally:
        conn.close()

    print("=" * 60)
    print("  演示数据已生成")
    print("=" * 60)
    print(f"  用户名 : {args.username}")
    if password:
        print(f"  密  码 : {password}   ← 只打印一次，请立刻记录")
    else:
        print("  密  码 : （沿用原密码，未修改）")
    print(f"  作答   : {counts['student_attempt']} 条")
    print(f"  提示   : {counts['student_hint_log']} 条")
    print(f"  问答   : {counts['student_qa_log']} 条")
    print(f"  掌握度 : {counts['student_mastery']} 个知识点")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
