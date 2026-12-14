"""B6 Agent SSE 运行器：把 LangGraph 帧按现有 14 类事件流出。"""
from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Mapping

from app.core.errors import AppError
from app.graph import events
from app.graph.assistant_graph import AgentRuntime, TutorGraphState
from app.graph.events import Frame, FrameSink


async def stream_assistant_turn(
    *,
    runtime: AgentRuntime,
    turn_id: str,
    message: str,
    page_context: Mapping[str, Any],
    graph,
) -> "AsyncIterator[Frame]":
    queue: "asyncio.Queue[Frame]" = asyncio.Queue()
    sink = runtime.frames
    sink.tap = queue.put_nowait
    sink.emit("run.start", run_id=turn_id, session_id=runtime.session_id, query=message)
    initial: TutorGraphState = {
        "turn_id": turn_id,
        "session_id": runtime.session_id,
        "message": message,
        "page_context": dict(page_context),
    }
    config = {"configurable": {"thread_id": f"{runtime.user_id}:{runtime.session_id}", "runtime": runtime}}
    task = asyncio.create_task(graph.ainvoke(initial, config=config))
    try:
        while True:
            if task.done() and queue.empty():
                break
            wait_frame = asyncio.create_task(queue.get())
            done, _ = await asyncio.wait({wait_frame, task}, return_when=asyncio.FIRST_COMPLETED)
            if wait_frame in done:
                yield wait_frame.result()
            else:
                wait_frame.cancel()
                await asyncio.gather(wait_frame, return_exceptions=True)
            if task.done() and queue.empty():
                break
        result = await task
        status = str(result.get("status") or "error")
        answer = result.get("answer") if isinstance(result.get("answer"), str) else None
        model_status = str(result.get("model_status") or "ok")
        model_error = str(result.get("model_error") or "")
        if status == "error":
            sink.emit("error", code="internal_error", message="学习助手运行失败。", node="finalize")
        else:
            sink.emit(
                "done",
                status=status,
                final_answer=answer if status in {"ok", "partial", "evidence_only"} else None,
                model_status=model_status,
                model_error=model_error or None,
                context_usage=result.get("context_usage") or None,
            )
        while not queue.empty():
            yield queue.get_nowait()
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise
    except AppError as exc:
        sink.emit("error", code=exc.code, message=exc.message, node="agent")
        while not queue.empty():
            yield queue.get_nowait()
    except Exception:
        if not sink.terminated:
            sink.emit("error", code="internal_error", message="学习助手运行失败。", node="agent")
        while not queue.empty():
            yield queue.get_nowait()


__all__ = ["stream_assistant_turn"]