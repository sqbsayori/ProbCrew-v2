"""独立案例目录、教师案例详情、学习进度与检查题判分 API。"""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Path, Query

from app.api.deps import get_conn, password_gate
from app.api.schemas import CaseBrowseStateUpdate, CaseCheckpointAttempt
from app.identity.auth import AuthContext
from app.learning import cases

__all__ = ["router"]
router = APIRouter(tags=["案例"])

_CASE_ID = r"^case_[a-z0-9_]+$"
_CHECKPOINT_ID = r"^[a-z][a-z0-9_]*$"


@router.get("/api/cases/catalog")
def read_case_catalog(
    q: str = Query(default="", max_length=200),
    kc_id: str = Query(default="", max_length=64),
    difficulty: str = Query(default="", max_length=16),
    context: AuthContext = Depends(password_gate("knowledge")),
) -> "dict[str, Any]":
    del context
    return cases.case_catalog(query=q, kc_id=kc_id, difficulty=difficulty)


@router.get("/api/cases/{case_id}")
def read_case(
    case_id: str = Path(pattern=_CASE_ID, max_length=128),
    context: AuthContext = Depends(password_gate("knowledge")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    return cases.get_case(conn, context.user_id, case_id)


@router.put("/api/me/cases/{case_id}/browse-state")
def update_case_browse_state(
    payload: CaseBrowseStateUpdate,
    case_id: str = Path(pattern=_CASE_ID, max_length=128),
    context: AuthContext = Depends(password_gate("knowledge")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    return cases.save_browse_state(conn, context.user_id, case_id, payload.model_dump())


@router.delete("/api/me/cases/{case_id}/browse-state", status_code=204)
def reset_case_browse_state(
    case_id: str = Path(pattern=_CASE_ID, max_length=128),
    context: AuthContext = Depends(password_gate("knowledge")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> None:
    cases.reset_browse_state(conn, context.user_id, case_id)


@router.post("/api/me/cases/{case_id}/checkpoints/{checkpoint_id}/attempts")
def submit_case_checkpoint(
    payload: CaseCheckpointAttempt,
    case_id: str = Path(pattern=_CASE_ID, max_length=128),
    checkpoint_id: str = Path(pattern=_CHECKPOINT_ID, max_length=64),
    context: AuthContext = Depends(password_gate("knowledge")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    return cases.submit_checkpoint(
        conn, context.user_id, case_id, checkpoint_id, payload.model_dump()
    )
