"""独立教师案例目录、公开投影与用户学习进度。

案例正文是 ``content/cases`` 下的版本化只读资产；运行时只把经过白名单
投影的内容交给前端。正确选项、答对/答错反馈和解析始终留在服务端，检查题
通过独立端点判分，避免“前端不显示答案”但响应里已经泄露答案。
"""
from __future__ import annotations

import copy
import json
import sqlite3
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from app.core.config import load_settings
from app.core.errors import AppError
from app.learning import catalog

__all__ = [
    "case_catalog",
    "get_browse_state",
    "get_case",
    "reset_browse_state",
    "save_browse_state",
    "submit_checkpoint",
]

_CHECKPOINT_TYPES = frozenset({"step_check", "misconception_feedback"})
_DIFFICULTIES = frozenset({"intro", "intermediate", "advanced"})


@lru_cache(maxsize=16)
def _document(path: str, mtime_ns: int) -> "dict[str, Any]":
    del mtime_ns
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load(path: Path) -> "dict[str, Any]":
    if not path.is_file():
        raise AppError("dependency_unavailable", f"案例资产不存在：{path.name}")
    return _document(str(path), path.stat().st_mtime_ns)


def _root() -> Path:
    return load_settings().content_dir / "cases"


def _index() -> "dict[str, Any]":
    return _load(_root() / "index.json")


def _case_path(file_name: Any) -> Path:
    if not isinstance(file_name, str) or not file_name or Path(file_name).name != file_name:
        raise AppError("dependency_unavailable", "案例目录包含非法文件名")
    return _root() / file_name


def _validate_case(case: Mapping[str, Any]) -> None:
    required = (
        "contract_type", "case_id", "version", "title", "hook_question", "concept_ids",
        "difficulty", "steps", "evidence_query", "source_status", "renderer_version",
    )
    if any(key not in case for key in required) or case.get("contract_type") != "case_spec":
        raise AppError("dependency_unavailable", "案例内容不符合 case_spec 基本形状")
    if case.get("difficulty") not in _DIFFICULTIES or not case.get("steps"):
        raise AppError("dependency_unavailable", "案例难度或步骤为空")
    step_ids: set[str] = set()
    block_ids: set[str] = set()
    checkpoint_ids: set[str] = set()
    for step in case["steps"]:
        step_id = step.get("step_id")
        if not isinstance(step_id, str) or not step_id or step_id in step_ids:
            raise AppError("dependency_unavailable", "案例步骤 ID 缺失或重复")
        step_ids.add(step_id)
        for block in step.get("blocks", []):
            block_id = block.get("block_id")
            if block.get("type") != "narrative":
                if not isinstance(block_id, str) or not block_id or block_id in block_ids:
                    raise AppError("dependency_unavailable", "案例交互块 ID 缺失或重复")
                block_ids.add(block_id)
            if block.get("type") in _CHECKPOINT_TYPES:
                checkpoint_id = block.get("checkpoint_id")
                option_ids = {item.get("option_id") for item in block.get("options", [])}
                if not checkpoint_id or checkpoint_id in checkpoint_ids:
                    raise AppError("dependency_unavailable", "案例检查题 ID 缺失或重复")
                if block.get("correct_option_id") not in option_ids:
                    raise AppError("dependency_unavailable", "案例正确答案不在选项中")
                checkpoint_ids.add(checkpoint_id)


def _raw_case(case_id: str) -> "dict[str, Any]":
    item = next((entry for entry in _index().get("items", []) if entry.get("case_id") == case_id), None)
    if item is None:
        raise AppError("not_found", "案例不存在")
    case = _load(_case_path(item.get("file")))
    if case.get("case_id") != case_id:
        raise AppError("dependency_unavailable", "案例目录与案例正文不一致")
    _validate_case(case)
    return case


def _formula(formula_id: Any) -> "dict[str, Any] | None":
    if not isinstance(formula_id, str):
        return None
    return catalog.find_formula_by_id(formula_id)


def _public_block(block: Mapping[str, Any]) -> "dict[str, Any]":
    public = copy.deepcopy(dict(block))
    if public.get("type") in _CHECKPOINT_TYPES:
        public.pop("correct_option_id", None)
        public.pop("feedback_correct", None)
        public.pop("feedback_incorrect", None)
        public.pop("explanation", None)
    if public.get("type") == "formula_reveal":
        formula = _formula(public.get("formula_id"))
        if formula is None:
            raise AppError("dependency_unavailable", "案例引用了不存在的公式")
        public["formula_name"] = formula.get("name", "")
        public["latex"] = formula.get("latex", "")
        public["conditions"] = formula.get("conditions", "")
    return public


def _public_case(case: Mapping[str, Any]) -> "dict[str, Any]":
    public = {key: copy.deepcopy(value) for key, value in case.items() if key != "steps"}
    public["steps"] = [
        {
            "step_id": step["step_id"],
            "title": step["title"],
            "blocks": [_public_block(block) for block in step.get("blocks", [])],
        }
        for step in case["steps"]
    ]
    return public


def _default_browse_state(case: Mapping[str, Any]) -> "dict[str, Any]":
    return {
        "case_id": case["case_id"],
        "case_version": case["version"],
        "current_step_id": case["steps"][0]["step_id"],
        "visited_step_ids": [],
        "prediction_choice": None,
        "parameter_snapshot": {},
        "hint_count": 0,
        "started_at": None,
        "updated_at": None,
    }


def _sequential_steps(step_ids: "list[str]", values: Any) -> "list[str]":
    requested = {item for item in values if isinstance(item, str)} if isinstance(values, list) else set()
    visited: list[str] = []
    for step_id in step_ids:
        if step_id not in requested:
            break
        visited.append(step_id)
    return visited


def _browse_state_from_row(row: sqlite3.Row | None, case: Mapping[str, Any]) -> "dict[str, Any]":
    if row is None or row["case_version"] != case["version"]:
        return _default_browse_state(case)
    steps = case["steps"]
    step_ids = [step["step_id"] for step in steps]
    try:
        raw_visited = json.loads(row["completed_step_ids"])
        parameters = json.loads(row["parameter_snapshot"])
    except (TypeError, json.JSONDecodeError):
        raw_visited, parameters = [], {}
    if not isinstance(parameters, dict):
        parameters = {}
    visited = _sequential_steps(step_ids, raw_visited)
    current = row["current_step_id"]
    if current not in step_ids or step_ids.index(current) > len(visited):
        current = step_ids[min(len(visited), len(step_ids) - 1)]
    return {
        "case_id": row["case_id"],
        "case_version": row["case_version"],
        "current_step_id": current,
        "visited_step_ids": visited,
        "prediction_choice": row["prediction_choice"],
        "parameter_snapshot": parameters,
        "hint_count": int(row["hint_count"]),
        "started_at": row["started_at"],
        "updated_at": row["updated_at"],
    }


def get_browse_state(conn: sqlite3.Connection, user_id: str, case_id: str) -> "dict[str, Any]":
    case = _raw_case(case_id)
    row = conn.execute(
        "SELECT * FROM student_case_progress WHERE user_id=? AND case_id=?",
        (user_id, case_id),
    ).fetchone()
    return _browse_state_from_row(row, case)


def get_case(conn: sqlite3.Connection, user_id: str, case_id: str) -> "dict[str, Any]":
    case = _raw_case(case_id)
    return {
        "case": _public_case(case),
        "browse_state": get_browse_state(conn, user_id, case_id),
        "checkpoint_results": _checkpoint_results(conn, user_id, case),
    }


def case_catalog(
    *,
    query: str = "",
    kc_id: str = "",
    difficulty: str = "",
) -> "dict[str, Any]":
    if difficulty and difficulty not in _DIFFICULTIES:
        raise AppError("invalid_argument", "难度筛选不合法", {"field": "difficulty"})
    needle = query.strip().lower()
    tokens = [token for token in needle.split() if token]
    items = []
    for entry in _index().get("items", []):
        case = _raw_case(str(entry.get("case_id", "")))
        if kc_id and kc_id not in case.get("concept_ids", []):
            continue
        if difficulty and case.get("difficulty") != difficulty:
            continue
        haystack = " ".join((case.get("title", ""), case.get("hook_question", ""), case.get("summary", ""), " ".join(case.get("concept_ids", [])))).lower()
        if tokens and any(token not in haystack for token in tokens):
            continue
        items.append({
            "case_id": case["case_id"],
            "title": case["title"],
            "display_label": case["display_label"],
            "hook_question": case["hook_question"],
            "summary": case["summary"],
            "difficulty": case["difficulty"],
            "estimated_minutes": case["estimated_minutes"],
            "step_count": len(case["steps"]),
            "concept_ids": case["concept_ids"],
            "attributes": case["attributes"],
        })
    return {"version": _index().get("rev", ""), "items": items}


def _valid_snapshot(value: Any) -> "dict[str, Any]":
    if not isinstance(value, dict) or len(value) > 20:
        raise AppError("invalid_argument", "参数快照不合法", {"field": "parameter_snapshot"})
    allowed_types = (str, int, float, bool, type(None))
    if any(not isinstance(item, allowed_types) for item in value.values()):
        raise AppError("invalid_argument", "参数快照只能保存标量", {"field": "parameter_snapshot"})
    return value


def save_browse_state(
    conn: sqlite3.Connection,
    user_id: str,
    case_id: str,
    payload: Mapping[str, Any],
) -> "dict[str, Any]":
    case = _raw_case(case_id)
    step_ids = [step["step_id"] for step in case["steps"]]
    current = payload.get("current_step_id")
    visited = _sequential_steps(step_ids, payload.get("visited_step_ids", []))
    if current not in step_ids or step_ids.index(current) > len(visited):
        current = step_ids[min(len(visited), len(step_ids) - 1)]
    snapshot = _valid_snapshot(payload.get("parameter_snapshot") or {})
    hint_count = int(payload.get("hint_count", 0))
    if hint_count < 0 or hint_count > 1000:
        raise AppError("invalid_argument", "提示次数不合法", {"field": "hint_count"})
    now = time.time()
    existing = conn.execute(
        "SELECT started_at FROM student_case_progress WHERE user_id=? AND case_id=?",
        (user_id, case_id),
    ).fetchone()
    started_at = float(existing["started_at"]) if existing else now
    conn.execute(
        "INSERT INTO student_case_progress"
        " (user_id,case_id,case_version,status,current_step_id,completed_step_ids,"
        " prediction_choice,parameter_snapshot,hint_count,started_at,updated_at,completed_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(user_id,case_id) DO UPDATE SET"
        " case_version=excluded.case_version,status=excluded.status,current_step_id=excluded.current_step_id,"
        " completed_step_ids=excluded.completed_step_ids,prediction_choice=excluded.prediction_choice,"
        " parameter_snapshot=excluded.parameter_snapshot,hint_count=excluded.hint_count,"
        " updated_at=excluded.updated_at,completed_at=excluded.completed_at",
        (
            user_id, case_id, case["version"], "in_progress",
            current, json.dumps(visited, ensure_ascii=False), payload.get("prediction_choice"),
            json.dumps(snapshot, ensure_ascii=False), hint_count, started_at, now,
            None,
        ),
    )
    conn.commit()
    return get_browse_state(conn, user_id, case_id)


def reset_browse_state(conn: sqlite3.Connection, user_id: str, case_id: str) -> None:
    """清空该用户在当前案例的浏览状态与检查尝试，使选项、反馈和步骤完成依据一起复位。"""
    _raw_case(case_id)
    conn.execute(
        "DELETE FROM student_case_attempt WHERE user_id=? AND case_id=?",
        (user_id, case_id),
    )
    conn.execute(
        "DELETE FROM student_case_progress WHERE user_id=? AND case_id=?",
        (user_id, case_id),
    )
    conn.commit()


def _checkpoint(case: Mapping[str, Any], checkpoint_id: str) -> "tuple[str, dict[str, Any]]":
    for step in case["steps"]:
        for block in step.get("blocks", []):
            if block.get("type") in _CHECKPOINT_TYPES and block.get("checkpoint_id") == checkpoint_id:
                return str(step["step_id"]), block
    raise AppError("not_found", "检查题不存在")


def _checkpoint_results(
    conn: sqlite3.Connection, user_id: str, case: Mapping[str, Any]
) -> "list[dict[str, Any]]":
    rows = conn.execute(
        "SELECT * FROM student_case_attempt WHERE user_id=? AND case_id=? AND case_version=?"
        " ORDER BY created_at DESC, attempt_id DESC",
        (user_id, case["case_id"], case["version"]),
    ).fetchall()
    latest: dict[str, sqlite3.Row] = {}
    for row in rows:
        latest.setdefault(str(row["checkpoint_id"]), row)
    results = []
    for step in case["steps"]:
        for block in step.get("blocks", []):
            checkpoint_id = block.get("checkpoint_id")
            row = latest.get(str(checkpoint_id)) if checkpoint_id else None
            if row is None:
                continue
            correct = bool(row["correct"])
            results.append({
                "attempt_id": row["attempt_id"],
                "case_id": case["case_id"],
                "case_version": case["version"],
                "checkpoint_id": row["checkpoint_id"],
                "answer_id": row["answer_id"],
                "correct": correct,
                "hint_used": bool(row["hint_used"]),
                "feedback": block["feedback_correct"] if correct else block["feedback_incorrect"],
                "explanation": block["explanation"],
                "created_at": row["created_at"],
            })
    return results


def submit_checkpoint(
    conn: sqlite3.Connection,
    user_id: str,
    case_id: str,
    checkpoint_id: str,
    payload: Mapping[str, Any],
) -> "dict[str, Any]":
    case = _raw_case(case_id)
    step_id, checkpoint = _checkpoint(case, checkpoint_id)
    answer_id = payload.get("answer_id")
    if answer_id not in {item.get("option_id") for item in checkpoint.get("options", [])}:
        raise AppError("invalid_argument", "答案选项不存在", {"field": "answer_id"})
    correct = answer_id == checkpoint.get("correct_option_id")
    attempt_id = f"caseatt_{uuid.uuid4().hex[:16]}"
    created_at = time.time()
    conn.execute(
        "INSERT INTO student_case_attempt"
        " (attempt_id,user_id,case_id,case_version,step_id,checkpoint_id,answer_id,correct,hint_used,created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            attempt_id, user_id, case_id, case["version"], step_id, checkpoint_id,
            answer_id, int(correct), int(bool(payload.get("hint_used"))), created_at,
        ),
    )
    conn.commit()
    return {
        "attempt_id": attempt_id,
        "case_id": case_id,
        "case_version": case["version"],
        "checkpoint_id": checkpoint_id,
        "answer_id": answer_id,
        "correct": correct,
        "hint_used": bool(payload.get("hint_used")),
        "feedback": checkpoint["feedback_correct"] if correct else checkpoint["feedback_incorrect"],
        "explanation": checkpoint["explanation"],
        "created_at": created_at,
    }
