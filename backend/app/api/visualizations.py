"""概率可视化目录与个人资产 API。"""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Path, Query

from app.api.deps import get_conn, password_gate
from app.api.schemas import (
    VisualizationPreferencePatch,
    VisualizationSaveRequest,
    VisualizationUpdateRequest,
)
from app.identity import audit
from app.identity.auth import AuthContext
from app.learning import visualization

__all__ = ["router"]
router = APIRouter(tags=["概率可视化"])


@router.get("/api/visualizations/catalog")
def read_catalog(
    context: AuthContext = Depends(password_gate("visualization")),
) -> "dict[str, Any]":
    return visualization.visualization_catalog()


@router.get("/api/me/preferences")
def read_preferences(
    context: AuthContext = Depends(password_gate("visualization")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    return visualization.get_preferences(conn, context.user_id)


@router.patch("/api/me/preferences")
def update_preferences(
    payload: VisualizationPreferencePatch,
    context: AuthContext = Depends(password_gate("visualization")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    result = visualization.set_preferences(
        conn, context.user_id, payload.allow_personal_visualization_recall
    )
    audit.write_audit(
        conn,
        actor_id=context.user_id,
        actor_role=context.role,
        action="update_visualization_preference",
        target_id=context.user_id,
        detail={"allow_personal_visualization_recall": payload.allow_personal_visualization_recall},
    )
    return result


@router.get("/api/me/visualizations")
def list_personal_visualizations(
    q: str = Query(default="", max_length=200),
    kind: str = Query(default="", max_length=64),
    distribution: str = Query(default="", max_length=64),
    kc_id: str = Query(default="", max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: "str | None" = Query(default=None, max_length=256),
    context: AuthContext = Depends(password_gate("visualization")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    return visualization.list_assets(
        conn,
        context.user_id,
        query=q,
        kind=kind,
        distribution=distribution,
        kc_id=kc_id,
        limit=limit,
        cursor=cursor,
    )


@router.post("/api/me/visualizations", status_code=201)
def save_personal_visualization(
    payload: VisualizationSaveRequest,
    context: AuthContext = Depends(password_gate("visualization")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    item, created = visualization.save_asset(conn, context.user_id, payload.model_dump())
    if created:
        audit.write_audit(
            conn,
            actor_id=context.user_id,
            actor_role=context.role,
            action="save_visualization_asset",
            target_id=context.user_id,
            detail={"asset_id": item["asset_id"], "revision": item["revision"]},
        )
    return item


@router.get("/api/me/visualizations/{asset_id}")
def read_personal_visualization(
    asset_id: str = Path(pattern=r"^vizusr_[0-9a-f]{16}$", max_length=64),
    context: AuthContext = Depends(password_gate("visualization")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    return visualization.get_asset(conn, context.user_id, asset_id)


@router.patch("/api/me/visualizations/{asset_id}")
def update_personal_visualization(
    payload: VisualizationUpdateRequest,
    asset_id: str = Path(pattern=r"^vizusr_[0-9a-f]{16}$", max_length=64),
    context: AuthContext = Depends(password_gate("visualization")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> "dict[str, Any]":
    item = visualization.update_asset(conn, context.user_id, asset_id, payload.model_dump())
    audit.write_audit(
        conn,
        actor_id=context.user_id,
        actor_role=context.role,
        action="update_visualization_asset",
        target_id=context.user_id,
        detail={"asset_id": asset_id, "revision": item["revision"]},
    )
    return item


@router.delete("/api/me/visualizations/{asset_id}", status_code=204)
def delete_personal_visualization(
    asset_id: str = Path(pattern=r"^vizusr_[0-9a-f]{16}$", max_length=64),
    context: AuthContext = Depends(password_gate("visualization")),
    conn: sqlite3.Connection = Depends(get_conn),
) -> None:
    visualization.delete_asset(conn, context.user_id, asset_id)
    audit.write_audit(
        conn,
        actor_id=context.user_id,
        actor_role=context.role,
        action="delete_visualization_asset",
        target_id=context.user_id,
        detail={"asset_id": asset_id},
    )
