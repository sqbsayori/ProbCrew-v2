"""综合学习助手配置与 Agent SSE 入口。"""
from __future__ import annotations

import time
import uuid
from typing import Any, AsyncIterator

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse

from app.api.deps import get_conn, password_gate
from app.api.model_access import checked_credential, checked_endpoint
from app.api.schemas import AssistantTurnRequest
from app.core import db
from app.core.config import load_settings
from app.core.errors import AppError
from app.graph.agent_tools import build_agent_tool_registry
from app.graph.assistant_graph import ASSISTANT_GRAPH, AgentRuntime
from app.graph.assistant_runner import stream_assistant_turn
from app.graph.events import FrameSink, encode_frame
from app.graph.runner import CHAT_SLOTS
from app.identity.auth import AuthContext
from app.learning import store

__all__ = ["router"]

router = APIRouter(tags=["综合助手"])


@router.get("/api/assistant/config")
def assistant_config(context: AuthContext = Depends(password_gate("assistant"))) -> "dict[str, Any]":
    del context
    return {"mode": load_settings().assistant_mode}


def _start_runtime(
    payload: AssistantTurnRequest,
    context: AuthContext,
    config: Any,
    credential: str,
    conn,
) -> "tuple[AgentRuntime, str, Any]":
    lease = CHAT_SLOTS.try_acquire()
    if lease is None:
        raise AppError("server_busy", "当前提问人数较多，请稍后重试")
    turn_id = f"turn_{uuid.uuid4().hex[:12]}"
    try:
        store.record_qa_start(
            conn, qa_id=turn_id, user_id=context.user_id, query=payload.message,
            provider=config.provider, model=config.model, egress=config.egress, created_at=time.time(),
        )
    except Exception:
        lease.release()
        raise
    runtime = AgentRuntime(
        user_id=context.user_id,
        session_id=payload.session_id,
        endpoint=config,
        credential=credential,
        conn=conn,
        frames=FrameSink(),
        tools=build_agent_tool_registry(),
    )
    return runtime, turn_id, lease


def _response(
    runtime: AgentRuntime,
    turn_id: str,
    payload: AssistantTurnRequest,
    lease,
) -> StreamingResponse:
    async def frames() -> "AsyncIterator[str]":
        answer: "str | None" = None
        try:
            stream = stream_assistant_turn(
                runtime=runtime, turn_id=turn_id, message=payload.message,
                page_context=payload.page_context.model_dump(exclude_none=True), graph=ASSISTANT_GRAPH,
            )
            async for frame in stream:
                if frame.type == "done" and isinstance(frame.payload.get("final_answer"), str):
                    answer = frame.payload["final_answer"]
                yield encode_frame(frame)
        finally:
            try:
                done = db.initialize()
                try:
                    store.finish_qa(done, turn_id, answer)
                finally:
                    done.close()
            finally:
                lease.release()

    return StreamingResponse(
        frames(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/api/assistant/turn")
async def assistant_turn(
    payload: AssistantTurnRequest,
    context: AuthContext = Depends(password_gate("assistant")),
    model_key: "str | None" = Header(default=None, alias="X-Model-Key"),
    conn=Depends(get_conn),
) -> StreamingResponse:
    if load_settings().assistant_mode != "agent":
        raise AppError("conflict", "综合 Agent 模式尚未启用")
    config = checked_endpoint(payload.endpoint)
    credential = checked_credential(model_key, config.egress)
    runtime, turn_id, lease = _start_runtime(payload, context, config, credential, conn)
    return _response(runtime, turn_id, payload, lease)